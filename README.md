# Mac 负载看板

按 App 汇总 CPU、P/E 核占比、IPC、等效频率、内存和排队时间，并给出瓶颈判定。只用 Python 标准库，无需安装依赖。

![截图](docs/screenshot.png)

![散热与降频](docs/screenshot-thermal.png)

## 启动

```bash
python3 server.py            # 然后打开 http://127.0.0.1:8765
```

可选参数：`--port 8765 --interval 30 --thermal-interval 5`。默认每 30 秒采样一次，后端连同它启动的子进程实测平均约 0.2% 个核；想看得更细可以调小，比如 `--interval 5`（约 0.9% 个核）。间隔是采样窗口的秒数，页面按同样的节奏刷新；行的先后按平滑后的 CPU 占用排，所以不会每次刷新都换位。

想看 cache / TLB / 分支误预测和全系统 top-down，需要另开一个终端跑 root 采集器：

```bash
clang -O2 -o pmu_helper pmu_helper.c
./pmu_helper --check                  # 不需要 root，只检查事件名能否解析
sudo ./pmu_helper run/pmu.json 2      # 需要 root
```

采集器会调用 `kpc_force_all_ctrs_set(1)`，把系统留给电源管理用的那几个计数器也占掉，运行期间和 Instruments 的 CPU Counters 互斥；退出时会还回去。

采集器在运行时，页面右上角的面板会自动从提示变成 top-down 条形图。停掉它（Ctrl-C）面板就退回提示。

## 散热与降频

页面上的“散热与降频”卡片用来回答：机器是不是因为发热在限制性能，什么时候开始的，限了多少。全部不需要 sudo。

采集由 `thermal_helper.c` 完成，`server.py` 启动时会自动编译并拉起它，默认每 5 秒一个点（`--thermal-interval` 可改）。历史留在后端内存里，最多 6 小时，所以页面没开着的时候也在记。热压力等级的每一次变化另外追加到 `run/thermal_events.jsonl`，重启后还能查到之前什么时候热过。

| 画的是什么 | 来源 |
| --- | --- |
| 热压力等级（Nominal / Moderate / Heavy / Trapping / Sleeping） | notify 键 `com.apple.system.thermalpressurelevel`，按公开资料它就是 `sudo powermetrics -s thermal` 里 Current pressure level 的来源；这里没有 root，没有直接对比过 |
| P 簇、E 簇的平均频率和用到的最高档 | IOReport 的 `CPU Stats / CPU Complex Performance States`：各簇在每个调频档位上的停留时间，档位对应的频率用 ioreg 里的调频表 |
| 整机功率 | SMC 键 `PSTR` |
| P 核、E 核功率 | 所有可读进程的 `ri_penergy_nj`、`ri_energy_nj` 增量之和，只包含当前用户的进程，比实际偏小 |
| 温度 | SMC 的 `Tp*`（P 核管芯）、`Te*`（E 核管芯）、`TVS0/1`、`Ts0P/Ts1P`（掌托）、`TB*T`（电池），每组取最大值 |

怎么读图：

- 底色是主信号。顶上一条色带是等级，离开 Nominal 的时段整列铺上底色（Moderate 黄、Heavy 红）。
- 频率要和负载一起看。平均频率下降可能只是没活干；簇一直占满而频率往下掉，才是被限频。卡片底部折叠起来的表把这件事按等级汇总了：同样是 P 簇占满，各等级下的平均频率和用到的最高档分别是多少。
- 图上只画频率和温度两组曲线。功率和“用到的最高档”不画（实际用起来太乱），鼠标移到图上的浮窗里有。
- 这台机器没有风扇，限的是机身表面温度，所以管芯温度会误导人：被限频之后 P 核温度反而在降，而 `TVS1` 还停在 45 ℃ 上下。

2026-12-06 在本机观察到的过程（10 个线程空转把 10 个核占满，同时还有一个本来就在跑的转写任务，室温下放在桌面上）：只测了两轮，数值是这两轮里看到的，不是规格。

| 阶段 | 热压力等级 | P 簇（4 个核都在跑）| 整机功率 | P 核最高温度 | `TVS1` |
| --- | --- | --- | --- | --- | --- |
| 刚开始满载 | Nominal | 平均 4.0 GHz，最高档 4.2–4.46 | 23–26 W | 几秒内升到 95–100 ℃ | 第一分钟从 34 ℃ 升到 39 ℃，之后越来越慢，接近 44 ℃ 时约每分钟 1 ℃ |
| 约 2 分钟后 | Moderate（`TVS1` 过 43 ℃ 时进入）| 平均 3.7 GHz | 24 W | 100 ℃ 上下 | 43–45 ℃ |
| 约 4 分钟后 | Heavy（`TVS1` 过 45 ℃ 时进入）| 一路压到 1.4–1.6 GHz，最高档 1.6–1.8 | 19 W | 降到 83 ℃ | 停在 45–46 ℃ |
| 停掉负载 | 约 1 分钟回 Moderate，再 40 秒回 Nominal | – | 6 W | 54 ℃ | 降到 44 ℃ 退出 Heavy，41–42 ℃ 回到 Nominal |

也就是说 Heavy 下 P 簇的频率只有 Nominal 时的四成左右，同一个任务会慢一倍多。另外两点：

- 等级还是 Nominal 的时候，见过两次 P 核管芯到 101–102 ℃ 时频率短暂回落（4.46 掉到 3.5 GHz 上下）。推测是管芯温度自己的限制，比机身表面那一路快得多，而且不反映在等级上；样本太少，当时也有别的任务在跑，还不能算确认。
- 记录里有一条只持续 5 秒的 Nominal → Heavy → Nominal，紧接着就是 9 分钟没有数据，电源日志里同一时刻有 darkwake 相关的记录，推测是进入睡眠时的瞬时值，只见过这一次。睡眠期间没有数据，图上是空白。

几个读不到或者不可靠的东西：

- IOReport 的 `Energy Model` 组（各簇、各核的能耗，powermetrics 的 CPU Power 就来自它）不带 root 读到的是冻结的值：8 个线程空转约 40 秒，`ECPU`、`PCPU`、`CPU Energy` 一个数都没变，只有 `GPU Energy` 在走。所以各簇功率改用进程的能耗记账来估。
- SMC 的键没有官方文档。`TVS0/1` 被当作“机身表面估算值”是按行为推断的：它变化慢（管芯十几秒内升了 50 ℃，它一分钟只升 5 ℃），而且两轮测试里进入 Moderate、Heavy 时它都分别在 43 ℃、45 ℃ 上下；回落时的数值不那么固定，所以它不一定是唯一的依据。`Ts0P/Ts1P` 在整个过程中只从 30 ℃ 升到 31 ℃。
- `powermetrics` 本身需要 root，这里没有用它。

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
| 每进程唤醒次数（表里的“唤醒/秒”） | 同上，`interrupt_wkups` 是全部唤醒，`pkg_idle_wkups` 是其中把芯片从空闲叫醒的部分（后者是前者的子集，不能相加）。实测 `pkg_idle_wkups` 的累计值和 `top -stats idlew` 逐进程完全相等，也就是活动监视器的“闲置唤醒”；没有 root，没有和 `sudo powermetrics --samplers tasks` 直接对比过 | 自己的进程无需 sudo |
| 每核占用 | Mach `host_processor_info` | 无需 sudo |
| 内存压力、压缩器、换页 | `vm_stat`、`kern.memorystatus_vm_pressure_level` | 无需 sudo |
| 每核 PMU 事件（前后端停顿、L1D/L2/TLB miss、误预测） | 私有框架 kperf + kperfdata | root |

内核本来就在给每个任务记固定计数器（周期、指令），`rusage` 只是把账本读出来，所以每 App 的 IPC 不需要特权。可配置计数器要改 PMU 寄存器，只有 root 能做，而且读回来的是“每个核”的数，归不到进程；Instruments 是靠 kperf 采样加线程切换事件才做到按线程归因的。

## 已在本机验证的事实（M5，macOS 27.2.1，SIP 开启）

- `rusage` 的时间字段单位是 mach tick（×125/3 纳秒），不是纳秒。
- `ri_runnable_time` 包含在核上运行的时间：30 个空转进程抢 10 个核时，CPU 时间 17 s，可运行时间 60 s。两者之差就是排队时间。
- `ri_pcycles / ri_cycles` 能区分 P/E 核：默认 QoS 的空转循环 P 核占比 1.00、4.35 GHz；`taskpolicy -b` 后占比 0.00、1.66 GHz。
- 本机的事件库是 `/usr/share/kpep/cpu_100000c_2_1d5a87e8.plist`，共 136 个事件，包含 `ARM_STALL_FRONTEND/BACKEND`、`L1D_CACHE_MISS_LD`、`PL2_CACHE_MISS_LD`、`L1D_TLB_MISS`、`BRANCH_MISPRED_NONSPEC`，10 个事件能同时放进计数器（`--check` 通过）。
- 逻辑核 0–5 是 E 核，6–9 是 P 核：`taskpolicy -b` 的空转循环点亮 0–5，默认 QoS 点亮 6–9。
- 约 30% 的进程 `rusage` 读不到，全部属于其他用户（root 211 个，其余是 `_windowserver` 这类系统账号）；自己名下的 846 个全部可读。它们的 CPU 连同内核、活不过一个采样窗口的进程，一起显示为“未归到 App”。
- 上次采样之后才启动的进程，累计值整份计入本窗口，所以 git、rg 这类短命子进程会算到父 App 头上；在两次采样之间启动又退出的进程仍然看不到。

- `pmu_helper` 的 root 路径已由用户 sudo 运行通过（2026-11-30）：10 个事件在 10 个核上都有读数。P 簇 IPC 约 2.0、E 簇约 1.1，和逻辑核 6–9 是 P 核的判断一致。
- `PL2_CACHE_MISS_LD` 在 E 核上恒为 0，在 P 核上正常，说明这个事件 E 核没有实现；页面上 E 簇的 L2 一栏显示为缺失。

- 分支误预测代价：P 核约 18 周期，E 核约 14 周期。`bench/bench.c` 里同一段循环，分支方向固定时 P 核 4.0 周期/次、E 核 6.1；方向随机（50% 误预测）时 P 核 12.9、E 核 13.1。差值除以误预测次数就是代价，top-down 面板按这两个数折算“误预测”份额。
- 访存停顿的代价按周期算，P 核和 E 核差不多：在 512 MB 的随机环上追指针，P 核 388 周期/次（4.4 GHz，约 87 ns），E 核 340 周期/次（1.6 GHz，约 210 ns）。E 核是在后台 QoS 下测的，没法在默认 QoS 下把进程固定到 E 核。
- `xctrace list templates` 里有 CPU Counters、Processor Trace、System Trace、Time Profiler 等模板；`powermetrics` 不带 sudo 会直接报 “must be invoked as the superuser”。

- 以 root 身份能读到所有进程：用户 sudo 运行 `collector` 的可读数是 1214 / 1214，普通身份约 870 / 1214。所以 `sudo python3 server.py` 可以把 WindowServer、kernel_task 这些也归到表里。但这样是以 root 跑一个 Web 服务，而且“重新测量”按钮会编译并执行 `bench/` 下的程序，那个目录普通用户可写，日常不建议这么用。

## 内存延时与带宽

`bench/membench.c` 测两件事，结果存在 `bench/membench.json`，看板底部的“内存延时与带宽”卡片会画出来，卡片上有“重新测量”按钮（约 20 秒）。也可以手动跑：

```bash
cd bench && clang -O3 -o membench membench.c && ./membench > membench.json
```

2026-11-30 在本机测到的数（P 核很稳定，E 核和单线程带宽每次跑会有两三成的波动）：

| 访存落在哪一层 | P 核 | E 核 |
| --- | --- | --- |
| 调频范围 | 1.31 – 4.46 GHz，19 档 | 0.97 – 3.05 GHz，8 档 |
| 典型工作频率 | 有线程跑满时 4.46 GHz；日常零星负载平均 2 – 3.9 GHz | 日常平均 1.2 – 1.3 GHz；短时突发到 3.05 GHz |
| L1 命中 | 1.34 ns，6 周期 | 1.64 ns，5 周期 |
| L2 命中，工作集 256 KB – 1 MB | 约 3 ns，14 周期 | 约 4.7 ns，16 周期 |
| L2 命中，工作集 2 – 8 MB | 约 6 – 7 ns，30 周期左右 | 超过 4 MB 就开始掉出 L2 |
| 到内存，TLB 命中 | 27 ns，约 125 周期 | 55 – 170 ns，波动大 |
| 到内存，TLB 缺失 | 90 ns，约 400 周期 | 95 – 240 ns，波动大 |

- 内存控制器：设备树（`ioreg -l`）里 `amcc-count` = 1、`dcs-count-per-amcc` = 8、`dcs-channel-enable-mask` = 0xff，也就是 1 个控制器带 8 个通道。LPDDR5 每通道 16 根数据线，共 128 根；每根 9600 Mb/s 时合计 153.6 GB/s，和 Apple 公布的数一致。9600 这个速率是推算的：`dram-saca-freqs` 里最高一档是 1200 MHz，按 LPDDR5 时钟与数据 1:8 的关系正好是 9600 Mb/s；M4 的 120 GB/s 同理对应 7500 Mb/s。
- 带宽对多线程的含义：单个 P 核已经能用掉总带宽的六到八成，所以顺序扫大数组这类负载加线程几乎不涨（1 核 80 – 114，4 核 115 – 125 GB/s），带宽就是它的天花板；而对绝大多数受延时限制的负载，带宽用不满。
- 频率的来源：调频档位表读自 `ioreg` 里的 `voltage-states1-sram`（E 簇：972、1152、1584、1992、2352、2700、2964、3048 MHz）和 `voltage-states5-sram`（P 簇：1308 到 4464 MHz）。哪张表属于哪个簇没有文档，是按最高档和实测最高频率对上的。实测用 `bench/freq.c`：周期数除以占用的 CPU 时间。
- 表里的纳秒数取的是最快的一段。P 核那一段跑在 4.46 GHz；E 核那一段跑在 3.05 GHz 左右，而 E 核全程平均只有 1.4 – 1.8 GHz，所以 E 核日常的实际延时按纳秒算要再长一倍左右，按周期算不变。
- 后台 QoS 的线程即使跑满，E 核也停在约 1.2 GHz；用 `taskpolicy -b` 启动的进程同样如此，而且 QoS 调不上去。
- P 核的 L2 内部有两级台阶（1 MB 以内约 14 周期，2 MB 以上约 30 周期），原因没有查清。
- P 核曲线在 16 MB 之后没有单独的平台。这不说明 L2 之后没有缓存，见下面“有论文佐证”一节：SLC 和 L2 互斥且更小，表现出来只是 L2 的容量往外延了一截。工作集 32 MB、TLB 命中时每次只要 37 到 55 周期，比“只有 16 MB 的 L2”该有的约 78 周期低，和 SLC 存在是相容的。
- 带宽：单个 P 核 triad 约 80 – 114 GB/s，4 个 P 核约 115 – 125 GB/s，全部 10 核顺序写最高 133 GB/s，是 Apple 公布的 153 GB/s 的 87%。E 核单线程约 20 – 40 GB/s，6 个 E 核约 30 – 70 GB/s。

## 核的微架构（实测）

`bench/uarch.c` 加上 `gen_uarch.py` 生成的手写汇编，测两种核的流水线宽度、各类执行单元的吞吐和乱序窗口。结果存在 `bench/uarch.json`，架构卡片里的 P 核图、E 核图和对比表都从它读。

```bash
cd bench && python3 gen_uarch.py && clang -O2 -o uarch uarch.c uarch_asm.S && ./uarch > uarch.json
```

2026-11-30 在本机测到的数，重复三次吞吐部分完全一致：

| 项目 | P 核 | E 核 |
| --- | --- | --- |
| 流水线宽度 | 10 条/周期 | 6 条/周期 |
| 整数加法 | 7.7 条/周期 | 4 条/周期 |
| 整数乘法 | 2 条/周期 | 1 条/周期 |
| 浮点加法 | 4 条/周期 | 3 条/周期 |
| load / store | 3 / 2 条/周期 | 2 / 1 条/周期 |
| 不跳转的条件分支 | 3 条/周期 | 2 条/周期 |
| 连续的跳转分支 | 约 2 周期一条 | 约 2.8 周期一条 |
| 乱序窗口，填充指令写寄存器 | 400 – 416 条 | 176 – 192 条 |
| 乱序窗口，填充指令是 nop | 至少 3072 条 | 至少 896 条 |
| 分支误预测代价 | 约 18 周期 | 约 14 周期 |

- 吞吐是整条流水线里最窄一环的值，所以这些数是各类执行单元个数的下限。
- nop 填充的窗口只有下限：填充指令多到一定程度，它自己的耗时盖过了 miss，重叠和串行就分不开了。
- 这个基准会 `mlock` 256 MB 内存。不钉住的话，内存吃紧时系统会把页压缩掉，测到的是解压而不是 cache miss。
- 没有测的：分支预测器规模、TLB 条目数、浮点和 SIMD 的物理寄存器数、load 和 store 队列深度。

## 核降频时，缓存和内存跟不跟着降

`bench/fscale.c` 让同一种核跑在不同频率下（中间插不同长度的休眠），逐段记录频率和每次访存的周期数，再拟合成“周期数 = 固定周期 + 固定纳秒 × 频率”。2026-11-30 的结果：

| 层 | P 核 | E 核 | 结论 |
| --- | --- | --- | --- |
| L1 | 6.0 周期，2.0 – 4.5 GHz 下不变 | 5.2 周期，1.0 – 3.0 GHz 下不变 | 跟核同一个时钟 |
| L2 | 13.5 周期，2.0 – 2.8 GHz 下不变 | 17 – 19 周期，1.0 – 2.8 GHz 下基本不变 | 跟簇的时钟走 |
| 内存 | 约 48 周期 + 35 ns | 约 36 周期 + 103 ns | 核这边的几十个周期跟着降，内存那边是固定纳秒数 |

- 缓存跟着核降频：核降一半频率，L1 和 L2 的延时按纳秒算就长一倍，按周期算不变。
- 内存不跟核的频率走，但它自己有状态。P 核连续猛跑时整次访存约 27 ns，断续跑时约 50 ns，歇 10 毫秒以上再访问约 137 ns；E 核在后台 QoS 下一直是 117 – 140 ns。设备树里的 `dcs-bw-thr-*`（8 档按带宽需求升降的阈值）与此相符，但“这些阈值就是原因”是推断。
- 固定纳秒那一段里包含片上互连、SLC 和内存本身，这个实验分不开它们。

## CPU、GPU、Neural Engine 跑同一个模型

`bench/coreml/` 里有一个不依赖 coremltools 的生成脚本（手写 protobuf 生成 `.mlmodel`）和一个 Swift 程序，用 Core ML 的 `computeUnits` 把同一个卷积网络分别限定在三种硬件上跑。

```bash
cd bench/coreml && python3 make_model.py big.mlmodel 128 192 12 && xcrun coremlcompiler compile big.mlmodel . && swiftc -O -o run run.swift && ./run big.mlmodelc
```

2026-11-30 的结果，单次推理耗时的中位数：

| 模型 | 只用 CPU | GPU | Neural Engine |
| --- | --- | --- | --- |
| 8 层 64 通道 3×3 卷积，输入 128×128，48 亿次乘加 | 7.7 ms | 2.4 ms | 0.93 ms |
| 12 层 128 通道，输入 192×192，652 亿次乘加 | 113 ms | 26 ms | 6.8 ms |
| 大模型折合的吞吐 | 约 0.58 万亿次乘加/秒 | 约 2.5 万亿 | 约 9.5 万亿 |

- 三种硬件算出的结果校验值一致到小数点后三位（Neural Engine 用 16 位浮点，略有差别），说明确实都算了。
- `MLComputePlan` 报告的每层落点和限定的一致：分别是全部在 CPU、全部在 GPU、全部在 Neural Engine。不加限制（`.all`）时 Core ML 自己选了 Neural Engine。
- 只用 CPU 时只占 1 个核却有每秒近六千亿次乘加。`bench/simd.c` 实测了两种指令的上限：P 核的 NEON 每周期 4 条 4 路乘法，也就是 16 次乘法，跑满 4.46 GHz 约 710 亿次/秒；SME 的外积指令 `FMOPA` 每周期 1 条，一条 256 次乘加，约 1.1 万亿次/秒，是 NEON 的 16 倍。Core ML 的 CPU 路径比 NEON 的上限高 8 倍，所以它一定用了 SME。E 簇的 SME 慢得多，每 4 个周期才 1 条。
- 没有测功耗：GPU 和 Neural Engine 的能耗不在 `rusage` 里，要用 `sudo powermetrics` 才能读。

## 有论文佐证、但不是在 M5 上测的

- **L2 之后有一层系统级缓存（SLC）。** [SLAC](https://arxiv.org/abs/2608.09075)（Xu 等，2026）在 M1 上逆向出：SLC 由两个 CPU 簇和 GPU 共用，和 CPU 缓存互斥，4096 组；CPU 的数据被挤出 L2 后落进 SLC。[EXAM](https://dl.acm.org/doi/10.1145/3708821.3710844) 给出 M1 的 SLC 约 8 MB，比 P 簇 12 MB 的 L2 还小。本机事件库里的 `LD_SRC_LL_CACHE` 与此对应。M5 的 SLC 容量没有公开。
- **GPU 和 Neural Engine 接内存的方式不同。** 本机设备树里，GPU（`sgx` 节点）没有对应的 DART，带的是 `uat-*` 属性；Neural Engine 前面挂着专属的 `dart-ane`，和显示、视频编解码、USB 一样按外设方式接入。SLAC 在 M1 上测到 GPU 的读操作会填进 SLC，并且和 CPU 保持缓存一致；论文通篇没有提 Neural Engine，它是否经过 SLC、是否保持硬件缓存一致没有公开资料。架构卡片的系统图按这个区别画了三种连线。
- **SME 引擎在核外，每簇一个。** [Deng 等人的论文](https://arxiv.org/abs/2512.21473)（M4 Pro）写明每个簇有一个共用的 SME 单元，它和核共用 L2。

延时曲线上看不出 SLC 的单独台阶，这和它的结构是相容的：互斥且比 L2 小的缓存只是把 L2 的容量往外延了一截。之前 README 里写的“实测不支持有这一层”说得过头了。

## 瓶颈判定

规则在 `classify.py`，按顺序判：空闲 → 换页等待 → 排队等核 → 轻载（没有进程占到一个核的 40%）→ 按所在簇的 IPC 分成计算密集 / 混合 / 低 IPC。

IPC 不能跨簇直接比较，但原因和频率关系不大：实测一次访存停顿在两种核上都是 340–390 周期。差别主要来自宽度，吃宽度的代码 P 核 IPC 是 E 核的 3.4 倍，被串行依赖链卡住的代码只有 1.5 倍，访存受限的代码约 0.9 倍。阈值因此按簇分开设。阈值按本机量级设定（P 核高 3.0、低 1.3；E 核高 1.8、低 0.9），可以直接改。`user_rules()` 先于默认规则执行，目前有两条：“压在 E 核”（有进程想跑满却几乎全在 E 核）和“疑似访存受限”（P 核 IPC 不到 E 核的 1.2 倍且低于 1.0）。

没有做内存带宽：Apple Silicon 没有公开的带宽计数器，页面上不伪造这个数。

## 其他工具

本机只装了 `powermetrics` 和 `xctrace`，其余几项没有安装，说法来自各项目自己的说明。

- `powermetrics`（系统自带，必须 sudo，已在本机确认）：每簇频率、驻留、功耗，每进程能耗。
- `xctrace` / Instruments（已在本机确认有 CPU Counters 模板）：能按线程采 PMU 事件，适合对单个 App 深挖。
- [`macmon`](https://github.com/vladkens/macmon)：不需要 sudo，通过 IOReport 读 CPU、GPU、ANE 的功耗和温度。它的 README 提到新系统上 IOReport 的能耗计数器可能停止更新，需要走另一条未公开的路径。
- [`asitop`](https://tlkh.github.io/asitop/)：包装 `powermetrics`，因此需要 sudo。
- [`Stats`](https://github.com/exelban/stats)、[`btop`](https://github.com/aristocratos/btop)：菜单栏和终端的通用监控，没有 PMU。
- ibireme 的 `kpc_demo`：kperf/kperfdata 用法的参考实现，`pmu_helper.c` 的调用顺序参照它。
