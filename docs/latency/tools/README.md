# Latency tools

Small tools written by the analysis lanes behind [LATENCY-HUNT.md](../LATENCY-HUNT.md). Source only: build them
yourself. No DJI binary, string dump or device-tree dump is committed here; the DJI-analysis tools work on files you
pull from your own goggles.

| File | What it is |
|---|---|
| `sline.c` | Prototype **streaming line decoder** (chunks in, finished lines out, H PLL with flywheel). Build the bench with `-DSLINE_TEST`. Exp 1 timing: 81.9 ns/sample scalar on the A55. |
| `asmloops.py` | Counts instructions in the inner loops of clang `.s` output. |
| `m7_kernels.c`, `lut_accuracy.py` | Cortex-M7 MRC FM-discriminator kernels (SMUAD/SMUSDX, CLZ + 64×64 atan LUT) and the LUT accuracy check. |
| `check.py` | Throughput / timing arithmetic check of the AP + USB lane. |
| `floor_model.py`, `current_chain_mc.py`, `latency_model.py` | Monte-Carlo models of glass-to-glass latency (camera field sampling, capture windows, display scan). |
| `lat_watch.c`, `lat_stamp.h`, `rig_analyze.py`, `make_test_video.py` | Glass-to-glass measurement rig: time stamps and analysis of a DC-coupled photodiode recording. |
| `g2g_video.py`, `make_g2g_videos.py`, `test_g2g_video.py` | Independent **video** glass-to-glass analysis ([#37](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/37)): fixed stimulus + eyepiece ROIs with their identity reported, sub-frame onsets, a shifted-schedule causality gate that prints `NO RESPONSE`, and the synthetic fixtures with known delays (including 40-50 ms), jitter, noise and negative controls. Method and limits: [G2G-METHOD.md](../G2G-METHOD.md). |
| `test_g2g_refusal.py` | Regression suite for the insufficient-pair refusal path (review B1): clean `NO RESPONSE` at 0/1/3/7 causally paired events and internally consistent output at the 8-pair boundary, plus sparse, out-of-window and overlapping-ROI cases. Kept **separate** from `test_g2g_video.py` so that suite's pinned fixture manifest is untouched; run both. |
| `fdt.py`, `elftool.py` | Minimal device-tree and ELF (dynsym/relocations) parsers used to read the display path. |
