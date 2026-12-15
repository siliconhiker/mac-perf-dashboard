**简体中文** | [English](en/apps.md)

# App 表格：数据来源、判定规则和已验证的事实

本文说明 App 表格的列结构、子进程展开与三色区分、各列的数据来源、瓶颈判定规则，以及在本机验证过的事实。回到 [README](../README.md)。

## 表格结构、树形子进程与三色区分

App 表格共 **13 列**，采用固定比例列宽设计，在 **1280px** 窗口下无需横向滚动（早期的“等效频率”列已移除，“依据”列改为**悬停判定标签**弹出查看，紧凑数字格式显示 `mW`/`mWh`/`M`/`G`/`k`；窗口窄于 1180 / 1080 / 980px 时依次自动隐藏 `ANE`、`磁盘`、`IPC` 列，低于 760px 才允许横向滚动）：

`App` · `判定` · `CPU（P 核 / E 核）` · `近 N 分钟`（60 点 CPU 走势）· `GPU` · `ANE` · `功耗` · `累计能耗` · `IPC` · `内存` · `磁盘` · `排队` · `空闲唤醒/秒`

- **按应用组合并 + 树形展开子进程**：同一应用组（resource coalition）下的辅助进程合并为主行；包含多类子进程的 App 左侧显示 `▸`，点击可按子进程可执行名展开树形明细（显示各子进程的 P/E 核 CPU、IPC、内存、磁盘、排队与空闲唤醒；低活跃子进程默认折叠成一行，可再点展开）。
- **蓝 / 灰 / 绿三色区分**：
  - **蓝色（可见 App）**：组内有前台 App（有 Dock 图标、`lsappinfo` 中 `type="Foreground"`）。
  - **灰色（后台进程）**：当前用户下的菜单栏小工具、后台代理或命令行进程。
  - **绿色（系统账户）**：`WindowServer` 等系统账户（uid < 500 或 nobody）下的全部应用组；其他登录用户的合成一行“其他用户”，读不到名字的小组不成行。后两类在 Overview“每核占用”中合称“用户不可见的”。
- **整机性能钳制横幅**：当 `thermal.clamp()` 检测到系统停用整个 P 簇、E 簇有负载却锁在最低频 ≥ 60 秒时，表格上方会显示警示横幅，同时更新“压在 E 核”“排队等核”的判定依据，避免把系统级限速误归咎于单个 App（见 [thermal.md](thermal.md)）。
- **排序与防抖**：支持按 CPU、GPU、功耗、累计能耗、内存、排队、空闲唤醒、P 核占用 8 个维度排序（服务端从全机全部 App 按该指标取前 60，前端用 EMA 平滑排序顺序并展示前 25 行）。

## 每一行是什么

把鼠标停在 App 名称上会弹出说明。信息由 `appinfo.py` 提供，按下面的顺序找，都不靠猜：

1. 有 `.app` 包的，从包自己的信息里读本地化名称、类别、版权方和包标识（`mdls`）。比如 `QQLive` 显示为“腾讯视频”，`VideoFusion-macOS` 显示为“剪映专业版”。
2. 没有包的系统进程，先查 `appinfo.py` 里内置的中文说明表（`cfprefsd`、`mdworker_shared`、`WindowServer` 等约 70 个）。
3. 查不到的，取 man 手册 NAME 一行的英文原文。
4. 再不行，按可执行文件所在的目录说明它属于哪一类。

弹窗里的“说明来源”一栏标明了用的是哪一种。想给某个进程补说明，往 `SYSTEM` 字典里加一行即可。

## 数据从哪来

| 指标 | 来源 | 权限 |
| --- | --- | --- |
| 每进程周期数、指令数、P 核上的周期/指令、能耗、可运行时间、缺页等待 | `proc_pid_rusage(RUSAGE_INFO_V6)` | 自己的进程无需 sudo |
| 每进程唤醒次数 | 同上的 `interrupt_wkups`（所有核上的唤醒总数）和它的子集 `pkg_idle_wkups`（空闲唤醒，实测累计值和 `top -stats idlew` 逐进程完全相等）。表里“空闲唤醒/秒”一列有应用组数据时用应用组的；悬停里的“估算落在 P 核上的唤醒”是逐进程的 唤醒总数 × P 核时间占比，再按 App 相加，内核不按核的类型记唤醒 | 自己的进程无需 sudo |
| 每个应用组的空闲唤醒、全部唤醒、指令数和周期数（P 核单独一份）、磁盘读写字节 | `coalition_info_resource_usage`：`platform_idle_wakeups`、`interrupt_wakeups`、`cpu_instructions` / `cpu_cycles` / `cpu_pinstructions` / `cpu_pcycles`、`bytesread` / `byteswritten`。组里已经退出的进程也算在账上 | 无需 sudo，系统账户的进程也读得到 |
| 每核占用 | Mach `host_processor_info` | 无需 sudo |
| 内存压力、压缩器、换页 | `vm_stat`、`kern.memorystatus_vm_pressure_level` | 无需 sudo |
| 前台 App（判断“用户可见”） | `lsappinfo list` 里 type 是 `Foreground` 的进程 | 无需 sudo |
| 每核 PMU 事件（前后端停顿、L1D/L2/TLB miss、误预测） | 私有框架 kperf + kperfdata | root |

除 PMU 外，上面这些都在每个 App 采样周期读一次（`--interval`，默认 30 秒，页面上“App 采样每 N 秒”可改），表里的数是这一个周期的平均。

## 功耗、ANE、IPC、磁盘、空闲唤醒几列

| 列 | 是什么 | 怎么算 |
| --- | --- | --- |
| IPC | 每个周期执行的指令数，P 核和 E 核合在一起，悬停看分开的 | 当前用户的 App 用逐进程的 `rusage` 计数器；系统账户的进程行用应用组的计数器 |
| 磁盘 | 每秒读写磁盘的量（MB/s），悬停看读、写分开的 | 应用组的 `bytesread` / `byteswritten`，含组里已退出的进程；没自成一组的进程（并入上级的）不单独记 |
| 空闲唤醒/秒 | 每秒把芯片从空闲状态叫醒多少次。原来这一列是“P 核唤醒/秒”（估算），2026-12-14 改成空闲唤醒：核本来就在忙时的唤醒几乎不额外花电，耗电看的是把芯片叫醒的那些。悬停看全部唤醒次数和估算的 P 核唤醒 | 应用组的 `platform_idle_wakeups`，系统进程也有；排序按钮“空闲唤醒”按它排 |
| 功耗 | 这个 App（含它的辅助进程）最近一个采样周期分到的平均功率，W（< 1 W 显示 mW）；后面的百分比是占同一时段整机功率（`PSTR`）的比例。悬停可看 CPU、ANE、GPU 实测分摊和模型对照 | P 核、E 核、CPU 缓存、GPU 四路电源轨的**实测**功率，各自先减去严格按空闲门槛过滤出的底数（`apppower.py`：逐路先筛选真正空闲样本，优先取最近 7 天日志 ≥ 10 个空闲分钟的第 25 百分位 → 退回最近 6 小时内存 ≥ 24 个空闲 5 秒点的第 20 百分位 → 再退回芯片配置 `floorDefaults` → 无配置按 0；详情见 [architecture.md](architecture.md)）。剩下的动态部分：CPU 三路合在一起，按各应用组的 CPU 模型能耗 + ANE 模型能耗的比例分；GPU 按各组的 GPU 模型能耗的比例分。分母取全部应用组之和与 CLPC 整体值里大的那个，再加四条护栏（CPU 全闲且 ANE 不跑时不分、系数封顶 1.5、GPU 每组不超过峰值 × 1.2 × GPU 时间占比、无 CLPC 时按簇扣留），分不下去的记进“没列出”（`apppower.alloc`，和 SiLens 的 `AppPower.run` 同一套）。模型能耗来自内核 `coalition_info_resource_usage`，无需 root，系统进程也读得到 |
| 累计能耗 | 自本次看板启动以来该 App 累计消耗的电能（Wh / mWh） | 每个采样周期用 `power_total_w × dt / 3600` 累加（截断 App 列表之前计算，不漏排在后面的 App），看板重启后清零 |
| 走势（近 N 分钟） | 最近 60 个采样点的 CPU 占用迷你折线图 | 覆盖 `60 × App 采样间隔`（默认 30 秒时即近 30 分钟），对快照里的全部行持续记录，切换排序时新露出的行也有历史 |
| ANE | 这个应用组在 Neural Engine 上的模型能耗（W / mW） | 同上的 coalition 记账（`ane_energy_nj`），是芯片的模型值，不是实测。ANE 没有自己的电源轨，和 P 核共用一路（M1/M5 上均为 `PP0b`），所以“功耗”列里已经按模型比例把 ANE 分进去了，这一列只是对照 |

几点说明：

- **按应用组算，不按进程。** 一个 App 和它的辅助进程是一组。终端里起的命令（比如 `python3`）不是自己一组，能耗记在启动它的那个 App 头上，所以表里这种行的功耗显示“并入上级”，不重复分。
- **系统进程也有行。** 系统账户下的应用组全部单独成行（如 `WindowServer`，和用户自己的同名时加“（系统）”），名称标为绿色。判定按应用组数据走 `classify.classify_group()`：空闲（整组 CPU < 2%）、压在 E 核（整组 CPU ≥ 70% 而 P 核周期占比 < 15%，用 P 核周期 ÷ 总周期近似）、轻载（整组 CPU < 40%，按整组算而非单个进程）、计算密集、低 IPC、混合（若触发整机性能钳制，会在悬停依据里说明）；换页等待、排队等核、疑似访存受限缺逐个进程的数据，跳过并在悬停依据中写明。它们的 CPU、内存、IPC、磁盘、空闲唤醒、GPU 时间都来自应用组记账；排队时间读不到，显示“–”。
- **替别人干的活记在干活的人头上。** 系统服务替某个 App 做的视频编码、窗口合成，记在系统服务那一组；内核的 GPU `billed_to_me` / `billed_to_others` 字段在 macOS 27 上一直是 0，没法把它记回去。
- **分不到 App 的部分**（底数、没列出的系统进程、内核、一闪而过的进程）在 Overview 的“功率拆解”里，不在这张表。
- 内存、SSD、屏幕不分给 App。细节和实测见 [power.md](power.md) 的“三种功耗数据”里“按应用组的模型能耗”一段，和“Neural Engine 在哪一路”。

内核本来就在给每个任务记固定计数器（周期、指令），`rusage` 只是把账本读出来，所以每 App 的 IPC 不需要特权。可配置计数器要改 PMU 寄存器，只有 root 能做，而且读回来的是“每个核”的数，归不到进程；Instruments 是靠 kperf 采样加线程切换事件才做到按线程归因的。

## 已在本机验证的事实（M5，macOS 27.2.1，SIP 开启）

- `rusage` 的时间字段单位是 mach tick（×125/3 纳秒），不是纳秒。
- `ri_runnable_time` 包含在核上运行的时间：30 个空转进程抢 10 个核时，CPU 时间 17 s，可运行时间 60 s。两者之差就是排队时间。
- `ri_pcycles / ri_cycles` 能区分 P/E 核：默认 QoS 的空转循环 P 核占比 1.00、4.35 GHz；`taskpolicy -b` 后占比 0.00、1.66 GHz。
- 本机的事件库是 `/usr/share/kpep/cpu_100000c_2_1d5a87e8.plist`，共 136 个事件，包含 `ARM_STALL_FRONTEND/BACKEND`、`L1D_CACHE_MISS_LD`、`PL2_CACHE_MISS_LD`、`L1D_TLB_MISS`、`BRANCH_MISPRED_NONSPEC`，10 个事件能同时放进计数器（`--check` 通过）。
- 逻辑核 0–5 是 E 核，6–9 是 P 核：`taskpolicy -b` 的空转循环点亮 0–5，默认 QoS 点亮 6–9。
- 约 30% 的进程 `rusage` 读不到，全部属于其他用户（root 211 个，其余是 `_windowserver` 这类系统账号）；自己名下的 846 个全部可读。但按应用组（coalition）可以读到它们：全机所有应用组的 CPU 加起来是各核实际总占用的约 97%（实测 156.6% 对 160.0%），剩下的是内核和中断。所以 Overview 的拆分、App 表的系统进程行都按应用组读。

Overview“每核占用”卡片按应用组把总 CPU 占用分成两份（`apppower.groups_summary`）：

- **用户可见的 App**：组里有前台 App 进程的应用组，也就是有 Dock 图标、能切到前台的 App 连同它的子进程。前台 App 用 `lsappinfo list` 判断：type 是 `Foreground` 的进程（不需要 root，读一次约 50 ms，每次采样读一次）。
- **用户不可见的**：其余全部应用组，包括菜单栏小工具（`UIElement`）、后台服务和守护进程（`BackgroundOnly`）、系统账户的进程；再加上没进任何应用组的内核和中断（全机总占用减去可见那份）。

占比后面是这一份的 **IPC**，P 核、E 核分开：这一份里所有应用组的指令数之和 ÷ 周期数之和（先加再除，不是平均各组的 IPC）。内核和中断的计数器读不到，不在里面。悬停看 IPC 占本机实测峰值（P 10.0、E 5.96）的比例和这一份的空闲唤醒次数。原来 P 核、E 核频率那两行后面的 IPC 去掉了，IPC 只在这里。

每行下面再写一行“最多：”，是这一份里 CPU 占用最多的应用组，以及它占全机的比例：

- CPU：它的 CPU 占用 ÷ 总 CPU 占用；
- GPU：它的 GPU 时间 ÷ 全部应用组的 GPU 时间之和；
- ANE：它的 ANE 模型功率 ÷ 全部应用组的 ANE 模型功率之和。

GPU、ANE 几乎没在用时（所有 App 合计 GPU 时间不到 0.5%，或 ANE 不到 5 mW）显示“–”，免得一点点噪声算出 100%。
- 上次采样之后才启动的进程，累计值整份计入本窗口，所以 git、rg 这类短命子进程会算到父 App 头上；在两次采样之间启动又退出的进程仍然看不到。

- `pmu_helper` 的 root 路径已由用户 sudo 运行通过（2026-11-30）：10 个事件在 10 个核上都有读数。P 簇 IPC 约 2.0、E 簇约 1.1，和逻辑核 6–9 是 P 核的判断一致。
- `PL2_CACHE_MISS_LD` 在 E 核上恒为 0，在 P 核上正常，说明这个事件 E 核没有实现；页面上 E 簇的 L2 一栏显示为缺失。

- 分支误预测代价：P 核约 18 周期，E 核约 14 周期。`bench/bench.c` 里同一段循环，分支方向固定时 P 核 4.0 周期/次、E 核 6.1；方向随机（50% 误预测）时 P 核 12.9、E 核 13.1。差值除以误预测次数就是代价，Top-Down 分析按这两个数折算“误预测”份额。
- 访存停顿的代价按周期算，P 核和 E 核差不多：在 512 MB 的随机环上追指针，P 核 388 周期/次（4.4 GHz，约 87 ns），E 核 340 周期/次（1.6 GHz，约 210 ns）。E 核是在后台 QoS 下测的，没法在默认 QoS 下把进程固定到 E 核。
- `xctrace list templates` 里有 CPU Counters、Processor Trace、System Trace、Time Profiler 等模板；`powermetrics` 不带 sudo 会直接报 “must be invoked as the superuser”。

- 以 root 身份能读到所有进程：用户 sudo 运行 `collector` 的可读数是 1214 / 1214，普通身份约 870 / 1214。所以 `sudo python3 server.py` 可以把 WindowServer、kernel_task 这些也归到表里。但这样是以 root 跑一个 Web 服务，而且“重新测量”按钮会编译并执行 `bench/` 下的程序，那个目录普通用户可写，日常不建议这么用。

## 瓶颈判定

规则在 `classify.py`，悬停在判定标签上可查看完整依据。普通 App 行按顺序判：`user_rules()`（压在 E 核 / 疑似访存受限）→ 空闲（< 2%）→ 换页等待（缺页等待 > 5% 或内存压力告警时换入 > 50 页/秒）→ 排队等核（CPU > 20% 且排队占比 > 30%）→ 轻载（最忙进程 < 40% 且整组 < 80%）→ 按所在簇的 IPC 分成计算密集 / 混合 / 低 IPC。系统账户行运行 `classify_group()`（见上文）。当检测到整机性能钳制（`thermal.clamp()`）时，“压在 E 核”与“排队等核”的依据会自动注明属于系统层面限速。

IPC 不能跨簇直接比较，但原因和频率关系不大：实测一次访存停顿在两种核上都是 340–390 周期。差别主要来自宽度，吃宽度的代码 P 核 IPC 是 E 核的 3.4 倍，被串行依赖链卡住的代码只有 1.5 倍，访存受限的代码约 0.9 倍。阈值因此按簇分开设。阈值按本机量级设定（P 核高 3.0、低 1.3；E 核高 1.8、低 0.9），可以直接改。`user_rules()` 先于默认规则执行，目前有两条：“压在 E 核”（有进程想跑满却几乎全在 E 核）和“疑似访存受限”（P 核 IPC 不到 E 核的 1.2 倍且低于 1.0）。

瓶颈判定里没有用内存带宽。2026-12-13 起页面 Overview 显示整机的内存读写带宽（内存控制器的统计，见 [power.md](power.md) 的“内存读写带宽”），但它是整机的数，归不到单个 App，所以判定规则没有用它。

## 其他工具

本机只装了 `powermetrics` 和 `xctrace`，其余几项没有安装，说法来自各项目自己的说明。

- `powermetrics`（系统自带，必须 sudo，已在本机确认）：每簇频率、驻留、功耗，每进程能耗。
- `xctrace` / Instruments（已在本机确认有 CPU Counters 模板）：能按线程采 PMU 事件，适合对单个 App 深挖。
- [`macmon`](https://github.com/vladkens/macmon)：不需要 sudo，通过 IOReport 读 CPU、GPU、ANE 的功耗和温度。它的 README 提到新系统上 IOReport 的能耗计数器可能停止更新，需要走另一条未公开的路径。
- [`asitop`](https://tlkh.github.io/asitop/)：包装 `powermetrics`，因此需要 sudo。
- [`Stats`](https://github.com/exelban/stats)、[`btop`](https://github.com/aristocratos/btop)：菜单栏和终端的通用监控，没有 PMU。
- ibireme 的 `kpc_demo`：kperf/kperfdata 用法的参考实现，`pmu_helper.c` 的调用顺序参照它。
