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


def user_rules(app, mem_pressure):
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
                f"是 QoS 把它放在 E 核，换到 P 核大约快 2–3 倍")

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


def classify(app, mem_pressure=1):
    custom = user_rules(app, mem_pressure)
    if custom:
        return custom

    cpu = app["cpu_pct"]
    if cpu < IDLE_CPU_PCT:
        return ("空闲", "idle", "CPU 占用不到一个核的 2%")

    if app["pagewait_pct"] > PAGEWAIT_PCT or (mem_pressure >= 2 and app["pageins_s"] > 50):
        return ("换页等待", "mem",
                f"线程有 {app['pagewait_pct']:.0f}% 的墙钟时间卡在缺页上，属于内存容量瓶颈")

    if app["sched_wait"] > SCHED_WAIT_FRAC and cpu > 20:
        return ("排队等核", "sched",
                f"可运行时间里有 {100 * app['sched_wait']:.0f}% 在等调度，核不够用或被 QoS 压着")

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
