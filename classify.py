"""瓶颈判定启发式。输入是 collector 产出的一行 App 指标，输出 (标签, 颜色, 理由)。

没有 sudo 时，每个 App 能看到的是“代理信号”：IPC、P/E 核占比、排队时间、
缺页等待。IPC 低只能说明流水线没在高效退休指令，分不清是 cache miss、
TLB miss、分支误预测还是前端取指跟不上，所以标签里明确写“待 PMU 确认”。
"""

# 阈值是按 M5 实测的量级定的：空转 Python 循环在 P 核 IPC≈8、E 核≈2.4；
# 常见桌面 App（Chrome / Electron）落在 0.9–2.2。
IDLE_CPU_PCT = 2.0
SCHED_WAIT_FRAC = 0.30
PAGEWAIT_PCT = 5.0
BUSY_PROC_PCT = 40.0   # 最忙的进程占到一个核的 40% 以上，才谈得上“被什么卡住”
BUSY_APP_PCT = 80.0
IPC_HIGH = {"P": 3.0, "E": 1.8}
IPC_LOW = {"P": 1.3, "E": 0.9}



def verdict_help():
    """给页面表头的悬浮说明用。和下面的规则共用同一组阈值，按判定的先后顺序列出。"""
    return [
        ["压在 E 核", "sched", f"最忙的进程占到一个核的 70% 以上，但 P 核时间不到 15%。慢是 QoS 调度造成的，和微结构无关"],
        ["疑似访存受限", "stall", "有进程较忙，P/E 两种核上都跑了不少，而 P 核 IPC 不到 E 核的 1.2 倍且低于 1.0。更宽的核没换来更高的 IPC"],
        ["空闲", "idle", f"整个 App 的 CPU 占用不到一个核的 {IDLE_CPU_PCT:.0f}%"],
        ["换页等待", "mem", f"线程有 {PAGEWAIT_PCT:.0f}% 以上的时间卡在缺页上，或者内存压力告警时每秒换入超过 50 页。属于内存容量不够"],
        ["排队等核", "sched", f"CPU 占用超过 20%，并且可运行时间里有 {100 * SCHED_WAIT_FRAC:.0f}% 以上在等调度。核不够用"],
        ["轻载", "light", f"最忙的进程不到一个核的 {BUSY_PROC_PCT:.0f}%，整个 App 不到 {BUSY_APP_PCT:.0f}%。没有哪个线程接近跑满，谈不上瓶颈"],
        ["计算密集", "cpu", f"够忙，并且所在簇的 IPC 高（P 核 ≥ {IPC_HIGH['P']}，E 核 ≥ {IPC_HIGH['E']}）。流水线在高效退休指令，瓶颈就是算力"],
        ["低 IPC", "stall", f"够忙，但所在簇的 IPC 低（P 核 ≤ {IPC_LOW['P']}，E 核 ≤ {IPC_LOW['E']}）。疑似访存或前端停顿，要靠 PMU 确认"],
        ["混合", "mixed", "够忙，IPC 介于上面两者之间"],
        ["活跃", "mixed", "够忙，但这个采样窗口里周期数太少，IPC 算不准"],
        ["系统账户的行", "idle", f"WindowServer 这类系统账户下的进程读不到逐个进程的明细，只按整个应用组（coalition）的数据判：空闲、压在 E 核（整组 CPU ≥ 70% 而 P 核周期占比 < 15%）、轻载（整组 CPU 不到 {BUSY_PROC_PCT:.0f}%，按整组算，不是最忙的单个进程）、计算密集、低 IPC、混合。换页等待、排队等核、疑似访存受限缺逐个进程的数据，跳过"],
    ]


def classify_group(g, clamp=None):
    """系统账户的应用组：只有整组的 CPU 占用、指令数和周期数（分 P 核），没有逐个进程、逐个线程的明细。
    能判的：空闲、压在 E 核、轻载（按整组 CPU，不到 BUSY_PROC_PCT 就算）、计算密集、低 IPC、混合；
    换页等待、排队等核、疑似访存受限缺数据，跳过。
    P 核时间占比用 P 核周期 ÷ 总周期近似（P 核频率比 E 核高，这个比例会比时间占比略偏高）。"""
    note = "；系统进程只按应用组数据判，没算换页等待、排队等核、疑似访存受限"
    cpu = g["cpu_pct"]
    if cpu < IDLE_CPU_PCT:
        return ("空闲", "idle", f"整组 CPU 占用不到一个核的 {IDLE_CPU_PCT:.0f}%" + note)
    p_share = g.get("p_share")
    if p_share is not None and cpu >= 70 and p_share < 0.15:
        why = ("系统停用了整个 P 簇，所有进程都一样" if clamp else "被 QoS 放在 E 核")
        return ("压在 E 核", "sched", f"整组占 {cpu:.0f}% 个核，P 核周期只占 {100 * p_share:.0f}%，{why}" + note)
    kind = "P" if (p_share or 0) >= 0.5 else "E"
    ipc = g["ipc_p"] if kind == "P" else g["ipc_e"]
    if ipc is None:
        ipc = g.get("ipc")
    if ipc is None:
        return ("活跃", "mixed", "周期数太少，IPC 不可信" + note)
    where = "" if p_share is None else f"P 核周期占 {100 * p_share:.0f}%"
    # 轻载：App 看的是最忙的那个进程，系统进程没有逐个进程的数，按整组的 CPU 占用算
    if cpu < BUSY_PROC_PCT:
        return ("轻载", "light", f"整组 CPU 占用 {cpu:.1f}%，不到一个核的 {BUSY_PROC_PCT:.0f}%（按整组算，不是最忙的单个进程），"
                f"谈不上瓶颈；{kind} 核 IPC {ipc:.2f}，{where}" + note)
    if ipc >= IPC_HIGH[kind]:
        return ("计算密集", "cpu", f"{kind} 核 IPC {ipc:.2f}，流水线在高效退休指令；{where}" + note)
    if ipc <= IPC_LOW[kind]:
        return ("低 IPC", "stall", f"{kind} 核 IPC {ipc:.2f}，疑似访存或前端停顿，待 PMU 确认；{where}" + note)
    return ("混合", "mixed", f"{kind} 核 IPC {ipc:.2f}，介于两者之间；{where}" + note)


def user_rules(app, mem_pressure, clamp=None):
    """先于默认规则执行的两条规则，返回 (标签, 颜色, 理由) 或 None。

    返回 None 时走下面的默认规则。app 的字段见 collector._diff。
    """
    busy = app["peak_proc_pct"] >= BUSY_PROC_PCT
    p_share = app["p_share"] or 0.0

    # 规则 1：有进程想跑满，却几乎全在 E 核。慢来自调度策略（后台 QoS），与微结构无关。
    if app["peak_proc_pct"] >= 70 and p_share < 0.15:
        ghz = f"，等效 {app['ghz']:.2f} GHz" if app["ghz"] else ""
        return ("压在 E 核", "sched",
                f"最忙的进程占一个核的 {app['peak_proc_pct']:.0f}%，但只有 {100 * p_share:.0f}% 时间在 P 核{ghz}；"
                + ("系统停用了整个 P 簇，所有 App 都一样，和它自己的 QoS 无关" if clamp
                   else "是 QoS 把它放在 E 核，换到 P 核大约快 2–3 倍"))

    # 规则 2：P/E 两边都跑了不少，P 核 IPC 却没比 E 核高多少，而且绝对值很低。
    # bench/bench.c 实测：追指针（每次 load 都 miss 到内存）在 P 核和 E 核上都是 340–390 周期一次，
    # IPC 都在 0.02 以下，P/E 之比约 0.9；而吃宽度的代码（空转 Python 循环）之比是 3.4。
    # 光看比值不够：被串行依赖链卡住的计算代码比值也只有 1.5，但它的 IPC 在 2 以上，所以再加一个绝对值条件。
    if busy and app["ipc_p"] and app["ipc_e"] and 0.2 <= p_share <= 0.8:
        ratio = app["ipc_p"] / app["ipc_e"]
        if ratio < 1.2 and app["ipc_p"] < 1.0:
            return ("疑似访存受限", "stall",
                    f"P 核 IPC {app['ipc_p']:.2f} 只有 E 核 {app['ipc_e']:.2f} 的 {ratio:.2f} 倍且不到 1，"
                    f"更宽的核没换来更高的 IPC，和实测的追指针负载特征一致；待 PMU 确认")
    return None


def classify(app, mem_pressure=1, clamp=None):
    """clamp 是 thermal.clamp() 的结果：系统把 P 簇停用、E 簇压在最低档时不为 None。"""
    custom = user_rules(app, mem_pressure, clamp)
    if custom:
        return custom

    cpu = app["cpu_pct"]
    if cpu < IDLE_CPU_PCT:
        return ("空闲", "idle", "CPU 占用不到一个核的 2%")

    if app["pagewait_pct"] > PAGEWAIT_PCT or (mem_pressure >= 2 and app["pageins_s"] > 50):
        return ("换页等待", "mem",
                f"线程有 {app['pagewait_pct']:.0f}% 的墙钟时间卡在缺页上，属于内存容量瓶颈")

    if app["sched_wait"] > SCHED_WAIT_FRAC and cpu > 20:
        if clamp:
            cause = f"系统停用了 P 簇，所有线程挤在 {clamp['e_ghz']:.2f} GHz 的 E 核上，是整机被限速，不是这个 App 的问题"
        else:
            cause = "核不够用或被 QoS 压着"
        return ("排队等核", "sched", f"可运行时间里有 {100 * app['sched_wait']:.0f}% 在等调度，{cause}")

    p_share = app["p_share"] or 0.0
    kind = "P" if p_share >= 0.5 else "E"
    ipc = app["ipc_p"] if kind == "P" else app["ipc_e"]
    if ipc is None:
        ipc = app["ipc"]
    if ipc is None:
        return ("活跃", "mixed", "周期数太少，IPC 不可信")

    where = f"{100 * p_share:.0f}% 时间在 P 核"
    if app["peak_proc_pct"] < BUSY_PROC_PCT and cpu < BUSY_APP_PCT:
        return ("轻载", "light", f"没有进程接近跑满一个核，谈不上瓶颈；{kind} 核 IPC {ipc:.2f}，{where}")
    if ipc >= IPC_HIGH[kind]:
        return ("计算密集", "cpu", f"{kind} 核 IPC {ipc:.2f}，流水线在高效退休指令；{where}")
    if ipc <= IPC_LOW[kind]:
        return ("低 IPC", "stall",
                f"{kind} 核 IPC {ipc:.2f}，疑似访存或前端停顿，待 PMU 确认；{where}")
    return ("混合", "mixed", f"{kind} 核 IPC {ipc:.2f}，介于两者之间；{where}")
