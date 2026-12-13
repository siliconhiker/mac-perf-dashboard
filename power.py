"""整机功耗分解：启动 power_helper（不需要 root），把 SMC 的各路功率拆成几块攒成时间序列。

拆法是一棵三层的树，每一层的来源不同，页面上分开标：

    整机（实测）                    PPBR，电池放电功率
    ├─ 主电源轨（实测）              PMVC，约 3.8 V 的那一路，SoC、SSD、无线都从它取电
    │   ├─ 各路已测的电源轨（实测）   PP?b / PP?l / PR?? 一共 29 个；哪一路供哪个模块是按负载对出来的（推断）
    │   │   ├─ 其中内存               M1: PR4b + PP2b + PP9b；M5: PP4b + PP2b + PP9b
    │   │   └─ 其中 SSD (NAND)       M1: PR6b（2.59 V，持续读写 1.0–1.1 W，空闲恒 0 W）
    │   └─ 主轨其余（差值）          PMVC − 各路之和：主板/PMIC 底座、片上未单列模块（M1 可由免 root 的 PMP / Energy Counters 实时对照）、VRM 降压损耗与 SSD 控制器等
    ├─ USB-C 向外供电（实测）         电池管理芯片报的各口输出功率，从主轨之外取电
    └─ 其他（主轨之外，主要是屏幕；M1 上实测无线 BCM4378 也走这里）（差值）  整机 − PMVC − USB-C
       M1（2026-12-13 实测，2×2 对照）：双开无线空闲约 0.60 W，仅开 Wi-Fi 约 0.56 W，仅开蓝牙约 0.27 W，
       活跃下载（9.4 MB/s）约 0.88 W；主轨之外的 0% 亮度底数 1.62 W 中约 0.60 W 为无线、约 1.0 W 为面板电子。

对应关系的实验记录在 README 的“整机功耗分解”一节。
"""
import collections
import json
import os
import subprocess
import threading
import time

import collector

ROOT = os.path.dirname(os.path.abspath(__file__))
HELPER = os.path.join(ROOT, "power_helper")
HELPER_SRC = HELPER + ".c"
CALIB_FILE = os.path.join(ROOT, "power_calib.json")
ENERGY_FILE = os.path.join(ROOT, "run", "energy.json")
HISTORY_SECONDS = 6 * 3600
CHIP = collector.HW.get("chip", "")

# 按阶跃负载对出来的电源轨（M5 和 M1 MacBook Air 均已实测核对）。没列在这里的轨合在 “rails_other” 里
RAILS = {
    "cpu_p": "PP0b",    # P 核：M1 上 1 / 4 个 P 核跑满时 3.1 / 6.2 W（0.94–0.95 V）；M5 上 3.8 / 9.8 W
    "cpu_e": "PPbb",    # E 核：M1 上 4 个后台线程 0.38 W（0.67 V），8 线程跑满时 0.91 W（0.86 V）
    "sram": "PP7b",     # CPU 缓存 SRAM：M1 上空闲 0 W（0.84–1.01 V），4 核纯计算 0.50 W，流式访存 0.94–1.92 W
    "gpu": "PP1b",      # GPU：M1 上 Metal 跑满 6.06 W（0.91 V），其余负载停在 0.9–1.0 W（0.45–0.51 V）
}
if "M1" in CHIP:
    # M1（MacBookAir10,1，2026-12-13 实测）：PR6b 电压 2.59 V（NAND VCC），空闲恒 0.000 W，
    # 持续直写 2.63 GB/s 时 1.12 W，直读 2.97 GB/s 时 1.02 W；CPU/GPU 满载时恒 0 W
    RAILS["ssd"] = "PR6b"
# 内存的电源轨：
# - M1（MacBookAir10,1，2026-12-12 实测）：4 线程流式拷贝（98 GB/s）对 4 线程纯计算（CLPC CPU 功率相同，均 8.8 W），
#   M1 上没有 PP4b，LPDDR4X VDD2 对应 PR4b（1.05–1.06 V，0.03 → 1.53 W，+1.50 W，与 CLPC DRAM 增量 +1.43 W 吻合），
#   另 PP2b（0.87 V，+0.35 W）与 PP9b（0.77 V，+0.22 W）同步上涨，三路合计 +2.07 W。
# - M5：PP4b（1.03–1.05 V）+ PP2b + PP9b。
MEM_RAILS = ("PR4b", "PP2b", "PP9b") if "M1" in CHIP else ("PP4b", "PP2b", "PP9b")

COLS = ["ts", "total", "main", "off",
        "cpu_p", "cpu_e", "sram", "gpu", "rails_other", "rest",
        "bright", "disk_r", "disk_w", "net",        # 亮度 0–1；磁盘读、写和网络收发，MB/s
        "ac", "gpu_model",                          # 是否接着电源；以下是 CLPC 能耗模型（芯片自报）给的功率
        "m_dram", "m_cpu", "m_ane", "m_pkg",        # m_dram = 模型的 DRAM + DCS，只用来对照
        "usb",                                      # USB-C 口向外供电
        "dram",                                     # 内存，实测的三路电源轨之和
        "ssd",                                      # M1: PR6b（NAND 闪存 VCC，2.59 V）；其他机型 0
        "pmp_soc", "pmp_disp", "pmp_gsram", "pmp_media"]  # M1 PMP / Energy Counters 实时模型（只作对照）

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
    """一组 SMC 读数（加上 CLPC/PMP 模型，如果有）-> 分解后的各块（W）。读不到整机或主轨就返回 None。"""
    main = smc.get("PMVC")
    # 接电源判断：适配器输入 PDTR > 0.5 W（或非 M1 上 PPBR < 0.5 W）。
    # M1（MacBookAir10,1，2026-12-12 实测）上 PPBR 与 Pb0f 存在约 1.5–2.5 W 零点偏置（接电源且电池电流 0 mA 时
    # 仍读出 2.48 / 2.55 W；用电池且电量计 V×I 与 SystemLoad 为 5.23–5.37 W 时，PPBR 读 7.27 W、PSTR 读 5.30 W）。
    # 而 PSTR 在电池下与电量计吻合（差 0.07 W 以内），在接电源下与 PDTR 吻合（差 0.06 W 以内），所以 M1 统一用 PSTR。
    ac = smc.get("PDTR", 0) > 0.5 or ("M1" not in CHIP and smc.get("PPBR", 0) < 0.5)
    total = smc.get("PSTR") if (ac or "M1" in CHIP) else smc.get("PPBR")
    if main is None or total is None:
        return None
    rails = {k: v for k, v in smc.items() if is_rail(k)}
    # 外设从主轨之外取电（实测：口上输出 6.1 W 时整机 − 主轨多出 6.6 W），不扣掉就会算进屏幕那一块。
    # 升压的损耗（约 0.5 W）没有读数，还留在屏幕那一块里
    usb = min(usb or 0.0, max(0.0, total - main))
    out = {"total": total, "main": main, "off": total - main - usb, "usb": usb, "ac": int(ac), "ssd": 0.0}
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
        # PMP / Energy Counters（M1 上免 root 实时更新，片上模型值，只用来对照解释主轨其余）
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
        if prev:
            mb = d["dt"] * 1e6
            row["disk_r"] = max(0, d["disk_r"] - prev["disk_r"]) / mb
            row["disk_w"] = max(0, d["disk_w"] - prev["disk_w"]) / mb
            # 网卡的计数器是 32 位的，按模 2^32 求差
            row["net"] = (((d["net_in"] - prev["net_in"]) % 2**32) + ((d["net_out"] - prev["net_out"]) % 2**32)) / mb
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
    try:
        with open(CALIB_FILE) as f:
            c = json.load(f)
    except (OSError, ValueError):
        return None
    # 旧版未写 chip 字段的标定文件来自 M5 MacBook Air；换了机型就不用，免得屏幕估算失真
    if CHIP and c.get("chip", "Apple M5") != CHIP:
        return None
    return c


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
            "pmp": state["pmp"], "chip": CHIP,
        }
