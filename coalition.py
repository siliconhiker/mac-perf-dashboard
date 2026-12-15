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

每次 sample() 列出所有进程、按 coalition 分组，和上一次相减得到这段时间的量（和 SiLens 的 CoalitionTracker 同一套规则）：
- 第一次、睡过一觉后的第一次只记基线，不出数（睡前攒了几小时的能耗不会灌进一个周期）
- 上次见过的组：这次 − 上次；id 比上次见过的最大 id 还大的组是这个周期里新建的，从 0 计；
  id 不大却没见过的（枚举时的竞争）只记基线
组名的取法和 collector 的 App 分组一样（最外层 .app 的名字，或 “· 可执行文件名”），这样两边能对上。
每组先按 uid 分三类（klass）再按 (klass, 组名) 合并：
- user：有当前用户的进程，正常成行
- system：全是 uid < 500 或 nobody 的进程（WindowServer 也算），成行、标系统账户
- other_user：有别的登录用户的进程，合并成一行“其他用户”，不具名、分到的功耗算进“未列出”
一个路径都读不到的组：CPU ≥ 1% 或模型功率 ≥ 0.05 W 时成临时行“未知应用组 #<id>”（不写日志），否则算进“未列出”。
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
assert len(_F) == 45
_IDX = {f: i for i, f in enumerate(_F)}
# 传给内核的是 64 个 uint64 的缓冲区（以后的系统多加字段也写不出界），大小报 45 个字段，只看返回值
_BUF = ctypes.c_uint64 * 64


class _PCI(ctypes.Structure):           # struct proc_pidcoalitioninfo
    _fields_ = [("coalition_id", ctypes.c_uint64 * 2), ("reserved", ctypes.c_uint64 * 3)]


PROC_PIDCOALITIONINFO = 20
KEEP = ("energy", "gpu_energy_nj", "ane_energy_nj", "gpu_time", "cpu_time", "cpu_ptime", "energy_billed_to_me",
        "energy_billed_to_others", "gpu_energy_nj_billed_to_me", "gpu_energy_nj_billed_to_others",
        # 2026-12-14 起也用：空闲唤醒（把芯片从空闲叫醒的次数）、指令数和周期数（P 核单独一份）、磁盘读写字节
        "platform_idle_wakeups", "interrupt_wakeups", "cpu_instructions", "cpu_cycles", "cpu_pinstructions", "cpu_pcycles",
        "bytesread", "byteswritten")
OK = hasattr(_sys, "coalition_info_resource_usage")
_tb = collector.TICK_NS if hasattr(collector, "TICK_NS") else 1.0
NOBODY = 0xFFFFFFFE
ME = os.getuid()
OTHER_USERS = "其他用户"
# 读不到名字的组：本周期 CPU ≥ 1% 或模型功率 ≥ 0.05 W 才成临时行，否则算进“未列出”
UNNAMED_CPU_PCT, UNNAMED_W = 1.0, 0.05
# 墙钟比单调时钟多走这么多秒，就是中间睡过一觉
SLEEP_GAP = 5.0


def _pids():
    n = _proc.proc_listallpids(None, 0)
    buf = (ctypes.c_int * (n + 256))()
    n = _proc.proc_listallpids(buf, ctypes.sizeof(buf))
    return [buf[i] for i in range(max(0, n)) if buf[i] > 0]


def _path(pid):
    # 和 collector 用同一个：proc_pidpath 查不到时（运行中被更新换掉了可执行文件）退回到启动时记下的路径
    return collector.pid_path(pid) or ""


def _cid(pid):
    x = _PCI()
    return x.coalition_id[0] if _proc.proc_pidinfo(pid, PROC_PIDCOALITIONINFO, 0, ctypes.byref(x), ctypes.sizeof(x)) > 0 else None


def _usage(cid):
    u = _BUF()
    if _sys.coalition_info_resource_usage(ctypes.c_uint64(cid), ctypes.byref(u), ctypes.c_size_t(45 * 8)) != 0:
        return None
    return u


def klass_of(uids, names=()):
    """方案 §3.2：有当前用户的进程 -> user；WindowServer -> system；有 uid ≥ 500 且不是 nobody 的 -> other_user；其余 system"""
    if ME in uids:
        return "user"
    if "WindowServer" in names:
        return "system"
    if any(u >= 500 and u != NOBODY for u in uids):
        return "other_user"
    return "system"


class Sampler:
    def __init__(self):
        self.prev, self.max_seen = None, 0
        self.prev_wall = self.prev_mono = None
        self.names = {}             # cid -> (组名, 有没有读到路径)，coalition 活着就不重新算
        self.klass = {}             # cid -> klass

    def drop_baseline(self):
        self.prev = None

    def _name(self, cid, pids):
        if cid not in self.names:
            own, path = collector.coalition_name(pids, _path, cid)
            self.names[cid] = (own, bool(path))
        return self.names[cid]

    def sample(self, dt):
        """dt：这一周期的长度（和 collector 同一个单调时钟算的）。
        返回 ({行的 key: {量: 每秒的值}}, dt)；只记基线时返回 ({}, None)。
        每行带 klass、cids、listed（False 的行功耗进“未列出”，不进表）、log（False 的不写每分钟日志）。
        visible：组里有前台 App 的进程（collector.LAST_FG），也就是用户看得见的 App。"""
        if not OK:
            return {}, None
        wall, mono = time.time(), time.monotonic()
        slept = self.prev_wall is not None and (wall - self.prev_wall) - (mono - self.prev_mono) > SLEEP_GAP
        self.prev_wall, self.prev_mono = wall, mono
        groups = {}
        for pid in _pids():
            c = _cid(pid)
            if c:
                groups.setdefault(c, []).append(pid)
        cur, foot = {}, {}
        for c in groups:
            u = _usage(c)
            if u is not None:
                cur[c] = {k: u[_IDX[k]] for k in KEEP}
                foot[c] = u[_IDX["phys_footprint"]]
        prev, max_seen = self.prev, self.max_seen
        self.prev, self.max_seen = cur, max(self.max_seen, max(cur, default=0))
        for c in list(self.names):
            if c not in cur:
                del self.names[c]
                self.klass.pop(c, None)
        if prev is None or slept or not dt or dt <= 0:
            return {}, None
        out = {}
        for c, v in cur.items():
            p = prev.get(c)
            if p is None:
                if c <= max_seen:
                    continue            # 枚举时的竞争：只记基线
                p = dict.fromkeys(KEEP, 0)
            if c not in self.klass:
                uids = {collector.pid_uid(x) for x in groups[c]} - {None}
                self.klass[c] = klass_of(uids, [os.path.basename(_path(x)) for x in groups[c]])
            k = self.klass[c]
            name, named = self._name(c, groups[c])
            d = {f: max(0, v[f] - p[f]) / dt for f in KEEP}
            if k == "other_user":
                key, listed, log = OTHER_USERS, False, False
            elif not named:
                cpu_pct, w = d["cpu_time"] * _tb / 1e7, (d["energy"] + d["gpu_energy_nj"] + d["ane_energy_nj"]) / 1e9
                key, listed, log = f"未知应用组 #{c}", cpu_pct >= UNNAMED_CPU_PCT or w >= UNNAMED_W, False
            else:
                key, listed, log = name, True, True
                if k == "system" and any(self.klass.get(o) == "user" and self.names.get(o, ("",))[0] == name for o in cur):
                    key = name + "（系统）"     # 和当前用户的同名 App 分开两行
            row = out.setdefault((k, key), dict.fromkeys(KEEP, 0.0) | {"visible": False, "mem": 0, "cids": [],
                                                                        "klass": k, "listed": listed, "log": log})
            row["visible"] = row["visible"] or any(x in collector.LAST_FG for x in groups[c])
            for f in KEEP:
                row[f] += d[f]
            row["mem"] += foot[c]
            row["cids"].append(c)
        # 换算单位：能耗 nJ/s → W；GPU 时间 ns/s → %；CPU 时间（mach tick）/s → 一个核的 %
        res = {}
        for (k, key), d in out.items():
            res[key] = {
                "cpu_model_w": d["energy"] / 1e9, "gpu_model_w": d["gpu_energy_nj"] / 1e9, "ane_w": d["ane_energy_nj"] / 1e9,
                "gpu_pct": d["gpu_time"] / 1e7, "cpu_pct": d["cpu_time"] * _tb / 1e7, "mem_gb": d["mem"] / 2**30,
                # P 核、E 核上的时间（秒/秒），护栏 1 按簇扣留用
                "p_time": d["cpu_ptime"] * _tb / 1e9, "e_time": max(0.0, d["cpu_time"] - d["cpu_ptime"]) * _tb / 1e9,
                "gpu_time": d["gpu_time"] / 1e9,
                "cpu_billed_to_me_w": d["energy_billed_to_me"] / 1e9, "cpu_billed_to_others_w": d["energy_billed_to_others"] / 1e9,
                "gpu_billed_to_me_w": d["gpu_energy_nj_billed_to_me"] / 1e9, "gpu_billed_to_others_w": d["gpu_energy_nj_billed_to_others"] / 1e9,
                "idle_wakeups_s": d["platform_idle_wakeups"], "wakeups_s": d["interrupt_wakeups"],
                # 每秒的指令数、周期数原样留着，汇总时要先加再除，不能平均各组的 IPC
                "ins": d["cpu_instructions"], "cyc": d["cpu_cycles"], "pins": d["cpu_pinstructions"], "pcyc": d["cpu_pcycles"],
                "disk_r_mb_s": d["bytesread"] / 2**20, "disk_w_mb_s": d["byteswritten"] / 2**20,
                "visible": d["visible"], "klass": k, "cids": sorted(d["cids"]), "listed": d["listed"], "log": d["log"],
            }
        return res, dt
