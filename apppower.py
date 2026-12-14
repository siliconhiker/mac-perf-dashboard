"""把实测的 P 核、E 核、CPU 缓存、GPU 电源轨功率分到各个 App 头上。

每一路电源轨 = 底数 + 动态部分：
- 四路：P 核、E 核、CPU 缓存（PP7b，按两个簇的合计时间分）、GPU
- 底数：这一簇不干活也在耗的电（漏电、时钟、保持电压），关掉哪个 App 都省不下来，单独成一行
- 动态部分 = 实测功率 − 底数：
  CPU（P 核 + E 核 + 缓存三路的动态部分合在一起）按模型比例分：这个 App 的内核记账能耗 ÷ CLPC 模型的 CPU 总能耗；
  模型能区分 P 核、E 核和频率，比按时间分细。读不到 CLPC 时退回按时间分。
  GPU 按时间分：这个 App 占 GPU 的时间 ÷ 所有进程占 GPU 的时间
所以一个 App 分到的功耗，大致就是“关掉它能省多少电”。各 App + 系统进程 + 底数 = 四路实测之和。

底数不是常数（温度越高漏电越大），每分钟从看板最近 30 分钟的历史里重新取：这一路最低 5% 的读数。
先试过“功率对同时在跑的核数做直线拟合、取截距”，M5 上截距全是负的：簇空闲时基本断电，
功率在接近 0 个核时掉得比直线快，所以改用低分位数。历史太少时用 FLOOR_DEFAULT。

内核给每个进程记的 CPU 能耗（XNU 的 recount 记账，按芯片能耗模型算，不是实测）留作对照：cpu_model_w。
"""
import time

import attrib
import power
import thermal

WINDOW = 1800
FLOOR_DEFAULT = {"cpu_p": 0.03, "cpu_e": 0.03, "sram": 0.05, "gpu": 0.0}   # 历史不够时用（M5 空闲时的量级：空闲的簇基本断电）
RAILS = ("cpu_p", "cpu_e", "sram", "gpu")
energy_wh, energy_since = {}, time.time()                    # 每个 App 的累计能耗，看板重启后清零
_floor_cache = {"ts": 0.0, "v": dict(FLOOR_DEFAULT), "n": 0}


def _floors():
    """四路的底数（W）：最近 30 分钟里这一路最低 5% 的读数。60 秒内复用上一次的结果。"""
    now = time.time()
    if now - _floor_cache["ts"] < 60:
        return _floor_cache["v"]
    with power.lock:
        prows = [r for r in power.history if r[0] >= now - WINDOW]
    out = dict(_floor_cache["v"])
    for rail in RAILS:
        i = power.COLS.index(rail)
        vs = sorted(r[i] for r in prows if r[i] is not None)
        if len(vs) >= 60:
            out[rail] = vs[len(vs) // 20]
    _floor_cache.update(ts=now, v=out, n=len(prows))
    return out


def _recent(sec):
    now = time.time()
    with power.lock:
        rows = [r for r in power.history if r[0] >= now - sec]
    out = {}
    for c in ("total", "m_cpu") + RAILS:
        i = power.COLS.index(c)
        vs = [r[i] for r in rows if r[i] is not None]
        out[c] = sum(vs) / len(vs) if vs else None
    return out


def split(snap, interval):
    """给 snap["apps"] 里每个 App 加上 gpu_pct、cpu_w、gpu_w、power_total_w、power_share、energy_wh、cpu_model_w，
    并在 snap["power_split"] 里放底数、系统进程和 App 合计。在截断 App 列表之前调用，累计能耗才不漏。"""
    apps, cores = snap["apps"], snap["system"]["cores"]
    w, fl = _recent(interval), _floors()
    # 整簇所有进程（含系统进程、内核）在核上的时间，单位和 App 的 CPU % 一样：100 = 一个核跑满
    busy = {"P": 100 * sum(c["util"] for c in cores if c["kind"] == "P"),
            "E": 100 * sum(c["util"] for c in cores if c["kind"] == "E")}
    dyn = {k: max(0.0, (w[k] or 0.0) - fl[k]) if w[k] is not None else 0.0 for k in RAILS}
    gpu = attrib.recent_gpu(interval)
    gsum = sum(gpu.values())
    # CPU 按模型比例分：分子是内核给这个 App 记的 CPU 能耗（rusage 的 energy_nj，按模型算），
    # 分母是 CLPC 模型给整个 CPU 的能耗（含系统进程、内核）。两者都是模型，只用来定比例，瓦数用实测。
    # 各 App 的模型值加起来超过 CLPC 总数时按合计归一；读不到 CLPC 时退回按时间分。
    dyn_cpu = dyn["cpu_p"] + dyn["cpu_e"] + dyn["sram"]
    m_sum = sum(a.get("power_w") or 0.0 for a in apps)
    m_den = max(w["m_cpu"] or 0.0, m_sum)
    tot_apps = 0.0
    for a in apps:
        p_pct = a.get("p_cpu_pct") or 0.0
        e_pct = max(0.0, a["cpu_pct"] - p_pct)
        g = gpu.get(a["key"], 0.0) + (gpu.get(a["name"], 0.0) if a["name"] != a["key"] else 0.0)
        a["cpu_model_w"] = a.get("power_w")
        if m_den > 0:
            a["cpu_w"] = dyn_cpu * (a.get("power_w") or 0.0) / m_den
        else:
            a["cpu_w"] = (dyn["cpu_p"] * min(1.0, p_pct / busy["P"]) if busy["P"] > 0 else 0.0) + \
                         (dyn["cpu_e"] * min(1.0, e_pct / busy["E"]) if busy["E"] > 0 else 0.0) + \
                         (dyn["sram"] * min(1.0, (p_pct + e_pct) / (busy["P"] + busy["E"])) if busy["P"] + busy["E"] > 0 else 0.0)
        a["gpu_pct"] = g
        a["gpu_w"] = dyn["gpu"] * g / gsum if gsum > 0 else 0.0
        a["power_total_w"] = a["cpu_w"] + a["gpu_w"]
        a["power_share"] = a["power_total_w"] / w["total"] if w["total"] else None
        energy_wh[a["name"]] = energy_wh.get(a["name"], 0.0) + a["power_total_w"] * interval / 3600
        a["energy_wh"] = energy_wh[a["name"]]
        tot_apps += a["power_total_w"]
    rails = sum(w[k] or 0.0 for k in RAILS)
    floor = sum(min(fl[k], w[k] or 0.0) for k in RAILS)
    snap["power_split"] = {
        "rails_w": rails, "floor_w": floor, "floors": fl, "apps_w": tot_apps,
        "system_w": max(0.0, rails - floor - tot_apps),       # 系统进程、内核、一闪而过的进程分到的动态部分
        "total_w": w["total"], "energy_since": energy_since, "cpu_by": "model" if m_den > 0 else "time",
    }
