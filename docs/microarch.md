**简体中文** | [English](en/microarch.md)

# 核的微架构与对照实验

本文是核的微架构实测和几组对照实验的记录。仓库现已同时收录 **Apple M5**（`chips/m5/bench/`）与 **Apple M1**（`chips/m1/bench/`）两代芯片的实测参考基准数据；下方先给两代实测对照，再保留 M5 上的详细实验记录。回到 [README](../README.md)。

## 核的微架构（实测）

`bench/uarch.c` 加上 `gen_uarch.py` 生成的手写汇编，测两种核的流水线宽度、各类执行单元的吞吐和乱序窗口。本机测的结果放在 `run/bench/uarch.json`（仓库里带的参考结果在 `chips/<芯片>/bench/` 下），页面“性能剖析”里“系统和微架构”的 P 核图、E 核图和对比表都从它读。

```bash
cd bench && python3 gen_uarch.py && clang -O2 -o uarch uarch.c uarch_asm.S && mkdir -p ../run/bench && ./uarch > ../run/bench/uarch.json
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

### M1 vs M5 微架构实测对照（`chips/m1/bench/uarch.json` 与 `chips/m5/bench/uarch.json`）

| 项目 | M1 P 核（Firestorm） | M5 P 核（Super） | M1 E 核（Icestorm） | M5 E 核（Efficiency） |
| --- | --- | --- | --- | --- |
| 流水线宽度（`nop`） | **8.0** 条/周期 | **10.0** 条/周期 | **4.0** 条/周期 | **6.0** 条/周期 |
| 整数加法（`add`） | 6.0 条/周期 | 7.7 条/周期 | 3.0 条/周期 | 4.0 条/周期 |
| 整数乘法（`mul`） | 2.0 条/周期 | 2.0 条/周期 | 1.0 条/周期 | 1.0 条/周期 |
| 浮点加法（`fadd`） | 4.0 条/周期 | 4.0 条/周期 | 2.0 条/周期 | 3.0 条/周期 |
| load / store | 3 / 2 条/周期 | 3 / 2 条/周期 | 2 / 1 条/周期 | 2 / 1 条/周期 |
| 不跳转条件分支 | 2.0 条/周期 | 3.0 条/周期 | 1.7 条/周期 | 2.0 条/周期 |
| 乱序窗口（`add` 填充） | 352 – 368 条 | 400 – 416 条 | 72 – 80 条 | 176 – 192 条 |
| 乱序窗口（`nop` 填充下界） | ≥ 1536 条 | ≥ 3072 条 | ≥ 416 条 | ≥ 896 条 |
| 分支误预测代价 | 约 14 周期 | 约 18 周期 | 约 16 周期 | 约 14 周期 |
| 矩阵扩展 | 私有 AMX（无 ARM SME） | ARM SME（每簇共用） | 私有 AMX | ARM SME（每簇共用） |

M1 实测结果与 Dougall Johnson 的 Firestorm / Icestorm 逆向高度一致。从 M1 到 M5，P 核宽度从 8 扩到 10、E 核从 4 扩到 6，E 核乱序窗口翻倍有余，且新增了标准 ARM SME 矩阵引擎。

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
- 这一组对比没有测功耗。各路电源轨的功率见“整机功耗分解”一节。

## 有论文佐证、但不是在 M5 上测的

- **L2 之后有一层系统级缓存（SLC）。** [SLAC](https://arxiv.org/abs/2608.09075)（Xu 等，2026）在 M1 上逆向出：SLC 由两个 CPU 簇和 GPU 共用，和 CPU 缓存互斥，4096 组；CPU 的数据被挤出 L2 后落进 SLC。[EXAM](https://dl.acm.org/doi/10.1145/3708821.3710844) 给出 M1 的 SLC 约 8 MB，比 P 簇 12 MB 的 L2 还小。本机事件库里的 `LD_SRC_LL_CACHE` 与此对应。M5 的 SLC 容量没有公开。
- **GPU 和 Neural Engine 接内存的方式不同。** 本机设备树里，GPU（`sgx` 节点）没有对应的 DART，带的是 `uat-*` 属性；Neural Engine 前面挂着专属的 `dart-ane`，和显示、视频编解码、USB 一样按外设方式接入。SLAC 在 M1 上测到 GPU 的读操作会填进 SLC，并且和 CPU 保持缓存一致；论文通篇没有提 Neural Engine，它是否经过 SLC、是否保持硬件缓存一致没有公开资料。架构卡片的系统图按这个区别画了三种连线。
- **SME 引擎在核外，每簇一个。** [Deng 等人的论文](https://arxiv.org/abs/2512.21473)（M4 Pro）写明每个簇有一个共用的 SME 单元，它和核共用 L2。

延时曲线上看不出 SLC 的单独台阶，这和它的结构是相容的：互斥且比 L2 小的缓存只是把 L2 的容量往外延了一截。之前 README 里写的“实测不支持有这一层”说得过头了。
