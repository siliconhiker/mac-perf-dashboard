"""按本机的芯片选一份配置（chips/<id>/profile.json）。和芯片有关的东西都在配置里，其余代码只问“配置里有没有这一项”，
不按芯片名字分支。

认芯片用 SoC 的平台名（ioreg 里 IOPlatformExpertDevice 的 platform-name，比如 M5 是 t8142，M1 是 t8103），
不用品牌字符串：“Apple M1” 是 “Apple M1 Pro” 的前缀，而 Pro / Max 的电源轨不一样。同一款 SoC 装在不同机型上，
主板上装了哪些传感器也不同（M5 的背光功率键在 MacBook Pro 上有读数，在 Air 上没有），所以配置里记着
verifiedModels：机型不在里面时照样用这份配置，但页面上会提示“这个机型没有验证过”。

三种状态（support）：
    verified     有配置，机型也验证过
    unverified   有这款 SoC 的配置，但不是在这个机型上对出来的
    unsupported  没有配置：只显示不依赖芯片的部分，功耗不拆到部件

目录名用芯片名（m1、m5；以后的 M1 Pro、M5 Pro 这类不同芯片用 m1-pro、m5-pro），平台名只写在配置的 platforms 里。

调试用：环境变量 DASH_PLATFORM / DASH_MODEL 可以冒充别的芯片和机型（只影响选哪份配置，传感器读的还是本机的）。
DASH_PLATFORM 写平台名（t8103）或目录名（m1）都行。
"""
import ctypes
import json
import os
import re
import subprocess

ROOT = os.path.dirname(os.path.abspath(__file__))
CHIPS_DIR = os.path.join(ROOT, "chips")
_libc = ctypes.CDLL("/usr/lib/libc.dylib")


def _sysctl_str(name):
    size = ctypes.c_size_t(0)
    if _libc.sysctlbyname(name.encode(), None, ctypes.byref(size), None, 0) != 0:
        return ""
    buf = ctypes.create_string_buffer(size.value)
    if _libc.sysctlbyname(name.encode(), buf, ctypes.byref(size), None, 0) != 0:
        return ""
    return buf.value.decode("utf-8", "replace")


def _platform():
    """SoC 平台名，小写，比如 t8142。读不到返回空串。"""
    try:
        out = subprocess.run(["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
                             capture_output=True, text=True, timeout=5).stdout
        m = re.search(r'"platform-name" = <([0-9a-f]+)>', out)
        if m:
            return bytes.fromhex(m.group(1)).split(b"\0", 1)[0].decode("ascii", "replace").lower()
    except Exception:
        pass
    return ""


PLATFORM = (os.environ.get("DASH_PLATFORM") or _platform()).lower()
MODEL = os.environ.get("DASH_MODEL") or _sysctl_str("hw.model")
BRAND = _sysctl_str("machdep.cpu.brand_string")
FAKED = bool(os.environ.get("DASH_PLATFORM") or os.environ.get("DASH_MODEL"))


def _load():
    try:
        names = sorted(os.listdir(CHIPS_DIR))
    except OSError:
        return None, None
    for name in names:
        path = os.path.join(CHIPS_DIR, name, "profile.json")
        try:
            with open(path) as f:
                p = json.load(f)
        except (OSError, ValueError):
            continue
        # 平台名（系统报的 t8103 这类编号）匹配 platforms；冒充时也可以直接写目录名或 id（m1、m5）
        if PLATFORM and (PLATFORM in [x.lower() for x in p.get("platforms", [])]
                         or (FAKED and PLATFORM in (name.lower(), str(p.get("id", "")).lower()))):
            return p, os.path.join(CHIPS_DIR, name)
    return None, None


PROFILE, DIR = _load()
SUPPORT = "unsupported" if PROFILE is None else "verified" if MODEL in PROFILE.get("verifiedModels", []) else "unverified"


def get(*path, default=None):
    """从配置里取一项，比如 get("acInputLoss", "perWatt")。没有配置或没有这一项时给 default。"""
    node = PROFILE
    for k in path:
        if not isinstance(node, dict) or k not in node:
            return default
        node = node[k]
    return node


def block_keys(block_id):
    """配置里某一块对应的 SMC 键，比如 block_keys("dram") -> ["PP4b", "PP2b", "PP9b"]。没有这一块返回空表。"""
    for b in get("blocks", default=[]):
        if b.get("id") == block_id:
            return list(b.get("keys", []))
    return []


def data_file(name):
    """这款芯片随仓库带的参考数据（基准结果等）的路径；没有配置或没有这个文件返回 None。"""
    if not DIR:
        return None
    path = os.path.join(DIR, name)
    return path if os.path.exists(path) else None


def info():
    """给页面的那一份：认出了什么、用了哪份配置、支持到什么程度。"""
    return {
        "platform": PLATFORM, "model": MODEL, "brand": BRAND, "support": SUPPORT, "faked": FAKED,
        "profile_id": get("id"), "profile_name": get("name"), "verified_models": get("verifiedModels", default=[]),
        "draft_for": get("draftFor"),
        "known": sorted(n for n in (os.listdir(CHIPS_DIR) if os.path.isdir(CHIPS_DIR) else [])
                        if os.path.exists(os.path.join(CHIPS_DIR, n, "profile.json"))),
    }
