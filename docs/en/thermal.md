[简体中文](../thermal.md) | **English**

# Thermal, Throttling & GPU Utilization

This document describes the signal sources for thermal pressure, DVFS frequencies, temperatures, system-wide performance clamping, and GPU utilization, along with observed fanless throttling behavior. Back to [README](../../README.en.md).

## Thermal Pressure, Frequencies & Temperatures

The lower half of Module 2 answers whether the Mac is thermally throttling, when throttling started, and how much performance is lost — all without `sudo`. Both verified reference machines (M1 and M5 MacBook Airs) are fanless; `thermal_helper.c` monitors thermal pressure, DVFS residency, and temperatures only.

`thermal_helper.c` is compiled and launched automatically by `server.py`, emitting one point every 5 s by default (`--thermal-interval`). Five-second points remain in backend memory for up to 6 hours; earlier history and 24 h / 7 d charts come from the minute-level log (1-minute resolution). Every thermal-pressure state transition is also appended persistently to `run/thermal_events.jsonl`.

| Signal | Source |
| --- | --- |
| Thermal pressure (`Nominal` / `Moderate` / `Heavy` / `Trapping` / `Sleeping`) | Darwin notify key `com.apple.system.thermalpressurelevel` (same underlying source reported as `Current pressure level` by `powermetrics`) |
| P-cluster & E-cluster average frequency and peak bin reached | IOReport `CPU Stats / CPU Complex Performance States` residency mapped against `ioreg` DVFS tables |
| System total power (tooltip only; live card in Overview) | SMC `PSTR` (verified against coulomb counter on battery and `PDTR` on AC) |
| Per-cluster CPU power (tooltip only) | Sum of `ri_penergy_nj` / `ri_energy_nj` deltas across readable current-user processes (understates total; power decomposition uses SMC rails instead) |
| Temperatures | SMC `Tp*` (P-core die), `Te*` (E-core die), `Tg*` (GPU), `Ta*` (ANE), `TVS0/1` (inferred skin), `Ts0P/Ts1P` (palm rest; falls back to `TPSP/TCHP/TIOP` on M1), `TB*T` (battery) — taking the max per group. When paired `*a`/`*z` keys exist (M1), only unbiased `*a` keys are used; when SMC `Tg*` reads 0 (M1), `thermal_helper` falls back to IOHID `GPU MTR Temp Sensor*` for `t_gpu` |
| Battery health & cycle count | Maximum capacity % from `system_profiler -json SPPowerDataType` (`sppower_battery_health_maximum_capacity`, cached 1 h; matches macOS Battery Health, since `ioreg`'s `MaxCapacity` stays fixed at 100 on many Apple Silicon Macs), plus `CycleCount` / `FullChargeCapacity` / `DesignCapacity` / `DesignCycleCount9C` from `ioreg -rn AppleSmartBattery` |

How to read the chart:
- **Background shading is the primary signal**: leaving `Nominal` shades the full column (`Moderate` amber, `Heavy` red).
- **Read frequency alongside load**: low average frequency can simply mean light load; true throttling is a saturated cluster dropping frequency. The collapsible "Frequency by Thermal Level" table filters strictly for saturated P-cluster intervals (≥ 3 active P-cores).
- **Fanless chassis throttle on skin temperature**: on a fanless Air, die temperature can actually *drop* after throttling kicks in while skin estimate `TVS1` stays pinned around 45 °C.

### Observed M5 Fanless Throttling Progression (2026-12-06)

10 spinning threads filling all 10 cores on a desk at room temperature (two runs, illustrative):

| Stage | Thermal Pressure | P-Cluster (4 cores busy) | System Power | Max P-Core Die | `TVS1` (Skin) |
| --- | --- | --- | --- | --- | --- |
| Initial full load | `Nominal` | Avg 4.0 GHz (peak bin 4.2–4.46) | 23–26 W | Jumps to 95–100 °C in seconds | 34 → 39 °C in min 1, then slows to ~1 °C/min near 44 °C |
| ~2 min | `Moderate` (`TVS1` > 43 °C) | Avg 3.7 GHz | 24 W | ~100 °C | 43–45 °C |
| ~4 min | `Heavy` (`TVS1` > 45 °C) | Throttled to 1.4–1.6 GHz (peak 1.6–1.8) | 19 W | Drops to 83 °C | Holds at 45–46 °C |
| Load stopped | `Moderate` after ~1 min, `Nominal` +40 s | – | 6 W | 54 °C | Exits Heavy at 44 °C, returns Nominal at 41–42 °C |

Under `Heavy`, the M5 P-cluster runs at ~40% of its `Nominal` frequency (> 2× slower). Contrast this with M1's simultaneous CPU+GPU throttling in [m1-vs-m5.md](m1-vs-m5.md) (where M1 hits a 98 °C die wall at 38 s while staying `Nominal` and throttles only the P-cluster down to 0.79 GHz).

### System-Wide Performance Clamping Detection (`thermal.clamp()`)

Outside normal thermal throttling, macOS can occasionally clamp the entire system even at `Nominal` thermal pressure (e.g., Low Power Mode, constrained battery delivery, or third-party power tools) by parking the entire P-cluster and locking the E-cluster to its minimum frequency bin.

`thermal.clamp()` / `clamp_state()` continuously checks recent 5-second history:
1. Scans backward for a continuous run of at least **60 seconds** where active P-cores stay `< 0.05` AND the E-cluster's highest active frequency bin stays at the DVFS floor (`≤ 1.01 × e_floor`);
2. Requires the E-cluster to average **≥ 1.0 active core** over those 60 seconds (distinguishing active clamping from normal idle, since normally even 0.5 active E-cores leave the minimum bin quickly).

When active, the UI displays a **"System-Wide Performance Clamped"** warning banner above the App table (reporting start time, active E-cores, and locked E-cluster frequency) and updates the hover rationale for *E-core bound* and *Scheduling wait* verdicts so individual apps are not falsely blamed.

### GPU & ANE Utilization

- **GPU Utilization (frequency-scaled)**: The second-to-last bar on the Overview Per-Core card shows `(fraction of time GPU is not OFF) × (mean active frequency ÷ peak frequency)` — i.e., effective full-frequency equivalent utilization. Sourced rootlessly from IOReport `GPU Stats / GPUPH` residency against `ioreg` `voltage-states9` (on M5: OFF + 12 bins from 338 to 1578 MHz; on M1: OFF + 6 bins from 400 to 1278 MHz). Unlike driver-reported `Device Utilization %` (Activity Monitor), which can read 70–80% while compositing desktop UI at the lowest clock bin, frequency-scaled utilization reflects true remaining headroom.
- **Neural Engine**: IOReport exposes no DVFS state residency for ANE, so the last bar displays **power ratio** (`30 s average CLPC ANE model power ÷ measured full-load ANE model power`: 6.85 W on M5, 6.09 W on M1), not utilization.

## Do Cache and DRAM Latencies Scale with Core Frequency?

`bench/fscale.c` varies sleep gaps between pointer-chasing bursts so macOS sweeps core frequencies, fitting $\text{cycles} = c_0 + t_0 \cdot f$ (M5 results, 2026-11-30; M1 measurements live in `chips/m1/bench/fscale.json` and [memory-bench.md](memory-bench.md)):

| Level | M5 P-Core | M5 E-Core | Conclusion |
| --- | --- | --- | --- |
| L1 | 6.0 cycles (constant 2.0–4.5 GHz) | 5.2 cycles (constant 1.0–3.0 GHz) | Clocked with the core; halving clock doubles ns latency |
| L2 | 13.5 cycles (constant 2.0–2.8 GHz) | 17–19 cycles (constant 1.0–2.8 GHz) | Clocked with the cluster |
| DRAM | ~48 cycles + 35 ns | ~36 cycles + 103 ns | Core side scales in cycles; fabric/DRAM side is fixed ns (plus independent DRAM power states: ~27 ns hot burst vs. ~137 ns after >10 ms idle) |

## Mapping GPU and ANE Temperature Keys

Running the exact same Core ML model for 40 s on GPU vs. ANE on M5 (2026-12-14) identified the undocumented SMC prefixes:

| Workload | Top Temperature Rises |
| --- | --- |
| GPU | `Tg` +38.7 °C (to 79.6), `TC` +37.7, `TVD` +33.9, `Ts` +30.5, `Te` +27.6, `Tp` +26.7, `Ta` +23.2 |
| ANE | `TC` +52.2 °C (to 102.9), `Ta` +51.4 (to 96.8), `TVD` +50.1, `Tp` +39.3, `Ts` +28.4, `Te` +26.3, `Tg` +25.7 |

Thus `Tg*` maps to GPU die (`t_gpu`, displayed in Overview and Module 2) and `Ta*` maps to ANE die (`t_ane`, logged and plotted in Module 2).
