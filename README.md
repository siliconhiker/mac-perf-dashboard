# Mac 负载看板

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![LINUX DO](https://img.shields.io/badge/LINUX-DO-FFB003.svg?logo=data:image/svg%2bxml;base64,DQo8c3ZnIHhtbG5zPSJodHRwOi8vd3d3LnczLm9yZy8yMDAwL3N2ZyIgd2lkdGg9IjEwMCIgaGVpZ2h0PSIxMDAiPjxwYXRoIGQ9Ik00Ni44Mi0uMDU1aDYuMjVxMjMuOTY5IDIuMDYyIDM4IDIxLjQyNmM1LjI1OCA3LjY3NiA4LjIxNSAxNi4xNTYgOC44NzUgMjUuNDV2Ni4yNXEtMi4wNjQgMjMuOTY4LTIxLjQzIDM4LTExLjUxMiA3Ljg4NS0yNS40NDUgOC44NzRoLTYuMjVxLTIzLjk3LTIuMDY0LTM4LjAwNC0yMS40M1EuOTcxIDY3LjA1Ni0uMDU0IDUzLjE4di02LjQ3M0MxLjM2MiAzMC43ODEgOC41MDMgMTguMTQ4IDIxLjM3IDguODE3IDI5LjA0NyAzLjU2MiAzNy41MjcuNjA0IDQ2LjgyMS0uMDU2IiBzdHlsZT0ic3Ryb2tlOm5vbmU7ZmlsbC1ydWxlOmV2ZW5vZGQ7ZmlsbDojZWNlY2VjO2ZpbGwtb3BhY2l0eToxIi8+PHBhdGggZD0iTTQ3LjI2NiAyLjk1N3EyMi41My0uNjUgMzcuNzc3IDE1LjczOGE0OS43IDQ5LjcgMCAwIDEgNi44NjcgMTAuMTU3cS00MS45NjQuMjIyLTgzLjkzIDAgOS43NS0xOC42MTYgMzAuMDI0LTI0LjM4N2E2MSA2MSAwIDAgMSA5LjI2Mi0xLjUwOCIgc3R5bGU9InN0cm9rZTpub25lO2ZpbGwtcnVsZTpldmVub2RkO2ZpbGw6IzE5MTkxOTtmaWxsLW9wYWNpdHk6MSIvPjxwYXRoIGQ9Ik03Ljk4IDcwLjkyNmMyNy45NzctLjAzNSA1NS45NTQgMCA4My45My4xMTNRODMuNDI2IDg3LjQ3MyA2Ni4xMyA5NC4wODZxLTE4LjgxIDYuNTQ0LTM2LjgzMi0xLjg5OC0xNC4yMDMtNy4wOS0yMS4zMTctMjEuMjYyIiBzdHlsZT0ic3Ryb2tlOm5vbmU7ZmlsbC1ydWxlOmV2ZW5vZGQ7ZmlsbDojZjlhZjAwO2ZpbGwtb3BhY2l0eToxIi8+PC9zdmc+)](https://linux.do)

在浏览器里看一台 Apple Silicon Mac 现在把算力和电花在了哪里：每个核、GPU、Neural Engine 和每个 App 的占用与功耗，内存和 IO，整机功耗拆到各部件，是否因为发热被降频。另外每分钟记一行日志，保留 30 天，用来找平时的电花在哪。后端只用 Python 标准库，采集不需要 sudo。

![看板截图](docs/screenshot.png)

## M1 与 M5 实测对比

两台都是 MacBook Air，读的都是 SMC 的功率传感器（不是芯片自报的模型值），不需要 root。

![M1 与 M5 实测功耗与降频对比](docs/m1-vs-m5.png)

<details>
<summary>展开查看完整实测数据表格</summary>

| 项目 | M1（MacBook Air 2020） | M5（MacBook Air 13） |
|---|---|---|
| 整机：空闲 / CPU 全核跑满 / GPU 跑满（W） | 4.3 / 10.7 / 16.2（用电池、冷机、亮度 50%；空闲 30 秒、CPU 和 GPU 各 90 秒的平均） | 4.4 / 22.7 / 17.2（空闲按亮度 50% 对齐，见下一行；CPU、GPU：用电池、冷机，各 90 秒的平均） |
| 空闲拆开看（亮度都按 50%）：主轨 + 主轨之外 = 整机（W） | 1.18 + 3.11 = 4.3（实测，亮度 50%）。主轨之外含 Wi-Fi、蓝牙空闲约 0.60 W，扣掉后屏幕约 2.5 W | 1.85 + 2.58 = 4.4。主轨取自看板的每分钟日志：用电池、亮屏，按 CPU、GPU 忙碌程度挑最闲的四分之一分钟（9 分钟）的中位数，Wi-Fi、蓝牙在主轨里（各不超过约 0.2 W）；主轨之外取屏幕标定曲线在 50% 处的值。日志里那几分钟亮度是 46%，正好在 40%–50% 台阶下面，主轨之外只有 1.78 W、整机 3.7 W，不能直接和 M1 的 50% 比。powerbench 开测前那 30 秒的 5.2 W 当时后台在忙，不算纯空闲 |
| 空闲时屏幕以外和屏幕各是多少（把无线都算到屏幕以外这边，亮度 50%） | 主轨（芯片、内存、SSD、转换损耗等）+ 无线约 1.8 W，屏幕约 2.5 W | 主轨（已含无线）1.85 W，屏幕 2.58 W：两台基本持平。只看主轨的话 M5 高约 0.7 W，是因为 M1 的无线芯片不在主轨上 |
| 整机：CPU+GPU 同时跑满 | 峰值 25.9 W（第 35 秒、降频前），前 90 秒平均 23.0 W，3 分钟时降到 19.7 W（仍在缓慢下降） | 峰值约 34 W（持续 2–3 秒），前 90 秒 24–26 W，3 分钟时降到 16 W（还在降） |
| 1 个 / 4 个 P 核跑满（P 核电源轨） | 3.1 / 6.2 W | 3.8 / 9.8 W |
| GPU 跑满（GPU 电源轨） | Core ML（同一模型）：90 秒全程稳定 7.6 W（1.28 GHz 不降频，15.8 次/秒）；Metal 计算 6.06 W | Core ML：刚开始约 14 W，一分钟内降到约 9.5 W（热压力仍是 Nominal），90 秒平均 10.0 W（37.3 次/秒） |
| 屏幕（主轨之外），亮度 0% / 100% | 1.40 / 5.98 W（含无线空闲约 0.60 W；两遍标定差 0.01 / 0.18 W，40%–50% 有台阶） | 0.88 / 4.74 W |
| Wi-Fi + 蓝牙空闲 | 约 0.60 W，不走主轨（Broadcom BCM4378） | 各不超过约 0.2 W，在主轨上（苹果 N1） |
| 内存 | 空闲约 0.03 W，受控带宽阶梯约每 GB/s 43–45 mW（满带宽 60 GB/s 时 2.45–2.58 W） | 约 0.2 W + 每 GB/s 44 mW |
| SSD 持续读写 | 闪存轨 1.0–1.1 W，控制器等另约 1.8 W | 没有 SSD 的电流传感器；直读、直写时“主轨其余”多 3.2–3.9 W（含内存和转换损耗） |
| 满载降频 | 单项满载 90 秒全程不降频；CPU+GPU 同时满载第 38 秒 P 核触及 98 ℃ 墙（热压力全程 Nominal，表面最高 41.6 ℃），此后只压 P 簇，3 分钟时 P 簇降到 0.79 GHz（约四分之一），GPU 与 E 簇全程几乎不降 | CPU 单独满载约 4 分钟后 P 簇降到约四成；CPU+GPU 同时满载时，头一分半 GPU 被压得多，95 秒进入 Heavy 后改为主要压 CPU |
| 合盖睡眠 | 约 0.05–0.07 W（过夜 13.8 h 掉 2%、10.9 h 掉 1%，含定时暗唤醒） | 约 0.13–0.17 W |
| 最可信的整机读数 | `PSTR`（和电量计相差 0.07 W 以内）；`PPBR` 有 1.5–2.5 W 的零点偏置 | `PSTR`（和电量计相差 ±0.31 W 以内） |

</details>

- 满载（`fullload`）与内存带宽阶梯（`membw`）已在两台机器上用统一负载完成实测；其余跨代对比实验（`perfw`、`model`、`coldhot` 等）见 [docs/todo.md](docs/todo.md) 和 [docs/powerbench.md](docs/powerbench.md)。
- 出处：M5 见 [docs/power.md](docs/power.md)、[docs/thermal.md](docs/thermal.md) 和 [data/m5](data/m5/20261213_cpu-gpu-fullload.md)；M1 见 [chips/m1/profile.json](chips/m1/profile.json)、[data/m1/20261214_cpu-gpu-fullload.md](data/m1/20261214_cpu-gpu-fullload.md) 和 [data/m1/20261214_membw.md](data/m1/20261214_membw.md)。逐秒原始数据在 [data/](data/README.md)。

## 页面分哪几块

页面从上到下是四个模块，每个都可以点标题整体折叠，折叠状态会记住。配色跟随系统的浅色 / 深色模式，字体只用本机字体，不连外网。

| 模块 | 能直接看到的数据 |
| --- | --- |
| 1 · Overview | 三张卡片加一条功率拆解。**每核占用**：每个核、GPU、Neural Engine 各一根柱子（ANE 的高度是功率占满载的比例）；总占用，GPU 使用率，ANE 功率（占满载功率的百分比）；CPU 占用按应用组分成“用户可见的 App”（有 Dock 图标的 App）和“用户不可见的”（菜单栏小工具、后台服务、系统进程、内核）两份，各写占比和这一份的 P 核、E 核 IPC，下面一行是其中 CPU 占用最多的那个，以及它占全机 CPU、GPU、ANE 的比例；P 簇和 E 簇的频率（占最高频率的百分比）。**内存、磁盘、网络**：内存压力，内存构成的堆叠条（App、内核锁定、压缩器、缓存、空闲），内存带宽、压缩和换页，磁盘读写，网络上下行。**功耗、温度、续航**：整机功率，电量条（百分比和剩余 Wh），所选时间窗里的平均功率、醒着的时长和用电量，续航，热压力等级，机身表面温度，CPU / GPU 温度（P 核最高温 / GPU），电池温度，屏幕亮度，USB-C 对外供电（W，没插东西显示 0），电池健康（最大容量百分比）和循环次数。**功率拆解**：整机功率分成底数（什么都不干也要花的电）、随负载（关掉 App 能省的电）、外部（USB-C 供电、接电源时的输入损耗）三段，每段给当前功率、占比和所选时间窗里的用电量（Wh），段内再分计算、内存、SSD / 无线 / 转换、屏幕 |
| 2 · 整机功耗、散热与降频 | 整机功率的分层分解（P 核、E 核、缓存、GPU、内存、主轨其余、屏幕、USB-C 供电）；各块随时间的堆叠曲线；功耗跳变时是哪一块、哪个 App 多用了 CPU 或 GPU；热压力等级、P 簇和 E 簇的频率、温度曲线（P 核、E 核、GPU、ANE、机身、电池） |
| 3 · 各 App 使用情况 | 每个 App 分到的功耗（CPU、GPU、ANE 分开，W）和累计能耗，CPU（分 P 核 / E 核）、IPC、等效频率、内存、磁盘读写、排队时间、空闲唤醒次数（把芯片从空闲叫醒的次数），以及一个瓶颈判定（空闲、轻载、计算密集、排队等核、换页等待等）。最费电的几个系统进程（如 WindowServer）也单独成行。可按 CPU、GPU、功耗、累计能耗、内存、排队、空闲唤醒、P 核占比排序，每种排序都是服务端从全部 App 里按这一项取前 60 |
| 4 · 性能剖析 | 4.1 本机的系统架构和核的微架构参数；4.2 内存延时与带宽 benchmark；4.3 全系统 Top-Down 分析（前端 / 后端停顿、cache 和 TLB miss、分支误预测） |

时间窗可选 15 分钟、1 小时、6 小时、24 小时、7 天。数据只有两份：

- **5 秒一个点**的细数据只在后端内存里（这次启动以来、最多 6 小时），不存盘，用来画细曲线、给“现在”的读数和跳变归因。
- **每分钟日志**（见下一节）：启动时读回最近 7 天。曲线里比内存更早的部分、24 小时和 7 天的曲线、跳变归因里更早的时段，都从这里取。

Overview 里的平均功率、醒着时长、用电量、功率拆解三段的 Wh，以及整机功耗模块的曲线、跳变和热压力表，都跟着页面顶部选的时间窗走；其余“现在”的读数（各卡片里的功率、温度、频率、带宽等）是最近 30 秒的平均，续航按最近 15 分钟的平均功率算。看板退出时会把没满的那一分钟也写进日志，重启前后同一个时间窗的数字一致（实测见 [docs/power.md](docs/power.md)“看板重启前后”）。重启那几十秒没有数据，和睡眠一样不计入。

## 每分钟日志

服务在跑就一直在记，写到 `run/daily/YYYY-MM-DD.jsonl`，每分钟一行 JSON；过了当天压缩成 `.jsonl.gz`，超过 30 天的删掉。`run/` 不进 git，数据只留在本机。每行有：

| 字段 | 内容 |
| --- | --- |
| `power` | 这一分钟各部件功率的平均（W）：整机、主轨、主轨之外、P 核、E 核、CPU 缓存、GPU、内存、主轨其余、USB-C 供电，芯片模型给的 CPU / GPU / ANE / 内存功率，以及亮度、是否接电源、磁盘、网络、内存带宽 |
| `thermal` | P 簇、E 簇、GPU 的频率和忙碌比例；P 核、E 核、GPU（`t_gpu`）、ANE（`t_ane`，2026-12-14 起才有）、机身、掌托、电池温度；热压力等级 |
| `batt` | 电量百分比、剩余 Wh、是否接电源、是否在充电 |
| `cpu`、`sys`、`gpu` | 每个进程的 CPU 占用（≥ 0.5%）、其中哪些是系统进程；每个 App 占 GPU 时间的比例（和 App 表同一来源，按 App 汇总） |
| `app_cpu` | 每个 App 的 CPU 占用（%），口径和名字和 App 表一样，跳变归因读更早的时段时用 |
| `app_wake` | 每个 App 的空闲唤醒/秒（应用组口径，系统进程也在，只记 ≥ 1 次/秒的），`_total` 是全部应用组合计。2026-12-14 起才有 |
| `app_w` | 每个 App 分到的功耗 `[CPU, GPU, ANE]`（W），和 App 表同一算法，只记合计 ≥ 0.05 W 的 |
| `app_base` | 同一算法里的底数（各路和合计）、低于门槛的 App 合计、没归到任何 App 的部分、四路实测；这几项加上 `app_w` 等于四路实测 |

功率拆解和 App 功耗里的底数就从这份日志里取，每小时更新：P 核、E 核、CPU 缓存、GPU 四路各取最近 7 天里这一路最闲的 10% 分钟的中位数；内存和“主轨其余”只看屏幕亮着的分钟，按 CPU、GPU 的忙碌程度挑最闲的 10% 取中位数。日志不到 600 分钟时，每分钟按最近 30 分钟的第 5 百分位更新（内存和主轨其余同样只看屏幕亮着的点）；刚启动、最近 30 分钟还不到 5 分钟数据时，用芯片配置里的 `floorDefaults`，配置里没有就按 0 算。页面上悬停功率拆解的各行能看到当前用的是哪一种。时间窗里实际有数据的时长不到窗口一半时（比如刚装好就选 7 天），页头时间窗旁边会提示“数据只有 x 小时”。

## 本地部署

需要：

- Apple Silicon 的 Mac。
- Xcode Command Line Tools（提供 `clang`，没装的话运行 `xcode-select --install`）。
- Python 3，不需要安装任何第三方包。

```bash
git clone https://github.com/siliconhiker/mac-perf-dashboard.git
cd mac-perf-dashboard
python3 server.py
```

然后打开 <http://127.0.0.1:8765>。第一次启动时，服务会自动用 `clang` 编译两个采集程序（`thermal_helper.c`、`power_helper.c`）并拉起它们。服务只监听本机地址。

可选参数：

| 参数 | 默认 | 含义 |
| --- | --- | --- |
| `--port` | 8765 | 端口 |
| `--interval` | 30 | App 表的采样间隔（秒），调小看得更细，开销也更大。也可以在页面 App 表上方的“App 采样每 N 秒”里选（5、10、15、30、60 秒，都能整除 60，每分钟日志里每一分钟都有 App 数据），改了马上按新间隔采；选的值存在 `run/settings.json`，重启后保留；启动时给了这个参数就以参数为准（不在这几档里的取不超过它的最近一档） |
| `--thermal-interval` | 5 | 散热和功耗曲线上每个点的间隔（秒）。电源轨固定每秒读一次，这里决定几秒报一次平均 |

默认参数下各项多久采一次：

| 数据 | 多久一次 | 谁来采 |
| --- | --- | --- |
| SMC 电源轨功率、USB-C 对外供电、屏幕亮度、磁盘和网络字节数 | 每秒读一次，每 `--thermal-interval`（5 秒）报一次平均；按固定时刻读，不随每次读数花的时间往后漂 | `power_helper` |
| CLPC 模型功率（CPU、GPU、ANE、内存）、内存带宽（`DRAM Bandwidth` / `DCS BW`） | 每 `--thermal-interval`（5 秒） | `power_helper` |
| 温度、P / E 簇和 GPU 的频率与忙碌比例、热压力等级 | 每 `--thermal-interval`（5 秒）；热压力等级的变化即时记 | `thermal_helper` |
| 电量、剩余 Wh、电池健康和循环次数 | 15 秒（读 `ioreg`，有缓存） | `thermal.py` |
| 每个 App 的 CPU、IPC、内存、唤醒、磁盘、GPU 时间、功耗，每核占用，内存压力和换页，前台 App 名单 | 每 `--interval`（默认 30 秒，页面可改），对齐到固定时刻（30 秒就是每分钟的 :15、:45） | `collector.py`、`coalition.py` |
| 每分钟日志 | 每分钟整点写一行，看板退出时补写没满的那一分钟 | `dailylog.py` |
| 页面刷新 | 散热和功耗数据每 `--thermal-interval` 拉一次，App 表和每核卡片最多每 5 秒问一次后端，有新的一份才重画 | 浏览器 |

后端加两个采集程序合计约占 1% 个核（2026-12-13 在本机量了 120 秒，页面开着），内存约 50 MB。

两件可选的事：

- **Top-Down 分析需要 root。** 另开一个终端编译并运行 PMU 采集器，页面里 4.3 会自动从提示变成图表：

  ```bash
  clang -O2 -o pmu_helper pmu_helper.c
  sudo ./pmu_helper run/pmu.json 2
  ```

  它运行期间会占用系统留给电源管理的几个计数器，和 Instruments 的 CPU Counters 互斥，Ctrl-C 退出后恢复。`./pmu_helper --check` 不需要 root，可以先检查本机的事件名能否解析。

- **屏幕功耗标定。** 已适配的机型自带一条参考曲线。想换成本机自己测的，用电池、拔掉外设时跑一次（约 4 分钟，期间会自动调亮度）：

  ```bash
  python3 power_calib.py
  ```

## 支持哪些芯片

看板启动时认出本机的芯片，自动选对应的配置，不需要切分支或改设置。

| 芯片 | 状态 |
| --- | --- |
| Apple M5 | 已适配，在 MacBook Air 13（Mac17,3）上验证 |
| Apple M1 | 已适配，在 MacBook Air 2020（MacBookAir10,1）上验证（2026-12-14） |
| 其他 Apple Silicon | Overview、各 App、热压力等级和频率照常显示；功耗只给整机、主电源轨和各路电源轨之和，不拆到部件 |

功耗分解依赖具体芯片和机型：电源轨和部件的对应关系没有官方文档，是用阶跃负载逐一对出来的。遇到没有适配的芯片，页面上会提示怎么做：跑一次 `python3 tools/chip_probe.py`（约 3 分钟），它会找出各路电源轨对应的部件并写一份配置草稿。详细步骤见 [给一款新芯片写配置](docs/porting.md)。

同一款芯片换了机型（比如 M5 的 MacBook Pro）会照配置显示，但提示“这个机型没有验证过”。

## 数据是怎么采的

全部来自系统本身已经在记的数，看板只是读出来再做差：

- **每个 App 的 CPU、IPC、唤醒、磁盘**：当前用户的进程逐个读内核的进程计数（`proc_pid_rusage`）；系统账户的进程读不到逐进程的，改读应用组（coalition）的累计账（`coalition_info_resource_usage`：空闲唤醒、指令数和周期数、磁盘读写），不需要 root。全机所有应用组的 CPU 合计约等于各核实际总占用的 97%，剩下的是内核和中断。
- **每个 App 的功耗**：内核给每个应用组（resource coalition）记的 CPU、GPU、Neural Engine 能耗（模型值），不需要 root，系统进程也读得到。P 核、E 核、CPU 缓存、GPU 四路实测功率减去底数，按各组模型能耗的比例分下去；ANE 没有单独的电源轨，和 P 核共用一路，按 ANE 的模型能耗一起分。
- **每核占用、内存**：Mach 的每核计时和 `vm_stat`。
- **功耗**：SMC 里各路电源轨的功率传感器。SMC 每秒读一次，按 `--thermal-interval`（默认 5 秒）取平均出一个点。整机读 `PSTR`，主电源轨读 `PMVC`，两者相减是屏幕等主轨之外的部分；主轨再减去各路有读数的部件，剩下的是没有传感器的部分（SSD、无线、转换损耗）。
- **频率、热压力、GPU、内存带宽**：IOReport 里各簇和 GPU 在每个调频档位的停留时间、内存控制器的带宽统计，以及系统的热压力等级通知。
- **磁盘、网络、USB-C 供电**：系统的累计字节数和电池管理芯片报的输出功率。
- **Top-Down**：硬件性能计数器（私有的 kperf 框架），这是唯一需要 root 的部分。

页面上每个功耗数字都标了来源：实测（传感器读数）、差值（两个实测相减）、推断（功率是实测的，给谁供电是按负载对出来的）、估算（没有传感器，按实测过的规律算）。

## 详细说明

实验记录、每个数字的依据和已知的限制在 `docs/` 下（实验记录是在 M5 上做的，M1 的依据写在它的配置文件里）：

- [整机功耗分解](docs/power.md)：电源轨怎么对出来的、屏幕标定、接电源和 USB-C 的损耗、主轨其余的构成、跳变归因、每个 App 的功耗怎么分、Neural Engine 在哪一路、Overview 里各个百分比的分母。
- [散热与降频、GPU 使用率](docs/thermal.md)：各信号的来源、怎么读图、本机的降频过程。
- [App 表格](docs/apps.md)：各列的数据来源、瓶颈判定规则、在本机验证过的事实、和其他工具的对比。
- [内存延时与带宽 benchmark](docs/memory-bench.md)：测法、结果和对照。
- [给一款新芯片写配置](docs/porting.md)：适配步骤、配置文件的字段、探测脚本。
- [核的微架构与对照实验](docs/microarch.md)：指令吞吐、乱序窗口、CPU / GPU / Neural Engine 对比。
- [待办实验](docs/todo.md)：还没做的实验，比如芯片能耗模型为什么比实测偏高。
- [实测数据](data/README.md)：逐秒原始数据的目录约定和 CSV 列的含义。
- [整机功耗实验脚本](docs/powerbench.md)：M1、M5 用同一套负载和条件做功耗实验（满载、模型对照、冷热机、内存带宽、每焦耳工作量）。

## 许可证

[MIT](LICENSE)
