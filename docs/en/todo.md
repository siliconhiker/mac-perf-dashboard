[简体中文](../todo.md) | **English**

# Open Experiments (TODO)

Planned measurements and investigations. Once completed, findings move into their respective docs and are removed here. Back to [README](../../README.en.md).

## Why Do Chip Energy Models Diverge from Measured SMC Rails?

On M5 under full load, CLPC's CPU model reads ~7–20% higher than the three measured CPU rails (`PP0b + PPbb + PP7b`), and GPU reads ~35–48% higher than `PP1b` — to the point where CLPC's package total (22.2 W) exceeds the entire `PMVC` main rail (21.9 W) even though `PMVC` also powers SSD, wireless, and VRM losses (see [power.md](power.md#clpc-hidden-energy-channels-comparison-only)). Conversely, initial M1 `fullload` measurements ([`data/m1/20261214_cpu-gpu-fullload.md`](../../data/m1/20261214_cpu-gpu-fullload.md)) show M1's CPU CLPC model reading *lower* than measured rails (0.62–0.76×) while GPU is slightly higher (1.10–1.11×).

Three hypotheses to test systematically using [powerbench](powerbench.md):
1. **VRM input-side accounting (`pcores`)**: Sweep frequency/voltage levels to see whether `model ÷ rail` tracks buck-converter efficiency across light vs. heavy currents.
2. **Worst-case temperature leakage (`coldhot`)**: Compare identical loads at matched P-cluster frequency cold vs. hot — if the model assumes worst-case die temperature for static leakage, the cold ratio should be higher and converge once hot.
3. **Full M1 vs. M5 cross-gen sweeps (`model`, `pcores`, `coldhot`)**: Both M1 and M5 are now verified on `main`; run the complete standardized ladders on both machines to explain why M1 and M5 deviate in opposite directions on CPU.

## Direct M5 Idle Measurement at 50% Brightness

In [m1-vs-m5.md](m1-vs-m5.md), M5's 50%-brightness idle total (4.4 W) is currently a composite: 1.85 W main rail from quietest battery minutes in the daily log (logged at 46% brightness) plus 2.58 W off-main from the 50% point of the calibrated display curve. Replace this with a direct 10-minute idle measurement on battery at locked 50% brightness (taking the middle 5-minute mean of `PSTR`, `PMVC`, and off-main with Wi-Fi & Bluetooth enabled).

Missing piece: add a dedicated `idle` mode to `tools/powerbench/powerbench.py` (or lock brightness temporarily via `./power_helper --brightness 0.5`), then update [m1-vs-m5.md](m1-vs-m5.md), `docs/m1-vs-m5.png`, and `data/m5/`.

## Which Rail Powers Built-In Speakers?

Speaker amplifiers and audio codecs have no dedicated power-rail sensor, so jump attribution currently flags a generic rail rise plus `coreaudiod` CPU usage without identifying speaker playback.

Test plan: hold power source and brightness constant, unplug peripherals, and play the same audio track across 3 two-minute phases (muted, mid volume, max volume, separated by 1 min idle) while logging all SMC rails, then repeat with wired/Bluetooth headphones to separate amplifier draw from decoding/wireless. Once mapped, document in [power.md](power.md) and log audio output device/state/volume in `dailylog.py` for jump attribution.

## Root Collector (Not Planned for Now)

Decision (2026-12-14): keep core monitoring completely rootless.

- **Already achieved rootlessly**: XNU `coalition_info_resource_usage` provides CPU/P-core time, instructions/cycles (with P-core split), idle and total wakeups, disk R/W bytes, memory, GPU time, and model energy across all accounts including system services and exited processes (~97% of host CPU). Already integrated into system-account App rows (with `classify_group()` verdicts), Overview visible/invisible P/E IPC splits, and minute-level `app_wake` logs.
- **Rootless option rejected for overhead**: `/usr/bin/top` is setuid root and exposes per-process idle wakeups/IPC in delta mode (`-c d`), but costs ~0.7 s CPU per invocation (~2.4% of a core at 30 s intervals), exceeding our lightweight budget.
- **Capabilities that still require `root`**: per-process (rather than per-coalition) disk I/O, scheduling wait, and page-fault wait for system-account processes; `kernel_task` breakdown; hardware PMU Top-Down counters (Module 4.3 — kept as an opt-in temporary `sudo ./pmu_helper` tool because periodic PMU polling wakes idle cores and conflicts with Instruments CPU Counters).
- **Safe architecture if ever added**: never run `sudo python3 server.py` (would run a web server as root with a Re-measure endpoint compiling user-writable `bench/` code). Instead, isolate a tiny read-only root daemon in a root-owned directory launched via `launchd` that exports snapshots one-way while the web server stays unprivileged (~2 ms to read ~1,000 processes as root).
