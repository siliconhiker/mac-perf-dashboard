"""整机功耗分解：启动 power_helper（不需要 root），把 SMC 的各路功率拆成几块攒成时间序列。

拆法是一棵三层的树，每一层的来源不同，页面上分开标：

    整机（实测）                    PSTR，系统总功率（和电池库仑计对得最好，见 docs/power.md“熄屏后剩下的 0.45 W”）
    ├─ 主电源轨（实测）              PMVC，约 3.8 V 的那一路，SoC、SSD、无线都从它取电
    │   ├─ 各路已测的电源轨（实测）   PP?b / PP?l / PR?? 一共 29 个；哪一路供哪个模块是按负载对出来的（推断）
    │   │   └─ 其中内存               PP4b + PP2b + PP9b，拷内存对纯计算时只有这三路跟着涨
    │   └─ 主轨其余（差值）          PMVC − 各路之和：SSD、无线、转换损耗，没有单独的传感器
    ├─ USB-C 向外供电（实测）         电池管理芯片报的各口输出功率，从主轨之外取电
    └─ 其他（主轨之外，主要是屏幕）（差值）         PSTR − PMVC − USB-C：实测只随亮度变，不随 CPU / GPU / SSD 负载变

对应关系的实验记录在 docs/power.md。
"""
import collections
import json
import os
import subprocess
import threading
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
HELPER = os.path.join(ROOT, "power_helper")
HELPER_SRC = HELPER + ".c"
CALIB_FILE = os.path.join(ROOT, "power_calib.json")
ENERGY_FILE = os.path.join(ROOT, "run", "energy.json")
HISTORY_SECONDS = 6 * 3600

# 按阶跃负载对出来的电源轨（2026-12-11，M5 MacBook Air）。没列在这里的轨合在 “rails_other” 里
RAILS = {
    "cpu_p": "PP0b",    # 1 / 4 个 P 核跑满时 3.8 / 9.8 W，电压升到 1.0 V；E 核和 GPU 负载下不动
    "cpu_e": "PPbb",    # 10 个线程跑满（6 个落在 E 核）时 1.7 W，电压 0.65 → 0.95 V；只有 P 核跑时不动
    "sram": "PP7b",     # CPU 缓存（推断，两簇共用）：电压 ≈ max(P 核, E 核) + 0.06 V，有下限；P 核空闲、E 核高频时也有 0.8–0.9 W
    "gpu": "PP1b",      # Core ML 跑在 GPU 上时 14.3 W，其他负载下停在 0.8 W
}
# 内存的电源轨。4 线程拷内存（80–104 GB/s）对 4 线程纯计算交替三轮，只有这三路跟着涨：
# PP4b（1.03–1.05 V，几乎不随负载变，像 LPDDR5X 颗粒的 VDD2H）+1.8–2.2 W，PP2b（约 0.85 V）+0.8 W，
# PP9b（0.85–0.91 V）+0.5–0.7 W。后两路分不清是颗粒还是 SoC 里的内存控制器 / 物理层，都算内存
MEM_RAILS = ("PP4b", "PP2b", "PP9b")

COLS = ["ts", "total", "main", "off",
        "cpu_p", "cpu_e", "sram", "gpu", "rails_other", "rest",
        "bright", "disk_r", "disk_w", "net",        # 亮度 0–1；磁盘读、写和网络收发，MB/s
        "ac", "gpu_model",                          # 是否接着电源；以下是 CLPC 能耗模型（芯片自报）给的功率
        "m_dram", "m_cpu", "m_ane", "m_pkg",        # m_dram = 模型的 DRAM + DCS，只用来对照
        "usb",                                      # USB-C 口向外供电
        "dram",                                     # 内存，实测的三路电源轨之和
        "mem_rd", "mem_wr",                         # 内存控制器统计的读、写带宽，GB/s（IOReport 的 DCS BW）
        "net_in", "net_out"]                        # 网络下行、上行，MB/s；net 是两者之和

history = collections.deque()
state = {"error": None, "interval": None, "rails": None}
lock = threading.Lock()


def _build():
    if os.path.exists(HELPER) and os.path.getmtime(HELPER) >= os.path.getmtime(HELPER_SRC):
        return
    subprocess.run(["clang", "-O2", "-o", HELPER, HELPER_SRC, "-framework", "CoreFoundation", "-framework", "IOKit",
                    "-framework", "CoreGraphics", "-F/System/Library/PrivateFrameworks", "-framework", "DisplayServices",
                    "-lIOReport"], check=True, capture_output=True, timeout=120)


def is_rail(key):
    return key[0] == "P" and key[1] in "PR" and key[3] in "bl" and key != "PPBR"


def split(smc, clpc=None, usb=0.0):
    """一组 SMC 读数（加上 CLPC 模型，如果有）-> 分解后的各块（W）。读不到整机或主轨就返回 None。"""
    main = smc.get("PMVC")
    # 整机一律用 PSTR。2026-12-13 用电量计的库仑计（原始剩余容量的下降 × 电压）做参照，用电池 19 分钟：
    # 电池实际放出 6.79 W，PSTR 7.10、Pb0f 7.23、PPBR 7.54。PSTR 最接近；以前用的 PPBR 高 11%，熄屏时“其他”里
    # 剩的 0.45 W 就是 PPBR 比 PSTR 多出的那一截。接电源（电池不充不放）时 PSTR 和适配器输入 PDTR 相差 0.35 W 以内。
    # 正在充电时 PSTR 包不包含充电功率没有测过
    ac = smc.get("PDTR", 0) > 0.5 or smc.get("PPBR", 0) < 0.5
    total = smc.get("PSTR", smc.get("PPBR"))
    if main is None or total is None:
        return None
    rails = {k: v for k, v in smc.items() if is_rail(k)}
    # 外设从主轨之外取电（实测：口上输出 6.1 W 时整机 − 主轨多出 6.6 W），不扣掉就会算进屏幕那一块。
    # 升压的损耗（约 0.5 W）没有读数，还留在屏幕那一块里
    usb = min(usb or 0.0, max(0.0, total - main))
    out = {"total": total, "main": main, "off": total - main - usb, "usb": usb, "ac": int(ac)}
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
    return out


def _run(interval):
    _build()
    proc = subprocess.Popen([HELPER, str(interval)], stdout=subprocess.PIPE, text=True)
    prev = None
    for line in proc.stdout:
        d = json.loads(line)
        row = dict.fromkeys(COLS)
        row["ts"] = d["ts"]
        parts = split(d["smc"], d.get("clpc"), d.get("usb_out_w"))
        if parts:
            row.update(parts)
        row["bright"] = d.get("bright")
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
            return json.load(f)
    except (OSError, ValueError):
        return None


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
        }
