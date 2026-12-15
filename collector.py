"""无 sudo 采集层：libproc 的 proc_pid_rusage(RUSAGE_INFO_V6) + Mach host 统计。

每个进程由内核记账：周期数、指令数（含 P 核单独一份）、能耗、可运行时间、
缺页等待时间。这些都是累计值，两次快照相减就是一个采样窗口里的量。
"""
import ctypes
import ctypes.util
import os
import re
import subprocess
import time

_proc = ctypes.CDLL("/usr/lib/libproc.dylib")
_libc = ctypes.CDLL(ctypes.util.find_library("c"))

_RU_FIELDS = (
    "user_time system_time pkg_idle_wkups interrupt_wkups pageins wired_size "
    "resident_size phys_footprint proc_start_abstime proc_exit_abstime "
    "child_user_time child_system_time child_pkg_idle_wkups child_interrupt_wkups "
    "child_pageins child_elapsed_abstime diskio_bytesread diskio_byteswritten "
    "cpu_time_qos_default cpu_time_qos_maintenance cpu_time_qos_background "
    "cpu_time_qos_utility cpu_time_qos_legacy cpu_time_qos_user_initiated "
    "cpu_time_qos_user_interactive billed_system_time serviced_system_time "
    "logical_writes lifetime_max_phys_footprint instructions cycles billed_energy "
    "serviced_energy interval_max_phys_footprint runnable_time flags user_ptime "
    "system_ptime pinstructions pcycles energy_nj penergy_nj secure_time_in_system "
    "secure_ptime_in_system neural_footprint lifetime_max_neural_footprint "
    "interval_max_neural_footprint conclave_footprint page_wait_time_mach "
    "page_cache_hits"
).split()


class RUsageV6(ctypes.Structure):
    # 与 <sys/resource.h> 的 struct rusage_info_v6 一一对应（macOS 27 SDK 核对过）
    _fields_ = (
        [("uuid", ctypes.c_uint8 * 16)]
        + [(n, ctypes.c_uint64) for n in _RU_FIELDS]
        + [("reserved", ctypes.c_uint64 * 6)]
    )


class _BsdInfo(ctypes.Structure):
    _fields_ = [
        ("flags", ctypes.c_uint32), ("status", ctypes.c_uint32),
        ("xstatus", ctypes.c_uint32), ("pid", ctypes.c_uint32),
        ("ppid", ctypes.c_uint32), ("uid", ctypes.c_uint32),
        ("gid", ctypes.c_uint32), ("ruid", ctypes.c_uint32),
        ("rgid", ctypes.c_uint32), ("svuid", ctypes.c_uint32),
        ("svgid", ctypes.c_uint32), ("rfu", ctypes.c_uint32),
        ("comm", ctypes.c_char * 16), ("name", ctypes.c_char * 32),
        ("nfiles", ctypes.c_uint32), ("pgid", ctypes.c_uint32),
        ("pjobc", ctypes.c_uint32), ("tdev", ctypes.c_uint32),
        ("tpgid", ctypes.c_uint32), ("nice", ctypes.c_int32),
        ("start_sec", ctypes.c_uint64), ("start_usec", ctypes.c_uint64),
    ]


class _Timebase(ctypes.Structure):
    _fields_ = [("numer", ctypes.c_uint32), ("denom", ctypes.c_uint32)]


_tb = _Timebase()
_libc.mach_timebase_info(ctypes.byref(_tb))
TICK_NS = _tb.numer / _tb.denom  # rusage 的时间字段是 mach tick，不是纳秒


def _sysctl_int(name, default=0):
    val = ctypes.c_uint64(0)
    size = ctypes.c_size_t(8)
    if _libc.sysctlbyname(name.encode(), ctypes.byref(val), ctypes.byref(size), None, 0) != 0:
        return default
    return val.value


def _sysctl_str(name):
    size = ctypes.c_size_t(256)
    buf = ctypes.create_string_buffer(256)
    if _libc.sysctlbyname(name.encode(), buf, ctypes.byref(size), None, 0) != 0:
        return ""
    return buf.value.decode()


N_CPU = _sysctl_int("hw.logicalcpu")
N_P = _sysctl_int("hw.perflevel0.logicalcpu")
N_E = _sysctl_int("hw.perflevel1.logicalcpu")
MEM_BYTES = _sysctl_int("hw.memsize")
PAGE = _sysctl_int("hw.pagesize", 16384)
HW = {
    "chip": _sysctl_str("machdep.cpu.brand_string"),
    "n_cpu": N_CPU, "n_p": N_P, "n_e": N_E,
    "p_name": _sysctl_str("hw.perflevel0.name") or "P",
    "e_name": _sysctl_str("hw.perflevel1.name") or "E",
    "mem_gb": MEM_BYTES / 2**30,
    "l1d_p_kb": _sysctl_int("hw.perflevel0.l1dcachesize") // 1024,
    "l2_p_mb": _sysctl_int("hw.perflevel0.l2cachesize") // 2**20,
    "l2_e_mb": _sysctl_int("hw.perflevel1.l2cachesize") // 2**20,
    "l1i_p_kb": _sysctl_int("hw.perflevel0.l1icachesize") // 1024,
    "l1i_e_kb": _sysctl_int("hw.perflevel1.l1icachesize") // 1024,
    "l1d_e_kb": _sysctl_int("hw.perflevel1.l1dcachesize") // 1024,
    "page_kb": PAGE // 1024,
    "cacheline": _sysctl_int("hw.cachelinesize"),
    "va_bits": _sysctl_int("machdep.virtual_address_size"),
    "sme_bits": _sysctl_int("hw.optional.arm.sme_max_svl_b") * 8,
}


def _profiler():
    """GPU 核数、内存类型和内置 SSD 的容量。system_profiler 要跑一秒左右，启动时读一次。"""
    import json
    import plistlib
    out = {}
    try:
        d = json.loads(subprocess.run(
            ["system_profiler", "-json", "SPDisplaysDataType", "SPMemoryDataType"],
            capture_output=True, text=True, timeout=15).stdout)
        gpu, mem = d["SPDisplaysDataType"][0], d["SPMemoryDataType"][0]
        out.update({"gpu_cores": int(gpu.get("sppci_cores", 0)),
                    "mem_type": mem.get("dimm_type", ""), "mem_vendor": mem.get("dimm_manufacturer", "")})
    except Exception:
        pass
    try:
        info = plistlib.loads(subprocess.run(["diskutil", "info", "-plist", "disk0"], capture_output=True, timeout=5).stdout)
        gb = round(info.get("TotalSize", 0) / 1e9)
        if gb:
            # 标称容量：按常见的几档取整
            nominal = min((128, 256, 512, 1000, 2000, 4000, 8000), key=lambda n: abs(n - gb))
            out["disk_label"] = f"{nominal // 1000} TB" if nominal >= 1000 else f"{nominal} GB"
    except Exception:
        pass
    return out


HW.update(_profiler())


def _dvfs():
    """调频档位表：ioreg 里 pmgr 节点的 voltage-states*-sram，每 8 字节一档（频率 kHz + 电压）。

    哪张表属于哪个簇没有文档，这里按最高档和实测的最高频率对上号：
    最高档等于 P 核跑满时的 4.46 GHz 的是 P 簇，等于 E 核突发时的 3.05 GHz 的是 E 簇。
    """
    import re
    import struct
    try:
        out = subprocess.run(["ioreg", "-l", "-w0"], capture_output=True, timeout=15).stdout
        out = out.decode("utf-8", "replace")    # 外设名里可能有非 UTF-8 字节，整段解码失败会让档位表读不出来
        tables = []
        for hexs in re.findall(r'"voltage-states\d+-sram" = <([0-9a-f]+)>', out):
            b = bytes.fromhex(hexs)
            vals = [struct.unpack_from("<I", b, i)[0] for i in range(0, len(b), 8)]
            if vals and min(vals) > 0:
                # CPU 簇的表：M5 上单位是 kHz，M1 上是 Hz，按数量级认
                if 500_000 < max(vals) < 8_000_000:
                    tables.append(sorted(set(v / 1000 for v in vals)))
                elif 5e8 < max(vals) < 8e9:
                    tables.append(sorted(set(v / 1e6 for v in vals)))
        tables.sort(key=max)
        res = {"freq_e_mhz": tables[0], "freq_p_mhz": tables[-1]} if len(tables) >= 2 else {}
        # GPU 的表单位是 Hz、第一档是 0（关）。本机是 voltage-states9：0、338 MHz … 1578 MHz，按顺序对应
        # IOReport 里 GPUPH 的 OFF、P1、P2…（推断：空闲时只停在 P1、P2，加负载后档位往上走，和这个对应一致）
        for hexs in re.findall(r'"voltage-states\d+" = <([0-9a-f]+)>', out):
            b = bytes.fromhex(hexs)
            hz = [struct.unpack_from("<I", b, i)[0] for i in range(0, len(b) - 7, 8)]
            if len(hz) > 3 and hz[0] == 0 and 2e8 < min(hz[1:]) and max(hz) < 5e9:
                res["freq_gpu_mhz"] = [h / 1e6 for h in hz[1:]]
                break
        return res
    except Exception:
        pass
    return {}


HW.update(_dvfs())

# ---- 进程枚举 -------------------------------------------------------------

def foreground_pids():
    """有 Dock 图标、能切到前台的 App 的进程号（lsappinfo 里 type="Foreground"）。
    菜单栏小工具是 UIElement、后台服务是 BackgroundOnly，都不算。读一次约 50 ms，不需要 root。"""
    global LAST_FG
    try:
        out = subprocess.run(["lsappinfo", "list"], capture_output=True, text=True, timeout=5).stdout
    except Exception:
        return set()
    LAST_FG = {int(m) for m in re.findall(r'pid = (\d+) [^\n]*type="Foreground"', out)}
    return LAST_FG


def frontmost_pid():
    """当前在最前面的 App 的进程号（lsappinfo front），读不到返回 None。取证判断“GPU 大头不在前台 App”时才调"""
    try:
        asn = subprocess.run(["lsappinfo", "front"], capture_output=True, text=True, timeout=3).stdout.strip()
        out = subprocess.run(["lsappinfo", "info", "-only", "pid", asn], capture_output=True, text=True, timeout=3).stdout
    except Exception:
        return None
    m = re.search(r"pid = (\d+)", out)
    return int(m.group(1)) if m else None


LAST_FG = set()     # 最近一次读到的前台 App 进程号，coalition.py 也用它判断哪些应用组用户看得见


def list_pids():
    n = _proc.proc_listallpids(None, 0)
    buf = (ctypes.c_int * (n + 64))()
    n = _proc.proc_listallpids(buf, ctypes.sizeof(buf))
    return [p for p in buf[:n] if p > 0]


def rusage(pid):
    ru = RUsageV6()
    return ru if _proc.proc_pid_rusage(pid, 6, ctypes.byref(ru)) == 0 else None


def _exec_path_from_args(pid):
    """sysctl KERN_PROCARGS2 里记着进程启动时的可执行路径（ps 用的也是它）。读不到返回空串。"""
    mib = (ctypes.c_int * 3)(1, 49, pid)        # CTL_KERN, KERN_PROCARGS2
    size = ctypes.c_size_t(0)
    if _libc.sysctl(mib, 3, None, ctypes.byref(size), None, 0) != 0 or size.value <= 4:
        return ""
    buf = ctypes.create_string_buffer(size.value)
    if _libc.sysctl(mib, 3, buf, ctypes.byref(size), None, 0) != 0:
        return ""
    return buf.raw[4:size.value].split(b"\0", 1)[0].decode("utf-8", "replace")     # 前 4 字节是 argc


def pid_path(pid):
    buf = ctypes.create_string_buffer(4096)
    n = _proc.proc_pidpath(pid, buf, 4096)
    if n > 0:
        return buf.value.decode("utf-8", "replace")
    # proc_pidpath 按磁盘上的文件反查路径：App 运行期间被自动更新（原文件被换掉）后就查不到了，
    # 这时退回到进程启动时记下的路径。僵尸进程两边都读不到
    return _exec_path_from_args(pid)


class _CoalitionInfo(ctypes.Structure):    # struct proc_pidcoalitioninfo
    _fields_ = [("coalition_id", ctypes.c_uint64 * 2), ("reserved", ctypes.c_uint64 * 3)]


PROC_PIDCOALITIONINFO = 20


def pid_ppid(pid):
    info = _BsdInfo()
    n = _proc.proc_pidinfo(pid, 3, 0, ctypes.byref(info), ctypes.sizeof(info))
    return info.ppid if n == ctypes.sizeof(info) else 0


class _ShortBsd(ctypes.Structure):       # struct proc_bsdshortinfo（PROC_PIDT_SHORTBSDINFO = 13）
    _fields_ = [("pid", ctypes.c_uint32), ("ppid", ctypes.c_uint32), ("pgid", ctypes.c_uint32), ("status", ctypes.c_uint32),
                ("comm", ctypes.c_char * 16), ("flags", ctypes.c_uint32), ("uid", ctypes.c_uint32), ("gid", ctypes.c_uint32),
                ("ruid", ctypes.c_uint32), ("rgid", ctypes.c_uint32), ("svuid", ctypes.c_uint32), ("svgid", ctypes.c_uint32),
                ("rfu", ctypes.c_uint32)]


def pid_uid(pid):
    """进程的有效 uid；读不到返回 None。别的用户、系统账户的进程也读得到，不需要 root。"""
    x = _ShortBsd()
    return x.uid if _proc.proc_pidinfo(pid, 13, 0, ctypes.byref(x), ctypes.sizeof(x)) == ctypes.sizeof(x) else None


def pid_cid(pid):
    """进程所属的 resource coalition ID；读不到返回 None。"""
    x = _CoalitionInfo()
    return x.coalition_id[0] if _proc.proc_pidinfo(pid, PROC_PIDCOALITIONINFO, 0, ctypes.byref(x), ctypes.sizeof(x)) > 0 else None


def coalition_name(pids, path_fn=None, cid=None):
    """与 coalition.py 共用的应用组命名规则：按 PID 升序找第一个 .app，否则取最小 PID 的可执行文件名。
    一个路径都读不到时名字里带上 coalition ID，免得几个互不相干的组并成一行“?”。
    返回 (组名, 代表路径)。"""
    fn = path_fn or pid_path
    paths = [(p, fn(p)) for p in sorted(pids)]
    for _, path in paths:
        own = _own_app(path)
        if own:
            return own, _own_path(path)
    path = paths[0][1] if paths else ""
    base = os.path.basename(path) or ("?" if cid is None else f"? #{cid}")
    return "· " + base, path


# ---- 每核 CPU tick（Mach host_processor_info） ------------------------------

_libc.mach_host_self.restype = ctypes.c_uint32
_libc.mach_absolute_time.restype = ctypes.c_uint64
_HOST = _libc.mach_host_self()
_TASK = ctypes.c_uint32.in_dll(_libc, "mach_task_self_")


def cpu_ticks():
    """返回 [(busy, idle), ...]，每个逻辑核一项，单位 1/100 s。"""
    ncpu = ctypes.c_uint32()
    info = ctypes.POINTER(ctypes.c_int32)()
    cnt = ctypes.c_uint32()
    if _libc.host_processor_info(_HOST, 2, ctypes.byref(ncpu), ctypes.byref(info), ctypes.byref(cnt)) != 0:
        return []
    out = []
    for i in range(ncpu.value):
        user, system, idle, nice = info[4 * i: 4 * i + 4]
        out.append((user + system + nice, idle))
    _libc.vm_deallocate(_TASK, ctypes.cast(info, ctypes.c_void_p), ctypes.c_size_t(cnt.value * 4))
    return out


# ---- 内存 -----------------------------------------------------------------

def memory():
    out = {}
    try:
        txt = subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=2).stdout
        for line in txt.splitlines()[1:]:
            k, _, v = line.partition(":")
            v = v.strip().rstrip(".")
            if v.isdigit():
                out[k.strip().strip('"')] = int(v)
    except Exception:
        pass
    return {
        "pressure_level": _sysctl_int("kern.memorystatus_vm_pressure_level") & 0xFFFFFFFF,
        "free_gb": (out.get("Pages free", 0) + out.get("Pages speculative", 0)) * PAGE / 2**30,
        # 可用 = 空闲 + 随时能回收的缓存（文件缓存和可清除内存），和活动监视器“已缓存文件”同一个口径；
        # File-backed pages 里已经含推测性读入的页，所以这里用不含它的 Pages free
        # App 自己在用、还没被压缩的内存：匿名页里去掉可清除的那部分（可清除的算进缓存）
        "app_gb": max(0, out.get("Anonymous pages", 0) - out.get("Pages purgeable", 0)) * PAGE / 2**30,
        "cached_gb": (out.get("File-backed pages", 0) + out.get("Pages purgeable", 0)) * PAGE / 2**30,
        "available_gb": (out.get("Pages free", 0) + out.get("File-backed pages", 0) + out.get("Pages purgeable", 0)) * PAGE / 2**30,
        "wired_gb": out.get("Pages wired down", 0) * PAGE / 2**30,
        "compressed_gb": out.get("Pages occupied by compressor", 0) * PAGE / 2**30,
        "_pageins": out.get("Pageins", 0), "_pageouts": out.get("Pageouts", 0),
        "_compressions": out.get("Compressions", 0), "_decompressions": out.get("Decompressions", 0),
        "_swapins": out.get("Swapins", 0), "_swapouts": out.get("Swapouts", 0),
    }


# ---- App 归并 -------------------------------------------------------------

ALIASES = {
    "wpsoffice": "WPS Office", "WeChat": "微信", "claude": "Claude Code",
    "Claude": "Claude 桌面版", "Google Chrome": "Chrome",
}


def _own_app(path):
    """进程自己的可执行路径能否直接说明它属于哪个 App。"""
    if not path:
        return None
    if os.path.basename(path) == "claude" or "/claude/versions/" in path or "/claude-code/" in path:
        return "claude"
    i = path.find(".app/")
    if i > 0:  # 取最外层 .app，这样 Chrome Helper / plugin-container 都并回主 App
        return os.path.basename(path[:i])
    return None


def _own_path(path):
    """这一组的代表路径：最外层 .app 包；没有包的就是可执行文件自己。"""
    i = path.find(".app/") if path else -1
    if i > 0 and not (os.path.basename(path) == "claude"):
        return path[: i + 4]
    return path


class Sampler:
    def __init__(self):
        self.prev = {}      # (pid, start) -> (rusage 计数 tuple)
        self.meta = {}      # (pid, start) -> (path, ppid, cid)
        self.cid_names = {} # cid -> (组名, 代表路径)，coalition 活着就不重新算
        self.prev_t = None
        self.group_path = {}   # 组名 -> 代表路径，给 appinfo 查说明用
        self.prev_abs = 0   # 上次采样时的 mach_absolute_time，用来识别窗口内新启动的进程
        self.prev_ticks = []
        self.prev_mem = None

    _KEYS = ("user_time", "system_time", "user_ptime", "system_ptime", "instructions",
             "cycles", "pinstructions", "pcycles", "energy_nj", "runnable_time",
             "pageins", "page_wait_time_mach", "diskio_bytesread", "diskio_byteswritten",
             "pkg_idle_wkups", "interrupt_wkups")

    def sample(self):
        now = time.monotonic()
        now_abs = _libc.mach_absolute_time()
        pids = list_pids()
        cur, live_meta, foot = {}, {}, {}
        by_cid, unreadable_cids = {}, set()
        unreadable = 0
        for pid in pids:
            ru = rusage(pid)
            if ru is None:
                unreadable += 1
                cid = pid_cid(pid)
                if cid:
                    by_cid.setdefault(cid, []).append(pid)
                    unreadable_cids.add(cid)
                continue
            key = (pid, ru.proc_start_abstime)   # 带启动时间，pid 复用也不会串
            cur[key] = tuple(getattr(ru, k) for k in self._KEYS)
            foot[key] = ru.phys_footprint
            m = self.meta.get(key)
            if m is None:
                m = (pid_path(pid), pid_ppid(pid), pid_cid(pid))
            live_meta[key] = m
            if m[2]:
                by_cid.setdefault(m[2], []).append(pid)
        self.meta = live_meta
        for cid, cpids in by_cid.items():
            if cid not in self.cid_names:
                self.cid_names[cid] = coalition_name(cpids, cid=cid)
        for cid in list(self.cid_names):
            if cid not in by_cid:
                del self.cid_names[cid]
        ticks = cpu_ticks()
        mem = memory()

        snap = None
        if self.prev_t is not None:
            dt = now - self.prev_t
            self.fg = foreground_pids()
            snap = self._diff(cur, foot, dt, unreadable_cids)
            snap["system"] = self._system(ticks, mem, dt, snap["apps"])
            snap["system"]["pids_total"] = len(pids)
            snap["system"]["pids_unreadable"] = unreadable
            snap["dt"] = dt
            snap["ts"] = time.time()
        self.prev, self.prev_t, self.prev_ticks, self.prev_mem = cur, now, ticks, mem
        self.prev_abs = now_abs
        return snap

    def _group_of(self, key, by_pid):
        cid = self.meta[key][2]
        if cid and cid in self.cid_names:
            cname, cpath = self.cid_names[cid]
            self.group_path.setdefault(cname, cpath)
            return cname
        seen = 0
        k = key
        while k is not None and seen < 12:
            path, ppid = self.meta[k][:2]
            own = _own_app(path)
            if own:
                self.group_path.setdefault(own, _own_path(path))
                return own
            k = by_pid.get(ppid) if ppid > 1 else None
            seen += 1
        path = self.meta[key][0]
        # 路径读不到、父进程号也是 0 的，是已经退出但父进程还没回收的僵尸进程，不占 CPU 和内存
        name = "· " + (os.path.basename(path) if path else "僵尸进程（已退出未回收）" if self.meta[key][1] == 0 else "?")
        self.group_path.setdefault(name, path)
        return name

    def _diff(self, cur, foot, dt, unreadable_cids=()):
        by_pid = {k[0]: k for k in cur}
        apps = {}
        for key, c in cur.items():
            p = self.prev.get(key)
            if p is not None:
                d = dict(zip(self._KEYS, (a - b for a, b in zip(c, p))))
            elif key[1] > self.prev_abs:
                # 上次采样之后才启动：累计值全部发生在本窗口内，整份计入。
                # 否则 git / rg 这类短命子进程永远记不到父 App 头上。
                d = dict(zip(self._KEYS, c))
            else:   # 早就存在、只是刚变得可读：累计值不属于本窗口
                d = dict.fromkeys(self._KEYS, 0)
            g = self._group_of(key, by_pid)
            a = apps.setdefault(g, dict.fromkeys(self._KEYS, 0) | {"footprint": 0, "nproc": 0, "peak": 0,
                                                                  "wake_peak": 0, "wake_proc": "", "p_wake": 0.0,
                                                                  "visible": False, "has_unreadable": False, "subs": {}})
            # 组里有一个进程是前台 App（有 Dock 图标），这一组就算用户看得见的 App
            a["visible"] = a["visible"] or key[0] in getattr(self, "fg", ())
            cid = self.meta[key][2]
            if cid and cid in unreadable_cids:
                a["has_unreadable"] = True
            a["peak"] = max(a["peak"], d["user_time"] + d["system_time"])
            # 内核不按核的类型分开记唤醒。这里按进程估算：它这段时间有多大比例的 CPU 时间花在 P 核上，
            # 就认为有多大比例的唤醒落在 P 核上。完全没上过 P 核的进程是准的（0），两种核都跑的是估算。
            ct = d["user_time"] + d["system_time"]
            pw = d["interrupt_wkups"] * (d["user_ptime"] + d["system_ptime"]) / ct if ct > 0 else 0.0
            a["p_wake"] += pw
            path, ppid = self.meta[key][:2]
            sub_name = os.path.basename(path) if path else ("僵尸进程（已退出未回收）" if ppid == 0 else "?")
            if pw > a["wake_peak"]:     # 组里在 P 核上唤醒最多的那个进程，页面上点名用
                a["wake_peak"] = pw
                a["wake_proc"] = sub_name
            for k in self._KEYS:
                a[k] += d[k]
            a["footprint"] += foot[key]
            a["nproc"] += 1
            # 同时按子进程可执行名汇总，供页面在 App 主行下展开查看层次明细
            sub = a["subs"].setdefault(sub_name, dict.fromkeys(self._KEYS, 0) | {"footprint": 0, "nproc": 0})
            for k in self._KEYS:
                sub[k] += d[k]
            sub["footprint"] += foot[key]
            sub["nproc"] += 1

        out = []
        # 整个用户（能读到的进程）在 P 核、E 核上的指令数和周期数，给 Overview 算两个簇的 IPC
        cl = {"pi": 0, "pc": 0, "ei": 0, "ec": 0}
        for name, a in apps.items():
            cl["pi"] += a["pinstructions"]; cl["pc"] += a["pcycles"]
            cl["ei"] += a["instructions"] - a["pinstructions"]; cl["ec"] += a["cycles"] - a["pcycles"]
        self.cluster_ipc = {"P": cl["pi"] / cl["pc"] if cl["pc"] > 1e7 else None,
                            "E": cl["ei"] / cl["ec"] if cl["ec"] > 1e7 else None}
        for name, a in apps.items():
            cpu_s = (a["user_time"] + a["system_time"]) * TICK_NS / 1e9
            pcpu_s = (a["user_ptime"] + a["system_ptime"]) * TICK_NS / 1e9
            run_s = a["runnable_time"] * TICK_NS / 1e9        # 含在核上跑的时间
            wait_s = max(0.0, run_s - cpu_s)                  # 想跑却没排上核
            pgwait_s = a["page_wait_time_mach"] * TICK_NS / 1e9
            ecyc = a["cycles"] - a["pcycles"]
            eins = a["instructions"] - a["pinstructions"]
            children = []
            if len(a["subs"]) > 1:
                for sname, s in a["subs"].items():
                    scpu_s = (s["user_time"] + s["system_time"]) * TICK_NS / 1e9
                    spcpu_s = (s["user_ptime"] + s["system_ptime"]) * TICK_NS / 1e9
                    srun_s = s["runnable_time"] * TICK_NS / 1e9
                    swait_s = max(0.0, srun_s - scpu_s)
                    secyc = s["cycles"] - s["pcycles"]
                    seins = s["instructions"] - s["pinstructions"]
                    children.append({
                        "name": sname,
                        "nproc": s["nproc"],
                        "cpu_pct": 100 * scpu_s / dt,
                        "p_cpu_pct": 100 * spcpu_s / dt,
                        "p_share": spcpu_s / scpu_s if scpu_s > 0 else None,
                        "ipc": s["instructions"] / s["cycles"] if s["cycles"] > 1e6 else None,
                        "ipc_p": s["pinstructions"] / s["pcycles"] if s["pcycles"] > 1e6 else None,
                        "ipc_e": seins / secyc if secyc > 1e6 else None,
                        "mem_gb": s["footprint"] / 2**30,
                        "disk_mb_s": (s["diskio_bytesread"] + s["diskio_byteswritten"]) / 2**20 / dt,
                        "sched_wait": swait_s / srun_s if srun_s > 1e-3 else 0.0,
                        "wakeups_s": s["interrupt_wkups"] / dt,
                        "idle_wakeups_s": s["pkg_idle_wkups"] / dt,
                        "power_w": s["energy_nj"] / 1e9 / dt,
                    })
                children.sort(key=lambda r: (-r["cpu_pct"], -r["mem_gb"]))
                children = children[:20]
            row = {
                "name": ALIASES.get(name, name),
                "key": name, "path": self.group_path.get(name, ""),
                "nproc": a["nproc"], "visible": a["visible"],
                "has_unreadable": a["has_unreadable"],
                "cpu_pct": 100 * cpu_s / dt,                  # 100 = 一个核跑满
                "peak_proc_pct": 100 * a["peak"] * TICK_NS / 1e9 / dt,  # 最忙的那个进程
                "p_share": pcpu_s / cpu_s if cpu_s > 0 else None,
                "ipc": a["instructions"] / a["cycles"] if a["cycles"] > 1e6 else None,
                "ipc_p": a["pinstructions"] / a["pcycles"] if a["pcycles"] > 1e6 else None,
                "ipc_e": eins / ecyc if ecyc > 1e6 else None,
                "ghz": a["cycles"] / cpu_s / 1e9 if cpu_s > 1e-3 else None,
                "power_w": a["energy_nj"] / 1e9 / dt,
                "mem_gb": a["footprint"] / 2**30,
                "sched_wait": wait_s / run_s if run_s > 1e-3 else 0.0,
                "pagewait_pct": 100 * pgwait_s / dt,
                "pageins_s": a["pageins"] / dt,
                "disk_mb_s": (a["diskio_bytesread"] + a["diskio_byteswritten"]) / 2**20 / dt,
                # interrupt_wkups 是全部唤醒；pkg_idle_wkups 是其中把整颗芯片从空闲叫醒的那部分，
                # 是前者的子集（本机 850 个进程里没有一个后者更大），两者不能相加
                "wakeups_s": a["interrupt_wkups"] / dt,
                "idle_wakeups_s": a["pkg_idle_wkups"] / dt,
                "p_wakeups_s": a["p_wake"] / dt,
                "wake_proc": a["wake_proc"], "wake_proc_s": a["wake_peak"] / dt,
                "p_cpu_pct": 100 * pcpu_s / dt,
                "mips": a["instructions"] / dt / 1e6,
            }
            if children:
                row["children"] = children
            out.append(row)
        out.sort(key=lambda r: -r["cpu_pct"])
        return {"apps": out}

    def _system(self, ticks, mem, dt, apps):
        cores = []
        for i, (busy, idle) in enumerate(ticks):
            if i < len(self.prev_ticks):
                db, di = busy - self.prev_ticks[i][0], idle - self.prev_ticks[i][1]
                util = db / (db + di) if db + di > 0 else 0.0
            else:
                util = 0.0
            # E 核编号在前：实测 taskpolicy -b 的空转循环点亮 0–5，默认 QoS 点亮 6–9
            cores.append({"id": i, "kind": "E" if i < N_E else "P", "util": util})
        m = {k: v for k, v in mem.items() if not k.startswith("_")}
        if self.prev_mem:
            for k in ("pageins", "pageouts", "compressions", "decompressions", "swapins", "swapouts"):
                m[k + "_s"] = (mem["_" + k] - self.prev_mem["_" + k]) * PAGE / 2**20 / dt  # MB/s
        total = 100 * sum(c["util"] for c in cores)
        attributed = sum(a["cpu_pct"] for a in apps)
        return {
            "cores": cores, "mem": m,
            "cpu_total_pct": total,
            "cpu_attributed_pct": attributed,
            "cpu_unattributed_pct": max(0.0, total - attributed),  # 其他用户的进程、内核、活不过一个窗口的进程
            "power_attributed_w": sum(a["power_w"] for a in apps),
            "mem_attributed_gb": sum(a["mem_gb"] for a in apps),
            "ipc": getattr(self, "cluster_ipc", None),      # 只含当前用户的进程（系统进程读不到计数器）
        }
