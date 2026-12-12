# demod — FM/NTSC analog-FPV software demodulator

> **2026-12-08:** the working decoder on the goggles is [`cvbs_snap/`](cvbs_snap/README.md); the streaming contract
> is in [`stream/`](stream/README.md); recorded I/Q is in [`data/`](data/README.md). `fm_ntsc.py` is the Python
> reference.

The signal→picture core: take complex I/Q samples of an analog FPV channel and produce video frames. It is pure
software, has no device dependency, and is testable on **recorded** I/Q (an `.iq`/`.cfile` capture from any SDR,
or a synthetic generator). That makes it the best place to contribute right now — no goggles and no special
hardware are needed to work on it.

It is deliberately decoupled from *where* the I/Q comes from (the goggles' radio through the OpenDJI radio hook
(Phase 1 done), or an external receiver in the fallback — see [../docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md)).

## Pipeline (target)

```
I/Q @ ~20–25 MSPS
   → FM demodulation (quadrature discriminator, or PLL for weak signal)
   → low-pass + CCIR de-emphasis
   → NTSC composite: sync-tip clamp, line sync (15.734 kHz) + field sync detect
   → resample to the pixel clock, slice luma (+ chroma around the 3.5795 MHz subcarrier)
   → frames (field-at-a-time for low latency; no two-field deinterlace wait)
```

## Latency rules (from docs/FEASIBILITY.md)

- Process **field by field** (NTSC field = 16.68 ms); never wait for the second field to deinterlace.
- No hidden buffering. Any latency number reported must say exactly how it was measured.

## Status

`fm_ntsc.py` is the numpy reference decoder (issue #23): a stage-for-stage port of the C oracle
`cvbs_snap/cvbs_snap.c` that reproduces its numbers on the five recordings in `data/` — see
`tests/test_fm_ntsc.py`, which compares the two on every file and lane. Good contributions: add a
synthetic NTSC-over-FM generator for tests; port/verify approaches from open projects (fpv-viewer-rs,
orecchiette-fpv-drone-analog-rs) with attribution. See [../CONTRIBUTING.md](../CONTRIBUTING.md).

Reference signal (BetaFPV C03 / Air65 II): NTSC, ~4.2 MHz video bandwidth, FPV FM deviation ~4–5 MHz, channel
width ~15–20 MHz; colour subcarrier 3.579545 MHz.
## Picture gallery
Decode every recording in `data/` into 4:3 PNGs and an `index.html` outside git:
```sh
python -X utf8 demod/tools/gallery.py ../fpv-gallery
```
