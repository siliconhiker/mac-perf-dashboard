[简体中文](../architecture.md) | **English**

# Architecture, UI & Data Pipeline

This document details the four dashboard modules, CLI flags and sampling cadences, data acquisition pipeline, 30-day minute-level log schema, and the idle-filtered per-rail floor estimation algorithm. Back to [README](../../README.en.md).

## UI Overview & Interactions

The UI adapts automatically to system light/dark mode (`prefers-color-scheme`), uses local system and monospace fonts only, and makes zero external network requests.

- **Sticky Header**: Displays hardware summary (SoC, P/E core counts, RAM), sampling status, and the global **time-window selector** (`15m` / `1h` / `6h` / `24h` / `7d`). When you scroll past the Overview system-power figure, a synchronized `Total x.x W` readout (30 s average) appears automatically in the header. If recorded data covers less than half the selected window, a badge warns `"Only x hours/min of data"`.
- **Four Collapsible Modules**: Click any module header to fold/unfold it; states persist in `localStorage`.

| Module | Contents & Interactive Controls |
| --- | --- |
| **1 · Overview** | Three summary cards plus a full-width **Power Breakdown** card:<br>• **Per-Core · GPU · ANE**: Individual bars for each E/P core, frequency-scaled GPU utilization, and ANE model power as a fraction of measured peak; total CPU utilization, GPU utilization, and ANE model power; coalition-based split into **User-Visible Apps** (with Dock icon) vs. **User-Invisible** (menu-bar extras, background services, system accounts, kernel/interrupts) with aggregate P/E IPC (hover for peak-width percentage and idle wakeups) and the top CPU consumer (with its share of system CPU/GPU/ANE); P/E cluster frequencies and percentage of peak.<br>• **Memory · Disk · Network**: Memory pressure, 5-segment physical RAM bar (App / Wired / Compressed / Cached / Free), Used/Available GB, DRAM controller R/W bandwidth (GB/s), compression/decompression, swap in/out, disk R/W, and network down/up.<br>• **Power · Thermal · Battery**: System power (`PSTR`), battery bar (% and remaining Wh), selected-window average power, awake duration & Wh energy, battery runtime estimate (based on last 15 min awake average), thermal pressure level, skin temperature, CPU/GPU temperatures, battery temperature, display brightness, USB-C power output, and battery health/cycle count.<br>• **Power Breakdown**: Splits system power into **Floor** (baseline power at current brightness), **Load** (dynamic power saveable by closing apps), and **External** (USB-C output + boost loss, AC/charging input conversion loss), showing live W, %, selected-window Wh, sub-component breakdown, and live floor-source status. |
| **2 · System Power, Thermal & Throttling** | • **Power Decomposition**: Proportional nested power tree (System → Main Rail / Off-Main → P-cores, E-cores, SRAM, GPU, DRAM, SSD, Other Rails, Main Rest / USB-C, AC & Charging Loss, Display & Other) with provenance badges; stacked timeline chart; auto-detected power-step buttons plus click-and-drag attribution over any window ≥ 60 s compared against the preceding equal-length baseline (per-block W delta, per-app GPU time and CPU delta).<br>• **Thermal & Throttling**: Thermal pressure tiles and background shading (`Nominal` / `Moderate` / `Heavy` / `Trapping` / `Sleeping`), P/E/GPU frequency & multi-sensor temperature curves (P-core, E-core, GPU, ANE, skin, battery), per-level full-load P-cluster frequency table, and persistent thermal event log. |
| **3 · Per-App Usage** | • **System-Wide Clamping Banner**: Automatically appears above the table whenever `thermal.clamp()` detects the P-cluster disabled (`< 0.05` active cores) while the E-cluster has work (`≥ 1.0` active cores) yet remains pinned at its minimum DVFS floor for ≥ 60 s, preventing false blame on individual apps.<br>• **13-Column Responsive Table**: App (coalition-merged, clickable `▸` tree-expandable child processes with quiet-child collapsing; 3-color labels: **blue** visible apps / **gray** user background / **green** system accounts), Verdict (hover badge for full diagnostic rationale; no separate Rationale or Equivalent GHz columns), CPU (P/E stacked bar + %), 60-point CPU sparkline, GPU, ANE, Power (W/mW & % of system; hover for CPU/ANE/GPU split), Cumulative Energy (Wh/mWh), IPC (hover for P/E split), Memory, Disk (hover for R/W split), Scheduling Wait, and Idle Wakeups/s. Fixed proportional column layout fits 1280px with zero horizontal scroll; automatically hides ANE (≤ 1180px), Disk (≤ 1080px), and IPC (≤ 980px) on narrower viewports.<br>• **Sorting & Live Cadence**: 8 sort modes (CPU, GPU, Power, Energy, Memory, Wait, Idle Wakeups, P-core CPU) taking the top 60 apps server-side per metric (EMA-smoothed ordering, top 25 displayed); live App sampling selector (`5/10/15/30/60 s`). |
| **4 · Performance Profiling** | • **4.1 System & Microarchitecture**: SoC interconnect diagram, core pipeline diagrams, and ARM64 assembly-measured throughput & out-of-order window tables.<br>• **4.2 Memory Latency & Bandwidth Benchmarks**: Pointer-chasing latency curves, frequency-scaling table, STREAM bandwidth vs. memory controller measurements, and multi-chain MLP curves, with a one-click **Re-measure** button (~1.5 min).<br>• **4.3 Top-Down Analysis**: Displays P/E cluster Retiring / Frontend Bound / Bad Speculation / Backend Bound and L1D / L2 / dTLB / L1I / Branch MPKI when optional `sudo ./pmu_helper` is running. |

## Time Windows & Two-Tier Storage

The header time window (`15m`, `1h`, `6h`, `24h`, `7d`) controls Overview average power, awake time, Wh energy, the three Power Breakdown Wh segments, and Module 2 charts, spike attribution, and thermal tables. All other "current" card values are **30-second rolling averages**; battery runtime uses the **last 15 minutes** of awake average power.

Backend storage has two tiers:

1. **In-memory 5-second points**: Held only in backend RAM (up to 6 hours since launch, never written raw to disk) to render high-resolution curves, live 30 s readouts, and recent spike attribution.
2. **Local 30-day minute-level log**: Appends one JSON line per minute to `run/daily/YYYY-MM-DD.jsonl` (gzipped to `.jsonl.gz` after midnight, pruned after 30 days; `run/` is git-ignored). On startup the server reloads the last 7 days to populate pre-restart history, 24 h / 7 d charts, and older jump attribution. On exit or `SIGTERM`, the partial current minute is flushed so Wh totals stay continuous across restarts (see [power.md](power.md#across-dashboard-restarts)).

### Minute-Level Log Schema

| Field | Contents |
| --- | --- |
| `ts`, `dt` | Unix timestamp when written and elapsed seconds since the previous line |
| `power` | Per-minute averages (W, columns match `power.COLS`): `total` (`PSTR`), `main` (`PMVC`), `off`, `cpu_p`, `cpu_e`, `sram`, `gpu`, `dram`, `ssd`, `rails_other`, `rest`, USB-C `usb`, AC input `ac_in` (`PDTR`), CLPC/PMP reference models, brightness, AC flag `ac`, disk, network, DRAM bandwidth; plus sample count `n` and awake seconds `sec` |
| `thermal` | Per-minute averages (columns match `thermal.COLS`): P/E/GPU frequencies, peak bin reached, busy ratios, active core counts; P-core, E-core, GPU (`t_gpu`), ANE (`t_ane`), skin, palm, battery temperatures; and max thermal pressure `level` |
| `batt` | Charge %, remaining Wh, AC connected, charging state, battery health %, cycle count |
| `cpu`, `sys` | Per-process CPU % via `ps` (≥ 0.5%, all accounts) and list of system-account names |
| `gpu` | Per-App (coalition) GPU time share (%, ≥ 0.5%) |
| `app_cpu` | Per-App CPU % (matching App table names/definitions, used for historical jump attribution) |
| `app_wake` | Per-coalition idle wakeups/s (including system services, ≥ 1/s; `_total` sums all coalitions) |
| `app_w` | Per-App attributed power `[CPU, GPU, ANE]` in W (same algorithm as App table, ≥ 0.05 W total) |
| `app_base` | Per-rail and summed floor W, `small` (apps below 0.05 W), `other` (unlisted processes & kernel), measured 4-rail total `rails`, and sample count `n` |

## CLI Options & Sampling Cadence

```bash
python3 server.py [--port 8765] [--interval 30] [--thermal-interval 5]
```

| Flag | Default | Description |
| --- | --- | --- |
| `--port` | `8765` | HTTP port (bound strictly to `127.0.0.1`) |
| `--interval` | `30` | App table sampling interval in seconds (`5` / `10` / `15` / `30` / `60`, all divide 60 cleanly so every log minute has app data). Also editable in the UI and persisted to `run/settings.json`; CLI flag overrides saved setting |
| `--thermal-interval` | `5` | Power & thermal chart point spacing in seconds. SMC rails are always polled once per second and averaged over this interval |

Default sampling cadences:

| Data Stream | Cadence | Collector |
| --- | --- | --- |
| SMC power rails, USB-C out, brightness, disk & net bytes | Polled at fixed 1 s timestamps (drift-free), averaged every 5 s | `power_helper` |
| CLPC / PMP reference models, DRAM controller R/W bandwidth | Every 5 s | `power_helper` |
| Temperatures, P/E/GPU DVFS residency & frequencies, thermal pressure | Every 5 s (pressure transitions appended immediately to `run/thermal_events.jsonl`) | `thermal_helper` |
| Battery %, remaining Wh, health & cycles | 15 s cache (`ioreg`); 1 h cache for health (`system_profiler`) | `thermal.py` |
| App table, per-core util, memory pressure, foreground apps | Every 30 s (configurable, aligned to `:15`/`:45`) | `collector.py`, `coalition.py` |
| Minute-level log write | On every full minute + `flush()` on exit | `dailylog.py` |
| Browser refresh | Power/thermal incremental fetch every 5 s; App snapshot polled ≤ every 5 s, redrawn only on new snapshots | Browser |

**Measured overhead**: Backend Python server + `power_helper` + `thermal_helper` combined use **~1% of one CPU core** and **~50 MB RAM** (measured over 120 s on M5 with the browser tab open).

## Data Acquisition Pipeline & Provenance Badges

All core telemetry reads existing OS/hardware counters and computes deltas without `sudo`:

- **SMC Hardware Power & Temps**: Direct IOKit calls to `AppleSMC` for `PSTR`, `PMVC`, `PDTR`, individual `P[PR]?[bl]` rails, and grouped temperature sensors (with IOHID `GPU MTR Temp Sensor*` fallback in `thermal_helper` when SMC `Tg*` reads 0 on M1).
- **IOReport Frequencies, GPU & DRAM Bandwidth**: `CPU Stats`, `GPU Stats / GPUPH`, `PMP / DRAM Bandwidth` (M1) or `PMP / DCS BW` (M5), M1 `PMP / Energy Counters`, plus hidden AppleCLPC channels for M1 & M5 on macOS 27 (reference comparison only).
- **Thermal Pressure & Battery**: Darwin notify key `com.apple.system.thermalpressurelevel`, `AppleSmartBattery` (`PowerOutDetails` for USB-C out), and `system_profiler SPPowerDataType`.
- **Processes & Resource Coalitions**: Per-process `proc_pid_rusage(RUSAGE_INFO_V6)` for current-user processes (instructions/cycles, P/E split, scheduling wait, page-fault wait, wakeups) paired with rootless `coalition_info_resource_usage` across *all* accounts including `WindowServer` and system daemons (covering ~97% of total CPU; remainder is kernel/interrupts). Foreground apps come from `lsappinfo list`.
- **Per-Core Util & Memory**: Mach `host_processor_info`, `vm_stat`, and `kern.memorystatus_vm_pressure_level`.
- **Hardware PMU Top-Down (optional, root)**: Private `kperf` / `kperfdata` via standalone `sudo ./pmu_helper` writing `run/pmu.json`.

Every power figure carries a provenance badge: **Measured** (direct hardware sensor), **Delta** (difference of two measured rails), **Inferred** (measured rail mapped to a component via step-load experiments), **Calibrated** (brightness sweep curve), or **Estimated** (no sensor; derived from measured slopes such as AC/charging input loss and USB-C boost loss).

## Idle Floor Estimation Algorithm (`apppower.py`)

Static rail floors — used both in the Overview Floor/Load/External breakdown and before distributing dynamic rail power to apps — apply **strict per-rail idle filtering first** before computing percentiles, preventing sustained heavy workloads from inflating the baseline:

1. **Per-rail idle gates (`_is_idle`)**:
   - `cpu_p`: `p_cores < 0.20`
   - `cpu_e`: `e_cores < 0.80`
   - `sram`: `p_cores < 0.20` and `e_cores < 0.80`
   - `gpu`: `gpu_use` (or `gpu_busy`) `< 0.12`
   - `rails_other` (unprofiled chips): `p_cores < 0.25`, `e_cores < 0.90`, and `gpu < 0.12`
   - `rest` and `dram`: **display must be on** (`screen_on`: some display is awake; older logs without it fall back to `off > 1.5 W`, which alone misreads low brightness on M5 as display off) AND CPU/GPU idle (`p_cores < 0.25`, `e_cores < 0.90`, `gpu < 0.12`)
2. **Per-rail 4-tier fallback chain (`_floors`)**:
   - **`log` (preferred)**: 25th percentile, weighted by awake seconds (capped at 60 per minute), across qualifying idle minutes in the last 7 days of daily logs (requires **≥ 10 idle minutes** in total).
   - **`recent`**: 20th percentile, weighted by each point's duration, across qualifying idle 5-second points in the last 6 hours of in-memory history, timestamp-matched to `thermal` (requires **≥ 2 min** of idle points in total).
   - **`default`**: Chip profile `floorDefaults` (measured display-on idle levels for that chip).
   - **`zero`**: `0` W on unprofiled chips until ~2 min of idle samples accumulate.
3. **Refresh & UI indicator**: Recomputed every 60 s (or every 3600 s once every active rail is backed by `log`). The aggregate status (`log` / `recent` / `mixed` / `default` / `zero`) appears in the Overview Power Breakdown header; hover it to inspect the exact source of each rail.
