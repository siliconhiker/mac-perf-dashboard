"""功耗跳变归因：把“这段时间比之前多了多少瓦”拆到功耗分解的各块，再找出同一段时间里多用了 CPU、GPU 的进程。

两份逐进程历史，都留在后端内存里（6 小时），页面关着也在记：

- CPU：server.py 每个采样周期（默认 30 秒）把各 App 的 CPU 占用记一笔，口径和 App 表一样。
- GPU：和 CPU 一起，在同一个采样周期把 App 表 GPU 列的数（coalition 的 GPU 时间，按 App 汇总）记一笔。
  它是“GPU 在为这个 App 干活的时间”，不是功率：GPU 在低频下干一样多的活，时间会更长。
  2026-12-14 之前是单独每 5 秒读一次（先是 IORegistry 的 GPU 客户端，后来是 coalition）。跳变归因按几分钟的段比平均，
  用不到 5 秒精度，所以并到 App 表这一份，只剩一种口径、一个采样器。

compare() 给定两个时间窗（基线、对比段），返回各块功率、各 App 的 CPU、各进程的 GPU 时间在两段里的平均。
"""
import collections
import os
import threading
import time

HISTORY_SECONDS = 6 * 3600
cpu_hist = collections.deque()      # (ts, {App 名: CPU %}, 这一份覆盖的秒数)
gpu_hist = collections.deque()      # (ts, {App 名: GPU 时间 %}, 秒数)，和 cpu_hist 同一个时刻、同一套名字
lock = threading.Lock()
display = {}                        # App 的 key -> App 表里显示的名字，server.py 每个采样周期更新


def name_of(key):
    return display.get(key) or key.lstrip("· ")


def wmean(rows):
    """[(dict, 秒数)] -> 按秒数加权的平均（某份里没有的键当 0）。取证时 5 秒一份和平时 30 秒一份混在一起，不能按份数平均"""
    tot = sum(w for _, w in rows)
    if not tot:
        return {}
    acc = collections.Counter()
    for r, w in rows:
        for k, v in r.items():
            acc[k] += v * w
    return {k: v / tot for k, v in acc.items()}


def record(ts, apps, unattributed, dt=30.0):
    """server.py 每个 App 采样周期（平时 --interval，取证时 5 秒）调用一次，CPU 和 GPU 时间都取 App 表这一份。"""
    g = {a["name"]: round(a["gpu_pct"], 2) for a in apps if (a.get("gpu_pct") or 0) >= 0.2}
    with lock:
        gpu_hist.append((ts, g, dt))
        while gpu_hist and gpu_hist[0][0] < ts - HISTORY_SECONDS:
            gpu_hist.popleft()
    row = {a["name"]: round(a["cpu_pct"], 2) for a in apps if a["cpu_pct"] >= 0.3}
    if unattributed is not None:
        row["未归到 App"] = round(unattributed, 2)
    with lock:
        cpu_hist.append((ts, row, dt))
        while cpu_hist and cpu_hist[0][0] < ts - HISTORY_SECONDS:
            cpu_hist.popleft()


def recent_gpu(sec):
    """最近 sec 秒里各 App 占 GPU 时间的平均比例（%），按 App 名。"""
    t1 = time.time()
    with lock:
        rows = [(r, w) for ts, r, w in gpu_hist if ts >= t1 - sec]
    return wmean(rows)


def _means(hist, t0, t1):
    rows = [(r, w) for ts, r, w in hist if t0 <= ts < t1]
    return wmean(rows), len(rows)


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
            if key == "gpu":            # 日志里 15:28–今天改动前的几行记的是 key，换成显示名
                mb = {name_of(k): v for k, v in mb.items()}
                ma = {name_of(k): v for k, v in ma.items()}
            items = [[k, round(mb.get(k, 0), 2), round(ma.get(k, 0), 2)] for k in set(mb) | set(ma)]
            items.sort(key=lambda x: -abs(x[2] - x[1]))
            out[key] = {"items": items[:12], "n": [nb, na]}
    return out
