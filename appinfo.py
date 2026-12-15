"""给看板上的每一行配一段“这是什么”的说明。

App 的信息不靠猜：从它自己的包里读（Spotlight 元数据里的显示名、类别、版权方，以及包标识）。
没有包的系统进程先查下面这张内置的中文说明表，查不到再取 man 手册的 NAME 一行，
再不行就按可执行文件所在目录说明它大概属于哪一类。结果按路径缓存。
"""
import os
import re
import subprocess

# 常见的 macOS 后台进程。只收我有把握的，拿不准的宁可留给 man 手册或目录归类。
SYSTEM = {
    "cfprefsd": "偏好设置服务。所有 App 读写自己的设置（defaults / plist）都经过它，App 多的时候它会跟着忙",
    "mds": "Spotlight 的元数据服务器，负责维护全盘搜索索引",
    "mds_stores": "Spotlight 的索引存储进程，正在建索引或更新索引时占用高",
    "mdworker_shared": "Spotlight 的索引工人进程，逐个读文件内容来建搜索索引；刚拷入大量文件后会成群出现",
    "mdworker": "Spotlight 的索引工人进程，逐个读文件内容来建搜索索引",
    "corespotlightd": "Spotlight 的应用内容索引服务，索引邮件、备忘录、信息等 App 提供的内容",
    "WindowServer": "窗口服务器，把所有窗口合成到屏幕上。窗口多、外接显示器、动画多时占用高",
    "kernel_task": "内核本身。占用高通常是在做 I/O、内存压缩，或者机器过热时主动占用 CPU 来降温",
    "launchd": "1 号进程，负责启动和看护其他所有后台服务",
    "loginwindow": "登录窗口，管理用户会话；锁屏、登出、强制退出都由它处理",
    "trustd": "证书信任评估服务，验证 HTTPS 证书和代码签名的证书链",
    "securityd": "钥匙串和加密服务",
    "secd": "钥匙串同步服务（iCloud 钥匙串）",
    "accountsd": "账户服务，替各 App 管理 iCloud、邮件等账户的登录状态",
    "sharingd": "隔空投送、接力、通用剪贴板这些“连续互通”功能的后台服务",
    "rapportd": "和附近的 Apple 设备保持联络，供接力、隔空播放等功能使用",
    "remotepairingd": "和 iPhone、iPad 等设备配对的服务（比如 Xcode 无线调试、iPhone 镜像）",
    "fileproviderd": "文件提供者服务，iCloud 云盘和各家网盘在访达里的同步都经过它",
    "bird": "iCloud 云盘的同步守护进程",
    "cloudd": "CloudKit 服务，替各 App 和 iCloud 同步数据",
    "nsurlsessiond": "后台下载服务，App 退出后仍在进行的下载和上传由它接手",
    "UserEventAgent": "系统事件代理，监听插拔设备、网络变化等事件并触发相应的后台任务",
    "universalaccessd": "辅助功能服务（缩放、减弱动态效果、指针控制等）",
    "distnoted": "分布式通知服务，进程之间广播消息用",
    "logd": "统一日志服务，收集所有进程写的日志",
    "powerd": "电源管理服务，决定何时睡眠、唤醒、降低功耗",
    "coreaudiod": "核心音频服务，所有声音的输入输出都经过它",
    "bluetoothd": "蓝牙服务",
    "airportd": "Wi-Fi 服务，负责扫描和连接无线网络",
    "locationd": "定位服务",
    "mDNSResponder": "域名解析和 Bonjour 局域网发现服务",
    "configd": "系统配置服务，维护网络设置等状态",
    "runningboardd": "进程生命周期管理服务，决定各 App 何时可以运行、何时被挂起",
    "lsd": "Launch Services，记录哪种文件用哪个 App 打开",
    "tccd": "隐私权限服务，摄像头、麦克风、文件访问等授权弹窗背后的进程",
    "syspolicyd": "系统安全策略服务，Gatekeeper 检查 App 来源和公证状态",
    "apsd": "Apple 推送通知服务的长连接",
    "identityservicesd": "iMessage 和 FaceTime 的账号与设备身份服务",
    "imagent": "信息 App 的后台代理，收发 iMessage",
    "softwareupdated": "软件更新服务",
    "backupd": "时间机器备份进程",
    "fseventsd": "文件系统事件服务，告诉其他进程哪些文件发生了变化",
    "diskarbitrationd": "磁盘仲裁服务，负责挂载和推出磁盘",
    "contactsd": "通讯录后台服务，同步联系人并为其他 App 提供联系人数据",
    "suggestd": "Siri 建议服务，从邮件、信息等内容里提取联系人和日程建议",
    "mediaanalysisd": "照片和视频的内容分析服务（识别人物、场景、文字），通常在接电源且空闲时运行",
    "photoanalysisd": "照片 App 的人物与场景分析服务",
    "photolibraryd": "照片图库的后台服务，负责图库数据库和 iCloud 照片同步",
    "chronod": "桌面小组件的时间线刷新服务",
    "VTDecoderXPCService": "系统的视频硬件解码服务，哪个 App 在播放视频就替它解码",
    "VTEncoderXPCService": "系统的视频硬件编码服务，录屏、视频通话、导出视频时使用",
    "MTLCompilerService": "Metal 着色器编译服务，App 第一次用到某个图形效果时替它编译",
    "com.apple.WebKit.WebContent": "WebKit 的网页内容进程。Safari 以及所有内嵌网页的 App（邮件、帮助窗口等）每个页面一个",
    "com.apple.WebKit.GPU": "WebKit 的图形进程，替网页做绘制和视频播放",
    "com.apple.WebKit.Networking": "WebKit 的网络进程，替网页发起所有网络请求",
    "com.apple.appkit.xpc.openAndSavePanelService": "“打开”和“存储”对话框的独立进程，出于沙盒隔离，文件选择窗口不在 App 自己的进程里",
    "WindowManager": "台前调度和窗口平铺的管理进程",
    "ControlCenter": "菜单栏右侧的控制中心",
    "Dock": "程序坞，同时负责调度中心和启动台",
    "Finder": "访达，文件管理器和桌面",
    "SystemUIServer": "菜单栏上的系统状态图标",
    "NotificationCenter": "通知中心和桌面小组件的界面",
    "UniversalControl": "通用控制，用同一套键盘鼠标跨设备操作 Mac 和 iPad",
    "WiFiAgent": "菜单栏上的 Wi-Fi 图标和菜单",
    "node": "Node.js 运行时。它是被别的程序启动的，具体在跑什么要看启动它的是谁",
    "python3.10": "Python 解释器。它是被别的程序启动的；这个看板自己的后端也是一个 Python 进程",
    "claude": "Claude Code，Anthropic 的命令行编程助手。它启动的 shell、git、node 等子进程也都算在这一行里",
    "esbuild": "JavaScript 打包工具 esbuild，通常由前端开发服务器启动",
}

# 上面那张表的英文版，页面切到英文时用。键和 SYSTEM 一一对应
SYSTEM_EN = {
    "cfprefsd": "Preferences service. Every app reads and writes its settings (defaults / plist) through it, so it gets busy when many apps are running",
    "mds": "Spotlight's metadata server, which maintains the search index for all disks",
    "mds_stores": "Spotlight's index store; busy while building or updating the index",
    "mdworker_shared": "Spotlight indexing worker that reads file contents one by one to build the search index; shows up in swarms right after many files are copied in",
    "mdworker": "Spotlight indexing worker that reads file contents one by one to build the search index",
    "corespotlightd": "Spotlight's app content indexer, covering content that apps like Mail, Notes and Messages provide",
    "WindowServer": "The window server, which composites every window onto the screen. Busy with many windows, external displays or lots of animation",
    "kernel_task": "The kernel itself. High usage usually means I/O or memory compression, or the Mac deliberately occupying the CPU to cool down when it's too hot",
    "launchd": "Process 1, which starts and looks after every other background service",
    "loginwindow": "The login window, which manages the user session; it handles lock screen, log out and Force Quit",
    "trustd": "Certificate trust service, which checks HTTPS certificates and code-signing certificate chains",
    "securityd": "Keychain and cryptography service",
    "secd": "Keychain sync service (iCloud Keychain)",
    "accountsd": "Accounts service, which manages sign-in state for iCloud, mail and other accounts on behalf of apps",
    "sharingd": "Background service for Continuity features: AirDrop, Handoff and Universal Clipboard",
    "rapportd": "Keeps in touch with nearby Apple devices for Handoff, AirPlay and similar features",
    "remotepairingd": "Pairs with devices like iPhone and iPad (for example Xcode wireless debugging, iPhone Mirroring)",
    "fileproviderd": "File Provider service; iCloud Drive and other cloud drives sync in Finder through it",
    "bird": "iCloud Drive sync daemon",
    "cloudd": "CloudKit service, which syncs data with iCloud on behalf of apps",
    "nsurlsessiond": "Background transfer service; it takes over downloads and uploads that continue after an app quits",
    "UserEventAgent": "System event agent, which listens for events like devices plugging in or network changes and triggers background tasks",
    "universalaccessd": "Accessibility service (Zoom, Reduce Motion, Pointer Control and so on)",
    "distnoted": "Distributed notification service, used by processes to broadcast messages to each other",
    "logd": "Unified logging service, which collects the logs every process writes",
    "powerd": "Power management service, which decides when to sleep, wake and save power",
    "coreaudiod": "Core Audio service; all sound input and output goes through it",
    "bluetoothd": "Bluetooth service",
    "airportd": "Wi-Fi service, which scans for and joins wireless networks",
    "locationd": "Location Services",
    "mDNSResponder": "DNS resolution and Bonjour local network discovery service",
    "configd": "System configuration service, which keeps network settings and similar state",
    "runningboardd": "Process lifecycle service, which decides when each app may run and when it's suspended",
    "lsd": "Launch Services, which records which app opens which kind of file",
    "tccd": "Privacy permissions service, the process behind the camera, microphone and file access prompts",
    "syspolicyd": "System security policy service; Gatekeeper checks of where an app came from and whether it's notarized",
    "apsd": "The long-lived connection for Apple Push Notification service",
    "identityservicesd": "Account and device identity service for iMessage and FaceTime",
    "imagent": "Background agent of the Messages app, which sends and receives iMessages",
    "softwareupdated": "Software Update service",
    "backupd": "Time Machine backup process",
    "fseventsd": "File system events service, which tells other processes which files have changed",
    "diskarbitrationd": "Disk Arbitration service, which mounts and ejects disks",
    "contactsd": "Contacts background service, which syncs contacts and provides contact data to other apps",
    "suggestd": "Siri Suggestions service, which picks contact and event suggestions out of mail, messages and other content",
    "mediaanalysisd": "Content analysis for photos and videos (people, scenes, text); usually runs when on power and idle",
    "photoanalysisd": "People and scene analysis for the Photos app",
    "photolibraryd": "Photos library background service, which manages the library database and iCloud Photos sync",
    "chronod": "Timeline refresh service for desktop widgets",
    "VTDecoderXPCService": "System hardware video decoding service; it decodes for whichever app is playing video",
    "VTEncoderXPCService": "System hardware video encoding service, used for screen recording, video calls and exporting video",
    "MTLCompilerService": "Metal shader compiler service, which compiles a graphics effect the first time an app uses it",
    "com.apple.WebKit.WebContent": "WebKit web content process. Safari and every app that embeds web pages (Mail, help windows and so on) get one per page",
    "com.apple.WebKit.GPU": "WebKit graphics process, which draws pages and plays video for them",
    "com.apple.WebKit.Networking": "WebKit networking process, which makes every network request for web pages",
    "com.apple.appkit.xpc.openAndSavePanelService": "Separate process for the Open and Save dialogs; for sandboxing, the file picker doesn't run inside the app's own process",
    "WindowManager": "Manages Stage Manager and window tiling",
    "ControlCenter": "Control Center on the right of the menu bar",
    "Dock": "The Dock, which also handles Mission Control and Launchpad",
    "Finder": "Finder, the file manager and desktop",
    "SystemUIServer": "System status icons in the menu bar",
    "NotificationCenter": "The Notification Center and desktop widgets interface",
    "UniversalControl": "Universal Control, which uses one keyboard and mouse across a Mac and an iPad",
    "WiFiAgent": "The Wi-Fi icon and menu in the menu bar",
    "node": "Node.js runtime. Another program started it; what it's running depends on who started it",
    "python3.10": "Python interpreter. Another program started it; this dashboard's own backend is a Python process too",
    "claude": "Claude Code, Anthropic's command-line coding assistant. The shell, git, node and other child processes it starts are counted in this row too",
    "esbuild": "The esbuild JavaScript bundler, usually started by a front-end dev server",
}
assert SYSTEM_EN.keys() == SYSTEM.keys()

_DIR_HINT = [
    ("/System/Applications/", "macOS 自带的 App", "App that comes with macOS"),
    ("/System/Library/CoreServices/", "macOS 核心服务，随系统自带", "macOS core service, comes with the system"),
    ("/System/Library/PrivateFrameworks/", "macOS 私有框架里的辅助进程，随系统自带", "Helper process in a private macOS framework, comes with the system"),
    ("/System/Library/Frameworks/", "macOS 系统框架里的辅助进程，随系统自带", "Helper process in a macOS system framework, comes with the system"),
    ("/System/", "macOS 系统组件，随系统自带", "macOS system component, comes with the system"),
    ("/usr/libexec/", "macOS 后台守护进程，随系统自带", "macOS background daemon, comes with the system"),
    ("/usr/sbin/", "macOS 系统管理程序，随系统自带", "macOS system administration program, comes with the system"),
    ("/usr/bin/", "macOS 自带的命令行工具", "Command-line tool that comes with macOS"),
    ("/Library/Input Methods/", "第三方输入法", "Third-party input method"),
    ("/Library/Apple/", "Apple 提供的系统附加组件", "System add-on provided by Apple"),
    ("/opt/homebrew/", "通过 Homebrew 安装的程序", "Program installed with Homebrew"),
    ("/Library/", "安装在系统级目录的第三方组件", "Third-party component installed in a system-wide folder"),
]

_cache = {}


def _mdls(path):
    try:
        out = subprocess.run(
            ["mdls", "-name", "kMDItemDisplayName", "-name", "kMDItemCFBundleIdentifier",
             "-name", "kMDItemAppStoreCategory", "-name", "kMDItemAppStoreCategoryType", "-name", "kMDItemCopyright", "-name", "kMDItemVersion", path],
            capture_output=True, text=True, timeout=5).stdout
    except Exception:
        return {}
    d = {}
    for k, v in re.findall(r'^(kMDItem\w+)\s*=\s*"?(.*?)"?$', out, re.M):
        if v and v != "(null)":
            d[k] = v
    return d


def _man_name(name):
    """man 手册 NAME 一节的那一行，例如 'cfprefsd – defaults server'。"""
    try:
        out = subprocess.run(["man", name], capture_output=True, text=True, timeout=5,
                             env={**os.environ, "MANPAGER": "cat", "MANWIDTH": "200"}).stdout
    except Exception:
        return None
    out = re.sub(r".\x08", "", out)
    m = re.search(r"^NAME\s*\n\s+(.+)$", out, re.M)
    if not m:
        return None
    line = m.group(1).strip()
    return line.split("–", 1)[-1].split(" - ", 1)[-1].strip() or None


def describe(key, path):
    """key 是归并用的组名（App 的包名或进程名），path 是 .app 包路径或可执行文件路径。"""
    ck = (key, path)
    if ck in _cache:
        return _cache[ck]
    # *_en 是页面切到英文时用的；显示名、版权方是 App 自己给的文字，不翻
    info = {"display": None, "what": None, "source": None, "vendor": None, "category": None,
            "what_en": None, "source_en": None, "category_en": None,
            "bundle_id": None, "path": path or None}
    base = os.path.basename(path) if path else key
    if path and path.endswith(".app"):
        md = _mdls(path)
        name = md.get("kMDItemDisplayName")
        if name:
            info["display"] = name[:-4] if name.endswith(".app") else name
        info["bundle_id"] = md.get("kMDItemCFBundleIdentifier")
        info["category"] = md.get("kMDItemAppStoreCategory")
        ctype = md.get("kMDItemAppStoreCategoryType")      # public.app-category.developer-tools，不随系统语言变
        if ctype:
            info["category_en"] = ctype.rsplit(".", 1)[-1].replace("-", " ").capitalize()
        info["vendor"] = md.get("kMDItemCopyright")
        base = base[:-4]
    proc = key if key in SYSTEM else base
    if proc in SYSTEM:
        info["what"], info["source"] = SYSTEM[proc], "内置说明"
        info["what_en"], info["source_en"] = SYSTEM_EN[proc], "Built-in description"
    elif not (path and path.endswith(".app")):
        man = _man_name(base) if base and re.fullmatch(r"[\w.+-]+", base) else None
        if man and man.lower() != base.lower():       # 有些手册的 NAME 只是把名字重复一遍，等于没说
            info["what"], info["source"] = man, "man 手册（英文原文）"
            info["what_en"], info["source_en"] = man, "man page"
    if not info["what"] and path:
        for prefix, hint, hint_en in _DIR_HINT:
            if path.startswith(prefix):
                info["what"], info["source"] = hint, "按所在目录判断"
                info["what_en"], info["source_en"] = hint_en, "Judged by its folder"
                break
    if not info["what"] and path and path.endswith(".app"):
        info["what"] = (info["category"] + "类应用") if info["category"] else "应用程序"
        info["source"] = "App 自己的包信息"
        info["what_en"] = (info["category_en"] + " app") if info["category_en"] else "Application"
        info["source_en"] = "The app's own bundle info"
    _cache[ck] = info
    return info
