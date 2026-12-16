#!/usr/bin/env python3
"""屏幕功耗标定：python3 power_calib.py [--passes 2] [--hold 10]

把亮度在 0 到 100% 之间来回设 11 档，每档停 10 秒，记下“其他（主轨之外，主要是屏幕）”那一块（整机 − 主电源轨）
的功率，结果写进 run/power_calib.json（记着是哪个机型测的，只对本机有效），页面用它把这一块再拆成“亮度为 0 时的底数”和“随亮度变化的部分”。

约 4 分钟。期间屏幕亮度会变，结束（包括 Ctrl-C）后恢复原来的亮度。要用电池跑：接着电源时整机功率
的读法不一样，脚本会直接退出。各档的顺序是打乱的，每一遍顺序相反，这样机器慢慢变热、后台负载
漂移带来的误差不会全压在高亮度或者低亮度一头。
"""
import argparse
import json
import os
import subprocess
import sys
import time

import chips
import power

LEVELS = [0.5, 0.0, 1.0, 0.2, 0.8, 0.4, 0.6, 0.1, 0.9, 0.3, 0.7]


def brightness(v=None):
    out = subprocess.run([power.HELPER, "--brightness"] + ([str(v)] if v is not None else []),
                         capture_output=True, text=True, check=True).stdout
    return float(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--passes", type=int, default=2)
    ap.add_argument("--hold", type=float, default=10.0, help="每一档停留的秒数，前 4 秒不计")
    args = ap.parse_args()
    power._build()
    original = brightness()
    # 标定期间不让系统自动调暗或熄屏，否则高亮度那几档的读数会被拉低
    caf = subprocess.Popen(["caffeinate", "-u", "-d", "-i", "-w", str(os.getpid())])
    proc = subprocess.Popen([power.HELPER, "2"], stdout=subprocess.PIPE, text=True)
    samples = {}                    # 亮度 -> [(off_w, main_w), ...]
    per_pass = {}                   # (pass, 亮度) -> [off_w, ...]
    try:
        for p in range(args.passes):
            for level in (LEVELS if p % 2 == 0 else LEVELS[::-1]):
                brightness(level)
                t0 = time.time()
                prev_main = None
                cur_ok, cur_all = [], []
                while time.time() - t0 < args.hold:
                    d = json.loads(proc.stdout.readline())
                    parts = power.split(d["smc"], usb=d.get("usb_out_w"), external=d.get("external"))
                    if parts is None or parts["ac"]:
                        sys.exit("要用电池跑：接着电源时整机读数里多出输入端的转换损耗。")
                    if d.get("usb_out_w"):
                        sys.exit("先拔掉 USB-C 口上的设备：向外供电的升压损耗会算进屏幕这一块。")
                    main_w = parts["main"]
                    # 换档后背光有一小段渐变，helper 的一行又是前 2 秒的平均，所以前 4 秒的不要；
                    # 同时过滤主轨功率剧烈跳变的点（PSTR 相对 PMVC 滞后约 1 秒，后台进程突刺会污染 off）
                    if d["ts"] - t0 >= 4:
                        cur_all.append(parts["off"])
                        if prev_main is None or abs(main_w - prev_main) <= 0.4:
                            cur_ok.append(parts["off"])
                    prev_main = main_w
                used = cur_ok if cur_ok else cur_all
                used.sort()
                med = used[len(used) // 2]
                samples.setdefault(level, []).extend(used)
                per_pass.setdefault(level, []).append(med)
                print(f"亮度 {level:4.0%}  {med:5.2f} W  （{len(used)} 点）", flush=True)
    finally:
        brightness(original)
        proc.kill()
        caf.terminate()
    points = []
    for b, vs in sorted(samples.items()):
        vs = sorted(vs)
        med = vs[len(vs) // 2]
        pm = per_pass[b]
        spread = max(pm) - min(pm) if len(pm) > 1 else max(vs) - min(vs)
        points.append([b, round(med, 3), round(spread, 3)])
    os.makedirs(os.path.dirname(power.CALIB_FILE), exist_ok=True)
    with open(power.CALIB_FILE, "w") as f:
        # 记下是哪台机器测的：换了机型这条曲线就不能用
        json.dump({"ts": time.time(), "platform": chips.PLATFORM, "model": chips.MODEL, "totalKey": power.TOTAL_KEYS[0],
                   "passes": args.passes, "hold_s": args.hold,
                   "cols": ["brightness", "off_w", "spread_w"], "points": points}, f, indent=1)
    print("写入", os.path.relpath(power.CALIB_FILE))


if __name__ == "__main__":
    main()
