**简体中文** | [English](en/porting.md)

# 给一款新芯片写配置

回到 [README](../README.md)。

看板启动时读本机 SoC 的平台名（M5 是 `t8142`，M1 是 `t8103`），在 `chips/` 下找 `platforms` 里有这个名字的配置。目录名用芯片名（`chips/m1`、`chips/m5`；以后 M1 Pro、M5 Pro 这类不同的芯片用 `m1-pro`、`m5-pro`），平台名只写在配置的 `platforms` 里，目录名不参与匹配。找到了就按配置把功耗拆到部件；找不到就只显示不依赖芯片的部分。代码里没有按芯片名字写的分支，适配一款新芯片只需要加一个目录，不用改代码。

## 三种状态

| 状态 | 什么时候 | 页面上是什么样 |
| --- | --- | --- |
| 已验证 | 有这款 SoC 的配置，本机机型在 `verifiedModels` 里 | 完整显示 |
| 机型未验证 | 有这款 SoC 的配置，但机型不在 `verifiedModels` 里 | 照配置显示，上方有提示；不用别的机型的屏幕标定曲线 |
| 未适配 | 没有配置 | Overview、各 App、热压力等级和频率照常；功耗只有整机、主电源轨、各路电源轨之和，不拆到部件；性能剖析里只有本机能直接测的图表 |

为什么要分机型：同一款 SoC 装在不同机器上，主板上装了哪些传感器并不一样。比如背光功率键 `PBLR` 在 MacBook Pro 14（M5）上有读数，在 MacBook Air（M5）上恒为 0。

## 步骤

1. **跑探测脚本。** 用电池、拔掉外设、关掉别的程序：

   ```bash
   python3 tools/chip_probe.py
   ```

   约 3 分钟。它依次只加一种负载（1 个 P 核、全部 P 核、只在 E 核的后台线程、拷内存、写磁盘、读磁盘），每秒记下所有 SMC 功率键，最后打印每个阶段相对空闲多出来的功率，并猜出 P 核、E 核、内存、缓存、SSD 各是哪一路。磁盘那两段一共约写 18 GB，不想写盘加 `--no-disk`。

2. **GPU 要自己给负载。** 没有通用的办法让 GPU 跑满。准备一个图形或 Metal 程序，然后：

   ```bash
   python3 tools/chip_probe.py --gpu-cmd "你的命令"
   ```

3. **核对草稿。** 脚本在 `chips/<芯片名>/profile.json`（比如 `chips/m5-pro/`）写了一份草稿（已经有配置时不覆盖），原始数据在 `run/chip_probe.json`。对照打印出来的表逐项看：
   - P 核那一路应该只在 P 核有活时涨，跑 E 核时不动；E 核反过来。
   - 内存那几路应该在拷内存时涨、纯计算时不动。脚本用“拷内存比 1 个 P 核空转多出来的部分”来找，最好再用更大的内存负载复核一遍。
   - 缓存那一路是猜的，证据最弱，拿不准就从 `blocks` 里删掉，它会留在“其他部件”里。
   - SSD：有的机型没装这一路的电流检测（M5 的 Air 就是），那就没有这一块，SSD 的功耗落在“主轨其余”里。

4. **整机读哪个键。** 草稿默认用 `PSTR`。最好拿一个独立的参照对一下：用电池跑十几分钟，比较电量计原始剩余容量的下降（`ioreg -rn AppleSmartBattery` 里的 `AppleRawCurrentCapacity`）乘以电压，和同一段时间 `PSTR` 的平均。做法见 [power.md](power.md) 的“熄屏后剩下的 0.45 W”。

5. **屏幕标定。** 用电池、拔掉外设：

   ```bash
   python3 power_calib.py
   ```

   结果写在 `run/power_calib.json`，只对本机有效。想让同机型的人直接用，把里面的 `points` 抄进配置的 `screen` 里。

6. **把机型加进 `verifiedModels`，重启服务。** 机型名是 `sysctl -n hw.model` 的输出。

不想在真机上反复重启时，可以用环境变量冒充别的芯片来看页面，比如 `DASH_PLATFORM=m1 DASH_MODEL=MacBookAir10,1 python3 server.py --port 8766`。`DASH_PLATFORM` 写平台名（`t8103`）或目录名（`m1`）都行。这只影响选哪份配置，传感器读的还是本机的。

## 配置里有什么

一个目录一款芯片：

```
chips/m5/
  profile.json     配置本身
  perf.html        “性能剖析”里系统架构、内存基准两节的图文（可选，没有就用通用的那份）
  bench/*.json     在验证过的那台机器上测的基准结果（可选；本机点“重新测量”的结果在 run/bench/，优先用）
```

`profile.json` 的字段：

| 字段 | 含义 | 没有时 |
| --- | --- | --- |
| `platforms` | SoC 平台名，匹配用 | 必填 |
| `verifiedModels` | 核对过的机型 | 一律按“机型未验证”显示 |
| `keys.total` | 整机功率按顺序试哪些键 | `PSTR`，没有再用 `PPBR` |
| `keys.main`、`keys.acInput`、`keys.battery` | 主电源轨、适配器输入、电池放电 | `PMVC`、`PDTR`、`PPBR` |
| `acDetect.batteryBelowWatts` | 电池放电功率低于这个数也算接着电源 | 只看适配器输入 |
| `blocks` | 每一块对应哪些 SMC 键：`cpu_p`、`cpu_e`、`sram`、`gpu`、`ssd` 各一个键，`dram` 可以多个 | 这一块不画，它的功率留在“其他部件”里 |
| `blocks[].note`、`notes.*` | “每一块是怎么来的”那张表里的说明 | 用通用的一句话 |
| `screen.<机型>.points` | 屏幕标定曲线，`[亮度, 瓦]` | 不显示亮度对照 |
| `acInputLoss` | 接电源时输入端及充电转换损耗的估算：`freeBelowWatts` 以下为 0，之后按 `max(PSTR, PDTR)` 每瓦 `perWatt`（M5 取 0.07、M1 取 0.08）；充电时依托记录的适配器输入 `ac_in`（`PDTR`）一并估算充电电路转换损耗并拆入“外部” | 不画“电源输入 / 充电损耗”一格 |
| `usbBoostLossWatts` | USB-C 向外供电时的升压损耗 | 不画“USB-C 升压损耗”一格 |
| `restBaseWatts` | “主轨其余”里不随负载变的基础开销 | 说明里不拆 |
| `totalUncertaintyWatts` | 整机读数的不确定度 | 不写 |
| `batteryRatedWh` | 电池的额定能量（Wh），和设计容量（mAh）一起换算出标称电压，算剩余 Wh | 用电池的实时电压，电量高时会高估约一成 |
| `floorDefaults` | 看板刚启动或持续高负载、尚未累计到足够真正空闲样本时用的底数初始值（W）：`cpu_p`、`cpu_e`、`sram`、`gpu`、`rest`、`dram`，取这款芯片屏幕亮着、空闲时的实测量级；后续累计到足够空闲样本（日志 ≥10 个空闲分钟或近期 ≥24 个空闲 5 秒点）后逐路自动动态更新 | 空闲样本不足时按 0 算 |
| `peaks.ipcP`、`peaks.ipcE`、`peaks.aneModelW` | 每核卡片悬停里 IPC 占峰值的分母（本机微基准的最高 IPC）、ANE 柱子和“ANE 功率”占比的分母（跑满 ANE 时的模型功率） | 不显示这几个百分比，ANE 柱子为空 |
| `branchPenalty` | 一次分支误预测损失的周期数，Top-Down 用 | 不折算“误预测”那一份 |
| `ui.coreNames`、`ui.ipcWidth`、`ui.memBandwidthGBs` | 核的名字、每周期最多几条指令、内存带宽上限 | 相应的文字不写 |
| `ui.tree`、`ui.notes` | 分解树上的小字、树下面各块的构成说明 | 不写 |

带估算性质的数（`acInputLoss`、`usbBoostLossWatts`、`restBaseWatts`）只在这款芯片上实测过才填。不要抄别的芯片的数：没有就不显示，比显示一个错的数好。

说明文字里可以用占位符，页面会填上当前值：

- `{{rest|2}}`：当前值保留 2 位小数。可用的名字有 `off`、`exp`、`base`、`bright_delta`、`span`、`rest`、`rest_base`、`rest_load`、`io`、`net`、`soc`、`cpu_sum`、`ssd`、`m_cpu`、`m_dram`、`m_ane`、`gpu_model`、`n_other_rails`、`pmp_soc`、`pmp_disp`、`pmp_gsram`、`pmp_media`、`pmp_sum`。
- `{{keys:dram}}`：这一块对应的 SMC 键。
- `[[A||B]]`：A 里的占位符都有值时用 A，否则用 B，B 可以省略。

现成的两份配置（[`chips/m5/profile.json`](../chips/m5/profile.json)、[`chips/m1/profile.json`](../chips/m1/profile.json)）可以当例子。

## 只有部分芯片有的数据

下面几项采集器会自己试，有就用，没有就空着，不需要在配置里写：

- **CLPC 能耗模型**（芯片自报的 CPU、GPU、内存功率，只作对照）：通道号每款芯片、每个系统大版本都不同，`power_helper.c` 里现在只有 M1 和 M5 在 macOS 27 下的。
- **片上各域的能耗模型**（IOReport 的 `PMP / Energy Counters`）：M1 上不带 root 是活的，M5 上没有这个子组。
- **内存读写带宽**：优先读 `PMP / DRAM Bandwidth`（M1 上的精确字节计数，不截顶），再依次回退 `PMP / DCS BW`（M5）与 `PMP / Bandwidth`，三处都试。
- **调频档位表**：单位在 M5 上是 kHz，在 M1 上是 Hz，按数量级认。
