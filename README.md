**简体中文** | [English](README.en.md)

# Mac 负载看板

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![LINUX DO](https://img.shields.io/badge/LINUX-DO-FFB003.svg?logo=data:image/svg%2bxml;base64,DQo8c3ZnIHhtbG5zPSJodHRwOi8vd3d3LnczLm9yZy8yMDAwL3N2ZyIgd2lkdGg9IjEwMCIgaGVpZ2h0PSIxMDAiPjxwYXRoIGQ9Ik00Ni44Mi0uMDU1aDYuMjVxMjMuOTY5IDIuMDYyIDM4IDIxLjQyNmM1LjI1OCA3LjY3NiA4LjIxNSAxNi4xNTYgOC44NzUgMjUuNDV2Ni4yNXEtMi4wNjQgMjMuOTY4LTIxLjQzIDM4LTExLjUxMiA3Ljg4NS0yNS40NDUgOC44NzRoLTYuMjVxLTIzLjk3LTIuMDY0LTM4LjAwNC0yMS40M1EuOTcxIDY3LjA1Ni0uMDU0IDUzLjE4di02LjQ3M0MxLjM2MiAzMC43ODEgOC41MDMgMTguMTQ4IDIxLjM3IDguODE3IDI5LjA0NyAzLjU2MiAzNy41MjcuNjA0IDQ2LjgyMS0uMDU2IiBzdHlsZT0ic3Ryb2tlOm5vbmU7ZmlsbC1ydWxlOmV2ZW5vZGQ7ZmlsbDojZWNlY2VjO2ZpbGwtb3BhY2l0eToxIi8+PHBhdGggZD0iTTQ3LjI2NiAyLjk1N3EyMi41My0uNjUgMzcuNzc3IDE1LjczOGE0OS43IDQ5LjcgMCAwIDEgNi44NjcgMTAuMTU3cS00MS45NjQuMjIyLTgzLjkzIDAgOS43NS0xOC42MTYgMzAuMDI0LTI0LjM4N2E2MSA2MSAwIDAgMSA5LjI2Mi0xLjUwOCIgc3R5bGU9InN0cm9rZTpub25lO2ZpbGwtcnVsZTpldmVub2RkO2ZpbGw6IzE5MTkxOTtmaWxsLW9wYWNpdHk6MSIvPjxwYXRoIGQ9Ik03Ljk4IDcwLjkyNmMyNy45NzctLjAzNSA1NS45NTQgMCA4My45My4xMTNRODMuNDI2IDg3LjQ3MyA2Ni4xMyA5NC4wODZxLTE4LjgxIDYuNTQ0LTM2LjgzMi0xLjg5OC0xNC4yMDMtNy4wOS0yMS4zMTctMjEuMjYyIiBzdHlsZT0ic3Ryb2tlOm5vbmU7ZmlsbC1ydWxlOmV2ZW5vZGQ7ZmlsbDojZjlhZjAwO2ZpbGwtb3BhY2l0eToxIi8+PC9zdmc+)](https://linux.do)
![Apple Silicon](https://img.shields.io/badge/Apple_Silicon-M1%20%7C%20M5%20%7C%20Generic-000000?logo=apple)
![No sudo](https://img.shields.io/badge/Core_Monitoring-No_sudo-2ea44f)
![Python stdlib](https://img.shields.io/badge/Backend-Python_stdlib-3776AB)

免 `sudo` 的 Apple Silicon 本地硬件功耗与性能剖析看板。不同于只报芯片自估能耗模型的监控工具，它直接读取主板 SMC 实测电源轨，把整机每一瓦拆到部件与具体 App，结合微架构计数器自动诊断性能瓶颈。

![看板截图](docs/screenshot.png)

页面有中文和英文两种：默认跟随浏览器语言，右上角的按钮可以切换，选过之后会记住。

## 核心亮点

- **免 `sudo` 主板级 SMC 电源轨拆解**：直接读取 P 核、E 核、CPU 缓存、GPU、内存三路、M1 SSD、USB-C 外供与标定屏幕的真实硬件功率，绕开 macOS 上冻结或高估的能耗模型；页面上每个瓦数均标注数据来源（实测 / 差值 / 推断 / 估算）。
- **逐 App 实测功耗分摊与交互式跳变归因**：用经过严格空闲门槛过滤的逐路底数扣出动态功耗，再结合 XNU 资源联盟（resource coalition，含 ANE 共轨与系统进程）分摊到每个 App；支持自动捕捉功耗台阶，或在曲线上拖拽任意时间段（≥ 60 秒）对比是哪条电源轨、哪个 App 的 CPU/GPU 导致了跳变。
- **微架构级瓶颈自动诊断与内置基准**：免 `sudo` 读取每进程/应用组 P/E 核 `instructions` / `cycles`、调度排队、缺页等待与空闲唤醒，自动给出瓶颈判定（压在 E 核、疑似访存受限、计算密集、低 IPC、换页等待、排队等核、整机性能钳制）；另可选 `sudo ./pmu_helper` 解锁全系统 Top-Down 与 MPKI，并内置 ARM64 手写汇编微架构与内存基准。
- **30 天本地分钟级能耗账本**：单进程后端与两个 C 采集器合计仅占约 1% 个核、~50 MB 内存，纯离线运行在 `127.0.0.1`；每分钟落盘一行 JSONL（次日 gzip 压缩，留存 30 天），无缝支撑 15 分钟至 7 天曲线、醒着时长用电量（Wh）及底数/随负载/外部三段拆解，重启前后读数连续一致。
- **零外部依赖 & 自动化跨芯片适配**：后端仅用 Python 标准库，首次启动自动 `clang` 编译采集器，前端无任何 CDN 依赖；内置 **M1、M5** 实测配置，并提供 `tools/chip_probe.py` 阶跃负载探测脚本与 `tools/powerbench` 跨代统一功耗实验套件。

## 快速开始

环境要求：Apple Silicon Mac、Xcode Command Line Tools（`xcode-select --install`，提供 `clang`）、Python 3（无需安装第三方包）。

```bash
git clone https://github.com/siliconhiker/mac-perf-dashboard.git
cd mac-perf-dashboard
python3 server.py
```

在浏览器打开 <http://127.0.0.1:8765> 即可使用（首次启动自动编译 `thermal_helper.c` 与 `power_helper.c`）。

常用可选项：

| 场景 | 命令 | 说明 |
| --- | --- | --- |
| 自定义端口与采样周期 | `python3 server.py --port 8765 --interval 30 --thermal-interval 5` | App 采样间隔也可直接在页面切换 5/10/15/30/60 秒并持久化到 `run/settings.json` |
| 全系统 Top-Down（唯一需 `sudo`） | `clang -O2 -o pmu_helper pmu_helper.c && sudo ./pmu_helper run/pmu.json 2` | 解锁模块 4.3 硬件 PMU 停顿与 MPKI；可先免 root 运行 `./pmu_helper --check` 校验事件库 |
| 标定本机屏幕亮度曲线 | `python3 power_calib.py` | 用电池并拔掉外设时运行（约 4 分钟，自动扫描 11 档亮度并写入 `run/power_calib.json`） |

## 看板四大模块

页面四大模块支持各自折叠并记忆状态，完整 UI 说明、采样节奏、日志格式与底数算法见 [架构、界面与数据流](docs/architecture.md)：

1. **Overview**：每核 + GPU（按满频折算）+ ANE 柱状图、可见/不可见应用组 CPU 与 P/E IPC 拆分；内存压力与构成、内存控制器读写带宽、磁盘与网络 IO；整机功率、电量与续航、热压力、各部位温度与电池健康；底数 / 随负载 / 外部三段功率与 Wh 拆解。
2. **整机功耗、散热与降频**：按比例嵌套的整机功耗分解树、时间窗堆叠曲线、自动与手动拖拽跳变归因；热压力等级带、P/E 簇频率与多点温度曲线、整机性能钳制检测。
3. **各 App 使用情况**：按应用组合并、支持树形展开子进程与蓝/灰/绿三色区分（可见 App / 后台进程 / 系统账户）的 13 列响应式表格（1280px 免横向滚动，悬停判定标签看完整依据），带 60 点 CPU 走势与 8 维度排序。
4. **性能剖析**：4.1 系统与微架构图及实测吞吐/乱序窗口；4.2 内存延时、频率缩放、带宽与并发（MLP）一键复测基准；4.3 全系统硬件 PMU Top-Down 与 MPKI。

## 芯片支持

启动时自动识别 SoC 平台名并加载 `chips/` 下对应配置，无需切分支：

| 芯片 | 状态 | 说明 |
| --- | --- | --- |
| **Apple M5** | 已验证 | MacBook Air 13（`Mac17,3`），含完整电源轨、屏幕曲线与微架构/内存基准 |
| **Apple M1** | 已验证 | MacBook Air 2020（`MacBookAir10,1`），含独立 SSD 闪存轨、PMP 片上分域模型与全套基准 |
| **其他 Apple Silicon** | 通用支持 | Overview、App 表格、热压力与频率正常显示；功耗给整机/主轨/各轨之和，运行 `python3 tools/chip_probe.py` 约 3 分钟可生成配置草稿（见 [适配新芯片](docs/porting.md)） |

网站 [siliconhiker.com](https://siliconhiker.com) 的芯片看板（Apple M5、Apple M1 两页）放着一份「性能剖析」的静态副本，取自 `chips/<芯片>/perf.html` 和 `chips/<芯片>/bench/*.json`。改了这两处（改文字或重测了参考结果），回到网站仓库跑一次 `python3 scripts/chip_perf.py /path/to/mac-perf-dashboard` 再构建发布，网站才会跟着变（说明见网站仓库 `docs/boards.md`）。

## M1 与 M5 实测功耗与降频对比

两台无风扇 MacBook Air 均使用统一负载（`tools/powerbench`）与免 root SMC 电源轨实测：

![M1 与 M5 实测功耗与降频对比](docs/m1-vs-m5.png)

- **同亮度空闲持平，满载释放差距显著**：50% 亮度空闲整机 M1 4.3 W vs M5 4.4 W（扣掉屏幕与无线归属差异后基本一致）；CPU 全核满载 90 秒均值 M1 10.7 W vs M5 22.7 W，CPU+GPU 齐跑峰值 M1 25.9 W vs M5 ~34 W。
- **完全不同的无风扇降频策略**：CPU+GPU 同时满载时，M1 在第 38 秒 P 核撞 98 ℃ 墙后全程钉住管芯温度、只把 P 簇压到 0.79 GHz（热压力始终 Nominal，GPU 稳在 1.28 GHz）；M5 头 90 秒先压 GPU、第 95 秒表面过 45 ℃ 进 Heavy 后转而重压 CPU。
- **跨代一致的内存单位带宽能耗**：LPDDR4X（M1）与 LPDDR5X（M5）三路内存电源轨的带宽斜率均在 **43–45 mW/(GB/s)** 左右（M1 满带宽 60 GB/s 约 2.5 W，M5 满载约 5 W）。

完整 16 项实测对比表、对齐说明与原始数据出处见 [M1 与 M5 实测对比](docs/m1-vs-m5.md)。

## 详细文档

| 分类 | 文档 |
| --- | --- |
| **使用与架构** | [架构、界面与数据流](docs/architecture.md) · [App 表格与瓶颈判定](docs/apps.md) · [适配新芯片](docs/porting.md) |
| **功耗与散热原理** | [整机功耗分解与实验](docs/power.md) · [散热、降频与 GPU 使用率](docs/thermal.md) |
| **基准与跨代实测** | [M1 与 M5 实测对比](docs/m1-vs-m5.md) · [核的微架构与对照](docs/microarch.md) · [内存延时与带宽基准](docs/memory-bench.md) · [统一功耗实验套件 (powerbench)](docs/powerbench.md) |
| **数据与后续计划** | [逐秒实测数据说明](data/README.md) · [待办实验](docs/todo.md) |

## 许可证

[MIT](LICENSE)
