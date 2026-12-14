#!/usr/bin/env python3
"""本地看板后端：python3 server.py [--port 8765] [--interval 30] [--thermal-interval 5]

只用标准库。采样线程每个周期出一份快照，HTTP 端只读最新的那份。
"""
import argparse
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import appinfo
import attrib
import dailylog
import chips
import persist
import collector
import power
import thermal
from classify import classify, verdict_help

ROOT = os.path.dirname(os.path.abspath(__file__))
PMU_FILE = os.path.join(ROOT, "run", "pmu.json")
# 一次误预测损失的周期数，用 bench/bench.c 在本机实测：随机分支与可预测分支的周期差 ÷ 误预测次数
# 每款芯片的数在配置里（M5：P 18、E 14；M1：P 14、E 16）。没有配置的芯片没有实测值，Top-Down 里不折算“误预测”那一份
BRANCH_PENALTY = chips.get("branchPenalty")

os.makedirs(os.path.dirname(PMU_FILE), exist_ok=True)
latest = {"ready": False}
lock = threading.Lock()

BENCH_DIR = os.path.join(ROOT, "bench")
# 基准结果是每台机器自己的数。仓库里带的参考结果在 chips/<id>/bench/ 下（在配置验证过的那台机器上测的）；
# 页面上点“重新测量”得到的本机结果写到 run/bench/，有就优先用
LOCAL_BENCH = os.path.join(ROOT, "run", "bench")
MEMBENCH_JSON = os.path.join(LOCAL_BENCH, "membench.json")


def _bench_file(name):
    """某个基准结果文件：本机测过的优先，否则用配置里带的参考结果，都没有返回 None。"""
    local = os.path.join(LOCAL_BENCH, name)
    return local if os.path.exists(local) else chips.data_file(os.path.join("bench", name))
membench_state = {"running": False, "error": None}


def _bench(name, flags=()):
    """编译（如有必要）并运行 bench/ 下的一个基准，返回它输出的 JSON。"""
    import subprocess
    exe, src = os.path.join(BENCH_DIR, name), os.path.join(BENCH_DIR, name + ".c")
    if not os.path.exists(exe) or os.path.getmtime(exe) < os.path.getmtime(src):
        subprocess.run(["clang", "-O3", "-o", exe, src, *flags], check=True, capture_output=True, timeout=120)
    return json.loads(subprocess.run([exe], check=True, capture_output=True, text=True, timeout=600).stdout)


def run_membench():
    """内存延时、带宽和并发访存（MLP）三个基准一起跑，约 1.5 分钟，期间会占满 CPU 并用掉约 2 GB 内存。"""
    try:
        data = _bench("membench", ["-framework", "CoreFoundation", "-lIOReport"])
        mlp = _bench("mlp")
        # MLP 另存一份，/api/mlp 读它；也放进 membench.json，页面重新测量后一次就能拿到
        os.makedirs(LOCAL_BENCH, exist_ok=True)
        with open(os.path.join(LOCAL_BENCH, "mlp.json"), "w") as f:
            json.dump(mlp, f)
        data["mlp"] = mlp
        data["ts"] = time.time()
        with open(MEMBENCH_JSON + ".tmp", "w") as f:
            json.dump(data, f)
        os.replace(MEMBENCH_JSON + ".tmp", MEMBENCH_JSON)
        membench_state["error"] = None
    except Exception as e:
        membench_state["error"] = repr(e)
    finally:
        membench_state["running"] = False




def _window(rows):
    """从“两次 miss 隔 N 条指令”的数据里找乱序窗口：返回 (还能重叠的最大 N, 已经明显串行的最小 N)。"""
    rows = sorted(rows, key=lambda r: r["n"])
    if len(rows) < 8:
        return None
    med3 = lambda xs, i: sorted(xs[max(0, i - 1): i + 2])[len(xs[max(0, i - 1): i + 2]) // 2]
    miss = [r["miss_cycles"] for r in rows]
    miss = [med3(miss, i) for i in range(len(miss))]          # 三点中值，去掉单个毛刺
    t = sorted(m - r["hit_cycles"] for m, r in zip(miss[:8], rows[:8]))[4]   # 一次 miss 的周期数
    # 两次 miss 串行时一轮至少要 2 次 miss 的时间，所以明显不到 2 倍就一定还在重叠；
    # 反过来，扣掉填充指令自身的耗时后还多出半次 miss 以上，就算已经串行。
    # 填充指令太多时它自己的耗时盖过了 miss，两种情况分不开，那时只报下限。
    lo = None
    for m, r in zip(miss, rows):
        if (m - r["hit_cycles"] - t) / t > 0.5:
            return [lo, r["n"]]
        if m < 1.9 * t:
            lo = r["n"]
    return [lo, None]


def uarch_payload():
    path = _bench_file("uarch.json")
    try:
        with open(path) as f:
            raw = json.load(f)
    except (OSError, ValueError, TypeError):
        return {"result": None}
    out = {}
    for k in ("P", "E"):
        c = {r["test"]: r["ipc"] for r in raw["throughput"] if r["cluster"] == k}
        for fill in ("add", "nop"):
            c["win_" + fill] = _window([r for r in raw["window"] if r["cluster"] == k and r["filler"] == fill])
        c["mispredict"] = BRANCH_PENALTY[k] if BRANCH_PENALTY else None
        out[k] = c
    return {"result": out, "ts": os.path.getmtime(path)}


def membench_payload():
    path = _bench_file("membench.json")
    try:
        with open(path) as f:
            data = json.load(f)
        data.setdefault("ts", os.path.getmtime(path))
        data["local"] = path.startswith(LOCAL_BENCH)      # 是本机测的，还是配置里带的参考结果
    except (OSError, ValueError, TypeError):
        data = None
    return {"result": data, **membench_state}


def read_pmu(interval):
    """读 root helper 写出的每核计数增量，按 E/P 簇汇总成 top-down 指标。"""
    try:
        if time.time() - os.path.getmtime(PMU_FILE) > max(5.0, 3 * interval):
            return None
        with open(PMU_FILE) as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return None
    ev = raw["events"]
    clusters = {}
    for i, row in enumerate(raw["cpus"]):
        kind = "E" if i < collector.N_E else "P"
        acc = clusters.setdefault(kind, dict.fromkeys(ev, 0))
        for name, v in zip(ev, row):
            acc[name] += v
    out = {}
    for kind, c in clusters.items():
        cyc, ins = c.get("FIXED_CYCLES", 0), c.get("FIXED_INSTRUCTIONS", 0)
        if cyc < 1e6 or ins < 1e6:
            continue
        fe = c.get("ARM_STALL_FRONTEND", 0) / cyc
        be = c.get("ARM_STALL_BACKEND", 0) / cyc
        # 没有实测过误预测代价的芯片按 0 算：那一份会留在“前端 / 后端停顿”里，不单列
        bad = c.get("BRANCH_MISPRED_NONSPEC", 0) * (BRANCH_PENALTY[kind] if BRANCH_PENALTY else 0) / cyc
        over = fe + be + bad
        if over > 1:   # 三种停顿的口径有重叠，超过 1 时按比例压回去
            fe, be, bad = fe / over, be / over, bad / over
        # 整簇读数恰好为 0 说明这个事件在该簇没有实现（实测 E 核的 PL2_CACHE_MISS_LD 恒为 0），显示为缺失
        mpki = lambda k: 1000 * c[k] / ins if c.get(k) else None
        out[kind] = {
            "ipc": ins / cyc,
            "frontend": fe, "backend": be, "bad_spec": bad,
            "retiring": max(0.0, 1 - fe - be - bad),
            "l1d_mpki": mpki("L1D_CACHE_MISS_LD"), "l2_mpki": mpki("PL2_CACHE_MISS_LD"),
            "dtlb_mpki": mpki("L1D_TLB_MISS"), "l2tlb_mpki": mpki("L2_TLB_MISS_DATA"),
            "l1i_mpki": mpki("L1I_CACHE_MISS_DEMAND"), "br_mpki": mpki("BRANCH_MISPRED_NONSPEC"),
        }
    return out or None


# 每个 App 的累计能耗（Wh），从看板启动或 App 第一次出现时开始累加，看板重启后清零
energy_wh, energy_since = {}, time.time()


def _recent_power(sec):
    """功耗分解最近 sec 秒的平均：整机（PSTR）和 GPU 电源轨，W。"""
    t1 = time.time()
    ti, gi = power.COLS.index("total"), power.COLS.index("gpu")
    with power.lock:
        rows = [r for r in power.history if r[0] >= t1 - sec]
    avg = lambda i: (sum(r[i] for r in rows if r[i] is not None) / max(1, sum(r[i] is not None for r in rows))) if rows else None
    return avg(ti), avg(gi)


def app_power(apps, interval):
    """给每个 App 加上 GPU 占用、功耗和累计能耗。

    功耗 = CPU 部分 + GPU 部分：
    - CPU：内核给这个 App 的进程记的能耗（XNU 的 recount 记账，按芯片能耗模型，不是实测）
    - GPU：实测的 GPU 电源轨功率，按各进程占 GPU 时间的比例分给它（GPU 空闲时的底数也一起分掉）
    占整机 = 功耗 ÷ 同一时段整机 PSTR。累计能耗把每个采样周期的功耗乘以周期长度加起来。
    """
    gpu = attrib.recent_gpu(interval)
    gsum = sum(gpu.values())
    total_w, gpu_w = _recent_power(interval)
    for a in apps:
        g = gpu.get(a["key"], 0.0) + (gpu.get(a["name"], 0.0) if a["name"] != a["key"] else 0.0)
        a["gpu_pct"] = g
        a["gpu_w"] = gpu_w * g / gsum if gpu_w and gsum > 0 else 0.0
        a["power_total_w"] = a["power_w"] + a["gpu_w"]
        a["power_share"] = a["power_total_w"] / total_w if total_w else None
        energy_wh[a["name"]] = energy_wh.get(a["name"], 0.0) + a["power_total_w"] * interval / 3600
        a["energy_wh"] = energy_wh[a["name"]]


def loop(interval):
    global latest
    sampler = collector.Sampler()
    sampler.sample()
    first = True
    while True:
        # 启动后的第一份数据只等 3 秒，免得页面空着等一整个窗口；之后按设定的间隔
        time.sleep(min(3.0, interval) if first else interval)
        first = False
        try:
            snap = sampler.sample()
            pressure = snap["system"]["mem"]["pressure_level"]
            clamp = thermal.clamp()
            snap["clamp"] = clamp
            for app in snap["apps"]:
                app["verdict"], app["tone"], app["why"] = classify(app, pressure, clamp)
            app_power(snap["apps"], interval)    # 在截断之前算，累计能耗才不漏掉排在后面的 App
            # 列表按 CPU 排好了。在 P 核上唤醒多的 App 的 CPU 占用不一定高，单独保留前 20 个，免得被截掉
            wakers = {id(a) for a in sorted(snap["apps"], key=lambda a: -a["p_wakeups_s"])[:20] if a["p_wakeups_s"] >= 0.5}
            kept = [a for a in snap["apps"] if a["cpu_pct"] >= 0.05 or a["mem_gb"] >= 0.1 or id(a) in wakers]
            snap["apps"] = [a for i, a in enumerate(kept) if i < 60 or id(a) in wakers]
            budget = 40         # 每个采样周期最多新查 40 个，免得第一次把采样线程卡住；查过的走缓存
            for rank, app in enumerate(snap["apps"]):
                key = app.pop("key")
                path = app.pop("path")
                ck = (key.lstrip("· "), path)
                if ck not in appinfo._cache:
                    # 只给排在前面、页面上会显示的行查说明。后面那些多是一闪而过的系统小进程，
                    # 每个新名字都要起一次 man，累计下来比采样本身还费 CPU
                    if budget == 0 or (rank >= 35 and id(app) not in wakers):
                        continue
                    budget -= 1
                info = appinfo.describe(*ck)
                app["info"] = info
                # 行内显示名：我们自己起的别名优先，其次是包里的本地化名称
                if app["name"] == key and info["display"]:
                    app["name"] = info["display"]
                if app["name"] != key and not key.startswith("· "):
                    app["proc_name"] = key      # 行里同时给出原来的包名，方便和活动监视器对上
            attrib.record_cpu(time.time(), snap["apps"], snap["system"].get("cpu_unattributed_pct"))
            snap["pmu"] = read_pmu(interval)
            snap["hw"] = collector.HW
            snap["interval"] = interval
            snap["energy_since"] = energy_since
            snap["verdicts"] = verdict_help()
            snap["ready"] = True
            with lock:
                latest = snap
        except Exception as e:  # 采样线程不能死，错误带到页面上
            with lock:
                latest = {"ready": False, "error": repr(e)}


def index_page():
    """页面 = static/index.html 加上两处按芯片填的内容：

    - “性能剖析”里系统架构、内存基准那两节的图文。每款芯片各写各的，在 chips/<id>/perf.html；没有配置的芯片用
      static/perf-generic.html，里面只有哪款芯片都能测的图表。
    - 一小段脚本，把认出的芯片和配置里页面要用的部分交给页面（window.CHIP），页面一加载就能用，不用等第一次取数。
    """
    with open(os.path.join(ROOT, "static", "index.html"), encoding="utf-8") as f:
        html = f.read()
    try:
        with open(chips.data_file("perf.html") or os.path.join(ROOT, "static", "perf-generic.html"), encoding="utf-8") as f:
            perf = f.read()
    except OSError:
        perf = ""
    boot = json.dumps({"info": chips.info(), "profile": power._profile()}, ensure_ascii=False).replace("</", "<\\/")
    html = html.replace("<!--CHIP_PERF-->", perf).replace("<!--CHIP_BOOT-->", f"<script>window.CHIP = {boot};</script>")
    return html.encode("utf-8")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/api/snapshot"):
            with lock:
                body = json.dumps(latest).encode()
            ctype = "application/json"
        elif self.path.startswith("/api/thermal"):
            try:
                since = float(parse_qs(urlparse(self.path).query).get("since", ["0"])[0])
            except ValueError:
                since = 0.0
            body = json.dumps(thermal.payload(since)).encode()
            ctype = "application/json"
        elif self.path.startswith("/api/power"):
            try:
                since = float(parse_qs(urlparse(self.path).query).get("since", ["0"])[0])
            except ValueError:
                since = 0.0
            body = json.dumps(power.payload(since)).encode()
            ctype = "application/json"
        elif self.path.startswith("/api/attrib"):
            # 功耗跳变归因：?b0=&b1=&a0=&a1=，基线和对比段的起止时间（Unix 秒）
            q = parse_qs(urlparse(self.path).query)
            try:
                b0, b1, a0, a1 = (float(q[k][0]) for k in ("b0", "b1", "a0", "a1"))
            except (KeyError, ValueError):
                self.send_error(400)
                return
            p = power.payload()
            body = json.dumps(attrib.compare(b0, b1, a0, a1, p["rows"], p["cols"])).encode()
            ctype = "application/json"
        elif self.path.startswith("/api/uarch"):
            body = json.dumps(uarch_payload()).encode()
            ctype = "application/json"
        elif self.path.startswith("/api/mlp"):
            # bench/mlp.c 的结果。手动跑：cd bench && clang -O3 -o mlp mlp.c && ./mlp > ../run/bench/mlp.json
            try:
                with open(_bench_file("mlp.json"), "rb") as f:
                    body = f.read()
            except (OSError, TypeError):
                body = b'{"rows":[]}'
            ctype = "application/json"
        elif self.path.startswith("/api/membench"):
            body = json.dumps(membench_payload()).encode()
            ctype = "application/json"
        elif self.path in ("/", "/index.html"):
            body = index_page()
            ctype = "text/html; charset=utf-8"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        # 只有一个写操作：启动内存基准。服务只监听 127.0.0.1，并且要求请求来自本页面。
        if self.path != "/api/membench/run" or self.headers.get("X-Requested-By") != "dashboard":
            self.send_error(404)
            return
        if not membench_state["running"]:
            membench_state["running"] = True
            threading.Thread(target=run_membench, daemon=True).start()
        body = json.dumps(membench_payload()).encode()
        self.send_response(202)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--interval", type=float, default=30.0)
    ap.add_argument("--thermal-interval", type=float, default=5.0, help="散热面板的采样间隔（秒）")
    args = ap.parse_args()
    # 重启前攒下的曲线和逐进程历史从 run/ 读回来，之后每分钟存一次，退出时再存一次
    persist.register("thermal_history.json", thermal.history, thermal.lock, lambda r: r[0], thermal.HISTORY_SECONDS, thermal.COLS)
    persist.register("power_history.json", power.history, power.lock, lambda r: r[0], power.HISTORY_SECONDS, power.COLS)
    persist.register("cpu_history.json", attrib.cpu_hist, attrib.lock, lambda r: r[0], attrib.HISTORY_SECONDS)
    persist.register("gpu_history.json", attrib.gpu_hist, attrib.lock, lambda r: r[0], attrib.HISTORY_SECONDS)
    persist.start()
    import atexit, signal
    atexit.register(persist.save_all)
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))      # kill 的时候也走 atexit
    thermal.start(args.thermal_interval)
    power.start(args.thermal_interval)
    attrib.start(args.thermal_interval)         # 逐进程的 GPU 时间，和功耗用同一个间隔      # 和散热面板用同一个间隔，两张图的时间轴对得上
    dailylog.start()                            # 每分钟一行的日常用电日志，写到 run/daily/，保留 30 天
    threading.Thread(target=loop, args=(args.interval,), daemon=True).start()
    print(f"看板: http://127.0.0.1:{args.port}  （Ctrl-C 退出）")
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
