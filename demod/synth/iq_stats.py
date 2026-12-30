#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""iq_stats.py — per-lane statistics of an int16 I/Q file, the same numbers for real recordings and synthetic files.

Measured per lane: rms_z = sqrt(mean |z|^2) (the "I/Q rms" of HERRINGBONE-2026-12-08.md), rms (per component, sqrt(mean(I^2+Q^2)/2), DC removed), peak, share of samples at the 12-bit
rails (|v| >= 2047), DC, rho = |sum z^2| / sum |z|^2 on the raw samples (as demod/dsp/antsel computes it), the
image rejection and phase/amplitude imbalance implied by the DC-removed second moments, and on the FM
discriminator d[k] = arg(z[k+1] conj z[k]) (DC removed, as cvbs_snap does): clicks per 1000 (|d| > 2.6), and,
when H pulse positions from snap_probe are given, the sync-tip, blanking and white levels and the porch noise.

usage: iq_stats.py file.iq single|pair [--fs HZ] [--probe snap_probe] [--json]
"""
import argparse
import json
import math
import os
import subprocess
import sys

import numpy as np


def one_line(text):
    """Show line breaks as escapes, so a message stays on one line."""
    return "".join(repr(c)[1:-1] if c.splitlines() != [c] else c for c in text)


class InputError(ValueError):
    """The file is not a usable I/Q recording (missing, unreadable, or too short for the discriminator)."""


def input_problem(path, layout):
    """One-line reason the file cannot be measured, or None when it holds at least two samples per lane.

    The FM discriminator needs two consecutive complex samples, so a shorter file has no defined numbers. Reporting
    it here replaces the empty-array reduction traceback that an empty or truncated recording used to give (#291).
    """
    if not os.path.exists(path):
        return "missing file"
    if not os.path.isfile(path):
        return "not a regular file"
    try:
        size = os.path.getsize(path)
    except OSError as e:
        return f"cannot read: {e.strerror or e}"
    per_sample = 4 if layout == "single" else 8           # bytes per complex sample: 1 lane, or both lanes
    need = 2 * per_sample
    if size < need:
        if size == 0:
            return "empty file (no samples)"
        return f"too short: {size} bytes, two samples need at least {need}"
    return None


def read_lanes(path, layout):
    v = np.fromfile(path, dtype="<i2")
    if layout == "single":
        v = v[: len(v) // 2 * 2].reshape(-1, 2)
        return [v[:, 0] + 1j * v[:, 1]], v
    v = v[: len(v) // 4 * 4].reshape(-1, 4)
    return [v[:, 0] + 1j * v[:, 1], v[:, 2] + 1j * v[:, 3]], v


def moments(z):
    i = z.real.astype(np.float64)
    q = z.imag.astype(np.float64)
    rho_raw = abs(np.sum((i + 1j * q) ** 2)) / max(np.sum(i * i + q * q), 1e-30)
    i0 = i - i.mean()
    q0 = q - q.mean()
    ii, qq, iq = np.mean(i0 * i0), np.mean(q0 * q0), np.mean(i0 * q0)
    rho = math.hypot(ii - qq, 2 * iq) / max(ii + qq, 1e-30)
    r = (1 - math.sqrt(max(0.0, 1 - rho * rho))) / rho if rho > 0 else 0.0   # image/signal amplitude
    irr = -20 * math.log10(r) if r > 0 else float("inf")
    phase = math.degrees(math.asin(max(-1.0, min(1.0, iq / math.sqrt(max(ii * qq, 1e-30))))))
    amp_db = 10 * math.log10(max(ii, 1e-30) / max(qq, 1e-30))
    return {
        "rms_z": math.sqrt(ii + qq),          # sqrt(mean |z|^2): the "I/Q rms" of the herringbone study
        "rms": math.sqrt((ii + qq) / 2),
        "peak": int(max(np.max(np.abs(i)), np.max(np.abs(q)))),
        "rail_pm": 1000.0 * float(np.mean((np.abs(i) >= 2047) | (np.abs(q) >= 2047))),
        "dc_i": float(i.mean()), "dc_q": float(q.mean()),
        "rho_raw": float(rho_raw), "rho": float(rho), "irr_db": irr,
        "phase_imb_deg": phase, "amp_imb_db": amp_db,
    }


def discriminator(z):
    z0 = z - z.mean()
    return np.angle(z0[1:] * np.conj(z0[:-1]))


def levels(d, hpos, fs):
    """tip/blank/white/porch-noise from windows relative to each H pulse leading edge (decoder's windows)."""
    us = fs * 1e-6
    tips, blanks, pn, act = [], [], [], []
    for p in hpos:
        p = int(p)
        if p + int(62 * us) >= len(d):
            continue
        tips.append(d[p + int(1.0 * us): p + int(3.5 * us)].mean())
        w = d[p + int(5.6 * us): p + int(8.6 * us)]
        blanks.append(w.mean())
        pn.append(w.std())
        a = d[p + int(10.5 * us): p + int(61.5 * us)]
        act.append(a[np.abs(a) <= 2.6])
    if not tips:
        return {}
    act_l = act
    act = np.concatenate(act) if act else np.zeros(1)
    tip, blank = float(np.median(tips)), float(np.median(blanks))
    white = float(np.percentile(act, 99.5))
    k = max(1, int(round(0.25 * us)))                     # 0.25 us boxcar: white of the video, not of the noise
    lp = [np.convolve(a, np.ones(k) / k, mode="valid") for a in act_l if len(a) > k]
    white_lp = float(np.percentile(np.concatenate(lp), 99.0)) if lp else float("nan")
    return {"tip": tip, "blank": blank, "white": white, "sync_h": blank - tip,
            "white_ire": 40.0 * (white - blank) / (blank - tip) if blank > tip else float("nan"),
            "white_lp": white_lp, "white_lp_ire": 40.0 * (white_lp - blank) / (blank - tip) if blank > tip else float("nan"),
            "porch_noise": float(np.median(pn))}


def probe(probe_bin, path, layout, lane, fs):
    out = subprocess.run([probe_bin, path, layout, str(lane), str(int(fs))], capture_output=True, text=True,
                         check=True).stdout
    return json.loads(out)


def stats(path, layout, fs, probe_bin=None):
    why = input_problem(path, layout)
    if why:
        raise InputError(why)
    try:
        lanes, _ = read_lanes(path, layout)
    except OSError as e:
        raise InputError(f"cannot read: {e.strerror or e}") from e
    except ValueError as e:                              # e.g. np.fromfile meeting a partial last element
        raise InputError(f"cannot read: {e}") from e
    res = {"file": path, "layout": layout, "fs": fs, "samples": int(len(lanes[0])), "lanes": []}
    for li, z in enumerate(lanes):
        m = moments(z)
        d = discriminator(z)
        m["clicks_pm"] = 1000.0 * float(np.mean(np.abs(d) > 2.6))
        if probe_bin:
            pr = probe(probe_bin, path, layout, li, fs)
            m["decoder_lines"] = pr["lines"]
            m.update(levels(d, [h[0] for h in pr["h"]], pr["fs"] or fs))
        res["lanes"].append(m)
    return res


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("layout", choices=["single", "pair"])
    ap.add_argument("--fs", type=float, default=15.36e6)
    ap.add_argument("--probe")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        r = stats(a.file, a.layout, a.fs, a.probe)
    except InputError as e:
        print(one_line(f"{a.file}: {e}"), file=sys.stderr)          # one line; --json leaves stdout empty
        return 1
    if a.json:
        json.dump(r, sys.stdout, indent=1)
        print()
        return 0
    for li, m in enumerate(r["lanes"]):
        print(f"{a.file} lane {li}: " + " ".join(f"{k}={v:.4g}" if isinstance(v, float) else f"{k}={v}"
                                                  for k, v in m.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
