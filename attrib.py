"""功耗跳变归因：把“这段时间比之前多了多少瓦”拆到功耗分解的各块，再找出同一段时间里多用了 CPU、GPU 的进程。

两份逐进程历史，都留在后端内存里（6 小时），页面关着也在记：

- CPU：server.py 每个采样周期（默认 30 秒）把各 App 的 CPU 占用记一笔，口径和 App 表一样。
- GPU：这里每 5 秒读一次内核给每个应用组（coalition）记的累计 GPU 时间，两次相减除以间隔，就是这个 App 占了 GPU
  多少比例的时间。和 App 表的 GPU 列同一个来源、同一种按 App 汇总的办法，只是间隔更短。不需要 root。
  它是“GPU 在为这个 App 干活的时间”，不是功率：GPU 在低频下干一样多的活，时间会更长。
  以前读的是 IORegistry 里每个 GPU 客户端（AGXDeviceUserClient）的时间，按进程算，和 App 表对不上，2026-12-14 换掉了。

compare() 给定两个时间窗（基线、对比段），返回各块功率、各 App 的 CPU、各进程的 GPU 时间在两段里的平均。
"""
import collections
import os
import threading
import time

HISTORY_SECONDS = 6 * 3600
cpu_hist = collections.deque()      # (ts, {App 名: CPU %})
gpu_hist = collections.deque()      # (ts, {App 的 key: GPU 时间 %})，显示时用 display 换成 App 表里的名字
lock = threading.Lock()
display = {}                        # App 的 key -> App 表里显示的名字，server.py 每个采样周期更新


def name_of(key):
    return display.get(key) or key.lstrip("· ")


def _gpu_loop(interval):
    import coalition        # 放在这里导入：coalition 导入了 collector，免得启动时循环导入
    sampler = coalition.Sampler()       # 自己一份，和 apppower 那份（30 秒）各算各的差
    sampler.sample()
    while True:
        time.sleep(interval)
        try:
            res, dt = sampler.sample()
            if not dt:
                continue
            row = {k: round(v["gpu_pct"], 2) for k, v in res.items() if v["gpu_pct"] >= 0.2}
            with lock:
                gpu_hist.append((time.time(), row))
                while gpu_hist and gpu_hist[0][0] < time.time() - HISTORY_SECONDS:
                    gpu_hist.popleft()
        except Exception:
            pass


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
    """最近 sec 秒里各 App 占 GPU 时间的平均比例（%），按 App 的 key。"""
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


def _log_means(field, t0, t1):
    import dailylog     # 放在这里导入：dailylog 导入了本模块
    with dailylog.min_lock:
        rows = [r.get(field) or {} for r in dailylog.MINUTES if t0 <= r["ts"] - 30 < t1 and field in r]
    if not rows:
        return {}, 0
    tot = collections.Counter()
    for r in rows:
        tot.update(r)
    return {k: v / len(rows) for k, v in tot.items()}, len(rows)


def compare(b0, b1, a0, a1, power_rows, power_cols):
    """基线 [b0, b1)，对比段 [a0, a1)。返回各块、各 App CPU、各 App GPU 时间的两段平均，按变化从大到小。"""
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
            # 内存里的逐 App 历史只有看板这次启动以来、最多 6 小时；更早的段从每分钟日志里取（app_cpu、gpu，都是按 App 的）
            if not nb:
                mb, nb = _log_means("app_cpu" if key == "cpu" else "gpu", b0, b1)
            if not na:
                ma, na = _log_means("app_cpu" if key == "cpu" else "gpu", a0, a1)
            if key == "gpu":            # GPU 记的是 key，换成和 CPU 一样的显示名
                mb = {name_of(k): v for k, v in mb.items()}
                ma = {name_of(k): v for k, v in ma.items()}
            items = [[k, round(mb.get(k, 0), 2), round(ma.get(k, 0), 2)] for k in set(mb) | set(ma)]
            items.sort(key=lambda x: -abs(x[2] - x[1]))
            out[key] = {"items": items[:12], "n": [nb, na]}
    return out
