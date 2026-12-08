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
| `fdt.py`, `elftool.py` | Minimal device-tree and ELF (dynsym/relocations) parsers used to read the display path. |
