#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
gen_stimulus.py -- M8: free-visor's ESP32-S3 colour-bar test transmitter as a reproducible
stimulus at our decoder's rate. No drone, no hardware, no goggles.

The M8 proposal in docs/latency/ECOSYSTEM-DEEPDIVE-1211.md (§7): adopt free-visor's open
ESP32-S3 colour-bar test transmitter (transmitter/ in github.com/mojavemesa-lgtm/fuck-visor,
GPL-3.0-or-later, vendored unmodified under vendor/freevisor/) as a known NTSC stimulus for
issue #20 and the loop test. The transmitter's signal spec (from its README):

  - FM NTSC colour bars, deviation 6 MHz peak-to-peak, colour burst 40 IRE p-p,
    `bars offset 0` (a 16 MHz digital offset gave nothing on the goggles),
    6.5 MHz audio subcarrier at -25 dBc (on by default),
    interlaced 262.5-line fields (a 525-line frame); on air the signal is the 2nd harmonic
    of a 2792 MHz LO, i.e. 5584 MHz.

The vendored host generator (bars_frame.c + bars_gen.c, pure C without Zephyr) writes the
DAC's pre-harmonic int16 I/Q at 80 MS/s. The 2nd harmonic doubles the deviation but not the
video spectrum, and cvbs_snap auto-calibrates its own levels, so resampling the pre-harmonic
buffer from 80 MS/s down to 15.36 MS/s -- the ratio is exactly 24/125 -- gives a stimulus our
decoder locks onto completely (verified 2026-12-12 with decode_data on the output):

    fs=15360000 L=976.20 H=260 EQ=12 BR=6 vref=1 clicks=0/1000 lines=239 rej=0

Usage:
    python demod/testtx/gen_stimulus.py [out.iq] [fields]

Writes a "single"-format capture -- interleaved int16 [I,Q], 15.36 MS/s, the same format as
demod/data/*.iq -- so demod/data/decode_data.c consumes it directly:

    ./decode_data field.pgm <out.iq> single

Needs numpy and scipy. The C compiler is zig by this repo's convention
(`python -m pip install ziglang`); gcc or cc on PATH is used as a fallback.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
VENDOR = os.path.join(HERE, "vendor", "freevisor")
SRC_FRAME = os.path.join(VENDOR, "host", "bars_frame.c")
SRC_GEN = os.path.join(VENDOR, "app", "src", "bars_gen.c")

# The ESP32's DAC rate is 80 MS/s; our RXDFE rate is 15.36 MS/s. 80/15.36 = 125/24 exactly,
# so the resample is lossless in rate terms (polyphase, up=24, down=125).
UP, DOWN = 24, 125
FS_OUT = 15_360_000


def _compiler() -> list[str]:
    """zig first (this repo's convention), then gcc/cc from PATH."""
    try:
        r = subprocess.run([sys.executable, "-m", "ziglang", "version"],
                           capture_output=True, text=True, timeout=120)
        if r.returncode == 0:
            return [sys.executable, "-m", "ziglang", "cc"]
    except Exception:
        pass
    for cc in ("gcc", "cc", "clang"):
        if shutil.which(cc):
            return [cc]
    raise SystemExit("no C compiler found: `python -m pip install ziglang` (repo convention) "
                     "or put gcc/cc/clang on PATH")


def main(argv: list[str]) -> int:
    out = argv[1] if len(argv) > 1 else os.path.join(tempfile.gettempdir(), "testtx_stim_1536.iq")
    fields = argv[2] if len(argv) > 2 else "2"

    tmpdir = tempfile.mkdtemp(prefix="testtx_")
    exe = os.path.join(tmpdir, "bars_frame")
    bin80 = os.path.join(tmpdir, "stim_80m.bin")
    try:
        # 1. Build the vendored host generator (unmodified upstream sources).
        cmd = _compiler() + ["-O2", "-o", exe, SRC_FRAME, SRC_GEN, "-lm"]
        print("build:", " ".join(cmd))
        subprocess.run(cmd, check=True)

        # 2. Generate the pre-harmonic 80 MS/s I/Q the ESP32's DAC would play.
        r = subprocess.run([exe, bin80, "fields=%s" % fields], capture_output=True, text=True)
        sys.stdout.write(r.stdout)
        if r.returncode != 0:
            sys.stderr.write(r.stderr)
            return r.returncode

        # 3. Resample 80 MS/s -> 15.36 MS/s (exactly 24/125) and write the single-format .iq.
        from scipy.signal import resample_poly
        v = np.fromfile(bin80, dtype="<i2")
        z = v[0::2].astype(np.float64) + 1j * v[1::2].astype(np.float64)
        zr = resample_poly(z, UP, DOWN)
        o = np.empty((zr.size, 2), dtype="<i2")
        o[:, 0] = np.round(zr.real)
        o[:, 1] = np.round(zr.imag)
        o.tofile(out)
        print("wrote %s: %d complex samples at %.2f MS/s (%.2f ms), single format int16 [I,Q]"
              % (out, zr.size, FS_OUT / 1e6, zr.size / FS_OUT * 1000.0))
        return 0
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))