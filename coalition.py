"""按“资源联盟”（XNU 的 coalition）读每个应用组的 CPU、GPU、ANE 能耗，不需要 root，系统进程也读得到。

一个 App 和它启动的辅助进程同属一个 resource coalition。内核给每个 coalition 记一份累计的资源账
（struct coalition_resource_usage，osfmk/mach/coalition.h），这里用到：
- energy：CPU 能耗（nJ），内核每次线程切换时按芯片能耗模型记（recount），不是实测
- gpu_energy_nj：GPU 能耗（nJ），GPU 驱动按它的模型算好记进来；gpu_time：占 GPU 的时间（ns）
- ane_energy_nj：神经网络引擎的能耗（nJ）
- cpu_time、phys_footprint：CPU 时间（mach 时间单位）和内存
- *_billed_to_me / *_billed_to_others：替别人干活的账（比如 XPC 服务替 App 干活）。
  2026-12-14 在 M5、macOS 27 上看：CPU 的这两项有数；GPU 的两项在所有 coalition 上都是 0，
  也就是 WindowServer 替各 App 画界面用的 GPU 能耗不会记回 App。

每次 sample() 列出所有进程、按 coalition 分组，和上一次相减得到这段时间的量，再按组名合并。
组名的取法和 collector 的 App 分组一样（最外层 .app 的名字，或 “· 可执行文件名”），这样两边能对上。
"""
import ctypes
import os
import time

import collector

_sys = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
_proc = ctypes.CDLL("/usr/lib/libproc.dylib")

_F = ["tasks_started", "tasks_exited", "time_nonempty", "cpu_time", "interrupt_wakeups", "platform_idle_wakeups",
      "bytesread", "byteswritten", "gpu_time", "cpu_time_billed_to_me", "cpu_time_billed_to_others", "energy",
      "logical_immediate_writes", "logical_deferred_writes", "logical_invalidated_writes", "logical_metadata_writes",
      "logical_immediate_writes_to_external", "logical_deferred_writes_to_external",
      "logical_invalidated_writes_to_external", "logical_metadata_writes_to_external",
      "energy_billed_to_me", "energy_billed_to_others", "cpu_ptime", "cpu_time_eqos_len"] + \
     [f"cpu_time_eqos_{i}" for i in range(7)] + \
     ["cpu_instructions", "cpu_cycles", "fs_metadata_writes", "pm_writes", "cpu_pinstructions", "cpu_pcycles",
      "conclave_mem", "ane_mach_time", "ane_energy_nj", "phys_footprint", "gpu_energy_nj",
      "gpu_energy_nj_billed_to_me", "gpu_energy_nj_billed_to_others", "swapins"]


class _CRU(ctypes.Structure):
    _fields_ = [(f, ctypes.c_uint64) for f in _F]


class _PCI(ctypes.Structure):           # struct proc_pidcoalitioninfo
    _fields_ = [("coalition_id", ctypes.c_uint64 * 2), ("reserved", ctypes.c_uint64 * 3)]


PROC_PIDCOALITIONINFO = 20
KEEP = ("energy", "gpu_energy_nj", "ane_energy_nj", "gpu_time", "cpu_time", "energy_billed_to_me",
        "energy_billed_to_others", "gpu_energy_nj_billed_to_me", "gpu_energy_nj_billed_to_others",
        # 2026-12-14 起也用：空闲唤醒（把芯片从空闲叫醒的次数）、指令数和周期数（P 核单独一份）、磁盘读写字节
        "platform_idle_wakeups", "interrupt_wakeups", "cpu_instructions", "cpu_cycles", "cpu_pinstructions", "cpu_pcycles",
        "bytesread", "byteswritten")
OK = hasattr(_sys, "coalition_info_resource_usage")
_tb = collector.TICK_NS if hasattr(collector, "TICK_NS") else 1.0


def _pids():
    n = _proc.proc_listallpids(None, 0)
    buf = (ctypes.c_int * (n + 256))()
    n = _proc.proc_listallpids(buf, ctypes.sizeof(buf))
    return [buf[i] for i in range(max(0, n)) if buf[i] > 0]


def _path(pid):
    b = ctypes.create_string_buffer(4096)
    return b.value.decode(errors="replace") if _proc.proc_pidpath(pid, b, 4096) > 0 else ""


def _cid(pid):
    x = _PCI()
    return x.coalition_id[0] if _proc.proc_pidinfo(pid, PROC_PIDCOALITIONINFO, 0, ctypes.byref(x), ctypes.sizeof(x)) > 0 else None


def _usage(cid):
    u = _CRU()
    if _sys.coalition_info_resource_usage(ctypes.c_uint64(cid), ctypes.byref(u), ctypes.c_size_t(ctypes.sizeof(u))) != 0:
        return None
    return u


class Sampler:
    def __init__(self):
        self.prev, self.prev_t = {}, None
        self.names = {}             # cid -> 组名，coalition 活着就不重新算

    def _name(self, cid, pids):
        if cid in self.names:
            return self.names[cid]
        paths = [(p, _path(p)) for p in sorted(pids)]
        for _, path in paths:
            own = collector._own_app(path)
            if own:
                break
        else:
            path = paths[0][1] if paths else ""
            own = "· " + (os.path.basename(path) or "?")
        self.names[cid] = own
        return own

    def sample(self):
        """返回 ({组名: {量: 每秒的值}}, 间隔秒数)；第一次调用只记起点，返回 ({}, None)。
        visible：组里有前台 App 的进程（collector.LAST_FG，lsappinfo 里 type="Foreground"），也就是用户看得见的 App。
        是不是系统进程由调用方判断：collector 只读得到当前用户的进程，组名不在它的 App 列表里的就是系统账户的。"""
        if not OK:
            return {}, None
        now = time.time()
        groups = {}
        for pid in _pids():
            c = _cid(pid)
            if c:
                groups.setdefault(c, []).append(pid)
        cur, foot = {}, {}
        for c, pids in groups.items():
            u = _usage(c)
            if u is not None:
                cur[c] = {k: getattr(u, k) for k in KEEP}
                foot[c] = u.phys_footprint
        dt = now - self.prev_t if self.prev_t else None
        out = {}
        if dt:
            for c, v in cur.items():
                p = self.prev.get(c)
                if p is None:
                    continue
                name = self._name(c, groups[c])
                d = out.setdefault(name, dict.fromkeys(KEEP, 0.0) | {"visible": False})
                d["visible"] = d["visible"] or any(p in collector.LAST_FG for p in groups[c])
                for k in KEEP:
                    d[k] += max(0, v[k] - p[k]) / dt
                d["mem"] = d.get("mem", 0) + foot[c]
        for c in list(self.names):
            if c not in cur:
                del self.names[c]
        self.prev, self.prev_t = cur, now
        # 换算单位：能耗 nJ/s → W；GPU 时间 ns/s → %；CPU 时间（mach tick）/s → 一个核的 %
        res = {}
        for name, d in out.items():
            res[name] = {
                "cpu_model_w": d["energy"] / 1e9, "gpu_model_w": d["gpu_energy_nj"] / 1e9, "ane_w": d["ane_energy_nj"] / 1e9,
                "gpu_pct": d["gpu_time"] / 1e7, "cpu_pct": d["cpu_time"] * _tb / 1e7, "mem_gb": d.get("mem", 0) / 2**30,
                "cpu_billed_to_me_w": d["energy_billed_to_me"] / 1e9, "cpu_billed_to_others_w": d["energy_billed_to_others"] / 1e9,
                "gpu_billed_to_me_w": d["gpu_energy_nj_billed_to_me"] / 1e9, "gpu_billed_to_others_w": d["gpu_energy_nj_billed_to_others"] / 1e9,
                "idle_wakeups_s": d["platform_idle_wakeups"], "wakeups_s": d["interrupt_wakeups"],
                # 每秒的指令数、周期数原样留着，汇总时要先加再除，不能平均各组的 IPC
                "ins": d["cpu_instructions"], "cyc": d["cpu_cycles"], "pins": d["cpu_pinstructions"], "pcyc": d["cpu_pcycles"],
                "disk_r_mb_s": d["bytesread"] / 2**20, "disk_w_mb_s": d["byteswritten"] / 2**20,
                "visible": d["visible"],
            }
        return res, dt
