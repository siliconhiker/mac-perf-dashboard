[简体中文](../powerbench.md) | **English**

# Standardized Power Benchmark Suite (`powerbench`)

Runs identical workloads under identical controlled conditions across Apple Silicon Macs (M1, M5, etc.) to produce directly comparable system and per-rail power data without `root`. Back to [README](../../README.en.md).

## Running `powerbench`

```bash
python3 tools/powerbench/powerbench.py --list                        # List available modes
python3 tools/powerbench/powerbench.py fullload --brightness 0.5     # Run a full benchmark mode
python3 tools/powerbench/powerbench.py model --quick --allow-ac      # Dry run: no cooldown, 4 s phases
```

On first run, workloads and the Core ML model compile automatically into `run/powerbench/bin` (git-ignored). Each run outputs two files under `run/powerbench/`: `<timestamp>_<chip>_<mode>.csv` (1 Hz raw telemetry; see [data/README.en.md](../../data/README.en.md)) and `<timestamp>_<chip>_<mode>.md` (structured summary).

## Controlled Test Conditions

The harness enforces and logs all conditions in the summary report:

- **Battery power**: refuses to start on AC unless `--allow-ac` is passed.
- **Display stays awake**: invokes `caffeinate -u -d -i` so battery display-sleep (~2 W drop) cannot corrupt mid-run measurements; restored on exit.
- **Locked brightness**: `--brightness 0–1` sets and later restores display brightness (manually disable macOS Auto-Brightness beforehand).
- **Cold start**: waits at least `--cool-min` (default 15 min) AND until thermal pressure is `Nominal` with P-core die `< --cool-temp` (default 50 °C) continuously for 60 s (caps extra wait at 10 min and notes timeouts). `membw` skips cold-start wait.
- **Idle bookends & inter-phase cooling**: every load phase is bracketed by idle windows to reveal drift or background interference; `model`, `pcores`, and `perfw` also cool below `--gap-temp` (default 60 °C) between phases.
- **Two passes by default** (`--repeat 2`): summary reports pass-to-pass delta to quantify repeatability.
- **Battery floor**: stops cleanly before the next phase if charge drops below `--min-battery` (default 30%), writes partial summary, and exits with code `3`.
- **Stale-process check**: refuses to start if another load binary or `powerbench` instance is running; always terminates its own children on exit.

## Workloads

Identical source and compiler flags across generations; Core ML model weights use a fixed RNG seed and deterministic input tensor:

| Binary | Behavior | Reported Work (CSV Column) |
| --- | --- | --- |
| `load_cpu.c` | $N$ threads running FP dependency chains entirely in registers. `bg` sets background QoS (runs low-freq on E-cores only) | `work_cpu`: blocks/s (1 block = 1M iterations, summed across threads) |
| `load_mem.c` | $N$ threads cycling `memcpy` + pointer-input compiler barrier over 20 ms duty periods | `work_mem`: MB/s copied |
| `load_coreml.swift` | Identical 12-layer 128-ch 192×192 ConvNet restricted to GPU or ANE; logs exact layer placement on launch | `work_ml`: inferences/s |

"All cores" adapts to local core count (10 on M5 = 4P+6E; 8 on M1 = 4P+4E). Both have 4 P-cores, so 1-P and 4-P steps compare directly.

## Benchmark Modes

| Mode | Phases | Question Answered |
| --- | --- | --- |
| `fullload` | Idle 30 s → All-CPU 90 s → Idle 30 s → GPU 90 s → Idle 30 s → CPU+GPU 180 s → Recovery 60 s | Peak vs. sustained wattage, throttle onset, CPU vs. GPU throttling priority |
| `model` | Idle, 1P, all-P, all-CPU, 4T memcopy, GPU, ANE, CPU+GPU (60 s each) | Quantifies CLPC model vs. measured SMC rail ratios ([todo.md](todo.md) item 1) |
| `pcores` | 1..N P-core threads, then 1..N background-QoS threads (60 s each) | Tests whether model/rail ratio varies with V/I (VRM input vs. output hypothesis) |
| `coldhot` | Cold all-P 60 s → CPU+GPU heat soak 300 s → Hot all-P 60 s | Tests whether CLPC leakage assumes worst-case temperature (compared at matched P-cluster freq) |
| `membw` | 1T & 4T copy at 0/25/50/75/100% duty cycle (20 s each) | Maps 3-rail DRAM power, controller bandwidth, and CLPC DRAM model |
| `gpushare` | GPU alone, all-CPU+GPU, leave-2-cores+GPU, bg-QoS-CPU+GPU (60 s each) | Separates GPU starvation from power/thermal budgeting during combined CPU+GPU load |
| `perfw` | Fixed total work on 1 core, all cores, GPU, and ANE | Wall time and total Joules per fixed job (performance per watt) |

## Summary Report Contents

- Conditions (date, chip/model, macOS version, core counts, AC/battery, start/end battery, brightness; add desk placement, ambient temp, and background load manually).
- Per-phase averages (discarding the first 5 s of each phase): total avg/peak, main rail, off-main, P/E/cache/GPU/DRAM rails, frequencies, temperatures.
- **Automatic validity checks**: flags a phase invalid if workload missed its target hardware (CPU requires P-cluster busy > 0.9; all-cores also requires E busy > 0.9; GPU requires GPU busy > 0.9; ANE requires model ANE > 0.3 W & GPU busy < 0.3; background QoS requires E busy > 0.5 & P busy < 0.3).
- Phase-level `model ÷ rail` ratios (computed from phase means rather than second-by-second, because SMC power is instantaneous while model counters integrate over 1 s).
- Mode-specific tables (P-core current for `pcores`, bandwidth ladder for `membw`, Joules for `perfw`, matched-freq comparison for `coldhot`), 15 s full-load windows, thermal-level transitions, and pass-to-pass diffs.

To publish a run, verify the CSV contains only sensor columns and phase labels, then copy both files to `data/m5/` or `data/m1/` as `<date>_<short-name>.*`.

## Running on M1 (Quick Checklist)

1. Pull latest `main` and confirm `python3 server.py` shows full power decomposition. Only Xcode Command Line Tools (`clang`, `swiftc`) are required — `powerbench` uses `xcrun coremlcompiler` if Xcode is installed and falls back automatically to `MLModel.compileModel(at:)`.
2. Disable Auto-Brightness, unplug AC and docks, close idle apps.
3. Dry run `python3 tools/powerbench/powerbench.py model --quick`: verify `m_*` (CLPC), `pmp_*` (PMP), and `layers=gpu=…`/`ane=…` all populate cleanly.
4. Run formal modes with `--brightness 0.5`: `fullload` (~45 min), `model` (~1 h), `pcores` (~50 min), `coldhot` (~45 min), `membw` (~10 min), `perfw` (~20 min).
5. Check the validation column and pass-to-pass diffs, add room/setup notes, and copy to `data/m1/`.

## Known Limitations

- If CLPC channels do not match the OS/chip, `m_*` stays empty (no model comparison table).
- `PMP / Energy Counters` (`pmp_*`) exist only on chips that expose that subgroup (present on M1, absent on M5).
- Backlight and USB-C tests require manual plug/unplug and live in [power.md](power.md).
- `PSTR` lags individual rails by ~1 s (understating the first 1–2 s of a burst and catching up the next second), which is why phase means drop the first 5 s; inspect `PMVC` and `Pb0f` alongside `PSTR` for instantaneous peaks.
- End-to-end verified runs so far: M5 (`fullload`, `perfw`, `membw` 2 passes, cooldown/brightness control) and M1 (`fullload`, `membw`, `model --quick`, cooldown/brightness control). `model`, `pcores`, and `coldhot` have been path-verified via `--quick`.
