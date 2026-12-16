[简体中文](README.md) | **English**

# Mac Perf Dashboard

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![LINUX DO](https://img.shields.io/badge/LINUX-DO-FFB003.svg?logo=data:image/svg%2bxml;base64,DQo8c3ZnIHhtbG5zPSJodHRwOi8vd3d3LnczLm9yZy8yMDAwL3N2ZyIgd2lkdGg9IjEwMCIgaGVpZ2h0PSIxMDAiPjxwYXRoIGQ9Ik00Ni44Mi0uMDU1aDYuMjVxMjMuOTY5IDIuMDYyIDM4IDIxLjQyNmM1LjI1OCA3LjY3NiA4LjIxNSAxNi4xNTYgOC44NzUgMjUuNDV2Ni4yNXEtMi4wNjQgMjMuOTY4LTIxLjQzIDM4LTExLjUxMiA3Ljg4NS0yNS40NDUgOC44NzRoLTYuMjVxLTIzLjk3LTIuMDY0LTM4LjAwNC0yMS40M1EuOTcxIDY3LjA1Ni0uMDU0IDUzLjE4di02LjQ3M0MxLjM2MiAzMC43ODEgOC41MDMgMTguMTQ4IDIxLjM3IDguODE3IDI5LjA0NyAzLjU2MiAzNy41MjcuNjA0IDQ2LjgyMS0uMDU2IiBzdHlsZT0ic3Ryb2tlOm5vbmU7ZmlsbC1ydWxlOmV2ZW5vZGQ7ZmlsbDojZWNlY2VjO2ZpbGwtb3BhY2l0eToxIi8+PHBhdGggZD0iTTQ3LjI2NiAyLjk1N3EyMi41My0uNjUgMzcuNzc3IDE1LjczOGE0OS43IDQ5LjcgMCAwIDEgNi44NjcgMTAuMTU3cS00MS45NjQuMjIyLTgzLjkzIDAgOS43NS0xOC42MTYgMzAuMDI0LTI0LjM4N2E2MSA2MSAwIDAgMSA5LjI2Mi0xLjUwOCIgc3R5bGU9InN0cm9rZTpub25lO2ZpbGwtcnVsZTpldmVub2RkO2ZpbGw6IzE5MTkxOTtmaWxsLW9wYWNpdHk6MSIvPjxwYXRoIGQ9Ik03Ljk4IDcwLjkyNmMyNy45NzctLjAzNSA1NS45NTQgMCA4My45My4xMTNRODMuNDI2IDg3LjQ3MyA2Ni4xMyA5NC4wODZxLTE4LjgxIDYuNTQ0LTM2LjgzMi0xLjg5OC0xNC4yMDMtNy4wOS0yMS4zMTctMjEuMjYyIiBzdHlsZT0ic3Ryb2tlOm5vbmU7ZmlsbC1ydWxlOmV2ZW5vZGQ7ZmlsbDojZjlhZjAwO2ZpbGwtb3BhY2l0eToxIi8+PC9zdmc+)](https://linux.do)
![Apple Silicon](https://img.shields.io/badge/Apple_Silicon-M1%20%7C%20M5%20%7C%20Generic-000000?logo=apple)
![No sudo](https://img.shields.io/badge/Core_Monitoring-No_sudo-2ea44f)
![Python stdlib](https://img.shields.io/badge/Backend-Python_stdlib-3776AB)

A rootless local hardware power-decomposition and microarchitecture profiler for Apple Silicon Macs. Instead of relying on chip energy models that drift or freeze, it reads actual board-level SMC power rails to attribute every watt to hardware blocks and individual apps while automatically diagnosing execution bottlenecks.

![Dashboard screenshot](docs/screenshot.en.png)

The page comes in English and Chinese: it follows your browser language, and the button in the top right switches and remembers the choice.

## Why This Dashboard

- **Board-level SMC power-rail decomposition — completely rootless (`no sudo`)**: Reads real hardware power rails (P-cores, E-cores, CPU SRAM, GPU, 3-rail DRAM, M1 SSD NAND, USB-C power out, and calibrated display) instead of frozen or inflated SoC energy models; every wattage is explicitly badged by provenance (*Measured / Delta / Inferred / Estimated*).
- **True per-App power attribution (CPU + GPU + ANE) & drag-to-attribute spikes**: Subtracts strictly idle-filtered per-rail floors from measured rails, then distributes dynamic power via rootless XNU resource coalitions (covering visible apps, background tasks, system daemons, and ANE sharing the P-core rail). Automatically flags power steps or lets you drag-select any window (≥ 60 s) on the chart to see which rail and which app's CPU/GPU caused the jump.
- **Microarchitecture-aware bottleneck diagnosis & built-in benchmarks**: Reads per-process/coalition P/E hardware `instructions` / `cycles`, scheduling wait, page-fault wait, and idle wakeups without `sudo` to automatically diagnose workloads (*E-core bound, suspected memory-bound, compute-bound, low IPC, paging wait, CPU contention, system-wide clamping*). Optional `sudo ./pmu_helper` unlocks full-system Top-Down & MPKI, paired with built-in ARM64 assembly microarchitecture and memory benchmarks.
- **30-day minute-level local energy ledger**: Lightweight (~1% of one core, ~50 MB RAM, 100% offline on `127.0.0.1`), appending one JSONL line per minute (daily gzip rotation, 30-day retention) to power 15m / 1h / 6h / 24h / 7d charts, awake-time Wh totals, and Floor / Load / External splits seamlessly across restarts.
- **Zero dependencies & automated chip porting**: Pure Python standard library backend + two auto-compiled C helpers + zero-CDN frontend; verified profiles for **M1 & M5**, an automated `tools/chip_probe.py` porting probe, and the `tools/powerbench` cross-generation benchmark suite.

## Quick Start

Requirements: Apple Silicon Mac, Xcode Command Line Tools (`xcode-select --install` for `clang`), and Python 3 (zero third-party packages).

```bash
git clone https://github.com/siliconhiker/mac-perf-dashboard.git
cd mac-perf-dashboard
python3 server.py
```

Open <http://127.0.0.1:8765> in your browser (`thermal_helper.c` and `power_helper.c` compile automatically on first launch).

Optional extras:

| Use Case | Command | Notes |
| --- | --- | --- |
| Custom port & sampling cadence | `python3 server.py --port 8765 --interval 30 --thermal-interval 5` | App interval can also be switched live in the UI (`5/10/15/30/60 s`, persisted to `run/settings.json`) |
| Full-system Top-Down (only `sudo` feature) | `clang -O2 -o pmu_helper pmu_helper.c && sudo ./pmu_helper run/pmu.json 2` | Unlocks Module 4.3 hardware PMU stalls & MPKI; run `./pmu_helper --check` rootless first to verify events |
| Local display brightness calibration | `python3 power_calib.py` | Run on battery with peripherals unplugged (~4 min; sweeps 11 brightness levels to `run/power_calib.json`) |

## Dashboard at a Glance

All four modules fold independently (persisted in `localStorage`). See [Architecture, UI & Data Pipeline](docs/en/architecture.md) for full details:

1. **Overview**: Per-core + frequency-scaled GPU + ANE bar chart, visible vs. background/system CPU & P/E IPC split; memory pressure/breakdown, DRAM controller R/W bandwidth, disk & network I/O; system power, battery/runtime, thermal pressure, temperatures, and battery health; Floor / Load / External power & Wh breakdown.
2. **System Power, Thermal & Throttling**: Proportional nested power decomposition tree, stacked timeline chart, auto & drag-select spike attribution; thermal pressure band, P/E cluster frequency & multi-point temperature curves, and system-wide performance clamping detection.
3. **Per-App Usage**: Coalition-merged, tree-expandable 13-column responsive table (fits 1280px with no horizontal scroll; hover the verdict badge for full rationale) with 3-color coding (blue visible / gray background / green system), 60-point CPU sparklines, and 8 sort modes.
4. **Performance Profiling**: 4.1 System & core microarchitecture diagrams with measured throughput/ROB windows; 4.2 one-click memory latency, frequency-scaling, bandwidth, and MLP benchmarks; 4.3 system-wide hardware PMU Top-Down & MPKI.

## Chip Support

The dashboard auto-detects your SoC platform at startup and loads the matching profile under `chips/`:

| Chip | Status | Notes |
| --- | --- | --- |
| **Apple M5** | Verified | MacBook Air 13 (`Mac17,3`) — full rail mapping, display curve, and microarch/memory reference data |
| **Apple M1** | Verified | MacBook Air 2020 (`MacBookAir10,1`) — includes dedicated SSD NAND rail, PMP per-domain counters, and full reference data |
| **Other Apple Silicon** | Generic fallback | Overview, Apps, thermal pressure, and frequencies work out of the box; power shows total/main/rail-sum. Run `python3 tools/chip_probe.py` (~3 min) to draft a profile (see [Porting Guide](docs/en/porting.md)) |

The chip boards on [siliconhiker.com](https://siliconhiker.com) (Apple M5 and Apple M1) carry a static copy of the Performance Profiling section, taken from `chips/<chip>/perf.html` and `chips/<chip>/bench/*.json`. After changing either (editing the text or re-measuring the reference results), run `python3 scripts/chip_perf.py /path/to/mac-perf-dashboard` in the website repo, then build and publish, or the website won't change (see `docs/boards.md` in the website repo).

## M1 vs M5 Measured Power & Throttling

Both fanless MacBook Airs were benchmarked with identical workloads (`tools/powerbench`) using rootless SMC power rails:

![M1 vs M5 measured power and throttling comparison](docs/m1-vs-m5.png)

- **Matched idle, much higher M5 burst power**: At 50% display brightness, idle system power is virtually identical (M1 4.3 W vs M5 4.4 W once wireless rail placement is aligned), while 90 s full-CPU averages 10.7 W (M1) vs 22.7 W (M5), and combined CPU+GPU peaks at 25.9 W (M1) vs ~34 W (M5).
- **Contrasting fanless throttling strategies**: Under simultaneous CPU+GPU load, M1 hits a 98 °C P-core die wall at 38 s and throttles only the P-cluster down to 0.79 GHz while keeping thermal pressure Nominal and GPU pinned at 1.28 GHz; M5 pulls GPU power back first for 90 s, then shifts throttling heavily onto CPU once skin temperature crosses 45 °C (Heavy) at 95 s.
- **Consistent DRAM energy per GB/s across generations**: Both M1 (LPDDR4X) and M5 (LPDDR5X) 3-rail DRAM measurements scale at **43–45 mW/(GB/s)** (~2.5 W at 60 GB/s on M1, ~5 W at peak on M5).

See [M1 vs M5 Measured Comparison](docs/en/m1-vs-m5.md) for the full 16-row comparison table, alignment notes, and raw data links.

## Documentation Index

| Category | Documents |
| --- | --- |
| **Usage & Architecture** | [Architecture, UI & Data Pipeline](docs/en/architecture.md) · [App Table & Bottleneck Rules](docs/en/apps.md) · [Porting to a New Chip](docs/en/porting.md) |
| **Power & Thermal Deep Dives** | [System Power Decomposition](docs/en/power.md) · [Thermal, Throttling & GPU Utilization](docs/en/thermal.md) |
| **Benchmarks & Cross-Gen Data** | [M1 vs M5 Measured Comparison](docs/en/m1-vs-m5.md) · [Core Microarchitecture & Studies](docs/en/microarch.md) · [Memory Latency & Bandwidth Benchmarks](docs/en/memory-bench.md) · [Power Benchmark Suite (powerbench)](docs/en/powerbench.md) |
| **Raw Data & Roadmap** | [Raw Per-Second Data Guide](data/README.en.md) · [Open Experiments (TODO)](docs/en/todo.md) |

## License

[MIT](LICENSE)
