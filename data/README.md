**简体中文** | [English](README.en.md)

# 实测数据

看板做过的实验，逐秒的原始数据放在这里，方便别人复核或自己画图。回到 [README](../README.md)。

## 目录约定

- 按芯片分子目录：`m5/`（MacBook Air，M5），`m1/`（MacBook Air 2020，M1）。
- 一次实验一份 CSV，文件名是 `<日期>_<简称>.csv`，例如 `m5/20261213_cpu-gpu-fullload.csv`。
- 每份 CSV 配一份同名的 `.md` 汇总，写清楚：
  - 测试条件：日期、用电池还是接电源、屏幕亮度、机器怎么摆放、后台有没有别的负载；
  - 每个阶段的平均值；
  - 满载阶段的峰值和每 15 秒的平均；
  - 热压力等级变化和降频的时刻。
- `run/` 是看板运行时写的临时文件，不进 git。要公开的数据整理后放到这里。
- 公开前要检查：文件里只有传感器读数和阶段名，不能有进程名、App 名、用户名、主机名和本机路径。

## CSV 格式

UTF-8、逗号分隔、首行是列名、每秒一行。读不到或这次没记的留空，不填 0。一份文件不一定有下面所有的列。

| 列 | 单位 | 含义 |
|---|---|---|
| `ts` | 秒 | Unix 时间戳 |
| `rep` | – | 第几遍（同一个模式默认跑两遍） |
| `phase` | – | 阶段名，各文件的 `.md` 里有说明；`cool` 是开始前的冷却，`gap` 是两段之间的空闲 |
| `ac` | – | 1 = 接着电源，0 = 用电池 |
| `bright` | 0–1 | 屏幕亮度滑块 |
| `PSTR` | W | 整机功率（看板用它当整机） |
| `PMVC` | W | 主电源轨（约 3.8 V） |
| `PDTR` | W | 电源适配器输入 |
| `PPBR`、`Pb0f` | W | 电池一侧的两个读数，只作对照 |
| `PP0b`、`PPbb`、`PP7b`、`PP1b` | W | P 核、E 核、CPU 缓存、GPU 的电源轨 |
| `PP4b`、`PP2b`、`PP9b` | W | M5 的内存三路电源轨 |
| `PR4b`、`PP2b`、`PP9b` | W | M1 的内存三路电源轨 |
| `PR6b` | W | M1 的 SSD 闪存轨（M5 没有，留空） |
| `VP0b`、`VPbb`、`VP1b` | V | P 核、E 核、GPU 电源轨的电压 |
| `usb_out` | W | USB-C 口向外供电 |
| `m_cpu`、`m_gpu`、`m_ane`、`m_dram`、`m_dcs`、`m_pkg` | W | 芯片自报的 CLPC 能耗模型 |
| `pmp_*` | W | IOReport `PMP / Energy Counters` 的各域模型（M1 才有），列名是通道名转小写、非字母数字换成 `_` |
| `p_freq`、`e_freq`、`gpu_freq` | GHz | P 簇、E 簇、GPU 在跑的时候的平均频率 |
| `p_busy`、`e_busy`、`gpu_busy` | 0–1 | 这一秒里有核在跑的时间比例 |
| `thermal` | – | 热压力等级：0 Nominal，1 Moderate，2 Heavy，3 Trapping，4 Sleeping |
| `t_pcore`、`t_skin` | ℃ | P 核附近传感器的最高温度、表面温度 |
| `raw_mah`、`batt_v` | mAh、V | 电量计的原始剩余容量、电池电压（约每 5 秒更新一次） |
| `mem_rd`、`mem_wr` | GB/s | 内存控制器统计的读、写带宽 |
| `work_cpu` | 块/秒 | CPU 负载每秒完成多少块（1 块 = 100 万次循环，所有线程合计） |
| `work_mem` | MB/s | 内存负载每秒拷贝多少 MB |
| `work_ml` | 次/秒 | Core ML 负载每秒推理多少次（GPU 还是 Neural Engine 看阶段名） |

这些列由 [tools/powerbench](../docs/powerbench.md) 生成。功率和电压都来自 SMC 传感器，每秒读一次。各路电源轨对应哪个部件，是用阶跃负载对出来的，依据见 [docs/power.md](../docs/power.md)。

**`m_*` 和 `pmp_*` 是芯片按模型算出来的，不是实测，只作对照。** M5 上高负载时，它们比电源轨实测高两到三成多，见 docs/power.md 的“CLPC 隐藏能耗通道”一节。
