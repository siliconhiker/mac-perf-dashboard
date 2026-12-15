[简体中文](../memory-bench.md) | **English**

# Memory Latency, Bandwidth & MLP Benchmarks

This document explains how the built-in memory benchmarks work and summarizes measured results. Verified reference benchmark data is bundled for both **Apple M5** (`chips/m5/bench/`) and **Apple M1** (`chips/m1/bench/`). Back to [README](../../README.en.md).

## Running the Benchmarks

`bench/membench.c` and `bench/mlp.c` measure latency, STREAM bandwidth (cross-checked against memory controller counters), and memory-level parallelism (MLP). Clicking **Re-measure** in Module 4.2 runs both (~1.5 min) and saves local results to `run/bench/membench.json` and `run/bench/mlp.json` (taking priority over bundled reference files in `chips/<chip>/bench/`). Manual run:

```bash
cd bench && clang -O3 -o membench membench.c -framework CoreFoundation -lIOReport && mkdir -p ../run/bench && ./membench > ../run/bench/membench.json
```

## Apple M5 Measured Results (2026-11-30 & 2026-12-11)

| Memory Hierarchy Level | M5 P-Core (1.31–4.46 GHz, 19 bins) | M5 E-Core (0.97–3.05 GHz, 8 bins) |
| --- | --- | --- |
| Typical clock | 4.46 GHz under full load; 2.0–3.9 GHz light | 1.2–1.3 GHz typical; bursts to 3.05 GHz |
| L1 hit | 1.34 ns, 6 cycles | 1.64 ns, 5 cycles |
| L2 hit (256 KB – 1 MB) | ~3 ns, 14 cycles | ~4.7 ns, 16 cycles |
| L2 hit (2 – 8 MB) | ~6–7 ns, ~30 cycles | Spills past 4 MB |
| DRAM, TLB hit (paged random) | 27 ns, ~125 cycles | 55–170 ns (high variance) |
| DRAM, TLB miss (full random) | 90 ns, ~400 cycles | 95–240 ns (high variance) |

- **Memory controller**: Device tree shows `amcc-count = 1`, `dcs-count-per-amcc = 8`, `dcs-channel-enable-mask = 0xff` → 8 × 16-bit channels = 128-bit LPDDR5X bus at 9600 Mb/s = **153.6 GB/s** peak (`dram-saca-freqs` tops at 1200 MHz × 8).
- **Bandwidth saturation**: A single M5 P-core already reaches 80–114 GB/s (60–75% of peak); 4 P-cores reach 115–125 GB/s; all 10 cores hit 133 GB/s sequential write (87% of 153.6 GB/s).
- **L2 two-step latency**: M5 P-core L2 steps from ~14 cycles (≤ 1 MB) to ~30 cycles (≥ 2 MB). Beyond 16 MB, no standalone SLC plateau appears because SLC is exclusive with L2 and smaller — 32 MB TLB-hit latency (37–55 cycles) is still well below what an L2-only hierarchy (~78 cycles) would give.

### Cross-Checking STREAM Bandwidth Against Controller Counters

Running the same four kernels for 6 s while reading IOReport `PMP / DCS BW` (`AMCC RD` / `WR` histograms, ~4–5 GB/s read + ~2–3 GB/s write idle baseline unsubtracted) confirmed app accounting matches hardware counters within ~10%:

| Kernel (6 s sustained, M5) | App STREAM (GB/s) | Controller Read | Controller Write | R + W |
| --- | --- | --- | --- | --- |
| P-core × 1 Read | 65.0 | 55.0 | 2.9 | 57.9 |
| P-core × 1 Write | 73.5 | 5.0 | 68.6 | 73.6 |
| P-core × 1 Copy | 71.5 | 33.5 | 34.5 | 68.0 |
| P-core × 1 Triad | 70.9 | 49.7 | 23.9 | 73.6 |
| 4 Threads Read / Write / Copy / Triad | 95.8 / 104.1 / 94.4 / 98.4 | 94.6 / 6.1 / 59.6 / 72.9 | 2.3 / 98.8 / 44.3 / 31.2 | 96.9 / 104.9 / 103.9 / 104.1 |
| 10 Threads Write | 128.6 | 2.9 | 118.8 (hits 128 GB/s bin cap) | – |

### The Three Numbers in Each Bandwidth Cell (Peak / Sustained / Controller R+W)

Each table cell reports **burst peak** (fastest of 8 passes over 64 MB), **sustained** (~1 s continuous), and **controller R+W** during that same second. E-cores are measured both in **background QoS** (~1.1 GHz) and **high-frequency** (~3.0 GHz, achieved by occupying all P-cores with high-QoS spinners and running the measurement at utility QoS):

| Configuration (M5, GB/s) | Read | Write | Copy | Triad | Avg Clock |
| --- | --- | --- | --- | --- | --- |
| P-core × 1 | 81 / 79 / 57+2 | 99 / 61 / 4+56 | 108 / 105 / 44+49 | 112 / 111 / 71+35 | 4.4 GHz |
| E-core × 1 (high-freq) | 43 / 32 / 29+2 | 34 / 34 / 2+31 | 47 / 45 / 43+22 | 48 / 48 / 47+16 | 3.0 GHz |
| E-core × 1 (background) | 14 / 15 / 16+2 | 14 / 15 / 2+14 | 23 / 18 / 19+9 | 26 / 18 / 19+6 | 1.1 GHz |

- **E-cores incur Read-For-Ownership (RFO) write-allocate; P-cores bypass it**: On Copy, P-core controller read = write (1:1) and on Triad 2:1; on E-core, controller read is 2× write on Copy and 3× write on Triad because E-cores fetch destination cache lines before overwriting. Pure Write uses `memset_pattern16` and avoids RFO on both clusters.

### Memory-Level Parallelism (MLP) & Why P-Core Sequential Bandwidth Beats E-Core

`bench/mlp.c` chases $K = 1\dots 64$ independent pointer chains across 512 MB (one 128-byte cache line per node). M5 results (`chips/m5/bench/mlp.json`):

| Mode (M5) | 1-Chain Latency | Saturated Throughput | Saturation $K$ | Effective In-Flight Misses | Clock |
| --- | --- | --- | --- | --- | --- |
| P-core, full random | 87.5 ns | 200M loads/s | 24 | ~18 | 4.4 GHz |
| P-core, paged random | 34.8 ns | 210–290M loads/s | 24 | ~7–10 | 4.4 GHz |
| E-core high-freq, full random | 90.9 ns | 200M loads/s | 24 | ~18 | 3.0 GHz |
| E-core high-freq, paged random | 52.3 ns | 200–220M loads/s | 24 | ~10–11 | 3.0 GHz |
| E-core bg QoS, full random | 269 ns | 70M loads/s | 24 | ~20 | 1.3–2.3 GHz |

Key findings:
- **P-cores and high-freq E-cores have nearly identical random MLP**: both saturate around $K = 24$ at ~200M loads/s (~18 misses in flight). Background-QoS E-cores are 3× slower solely due to lower clock, not fewer in-flight misses (~20 in flight).
- **Per-core rate cap, not DRAM cap**: 2, 3, and 4 P-cores scale aggregate random throughput to 370M, 510M, and 600M loads/s (750M with 6 threads).
- **Sequential bandwidth is driven by prefetching, not random MLP**: 200M random loads/s is only 26 GB/s, whereas one P-core sustains 79 GB/s sequential read (~600M lines/s, 3× the random cap).
- **Why E-core sequential read trails P-core by 5×**: roughly 3× comes from background-QoS low clock (14 → 43 GB/s), and ~2× comes from E-core's weaker sequential prefetcher at equal high frequency (43 vs. 79 GB/s).

## Apple M1 Verified Reference Summary (`chips/m1/bench/`)

Reference data measured on MacBook Air 2020 (`MacBookAir10,1`, 16 GB LPDDR4X-4266) is bundled in `chips/m1/bench/membench.json`, `mlp.json`, and `fscale.json`:

- **Memory bus**: 8 × 16-bit channels (128-bit LPDDR4X-4266), Apple-rated **68.25 GB/s** peak.
- **Bandwidth (cross-checked via uncapped `PMP / DRAM Bandwidth` exact byte counters)**: A single M1 P-core saturates the bus — **62.7 GB/s** sustained read (controller 62.1 GB/s), **60.1 GB/s** sustained copy (30.3 R + 30.2 W), **58.0 GB/s** sustained triad. Pure write bursts to 69–70 GB/s and sustains **34–37 GB/s** due to unidirectional write limit. Like M5, M1 E-cores show RFO write-allocate on copy/triad (2:1 and 3:1 R:W).
- **Latency & frequency scaling**: P-core (0.60–3.20 GHz) L1 **1.87 ns / 6.0 cyc**, L2 (12 MB, ≤ 4 MB) **5.5–6.1 ns / 18–20 cyc**, 512 MB DRAM paged random **~29 ns**, full random **~107 ns**. `fscale.c` confirms L1 (P 6.1 / E 5.1 cyc) and L2 (P 18.5 / E 14.0 cyc) scale with core/cluster clock while DRAM has independent power states (35–48 ns hot vs. 64–70 ns after 10–30 ms idle).
- **MLP**: M1 P-core full random starts at ~109 ns and saturates around $K = 48\text{–}64$ at **~231M loads/s** (~25 misses in flight); E-core bg QoS starts at ~220 ns and saturates at $K = 24$ at **~93M loads/s** (~20 misses in flight).
