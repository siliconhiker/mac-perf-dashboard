[简体中文](../power.md) | **English**

# System Power Decomposition

This document explains how every block in the power breakdown is derived and documents the hardware experiments behind it. Primary experiments were conducted on an Apple M5 MacBook Air 13 (`chips/m5/profile.json`); M1 rail mappings and evidence live in [`chips/m1/profile.json`](../../chips/m1/profile.json), and instructions for porting new chips are in [porting.md](porting.md). Outdated hypotheses superseded by later experiments have been removed. Back to [README](../../README.en.md).

## Power Decomposition Tree

The upper half of Module 2 breaks total system power into hierarchical blocks without `sudo`. Every block is explicitly tagged by provenance: **Measured** (direct hardware sensor), **Delta** (difference of two measured values), **Inferred** (measured sensor power mapped to a component via step-load experiments), or **Estimated** (no sensor; derived from measured empirical relationships). Self-reported chip energy models (CLPC hidden channels) are excluded from the decomposition and shown only for comparison.

```text
System Total (Measured)                PSTR, 30 s rolling average
├─ Main Power Rail (Measured)          PMVC (~3.8 V)
│   ├─ Sensed Components (Measured)    Sum of 29 rails: P-cores, E-cores, Cache, GPU, DRAM (+ M1 SSD), other rails
│   └─ Main Rail Rest (Delta)          Main rail minus sum of sensed rails
└─ Off-Main (Delta)                    System total minus main rail (collapsed if only "Other" is present)
    ├─ USB-C Power Out (Measured)      Shown when external devices draw power from USB-C ports
    ├─ USB-C Boost Loss (Estimated)    Fixed 0.55 W when USB-C power out is active (M5)
    ├─ AC / Charging Loss (Estimated)  Shown on AC: max(0, perWatt × (max(PSTR, PDTR) − 6 W)), M5 0.07 / M1 0.08
    └─ Other (Delta)                   Display backlight/panel driver & keyboard backlight, compared to calibration
```

Basis for the two estimated blocks: across 6 hours of history, the residual of `Other − Display Calibration` averaged −0.22 W on battery with no peripherals, +0.33 to +0.45 W on battery with a USB-C device drawing power, and grew linearly with adapter input on AC. On AC with a USB device attached (13 W system, battery not charging), subtracting both estimates left a +0.05 W residual. The collector also logs adapter input `ac_in` (`PDTR`): while charging, `PDTR` exceeds `PSTR` by the power entering the battery cells, so the dashboard estimates **AC & Charging Loss** from `max(PSTR, PDTR)` and deducts it from "Other" into External (note that charging efficiency across charge rates has not yet been systematically bench-calibrated and remains an estimate).

### Data Source Verification (2026-12-11, on battery)

| Source | Finding |
| --- | --- |
| SMC `PSTR` (System Total) | Used for system total, updated 1/s. Verified twice against the battery fuel-gauge coulomb counter on M5 within ±0.31 W (within 0.07 W on M1); see "The 0.45 W Display-Off Residual" below |
| SMC `PPBR` (battery discharge), `Pb0f` (gauge V × I) | Readable, but larger error vs. coulomb counter (`PPBR` reads +11% high at light load on M5, and has a 1.5–2.5 W zero offset on M1); unused |
| SMC `PDTR` (adapter input) | 0 on battery; matches `PSTR` within 0.35 W on AC (not charging). Exceeds `PSTR` while charging (`ac_in`) |
| SMC individual power rails | Readable (29 `P[PR]?[bl]` float keys on M5); meanings undocumented by Apple |
| IOReport `Energy Model` (used by `powermetrics` / `macmon`) | Frozen both rootless and with `sudo` on macOS 27: 167 channels did not advance a single bit over 3 min. Only `GPU Energy` (nJ) ticks |
| Display | No standalone backlight key changes with brightness on Air (`PBLR` stays 0.007 W). However, `Total − Main Rail` varies strictly with brightness |
| DRAM | Sensed via three rails: `PP4b`, `PP2b`, `PP9b` on M5 (`PR4b`, `PP2b`, `PP9b` on M1); see "DRAM Power Rails" below |

### Mapping Power Rails via Step Loads

All `P*` / `V*` / `I*` SMC keys were logged once per second on M5 while applying isolated workloads (display brightness 69%):

| Workload | `PPBR` | Main `PMVC` | `PP0b` | `PPbb` | `PP7b` | `PP1b` | Total − Main |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Idle | 6.7 | 3.3 | 0.5 | 0.1 | 0.1 | 0.8 | 3.4 |
| 1 P-core full | 12.2 | 8.6 | 3.8 | 0.2 | 0.5 | 0.8 | 3.7 |
| 4 P-cores full | 19.9 | 16.3 | 9.8 | 0.3 | 0.8 | 0.8 | 3.7 |
| 10 threads full (4 P + 6 E) | 21.2 | 17.6 | 9.8 | 1.7 | 0.9 | 0.8 | 3.6 |
| 6 background-QoS threads (E-cores, low freq) | 7.1 | 3.6 | 0.5 | 0.4 | 0.0 | 0.8 | 3.5 |
| 4-thread memory copy (2 × 512 MB/thread) | 18.7 | 15.1 | 8.3 | 0.2 | 1.8 | 0.8 | 3.6 |
| Core ML on GPU | 23.7 | 20.2 | 0.5 | 0.1 | 0.1 | 14.3 | 3.5 |
| Core ML on Neural Engine | 14.8 | 11.2 | 4.6 | 0.2 | 0.9 | 0.8 | 3.5 |
| Direct SSD write (`F_NOCACHE`, 16 GB) | 13.5 | 9.9 | 2.0 | 1.1 | 0.3 | 0.8 | 3.6 |
| Direct SSD read | 11.2 | 7.6 | 1.7 | 0.1 | 0.0 | 0.8 | 3.6 |

Key conclusions:

- **`PP0b` = P-cores + Neural Engine**: Rises under P-core work (0.62 → 1.01 V) and also carries ANE (see next section).
- **`PPbb` = E-cores**: Rises only when E-cores execute and ramp frequency (0.65 → 0.95 V).
- **`PP1b` = GPU**: Rises strictly under GPU workloads (0.40 → 0.97 V).
- **`PP7b` = CPU Cache SRAM (inferred, weakest evidence)**: Tracks `max(VP0b, VPbb) + 0.06 V` (±0.04 V) with a floor around 0.77–0.85 V typical of SRAM retention voltage. During rare seconds with idle P-cores (`PP0b` 0.03 W) and high-frequency E-cores (`PPbb` 1.6–3.2 W), `PP7b` drew 0.77–0.90 W, indicating shared CPU cache SRAM. (The 1.8 W reading during the initial 4-thread copy was caused by heavy page faulting; controlled DRAM copy barely moves `PP7b`.)
- **`Total − Main` stays flat at 3.4–3.7 W** across all SoC/SSD workloads and moves only with display brightness — proving display backlight and panel electronics draw directly from the battery/system bus outside `PMVC`.
- **`Main Rail Rest`** (`PMVC` − sum of sensed rails) scales with SoC load (1.8 W idle → 4.3 W 4P → 4.8 W GPU), capturing VRM buck losses, unsensed SoC blocks, wireless (N1 on M5), and SSD (on M5 Air).

### Which Rail Powers the Neural Engine?

Two controlled A/B runs on M5 (2026-12-14, AC non-charging, 20 s rest between segments) isolated ANE vs. GPU on the exact same Core ML model (40 s each, two passes):

| Two-Pass Mean | Idle | Core ML on GPU | Core ML on ANE |
| --- | --- | --- | --- |
| `PP0b` (W) | 1.02 | 1.49 | 7.35 |
| `PP1b` (GPU, W) | 1.41 | 9.25 | 1.73 |
| `PP7b` (CPU Cache, W) | 0.40 | 0.26 | 1.01 |
| `PP2b + PP4b + PP9b` (DRAM, W) | 0.86 | 2.54 | 3.00 |
| Active P-cores | 0.47 | 0.61 | 0.92 |
| Sum of coalition CPU model W | 1.25 | 1.58 | 3.11 |
| Sum of coalition ANE model W | 0 | 0 | 4.83 |
| DRAM R+W Bandwidth (GB/s) | 14.1 | 30.9 | 38.2 |

Running ANE instead of GPU raised `PP0b` by **+5.9 W** while adding only 0.3 active P-cores; coalition models reported +1.5 W CPU and +4.8 W ANE (6.3 W combined), matching `PP0b` closely (M1 exhibits the exact same shared-rail behavior on `PP0b`). Therefore, **ANE shares the P-core rail (`PP0b`)** and has no dedicated rail. Accordingly, `apppower.py` pools the dynamic power of `cpu_p + cpu_e + sram` as **CPU + ANE**, apportioning it by `(cpu_model_w + ane_w)`.

### Per-Core Card Percentage Denominators

Denominators for the Overview Per-Core card are stored under `peaks` in each chip's `profile.json` (M5 values below; M1 uses `ipcP: 7.98`, `ipcE: 3.95`, `aneModelW: 6.09`):

| Metric | M5 Denominator | Source |
| --- | --- | --- |
| P-core IPC (% on hover) | `10.0` | Peak measured IPC in `chips/m5/bench/uarch.json` (`nop` issue/retire width; integer `add` is 7.71) |
| E-core IPC (% on hover) | `5.96` | Same (`nop`; integer `add` is 3.98) |
| ANE Power | `6.85 W` | Median CLPC ANE model power over 88 s under full `load_coreml` ANE load (peak 7.44 W) |

Using `nop` width rather than `add` throughput ensures numerator and denominator share the same architectural ceiling (hardware retired-instruction counters include `nop`, and mixed real code with ALU + load/store + branch + zero-cost register moves can exceed ALU-only throughput). Note that P-core and E-core percentages use different denominators and are not directly comparable across clusters, and the ANE bar shows **power ratio**, not utilization.

### DRAM Power Rails

Scanning all 2,432 SMC keys (137 float V/I/P keys) on M5 (2026-12-11) while alternating 4-thread register-only compute vs. 4-thread memory copy (80–104 GB/s R+W, 18 s each, 3 passes, same thread count) isolated three rails:

| Rail | Voltage | Idle | Pure Compute | Mem Copy | Copy − Compute (3 passes) |
| --- | --- | --- | --- | --- | --- |
| `PP4b` | 1.03–1.05 V (constant) | 0.38 | 0.77 | 2.27 | +2.18 / +0.49 / +1.82 |
| `PP2b` | 0.84–0.86 V | 0.54 | 0.67 | 1.30 | +0.88 / +0.21 / +0.80 |
| `PP9b` | 0.85–0.91 V | 0.37 | 0.43 | 0.86 | +0.73 / +0.07 / +0.49 |
| `PP7b` | Follows P-core | – | – | – | < +0.3 A, not DRAM |
| Other constant 1.8 / 1.2 / 0.55 V rails | — | < 0.05 | — | — | Flat |

- `PP4b` (~1.05 V constant) matches LPDDR5X VDD2H core supply; `PP2b` and `PP9b` (0.85–0.90 V) correspond to VDD2L and/or memory controller/PHY and are summed with `PP4b` as DRAM. (On M1, the equivalent trio is `PR4b` + `PP2b` + `PP9b`.)
- Note: any custom copy benchmark must insert a compiler memory barrier (`__asm__ volatile("" ::: "memory")`) after `memcpy` so `-O2` does not optimize away dead stores.

Two rejected quantities:
- `PHPS` (≈ `PZC0` / `PZC1`) exceeded `PMVC` (21.4 W vs. 20.2 W) under full GPU load with unknown scope; unused.
- IOReport `GPU Energy` reports 19 W under full GPU load vs. 14.2 W on `PP1b` and 17.6 W total system delta (incl. conversion losses); it is a chip model and shown for comparison only.

### On AC Power & Charging

Measured on M5 (2026-12-12) with a 60 W adapter, battery held at 76% (`IsCharging = No`, `Amperage = 0`), 43% brightness, and a 1.0 W USB-C peripheral:

| Workload | Adapter `PDTR` | `PSTR` | Main `PMVC` | `PSTR − Main` | `PPBR` | `Pb0f` |
| --- | --- | --- | --- | --- | --- | --- |
| Idle | 5.81 | 5.94 | 2.45 | 3.49 | 1.23 | 0.88 |
| 1 P-core | 11.79 | 11.44 | 7.96 | 3.47 | 1.10 | 0.76 |
| 2 P-cores | 13.92 | 14.01 | 9.98 | 4.04 | 1.05 | 0.71 |
| 4 P-cores | 19.79 | 19.64 | 15.53 | 4.11 | 0.91 | 0.56 |
| GPU full | 23.00 | 23.31 | 18.63 | 4.68 | 0.79 | 0.45 |

- **`PSTR` remains accurate on AC**: stays within 0.35 W of adapter input `PDTR`.
- **Off-main now scales with power**: unlike battery mode, `PSTR − PMVC` rises from 3.5 W to 4.7 W (~0.07 W per system watt on M5; ~0.08 W/W on M1) because `PSTR` sits on the adapter input side and captures the 20 V → system-bus buck conversion loss. The dashboard estimates this as `max(0, perWatt × (max(PSTR, PDTR) − 6 W))` under **AC Input Loss** (or **AC & Charging Loss** while charging) and deducts it from "Other".
- **`PPBR` / `Pb0f` carry a zero offset on AC**: they sit near 1 W and drop as load increases. Rechecked 2026-12-16 against the fuel gauge (on AC, held at 80% and not charging, idle → 4 P cores for 24 s → idle): `InstantAmperage` and `PowerTelemetryData.BatteryPower` stayed at 0 the whole time, while `PPBR` read 1.20–1.26 W idle and 0.64–0.69 W at 31 W adapter input, returning to 1.2 W within one 2 s sample after the load stopped (about −0.023 W per adapter watt). So it is neither an unsigned magnitude (the true current is 0) nor lag; it is an offset in this measurement path, the same one that makes `PPBR` read 0.75 W high on battery. They are reference-only, labelled “battery side (offset)”, and AC is detected from adapter input plus the fuel gauge's `ExternalConnected`.
- **Charging caveat**: while charging, `PSTR` excludes power stored into the battery cells but includes input buck and charger circuit heat losses, whereas `PDTR` (`ac_in`) captures total adapter draw. Applying the `acInputLoss` slope to `max(PSTR, PDTR)` keeps "Other" reasonable during charging, though true efficiency across charge rates has not been systematically calibrated.

### USB-C Power Output

Peripherals powered from USB-C ports draw outside `PMVC`, inflating `PSTR − PMVC`. Reading `PowerOutDetails` from `ioreg -rn AppleSmartBattery` yields per-port output in mW (e.g., 6.107 W output produced a 6.6 W delta, leaving ~0.5 W of boost-converter loss). The dashboard reports measured USB-C output separately and estimates boost loss at 0.55 W when active on M5.

### Display Calibration

`python3 power_calib.py` steps brightness across 11 shuffled levels (0%–100%, two passes, 10 s hold discarding the first 4 s), recording `PSTR − PMVC` to `run/power_calib.json` (reference curves ship in each chip profile). M5 MacBook Air (`PSTR` basis, W):

| Brightness | 0% | 10% | 20% | 30% | 40% | 50% | 60% | 70% | 80% | 90% | 100% |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `PSTR − PMVC` | 0.88 | 0.86 | 0.97 | 1.12 | 1.50 | 2.58 | 2.80 | 3.07 | 3.48 | 4.05 | 4.74 |

- Pass-to-pass repeatability is < 0.05 W at nearly every step. Both M5 and M1 Airs exhibit a noticeable step between 40% and 50% on the OS brightness slider (`DisplayServicesGetBrightness`).
- At 0% slider, 0.88 W remains (minimum backlight + 60 Hz panel driver/TCON); `pmset displaysleepnow` drops this by 0.85 W to ~0 W.
- Keyboard backlight at max brightness adds ~0.55 W to Off-Main.

### Three Power Telemetry Sources: SMC Rails vs. CLPC vs. PMP

- **SMC Power Rails**: Actual board-level voltage/current sensors — the sole basis of our power decomposition.
- **CLPC Energy Model**: Kernel scheduler (`AppleCLPC`) activity-based estimate used for millisecond DVFS/power budgeting (`cpu`, `gpu`, `ane`, `dram`, `dcs`, `pkg`).
- **PMP Energy Counters**: On-die power-management coprocessor residency-based model (`IOReport PMP / Energy Counters`: `SOC_REST`, `DISP`, `GPU SRAM`, media engines). Available rootless on M1; absent on M5.

Key empirical properties:
- CLPC DRAM tracks measured DRAM bandwidth almost linearly ($R^2 = 0.998$), confirming it is traffic-modeled rather than sensed.
- On M5, CLPC overestimates high-load rails (+7%–20% CPU, +35%–41% GPU) — conservative for power capping — whereas on M1 full-load CPU CLPC actually reads lower than measured rails (see [todo.md](todo.md)).
- **Per-Coalition Energy (`struct coalition_resource_usage`)**: XNU tracks per-app-group `energy`, `gpu_energy_nj`, `ane_energy_nj`, and `gpu_time` rootlessly across all ~600 coalitions (including `WindowServer`, taking ~25 ms to scan). On macOS 27, CPU `billed_to_me`/`_to_others` is populated (XPC work billed back), while GPU `billed_to_me`/`_to_others` is always 0, so WindowServer's compositing GPU energy stays on WindowServer.

### Why `Energy Model` Fails Even with `sudo`

```sh
sudo ./power_helper --energy run/energy.json
```

Tested on macOS 27 (2026-12-11) as `uid 0`: every channel in IOReport `Energy Model` except `GPU Energy` remained frozen at 0. Per [macmon's README](https://github.com/vladkens/macmon), macOS 27 requires a private Apple entitlement (`com.apple.private.pmgr.nrg.reporting`) rather than root alone.

### CLPC Hidden Energy Channels (Comparison Only)

`AppleCLPC` exposes hidden channels omitted from `IOReportCopyAllChannels` that can be subscribed rootlessly by channel ID (technique and firmware-derived IDs credited to `macmon`). `power_helper.c` includes macOS 27 IDs for **both M1 (`com.apple.driver.AppleT8103CLPCv3`) and M5 (`com.apple.driver.AppleT8142CLPC`)**; if the driver bundle or OS major version does not match, CLPC channels are safely skipped.

M5 comparison vs. SMC rails (W):

| Workload | Model CPU | Measured P+E+`PP7b` | Model GPU | Measured `PP1b` | Model ANE | Model DRAM | Model DCS | Model Pkg | Measured `PMVC` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Idle | 0.56 | 0.41 | 1.11 | 0.78 | 0 | 0.19 | 0.07 | 2.05 | 2.95 |
| 4 P-cores full | 12.50 | 10.58 | 1.14 | 0.82 | 0 | 0.22 | 0.09 | 14.16 | 15.42 |
| 10 threads full | 14.61 | 12.49 | 1.16 | 0.85 | 0 | 0.20 | 0.09 | 16.29 | 17.77 |
| Core ML on GPU | 2.98 | 2.64 | 17.74 | 13.01 | 0 | 0.66 | 0.44 | 22.16 | 21.89 |
| Core ML on ANE | 3.42 | 5.35 | 1.18 | 0.84 | 2.91 | 0.97 | 0.45 | 9.24 | 11.07 |

*(Earlier 1/4-thread memory-copy rows from this table were invalidated because the prototype lacked a compiler barrier; see the controlled DRAM sweep below.)*

### The 0.45 W Display-Off Residual: Calibrating `PSTR` vs. Coulomb Counter

To determine whether an earlier 0.45 W display-off residual in `PPBR − PMVC` was a hidden load or sensor bias, we compared SMC totals against the battery fuel gauge's raw remaining capacity (`AppleRawCurrentCapacity`, mAh × voltage) on M5 (2026-12-13):

| Sensor | ~6.8 W Normal Use (19 min) | ~15.0 W 2P Full Load (11 min) |
| --- | --- | --- |
| `PSTR` | +0.31 W (+4.6%) | −0.31 W |
| `Pb0f` | +0.44 W (+6.5%) | −0.53 W |
| `PPBR` | +0.75 W (+11.0%) | −0.27 W |

`PPBR` read +0.44 W higher than `PSTR` at light load — accounting precisely for the 0.45 W residual. The dashboard standardized on `PSTR` (±0.3 W uncertainty on M5; within 0.07 W on M1).

### Power Jump Attribution

Below the stacked power chart, the UI automatically scans minute averages across the active window, flagging any minute boundary whose 4-minute post-average differs from its 4-minute pre-average by **≥ 0.8 W and ≥ 15%** (deduplicated within ±5 min). Clicking a jump — or dragging any window **≥ 60 s** on the chart — compares it against the preceding equal-length baseline across three tables:

1. **Power Decomposition Blocks** (W delta, identical blocks to the tree/chart).
2. **Per-App GPU Time** (coalition GPU time %, identical to the App table).
3. **Per-App CPU Usage** (identical to the App table).

History prior to the current launch is seamlessly loaded from the minute-level daily log (`power`, `app_cpu`, `gpu`).

*First real-world catch (2026-12-13 11:39)*: an unexplained idle jump from 5.4 W to 7.9 W showed GPU rising +0.9 W and Main Rest +1.0 W, pinned directly to `com.apple.SafariPlatformSupport.Helper` ("AutoFill (Clash Verge)") holding 45% GPU time in the background.

### Across Dashboard Restarts

In-memory 5 s points are no longer dumped to JSON; pre-restart history comes from the minute-level log, and exiting flushes the partial current minute. Restarting 20 s into a minute during a fluctuating GPU load yielded identical Wh up to the last logged minute (`9.5700 / 9.5700 Wh` at 1 h, `63.7000 / 63.7000 Wh` at 6 h) and within `0.006 Wh` (2 s) including the flushed partial minute.

### Controlled DRAM Power vs. Bandwidth Sweep

On M5 (2026-12-12, AC, 1 and 4 threads cycling `memcpy` + compiler barrier at 0/25/50/75/100% duty cycle, two passes):

| Workload | App Copy | Controller R+W | `PP4b` | `PP2b` | `PP9b` | 3-Rail Sum | Model DRAM | Model DCS |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Idle | – | 5 GB/s | 0.03–0.17 | 0.03 | 0.01 | 0.07–0.21 | 0.20–0.26 | 0.06 |
| 1-core spin | 0 | 5 | 0.03–0.05 | 0.14–0.27 | 0.08–0.13 | 0.29–0.40 | 0.35–0.42 | 0.21–0.31 |
| 4-core spin | 0 | 5 | 0.18–0.20 | 0.09–0.13 | 0.05 | 0.34–0.38 | 0.27–0.32 | 0.11–0.15 |
| 1-core 50% copy | 27 GB/s | 52 | 0.93–1.22 | 0.75 | 0.56–0.68 | 2.2–2.7 | 2.0 | 1.04 |
| 1-core 100% copy | 53 GB/s | 97 | 2.3 | 1.15 | 1.1 | 4.5–4.6 | 3.5 | 1.66 |
| 4-core 100% copy | 57–60 GB/s | 113–118 | 2.4–2.6 | 1.45 | 1.1–1.2 | 5.0–5.1 | 4.1–4.2 | 1.8–1.9 |

Linear fit across all 22 points vs. controller R+W GB/s:

| Metric | Intercept (0 GB/s) | Slope per GB/s | $R^2$ |
| --- | --- | --- | --- |
| 3-Rail Sum | 0.20 W | 44 mW | 0.95 |
| `PP4b` | 0.03 W | 22 mW | 0.91 |
| `PP2b` | 0.11 W | 12 mW | 0.97 |
| `PP9b` | 0.06 W | 10 mW | 0.88 |
| Model DRAM | 0.16 W | 35 mW | 0.998 |
| Model DCS | 0.15 W | 15 mW | 0.97 |

The 3 rails track DRAM traffic rather than CPU power (4 spinning cores drew 11 W on `PP0b` but only 0.35 W across DRAM rails). M1's controlled sweep (`data/m1/20261214_membw.md`) gave a remarkably similar slope of **43–45 mW/(GB/s)** (0.03 W idle → 2.45–2.58 W at 60 GB/s).

### What Is Inside "Main Rail Rest"?

On M5 (when disk is quiet), historical regression yields:

$$\text{Main Rail Rest} \approx 1.1\text{ W} + 0.39 \times (\text{Sum of Sensed Rails}) \quad (R^2 = 0.70,\; \pm 0.5\text{ W})$$

- **~1.1 W fixed base**: unsensed SoC domains (~0.2–0.4 W), Apple N1 wireless chip (`AppleCentauriAlpha/Beta`, ≤ 0.2 W each for Wi-Fi/BT on M5; M1's BCM4378 sits off the main rail), SSD idle, board PMIC/USB controllers, and static buck-converter losses.
- **Load-dependent portion**: buck-converter step-down losses (3.8 V → core voltages), plus active SSD I/O and wireless transfers.

### What Cannot Be Read Directly (M5 Air)

- **On-die sub-blocks**: IOReport `Energy Model` (`DISP`, `SOC_AON`, `AVE`, `VDEC`, `ISP`) is frozen on macOS 27 even with root.
- **SSD current**: `VR6b` reads 2.50 V, while `IR6b`/`PR6b` remain 0 even during 5.7 GB/s writes (no sense resistor populated on M5 Air; M1 Air does populate `PR6b`).
- **Backlight rail**: `PBLR` works on M5 MacBook Pro 14 (per iSMC logs) but reads ~0 on Air.
- **`PZD1`** is not SSD — it correlates 0.99 with CLPC's DRAM power model.

### Three Display / Sleep States (M5 Air)

| State | "Other" (Off-Main) | Main Rail | System Total |
| --- | --- | --- | --- |
| Minimum brightness (0% slider, screen on) | ~0.88 W (min backlight + panel driver) | — | — |
| Display Sleep (system awake) | ~0 W | 1.3–1.7 W | 1.9–2.3 W |
| Lid-closed system sleep | Unreadable | Unreadable | ~0.13–0.17 W avg (from `pmset -g log`) |

### DRAM Read / Write Bandwidth

`power_helper` probes IOReport's `PMP` group in three-tier priority order:

1. **`PMP / DRAM Bandwidth` (preferred, M1)**: Exact byte counters (`F0/F1/F2 RD/WR`) — accurate at idle and uncapped at full bandwidth.
2. **`PMP / DCS BW` (M5)**: Histogram counters. Because total channels (`AMCC RD / WR`) use coarse 4 GB/s bins (which would show ~2 GB/s at idle via midpoints), the collector sums finer 1 GB/s per-agent bins (treating bin 0 as 0) when total bandwidth is ≤ 8 GB/s, switching to `AMCC RD / WR` above 8 GB/s.
3. **`PMP / Bandwidth` (fallback)**: Histogram-based weighted average (some chips cap unidirectional bins at 30 GB/s).
