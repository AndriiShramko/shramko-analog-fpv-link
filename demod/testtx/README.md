# demod/testtx — a drone-free test stimulus: free-visor's ESP32-S3 colour bars (M8)

The M8 proposal in [`ECOSYSTEM-DEEPDIVE-1211.md`](../../docs/latency/ECOSYSTEM-DEEPDIVE-1211.md) (§7):
adopt free-visor's open **ESP32-S3 colour-bar test transmitter** as our reproducible stimulus. It gives
issue #20 (colour) and the loop test a known NTSC signal that needs **no drone in the air and no hardware
at all** — the transmitter's generator is host-buildable C, vendored here unmodified.

- [`vendor/freevisor/`](vendor/freevisor/ATTRIBUTION.md) — free-visor's `transmitter/` generator core
  (`bars_gen.c/h` + `bars_frame.c`, GPL-3.0-or-later + the licence text), vendored unmodified with the
  upstream directory layout preserved. Credit: the free-visor authors
  (<https://github.com/mojavemesa-lgtm/fuck-visor>).
- [`gen_stimulus.py`](gen_stimulus.py) — builds the vendored generator (zig by this repo's convention, or
  gcc), produces the ESP32's pre-harmonic 80 MS/s I/Q, resamples it to 15.36 MS/s (the ratio is exactly
  24/125) and writes a `demod/data`-format single capture.
- [`test_stimulus_lock.py`](test_stimulus_lock.py) — the test: runs the whole chain and asserts our
  `cvbs_snap` decoder locks completely on the stimulus.

## The transmitter's signal spec

From free-visor's `transmitter/README.md` (the ESP32-S3 firmware defaults, `bars start`):

| Parameter | Value |
|---|---|
| Modulation | FM, NTSC colour bars |
| Deviation | 6 MHz peak-to-peak (at the on-air frequency) |
| Colour burst | 40 IRE p-p (standard) |
| Baseband offset | 0 — *"a 16 MHz digital offset gave nothing on the goggles, offset 0 gave a strong signal at once"* |
| Audio subcarrier | 6.5 MHz, unmodulated, −25 dBc (on by default) |
| Field structure | interlaced, 262.5-line fields (525-line frame); per field: 120 two-line bar blocks, then 6 equalising (2.3 µs) + 6 broad serrations (27.1 µs) + 6 equalising pulses, then blank lines |
| RF | 2nd harmonic of a 2792 MHz LO → 5584 MHz; bench power, receiver inches away |

## Why the pre-harmonic buffer resamples straight to our rate

`bars_frame` writes the DAC's pre-harmonic int16 I/Q at 80 MS/s. The radio's 2nd harmonic doubles the
deviation but **not** the video spectrum, and `cvbs_snap` auto-calibrates its own sync/white levels — so
resampling the pre-harmonic buffer 80 → 15.36 MS/s (exactly 24/125) yields a stimulus our decoder locks
onto without any radio simulation.

## Run it

From the repository root; needs numpy + scipy and zig (`python -m pip install ziglang`) or gcc:

```sh
python demod/testtx/gen_stimulus.py stim.iq 2        # the stimulus, 15.36 MS/s single format
./decode_data field.pgm stim.iq single               # our decoder on it (build per demod/data/README.md)
python demod/testtx/test_stimulus_lock.py            # the automated lock test
```

Verified 2026-12-12 (zig 0.17.1), the test's summary line:

```
fs=15360000 L=976.20 H=260 EQ=12 BR=6 vref=1 clicks=0/1000 lines=239 rej=0
field rows filled 239/240
TEST stimulus lock: ... -> PASS
```

The rate is detected as 15.36 MS/s, the line length is the NTSC one (~976 samples), the vertical sync is
found, the equalising/broad pulse counts match the spec's vertical interval, and the noiseless synthetic
stimulus decodes with 0 clicks.

## What this is for

- **Issue #20 (colour):** a known stimulus with a 40 IRE burst — the hue validation the deep-dive asks for
  needs a capture of a *known* colour target; this is one, reproducible without a camera or a drone.
- **The loop test:** the deep-dive's M8 test — "the loop test runs 2 min without a flight" — gets its
  stimulus.
- **A regression floor for the decoders:** any change to `cvbs_snap` or the streaming decoder that breaks
  lock on a clean known signal fails here.

What it is **not** yet: a colour-hold test. `cvbs_snap` is luma-only today; "holds colour" lands with the
M2 colour machinery (issue #20). The hardware route (flashing a real ESP32-S3 from free-visor's firmware)
stays available for on-air checks — the spec above is what the firmware sends by default.