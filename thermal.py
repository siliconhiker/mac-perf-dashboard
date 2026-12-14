"""散热与降频：启动 thermal_helper（不需要 root），把它每个周期的一行输出攒成时间序列。

主信号是热压力等级，也就是 `powermetrics` 的 “Current pressure level” 的来源。频率、功率、
温度是用来解释“等级变了之后发生了什么”的旁证。历史留在后端内存里，页面没开着的时候也在记；
等级的每一次变化另外追加到 run/thermal_events.jsonl，重启后还能看到之前什么时候热过。
"""
import collections
import json
import os
import plistlib
import subprocess
import threading
import time

import chips
import collector

ROOT = os.path.dirname(os.path.abspath(__file__))
HELPER = os.path.join(ROOT, "thermal_helper")
HELPER_SRC = HELPER + ".c"
EVENTS_FILE = os.path.join(ROOT, "run", "thermal_events.jsonl")

# 取值来自 SDK 的 libkern/OSThermalNotification.h（macOS 分支）
LEVELS = ["Nominal", "Moderate", "Heavy", "Trapping", "Sleeping"]
HISTORY_SECONDS = 6 * 3600

# 历史里每个点是一个定长数组，列的含义在这里；页面按列名取数。
COLS = ["ts", "level",
        "p_ghz", "p_cap", "p_busy",     # 簇里有核在跑时的平均频率、用到的最高档、有核在跑的时间比例
        "e_ghz", "e_cap", "e_busy",
        "p_cores", "e_cores",           # 平均同时有几个核在跑
        "t_p", "t_e", "t_skin", "t_palm", "t_batt",
        "w_sys", "w_p", "w_e",
        "gpu_busy", "gpu_ghz", "gpu_use",
        "t_gpu", "t_ane"]                   # GPU、ANE 管芯附近的传感器（每组最大值）   # GPU 不在关断档的时间比例、这段时间的平均频率、按最高频率折算的使用率

# SMC 的温度键没有官方文档。分组只按键名的前缀，每组取最大值；页面上会把键名原样标出来。
TEMPS = {
    "t_p": lambda k: k.startswith("Tp"),                    # P 核附近的管芯传感器，负载一上来几秒内就跟着变
    "t_e": lambda k: k.startswith("Te"),
    "t_skin": lambda k: k in ("TVS0", "TVS1"),              # 见 docs/thermal.md：变化慢，离开 Nominal 时在 42–45 ℃
    "t_palm": lambda k: k in ("Ts0P", "Ts1P"),
    "t_batt": lambda k: len(k) == 4 and k.startswith("TB") and k.endswith("T"),
    # 2026-12-14 在 M5 上对出来：Core ML 跑在 GPU 上 40 秒，Tg* 升得最多（+39 ℃）；跑在 ANE 上，Ta* 升得最多（+51 ℃）
    "t_gpu": lambda k: k.startswith("Tg"),
    "t_ane": lambda k: k.startswith("Ta"),
}

# M1（T8103，macOS 27）上同一颗片上传感器会成组出现 *a/*b/*x/*z 四个键：*a 与 IOHID MTR 传感器读数一致，
# *b 和 *z 则额外叠加了 +7 到 +20 ℃ 的固定热点裕量（连断电归零的 Ta1a=0 也会在 Ta1z 读出 16 ℃）。
# 检测到同一组内存在成对的 *a 与 *z 时只取 *a，避免把偏置算进真实温度。
_DIE_GROUPS = {"t_p", "t_e", "t_ane"}
_M1_PALM_FALLBACK = ("TPSP", "TCHP", "TIOP")


def pick_temps(smc, name, hid_gpu=None):
    """按分组从 SMC 字典里挑出有效温度键 -> {键名: 温度 ℃}。"""
    pick = TEMPS[name]
    matched = [k for k in smc if pick(k)]
    if name in _DIE_GROUPS and matched:
        prefixes_a = {k[:3] for k in matched if len(k) == 4 and k[3] == "a"}
        prefixes_z = {k[:3] for k in matched if len(k) == 4 and k[3] == "z"}
        if prefixes_a & prefixes_z:
            matched = [k for k in matched if len(k) == 4 and k[3] == "a"]
    vals = {k: smc[k] for k in matched if 1 < smc[k] < 150}
    if not vals and name == "t_gpu" and hid_gpu is not None and 1 < hid_gpu < 150:
        vals = {"HID_GPU": hid_gpu}
    if not vals and name == "t_palm":
        vals = {k: smc[k] for k in _M1_PALM_FALLBACK if k in smc and 1 < smc[k] < 150}
    return vals

history = collections.deque()
events = []                      # [{"ts", "from", "to"}]，最近的在后
state = {"error": None, "interval": None, "detail": None}
lock = threading.Lock()


def _build():
    if os.path.exists(HELPER) and os.path.getmtime(HELPER) >= os.path.getmtime(HELPER_SRC):
        return
    subprocess.run(["clang", "-O2", "-o", HELPER, HELPER_SRC, "-framework", "CoreFoundation",
                    "-framework", "IOKit", "-lIOReport"], check=True, capture_output=True, timeout=120)


def _cluster(states, table_mhz):
    """一个簇在各调频档位上的停留时间 -> (平均频率 GHz, 用到的最高档 GHz, 有核在跑的时间比例)。

    states 的第一项是 IDLE，后面按 V0、V1…从低到高排，和 ioreg 里读出的档位表一一对应。
    档位数对不上（换了机型）就不给频率，只给占用。
    """
    idle, res = states[0][1], [v for _, v in states[1:]]
    active = sum(res)
    total = idle + active
    if total <= 0:
        return None, None, None
    busy = active / total
    if not table_mhz or len(table_mhz) != len(res) or busy < 0.02:
        return None, None, busy          # 几乎没在跑的时候平均频率只是噪声，留空
    mean = sum(r * f for r, f in zip(res, table_mhz)) / active / 1000
    # “用到的最高档”要求至少占运行时间的 2%，免得偶尔蹭一下最高档就算数
    cap = max((f for r, f in zip(res, table_mhz) if r >= 0.02 * active), default=None)
    return mean, cap and cap / 1000, busy


class _Energy:
    """可读进程的能耗增量，拆成 P 核和 E 核两部分（rusage 的 ri_energy_nj / ri_penergy_nj）。

    IOReport 里各簇的能耗计数器在本机不带 root 是冻结的，所以用这个代替。读不到的进程
    （其他用户的，约三成）和内核不在里面，数会偏小。
    """

    def __init__(self):
        self.prev = None

    def sample(self):
        cur = {}
        for pid in collector.list_pids():
            ru = collector.rusage(pid)
            if ru is not None:
                cur[(pid, ru.proc_start_abstime)] = (ru.energy_nj, ru.penergy_nj)
        out = None
        if self.prev is not None:
            total = p = 0
            for key, (e, pe) in cur.items():
                e0, pe0 = self.prev.get(key, (0, 0))       # 新出现的进程，累计值整份算进这个周期
                total += max(0, e - e0)
                p += max(0, pe - pe0)
            out = (p / 1e9, max(0, total - p) / 1e9)
        self.prev = cur
        return out


def _load_events():
    try:
        with open(EVENTS_FILE) as f:
            return [json.loads(line) for line in f.readlines()[-200:] if line.strip()]
    except (OSError, ValueError):
        return []


def _record(prev_level, level, ts):
    ev = {"ts": ts, "from": prev_level, "to": level}
    events.append(ev)
    del events[:-200]
    try:
        with open(EVENTS_FILE, "a") as f:
            f.write(json.dumps(ev) + "\n")
    except OSError:
        pass


def _run(interval):
    _build()
    proc = subprocess.Popen([HELPER, str(interval)], stdout=subprocess.PIPE, text=True)
    energy = _Energy()
    energy.sample()
    hw = collector.HW
    power_total_keys = chips.get("keys", "total", default=["PSTR", "PPBR"])
    tables = {"P": hw.get("freq_p_mhz"), "E": hw.get("freq_e_mhz")}
    gtab = hw.get("freq_gpu_mhz")
    # 上次运行记下的最后一个等级。停机期间等级变了的话，第一个点就能补记一笔（时间只能记成现在）
    prev_level = events[-1]["to"] if events else None
    for line in proc.stdout:
        d = json.loads(line)
        dt = d["dt"] or interval
        row = dict.fromkeys(COLS)
        row["ts"], row["level"] = d["ts"], d["level"]
        for kind, chan in (("P", "PCPU"), ("E", "ECPU")):
            if chan in d["res"]:
                k = kind.lower()
                row[k + "_ghz"], row[k + "_cap"], row[k + "_busy"] = _cluster(d["res"][chan], tables[kind])
                # 每个核一个通道，名字是簇的通道名加核的序号。各核不空闲的时间比例加起来就是平均在跑的核数
                cores = [v for name, v in d["res"].items() if name.startswith(chan) and name[len(chan):].isdigit()]
                if cores:
                    row[k + "_cores"] = sum(1 - st[0][1] / max(1, sum(x for _, x in st)) for st in cores)
        g = d["res"].get("GPUPH")
        if g and gtab:
            # GPUPH 有 OFF 加 P1–P15，本机的表只有 12 档，多出来的几档从来没停留过，截掉
            states = g[:1 + len(gtab)] if all(v == 0 for _, v in g[1 + len(gtab):]) else g
            row["gpu_ghz"], _, row["gpu_busy"] = _cluster(states, gtab)
            if row["gpu_busy"] is not None:
                # 使用率 = 忙的时间比例 × 平均频率 / 最高频率，也就是“相当于满频跑了多少时间”
                row["gpu_use"] = row["gpu_busy"] * (row["gpu_ghz"] or gtab[0] / 1000) / (gtab[-1] / 1000)
        smc = d["smc"]
        hid_gpu = d.get("hid_gpu")
        groups = {}
        for name in TEMPS:
            # 没接上的传感器读出来是 0 或负数
            vals = pick_temps(smc, name, hid_gpu=hid_gpu)
            groups[name] = vals
            row[name] = max(vals.values()) if vals else None
        # 和功耗分解用同一个“整机”，读哪个键由芯片配置定（见 power.py）
        row["w_sys"] = next((smc[k] for k in power_total_keys if k in smc), None)
        e = energy.sample()
        if e:
            row["w_p"], row["w_e"] = e[0] / dt, e[1] / dt
        with lock:
            # 每次变化都记一笔，包括回到 Nominal。从没记录过的话，第一个点没有“之前”可比
            if prev_level is not None and d["level"] is not None and d["level"] != prev_level:
                _record(prev_level, d["level"], d["ts"])
            if d["level"] is not None:
                prev_level = d["level"]
            history.append([row[c] if not isinstance(row[c], float) else round(row[c], 3) for c in COLS])
            while history and history[0][0] < d["ts"] - HISTORY_SECONDS:
                history.popleft()
            state["detail"] = {"temps": groups}
            state["error"] = None
    raise RuntimeError(f"thermal_helper 退出了（返回码 {proc.wait()}）")


def _loop(interval):
    while True:
        try:
            _run(interval)
        except Exception as e:      # 编译失败、helper 崩溃都带到页面上，过一会儿再试
            with lock:
                state["error"] = repr(e)
        time.sleep(30)


def start(interval):
    state["interval"] = interval
    events.extend(_load_events())
    threading.Thread(target=_loop, args=(interval,), daemon=True).start()


CLAMP_SECONDS = 60


def clamp_state(rows, e_floor, n_e, min_seconds=CLAMP_SECONDS):
    """系统是否处在“性能被钳制”的状态：P 簇整簇不用，E 簇有活干却一直停在最低档。

    平时 P 簇也会停几秒，E 簇没活干时也在最低档。所以分两步：先往回找“P 簇平均不到 0.05 个核
    在跑、E 簇用到的最高档就是档位表最低档”连续成立的那一段，要够 min_seconds；再要求最近
    min_seconds 里 E 簇平均至少有 1 个核在跑，也就是有活干却不升频（本机 6 小时的历史里，
    平时只有 0.5 个核在跑时 E 簇每 5 秒也都会离开最低档）。返回 None 或
    {"since", "e_ghz", "e_cores"}，since 是那一段的开头。
    """
    c = {n: i for i, n in enumerate(COLS)}
    run = []
    for r in reversed(rows):
        if not ((r[c["p_cores"]] or 0) < 0.05 and r[c["e_cap"]] is not None and r[c["e_cap"]] <= e_floor * 1.01):
            break
        run.append(r)
    if not run or run[0][0] - run[-1][0] < min_seconds:
        return None
    recent = [r[c["e_cores"]] or 0 for r in run if r[0] >= run[0][0] - min_seconds]
    e_cores = sum(recent) / len(recent)
    if e_cores < 1.0:
        return None
    return {"since": run[-1][0], "e_ghz": e_floor, "e_cores": e_cores}


def clamp():
    floor = min(collector.HW.get("freq_e_mhz") or [0]) / 1000
    if not floor:
        return None
    with lock:
        return clamp_state(list(history), floor, collector.N_E)


_batt = {"ts": 0.0, "v": None}
_health_cache = {"ts": 0.0, "v": None}


def _battery_health_pct():
    """系统设置“电池健康”的最大容量百分比（system_profiler SPPowerDataType）；每小时查一次。

    ioreg 里的 MaxCapacity 在 Apple Silicon 上固定是 100（CurrentCapacity 的分母），不是电池健康度。
    """
    if time.time() - _health_cache["ts"] < 3600 and _health_cache["v"] is not None:
        return _health_cache["v"]
    pct = None
    try:
        out = subprocess.run(["system_profiler", "-json", "SPPowerDataType"], capture_output=True, text=True, timeout=10).stdout
        for item in json.loads(out).get("SPPowerDataType", []):
            mc = (item.get("sppower_battery_health_info") or {}).get("sppower_battery_health_maximum_capacity", "")
            if isinstance(mc, str) and mc.rstrip("%").isdigit():
                pct = int(mc.rstrip("%"))
                break
    except Exception:
        pass
    _health_cache.update(ts=time.time(), v=pct)
    return pct


def battery():
    """电池管理芯片报的电量。剩余能量 = 剩余容量 (mAh) × 电池电压 (mV)，不需要 root。读一次约 30 ms，缓存 15 秒。"""
    if time.time() - _batt["ts"] < 15:
        return _batt["v"]
    v = None
    try:
        out = subprocess.run(["ioreg", "-rn", "AppleSmartBattery", "-a"], capture_output=True, timeout=5).stdout
        b = plistlib.loads(out)[0]
        bd = b.get("BatteryData") or {}
        mah = b.get("AppleRawCurrentCapacity") or bd.get("AppleRawCurrentCapacity")
        # 剩余能量 = 剩余容量 × 标称电压（额定 Wh ÷ 设计容量，M5 Air 是 53.8 Wh ÷ 4629 mAh ≈ 11.62 V）。
        # 不用实时电压：锂电电压随放电一路往下掉，80% 时约 12.6 V，乘上去会把剩余能量高估约一成（满电算出 58 Wh，超过额定）。
        # 标称电压是整段放电的平均电压，电量高时略偏高（约 +3%），够用。读不到额定值时退回实时电压
        rated, design = chips.get("batteryRatedWh", default=None), bd.get("DesignCapacity") or b.get("DesignCapacity")
        mv = 1000 * rated * 1000 / design if rated and design else (b.get("AppleRawBatteryVoltage") or b.get("Voltage"))
        ttl = b.get("AvgTimeToEmpty")
        full_mah = bd.get("FullChargeCapacity") or b.get("AppleRawMaxCapacity")
        health = _battery_health_pct()
        if health is None:
            health = round(100 * full_mah / design) if (full_mah and design) else b.get("MaxCapacity")
        v = {"percent": b.get("CurrentCapacity"),
             "wh": mah * mv / 1e6 if mah and mv else None,
             "external": bool(b.get("ExternalConnected")), "charging": bool(b.get("IsCharging")),
             "os_minutes": ttl if ttl and 0 < ttl < 3600 else None,
             # 健康度：系统设置“最大容量”用的那个百分比；另给满充容量和设计容量，方便自己算
             "health": health, "cycles": b.get("CycleCount"), "cycles_design": b.get("DesignCycleCount9C"),
             "full_mah": full_mah, "design_mah": design}  # 系统自己的估计。65535 表示没有，刚唤醒时也会给出六万多分钟这样的数
    except Exception:
        pass
    _batt.update(ts=time.time(), v=v)
    return v


def payload(since=0.0):
    """since 之后的点。页面第一次要全部，之后每次只要新增的那几个。"""
    with lock:
        return {
            "cols": COLS, "levels": LEVELS,
            "rows": [r for r in history if r[0] > since],
            "events": events[-50:], "battery": battery(),
            "interval": state["interval"], "error": state["error"], "detail": state["detail"],
            "hw": {"n_p": collector.N_P, "n_e": collector.N_E,
                   "p_max_ghz": max(collector.HW.get("freq_p_mhz") or [0]) / 1000,
                   "e_max_ghz": max(collector.HW.get("freq_e_mhz") or [0]) / 1000,
                   "gpu_max_ghz": max(collector.HW.get("freq_gpu_mhz") or [0]) / 1000},
        }
