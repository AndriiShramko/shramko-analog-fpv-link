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

Output is strict JSON: statistics that are undefined (empty input, non-finite
samples) are reported as null, non-finite floats are never emitted, and a failing
--self-test exits non-zero.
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
    """Mean-removed circularity |mean(z^2)| / mean(|z|^2).

    Empty input keeps the historical 0.0. Input containing NaN or infinity makes
    the statistic undefined: None (JSON null) is returned instead of a
    non-finite value.
    """
    if z.size == 0:
        return 0.0
    if not np.all(np.isfinite(z)):
        return None
    y = z - z.mean()
    den = float(np.mean(np.abs(y) ** 2))
    return float(abs(np.mean(y ** 2)) / den) if den > 0 else 0.0


def block_stats(z, n):
    """Median/p90 circularity, axis (rad) and circular SD over n-step blocks.

    Blocks containing non-finite samples are undefined and are excluded from the
    aggregates (and from the block count); if no block is defined every field is
    null.
    """
    vals, axes = [], []
    for s in range(0, z.size - n + 1, n):
        b = z[s:s + n]
        v = rho(b)
        if v is None:
            continue
        vals.append(v)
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


def fit_conjugate_projection(z):
    """Mean-removed complex conjugate projection of z onto conj(z).

    With y = z - mean(z), r = sum(y^2) / sum(|y|^2) is the least-squares
    coefficient c of the regression y ~ c * conj(y): |r| is the circularity of
    y, arg(r) is the projection phase, and the normalised least-squares
    residual of that regression is 1 - |r|^2.

    r is a projection statistic. It is NOT generally an identifiable forward
    image coefficient of y = x + k * conj(x): only for a proper (circular)
    source does r = 2k / (1 + |k|^2), that mapping needs explicit model
    assumptions and a |k| <= 1 branch (it is invariant under
    k -> 1/conj(k)). Never substitute a model-derived forward coefficient
    under these keys.

    Undefined input (empty, or any non-finite sample) returns None for all
    three fields (JSON null). Finite input with zero variance (constant or
    singleton) keeps the historical 0.0 values, matching rho()'s
    zero-denominator rule.
    """
    z = np.asarray(z)
    undefined = {"projection_abs": None, "projection_arg_rad": None,
                 "projection_residual_fraction": None}
    if z.size == 0 or not np.all(np.isfinite(z)):
        return dict(undefined)
    y = z - z.mean()
    c = np.conj(y)
    den = float(np.vdot(c, c).real)
    r = complex(np.vdot(c, y) / den) if den > 0 else 0j
    resid = y - r * c
    power = float(np.mean(np.abs(y) ** 2))
    out = {"projection_abs": abs(r), "projection_arg_rad": float(np.angle(r)),
           "projection_residual_fraction": float(np.mean(np.abs(resid) ** 2) / power) if power > 0 else 0.0}
    if not all(math.isfinite(v) for v in out.values()):
        return dict(undefined)      # overflow on finite-but-huge input
    return out


def amplitude_bins(z, n_bins=10):
    """Conjugate projection per |z| decile: the time-vs-amplitude conditioning from D4.

    Deciles whose selection is empty (tied amplitudes, constant modulus) keep a
    count of 0 and null projection fields. Empty input, or input containing a
    non-finite sample, makes the deciles undefined: every bin is returned with
    null edges, a count of 0 and null projection fields (JSON null).
    """
    if z.size == 0 or not np.all(np.isfinite(z)):
        return [{"bin": i, "amp_lo": None, "amp_hi": None, "count": 0,
                 "projection_abs": None, "projection_arg_rad": None,
                 "projection_residual_fraction": None} for i in range(n_bins)]
    a = np.abs(z)
    edges = np.percentile(a, np.linspace(0, 100, n_bins + 1))
    out = []
    for i in range(n_bins):
        lo, hi = edges[i], edges[i + 1]
        sel = z[(a >= lo) & (a <= hi)] if i == n_bins - 1 else z[(a >= lo) & (a < hi)]
        entry = {"bin": i, "amp_lo": float(lo), "amp_hi": float(hi), "count": int(sel.size)}
        entry.update(fit_conjugate_projection(sel))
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
        "conjugate_projection_whole_file": fit_conjugate_projection(z),
        "conjugate_projection_per_1024": [fit_conjugate_projection(z[s:s + 1024]) for s in range(0, z.size - 1023, 1024)],
        "conjugate_projection_amplitude_bins": amplitude_bins(z),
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


SELF_TEST_CIRCULAR_RHO_MAX = 0.15
SELF_TEST_RHO_IDENTITY_TOL = 0.05
SELF_TEST_EXACT_TOL = 1e-9
SELF_TEST_FORWARD_COEFFICIENT_GAP = 0.2


def balanced_four_phase_source(n=4096, amplitude=1000.0):
    """Deterministic balanced four-phase proper source (mean 0, mean(x^2) = 0).

    Equal counts of +A, +jA, -A and -jA permuted by a stride coprime with n, so
    the moments are exact to machine precision without an RNG: the same bytes
    on every run. Used by --self-test because the projection of
    x + k*conj(x) then has the closed-form expectation r = 2k/(1+|k|^2).
    """
    if n % 4 or math.gcd(7, n) != 1:
        raise ValueError("n must be divisible by 4 and coprime with the stride 7")
    base = amplitude * np.array([1.0, 1.0j, -1.0, -1.0j])
    idx = (np.arange(n) * 7) % n
    return np.tile(base, n // 4)[idx]


def self_test():
    """Deterministic synthetic checks of the estimators (simulated, not radio data)."""
    rng = np.random.default_rng(20261212)
    n = 4096
    z = (rng.normal(size=n) + 1j * rng.normal(size=n)) * 1000.0   # known-circular
    r = rho(z)
    b = block_stats(z, 1024)
    # Gaussian circular input through z - k conj(z) has circularity 2k/(1+k^2) [algebra].
    k = 0.724
    y = z - k * np.conj(z)
    expected = 2 * k / (1 + k ** 2)
    image_rho = rho(y)

    # Balanced four-phase proper source: projection values with exact expectations.
    x = balanced_four_phase_source(n)
    proj = fit_conjugate_projection(x + k * np.conj(x))
    proj_imag = fit_conjugate_projection(x + 0.6j * np.conj(x))
    expected_abs = abs(expected)                       # 0.9500215198244822
    expected_resid = 1 - expected_abs ** 2             # 0.09745911187038092
    expected_imag_abs = 2 * 0.6 / (1 + 0.6 ** 2)       # 0.8823529411764706
    imag_phase_err = float(abs(np.angle(np.exp(
        1j * (proj_imag["projection_arg_rad"] - np.pi / 2)))))

    checks = {
        "circular_input_rho_below_max": r < SELF_TEST_CIRCULAR_RHO_MAX,
        "wl_image_rho_identity": abs(image_rho - expected) < SELF_TEST_RHO_IDENTITY_TOL,
        # Mutation control: at k = 0.724 the projection is 0.9500, never 0.724.
        "projection_matches_closed_form":
            abs(proj["projection_abs"] - expected_abs) < SELF_TEST_EXACT_TOL,
        "projection_is_not_forward_coefficient":
            abs(proj["projection_abs"] - k) > SELF_TEST_FORWARD_COEFFICIENT_GAP,
        "projection_residual_is_1_minus_rho2":
            abs(proj["projection_residual_fraction"] - expected_resid) < SELF_TEST_EXACT_TOL,
        "projection_phase_sign_positive_imaginary":
            abs(proj_imag["projection_abs"] - expected_imag_abs) < SELF_TEST_EXACT_TOL
            and imag_phase_err < SELF_TEST_EXACT_TOL,
    }
    return {
        "status": "simulated",
        "note": "synthetic data only; this is an estimator check, not a radio measurement",
        "numpy": np.__version__,
        "python": sys.version.split()[0],
        "circular_input_rho": r,
        "circular_input_rho_1024_median": b["rho_median"],
        "wl_image_k": k,
        "wl_image_rho_measured": image_rho,
        "wl_image_rho_expected": expected,
        "wl_image_identity_ok": checks["wl_image_rho_identity"],
        "conjugate_projection_on_image": proj,
        "conjugate_projection_checks": checks,
        "repeat_census_clean": repeat_census(z),
        "verdict": "PASS" if all(checks.values()) else "FAIL",
    }


def json_safe(obj):
    """Recursively replace non-finite numbers with None so the output is strict JSON."""
    if isinstance(obj, dict):
        return {k: json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [json_safe(v) for v in obj]
    if isinstance(obj, (bool, np.bool_)):
        return bool(obj)
    if obj is None or isinstance(obj, str):
        return obj
    if isinstance(obj, (int, np.integer)):
        return int(obj)
    if isinstance(obj, (float, np.floating)):
        v = float(obj)
        return v if math.isfinite(v) else None
    return obj


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--self-test", action="store_true",
                    help="run deterministic synthetic estimator checks (no data files)")
    ap.add_argument("--data-dir", help="directory containing the public .iq dumps")
    ap.add_argument("--output", help="write JSON here (default: stdout)")
    a = ap.parse_args(argv)
    # Fail fast, before any work: the --output folder must exist up front so a
    # missing folder is not discovered (and the result lost) at the very end.
    if a.output and not Path(a.output).parent.is_dir():
        ap.error("output folder does not exist: %s" % Path(a.output).parent)
    if a.self_test:
        st = self_test()
        result = {"verdict": st["verdict"], "self_test": st,
                  "limitations": ["synthetic data only", "no real recording was read"]}
    elif a.data_dir:
        files = sorted(Path(a.data_dir).glob("*.iq"))
        if not files:
            ap.error("no .iq files in %s" % a.data_dir)
        # Name the first bad recording (empty or cut mid-sample) on stderr and
        # exit 1 before measuring anything, instead of failing mid-run with an
        # IndexError/ValueError traceback that does not say which file it was.
        for p in files:
            size = p.stat().st_size
            if not size or size % 8:
                sys.stderr.write("%s: %d bytes: not a non-empty whole number of "
                                 "8-byte steps\n" % (p.name, size))
                return 1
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
    text = json.dumps(json_safe(result), indent=2, sort_keys=True, allow_nan=False) + "\n"
    if a.output:
        Path(a.output).write_text(text)
        print("wrote", a.output)
    else:
        sys.stdout.write(text)
    return 0 if result.get("verdict") in ("PASS", "computed") else 1


if __name__ == "__main__":
    sys.exit(main())
