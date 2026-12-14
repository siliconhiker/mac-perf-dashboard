"""日常用电日志：每分钟一行，保留 30 天，用来找“平时的电花在哪”。

看板的曲线只留 6 小时，这里把每分钟的平均值长期存下来。不需要 root，数据只留在本机的 run/daily/ 下（run/ 不进 git）。

每行是一个 JSON：
- power：这一分钟里各块功率的平均（列和 power.COLS 一样，W）；n 是这一分钟有几个功率采样
- thermal：P 核、E 核、GPU 的忙碌比例和频率，P 核和机身温度，热压力等级（取这一分钟的最大值）
- batt：电量百分比、剩余能量 Wh、是否接着电源、是否在充电
- cpu：这一分钟各进程用掉的 CPU（单位：个核 × 100%，即 100 = 一个核跑满一分钟），按名字合并；
  用 ps 读，所有账户的进程都有（WindowServer、内核、系统服务也在），只记 ≥ 0.5 的
- sys：cpu 里哪些名字属于系统账户（不是当前用户的进程）
- gpu：这一分钟各 App 占 GPU 时间的比例（%），来自 attrib 每 5 秒读一次的 coalition GPU 时间，按 App 汇总，
  名字和 App 表、app_w 一样（2026-12-14 之前是按进程的 IORegistry GPU 时间）
- app_w：这一分钟各 App 分到的功耗 {名字: [CPU, GPU, ANE]}（W），和看板 App 表同一算法（apppower.split），
  只记三项合计 ≥ 0.05 W 的。按应用组（coalition）合并，系统进程也在
- app_base：同一算法里的底数 {cpu_p, cpu_e, sram, gpu, sum}（W），other 是四路扣掉底数和已列出 App 后剩下的
  （没列出来的系统进程、内核、一闪而过的进程），small 是低于 0.05 W 没记进 app_w 的 App 合计，rails 是算法用的四路实测
  （P 核、E 核、CPU 缓存、GPU，和 power 里同名列的窗口略有不同）。app_w 合计 + sum + small + other ≈ rails

两行之间隔了很久（比如合盖睡眠），用前后两行的 batt.wh 相减就是这段时间掉的电。

当天的文件是 run/daily/YYYY-MM-DD.jsonl；过了当天压缩成 .jsonl.gz；超过 30 天的删掉。
"""
import collections
import datetime
import glob
import gzip
import json
import os
import re
import shutil
import subprocess
import threading
import time

import attrib
import power
import thermal

ROOT = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(ROOT, "run", "daily")
KEEP_DAYS = 30
MIN_CPU = 0.5
ME = os.environ.get("USER") or ""
_prev = {}          # pid -> (名字, 累计 CPU 秒)，上一分钟 ps 的结果


def _secs(t):
    """ps 的 time 列：[[时:]分:]秒.xx（macOS 上分钟可以超过 60）。"""
    s = 0.0
    for part in t.split(":"):
        s = s * 60 + float(part)
    return s


def _name(path):
    m = re.search(r"/([^/]+)\.app/", path)
    return m.group(1) if m else os.path.basename(path)


def _ps():
    out = subprocess.run(["ps", "-A", "-o", "pid=,user=,time=,comm="], capture_output=True, text=True, timeout=10).stdout
    cur = {}
    for line in out.splitlines():
        f = line.split(None, 3)
        if len(f) == 4:
            try:
                cur[int(f[0])] = (_name(f[3]), _secs(f[2]), f[1] != ME)
            except ValueError:
                pass
    return cur


def _cpu(dt):
    """两次 ps 之间各进程用掉的 CPU。新出现的进程按它的全部累计时间算（它就是这段时间里出生的）。"""
    global _prev
    cur = _ps()
    use, sys_names = collections.Counter(), set()
    if _prev:
        for pid, (name, secs, is_sys) in cur.items():
            old = _prev.get(pid)
            d = secs - old[1] if old and old[0] == name else secs
            if d > 0:
                use[name] += d / dt * 100
                if is_sys:
                    sys_names.add(name)
    _prev = cur
    keep = {k: round(v, 1) for k, v in use.most_common() if v >= MIN_CPU}
    return keep, sorted(n for n in sys_names if n in keep)


def _mean_rows(rows, cols, skip=("ts",)):
    out = {}
    for i, c in enumerate(cols):
        if c in skip:
            continue
        vs = [r[i] for r in rows if isinstance(r[i], (int, float)) and not isinstance(r[i], bool)]
        if vs:
            out[c] = round(sum(vs) / len(vs), 3)
    return out


def _power(t0, t1):
    with power.lock:
        rows = [r for r in power.history if t0 <= r[0] < t1]
    d = _mean_rows(rows, power.COLS)
    d["n"] = len(rows)
    return d


def _thermal(t0, t1):
    with thermal.lock:
        rows = [r for r in thermal.history if t0 <= r[0] < t1]
    keep = ("p_ghz", "p_busy", "e_ghz", "e_busy", "p_cores", "e_cores", "gpu_busy", "gpu_ghz", "t_p", "t_skin")
    d = {k: v for k, v in _mean_rows(rows, thermal.COLS).items() if k in keep}
    li = thermal.COLS.index("level")
    lv = [r[li] for r in rows if isinstance(r[li], int)]
    if lv:
        d["level"] = max(lv)
    return d


def _gpu(t0, t1):
    with attrib.lock:
        rows = [r for ts, r in attrib.gpu_hist if t0 <= ts < t1]
    acc = collections.Counter()
    for r in rows:
        acc.update(r)
    return {attrib.name_of(k): round(v / len(rows), 1) for k, v in acc.most_common() if v / len(rows) >= 0.5} if rows else {}


MIN_APP_W = 0.05


def _apps(t0, t1):
    """这一分钟 apppower.split 各次结果的平均。某次没出现的 App 当 0。"""
    import apppower         # 放在这里导入：apppower 也导入了本模块
    with apppower.hist_lock:
        rows = [r for r in apppower.hist if t0 <= r[0] < t1]
    if not rows:
        return {}, {}
    n = len(rows)
    acc = collections.defaultdict(lambda: [0.0, 0.0, 0.0])
    base, other, rails = collections.Counter(), 0.0, 0.0
    for _, per, fl, oth, rl in rows:
        for name, v in per.items():
            for i in range(3):
                acc[name][i] += v[i]
        base.update(fl)
        other += oth
        rails += rl
    apps = {attrib.name_of(k): [round(x / n, 3) for x in v] for k, v in sorted(acc.items(), key=lambda kv: -sum(kv[1])) if sum(v) / n >= MIN_APP_W}
    b = {k: round(v / n, 3) for k, v in base.items()}
    b["sum"] = round(sum(base.values()) / n, 3)
    b["other"] = round(other / n, 3)
    b["small"] = round(sum(sum(v) for v in acc.values()) / n - sum(sum(v) for v in apps.values()), 3)
    b["rails"] = round(rails / n, 3)
    b["n"] = n
    return apps, b


def _tidy(today):
    for p in glob.glob(os.path.join(DIR, "*.jsonl")):
        if os.path.basename(p)[:10] < today:
            with open(p, "rb") as src, gzip.open(p + ".gz", "wb") as dst:
                shutil.copyfileobj(src, dst)
            os.remove(p)
    cut = (datetime.date.today() - datetime.timedelta(days=KEEP_DAYS)).isoformat()
    for p in glob.glob(os.path.join(DIR, "*.jsonl.gz")):
        if os.path.basename(p)[:10] < cut:
            os.remove(p)


def _loop():
    os.makedirs(DIR, exist_ok=True)
    last = time.time()
    _cpu(1)                                     # 先取一次 ps 当起点
    day = None
    while True:
        time.sleep(60 - time.time() % 60 + 0.5)  # 对齐到整分钟
        t = time.time()
        try:
            dt = t - last
            cpu, sys_names = _cpu(dt)
            rec = {"ts": round(t), "dt": round(dt), "power": _power(t - 60, t), "thermal": _thermal(t - 60, t),
                   "batt": thermal.battery(), "cpu": cpu, "sys": sys_names, "gpu": _gpu(t - 60, t)}
            rec["app_w"], rec["app_base"] = _apps(t - 60, t)
            today = datetime.date.today().isoformat()
            if today != day:
                _tidy(today)
                day = today
            with open(os.path.join(DIR, today + ".jsonl"), "a") as f:
                f.write(json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n")
        except Exception:
            pass
        last = t


def start():
    threading.Thread(target=_loop, daemon=True).start()
