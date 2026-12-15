"""把实测的 P 核、E 核、CPU 缓存、GPU 电源轨功率分到各个 App（和系统进程）头上。

每一路电源轨 = 底数 + 动态部分：
- 四路：P 核、E 核、CPU 缓存（PP7b）、GPU
- 底数：这一簇不干活也在耗的电（漏电、时钟、保持电压），关掉哪个 App 都省不下来，单独成一行
- 动态部分 = 实测功率 − 底数，按模型比例分：
  CPU（P 核 + E 核 + 缓存三路的动态部分合在一起）× 这个应用组的 CPU 模型能耗 ÷ 全部 CPU 模型能耗
  GPU 的动态部分 × 这个应用组的 GPU 模型能耗 ÷ 全部 GPU 模型能耗
  应用组的模型能耗来自 XNU 的 resource coalition（见 coalition.py），系统进程也读得到；
  分母取“全部应用组之和”和“CLPC 模型给整个 CPU / GPU 的值”里大的那个，内核这类不在任何应用组里的部分就留给“未列出”一行。
  模型能分清 P 核、E 核和频率高低，只用来定比例，瓦数以实测为准。读不到 coalition 时退回旧办法
  （CPU 用 rusage 的能耗比例，GPU 按占用时间）。
所以一个 App 分到的功耗，大致就是“关掉它能省多少电”。
- ANE 和 P 核共用 PP0b 这一路（2026-12-14 对照实验：同一个 Core ML 模型跑 ANE 时 PP0b 比跑 GPU 高 5.9 W，
  P 核只多忙 0.3 个核）。所以 CPU 三路的动态部分其实是“CPU + ANE”，分的时候分子分母都把 ANE 模型能耗加进去；
  ane_w 是 coalition 的 ANE 模型值，ane_share_w 是按比例分到的实测。

四条护栏（和 SiLens 的 AppPower 同一套，防止把没归属的功率或底数漂移转嫁给碰巧在跑的 App）：
1. 读不到 CLPC 时，按簇扣留不属于任何应用组的份额（应用组的 P / E 核时间对各簇实际忙碌时间）
2. CPU 几乎全闲（忙碌不到周期的 1%）、ANE 也没在跑（< 0.05 W）时，CPU 一侧整个不分
3. 比例系数 k、k_gpu 封顶 1.5
4. 每组 GPU 功率不超过 GPU 峰值 × 1.2 × 它的 GPU 时间占比；GPU 在跑不到 1% 时 GPU 一侧不分
分不下去的记进 unlisted_w（“没列出的进程和内核”）。

底数：逐路降级，绝不拿忙的样本当底数。最近 7 天每分钟日志里这一路确实空闲的分钟累计 ≥ 10 分钟时，
取按醒着秒数加权的第 25 百分位，每小时更新；不够时用最近 6 小时的 5 秒点里空闲的累计 ≥ 2 分钟，取第 20 百分位；
再不够用芯片配置的 floorDefaults。先试过“功率对同时在跑的核数做直线拟合、取截距”，
M5 上截距全是负的：簇空闲时基本断电，功率在接近 0 个核时掉得比直线快，所以用低分位数。
"""
import glob
import gzip
import json
import os
import threading
import time

import attrib
import chips
import classify
import collector
import coalition
import dailylog
import power
import thermal

WINDOW = 6 * 3600
# 还没有足够真正空闲样本时用的底数：芯片配置里的 floorDefaults（这款芯片亮屏空闲时的实测量级）。
# 配置里没有（例如未适配的 M4 等新芯片）就按 0 算，绝不拿忙碌样本或别的芯片的数凑；
# 未适配芯片没有按部件拆开的电源轨，改对 rails_other（全部电源轨之和）与 rest 统计空闲底数
ALL_FLOOR_KEYS = ("cpu_p", "cpu_e", "sram", "gpu", "rest", "dram", "rails_other")
ACTIVE_FLOOR_KEYS = (tuple(k for k in ("cpu_p", "cpu_e", "sram", "gpu", "dram") if chips.block_keys(k))
                     + (() if chips.PROFILE else ("rails_other",)) + ("rest",))
_FD = chips.get("floorDefaults", default=None) or {}
FLOOR_DEFAULT = {k: float(_FD.get(k, 0.0)) for k in ALL_FLOOR_KEYS}
FLOOR_DEFAULT_SRC = "default" if _FD else "zero"   # rest、dram、rails_other 给概览卡片的“功率拆解”用，不参与 App 分摊
RAILS = ("cpu_p", "cpu_e", "sram", "gpu")
CAP_CPU = CAP_GPU = 1.5                                    # 护栏 3
LOW_CPU_BUSY, LOW_ANE_W, LOW_GPU_BUSY = 0.01, 0.05, 0.01   # 护栏 2、4
GPU_PEAK = chips.get("gpuPeakWatts", default=None)
energy_wh, energy_since = {}, time.time()                  # 每个 App 的累计能耗，看板重启后清零
# 每次 split 的逐 App 功耗，给 dailylog 每分钟按时长加权平均：(时间, {App 的 key: (CPU W, GPU W, ANE W)}, {底数各路 W}, 未列出 W, 四路实测 W, dt)
hist, hist_lock = [], threading.Lock()
_floor_cache = {"ts": 0.0, "v": dict(FLOOR_DEFAULT), "src": FLOOR_DEFAULT_SRC,
                "per": {k: FLOOR_DEFAULT_SRC for k in ACTIVE_FLOOR_KEYS}}
_coal = coalition.Sampler()


def _is_idle(k, p_cores, e_cores, gpu_u, off, screen_on=None):
    """这一时刻对于某一路电源轨是否算“真正空闲”。
    必须先过空闲门槛再统计底数，否则连续高负载跑几十分钟时，低分位数也会把工作功耗误算进底数。"""
    if k == "cpu_p":
        return p_cores is not None and p_cores < 0.20
    if k == "cpu_e":
        return e_cores is not None and e_cores < 0.80
    if k == "sram":
        return p_cores is not None and e_cores is not None and p_cores < 0.20 and e_cores < 0.80
    if k == "gpu":
        return gpu_u is not None and gpu_u < 0.12
    if k == "rails_other":
        # 未适配芯片（如 M4）的全部电源轨之和：CPU 与 GPU 都空闲时才算它的空闲底数
        return (p_cores is not None and e_cores is not None and gpu_u is not None
                and p_cores < 0.25 and e_cores < 0.90 and gpu_u < 0.12)
    # rest 和 dram：要求屏幕亮着（有一块屏醒着；没有这一列的旧日志退回“其他 > 1.5 W”）且 CPU/GPU 均空闲
    # （避免 VRM 负载损耗和内存流量混入）。不用“其他 > 1.5 W”是因为 M5 在 0%–30% 亮度下“其他”只有 0.86–1.12 W
    on = screen_on > 0.5 if screen_on is not None else (off or 0) > 1.5
    return (on and p_cores is not None and e_cores is not None and gpu_u is not None
            and p_cores < 0.25 and e_cores < 0.90 and gpu_u < 0.12)


def _wq(vs, q):
    """按时长加权的分位数：vs 是 [(值, 秒)]，从小到大累加秒数，第一个累计到总时长 q 的值"""
    vs = sorted((v, w) for v, w in vs if w and w > 0)
    tot = sum(w for _, w in vs)
    acc = 0.0
    for v, w in vs:
        acc += w
        if acc >= q * tot:
            return v
    return vs[-1][0] if vs else None


def _floors_from_log():
    """最近 7 天日志里，每一路只从“这一路确实空闲”的分钟里取按醒着秒数加权的第 25 百分位（累计至少 10 分钟才采信）。"""
    rows = []
    for p in sorted(glob.glob(os.path.join(dailylog.DIR, "*.jsonl*")))[-8:]:
        try:
            with (gzip.open(p, "rt") if p.endswith(".gz") else open(p)) as f:
                rows += [json.loads(line) for line in f]
        except (OSError, ValueError):
            continue
    cut = time.time() - 7 * 86400
    rows = [r for r in rows if r.get("ts", 0) >= cut and (r.get("power") or {}).get("n", 0) >= 6 and r.get("thermal")]
    out = {}
    for k in ACTIVE_FLOOR_KEYS:
        vs = []
        for r in rows:
            pw, th = r["power"], r["thermal"]
            v = pw.get(k)
            if v is None:
                continue
            gpu_u = th.get("gpu_use") if th.get("gpu_use") is not None else th.get("gpu_busy")
            if _is_idle(k, th.get("p_cores"), th.get("e_cores"), gpu_u, pw.get("off"), pw.get("screen_on")):
                vs.append((v, min(60.0, pw.get("sec") or 60.0)))       # 老行没有 sec，按 60 秒
        if sum(w for _, w in vs) >= 600:
            out[k] = _wq(vs, 0.25)
    return out


def _floors_from_recent(now, need):
    """用内存里最近 6 小时的 5 秒点（按时间戳配对 thermal 空闲状态），每路真正空闲的点累计至少 2 分钟才采信，按时长加权取第 20 百分位。"""
    if not need:
        return {}
    with power.lock:
        prows = [r for r in power.history if r[0] >= now - WINDOW]
    with thermal.lock:
        trows = [r for r in thermal.history if r[0] >= now - WINDOW - 10]
    if len(prows) < 24 or len(trows) < 24:
        return {}
    ip = {k: power.COLS.index(k) for k in ("off", "screen_on", "dt") + ACTIVE_FLOOR_KEYS if k in power.COLS}
    it = {k: thermal.COLS.index(k) for k in ("p_cores", "e_cores", "gpu_busy", "gpu_use")}
    buckets = {k: [] for k in need}
    j, nt = 0, len(trows)
    for pr in prows:
        pts = pr[0]
        while j + 1 < nt and abs(trows[j + 1][0] - pts) <= abs(trows[j][0] - pts):
            j += 1
        tr = trows[j]
        if abs(tr[0] - pts) > 3.5:
            continue
        pc, ec = tr[it["p_cores"]], tr[it["e_cores"]]
        gu = tr[it["gpu_use"]] if tr[it["gpu_use"]] is not None else tr[it["gpu_busy"]]
        off = pr[ip["off"]] if "off" in ip else None
        so = pr[ip["screen_on"]] if "screen_on" in ip else None
        w = (pr[ip["dt"]] if "dt" in ip else None) or 5.0
        for k in need:
            if k not in ip:
                continue
            v = pr[ip[k]]
            if v is not None and _is_idle(k, pc, ec, gu, off, so):
                buckets[k].append((v, w))
    out = {}
    for k, vs in buckets.items():
        if sum(w for _, w in vs) >= 120:
            out[k] = _wq(vs, 0.20)
    return out


def _floors():
    """各路的底数（W），逐路按空闲样本质量降级（绝不拿高负载样本冒充底数）：
    - log：7 天日志里这一路真正空闲的分钟累计 ≥ 10 分钟；
    - recent：内存最近 6 小时里这一路真正空闲的 5 秒点累计 ≥ 2 分钟；
    - default / zero：空闲样本不足，回退到芯片配置的 floorDefaults（没有则按 0）。
    整体 floor_src 为 log / recent / mixed（部分实测部分默认）/ default / zero。"""
    now = time.time()
    age = now - _floor_cache["ts"]
    if age < 60 or (_floor_cache["src"] == "log" and age < 3600):
        return _floor_cache["v"]
    out = dict(FLOOR_DEFAULT)
    per = {k: FLOOR_DEFAULT_SRC for k in ACTIVE_FLOOR_KEYS}
    log = _floors_from_log()
    for k, v in log.items():
        out[k] = v
        per[k] = "log"
    need = [k for k in ACTIVE_FLOOR_KEYS if per[k] != "log"]
    rec = _floors_from_recent(now, need)
    for k, v in rec.items():
        out[k] = v
        per[k] = "recent"
    srcs = set(per.values())
    if srcs == {"log"}:
        src = "log"
    elif srcs <= {"log", "recent"}:
        src = "recent"
    elif srcs & {"log", "recent"}:
        src = "mixed"
    else:
        src = FLOOR_DEFAULT_SRC
    _floor_cache.update(ts=now, v=out, src=src, per=per)
    return out


def _recent(sec):
    now = time.time()
    with power.lock:
        rows = [r for r in power.history if r[0] >= now - sec]
    out = {}
    j = power.COLS.index("dt") if "dt" in power.COLS else None
    for c in ("total", "m_cpu", "gpu_model", "m_ane") + RAILS:
        i = power.COLS.index(c)
        # 按点的时长加权（和 SiLens 一样）：刚插拔电源、睡眠醒来时会有短点
        vs = [(r[i], (r[j] if j is not None else None) or 5.0) for r in rows if r[i] is not None]
        tot = sum(w for _, w in vs)
        out[c] = sum(v * w for v, w in vs) / tot if tot else None
    return out


def _system_row(name, c, clamp=None):
    """系统账户的应用组：做成和 App 一样的一行，页面不用另写一套。判定按应用组数据走 classify.classify_group。"""
    row = {"name": name.lstrip("· "), "key": name, "path": "", "system": c.get("klass", "system") != "user", "visible": c["visible"], "nproc": None,
            "cpu_pct": c["cpu_pct"], "p_share": None, "p_cpu_pct": 0.0, "mem_gb": c["mem_gb"],
            "sched_wait": None, "p_wakeups_s": 0.0, "wakeups_s": c["wakeups_s"], "power_w": c["cpu_model_w"],
            "ipc": c["ins"] / c["cyc"] if c["cyc"] > 1e6 else None,
            "ipc_p": c["pins"] / c["pcyc"] if c["pcyc"] > 1e6 else None,
            "ipc_e": (c["ins"] - c["pins"]) / (c["cyc"] - c["pcyc"]) if c["cyc"] - c["pcyc"] > 1e6 else None,
            "ghz": None, "disk_mb_s": c["disk_r_mb_s"] + c["disk_w_mb_s"]}
    # P 核时间占比用 P 核周期 ÷ 总周期近似，只给判定用；表里的 p_share 仍是 None（页面按它画 P/E 条）
    p_cyc = c["pcyc"] / c["cyc"] if c["cyc"] > 1e6 else None
    row["verdict"], row["tone"], row["why"], row["verdict_en"], row["why_en"] = classify.classify_group(dict(row, p_share=p_cyc), clamp)
    return row


wake_hist = []      # (时间, {应用组名: 空闲唤醒/秒}, 秒数)，和 hist 共用 hist_lock


def groups_summary(coal, cpu_total):
    """按应用组把全机分成用户看得见的 App 和其余两份：各自的 CPU 占用、P / E 簇 IPC、空闲唤醒，和 CPU 占用最多的那一组。
    全部应用组的 CPU 加起来约等于各核实际总占用（实测 156.6% 对 160.0%），差的那一点是内核和中断，算进“不可见”。"""
    out = {"gpu_pct": sum(c["gpu_pct"] for c in coal.values()), "ane_w": sum(c["ane_w"] for c in coal.values()),
           "cpu_groups": sum(c["cpu_pct"] for c in coal.values()), "cpu_total": cpu_total}
    for side, vis in (("vis", True), ("inv", False)):
        cs = {n: c for n, c in coal.items() if c["visible"] == vis}
        s = {k: sum(c[k] for c in cs.values()) for k in ("cpu_pct", "ins", "cyc", "pins", "pcyc", "idle_wakeups_s")}
        top = max(cs, key=lambda n: cs[n]["cpu_pct"], default=None)
        out[side] = {
            "n": len(cs),
            "cpu_pct": s["cpu_pct"],    # “不可见”那份的总占用在下面改成 全机 − 可见，把没进任何组的内核、中断也算进去
            "ipc_p": s["pins"] / s["pcyc"] if s["pcyc"] > 1e7 else None,
            "ipc_e": (s["ins"] - s["pins"]) / (s["cyc"] - s["pcyc"]) if s["cyc"] - s["pcyc"] > 1e7 else None,
            "idle_wakeups_s": s["idle_wakeups_s"],
            "top": None if top is None else {"key": top, "name": attrib.name_of(top),
                                             "cpu_pct": cs[top]["cpu_pct"], "gpu_pct": cs[top]["gpu_pct"], "ane_w": cs[top]["ane_w"]},
        }
    out["inv"]["cpu_groups_pct"] = out["inv"]["cpu_pct"]
    out["inv"]["cpu_pct"] = max(out["inv"]["cpu_pct"], cpu_total - out["vis"]["cpu_pct"])
    return out


def alloc(dt, watts, floors, busy_p, busy_e, groups, m_cpu=None, m_gpu=None, m_ane=None, gpu_busy=None, gpu_peak=None):
    """纯计算，和 SiLens 的 AppPower.run 一字一句对应（两边用同一组单测用例）。
    watts、floors：{cpu_p, cpu_e, sram, gpu: W}；busy_p、busy_e：两簇忙碌秒数；
    groups：{key: {cpu_model_w, gpu_model_w, ane_w, p_time, e_time, gpu_time（秒）, listed}}，时间是这一周期的总量。
    返回 (shares {key: (cpu W 不含 ANE, ane W, gpu W)}，只含 listed，floor {路: W}，unlisted W，rails W，信息 dict)。"""
    ok = lambda x: x if x is not None and x == x and x > 0 else 0.0
    dt = max(dt or 0.0, 1e-9)
    floor = {r: min(ok(floors.get(r)), ok(watts.get(r))) for r in RAILS}
    dyn = {r: max(0.0, ok(watts.get(r)) - ok(floors.get(r))) for r in RAILS}
    rails = sum(ok(watts.get(r)) for r in RAILS)
    dyn_cpu = dyn["cpu_p"] + dyn["cpu_e"] + dyn["sram"]
    gs = groups.values()
    s_cpu, s_ane, s_gpu = (sum(ok(g[f]) for g in gs) for f in ("cpu_model_w", "ane_w", "gpu_model_w"))
    s_tp, s_te = sum(ok(g["p_time"]) for g in gs), sum(ok(g["e_time"]) for g in gs)
    busy_p, busy_e = ok(busy_p), ok(busy_e)
    W = s_cpu + s_ane
    k, cpu_idle, capped_cpu = 0.0, False, False
    ane_quiet = s_ane < LOW_ANE_W and (m_ane is None or ok(m_ane) < LOW_ANE_W)
    if busy_p + busy_e < LOW_CPU_BUSY * dt and ane_quiet:
        cpu_idle = True                                              # 护栏 2
    elif W > 0:
        if m_cpu is not None:
            k = dyn_cpu / (max(s_cpu, ok(m_cpu)) + s_ane)
        else:                                                        # 护栏 1：按簇扣留
            attr_e = min(1.0, s_te / busy_e) if busy_e > 0 else 0.0
            hold_e = (1 - attr_e) * dyn["cpu_e"]
            hold_p = (max(0.0, 1 - s_tp / busy_p) if busy_p > 0 else 0.0) * dyn["cpu_p"] * (s_cpu / W)
            pe = dyn["cpu_p"] + dyn["cpu_e"]
            hold_s = dyn["sram"] * (hold_p + hold_e) / pe if pe > 0 else dyn["sram"]
            k = max(0.0, dyn_cpu - hold_p - hold_e - hold_s) / W
        if k > CAP_CPU:
            k, capped_cpu = CAP_CPU, True                            # 护栏 3
    kg, capped_gpu = 0.0, False
    gb = gpu_busy if gpu_busy is not None else min(1.0, sum(ok(g["gpu_time"]) for g in gs) / dt)
    if gb >= LOW_GPU_BUSY and s_gpu > 0:
        kg = dyn["gpu"] / max(s_gpu, ok(m_gpu))
        if kg > CAP_GPU:
            kg, capped_gpu = CAP_GPU, True
    shares, given = {}, 0.0
    for key, g in groups.items():
        ane, cpu, gpu = k * ok(g["ane_w"]), k * ok(g["cpu_model_w"]), kg * ok(g["gpu_model_w"])
        if gpu_peak:
            gpu = min(gpu, gpu_peak * 1.2 * min(1.0, ok(g["gpu_time"]) / dt))    # 护栏 4
        if not g.get("listed", True):
            continue
        c0, a0, g0 = shares.get(key, (0.0, 0.0, 0.0))
        shares[key] = (c0 + cpu, a0 + ane, g0 + gpu)
        given += cpu + ane + gpu
    info = {"k": k, "k_gpu": kg, "cpu_idle": cpu_idle, "capped_cpu": capped_cpu, "capped_gpu": capped_gpu}
    return shares, floor, max(0.0, dyn_cpu + dyn["gpu"] - given), rails, info


def _gpu_busy(sec):
    """thermal 最近 sec 秒里 GPU 在跑的时间比例（按点的时长加权）；没有数时 None"""
    now = time.time()
    with thermal.lock:
        rows = [r for r in thermal.history if r[0] >= now - sec]
    i = thermal.COLS.index("gpu_busy")
    j = thermal.COLS.index("dt") if "dt" in thermal.COLS else None
    vs = [(r[i], (r[j] if j is not None else None) or 5.0) for r in rows if r[i] is not None]
    tot = sum(w for _, w in vs)
    return sum(v * w for v, w in vs) / tot if tot else None


def split(snap, interval):
    """给 snap["apps"] 每一行加上 cpu_w、gpu_w、ane_w、gpu_pct、power_total_w、power_share、energy_wh、
    cpu_model_w、gpu_model_w，再补上全部系统账户的行；snap["power_split"] 放底数、未列出的部分和合计。
    在截断 App 列表之前调用，累计能耗才不漏。"""
    apps = snap["apps"]
    w, fl = _recent(interval), _floors()
    coal, _ = _coal.sample(interval)
    keys = {a["key"] for a in apps}
    if coal:
        # 系统账户和读不到名字（但够大）的组全部成行（不再只列前 8 个）；其他用户、太小的无名组不成行
        extra = [n for n, c in coal.items() if n not in keys and c["listed"]]
        apps += [_system_row(n, coal[n], snap.get("clamp")) for n in extra]
        apps.sort(key=lambda r: -r["cpu_pct"])      # 和 collector 一样按 CPU 排
    # 两簇忙碌秒数：每核占用 × dt
    cores = (snap.get("system") or {}).get("cores") or []
    busy_p = sum(c["util"] for c in cores if c["kind"] == "P") * interval
    busy_e = sum(c["util"] for c in cores if c["kind"] == "E") * interval
    if coal:
        # 模型功率本来就是 W；P / E / GPU 时间是“秒/秒”，乘 dt 换成这一周期的秒数
        groups = {n: {"cpu_model_w": c["cpu_model_w"], "gpu_model_w": c["gpu_model_w"], "ane_w": c["ane_w"],
                      "p_time": c["p_time"] * interval, "e_time": c["e_time"] * interval,
                      "gpu_time": c["gpu_time"] * interval, "listed": c["listed"]} for n, c in coal.items()}
        shares, floor_r, unlisted, rails, info = alloc(interval, {r: w[r] for r in RAILS}, fl, busy_p, busy_e, groups,
                                                       m_cpu=w["m_cpu"], m_gpu=w["gpu_model"], m_ane=w["m_ane"],
                                                       gpu_busy=_gpu_busy(interval), gpu_peak=GPU_PEAK)
    else:
        shares, floor_r, unlisted, rails, info = {}, {r: min(fl[r], w[r] or 0.0) for r in RAILS}, 0.0, sum(w[r] or 0.0 for r in RAILS), {}
    dyn = {k: max(0.0, (w[k] or 0.0) - fl[k]) if w[k] is not None else 0.0 for k in RAILS}
    dyn_cpu = dyn["cpu_p"] + dyn["cpu_e"] + dyn["sram"]
    gtime = attrib.recent_gpu(interval) if not coal else {}
    gsum = sum(gtime.values())
    m_sum = sum(a.get("power_w") or 0.0 for a in apps)
    tot = 0.0
    for a in apps:
        has_unreadable = a.pop("has_unreadable", False)
        c = coal.get(a["key"]) if coal else None
        if c:
            if has_unreadable:
                # 混合用户+系统进程的应用组（如 configd、loginwindow）：主进程读不到 rusage，用整组 coalition 补齐总 CPU/内存
                if c["cpu_pct"] > a["cpu_pct"]:
                    a["cpu_pct"] = c["cpu_pct"]
                if c["mem_gb"] > a["mem_gb"]:
                    a["mem_gb"] = c["mem_gb"]
            a["cpu_model_w"], a["gpu_model_w"], a["ane_w"], a["gpu_pct"] = c["cpu_model_w"], c["gpu_model_w"], c["ane_w"], c["gpu_pct"]
            cw, aw, gw = shares.get(a["key"], (0.0, 0.0, 0.0))
            a["ane_share_w"] = aw
            a["cpu_w"] = cw + aw            # cpu_w 里含 ANE（页面这样显示），下面记日志时再拆开
            a["gpu_w"] = gw
            # 唤醒只看空闲唤醒（把芯片从空闲叫醒的次数），按应用组算，系统进程也有；磁盘读写也按组
            a["idle_wakeups_s"], a["disk_r_mb_s"], a["disk_w_mb_s"] = c["idle_wakeups_s"], c["disk_r_mb_s"], c["disk_w_mb_s"]
            a["visible"] = c["visible"]
            a["cids"], a["klass"] = c["cids"], c["klass"]
            a["log"] = c["log"]
        elif coal:  # 这一行这一周期没有应用组账（刚建基线，或进程不在任何应用组）：不分功耗
            a["cpu_model_w"], a["gpu_model_w"], a["ane_w"], a["gpu_pct"] = a.get("power_w"), None, None, gtime.get(a["key"], 0.0)
            a["cpu_w"] = a["gpu_w"] = 0.0
            a["power_total_w"] = a["power_share"] = a["energy_wh"] = None
            continue
        else:       # 读不到 coalition：CPU 用 rusage 的能耗比例，GPU 按占用时间
            g = gtime.get(a["key"], 0.0)
            a["cpu_model_w"], a["gpu_model_w"], a["ane_w"], a["gpu_pct"] = a.get("power_w"), None, None, g
            den = max(w["m_cpu"] or 0.0, m_sum)
            a["cpu_w"] = dyn_cpu * (a.get("power_w") or 0.0) / den if den > 0 else 0.0
            a["gpu_w"] = dyn["gpu"] * g / gsum if gsum > 0 else 0.0
        a["power_total_w"] = a["cpu_w"] + a["gpu_w"]
        a["power_share"] = a["power_total_w"] / w["total"] if w["total"] else None
        if a.get("log", True):
            energy_wh[a["name"]] = energy_wh.get(a["name"], 0.0) + a["power_total_w"] * interval / 3600
            a["energy_wh"] = energy_wh[a["name"]]
        else:
            a["energy_wh"] = None       # 临时行（未知应用组）不累计
        tot += a["power_total_w"]
    if not coal:
        unlisted = max(0.0, dyn_cpu + dyn["gpu"] - tot)
    floor = sum(floor_r.values())
    per = {}
    for a in apps:
        if a.get("power_total_w") is None or not a.get("log", True):
            continue
        ane = a.get("ane_share_w") or 0.0
        c, g, n = per.get(a["key"], (0.0, 0.0, 0.0))
        per[a["key"]] = (c + a["cpu_w"] - ane, g + a["gpu_w"], n + ane)   # cpu_w 里含 ANE，这里拆开记
    # 没写进日志的临时行也算“没列出”：每分钟日志里 应用 + 底数 + 未列出 = 四路实测
    temp = sum(a["power_total_w"] for a in apps if a.get("power_total_w") is not None and not a.get("log", True))
    with hist_lock:
        hist.append((time.time(), per, dict(floor_r), max(0.0, rails - floor - tot) + temp, rails, interval))
        del hist[:-40]
        if coal:    # 每分钟日志的 app_wake 用：各应用组的空闲唤醒/秒，和全部应用组的合计
            wake_hist.append((time.time(), {k: c["idle_wakeups_s"] for k, c in coal.items() if c["log"]}, interval))
            del wake_hist[:-40]
    if coal:
        snap["system"]["groups"] = groups_summary(coal, snap["system"].get("cpu_total_pct") or 0.0)
    snap["power_split"] = {
        "rails_w": rails, "floor_w": floor, "floors": fl, "floor_src": _floor_cache["src"],
        "floor_per": dict(_floor_cache.get("per") or {}), "listed_w": tot,
        "other_w": max(0.0, rails - floor - tot),      # 页面上的“没列出的进程和内核”：分不下去的
        "unlisted_w": unlisted,                         # 对数用：只含分摊时分不下去的（和 SiLens 的“未列出”同义）
        "guard": info,
        "total_w": w["total"], "energy_since": energy_since, "by": "coalition" if coal else "fallback",
    }
