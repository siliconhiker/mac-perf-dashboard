[简体中文](../porting.md) | **English**

# Porting to a New Apple Silicon Chip

Back to [README](../../README.en.md).

At startup, the dashboard reads your SoC's platform identifier (e.g., `t8142` for M5, `t8103` for M1) and looks for a matching profile under `chips/` whose `platforms` array contains it. Directory names follow chip names (`chips/m1`, `chips/m5`, or `chips/m5-pro`); only `platforms` is used for matching. There are zero chip-name branches in the code — supporting a new chip requires only adding a profile directory.

## Three Support States

| State | Condition | Dashboard Behavior |
| --- | --- | --- |
| **Verified** | Matching SoC profile exists and `hw.model` is listed in `verifiedModels` | Full decomposition, display curve, and chip-specific profiling |
| **Unverified Model** | Matching SoC profile exists, but `hw.model` is not in `verifiedModels` | Displays decomposition with a warning banner; suppresses the other model's display calibration curve |
| **Unsupported** | No matching profile | Overview, Apps, thermal pressure, and frequencies work normally; power shows system total, main rail, and raw sum of all sensed rails without block attribution; profiling shows machine-measurable charts only |

Why verify per model: the same SoC in different enclosures wires different board sensors (e.g., backlight sensor `PBLR` works on M5 MacBook Pro 14 but reads 0 on M5 MacBook Air).

## Porting Steps

1. **Run the automated rail probe** on battery, with peripherals unplugged and other apps closed:

   ```bash
   python3 tools/chip_probe.py
   ```

   Takes ~3 minutes. It isolates one workload at a time (1 P-core, all P-cores, background E-cores, memory copy, direct disk write/read), logs all SMC `P*`/`V*`/`I*` keys at 1 Hz, prints per-phase deltas above idle, and writes a draft `chips/<chip>/profile.json` (never overwrites an existing profile; raw log saved to `run/chip_probe.json`). Pass `--no-disk` to skip the ~18 GB disk phases.

2. **Supply your own GPU workload**: there is no universal built-in GPU burner, so pass any Metal/graphics command via:

   ```bash
   python3 tools/chip_probe.py --gpu-cmd "your_gpu_command"
   ```

3. **Audit the draft profile** against the printed delta table:
   - **P-core rail**: rises strictly under P-core loads, flat under E-core loads (and vice versa for E-core rail).
   - **DRAM rails**: rise during memory copy, stay flat during register-only compute; double-check with a sustained memory bandwidth test.
   - **Cache SRAM rail**: weakest inference — if uncertain, remove it from `blocks` so it safely stays in `rails_other`.
   - **SSD rail**: some models omit SSD current sensing (e.g., M5 Air); omit the block so SSD stays in Main Rail Rest.

4. **Verify system total key**: defaults to `PSTR`. Validate on battery over 10–20 minutes against the fuel-gauge coulomb counter (`AppleRawCurrentCapacity` × voltage from `ioreg -rn AppleSmartBattery`); see [power.md](power.md#the-045-w-display-off-residual-calibrating-pstr-vs-coulomb-counter).

5. **Calibrate the display curve** on battery with peripherals unplugged:

   ```bash
   python3 power_calib.py
   ```

   Saves to `run/power_calib.json` (local to this machine). Copy `points` into `screen.<model>` to share it with owners of the same model.

6. **Add your model to `verifiedModels`** (`sysctl -n hw.model`) and restart `server.py`.

To preview another chip's UI layout without switching hardware, use environment overrides: `DASH_PLATFORM=m1 DASH_MODEL=MacBookAir10,1 python3 server.py --port 8766` (accepts platform name `t8103` or directory name `m1`; only affects profile selection, while live readings remain local).

## Profile Directory Layout & Schema

```text
chips/m5/
  profile.json     Chip profile & rail mapping
  perf.html        Optional Section 4.1 / 4.2 architecture & benchmark UI (falls back to static/perf-generic.html)
  bench/*.json     Optional reference benchmark results (overridden automatically when user runs Re-measure -> run/bench/)
```

`profile.json` fields:

| Field | Meaning | Fallback When Omitted |
| --- | --- | --- |
| `platforms` | SoC platform names used for matching | Required |
| `verifiedModels` | Verified `hw.model` strings | Treated as "Unverified Model" |
| `keys.total` | Priority list of system-total SMC keys | `PSTR`, then `PPBR` |
| `keys.main`, `keys.acInput`, `keys.battery` | Main rail, adapter input, battery discharge keys | `PMVC`, `PDTR`, `PPBR` |
| `acDetect.batteryBelowWatts` | Fallback AC detection when battery discharge falls below threshold | Uses adapter input only |
| `blocks` | Rail-to-component mapping (`cpu_p`, `cpu_e`, `sram`, `gpu`, `ssd` single key; `dram` multi-key) | Block omitted; rail remains in `rails_other` |
| `blocks[].note`, `notes.*` | Explanatory copy for the breakdown table | Generic sentence |
| `screen.<model>.points` | Calibrated display curve `[brightness, watts]` | Hides display expected comparison |
| `acInputLoss` | AC input & charging conversion loss estimate: 0 below `freeBelowWatts`, then `perWatt × (max(PSTR, PDTR) − freeBelowWatts)` (M5: `0.07`, M1: `0.08`); uses logged `ac_in` (`PDTR`) to estimate charger heat loss into External while charging | Omits AC / Charging Loss block |
| `usbBoostLossWatts` | Estimated boost-converter loss when powering USB-C peripherals | Omits USB-C Boost Loss block |
| `restBaseWatts` | Load-independent static portion of Main Rail Rest | Not split in notes |
| `totalUncertaintyWatts` | System-total sensor uncertainty (W) | Omitted |
| `batteryRatedWh` | Rated battery Wh, paired with `DesignCapacity` (mAh) for nominal voltage | Uses live battery voltage (overstates Wh near 100%) |
| `floorDefaults` | Initial display-on idle rail floors (`cpu_p`, `cpu_e`, `sram`, `gpu`, `rest`, `dram`) used at cold start or under sustained load until enough strictly idle samples accumulate (≥ 10 idle log minutes or ≥ 24 idle 5 s points) | Falls back to `0` until idle samples accrue |
| `peaks.ipcP`, `peaks.ipcE`, `peaks.aneModelW` | Denominators for hover IPC peak-% and ANE power-% bar | Omits those percentages; ANE bar blank |
| `branchPenalty` | Cycles lost per branch misprediction (`P`/`E`) for Top-Down | Bad-speculation share not separated |
| `ui.coreNames`, `ui.ipcWidth`, `ui.memBandwidthGBs` | Core codenames, peak issue width, advertised memory bandwidth | Text omitted |
| `ui.tree`, `ui.notes` | Tree subtitles and structured breakdown explanations | Omitted |

Only fill estimated fields (`acInputLoss`, `usbBoostLossWatts`, `restBaseWatts`) after measuring them on that chip — never copy estimates across generations.

Template placeholders supported in note strings:
- `{{rest|2}}` (fixed decimals), `{{io|r}}` (adaptive rate formatting), `{{keys:dram}}` (formatted SMC keys), `[[A||B]]` (conditional block rendered when all placeholders in `A` are non-null/non-zero).

See [`chips/m5/profile.json`](../../chips/m5/profile.json) and [`chips/m1/profile.json`](../../chips/m1/profile.json) for complete examples.

## Auto-Probed Chip-Specific Signals

These signals are probed automatically without profile configuration:
- **CLPC hidden energy channels** (comparison only): per-chip/per-OS IDs; `power_helper.c` currently supports **M1 and M5 on macOS 27**.
- **On-die per-domain model (`PMP / Energy Counters`)**: live rootless on M1; absent on M5.
- **DRAM R/W bandwidth**: tries `PMP / DRAM Bandwidth` (exact byte counters on M1) → `PMP / DCS BW` (M5) → `PMP / Bandwidth`.
- **DVFS frequency tables**: units are kHz on M5 and Hz on M1, auto-detected by magnitude.
