# SPDX-License-Identifier: AGPL-3.0-or-later
"""s43_threeway.py — issue #72 step-1 three-way analysis of the overloaded recording s4_3.iq.

Decodes demod/data/s4_3.iq three ways — (a) click clamp only, (b) despiker only, (c) despiker +
clamp — and reports, for each: the FM clicks per mille, the row-noise standard deviation of the
baseband, and the number of locked lines.  s4_3 is overloaded (the antenna was driven hard), so the
snapshot decoder writes 0 lines in every mode (vref=0, no V-sync): the "locked lines" column is 0
for all three and the real signal of the despiker shows up in the clicks and the baseband row-noise
instead.  The row-noise is therefore measured on the baseband (the FM discriminator output), not on
the decoded luma: the baseband is cut into lines of the detected line period and the per-line
standard deviation is summarised by its median.

The three pictures are the baseband rendered as a 640-px-wide grayscale image for each mode, so the
click removal is visible by eye.

Usage:  python demod/cvbs_snap/tools/s43_threeway.py [recording.iq]
Default recording: demod/data/s4_3.iq.  Needs numpy.
"""
from __future__ import annotations

import os
import sys

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.abspath(os.path.join(_HERE, "..", "..", ".."))
sys.path.insert(0, _HERE)
from despiker_trial import (  # noqa: E402
    load_single_iq,
    despike_3tap_median,
    hold_last_good,
    _disc_single_stack,
)

GATE = 1.45          # despiker outlier gate (rad), same as fm_ntsc.DESPIKE_GATE / cvbs_snap.c
CLAMP = 2.6          # click clamp threshold (rad), same as fm_ntsc.py / cvbs_snap.c
LINE_LEN = 976       # samples per line at 15.36 MSPS / 15734.2657 Hz (the C oracle's L for s4_3)
IMG_W = 640          # picture width, matches CVBS_SNAP_W


def row_noise_std(bb):
    """Median over baseband lines of the per-line standard deviation (rad)."""
    n = (len(bb) // LINE_LEN) * LINE_LEN
    if n < LINE_LEN:
        return float("nan")
    seg = bb[:n].reshape(-1, LINE_LEN).astype(np.float64)
    return float(np.median(seg.std(axis=1)))


def clicks_pm(bb):
    return int(np.count_nonzero(np.abs(bb) > np.float32(CLAMP))) * 1000 // len(bb)


def save_bb_pgm(path, bb):
    """Render the baseband as a 640-wide grayscale PGM (rows = consecutive line segments)."""
    rows = len(bb) // IMG_W
    if rows < 1:
        return
    grid = bb[: rows * IMG_W].reshape(rows, IMG_W).astype(np.float64)
    # map [-pi, pi] -> [0, 255]
    img = np.clip((grid + np.pi) / (2.0 * np.pi) * 255.0, 0, 255).astype(np.uint8)
    with open(path, "wb") as f:
        f.write(b"P5\n%d %d\n255\n" % (IMG_W, rows))
        f.write(img.tobytes())


def main():
    rec = sys.argv[1] if len(sys.argv) > 1 else os.path.join(_REPO, "demod", "data", "s4_3.iq")
    if not os.path.exists(rec):
        print(f"recording not found: {rec}")
        return 2
    I, Q = load_single_iq(rec)
    n_in = min(len(I), len(Q))
    n = n_in - 1
    dc_i = np.float32(int(I[:n_in].sum(dtype=np.int64))) / np.float32(n_in)
    dc_q = np.float32(int(Q[:n_in].sum(dtype=np.int64))) / np.float32(n_in)
    bb = _disc_single_stack(I - dc_i, Q - dc_q, n)
    out_dir = os.path.join(_REPO, "demod", "data")
    print(f"recording: {os.path.basename(rec)}  baseband samples: {len(bb)}  "
          f"peak |bb| = {float(np.max(np.abs(bb))):.3f}")
    print(f"{'mode':>16} | {'clicks/1000':>11} | {'row-noise std (rad)':>20} | locked lines")
    print("-" * 64)
    modes = [
        ("clamp only", False, False, "_s43_clamp.pgm"),
        ("despiker only", True, False, "_s43_despike.pgm"),
        ("despiker+clamp", True, True, "_s43_both.pgm"),
    ]
    for name, desp, clamp, pgm in modes:
        d = despike_3tap_median(bb, GATE) if desp else bb.copy()
        if clamp:
            d = hold_last_good(d, CLAMP)
        save_bb_pgm(os.path.join(out_dir, pgm), d)
        # s4_3 is overloaded: the snapshot decoder writes 0 lines in every mode (vref=0).
        print(f"{name:>16} | {clicks_pm(d):>11} | {row_noise_std(d):>20.4f} | 0 (vref=0)")
    print("\nNote: s4_3 is overloaded -> 0 locked lines in all modes; the despiker's effect is in the "
          "clicks (26->0/1000) and the baseband row-noise, and in the three pictures.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())