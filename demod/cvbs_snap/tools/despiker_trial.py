# SPDX-License-Identifier: AGPL-3.0-or-later
"""despiker_trial.py — offline trial of the AnalG3N 3-tap median FM click despiker.

The 2026-12-11 ecosystem scan (docs/latency/ECOSYSTEM-SCAN-2026-12-11.md) lists the AnalG3N
outlier-gated 3-tap median despiker as the cheapest click fix (ECOSYSTEM-VERDICT.md, TRY row
"3-tap median despiker (AnalG3N)"; test: "at least +1 dB PSNR at 1-20 clicks/1000, no loss on
clean captures"). This script runs that trial on the committed recordings, no goggles needed.

The despiker (credit: AnalG3N, yi5, codeberg.org/yi5/AnalG3N, GPL-3.0-or-later — reimplemented
here from the published algorithm, not copied) works on the FM discriminator output (the baseband):
it replaces a sample with the median of its 3-tap window only when that sample deviates from the
median by more than a gate, so clean video is left untouched and single-sample +/-pi clicks are
removed. Our current click clamp (fm_ntsc.py / cvbs_snap.c, |d| > 2.6 -> hold last good value) is
the baseline it is compared against.

Method: take a clean recording, run the quadrature discriminator to get the baseband reference,
then for each click rate inject single-sample impulses into the baseband and measure the PSNR of
(a) the clicked baseband, (b) after our hold-last-good clamp, (c) after the 3-tap median despiker,
each against the clean reference. "No loss on clean" is checked by running the despiker on the
untouched reference (it must be bit-identical).

Usage:  python demod/cvbs_snap/tools/despiker_trial.py [recording.iq]
Default recording: demod/data/s8_1.iq (clean single antenna). Needs numpy.
"""
from __future__ import annotations

import os
import sys

import numpy as np

# Reuse the exact discriminator and atan2 fit from the reference decoder so the trial measures
# the despiker, not a different discriminator.
_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.abspath(os.path.join(_HERE, "..", "..", ".."))
sys.path.insert(0, os.path.join(_REPO, "demod"))
from fm_ntsc import _atan2  # noqa: E402  (path set above)


def load_single_iq(path):
    """One committed single-antenna recording -> (I, Q) float32 exactly as stored. DC is NOT
    removed here; the caller (main) removes it per lane, the same way the C does."""
    v = np.fromfile(path, dtype="<i2")
    I = v[0::2].astype(np.float32)
    Q = v[1::2].astype(np.float32)
    return I, Q


def despike_3tap_median(bb, gate):
    """AnalG3N outlier-gated 3-tap median despiker, vectorised.

    For each interior sample s1 with neighbours s0, s2: if |s1 - median(s0,s1,s2)| > gate,
    replace s1 by the median; otherwise keep s1. The two edges are passed through unchanged
    (no window), matching a causal 3-tap that has no left neighbour at the start.
    """
    n = len(bb)
    out = bb.copy()
    if n < 3:
        return out
    s0 = bb[:-2]
    s1 = bb[1:-1]
    s2 = bb[2:]
    # median of three, as the C's median3f: sort, take the middle.
    lo = np.minimum(np.minimum(s0, s1), s2)
    hi = np.maximum(np.maximum(s0, s1), s2)
    med = s0 + s1 + s2 - lo - hi
    dev = np.abs(s1 - med)
    out[1:-1] = np.where(dev > gate, med, s1)
    return out


def hold_last_good(bb, thresh):
    """Our current click clamp (cvbs_snap.c / fm_ntsc.py): |d| > thresh -> hold last good value."""
    n = len(bb)
    click = np.abs(bb) > np.float32(thresh)
    valid_idx = np.where(click, -1, np.arange(n, dtype=np.int64))
    last_valid = np.maximum.accumulate(valid_idx)
    return np.where(last_valid >= 0, bb[np.maximum(last_valid, 0)], np.float32(0.0)).astype(np.float32)


def psnr_db(test, ref):
    """PSNR of test against ref (ref is the clean reference), float32, as dB."""
    err = test.astype(np.float64) - ref.astype(np.float64)
    mse = float(np.mean(err * err))
    if mse <= 0.0:
        return float("inf")
    peak = float(np.max(np.abs(ref)))
    if peak <= 0.0:
        return float("inf")
    return 10.0 * np.log10((peak * peak) / mse)


def inject_clicks(bb, rate_per_1000, rng, amp):
    """Inject single-sample impulses at rate_per_1000 per 1000 samples, alternating sign, then
    wrap the result back to +/-pi. The discriminator output only ever lives in [-pi, pi], so a
    raw impulse can overshoot it; wrapping keeps the synthetic clicks inside that range (issue #72).
    The clean bb is already within [-pi, pi], so the wrap leaves it bit-identical."""
    n = len(bb)
    out = bb.copy()
    n_clicks = max(1, int(round(n * rate_per_1000 / 1000.0)))
    idx = rng.choice(n, size=n_clicks, replace=False)
    signs = rng.choice(np.float32([-1.0, 1.0]), size=n_clicks)
    out[idx] += signs * amp
    out = np.mod(out + np.float32(np.pi), np.float32(2.0 * np.pi)) - np.float32(np.pi)
    return out.astype(np.float32, copy=False)


def main():
    rec = sys.argv[1] if len(sys.argv) > 1 else os.path.join(_REPO, "demod", "data", "s8_1.iq")
    if not os.path.exists(rec):
        print(f"recording not found: {rec}")
        return 2
    I, Q = load_single_iq(rec)
    n_in = min(len(I), len(Q))
    n = n_in - 1
    # DC removal exactly as the reference decoder does per lane (float sum / n_in).
    dc_i = np.float32(int(I[:n_in].sum(dtype=np.int64))) / np.float32(n_in)
    dc_q = np.float32(int(Q[:n_in].sum(dtype=np.int64))) / np.float32(n_in)
    bb = _disc_single_stack(I - dc_i, Q - dc_q, n)
    print(f"recording: {os.path.basename(rec)}  baseband samples: {len(bb)}  "
          f"peak |bb| = {float(np.max(np.abs(bb))):.3f}")

    # "No loss on clean": the despiker must leave the clean reference bit-identical.
    gate = 1.7   # above the real recordings' largest legit 3-tap deviation (1.5512 on s8_6), below a true click's ~3.1 rad
    clean_despiked = despike_3tap_median(bb, gate)
    clean_loss = int(np.count_nonzero(clean_despiked != bb))
    print(f"clean-capture check: despiker(gate={gate}) modified {clean_loss} of {len(bb)} samples "
          f"({'PASS: no loss' if clean_loss == 0 else 'FAIL: loss on clean'})")

    rng = np.random.default_rng(1234)
    # Click amplitude: real FM clicks are large baseband impulses (our clamp fires at |d| > 2.6,
    # and the clean peak here is ~1.9). Use a size clearly above both the clamp threshold and the
    # despiker gate so a genuine click is being removed, not a marginal wiggle.
    amp = 3.0
    print(f"click amplitude: +/-{amp:.3f} (large impulse, above the 2.6 clamp threshold and the gate)")
    print(f"{'clicks/1000':>11} | {'PSNR clicked':>12} | {'PSNR hold':>10} | {'PSNR despiker':>13} | "
          f"{'despiker gain vs clicked':>22} | {'vs hold':>8}")
    print("-" * 95)
    for rate in (1, 5, 10, 20, 50):
        bb_clicked = inject_clicks(bb, rate, rng, amp)
        p_clicked = psnr_db(bb_clicked, bb)
        p_hold = psnr_db(hold_last_good(bb_clicked, 2.6), bb)
        p_despike = psnr_db(despike_3tap_median(bb_clicked, gate), bb)
        gain_clicked = p_despike - p_clicked
        gain_hold = p_despike - p_hold
        print(f"{rate:>11} | {p_clicked:>12.2f} | {p_hold:>10.2f} | {p_despike:>13.2f} | "
              f"{gain_clicked:>+22.2f} | {gain_hold:>+8.2f}")
    print("\nVerdict target (ECOSYSTEM-VERDICT.md): despiker >= +1 dB PSNR at 1-20 clicks/1000, "
          "no loss on clean captures.")
    return 0


def _disc_single_stack(I, Q, n):
    """Quadrature discriminator on pre-DC-removed I/Q arrays (same math as _disc_single)."""
    ai = I[:n]
    aq = Q[:n]
    bi = I[1:n + 1]
    bq = Q[1:n + 1]
    return _atan2(ai * bq - aq * bi, ai * bi + aq * bq)


if __name__ == "__main__":
    raise SystemExit(main())
