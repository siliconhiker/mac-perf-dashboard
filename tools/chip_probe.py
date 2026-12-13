#!/usr/bin/env python3
"""给一款还没有配置的芯片找“哪一路电源轨给哪个部件供电”：python3 tools/chip_probe.py [--no-disk] [--gpu-cmd "命令"]

做法和 docs/power.md 里记的一样：每秒记下所有 P 开头的 SMC 功率键，依次只加一种负载（只跑 P 核、只跑 E 核、
拷内存、读写磁盘），看哪一路跟着动。苹果没有公开这些键的含义，所以每款芯片、每个机型都要这样对一遍。

约 3 分钟。期间会占满 CPU，磁盘那两段会在 run/ 下反复写一个 2 GB 的临时文件，一共约写 18 GB（--no-disk 跳过）。
最好用电池、拔掉外设、关掉别的程序再跑，否则别的负载会混进来。

输出：
- 终端里一张表：每个阶段相对空闲多出来的功率，只列变化明显的键，并给出它猜的对应关系。
- run/chip_probe.json：全部原始数据。请别人帮忙适配时把它附上，里面只有读数。
- chips/<平台名>/profile.json：一份草稿（已经有配置时不覆盖）。核对方法见 docs/porting.md。

GPU 没有通用的加载办法：想对 GPU 那一路，用 --gpu-cmd 给一条能让 GPU 跑满的命令（比如一个 Metal 基准程序），
脚本会在那一段替你启动、结束时停掉。
"""
import argparse
import fcntl
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import chips            # noqa: E402
import collector        # noqa: E402
import power            # noqa: E402

SETTLE = 5              # 每段开头这几秒不计：负载刚起来，SMC 的读数还没稳
WRITE_BPS = 1e9         # 写磁盘那一段的限速，一次探测大约写 10–20 GB
SPIN = "while True: pass"
COPY = "a = bytearray(1 << 28)\nwhile True: b = bytes(a)"
RAIL = re.compile(r"^P[PR].[bl]$")


def spawn(code, n=1, background=False):
    """起 n 个跑 code 的 Python 进程。background=True 用后台 QoS，调度器只会把它们放在 E 核上。"""
    cmd = (["taskpolicy", "-b"] if background else []) + [sys.executable, "-c", code]
    return [subprocess.Popen(cmd) for _ in range(n)]


def disk_load(path, write, seconds):
    """绕过文件缓存直接读写，让 SSD 真的在干活。"""
    buf = os.urandom(8 << 20)
    size = 2 << 30
    fd = os.open(path, (os.O_WRONLY | os.O_CREAT) if write else os.O_RDONLY)
    fcntl.fcntl(fd, fcntl.F_NOCACHE, 1)
    t0, done = time.time(), 0
    while time.time() - t0 < seconds:
        if write:
            if done and done % size == 0:
                os.lseek(fd, 0, 0)
            os.write(fd, buf)
            done += len(buf)
            ahead = done / WRITE_BPS - (time.time() - t0)       # 限速：SSD 那一路有没有读数，1 GB/s 就看得出来，不必全速磨盘
            if ahead > 0:
                time.sleep(ahead)
        else:
            b = os.read(fd, 8 << 20)
            if not b:
                os.lseek(fd, 0, 0)
                continue
            done += len(b)
    if write:
        os.fsync(fd)
    os.close(fd)
    return done / (time.time() - t0) / 1e6


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--seconds", type=float, default=18.0, help="每个阶段的时长")
    ap.add_argument("--no-disk", action="store_true", help="不做磁盘读写那两段")
    ap.add_argument("--gpu-cmd", help="一条能让 GPU 跑满的命令，脚本在 GPU 那一段启动它")
    args = ap.parse_args()

    hw = collector.HW
    n_p, n_e = hw.get("n_p", 4), hw.get("n_e", 4)
    power._build()
    helper = subprocess.Popen([power.HELPER, "--all", "1"], stdout=subprocess.PIPE, text=True)
    os.makedirs(os.path.join(ROOT, "run"), exist_ok=True)
    tmp = os.path.join(ROOT, "run", "chip_probe.bin")

    phases = [("idle", "空闲", None), ("p1", "1 个 P 核", lambda: spawn(SPIN, 1)),
              ("pall", f"{n_p} 个 P 核", lambda: spawn(SPIN, n_p)),
              ("e", f"{n_e} 个后台线程（只在 E 核）", lambda: spawn(SPIN, n_e, background=True)),
              ("mem", "拷内存（1 个进程）", lambda: spawn(COPY, 1))]
    if args.gpu_cmd:
        phases.append(("gpu", "GPU（你给的命令）", lambda: [subprocess.Popen(args.gpu_cmd, shell=True)]))
    if not args.no_disk:
        phases += [("dwrite", "写磁盘", "write"), ("dread", "读磁盘", "read")]
    phases.append(("idle2", "空闲（收尾）", None))

    samples = {}            # 阶段 -> [一行 SMC 读数, ...]
    rates = {}
    import threading
    cur = {"phase": None, "t0": 0.0}

    def reader():
        for line in helper.stdout:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if cur["phase"] and d["ts"] - cur["t0"] >= SETTLE:
                samples.setdefault(cur["phase"], []).append(d["smc"])
    threading.Thread(target=reader, daemon=True).start()

    print(f"芯片 {chips.BRAND}（平台 {chips.PLATFORM}，机型 {chips.MODEL}），{n_p} 个 P 核、{n_e} 个 E 核。"
          f"共 {len(phases)} 段，每段 {args.seconds:.0f} 秒。", flush=True)
    try:
        for key, label, load in phases:
            print(f"  {label} …", flush=True)
            cur.update(phase=key, t0=time.time())
            procs = []
            if callable(load):
                procs = load()
                time.sleep(args.seconds)
            elif load in ("write", "read"):
                rates[key] = disk_load(tmp, load == "write", args.seconds)
            else:
                time.sleep(args.seconds)
            cur["phase"] = None
            for p in procs:
                p.kill()
            time.sleep(3)       # 让上一段的负载退干净
    finally:
        helper.kill()
        if os.path.exists(tmp):
            os.unlink(tmp)

    mean = lambda rows, k: sum(r.get(k, 0.0) for r in rows) / len(rows) if rows else 0.0
    keys = sorted(k for k in samples.get("idle", [{}])[0] if k[0] == "P")
    idle = {k: (mean(samples.get("idle", []), k) + mean(samples.get("idle2", []), k)) / 2 for k in keys}
    delta = {ph: {k: mean(samples.get(ph, []), k) - idle[k] for k in keys} for ph, _, _ in phases}
    order = [ph for ph, _, _ in phases if ph not in ("idle", "idle2")]

    moved = [k for k in keys if any(abs(delta[ph][k]) > 0.15 for ph in order)]
    print("\n相对空闲多出来的功率（W），只列变化超过 0.15 W 的键：")
    print("  键      空闲   " + "".join(f"{ph:>8}" for ph in order))
    for k in sorted(moved, key=lambda k: -max(abs(delta[ph][k]) for ph in order)):
        print(f"  {k:<6}{idle[k]:7.2f}  " + "".join(f"{delta[ph][k]:+8.2f}" for ph in order))
    for ph, r in rates.items():
        print(f"  {'写' if ph == 'dwrite' else '读'}磁盘的速率约 {r:.0f} MB/s")

    # ---- 猜对应关系。只在各路电源轨（PP?b / PP?l / PR??）里找；整机、主轨这类总量不算 ----
    rails = [k for k in keys if RAIL.match(k) and k != "PPBR"]
    best = lambda ph, among: max(among, key=lambda k: delta[ph][k], default=None)
    guess, notes = {}, []
    cpu_p = best("pall", rails)
    if cpu_p and delta["pall"][cpu_p] > 1.0:
        guess["cpu_p"] = [cpu_p]
        notes.append(f"P 核：{cpu_p}（1 个 / {n_p} 个 P 核跑满时 {delta['p1'][cpu_p]:+.1f} / {delta['pall'][cpu_p]:+.1f} W）")
    cpu_e = best("e", [k for k in rails if k != cpu_p])
    if cpu_e and delta["e"][cpu_e] > 0.15:
        guess["cpu_e"] = [cpu_e]
        notes.append(f"E 核：{cpu_e}（{n_e} 个后台线程时 {delta['e'][cpu_e]:+.2f} W）")
    taken = {cpu_p, cpu_e}
    # 内存：拷内存时比单个 P 核空转时多涨的那几路（拷内存本身也占着一个 P 核）
    dram = [k for k in rails if k not in taken and delta["mem"][k] - max(0.0, delta["p1"][k]) > 0.15]
    dram.sort(key=lambda k: -(delta["mem"][k] - max(0.0, delta["p1"][k])))
    if dram:
        guess["dram"] = dram[:3]
        notes.append("内存：" + "、".join(f"{k}（拷内存比 1 个 P 核空转多 {delta['mem'][k] - max(0.0, delta['p1'][k]):+.2f} W）" for k in dram[:3]))
    taken |= set(dram[:3])
    # 缓存：跟着 P 核涨、但比 P 核那一路小得多的一路
    sram = [k for k in rails if k not in taken and delta["pall"][k] > 0.2]
    if sram:
        s = max(sram, key=lambda k: delta["pall"][k])
        guess["sram"] = [s]
        notes.append(f"缓存（猜的，证据最弱）：{s}（{n_p} 个 P 核跑满时 {delta['pall'][s]:+.2f} W）")
        taken.add(s)
    if "gpu" in delta:
        g = best("gpu", [k for k in rails if k not in taken])
        if g and delta["gpu"][g] > 0.5:
            guess["gpu"] = [g]
            notes.append(f"GPU：{g}（{delta['gpu'][g]:+.1f} W）")
            taken.add(g)
    if "dwrite" in delta:
        # SSD：空闲时接近 0，读写磁盘时涨，跑 CPU 时不动
        ssd = [k for k in rails if k not in taken and idle[k] < 0.05 and min(delta["dwrite"][k], delta["dread"][k]) > 0.2 and abs(delta["pall"][k]) < 0.1]
        if ssd:
            guess["ssd"] = [max(ssd, key=lambda k: delta["dwrite"][k])]
            notes.append(f"SSD：{guess['ssd'][0]}（写 {delta['dwrite'][guess['ssd'][0]]:+.2f} W，读 {delta['dread'][guess['ssd'][0]]:+.2f} W）")
        else:
            notes.append("SSD：没有找到只跟着磁盘读写动的一路（有的机型没装这一路的电流检测，那样 SSD 的功耗会落在“主轨其余”里）")
    if "gpu" not in guess:
        notes.append("GPU：这次没有加 GPU 负载。跑一个图形或 Metal 程序，再用 --gpu-cmd 重跑，或者手工看哪一路只在那时涨")

    print("\n它猜的对应关系（要自己核对，尤其是缓存和内存）：")
    for n in notes:
        print("  - " + n)
    have_total = "PSTR" in keys
    print(f"  - 整机：{'PSTR 有读数' if have_total else '没有 PSTR 这个键，要另找整机读数'}；"
          f"主电源轨：{'PMVC 有读数' if 'PMVC' in keys else '没有 PMVC 这个键'}")

    raw = os.path.join(ROOT, "run", "chip_probe.json")
    with open(raw, "w") as f:
        json.dump({"ts": time.time(), "brand": chips.BRAND, "platform": chips.PLATFORM, "model": chips.MODEL,
                   "os": collector.HW.get("os", ""), "n_p": n_p, "n_e": n_e, "seconds": args.seconds,
                   "idle": idle, "delta": delta, "disk_mb_s": rates, "guess": guess,
                   "note": "只有 SMC 读数，没有个人数据。请别人帮忙适配时附上这个文件。"}, f, ensure_ascii=False, indent=1)
    print(f"\n原始数据写在 {os.path.relpath(raw, ROOT)}")

    if not chips.PLATFORM:
        print("读不到平台名，没有写配置草稿。")
        return
    # 目录名和 id 用芯片名：“Apple M5 Pro” -> m5-pro；品牌名读不到时退回平台名
    slug = re.sub(r"[^0-9a-z]+", "-", chips.BRAND.lower().replace("apple", "")).strip("-") or chips.PLATFORM
    out = os.path.join(chips.CHIPS_DIR, slug, "profile.json")
    if os.path.exists(out):
        print(f"{os.path.relpath(out, ROOT)} 已经有了，没有覆盖。对照上面的表核对它即可。")
        return
    names = {"cpu_p": "P 核", "cpu_e": "E 核", "sram": "缓存", "gpu": "GPU", "dram": "内存", "ssd": "SSD (NAND)"}
    today = time.strftime("%Y-%m-%d")
    blocks = [{"id": b, "name": names[b], "keys": ks, **({"group": "CPU"} if b in ("cpu_p", "cpu_e", "sram") else {}),
               "source": "inferred",
               "note": "{{keys:" + b + "}}。" + f"chip_probe 草稿（{today}）：" + next((n for n in notes if n.startswith(names[b].split(' ')[0])), "")}
              for b, ks in guess.items()]
    draft = {
        "schema": 1, "id": slug, "name": chips.BRAND, "platforms": [chips.PLATFORM],
        "verifiedModels": [], "draftFor": chips.MODEL,
        "verifiedOn": f"还没有核对。chip_probe 在 {chips.MODEL} 上生成的草稿，{today}",
        "keys": {"total": ["PSTR", "PPBR"] if have_total else ["PPBR"], "main": "PMVC", "acInput": "PDTR", "battery": "PPBR"},
        "railPattern": "P[PR].[bl]", "railExclude": ["PPBR"],
        "blocks": blocks,
        "notes": {},
        "ui": {"tree": {}, "notes": []},
    }
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w") as f:
        json.dump(draft, f, ensure_ascii=False, indent=1)
    print(f"写了一份草稿：{os.path.relpath(out, ROOT)}。核对后把 {chips.MODEL} 加进 verifiedModels，重启服务。见 docs/porting.md。")


if __name__ == "__main__":
    main()
