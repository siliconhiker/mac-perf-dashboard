"""整机功耗分解：启动 power_helper（不需要 root），把 SMC 的各路功率拆成几块攒成时间序列。

拆法是一棵树，每一层的来源不同，页面上分开标：

    整机（实测）                    系统总功率，读哪个键由芯片配置定（M1、M5 都是 PSTR）
    ├─ 主电源轨（实测）              PMVC，约 3.8 V 的那一路
    │   ├─ 各路已测的电源轨（实测）   PP?b / PP?l / PR??；哪一路供哪个模块是按负载对出来的（推断），记在芯片配置的 blocks 里
    │   └─ 主轨其余（差值）          PMVC − 各路之和
    ├─ USB-C 向外供电（实测）         电池管理芯片报的各口输出功率，从主轨之外取电
    └─ 其他（差值）                  整机 − PMVC − USB-C

和芯片有关的东西（哪个键是 P 核、内存是哪几路、有没有 SSD 轨、屏幕标定）都在 chips/<id>/profile.json 里，见 chips.py。
没有配置的芯片只给整机、主轨和各路电源轨的原始读数，不归到部件。实验记录在 docs/power.md，怎么给新芯片写配置在 docs/porting.md。
"""
import collections
import json
import os
import subprocess
import threading
import time

import chips

ROOT = os.path.dirname(os.path.abspath(__file__))
HELPER = os.path.join(ROOT, "power_helper")
HELPER_SRC = HELPER + ".c"
CALIB_FILE = os.path.join(ROOT, "run", "power_calib.json")       # 本机自己跑 power_calib.py 的结果；没有就用配置里带的
ENERGY_FILE = os.path.join(ROOT, "run", "energy.json")
HISTORY_SECONDS = 6 * 3600

# 电源轨和部件的对应关系来自芯片配置（按阶跃负载对出来的，依据写在配置每一块的 note 里）。
# 没列在这里的轨合在 “rails_other” 里；没有配置时 RAILS、MEM_RAILS 都是空的，所有轨都进 rails_other
RAILS = {b: chips.block_keys(b)[0] for b in ("cpu_p", "cpu_e", "sram", "gpu", "ssd") if len(chips.block_keys(b)) == 1}
MEM_RAILS = tuple(chips.block_keys("dram"))
TOTAL_KEYS = chips.get("keys", "total", default=["PSTR", "PPBR"])
MAIN_KEY = chips.get("keys", "main", default="PMVC")
AC_KEY = chips.get("keys", "acInput", default="PDTR")
BATT_KEY = chips.get("keys", "battery", default="PPBR")
# 有的机器接着电源时适配器输入读数会短暂是 0，这时靠“电池放电功率很小”补判；M1 上这个键有 2 W 上下的零点偏置，不能这么用
AC_BATT_BELOW = chips.get("acDetect", "batteryBelowWatts")

COLS = ["ts", "total", "main", "off",
        "cpu_p", "cpu_e", "sram", "gpu", "rails_other", "rest",
        "bright", "disk_r", "disk_w", "net",        # 亮度 0–1；磁盘读、写和网络收发，MB/s
        "ac", "gpu_model",                          # 是否接着电源；以下是 CLPC 能耗模型（芯片自报）给的功率
        "m_dram", "m_cpu", "m_ane", "m_pkg",        # m_dram = 模型的 DRAM + DCS，只用来对照
        "usb",                                      # USB-C 口向外供电
        "dram",                                     # 内存，实测的三路电源轨之和
        "mem_rd", "mem_wr",                         # 内存控制器统计的读、写带宽，GB/s（IOReport 的 DCS BW）
        "net_in", "net_out",                        # 网络下行、上行，MB/s；net 是两者之和
        "ssd",                                      # SSD 闪存的电源轨（配置里有 ssd 这一块的芯片才有，M1 是 PR6b）
        "pmp_soc", "pmp_disp", "pmp_gsram", "pmp_media",  # 片上各域的能耗模型（IOReport PMP / Energy Counters，M1 上不带 root 是活的），只作对照
        "ac_in",                                    # 适配器输入功率（PDTR，充电时包含进电池的功率，用于估算输入与充电转换损耗）
        "screen_on",                                # 有没有一块屏醒着（内置屏或外接屏），1 / 0。底数判“屏幕亮着”用它
        "dt"]                                       # 这个点覆盖的秒数
# 各款芯片用同一套列。改列不会丢历史：5 秒点只在内存里，每分钟日志按列名存

history = collections.deque()
state = {"error": None, "interval": None, "rails": None, "pmp": None}
lock = threading.Lock()


def _build():
    if os.path.exists(HELPER) and os.path.getmtime(HELPER) >= os.path.getmtime(HELPER_SRC):
        return
    subprocess.run(["clang", "-O2", "-o", HELPER, HELPER_SRC, "-framework", "CoreFoundation", "-framework", "IOKit",
                    "-framework", "CoreGraphics", "-F/System/Library/PrivateFrameworks", "-framework", "DisplayServices",
                    "-lIOReport"], check=True, capture_output=True, timeout=120)


def is_rail(key):
    return key[0] == "P" and key[1] in "PR" and key[3] in "bl" and key != "PPBR"


def split(smc, clpc=None, usb=0.0, pmp=None):
    """一组 SMC 读数（加上 CLPC、PMP 模型，如果有）-> 分解后的各块（W）。读不到整机或主轨就返回 None。"""
    main = smc.get(MAIN_KEY)
    # 整机读哪个键由配置定，依据在各芯片配置的 notes.total 里（M5：拿电量计的库仑计对过，PSTR 最接近；
    # M1：PPBR 有零点偏置，PSTR 和电量计、适配器输入都对得上）。接电源（电池不充不放）时 PSTR 是适配器输入一侧的数。
    # 正在充电时没有系统地测过
    ac_in = smc.get(AC_KEY, 0.0) or 0.0
    ac = ac_in > 0.5 or (AC_BATT_BELOW is not None and smc.get(BATT_KEY, 0) < AC_BATT_BELOW)
    total = next((smc[k] for k in TOTAL_KEYS if k in smc), None)
    if total is None:
        return None
    if main is None:
        # 没有主电源轨这个键的机器（没有配置的芯片可能遇到）：只给整机，页面上不画分解
        return {"total": total, "ac": int(ac), "ac_in": ac_in, "usb": usb or 0.0}
    rails = {k: v for k, v in smc.items() if is_rail(k)}
    # 外设从主轨之外取电（实测：口上输出 6.1 W 时整机 − 主轨多出 6.6 W），不扣掉就会算进屏幕那一块。
    # 升压的损耗（约 0.5 W）没有读数，还留在屏幕那一块里
    usb = min(usb or 0.0, max(0.0, total - main))
    out = {"total": total, "main": main, "off": total - main - usb, "usb": usb, "ac": int(ac), "ac_in": ac_in}
    if "ssd" not in RAILS:
        out["ssd"] = 0.0
    for name, key in RAILS.items():
        out[name] = rails.get(key, 0.0)
    out["dram"] = sum(rails.get(k, 0.0) for k in MEM_RAILS)
    named = set(RAILS.values()) | set(MEM_RAILS)
    out["rails_other"] = sum(v for k, v in rails.items() if k not in named)
    out["rest"] = main - sum(rails.values())
    if clpc:
        # 芯片自报的能耗模型只放着对照，不参与分解。以前内存用的是模型值、从主轨其余里扣，
        # 而它实际走的三路轨已经算在各路之和里，等于算了两遍
        out.update(gpu_model=clpc.get("gpu"), m_cpu=clpc.get("cpu"), m_ane=clpc.get("ane"), m_pkg=clpc.get("pkg"),
                   m_dram=clpc.get("dram", 0.0) + clpc.get("dcs", 0.0))
    if pmp and any(v > 0 for v in pmp.values()):
        # 片上各域的能耗模型，只用来对照解释“主轨其余”。通道名按 M1 上看到的写；别的芯片没有这些通道时这几列是空的
        out.update(
            pmp_soc=pmp.get("SOC_REST", 0.0) + pmp.get("SOC_AON", 0.0),
            pmp_disp=pmp.get("DISP", 0.0) + pmp.get("DISPX", 0.0),
            pmp_gsram=pmp.get("GPU SRAM", 0.0),
            pmp_media=pmp.get("AVE", 0.0) + pmp.get("VDEC", 0.0) + pmp.get("ISP", 0.0) + pmp.get("MSR", 0.0),
        )
    return out


def _run(interval):
    _build()
    proc = subprocess.Popen([HELPER, str(interval)], stdout=subprocess.PIPE, text=True)
    prev = None
    for line in proc.stdout:
        d = json.loads(line)
        row = dict.fromkeys(COLS)
        row["ts"] = d["ts"]
        pmp = d.get("pmp")
        parts = split(d["smc"], d.get("clpc"), d.get("usb_out_w"), pmp)
        if parts:
            row.update(parts)
        row["bright"] = d.get("bright")
        row["screen_on"] = d.get("screen_on")
        row["dt"] = d.get("dt")
        if prev:
            mb = d["dt"] * 1e6
            row["disk_r"] = max(0, d["disk_r"] - prev["disk_r"]) / mb
            row["disk_w"] = max(0, d["disk_w"] - prev["disk_w"]) / mb
            # 网卡的计数器是 32 位的，按模 2^32 求差
            row["net_in"] = ((d["net_in"] - prev["net_in"]) % 2**32) / mb
            row["net_out"] = ((d["net_out"] - prev["net_out"]) % 2**32) / mb
            row["net"] = row["net_in"] + row["net_out"]
        row["mem_rd"], row["mem_wr"] = d.get("mem_rd"), d.get("mem_wr")
        prev = d
        with lock:
            history.append([round(row[c], 3) if isinstance(row[c], float) else row[c] for c in COLS])
            while history and history[0][0] < d["ts"] - HISTORY_SECONDS:
                history.popleft()
            # 每一路轨的当前读数原样带给页面，“其他已测电源轨”展开后按键名列出来
            state["rails"] = {k: round(v, 3) for k, v in d["smc"].items()}
            state["pmp"] = {k: round(v, 4) for k, v in pmp.items()} if pmp and any(v > 0 for v in pmp.values()) else None
            state["error"] = None
    raise RuntimeError(f"power_helper 退出了（返回码 {proc.wait()}）")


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
    threading.Thread(target=_loop, args=(interval,), daemon=True).start()


def _calib():
    """屏幕标定曲线：本机自己跑过 power_calib.py 就用那份（要是这台机器的），否则用配置里这个机型的那条。

    换了机型就不用：屏幕不一样，曲线对不上，宁可不显示估算。
    """
    try:
        with open(CALIB_FILE) as f:
            c = json.load(f)
        if c.get("platform") == chips.PLATFORM and c.get("model") == chips.MODEL:
            c["source"] = "local"
            return c
    except (OSError, ValueError):
        pass
    c = chips.get("screen", chips.MODEL)
    return dict(c, source="profile") if c else None


def _profile():
    """配置里页面要用的那部分。没有配置返回 None。"""
    if not chips.PROFILE:
        return None
    keep = ("id", "name", "verifiedOn", "keys", "blocks", "notes", "ui", "acInputLoss", "usbBoostLossWatts",
            "restBaseWatts", "totalUncertaintyWatts", "peaks")
    return {k: chips.PROFILE[k] for k in keep if k in chips.PROFILE}


def _energy():
    """`sudo ./power_helper --energy run/energy.json` 写出的 IOReport 能耗模型。没在跑就是 None。"""
    try:
        if time.time() - os.path.getmtime(ENERGY_FILE) > 60:
            return None
        with open(ENERGY_FILE) as f:
            e = json.load(f)
    except (OSError, ValueError):
        return None
    w = e.get("watts", {})
    # 不带 root 时除了 GPU Energy 全是 0。带 root 之后如果还是这样，说明 root 也读不到，照实显示
    e["frozen"] = not any(v > 0 for k, v in w.items() if k != "GPU Energy")
    return e


def payload(since=0.0):
    with lock:
        return {
            "cols": COLS, "rows": [r for r in history if r[0] > since],
            "interval": state["interval"], "error": state["error"], "rails": state["rails"],
            "rail_keys": RAILS, "mem_keys": MEM_RAILS, "calib": _calib(), "energy": _energy(),
            "pmp": state["pmp"], "chip": chips.info(), "profile": _profile(),
            "keys": {"total": TOTAL_KEYS, "main": MAIN_KEY},
        }
