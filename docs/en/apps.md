[简体中文](../apps.md) | **English**

# App Table: Data Sources, Bottleneck Rules & Verified Facts

This document explains the App table layout, coalition grouping and tree-expandable children, column data sources, bottleneck diagnosis rules, and verified system facts. Back to [README](../../README.en.md).

## Table Layout, Tree Children & 3-Color Coding

The App table contains **13 responsive columns** with fixed proportional column widths so a **1280px** viewport fits cleanly with zero horizontal scrolling (the old Equivalent GHz column was removed, and the Rationale column was moved into the **Verdict badge hover tooltip**; compact formatting uses `mW`/`mWh`/`M`/`G`/`k`; viewports narrower than 1180 / 1080 / 980px progressively auto-hide `ANE`, `Disk`, and `IPC`, only enabling horizontal scroll below 760px):

`App` · `Verdict` · `CPU (P / E)` · `Last N min` (60-pt sparkline) · `GPU` · `ANE` · `Power` · `Energy` · `IPC` · `Memory` · `Disk` · `Wait` · `Idle Wakeups/s`

- **Coalition merging & expandable child process tree**: Helper processes in the same XNU resource coalition roll up into one parent row. Multi-binary apps display a `▸` toggle to expand child rows grouped by executable name (showing per-child P/E CPU, IPC, memory, disk, wait, and idle wakeups; low-activity children collapse into a single expandable summary row).
- **3-color row labels**:
  - **Blue (Visible App)**: Coalition contains a foreground app with a Dock icon (`lsappinfo` `type="Foreground"`).
  - **Gray (Background Process)**: Current-user menu-bar extras, agents, or CLI tools.
  - **Green (System Account)**: Every coalition owned by a system account (uid < 500 or nobody, e.g. `WindowServer`); other logged-in users are merged into one “Other users” row, and small unnamed groups get no row. Gray and green rows together form "User-Invisible" in Overview.
- **System-Wide Clamping Banner**: Whenever `thermal.clamp()` detects the P-cluster disabled and E-cluster pinned to its lowest DVFS floor under load for ≥ 60 s, a warning banner appears above the table and rationale tooltips adjust accordingly (see [thermal.md](thermal.md#system-wide-performance-clamping-detection-thermalclamp)).
- **Sorting & anti-jitter**: 8 sort modes (CPU, GPU, Power, Cumulative Energy, Memory, Wait, Idle Wakeups, P-core CPU) fetch the top 60 apps server-side per metric; the frontend applies EMA smoothing to prevent row jumping and displays the top 25 rows.

## App Descriptions (Hover Tooltip)

Hovering an app name shows its metadata from `appinfo.py` in priority order without guessing:
1. `.app` bundle localized name, category, copyright, and bundle ID (`mdls`).
2. Built-in descriptions for ~70 macOS daemons (`WindowServer`, `cfprefsd`, `mdworker_shared`, etc.).
3. `man` page `NAME` summary.
4. Executable directory category fallback.

## Data Sources

| Metric | Source | Privilege |
| --- | --- | --- |
| Per-process cycles, instructions, P-core cycles/instructions, energy, runnable time, page-fault wait | `proc_pid_rusage(RUSAGE_INFO_V6)` | Current user, no `sudo` |
| Per-process wakeups | `interrupt_wkups` (total) and subset `pkg_idle_wkups` (idle wakeups, verified identical to `top -stats idlew`). Estimated P-core wakeups in tooltip = `interrupt_wkups × P-core time share` | Current user, no `sudo` |
| Per-coalition idle wakeups, total wakeups, instructions/cycles (with P-core split), disk R/W bytes | `coalition_info_resource_usage`: `platform_idle_wakeups`, `interrupt_wakeups`, `cpu_instructions` / `cpu_cycles` / `cpu_pinstructions` / `cpu_pcycles`, `bytesread` / `byteswritten` (includes exited processes in the group) | No `sudo` (works for system accounts too) |
| Per-core CPU utilization | Mach `host_processor_info` | No `sudo` |
| Memory pressure, compressor, swap | `vm_stat`, `kern.memorystatus_vm_pressure_level` | No `sudo` |
| Foreground app list | `lsappinfo list` (`type="Foreground"`) | No `sudo` |
| Per-core PMU events (stalls, L1D/L2/TLB miss, mispredicts) | Private `kperf` + `kperfdata` | `root` |

Everything except PMU is sampled once per App interval (`--interval`, default 30 s, live-configurable in the UI).

## Key Columns Explained

| Column | Meaning | Calculation |
| --- | --- | --- |
| `IPC` | Instructions per cycle across P + E cores (hover for P/E split) | Per-process `rusage` counters for user apps; coalition counters for system-account rows |
| `Disk` | Disk R+W throughput in MB/s (hover for R/W split) | Coalition `bytesread` / `byteswritten` (includes short-lived exited helpers) |
| `Idle Wakeups/s` | Times per second the app wakes the SoC from idle (hover for total & estimated P-core wakeups) | Coalition `platform_idle_wakeups` (includes system services); waking an already busy core costs almost nothing, so idle wakeups best isolate standby drain |
| `Power` | Average power attributed to this app & helpers (W/mW and % of `PSTR`; hover for CPU/ANE/GPU split & model comparison) | Measured P-core, E-core, CPU SRAM, and GPU rails each have their strictly idle-filtered floor subtracted (`apppower.py`: per-rail idle filter → 7-day log p25 ≥ 10 idle min → 6 h in-memory p20 ≥ 24 idle 5 s points → chip `floorDefaults` → `0`; see [architecture.md](architecture.md#idle-floor-estimation-algorithm-apppowerpy)). Dynamic CPU+SRAM power is split proportionally by coalition `(cpu_model_w + ane_w)` (since ANE shares the P-core rail); dynamic GPU power is split by coalition `gpu_model_w` |
| `Energy` | Cumulative Wh / mWh since server launch | Integrated before truncating the app list (`power_total_w × dt / 3600`); resets on server restart |
| `Last N min` | 60-point CPU usage sparkline | Spans `60 × interval` (30 min at default 30 s); tracked across all rows in the snapshot |
| `ANE` | Coalition ANE model power (W/mW) | Coalition `ane_energy_nj` (chip model, reference only). Because ANE shares `PP0b` with P-cores on both M1 and M5, ANE's real power share is already included in the `Power` column |

Key caveats:
- **Grouped by coalition, not PID**: CLI commands launched inside a terminal belong to the terminal's coalition and show *"Merged into parent"* rather than double-counting power.
- **System-account rows**: Up to 8 top system coalitions (e.g., `WindowServer`) appear in green and are diagnosed via `classify.classify_group()` (idle `< 2%`, E-core bound via group CPU `≥ 70%` and P-cycle share `< 15%`, light load `< 40%` group CPU, compute-bound, low IPC, mixed — skipping page-fault wait, scheduling wait, and suspected memory-bound which require per-process stats).
- **Work billed to helper daemons**: GPU compositing or video encoding done by system services stays on those services because macOS 27 leaves GPU `billed_to_me` / `_to_others` at 0.
- **Unattributed & baseline power** (floors, unlisted daemons, kernel, display, DRAM, SSD) are accounted for in Overview's Power Breakdown rather than the App table.

## Verified System Facts (M5, macOS 27.2.1, SIP Enabled)

- `rusage` time fields are in Mach ticks (`× 125/3 ns`), not nanoseconds.
- `ri_runnable_time` includes on-CPU execution time: 30 spinning processes competing for 10 cores produced 17 s CPU time and 60 s runnable time; their difference is scheduling wait.
- `ri_pcycles / ri_cycles` cleanly separates P vs. E cores (1.00 at 4.35 GHz for default QoS vs. 0.00 at 1.66 GHz under `taskpolicy -b`).
- Logical CPUs 0–5 are E-cores and 6–9 are P-cores on M5 (0–3 E and 4–7 P on M1).
- ~30% of processes (root and system daemons) deny `proc_pid_rusage` without root, whereas `coalition_info_resource_usage` reads them rootlessly — summing all coalitions captures **~97%** of host CPU utilization (156.6% vs. 160.0%), leaving only the kernel and interrupts.
- Overview's visible vs. invisible split (`apppower.groups_summary`) aggregates coalition instructions ÷ cycles separately for P and E cores, displaying the top CPU coalition and its share of system CPU/GPU/ANE (masking GPU/ANE shares below 0.5% / 5 mW to avoid noise).
- Branch misprediction penalty measured via `bench/bench.c`: **~18 cycles (P) / ~14 cycles (E)** on M5 (**~14 cycles (P) / ~16 cycles (E)** on M1).
- Memory stall cost in cycles is nearly identical across P and E cores: chasing a 512 MB random ring costs ~388 cycles/load on M5 P-core (87 ns at 4.4 GHz) and ~340 cycles/load on E-core (210 ns at 1.6 GHz).
- `PL2_CACHE_MISS_LD` reads 0 on M5 E-cores (unimplemented on E-cluster) and displays as unavailable.
- Running `sudo python3 server.py` is discouraged because the web server exposes a "Re-measure" button that compiles/runs code in the user-writable `bench/` directory.

## Bottleneck Diagnosis Rules (`classify.py`)

Hover any verdict badge to read its exact rationale. Regular app rows are evaluated in order:
1. **`user_rules()`**:
   - **E-core bound**: Peak process ≥ 70% of one core while < 15% of time is on P-cores (QoS scheduling limit, unless system-wide clamping is active).
   - **Suspected memory-bound**: Busy app running appreciably on both clusters (`0.2 ≤ p_share ≤ 0.8`) where `ipc_p / ipc_e < 1.2` and `ipc_p < 1.0` — wider P-cores yield no IPC advantage, matching pointer-chasing stalls.
2. **Idle**: App CPU < 2%.
3. **Paging wait**: `pagewait_pct > 5%`, or elevated memory pressure (`≥ 2`) with `pageins_s > 50/s`.
4. **Scheduling wait**: `cpu > 20%` and `sched_wait > 30%` of runnable time.
5. **Light load**: Peak process < 40% and app total < 80%.
6. **Cluster-specific IPC classification**: Thresholds differ by cluster width (P-core high `≥ 3.0`, low `≤ 1.3`; E-core high `≥ 1.8`, low `≤ 0.9`) → **Compute-bound** / **Mixed** / **Low IPC** (*pending PMU confirmation*).

System-account rows use `classify_group()` with group-level CPU thresholds (`< 2%` idle, `≥ 70%` & P-cycle share `< 15%` E-core bound, `< 40%` light load, then IPC). When `thermal.clamp()` is active, *E-core bound* and *Scheduling wait* explanations automatically note that the slowdown is system-wide clamping.

## Comparison with Other Tools

- **`powermetrics`** (built-in, requires `sudo`): Cluster frequencies, residency, model power, per-process energy.
- **`xctrace` / Instruments**: Thread-level PMU sampling (`CPU Counters`), best for deep profiling of one app.
- **[`macmon`](https://github.com/vladkens/macmon)**: Rootless CPU/GPU/ANE model power and temps via IOReport / hidden CLPC channels.
- **[`asitop`](https://tlkh.github.io/asitop/)**: Wraps `powermetrics` (requires `sudo`).
- **[`Stats`](https://github.com/exelban/stats), [`btop`](https://github.com/aristocratos/btop)**: General menu-bar / TUI monitors without PMU or board-level rail decomposition.
- **ibireme's `kpc_demo`**: Reference implementation for `kperf`/`kperfdata` call ordering used in `pmu_helper.c`.
