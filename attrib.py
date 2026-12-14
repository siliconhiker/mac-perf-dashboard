"""功耗跳变归因：把“这段时间比之前多了多少瓦”拆到功耗分解的各块，再找出同一段时间里多用了 CPU、GPU 的进程。

两份逐进程历史，都留在后端内存里（6 小时），页面关着也在记：

- CPU：server.py 每个采样周期（默认 30 秒）把各 App 的 CPU 占用记一笔，口径和 App 表一样。
- GPU：这里每 5 秒读一次 IORegistry 里每个 GPU 客户端的累计 GPU 时间（AGXDeviceUserClient 的
  accumulatedGPUTime，纳秒），两次相减除以间隔，就是这个进程占了 GPU 多少比例的时间。不需要 root。
  它是“GPU 在为这个进程干活的时间”，不是功率：GPU 在低频下干一样多的活，时间会更长。

compare() 给定两个时间窗（基线、对比段），返回各块功率、各 App 的 CPU、各进程的 GPU 时间在两段里的平均。
"""
import collections
import ctypes
import os
import re
import subprocess
import threading
import time

HISTORY_SECONDS = 6 * 3600
cpu_hist = collections.deque()      # (ts, {App 名: CPU %})
gpu_hist = collections.deque()      # (ts, {进程名: GPU 时间 %})
lock = threading.Lock()
_names = {}                         # pid -> 显示名，进程活着就不重新查

_libc = ctypes.CDLL("/usr/lib/libc.dylib")


def _pid_path(pid):
    buf = ctypes.create_string_buffer(4096)
    n = _libc.proc_pidpath(pid, buf, 4096)
    return buf.value.decode(errors="replace") if n > 0 else ""


def _name(pid, creator):
    """GPU 客户端的显示名：.app 里的进程取 App 名；系统辅助进程取可执行文件名，再加上 lsappinfo 给的标签。"""
    if pid in _names:
        return _names[pid]
    path = _pid_path(pid)
    m = re.search(r"/([^/]+)\.app/", path)
    name = m.group(1) if m else (os.path.basename(path) or creator)
    if not m:
        # 网页内容、自动填充这类辅助进程用的是框架里的通用可执行文件，名字看不出是替谁干活，问一下系统给它的标签
        try:
            out = subprocess.run(["lsappinfo", "info", "-only", "name", "-app", str(pid)], capture_output=True, text=True, timeout=2).stdout
            label = re.search(r'^"(.+?)"', out.strip())
            if label and label.group(1) != name:
                name = f"{name}（{label.group(1)}）"
        except (OSError, subprocess.TimeoutExpired):
            pass
    _names[pid] = name
    return name


def _gpu_snapshot():
    out = subprocess.run(["ioreg", "-r", "-c", "AGXDeviceUserClient", "-w0", "-l"], capture_output=True, text=True, timeout=5).stdout
    acc, cur = collections.Counter(), None
    for line in out.splitlines():
        m = re.search(r'"IOUserClientCreator" = "pid (\d+), ([^"]*)"', line)
        if m:
            cur = (int(m.group(1)), m.group(2))
        if cur:
            for t in re.findall(r'"accumulatedGPUTime"=(\d+)', line):
                acc[cur] += int(t)
    return acc


def _gpu_loop(interval):
    prev, t_prev = None, None
    while True:
        try:
            cur, t = _gpu_snapshot(), time.time()
            if prev is not None:
                dt = t - t_prev
                use = collections.Counter()
                for key, ns in cur.items():
                    d = ns - prev.get(key, ns)       # 新出现的客户端没有上一次的数，这一轮不算
                    if d > 0:
                        use[_name(*key)] += d / 1e9 / dt * 100
                live = {pid for pid, _ in cur}
                for pid in list(_names):
                    if pid not in live:
                        del _names[pid]
                with lock:
                    gpu_hist.append((t, {k: round(v, 2) for k, v in use.items() if v >= 0.2}))
                    while gpu_hist and gpu_hist[0][0] < t - HISTORY_SECONDS:
                        gpu_hist.popleft()
            prev, t_prev = cur, t
        except Exception:
            prev = None
        time.sleep(interval)


def start(interval):
    threading.Thread(target=_gpu_loop, args=(interval,), daemon=True).start()


def record_cpu(ts, apps, unattributed):
    """server.py 每个采样周期调用一次。"""
    row = {a["name"]: round(a["cpu_pct"], 2) for a in apps if a["cpu_pct"] >= 0.3}
    if unattributed is not None:
        row["未归到 App"] = round(unattributed, 2)
    with lock:
        cpu_hist.append((ts, row))
        while cpu_hist and cpu_hist[0][0] < ts - HISTORY_SECONDS:
            cpu_hist.popleft()


def recent_gpu(sec):
    """最近 sec 秒里各进程占 GPU 时间的平均比例（%），按名字。"""
    t1 = time.time()
    with lock:
        rows = [r for ts, r in gpu_hist if ts >= t1 - sec]
    acc = collections.Counter()
    for r in rows:
        acc.update(r)
    return {k: v / len(rows) for k, v in acc.items()} if rows else {}


def _means(hist, t0, t1):
    rows = [r for ts, r in hist if t0 <= ts < t1]
    if not rows:
        return {}, 0
    tot = collections.Counter()
    for r in rows:
        tot.update(r)
    return {k: v / len(rows) for k, v in tot.items()}, len(rows)


def compare(b0, b1, a0, a1, power_rows, power_cols):
    """基线 [b0, b1)，对比段 [a0, a1)。返回各块、各 App CPU、各进程 GPU 的两段平均，按变化从大到小。"""
    c = {k: i for i, k in enumerate(power_cols)}
    blocks = {}
    for name in ("total", "main", "off", "usb", "cpu_p", "cpu_e", "sram", "gpu", "dram", "rails_other", "rest", "bright", "disk_r", "disk_w", "net"):
        vals = []
        for t0, t1 in ((b0, b1), (a0, a1)):
            rs = [r[c[name]] for r in power_rows if t0 <= r[0] < t1 and r[c["total"]] is not None]
            vals.append(sum(v or 0 for v in rs) / len(rs) if rs else None)
        blocks[name] = vals
    out = {"blocks": blocks}
    with lock:
        for key, hist in (("cpu", cpu_hist), ("gpu", gpu_hist)):
            mb, nb = _means(hist, b0, b1)
            ma, na = _means(hist, a0, a1)
            items = [[k, round(mb.get(k, 0), 2), round(ma.get(k, 0), 2)] for k in set(mb) | set(ma)]
            items.sort(key=lambda x: -abs(x[2] - x[1]))
            out[key] = {"items": items[:12], "n": [nb, na]}
    return out
