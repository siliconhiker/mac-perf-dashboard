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

底数：日志（run/daily/，每分钟一行）够一天时，每一路取最近 7 天里这一簇最闲的 10% 分钟的中位数，每小时更新；
日志不够时取看板最近 30 分钟里这一路最低 5% 的读数。先试过“功率对同时在跑的核数做直线拟合、取截距”，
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
SYSTEM_ROWS = 8                                            # 表里最多列几个系统进程
energy_wh, energy_since = {}, time.time()                  # 每个 App 的累计能耗，看板重启后清零
# 每次 split 的逐 App 功耗，给 dailylog 每分钟取平均：(时间, {App 的 key: (CPU W, GPU W, ANE W)}, {底数各路 W}, 未列出 W, 四路实测 W)
hist, hist_lock = [], threading.Lock()
_floor_cache = {"ts": 0.0, "v": dict(FLOOR_DEFAULT), "src": FLOOR_DEFAULT_SRC,
                "per": {k: FLOOR_DEFAULT_SRC for k in ACTIVE_FLOOR_KEYS}}
_coal = coalition.Sampler()


def _is_idle(k, p_cores, e_cores, gpu_u, off):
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
    # rest 和 dram：要求屏幕亮着（off > 1.5 W，避免息屏低功耗拉低亮屏底数）且 CPU/GPU 均空闲（避免 VRM 负载损耗和内存流量混入）
    return ((off or 0) > 1.5 and p_cores is not None and e_cores is not None and gpu_u is not None
            and p_cores < 0.25 and e_cores < 0.90 and gpu_u < 0.12)


def _floors_from_log():
    """最近 7 天日志里，每一路只从“这一路确实空闲”的分钟里取第 25 百分位（至少 10 分钟才采信）。"""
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
            if _is_idle(k, th.get("p_cores"), th.get("e_cores"), gpu_u, pw.get("off")):
                vs.append(v)
        if len(vs) >= 10:
            vs.sort()
            out[k] = vs[len(vs) // 4]
    return out


def _floors_from_recent(now, need):
    """用内存里最近 6 小时的 5 秒点（按时间戳配对 thermal 空闲状态），每路至少 24 个真正空闲点（约 2 分钟）才采信。"""
    if not need:
        return {}
    with power.lock:
        prows = [r for r in power.history if r[0] >= now - WINDOW]
    with thermal.lock:
        trows = [r for r in thermal.history if r[0] >= now - WINDOW - 10]
    if len(prows) < 24 or len(trows) < 24:
        return {}
    ip = {k: power.COLS.index(k) for k in ("off",) + ACTIVE_FLOOR_KEYS if k in power.COLS}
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
        for k in need:
            if k not in ip:
                continue
            v = pr[ip[k]]
            if v is not None and _is_idle(k, pc, ec, gu, off):
                buckets[k].append(v)
    out = {}
    for k, vs in buckets.items():
        if len(vs) >= 24:
            vs.sort()
            out[k] = vs[len(vs) // 5]
    return out


def _floors():
    """各路的底数（W），逐路按空闲样本质量降级（绝不拿高负载样本冒充底数）：
    - log：7 天日志里这一路有 ≥10 个真正空闲的分钟；
    - recent：内存最近 6 小时里这一路有 ≥24 个真正空闲的 5 秒点（约 2 分钟）；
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
    for c in ("total", "m_cpu", "gpu_model") + RAILS:
        i = power.COLS.index(c)
        vs = [r[i] for r in rows if r[i] is not None]
        out[c] = sum(vs) / len(vs) if vs else None
    return out


def _system_row(name, c, clamp=None):
    """系统账户的应用组：做成和 App 一样的一行，页面不用另写一套。判定按应用组数据走 classify.classify_group。"""
    row = {"name": name.lstrip("· "), "key": name, "path": "", "system": True, "visible": c["visible"], "nproc": None,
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


wake_hist = []      # (时间, {应用组名: 空闲唤醒/秒})，和 hist 共用 hist_lock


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


def split(snap, interval):
    """给 snap["apps"] 每一行加上 cpu_w、gpu_w、ane_w、gpu_pct、power_total_w、power_share、energy_wh、
    cpu_model_w、gpu_model_w，再补上最费电的几个系统进程行；snap["power_split"] 放底数、未列出的部分和合计。
    在截断 App 列表之前调用，累计能耗才不漏。"""
    apps = snap["apps"]
    w, fl = _recent(interval), _floors()
    dyn = {k: max(0.0, (w[k] or 0.0) - fl[k]) if w[k] is not None else 0.0 for k in RAILS}
    dyn_cpu = dyn["cpu_p"] + dyn["cpu_e"] + dyn["sram"]
    coal, _ = _coal.sample()
    keys = {a["key"] for a in apps}
    if coal:
        sysrows = sorted((n for n in coal if n not in keys), key=lambda n: -(coal[n]["cpu_model_w"] + coal[n]["gpu_model_w"]))
        apps += [_system_row(n, coal[n], snap.get("clamp")) for n in sysrows[:SYSTEM_ROWS] if coal[n]["cpu_model_w"] + coal[n]["gpu_model_w"] > 0.001]
        apps.sort(key=lambda r: -r["cpu_pct"])      # 和 collector 一样按 CPU 排，后面截断前 60 行时系统进程行才不会被整批截掉
        den_cpu = max(sum(c["cpu_model_w"] for c in coal.values()), w["m_cpu"] or 0.0) + sum(c["ane_w"] for c in coal.values())
        den_gpu = max(sum(c["gpu_model_w"] for c in coal.values()), w["gpu_model"] or 0.0)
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
            k = dyn_cpu / den_cpu if den_cpu > 0 else 0.0     # CPU 和 ANE 共用这几路，按两者模型能耗之和分
            a["cpu_w"], a["ane_share_w"] = k * c["cpu_model_w"], k * c["ane_w"]
            a["cpu_w"] += a["ane_share_w"]
            a["gpu_w"] = dyn["gpu"] * c["gpu_model_w"] / den_gpu if den_gpu > 0 else 0.0
            # 唤醒只看空闲唤醒（把芯片从空闲叫醒的次数），按应用组算，系统进程也有；磁盘读写也按组
            a["idle_wakeups_s"], a["disk_r_mb_s"], a["disk_w_mb_s"] = c["idle_wakeups_s"], c["disk_r_mb_s"], c["disk_w_mb_s"]
            a["visible"] = c["visible"]
        elif coal:  # 这个应用组刚在当前窗口内启动（coal 还没有上一拍基线），或未归入独立组：先不重复分摊功耗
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
        energy_wh[a["name"]] = energy_wh.get(a["name"], 0.0) + a["power_total_w"] * interval / 3600
        a["energy_wh"] = energy_wh[a["name"]]
        tot += a["power_total_w"]
    rails = sum(w[k] or 0.0 for k in RAILS)
    floor = sum(min(fl[k], w[k] or 0.0) for k in RAILS)
    per = {}
    for a in apps:
        if a.get("power_total_w") is None:
            continue
        ane = a.get("ane_share_w") or 0.0
        c, g, n = per.get(a["key"], (0.0, 0.0, 0.0))
        per[a["key"]] = (c + a["cpu_w"] - ane, g + a["gpu_w"], n + ane)   # cpu_w 里含 ANE，这里拆开记
    with hist_lock:
        hist.append((time.time(), per, {k: min(fl[k], w[k] or 0.0) for k in RAILS}, max(0.0, rails - floor - tot), rails))
        del hist[:-40]
        if coal:    # 每分钟日志的 app_wake 用：各应用组的空闲唤醒/秒，和全部应用组的合计
            wake_hist.append((time.time(), {k: c["idle_wakeups_s"] for k, c in coal.items()}))
            del wake_hist[:-40]
    if coal:
        snap["system"]["groups"] = groups_summary(coal, snap["system"].get("cpu_total_pct") or 0.0)
    snap["power_split"] = {
        "rails_w": rails, "floor_w": floor, "floors": fl, "floor_src": _floor_cache["src"],
        "floor_per": dict(_floor_cache.get("per") or {}), "listed_w": tot,
        "other_w": max(0.0, rails - floor - tot),      # 没列出来的系统进程、内核、一闪而过的进程
        "total_w": w["total"], "energy_since": energy_since, "by": "coalition" if coal else "fallback",
    }
