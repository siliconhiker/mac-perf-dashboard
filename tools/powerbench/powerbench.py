#!/usr/bin/env python3
"""整机功耗实验：按固定的负载序列加负载，每秒记录各路电源轨、芯片能耗模型、频率和温度，跑完写汇总。

同一份脚本、同一份负载源码在各款芯片上跑，核数、电源轨的名字都从 chips/<id>/profile.json 和 sysctl 取，
所以 M1、M5 的结果可以直接对比。不需要 root。用法和各模式的含义见 docs/powerbench.md。

    python3 tools/powerbench/powerbench.py fullload            # CPU+GPU 同时满载
    python3 tools/powerbench/powerbench.py model --repeat 2     # 模型值和电源轨实测的对照表
    python3 tools/powerbench/powerbench.py --list               # 列出所有模式

输出在 run/powerbench/ 下：<时间>_<芯片>_<模式>.csv（逐秒，列名按 data/README.md）和同名 .md（汇总）。
"""
import argparse
import csv
import json
import os
import platform
import re
import signal
import statistics as st
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
import chips       # noqa: E402
import collector   # noqa: E402
import power       # noqa: E402
import thermal     # noqa: E402

OUT_DIR = os.path.join(ROOT, "run", "powerbench")
BIN = os.path.join(OUT_DIR, "bin")
MODEL_SRC = os.path.join(ROOT, "bench", "coreml")
LOADS = ("load_cpu", "load_mem", "load_coreml")
HW = collector.HW
N_P, N_E, N_ALL = HW["n_p"], HW["n_e"], HW["n_cpu"]
DROP = 5            # 每段去掉开头几秒再求平均（负载刚起来、传感器还没跟上）

# ---- 列（和 data/README.md 一致）----------------------------------------------
def _key(block):
    k = chips.block_keys(block)
    return k[0] if len(k) == 1 else None

K_P, K_E, K_SRAM, K_GPU, K_SSD = (_key(b) for b in ("cpu_p", "cpu_e", "sram", "gpu", "ssd"))
K_MEM = list(chips.block_keys("dram"))
K_TOTAL = chips.get("keys", "total", default=["PSTR"])[0]
K_MAIN = chips.get("keys", "main", default="PMVC")
FIXED_COLS = ["ts", "rep", "phase", "ac", "bright", "PSTR", "PMVC", "PDTR", "PPBR", "Pb0f", "PP0b", "PPbb", "PP7b", "PP1b",
              "PP4b", "PR4b", "PP2b", "PP9b", "PR6b", "VP0b", "VPbb", "VP1b", "usb_out",
              "m_cpu", "m_gpu", "m_ane", "m_dram", "m_dcs", "m_pkg"]
TAIL_COLS = ["p_freq", "e_freq", "gpu_freq", "p_busy", "e_busy", "gpu_busy", "thermal", "t_pcore", "t_skin",
             "raw_mah", "batt_v", "mem_rd", "mem_wr", "work_cpu", "work_mem", "work_ml"]
SMC_COLS = [c for c in FIXED_COLS[5:23] if c != "PR6b"]
LEVELS = {0: "Nominal", 1: "Moderate", 2: "Heavy", 3: "Trapping", 4: "Sleeping"}


def cpu_rails():
    return [k for k in (K_P, K_E, K_SRAM) if k]


# ---- 编译 ------------------------------------------------------------------
def build():
    """负载程序和模型都放在 run/powerbench/bin（不进 git），编译参数固定，两台机器一样。"""
    os.makedirs(BIN, exist_ok=True)
    power._build()
    thermal._build()
    jobs = [(["clang", "-O2", "-o", f"{BIN}/load_cpu", f"{HERE}/load_cpu.c", "-lpthread"], f"{HERE}/load_cpu.c", f"{BIN}/load_cpu"),
            (["clang", "-O2", "-o", f"{BIN}/load_mem", f"{HERE}/load_mem.c", "-lpthread"], f"{HERE}/load_mem.c", f"{BIN}/load_mem"),
            (["swiftc", "-O", "-o", f"{BIN}/load_coreml", f"{HERE}/load_coreml.swift"], f"{HERE}/load_coreml.swift", f"{BIN}/load_coreml")]
    for cmd, src, out in jobs:
        if not os.path.exists(out) or os.path.getmtime(out) < os.path.getmtime(src):
            print("编译", os.path.basename(out), flush=True)
            subprocess.run(cmd, check=True, capture_output=True)
    model = f"{BIN}/big.mlmodelc"
    if not os.path.exists(model):
        # 和 docs/microarch.md 用的同一个模型：128 通道、192×192、12 层 3×3 卷积
        print("生成 Core ML 模型", flush=True)
        # 权重是随机数：固定种子，两台机器生成的是同一个模型
        seeded = ("import random, runpy, sys; random.seed(20261213); sys.argv = sys.argv[1:]; "
                  "runpy.run_path(sys.argv[0], run_name='__main__')")
        subprocess.run([sys.executable, "-c", seeded, f"{MODEL_SRC}/make_model.py", f"{BIN}/big.mlmodel", "128", "192", "12"],
                       check=True, capture_output=True)
        # 优先用 Xcode 自带的 coremlcompiler；只装了 Command Line Tools 时退回 CoreML.framework 的 MLModel.compileModel(at:)
        rc = subprocess.run(["xcrun", "coremlcompiler", "compile", f"{BIN}/big.mlmodel", BIN], capture_output=True)
        if rc.returncode != 0 or not os.path.exists(model):
            comp_src, comp_bin = f"{BIN}/compile_ml.swift", f"{BIN}/compile_ml"
            with open(comp_src, "w") as f:
                f.write(
                    "import CoreML\nimport Foundation\n"
                    "let src = URL(fileURLWithPath: CommandLine.arguments[1])\n"
                    "let dst = URL(fileURLWithPath: CommandLine.arguments[2])\n"
                    "let tmp = try MLModel.compileModel(at: src)\n"
                    "let fm = FileManager.default\n"
                    "if fm.fileExists(atPath: dst.path) { try fm.removeItem(at: dst) }\n"
                    "try fm.moveItem(at: tmp, to: dst)\n"
                )
            subprocess.run(["swiftc", "-O", "-o", comp_bin, comp_src], check=True, capture_output=True)
            subprocess.run([comp_bin, f"{BIN}/big.mlmodel", model], check=True, capture_output=True)
    return model


# ---- 遗留进程 ----------------------------------------------------------------
def leftovers():
    """还在跑的负载程序或另一个 powerbench（不管是谁启动的，只报告，不去结束它们）。"""
    out = subprocess.run(["ps", "-Ao", "pid=,command="], capture_output=True, text=True).stdout
    mine = os.getpid()
    found = []
    for line in out.splitlines():
        pid, _, cmd = line.strip().partition(" ")
        if int(pid) == mine:
            continue
        exe = cmd.split()[0] if cmd else ""
        if os.path.basename(exe) in LOADS or ("powerbench.py" in cmd and "python" in exe):
            found.append(int(pid))
    return found


# ---- 采样 ------------------------------------------------------------------
class Sampler:
    """开两个 helper（每秒一行），加电量计（约每 5 秒一次），合成一行写进 CSV，也留一份在内存里给汇总用。"""

    def __init__(self, path, workdir):
        self.path, self.workdir = path, workdir
        self.phase, self.rep = "start", 0
        self.T, self.B = {}, {}
        self.rows = []
        self.procs = []
        self.prev_work = {}
        self.cols = None
        self.f = open(path, "w", newline="")
        self.w = csv.writer(self.f)
        self.lock = threading.Lock()
        self.first = threading.Event()
        self.tables = (HW.get("freq_p_mhz"), HW.get("freq_e_mhz"), HW.get("freq_gpu_mhz"))
        # 用电池时系统默认 10 分钟后关屏，屏幕一关整机就少约 2 W。加 -u 同时唤醒已经暗掉的屏幕，结束时随本脚本退出
        self.procs.append(subprocess.Popen(["caffeinate", "-u", "-d", "-i", "-w", str(os.getpid())]))
        for fn in (self._thermal, self._battery, self._power):
            threading.Thread(target=fn, daemon=True).start()

    def work_file(self, kind):
        return os.path.join(self.workdir, "work_" + kind)

    def _spawn(self, cmd):
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True)
        self.procs.append(p)
        return p

    @staticmethod
    def _cluster(states, table):
        idle = states[0][1]
        res = [v for _, v in states[1:]]
        act, tot = sum(res), sum(res) + idle
        if tot <= 0:
            return None, None
        busy = act / tot
        if not table or busy < 0.02:
            return None, busy
        res = res[:len(table)]
        return sum(r * f for r, f in zip(res, table)) / max(1, sum(res)) / 1000, busy

    def _thermal(self):
        pt, et, gt = self.tables
        for line in self._spawn([thermal.HELPER, "1"]).stdout:
            d = json.loads(line)
            r, s = d["res"], d["smc"]
            pf, pb = self._cluster(r["PCPU"], pt) if "PCPU" in r else (None, None)
            ef, eb = self._cluster(r["ECPU"], et) if "ECPU" in r else (None, None)
            g = r.get("GPUPH")
            gf, gb = self._cluster(g[:1 + len(gt)] if gt else g, gt) if g else (None, None)
            tp = list(thermal.pick_temps(s, "t_p").values())
            ts = list(thermal.pick_temps(s, "t_skin").values())
            self.T = dict(thermal=d["level"], p_freq=pf, e_freq=ef, gpu_freq=gf, p_busy=pb, e_busy=eb, gpu_busy=gb,
                          t_pcore=max(tp) if tp else None, t_skin=max(ts) if ts else None)

    def _battery(self):
        while True:
            o = subprocess.run(["ioreg", "-rn", "AppleSmartBattery"], capture_output=True, text=True).stdout
            m = re.search(r'"AppleRawCurrentCapacity"=(\d+)', o)
            v = re.search(r'^\s*\|\s*"Voltage" = (\d+)', o, re.M)
            a = re.search(r'^\s*\|\s*"ExternalConnected" = (\w+)', o, re.M)
            pct = re.search(r'^\s*\|\s*"CurrentCapacity" = (\d+)', o, re.M)
            self.B = dict(raw_mah=int(m.group(1)) if m else None, batt_v=int(v.group(1)) / 1000 if v else None,
                          ac=(1 if a.group(1) == "Yes" else 0) if a else None,
                          pct=int(pct.group(1)) if pct else None)
            time.sleep(5)

    def _power(self):
        for line in self._spawn([power.HELPER, "--all", "1"]).stdout:
            d = json.loads(line)
            s, c, pmp = d["smc"], d.get("clpc") or {}, d.get("pmp") or {}
            row = {k: s.get(k) for k in SMC_COLS}
            # 内存三路、SSD 轨按芯片配置取；配置里没有的列留空
            for k in ("PP4b", "PR4b", "PP2b", "PP9b"):
                row[k] = s.get(k) if k in K_MEM else None
            row["PR6b"] = s.get(K_SSD) if K_SSD == "PR6b" else None
            if not any(c.values()) if c else True:
                c = {}
            row.update({"m_" + k: c.get(k) for k in ("cpu", "gpu", "ane", "dram", "dcs", "pkg")})
            for name, watts in pmp.items():
                row["pmp_" + re.sub(r"[^0-9a-z]+", "_", name.lower()).strip("_")] = watts
            row.update(ts=round(d["ts"], 2), bright=d.get("bright"), usb_out=d.get("usb_out_w"),
                       mem_rd=d.get("mem_rd"), mem_wr=d.get("mem_wr"))
            row.update(self.T)
            row.update(self.B)
            for kind in ("cpu", "mem", "ml"):
                v = _readint(self.work_file(kind))
                prev = self.prev_work.get(kind)
                row["work_" + kind] = v - prev if (v is not None and prev is not None and v >= prev) else None
                self.prev_work[kind] = v
            with self.lock:
                row["phase"], row["rep"] = self.phase, self.rep
                if self.cols is None:
                    pmp_cols = sorted(k for k in row if k.startswith("pmp_"))
                    self.cols = FIXED_COLS + pmp_cols + TAIL_COLS
                    self.w.writerow(self.cols)
                self.w.writerow(["" if row.get(k) is None else (round(row[k], 4) if isinstance(row[k], float) else row[k])
                                 for k in self.cols])
                self.f.flush()
                self.rows.append(row)
            self.first.set()

    def set_phase(self, name, rep):
        with self.lock:
            self.phase, self.rep = name, rep
            for kind in ("cpu", "mem", "ml"):
                try:
                    os.remove(self.work_file(kind))
                except FileNotFoundError:
                    pass
            self.prev_work.clear()

    def stop(self):
        for p in self.procs:
            p.terminate()
        for p in self.procs:
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
        self.f.close()


def _readint(path):
    try:
        with open(path) as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return None


# ---- 负载和阶段 --------------------------------------------------------------
class LowBattery(Exception):
    pass


class Runner:
    def __init__(self, sampler, model, args):
        self.s, self.model, self.args = sampler, model, args
        self.loads = []
        self.log = []          # (rep, 阶段, 负载程序的输出)

    def cmd(self, kind, secs, **kw):
        w = self.s.work_file
        if kind == "cpu":
            return [f"{BIN}/load_cpu", str(kw["threads"]), str(secs), w("cpu"), kw.get("qos", "fg"), str(kw.get("count", 0))]
        if kind == "mem":
            return [f"{BIN}/load_mem", str(kw["threads"]), str(secs), w("mem"), str(kw["duty"]), str(kw.get("mb", 128))]
        if kind == "ml":
            return [f"{BIN}/load_coreml", kw["unit"], self.model, str(secs), w("ml")] + ([str(kw["count"])] if kw.get("count") else [])
        raise ValueError(kind)

    def stage(self, rep, name, secs, loads=()):
        pct = self.s.B.get("pct")
        if loads and self.args.min_battery and pct is not None and self.s.B.get("ac") == 0 and pct < self.args.min_battery:
            raise LowBattery(f"电量 {pct}%，低于 {self.args.min_battery}%，停在第 {rep} 遍 {name} 之前")
        self.s.set_phase(name, rep)
        print(time.strftime("%X"), f"第 {rep} 遍", name, f"{secs:.0f} 秒", flush=True)
        ps = [subprocess.Popen(self.cmd(kind, secs, **kw), stdout=subprocess.PIPE, text=True, start_new_session=True)
              for kind, kw in loads]
        self.loads.extend(ps)
        if not ps:
            time.sleep(secs)
        for p in ps:
            out = p.communicate()[0].strip()
            if out:
                print("  ", out, flush=True)
                self.log.append((rep, name, out))
        self.loads = [p for p in self.loads if p.poll() is None]

    def wait_cool(self, rep, minutes, temp, need_nominal=True, max_minutes=None):
        """空闲到热压力 Nominal、P 核温度低于 temp ℃ 并保持 60 秒（至少等 minutes 分钟，最多 max_minutes）。"""
        self.s.set_phase("cool", rep)
        max_minutes = max_minutes or max(minutes + 10, 10)
        t0, ok_since = time.time(), None
        print(time.strftime("%X"), f"冷却：至少 {minutes} 分钟，等热压力 Nominal 且 P 核低于 {temp} ℃", flush=True)
        while True:
            time.sleep(1)
            T = self.s.T
            ok = (T.get("thermal") == 0 or not need_nominal) and (T.get("t_pcore") or 999) < temp
            ok_since = (ok_since or time.time()) if ok else None
            el = time.time() - t0
            if el >= minutes * 60 and ok_since and time.time() - ok_since >= 60:
                break
            if el >= max_minutes * 60:
                print("   冷却超时，按当前状态开始（汇总里会注明）", flush=True)
                self.log.append((rep, "cool", "timeout"))
                break
        print(time.strftime("%X"), "冷却完成：%.0f 秒，热压力 %s，P 核 %s ℃" % (time.time() - t0, T.get("thermal"), T.get("t_pcore")), flush=True)

    def gap(self, rep, secs, temp=None, max_wait=180):
        """两段之间空闲 secs 秒；给了 temp 时再等 P 核降到 temp 以下（最多再等 max_wait 秒）。"""
        self.stage(rep, "gap", secs)
        t0 = time.time()
        while temp and (self.s.T.get("t_pcore") or 0) >= temp and time.time() - t0 < max_wait:
            time.sleep(1)

    def kill_all(self):
        for p in self.loads:
            if p.poll() is None:
                os.killpg(p.pid, signal.SIGTERM)


# ---- 模式 ------------------------------------------------------------------
# 每个阶段：(名字, 秒数, 负载列表, 校验)。校验在汇总时检查负载是否落在预期的硬件上。
def CPU(threads, **kw): return ("cpu", dict(threads=threads, **kw))
def MEM(threads, duty, **kw): return ("mem", dict(threads=threads, duty=duty, **kw))
def ML(unit, **kw): return ("ml", dict(unit=unit, **kw))

CHECK_P = {"p_busy": (">", 0.9)}
CHECK_ALL = {"p_busy": (">", 0.9), "e_busy": (">", 0.9)}
CHECK_GPU = {"gpu_busy": (">", 0.9)}
# GPU 占用的底数各台不同（后台常有零星的 GPU 活），所以 Neural Engine 段看 GPU 电源轨，不看占用
CHECK_ANE = {"m_ane": (">", 0.3), K_GPU or "PP1b": ("<", 1.5)}
CHECK_BG = {"e_busy": (">", 0.5), "p_busy": ("<", 0.3)}


def plan_fullload(r, rep):
    r.stage(rep, "idle", 30)
    r.stage(rep, "cpu", 90, [CPU(N_ALL)])
    r.stage(rep, "gap", 30)
    r.stage(rep, "gpu", 90, [ML("gpu")])
    r.stage(rep, "gap", 30)
    r.stage(rep, "cpu_gpu", 180, [CPU(N_ALL), ML("gpu")])
    r.stage(rep, "recover", 60)

def plan_model(r, rep):
    temp = r.args.gap_temp
    stages = [("idle", []), ("p1", [CPU(1)]), (f"p{N_P}", [CPU(N_P)]), ("all", [CPU(N_ALL)]),
              ("mem4", [MEM(4, 100)]), ("gpu", [ML("gpu")]), ("ane", [ML("ane")]), ("cpu_gpu", [CPU(N_ALL), ML("gpu")])]
    for name, loads in stages:
        r.gap(rep, 30, temp)
        r.stage(rep, name, 60, loads)
    r.stage(rep, "recover", 30)

def plan_pcores(r, rep):
    temp = r.args.gap_temp
    for n in range(1, N_P + 1):
        r.gap(rep, 20, temp)
        r.stage(rep, f"p{n}", 60, [CPU(n)])
    for n in range(1, N_E + 1):
        r.gap(rep, 20, temp)
        r.stage(rep, f"bg{n}", 60, [CPU(n, qos="bg")])
    r.stage(rep, "recover", 30)

def plan_coldhot(r, rep):
    r.stage(rep, "cold_idle", 30)
    r.stage(rep, "cold", 60, [CPU(N_P)])
    r.stage(rep, "heat", 300, [CPU(N_ALL), ML("gpu")])
    r.stage(rep, "hot", 60, [CPU(N_P)])
    r.stage(rep, "recover", 60)

def plan_membw(r, rep):
    for threads in (1, 4):
        for duty in (0, 25, 50, 75, 100):
            r.gap(rep, 10)
            r.stage(rep, f"m{threads}_{duty}", 20, [MEM(threads, duty)])
    r.stage(rep, "recover", 20)

def plan_perfw(r, rep):
    """固定工作量：做完同样多的活，比时间和焦耳。秒数只是上限。"""
    temp = r.args.gap_temp
    for name, loads in (("w_cpu1", [CPU(1, count=20000)]), (f"w_cpu{N_ALL}", [CPU(N_ALL, count=100000)]),
                        ("w_gpu", [ML("gpu", count=1000)]), ("w_ane", [ML("ane", count=5000)])):
        r.gap(rep, 30, temp)
        r.stage(rep, name, 600, loads)
    r.stage(rep, "recover", 30)

def plan_gpushare(r, rep):
    """CPU+GPU 同时满载时 GPU 功率低，是限功率、芯片温度，还是 Core ML 提交命令的线程抢不到核（GPU 饿着）。"""
    temp = r.args.gap_temp
    for name, loads in (("gpu", [ML("gpu")]), (f"fg{N_ALL}_gpu", [CPU(N_ALL), ML("gpu")]),
                        (f"fg{N_ALL - 2}_gpu", [CPU(N_ALL - 2), ML("gpu")]), (f"bg{N_ALL}_gpu", [CPU(N_ALL, qos="bg"), ML("gpu")])):
        r.gap(rep, 40, temp)
        r.stage(rep, name, 60, loads)
    r.stage(rep, "recover", 30)

MODES = {
    "fullload": (plan_fullload, "空闲 30 → 全核 CPU 90 → 空闲 30 → GPU 90 → 空闲 30 → CPU+GPU 180 → 恢复 60 秒", True),
    "model":    (plan_model, "测量 A：空闲、1 核、全部 P 核、全部核、4 线程拷内存、GPU、ANE、CPU+GPU，各 60 秒，比模型值和实测", True),
    "pcores":   (plan_pcores, "测量 B：1…N 个 P 核线程、1…N 个后台 QoS 线程（E 核），各 60 秒，看比值随电流、电压的变化", True),
    "coldhot":  (plan_coldhot, "测量 C：冷机 P 核满载 60 秒 → CPU+GPU 加热 300 秒 → 热机同样负载 60 秒", True),
    "membw":    (plan_membw, "内存带宽阶梯：1 线程、4 线程，拷贝占空比 0/25/50/75/100%，各 20 秒", False),
    "gpushare": (plan_gpushare, "GPU 是否被 CPU 挤得饿着：GPU 单独、全部核+GPU、留 2 个核+GPU、全部核后台 QoS+GPU，各 60 秒", True),
    "perfw":    (plan_perfw, "固定工作量：1 核、全部核、GPU、ANE 各做完同样多的活，比时间和焦耳", True),
}
CHECKS = {"cpu": CHECK_ALL, "p1": CHECK_P, f"p{N_P}": CHECK_P, "all": CHECK_ALL, "gpu": CHECK_GPU, "ane": CHECK_ANE,
          "cpu_gpu": {**CHECK_ALL, **CHECK_GPU}, "cold": CHECK_P, "hot": CHECK_P, "heat": {**CHECK_ALL, **CHECK_GPU},
          "w_cpu1": CHECK_P, f"w_cpu{N_ALL}": CHECK_ALL, "w_gpu": CHECK_GPU, "w_ane": CHECK_ANE,
          **{f"p{n}": CHECK_P for n in range(1, N_P + 1)}, **{f"bg{n}": CHECK_BG for n in range(1, N_E + 1)},
          f"fg{N_ALL}_gpu": {**CHECK_ALL}, f"fg{N_ALL - 2}_gpu": {}, f"bg{N_ALL}_gpu": {}}


# ---- 汇总 ------------------------------------------------------------------
def _f(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None

def mean(rows, k):
    v = [_f(r.get(k)) for r in rows]
    v = [x for x in v if x is not None]
    return st.mean(v) if v else None

def ssum(rows, keys):
    vals = [sum(_f(r.get(k)) or 0 for k in keys) for r in rows]
    return st.mean(vals) if vals else None

def ratio(a, b):
    return a / b if a is not None and b else None

def fmt(v, nd=2):
    return "" if v is None else (f"{v:.{nd}f}" if isinstance(v, float) else str(v))

def segments(rows):
    """按 (rep, phase) 连续切段，同名的 gap 也分开。"""
    segs, cur = [], None
    for r in rows:
        key = (r["rep"], r["phase"])
        if cur is None or cur[0] != key:
            cur = (key, [])
            segs.append(cur)
        cur[1].append(r)
    return segs

def stage_stats(name, rows):
    body = rows[DROP:] if len(rows) > DROP + 3 else rows
    cpu_sum = ssum(body, cpu_rails())
    mem_sum = ssum(body, K_MEM)
    d = dict(n=len(body), total=mean(body, K_TOTAL), peak=max((_f(r.get(K_TOTAL)) or 0) for r in body),
             main=mean(body, K_MAIN), P=mean(body, K_P), E=mean(body, K_E), sram=mean(body, K_SRAM), gpu=mean(body, K_GPU),
             mem=mem_sum, cpu=cpu_sum, vp=mean(body, "VP0b"), p_freq=mean(body, "p_freq"), e_freq=mean(body, "e_freq"),
             gpu_freq=mean(body, "gpu_freq"), t_p=mean(body, "t_pcore"),
             m_cpu=mean(body, "m_cpu"), m_gpu=mean(body, "m_gpu"), m_ane=mean(body, "m_ane"), m_pkg=mean(body, "m_pkg"),
             m_mem=ssum(body, ["m_dram", "m_dcs"]) if mean(body, "m_dram") is not None else None,
             work_cpu=mean(body, "work_cpu"), work_mem=mean(body, "work_mem"), work_ml=mean(body, "work_ml"),
             bw=ssum(body, ["mem_rd", "mem_wr"]))
    d["rest"] = d["total"] - d["main"] if d["total"] is not None and d["main"] is not None else None
    d["r_cpu"], d["r_gpu"] = ratio(d["m_cpu"], cpu_sum), ratio(d["m_gpu"], d["gpu"])
    d["r_mem"], d["r_pkg"] = ratio(d["m_mem"], mem_sum), ratio(d["m_pkg"], d["main"])
    d["i_p"] = ratio(d["P"], d["vp"])
    # 固定工作量：整段平均功率 × 负载程序自己量的用时（不按行数算，免得段首段尾不足一秒的部分算错）
    d["seconds"] = len(rows)
    d["joules"] = (mean(rows, K_TOTAL) or 0) * len(rows)
    bad = []
    for k, (op, lim) in CHECKS.get(name, {}).items():
        v = mean(body, k)
        if v is None or (op == ">" and v < lim) or (op == "<" and v > lim):
            bad.append(f"{k}={fmt(v)}")
    d["bad"] = bad
    return d

def summarize(mode, rows, meta, log, path_md):
    segs = [(k, rs) for k, rs in segments(rows) if k[1] not in ("start", "cool", "gap", "done")]
    L = [f"# {meta['chip']}：{mode}", "",
         "由 tools/powerbench/powerbench.py 生成。`m_*` 是芯片按模型算的能耗，不是实测，只作对照。", "", "## 条件", ""]
    L += [f"- {k}：{v}" for k, v in meta["cond"].items()]
    L += ["", "## 各阶段平均（W，去掉每段前 5 秒）", "",
          "| 遍 | 阶段 | 秒 | 整机 均值 / 峰值 | 主轨 | 整机−主轨 | P 核 | E 核 | 缓存 | GPU | 内存 | P 簇 GHz | GPU GHz | P 核 ℃ | 校验 |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    stats = {}
    for (rep, name), rs in segs:
        s = stage_stats(name, rs)
        stats.setdefault(name, {})[rep] = s
        L.append(f"| {rep} | {name} | {s['n']} | {fmt(s['total'])} / {fmt(s['peak'])} | {fmt(s['main'])} | {fmt(s['rest'])} | {fmt(s['P'])} | "
                 f"{fmt(s['E'])} | {fmt(s['sram'])} | {fmt(s['gpu'])} | {fmt(s['mem'])} | {fmt(s['p_freq'])} | {fmt(s['gpu_freq'], 3)} | "
                 f"{fmt(s['t_p'], 0)} | {'作废：' + ', '.join(s['bad']) if s['bad'] else '通过'} |")
    if any(s["m_cpu"] is not None for d in stats.values() for s in d.values()):
        L += ["", "## 模型值 ÷ 实测（整段平均之比）", "",
              "| 遍 | 阶段 | 模型 CPU ÷ (P+E+缓存) | 模型 GPU ÷ GPU 轨 | 模型 (DRAM+DCS) ÷ 内存三路 | 模型整包 ÷ 主轨 | 模型 ANE W |",
              "|---|---|---|---|---|---|---|"]
        for name, d in stats.items():
            for rep, s in d.items():
                L.append(f"| {rep} | {name} | {fmt(s['r_cpu'])} | {fmt(s['r_gpu'])} | {fmt(s['r_mem'])} | {fmt(s['r_pkg'])} | {fmt(s['m_ane'])} |")
    else:
        L += ["", "本机读不到 CLPC 模型值（`m_*` 全空），没有模型对照。"]
    if mode == "pcores":
        L += ["", "## P 核电源轨的电流和比值", "", "| 遍 | 阶段 | P 核 W | 电压 V | 电流 A | P 簇 GHz | 模型 CPU ÷ 实测 |", "|---|---|---|---|---|---|---|"]
        for name, d in stats.items():
            for rep, s in d.items():
                L.append(f"| {rep} | {name} | {fmt(s['P'])} | {fmt(s['vp'], 3)} | {fmt(s['i_p'])} | {fmt(s['p_freq'])} | {fmt(s['r_cpu'])} |")
    if mode == "membw":
        L += ["", "## 内存带宽阶梯", "", "| 遍 | 阶段 | 程序数的拷贝 MB/s | 控制器 读+写 GB/s | 内存三路 W | 模型 DRAM+DCS W |", "|---|---|---|---|---|---|"]
        for name, d in stats.items():
            for rep, s in d.items():
                L.append(f"| {rep} | {name} | {fmt(s['work_mem'], 0)} | {fmt(s['bw'], 1)} | {fmt(s['mem'])} | {fmt(s['m_mem'])} |")
    if mode == "gpushare":
        L += ["", "## GPU 是否被 CPU 挤得饿着", "",
              "怎么读：留 2 个核（fg…）或把计算线程设成后台 QoS（bg…）之后，GPU 的功率和每秒推理次数如果回到接近单独跑（gpu）的水平，说明全部核满载时 GPU 是被挤得饿着；如果仍然低，说明是被限了功率或温度。",
              "", "| 遍 | 组 | GPU 忙碌 | GPU 轨 W | GPU GHz | 每秒推理 | P 核 W | P 簇 GHz | P 簇忙 | E 簇忙 | P 核 ℃ |", "|---|---|---|---|---|---|---|---|---|---|---|"]
        for (rep, name), rs in segs:
            if name == "recover":
                continue
            b = rs[DROP:] if len(rs) > DROP + 3 else rs
            L.append(f"| {rep} | {name} | {fmt(mean(b, 'gpu_busy'))} | {fmt(mean(b, K_GPU))} | {fmt(mean(b, 'gpu_freq'), 3)} | {fmt(mean(b, 'work_ml'), 1)} | "
                     f"{fmt(mean(b, K_P))} | {fmt(mean(b, 'p_freq'))} | {fmt(mean(b, 'p_busy'))} | {fmt(mean(b, 'e_busy'))} | {fmt(mean(b, 't_pcore'), 0)} |")
    if mode == "perfw":
        L += ["", "## 固定工作量（焦耳 = 整段平均整机功率 × 负载程序量的用时）", "", "| 遍 | 阶段 | 用时 s | 整机焦耳 J | 平均 W |", "|---|---|---|---|---|"]
        took = {}
        for rep, name, out in log:
            m = re.search(r"seconds=([0-9.]+)", out)
            if m:
                took[(rep, name)] = max(took.get((rep, name), 0), float(m.group(1)))
        for name, d in stats.items():
            if not name.startswith("w_"):
                continue
            for rep, s in d.items():
                secs = took.get((rep, name), s["seconds"])
                w = s["joules"] / max(1, s["seconds"])
                L.append(f"| {rep} | {name} | {secs:.1f} | {w * secs:.0f} | {w:.2f} |")
    if mode == "coldhot":
        L += ["", "## 冷机和热机（只比频率相同的秒）", ""]
        for rep in sorted({k[0] for k, _ in segs}):
            cold = [r for (k, rs) in segs if k == (rep, "cold") for r in rs][DROP:]
            hot = [r for (k, rs) in segs if k == (rep, "hot") for r in rs][DROP:]
            fs = [_f(r.get("p_freq")) for r in cold if _f(r.get("p_freq"))]
            if not fs or not hot:
                continue
            f0 = st.median(fs)
            same = lambda rs: [r for r in rs if _f(r.get("p_freq")) and abs(r["p_freq"] - f0) / f0 < 0.02]
            c2, h2 = same(cold), same(hot)
            L.append(f"- 第 {rep} 遍：冷机 P 簇中位频率 {f0:.2f} GHz；频率相同的秒 冷机 {len(c2)} 个、热机 {len(h2)} 个。")
            for lab, rs in (("冷机", c2), ("热机", h2)):
                if rs:
                    L.append(f"  - {lab}：P 核 {fmt(mean(rs, 't_pcore'), 0)} ℃，三路实测 {fmt(ssum(rs, cpu_rails()))} W，"
                             f"模型 CPU {fmt(mean(rs, 'm_cpu'))} W，比值 {fmt(ratio(mean(rs, 'm_cpu'), ssum(rs, cpu_rails())))}")
    for name in ("cpu_gpu", "heat"):
        for (rep, nm), rs in segs:
            if nm != name:
                continue
            L += ["", f"## 第 {rep} 遍 {name}：每 15 秒平均", "", "| 秒 | 整机 W | P 核 | E 核 | GPU | P 簇 GHz | GPU GHz | P 核 ℃ | 表面 ℃ | 热压力 |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
            for i in range(0, len(rs), 15):
                c = rs[i:i + 15]
                L.append(f"| {i}–{i + len(c)} | {fmt(mean(c, K_TOTAL))} | {fmt(mean(c, K_P))} | {fmt(mean(c, K_E))} | {fmt(mean(c, K_GPU))} | "
                         f"{fmt(mean(c, 'p_freq'))} | {fmt(mean(c, 'gpu_freq'), 3)} | {fmt(mean(c, 't_pcore'), 0)} | {fmt(mean(c, 't_skin'), 1)} | "
                         f"{'/'.join(LEVELS.get(x, str(x)) for x in sorted({r.get('thermal') for r in c if r.get('thermal') is not None}))} |")
    L += ["", "## 热压力等级变化", ""]
    prev, t0 = None, rows[0]["ts"] if rows else 0
    for r in rows:
        lv = r.get("thermal")
        if lv is not None and lv != prev:
            if prev is not None:
                L.append(f"- 第 {r['ts'] - t0:.0f} 秒（第 {r['rep']} 遍 {r['phase']}）：{LEVELS.get(prev, prev)} → {LEVELS.get(lv, lv)}")
            prev = lv
    reps = sorted({k[0] for k, _ in segs})
    if len(reps) >= 2:
        L += ["", "## 两遍的差（第 2 遍 − 第 1 遍）", "", "| 阶段 | 整机 W | P 核 W | GPU W | 模型 CPU ÷ 实测 |", "|---|---|---|---|---|"]
        for name, d in stats.items():
            if reps[0] in d and reps[1] in d:
                a, b = d[reps[0]], d[reps[1]]
                diff = lambda k: fmt(b[k] - a[k]) if a[k] is not None and b[k] is not None else ""
                L.append(f"| {name} | {diff('total')} | {diff('P')} | {diff('gpu')} | {diff('r_cpu')} |")
    if log:
        L += ["", "## 负载程序的输出", ""] + [f"- 第 {rep} 遍 {name}：`{out}`" for rep, name, out in log]
    L += ["", f"逐秒数据在同名 .csv，列的含义见仓库的 data/README.md。确认文件里没有不想公开的信息后，复制到 data/{meta['chip_dir']}/ 下，"
          "文件名改成 <日期>_<简称>.csv / .md。"]
    with open(path_md, "w") as f:
        f.write("\n".join(L) + "\n")


# ---- 入口 ------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description="整机功耗实验（不需要 root）")
    ap.add_argument("mode", nargs="?", choices=sorted(MODES))
    ap.add_argument("--list", action="store_true", help="列出各模式")
    ap.add_argument("--repeat", type=int, default=2, help="每个模式跑几遍（默认 2）")
    ap.add_argument("--cool-min", type=float, default=15, help="开始前至少空闲几分钟（默认 15）")
    ap.add_argument("--cool-temp", type=float, default=50, help="冷却完成的 P 核温度上限，℃（默认 50）")
    ap.add_argument("--gap-temp", type=float, default=60, help="两段之间等 P 核降到这个温度以下，℃（默认 60）")
    ap.add_argument("--brightness", type=float, help="把屏幕亮度固定成这个值（0–1），结束后恢复")
    ap.add_argument("--allow-ac", action="store_true", help="接着电源也照跑（默认只警告）")
    ap.add_argument("--min-battery", type=int, default=30, help="用电池时电量低于这个百分比就停（默认 30，0 = 不管）")
    ap.add_argument("--quick", action="store_true", help="试跑：不冷却，每段缩短到 4 秒，只跑 1 遍")
    a = ap.parse_args()
    if a.list or not a.mode:
        for k, (_, desc, _) in MODES.items():
            print(f"{k:9s} {desc}")
        return
    plan, desc, needs_cool = MODES[a.mode]

    found = leftovers()
    if found:
        sys.exit(f"有负载程序或另一个 powerbench 还在跑（pid {found}），先停掉再开始。本脚本不会去结束不是自己启动的进程。")
    model = build()
    os.makedirs(OUT_DIR, exist_ok=True)
    chip = chips.PROFILE.get("id") if getattr(chips, "PROFILE", None) else (chips.PLATFORM or "unknown")
    stamp = time.strftime("%Y%m%d-%H%M")
    base = os.path.join(OUT_DIR, f"{stamp}_{chip}_{a.mode}" + ("_quick" if a.quick else ""))
    workdir = os.path.join(OUT_DIR, "work")
    os.makedirs(workdir, exist_ok=True)

    old_bright = None
    if a.brightness is not None:
        old_bright = float(subprocess.run([power.HELPER, "--brightness"], capture_output=True, text=True).stdout.strip() or "nan")
        subprocess.run([power.HELPER, "--brightness", str(a.brightness)], capture_output=True)
    else:
        print("提示：没有用 --brightness 固定亮度。用电池时请先关掉“自动调节亮度”。", flush=True)

    s = Sampler(base + ".csv", workdir)
    r = Runner(s, model, a)
    if a.quick:
        orig_stage, orig_gap = r.stage, r.gap
        r.stage = lambda rep, name, secs, loads=(): orig_stage(rep, name, min(secs, 4) if name != "gap" else 2,
                                                              [(k, {**kw, "count": 0}) for k, kw in loads])
        r.gap = lambda rep, secs, temp=None, max_wait=180: orig_gap(rep, 2)

    def bail(*_):
        r.kill_all()
        s.stop()
        sys.exit(1)
    signal.signal(signal.SIGTERM, bail)
    signal.signal(signal.SIGINT, bail)

    s.first.wait(15)
    time.sleep(6)       # 等电量计第一次读数
    ac = s.B.get("ac")
    if ac == 1:
        print("警告：接着电源。统一的测量条件是用电池，结果里会标明。", flush=True)
        if not a.allow_ac and not a.quick:
            r.kill_all(); s.stop()
            sys.exit("接着电源，没有开始。拔掉电源再跑，或加 --allow-ac。")
    cond = {
        "日期": time.strftime("%Y-%m-%d %H:%M"),
        "芯片 / 机型": f"{HW.get('chip')} / {chips.MODEL}（配置 {chip}{'，冒充' if chips.FAKED else ''}）",
        "系统": f"macOS {platform.mac_ver()[0]}",
        "核数": f"P {N_P}、E {N_E}，GPU {HW.get('gpu_cores', '?')} 核",
        "供电": "接着电源" if ac == 1 else "用电池",
        "开始时电量": f"{s.B.get('raw_mah')} mAh（原始剩余容量）",
        "屏幕亮度": f"{s.rows[-1].get('bright') if s.rows else '?'}" + ("（脚本固定）" if a.brightness is not None else "（没有固定）"),
        "负载": "tools/powerbench 的 load_cpu.c / load_mem.c / load_coreml.swift，Core ML 模型 128 通道 192×192 12 层卷积",
        "重复": f"{1 if a.quick else a.repeat} 遍",
    }
    try:
        for rep in range(1, (1 if a.quick else a.repeat) + 1):
            if needs_cool and not a.quick:
                r.wait_cool(rep, a.cool_min if rep == 1 else min(a.cool_min, 10), a.cool_temp)
            plan(r, rep)
        s.set_phase("done", 0)
        time.sleep(1.5)
    except LowBattery as e:
        stopped = str(e)
        print(stopped, flush=True)
        cond["中途停止"] = stopped
    finally:
        r.kill_all()
        s.stop()
        if old_bright is not None and old_bright == old_bright:
            subprocess.run([power.HELPER, "--brightness", str(old_bright)], capture_output=True)
    cond["结束时电量"] = f"{s.B.get('raw_mah')} mAh"
    if "中途停止" in cond:
        summarize(a.mode, s.rows, {"chip": f"{HW.get('chip')}", "chip_dir": chip, "cond": cond}, r.log, base + ".md")
        left = leftovers()
        print("遗留进程：" + (str(left) if left else "没有"))
        sys.exit(3)
    cond["机器摆放、室温、后台负载"] = "（跑的人手动补上）"
    meta = {"chip": f"{HW.get('chip')}", "chip_dir": chip, "cond": cond}
    summarize(a.mode, s.rows, meta, r.log, base + ".md")
    left = leftovers()
    print("完成。", base + ".csv", base + ".md", sep="\n  ")
    print("遗留进程：" + (str(left) if left else "没有"))


if __name__ == "__main__":
    main()
