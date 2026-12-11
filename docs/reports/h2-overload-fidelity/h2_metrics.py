#!/usr/bin/env python3
"""Offline, read-only metric helper for the H2 overload-fidelity diagnostic plan.

Computes the pre-registered metrics from public .iq dumps (8-byte [Ia,Qa,Ib,Qb],
signed int16 LE, lane a only, antenna mask 0x04). numpy only; no network, no
hardware, no writes to the input files, no committed recordings.

  python3 -I -B h2_metrics.py --self-test
  python3 -I -B h2_metrics.py --data-dir demod/data/raw-2026-12-11 --output out.json

The --self-test path uses a deterministic synthetic signal only; it is a check of
the estimator code, NOT a measurement of the radio. For adc-tap files the rate and
centre frequency are unsettled upstream, so a "rate_note" field records both
plausible interpretations and no conclusion is drawn from the choice.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

BLOCKS = (64, 256, 1024, 4096)
RAIL = 2047


def read_lane_a(path):
    """Return complex lane-a samples from the 8-byte-step layout."""
    v = np.fromfile(str(path), dtype="<i2")
    if v.size % 4:
        raise ValueError("%s: size is not a multiple of the 8-byte step" % path)
    v = v.reshape(-1, 4)
    return v[:, 0].astype(np.float64) + 1j * v[:, 1].astype(np.float64)


def rho(z):
    """Mean-removed circularity |mean(z^2)| / mean(|z|^2)."""
    if z.size == 0:
        return 0.0
    y = z - z.mean()
    den = float(np.mean(np.abs(y) ** 2))
    return float(abs(np.mean(y ** 2)) / den) if den > 0 else 0.0


def block_stats(z, n):
    """Median/p90 circularity, axis (rad) and circular SD over n-step blocks."""
    vals, axes = [], []
    for s in range(0, z.size - n + 1, n):
        b = z[s:s + n]
        vals.append(rho(b))
        y = b - b.mean()
        axes.append(0.5 * np.angle(np.mean(y ** 2)))
    if not vals:
        return {"n": n, "blocks": 0, "rho_median": None, "rho_p90": None,
                "axis_circular_sd": None}
    a = np.exp(2j * np.asarray(axes))          # axis is pi-periodic -> double angle
    sd = float(np.sqrt(max(0.0, -2.0 * np.log(min(1.0, abs(np.mean(a))))))) / 2.0
    return {"n": n, "blocks": len(vals),
            "rho_median": float(np.median(vals)),
            "rho_p90": float(np.percentile(vals, 90)),
            "axis_circular_sd": sd}


def fit_k(z):
    """Least-squares coefficient k of z - k*conj(z-m); also the correction residual."""
    y = z - z.mean()
    c = np.conj(y)
    den = float(np.vdot(c, c).real)
    k = complex(np.vdot(c, y) / den) if den > 0 else 0j
    resid = y - k * c
    power = float(np.mean(np.abs(y) ** 2))
    return {"abs_k": abs(k), "arg_k_rad": float(np.angle(k)),
            "residual_fraction": float(np.mean(np.abs(resid) ** 2) / power) if power > 0 else 0.0}


def amplitude_bins(z, n_bins=10):
    """fit_k per |z| decile: the decisive time-vs-amplitude conditioning from D4."""
    a = np.abs(z)
    edges = np.percentile(a, np.linspace(0, 100, n_bins + 1))
    out = []
    for i in range(n_bins):
        lo, hi = edges[i], edges[i + 1]
        sel = z[(a >= lo) & (a <= hi)] if i == n_bins - 1 else z[(a >= lo) & (a < hi)]
        entry = {"bin": i, "amp_lo": float(lo), "amp_hi": float(hi), "count": int(sel.size)}
        entry.update(fit_k(sel))
        out.append(entry)
    return out


def repeat_census(z):
    eq = (z[1:] == z[:-1])
    runs, cur = [], 0
    for e in eq:
        if e:
            cur += 1
        elif cur:
            runs.append(cur + 1)
            cur = 0
    if cur:
        runs.append(cur + 1)
    return {"repeat_frac": float(eq.mean()) if eq.size else 0.0,
            "longest_run": max(runs) if runs else 0,
            "runs": len(runs)}


def file_metrics(path, adc=False):
    z = read_lane_a(path)
    mag = np.abs(z)
    i, q = z.real, z.imag
    rail_hits = ((np.abs(i) == RAIL) | (np.abs(q) == RAIL))
    d = {
        "file": path.name,
        "steps": int(z.size),
        "rms": float(np.sqrt(np.mean(np.abs(z - z.mean()) ** 2))),
        "rail_count": int(rail_hits.sum()),
        "rail_share": float(rail_hits.mean()),
        "rail_positive": int(((i == RAIL) | (q == RAIL)).sum()),
        "rail_negative": int(((i == -RAIL) | (q == -RAIL)).sum()),
        "rho_whole_file": rho(z),
        "mag_p1": float(np.percentile(mag, 1)),
        "mag_median": float(np.median(mag)),
        "p1_over_median_db": float(20 * math.log10(max(1e-12, np.percentile(mag, 1) / max(1e-12, np.median(mag))))),
        "blocks": [block_stats(z, n) for n in BLOCKS],
        "k_whole_file": fit_k(z),
        "k_per_1024": [fit_k(z[s:s + 1024]) for s in range(0, z.size - 1023, 1024)],
        "k_amplitude_bins": amplitude_bins(z),
        "repeats": repeat_census(z),
        "layout": "[Ia,Qa,Ib,Qb], lane a only (mask 0x04), 8 bytes/step, int16 LE",
    }
    if adc:
        d["rate_note"] = ("adc tap rate and centre unsettled upstream (issue #32: likely "
                         "30.72 MS/s, not proven); these statistics are layout-derived and "
                         "reported under both 15.36 and 30.72 MS/s interpretations without "
                         "choosing one")
        d["rate_interpretations_msps"] = [15.36, 30.72]
    return d


def self_test():
    """Deterministic synthetic checks of the estimators (simulated, not radio data)."""
    rng = np.random.default_rng(20261212)
    n = 4096
    z = (rng.normal(size=n) + 1j * rng.normal(size=n)) * 1000.0   # known-circular
    r = rho(z)
    b = block_stats(z, 1024)
    # z - k conj(z) with a circular input has circularity 2k/(1+k^2) [algebra].
    k = 0.724
    y = z - k * np.conj(z)
    expected = 2 * k / (1 + k ** 2)
    return {
        "status": "simulated",
        "note": "synthetic data only; this is an estimator check, not a radio measurement",
        "numpy": np.__version__,
        "python": sys.version.split()[0],
        "circular_input_rho": r,
        "circular_input_rho_1024_median": b["rho_median"],
        "wl_image_k": k,
        "wl_image_rho_measured": rho(y),
        "wl_image_rho_expected": expected,
        "wl_image_identity_ok": abs(rho(y) - expected) < 0.05,
        "fit_k_on_image": fit_k(y),
        "repeat_census_clean": repeat_census(z),
        "verdict": "PASS" if r < 0.15 and abs(rho(y) - expected) < 0.05 else "FAIL",
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--self-test", action="store_true",
                    help="run deterministic synthetic estimator checks (no data files)")
    ap.add_argument("--data-dir", help="directory containing the public .iq dumps")
    ap.add_argument("--output", help="write JSON here (default: stdout)")
    a = ap.parse_args(argv)
    if a.self_test:
        result = {"verdict": self_test()["verdict"], "self_test": self_test(),
                  "limitations": ["synthetic data only", "no real recording was read"]}
    elif a.data_dir:
        files = sorted(Path(a.data_dir).glob("*.iq"))
        if not files:
            ap.error("no .iq files in %s" % a.data_dir)
        result = {
            "metrics": [file_metrics(p, adc="adc" in p.name) for p in files],
            "verdict": "computed",
            "limitations": [
                "inputs are public dumps; verify SHA-256 against SHA256SUMS.txt before use",
                "adc rate/centre unsettled upstream; no rate conclusion is drawn",
                "lane b is invalid under mask 0x04 and is ignored",
                "no discriminator, decoder or combiner is run; no slip or recovery metric here",
                "no threshold is chosen or tuned by this helper",
            ],
        }
    else:
        ap.error("use --self-test or --data-dir")
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if a.output:
        Path(a.output).write_text(text)
        print("wrote", a.output)
    else:
        sys.stdout.write(text)
    return 0 if result.get("verdict") in ("PASS", "computed", "FAIL") else 1


if __name__ == "__main__":
    sys.exit(main())
