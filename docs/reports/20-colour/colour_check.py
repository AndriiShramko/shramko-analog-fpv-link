#!/usr/bin/env python3
"""Decode recorded analog-FPV I/Q to a COLOUR picture with the AERORUSH decoder, for cross-checking a
burst-locked chroma reference against an independent decoder.

Reads single-antenna 16-bit LE interleaved I/Q (the `single`, `[I,Q]` layout), runs AERORUSH's
burst-locked colour demodulator (aerorush_demod.demodulate_color), and writes a PNG plus the burst
coherence (how phase-stable the colour burst is: ~1 real colour, low for a monochrome source).

Usage:
    python3 tools/colour_check.py --rate 15360000 OUT_DIR IN1.iq [IN2.iq ...]
"""
import argparse
import os
import sys

import numpy as np
from PIL import Image

import aerorush_demod as fm


def read_single(path):
    """16-bit LE interleaved I/Q -> complex64 (one sample per 4 bytes)."""
    v = np.fromfile(path, dtype="<i2").astype(np.float32)
    if v.size % 2:
        v = v[:-1]
    return (v[0::2] + 1j * v[1::2]).astype(np.complex64)


def decode(path, rate):
    z = read_single(path)
    cfg = fm.DemodConfig(sample_rate=rate, color=True)
    return fm.demodulate_color(z, cfg)


def main():
    ap = argparse.ArgumentParser(description="AERORUSH colour decode of recorded I/Q")
    ap.add_argument("out_dir")
    ap.add_argument("inputs", nargs="+", help="single-antenna .iq files (16-bit LE [I,Q])")
    ap.add_argument("--rate", type=float, default=15_360_000.0, help="I/Q sample rate in Hz (0 = auto)")
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)

    ok = True
    for path in a.inputs:
        fld = decode(path, a.rate)
        if fld is None or fld.chroma is None:
            print("%s -> no colour field decoded" % path)
            ok = False
            continue
        rgb = np.clip(fld.chroma, 0, 1)
        img = (np.repeat(rgb, 2, axis=0) * 255).astype(np.uint8)  # double rows (field -> frame height)
        name = os.path.splitext(os.path.basename(path))[0] + "_aerorush_colour.png"
        out = os.path.join(a.out_dir, name)
        Image.fromarray(img).save(out)
        m = fld.meta
        print("%s -> %s  (%dx%d, lines=%s good=%s burst_coherence=%.3f rate=%.2f MS/s)" % (
            path, out, img.shape[1], img.shape[0], m.get("lines"), m.get("good"),
            m.get("burst_coherence", float("nan")), m.get("sample_rate", a.rate) / 1e6))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
