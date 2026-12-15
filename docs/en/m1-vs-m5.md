[简体中文](../m1-vs-m5.md) | **English**

# M1 vs M5 Measured Power & Throttling Comparison

Both machines are fanless MacBook Airs — MacBook Air 2020 (`MacBookAir10,1`, Apple M1) and MacBook Air 13 (`Mac17,3`, Apple M5). All figures come directly from board-level SMC power sensors (not self-reported chip energy models), collected completely rootless. Back to [README](../../README.en.md).

![M1 vs M5 measured power and throttling comparison](../m1-vs-m5.png)

## Full Measured Comparison Table

| Metric | Apple M1 (MacBook Air 2020) | Apple M5 (MacBook Air 13) |
|---|---|---|
| **System: Idle / Full CPU / Full GPU (W)** | **4.3 / 10.7 / 16.2** (battery, cold start, 50% brightness; 30 s idle, 90 s each for CPU & GPU) | **4.4 / 22.7 / 17.2** (idle aligned to 50% brightness, see next row; CPU & GPU: battery, cold start, 90 s avg each) |
| **Idle Breakdown (50% brightness): Main Rail + Off-Main = Total (W)** | **1.18 + 3.11 = 4.3** (measured at 50%). Off-main includes ~0.60 W Wi-Fi/BT idle; display alone is ~2.5 W | **1.85 + 2.58 = 4.4**. Main rail from dashboard minute logs (battery, screen on, median of quietest 25% = 9 min; Wi-Fi/BT sit on main rail at ≤ 0.2 W each); off-main from 50% point of the calibrated display curve (logged minutes were at 46%, just below the 40%–50% step, giving 1.78 W off-main / 3.7 W total; the 5.2 W pre-test 30 s window had background activity) |
| **Idle Split: Non-Display vs. Display (wireless aligned to non-display, 50%)** | Main rail (SoC, DRAM, SSD, conversion) + wireless ≈ **1.8 W**, Display ≈ **2.5 W** | Main rail (already includes wireless) **1.85 W**, Display **2.58 W** — virtually tied. M5's main rail looks ~0.7 W higher only because M1's wireless chip sits off the main rail |
| **System: Simultaneous CPU + GPU Full Load** | Peak **25.9 W** (at 35 s, pre-throttle), first 90 s avg **23.0 W**, **19.7 W** at 3 min (still easing down) | Peak **~34 W** (for 2–3 s), first 90 s **24–26 W**, **16 W** at 3 min (still declining) |
| **1 P-core / 4 P-cores Full Load (P-core rail)** | **3.1 / 6.2 W** | **3.8 / 9.8 W** |
| **GPU Full Load (GPU rail)** | Core ML (same model): steady **7.6 W** for all 90 s (1.28 GHz unthrottled, 15.8 inf/s); Metal compute **6.06 W** | Core ML: starts **~14 W**, drops to **~9.5 W** within 1 min (thermal pressure still Nominal), 90 s avg **10.0 W** (37.3 inf/s) |
| **Display (Off-Main), 0% / 100% Brightness** | **1.40 / 5.98 W** (includes ~0.60 W wireless idle; two-pass diff 0.01 / 0.18 W; step at 40%–50%) | **0.88 / 4.74 W** (~1.1 W step between 40% and 50%) |
| **Wi-Fi + Bluetooth Idle** | **~0.60 W**, off main rail (Broadcom BCM4378; turning both off saves 0.60 W) | **≤ ~0.2 W each**, on main rail (Apple N1) |
| **DRAM (3 Rails)** | Idle **~0.03 W**, controlled bandwidth sweep **43–45 mW/(GB/s)** (**2.45–2.58 W** at 60 GB/s peak) | **~0.2 W + 44 mW/(GB/s)** (**~5 W** at peak bandwidth) |
| **SSD Sustained R/W** | NAND rail `PR6b` **1.0–1.1 W**; controller & conversion add **~1.8 W** in Main Rest | No SSD current sensor; direct read/write adds **3.2–3.9 W** to Main Rest (including DRAM & conversion) |
| **Fanless Throttling Behavior** | Single-component 90 s loads never throttle. Under CPU+GPU, P-core die hits a **98 °C wall at 38 s** (thermal pressure stays Nominal all 3 min; skin peaks at 41.6 °C), then **only P-cluster throttles** down to 0.79 GHz (~25%) by 3 min while GPU (1.28 GHz) and E-cluster (2.06 GHz) stay near peak | CPU-only throttles P-cluster to ~40% after ~4 min. Under CPU+GPU, GPU is pulled back first during the initial 90 s; once skin crosses 45 °C into **Heavy** at 95 s, throttling shifts heavily onto CPU while GPU recovers |
| **Lid-Closed Sleep** | **~0.05–0.07 W** (overnight 13.8 h -2%, 10.9 h -1%, incl. scheduled darkwakes) | **~0.13–0.17 W** (16.6 h -4%, 9.2 h -3%, incl. scheduled darkwakes) |
| **Most Trustworthy System Total Sensor** | `PSTR` (within 0.07 W of coulomb counter); `PPBR` has a 1.5–2.5 W zero offset | `PSTR` (within ±0.31 W of coulomb counter) |
| **CLPC Model vs. Measured Rails (Full Load)** | CPU model is **lower** than 3 measured rails (0.62–0.76×); GPU model slightly higher (1.10–1.11×) | CPU model is **higher** than 3 measured rails (1.07–1.20×); GPU model higher (1.35–1.48×) |

## Methodology & Data Sources

- **Completed standardized runs**: Full-load sequences (`fullload`) and controlled memory bandwidth sweeps (`membw`) were run on both machines with the identical [tools/powerbench](powerbench.md) suite. Remaining cross-gen experiments (`perfw`, `model`, `pcores`, `coldhot`, and a direct 50%-brightness M5 idle measurement) are tracked in [todo.md](todo.md) and [powerbench.md](powerbench.md).
- **M5 sources**: [power.md](power.md), [thermal.md](thermal.md), [`chips/m5/profile.json`](../../chips/m5/profile.json), and [`data/m5/20261213_cpu-gpu-fullload.md`](../../data/m5/20261213_cpu-gpu-fullload.md).
- **M1 sources**: [`chips/m1/profile.json`](../../chips/m1/profile.json), [`data/m1/20261214_cpu-gpu-fullload.md`](../../data/m1/20261214_cpu-gpu-fullload.md), and [`data/m1/20261214_membw.md`](../../data/m1/20261214_membw.md).
- **Raw per-second CSVs**: Directory layout and column definitions are in [data/README.en.md](../../data/README.en.md).
