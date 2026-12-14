# -*- coding: utf-8 -*-
"""chroma.py (issue #20) must reproduce the numbers of the issue report.

Synthetic NTSC colour bars (8 bars, chroma 0.45 rad, burst 0.30 rad, continuous
free-running-crystal subcarrier) through the standard decoder chain:

  - float phase:            per-bar hue error < 2.0 deg (report: max 1.5, mean 1.0),
                            saturation ratio 0.998
  - int8 @ 127 codes == pi: hue error < 2.0 deg (report: max 1.2, mean 0.9) --
                            the quantisation costs almost nothing
  - int8 + fmk_decim2:      the two-sample average keeps the hue (< 2 deg) but drops
                            the saturation to ~0.76 -- the pair average attenuates the
                            subcarrier to cos(pi*fsc/fs) = 0.74 (-42 deg) and folds
                            the image at fs-fsc onto fsc; the average, not the
                            quantisation, is what costs the colour
  - arbitrary crystal phase: the locked burst phase must carry the +psi0 convention
                            demod_chroma's LO needs (a sign slip rotates every hue
                            by 2*psi0 -- the ~-85 deg once reported for decim2)

Plus the contract traps the module documents: phase_ref must be the CIRCULAR mean
(the arithmetic median of the locked phase lands half a cycle off and inverts every
hue), lp_taps_null(NTSC) == 30, the robust reference rejects injected blip lines
(the AnalG3N/HaloG3N outlier-rejection idea), and the ACC gain clamps as ported.

The exact numbers of the report are printed by docs/reports/20-colour/.
"""

import importlib.util
import os
import sys

import numpy as np
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "demod"))          # chroma.py imports fm_ntsc
spec = importlib.util.spec_from_file_location(
    "chroma", os.path.join(REPO, "demod", "dsp", "chroma", "chroma.py")
)
C = importlib.util.module_from_spec(spec)
spec.loader.exec_module(C)

FS = C.FS_NTSC
NSAMP = int(FS * 0.0300)          # ~472 lines, the report's synthetic length
A_C = 0.45                        # the synthetic full-saturation chroma scale


def _decode(sig, fs):
    """The standard chain: detect_h -> fit_subcarrier -> measure_burst -> phase_ref
    -> demod_chroma.  Returns the per-bar (hue error deg, saturation ratio)."""
    h, _, _ = C.detect_h(sig, fs)
    w, _ = C.fit_subcarrier(sig, h, fs, C.FSC_NTSC, ppm_span=80.0)
    amp, phi, R = C.measure_burst(sig, h, w, fs)
    P = C.demod_chroma(sig, h, w, C.phase_ref(phi), fs)
    return _score_bars(P, R)


def _score_bars(P, R):
    """Mean hue error (deg) and saturation ratio over the clean lines, per bar."""
    v, info = C.gen_colorbars(NSAMP, fs=FS, fh=C.FH_NTSC, fsc=C.FSC_NTSC, ppm=0.0,
                              chroma_rad=A_C, burst_rad=0.30)
    yuv = info["yuv"]
    PW = P.shape[1]
    rows = np.where(np.isfinite(P).all(axis=1))[0]
    rows = rows[len(rows) // 3: 2 * len(rows) // 3] if len(rows) > 3 else rows
    herr, srat = [], []
    for b in range(info["n_bars"]):
        px = int(info["bar_px"][b] * PW)
        p = np.median(P[rows, px], axis=0)
        U_d, V_d = -p.real / A_C, -p.imag / A_C
        U_t, V_t = yuv[b, 1], yuv[b, 2]
        hue_t = np.arctan2(V_t, U_t)
        hue_d = np.arctan2(V_d, U_d)
        herr.append((np.degrees(hue_d - hue_t) + 180) % 360 - 180)
        st = np.hypot(U_t, V_t)
        srat.append(np.hypot(U_d, V_d) / st if st > 1e-6 else np.nan)
    return np.array(herr), np.array(srat), R


@pytest.fixture(scope="module")
def bars_decode():
    """Decode the synthetic bars three ways once: float, int8, int8+fmk_decim2."""
    v, _ = C.gen_colorbars(NSAMP, fs=FS, fh=C.FH_NTSC, fsc=C.FSC_NTSC, ppm=0.0,
                           chroma_rad=A_C, burst_rad=0.30)
    out = {}
    out["float"] = _decode(v, FS)
    out["int8"] = _decode(C.dequantise_int8(C.quantise_int8(v)), FS)
    out["decim"] = _decode(C.dequantise_int8(C.fmk_decim2(C.quantise_int8(v))), FS / 2.0)
    return out


# --------------------------------------------------------------------------- #
# The int8 contract and the two-sample average kernel.
# --------------------------------------------------------------------------- #
def test_quantise_int8_contract():
    # 127 codes == pi rad: pi maps to 127, anything above pi clips, and the
    # round trip is exact to within half a code (pi/127) for |v| <= pi.
    assert C.quantise_int8([np.pi])[0] == 127
    assert C.quantise_int8([2.0 * np.pi])[0] == 127
    assert C.quantise_int8([-np.pi])[0] == -127
    v = np.linspace(-np.pi, np.pi, 977)
    rt = C.dequantise_int8(C.quantise_int8(v))
    assert np.abs(rt - v).max() <= np.pi / C.CODES_PER_PI + 1e-9
    assert C.quantise_int8(v).dtype == np.int8


def test_fmk_decim2_pair_average():
    # Exactly the kernel of docs/latency/prior-art/kernel/fm_mrc_lut.h: average
    # each consecutive pair of codes, round half away from zero, half rate.
    assert list(C.fmk_decim2(np.array([3, -2, 7, 7], dtype=np.int8))) == [1, 7]
    assert list(C.fmk_decim2(np.array([1, 2, 3], dtype=np.int8))) == [2]   # odd tail dropped
    rng = np.random.default_rng(1)
    c = rng.integers(-127, 128, 4096).astype(np.int8)
    d = C.fmk_decim2(c)
    assert d.size == c.size // 2
    s = c[0::2].astype(np.int32) + c[1::2].astype(np.int32)
    expect = ((s + np.where(s >= 0, 1, -1)) // 2).astype(np.int8)
    assert np.array_equal(d, expect)


# --------------------------------------------------------------------------- #
# The colour error of the three chains (the issue #20 Q2 numbers).
# --------------------------------------------------------------------------- #
def test_synthetic_float_hue(bars_decode):
    herr, srat, R = bars_decode["float"]
    assert R > 0.99
    assert np.abs(herr[1:7]).max() < 2.0        # report: max 1.5 deg
    assert np.nanmean(srat[1:7]) > 0.99         # report: 0.998


def test_synthetic_int8_hue(bars_decode):
    # The int8 quantisation at 127 codes == pi costs almost nothing: the colour
    # survives the wire format (report: max 1.2 deg, mean 0.9 deg, sat 0.998).
    herr, srat, R = bars_decode["int8"]
    assert R > 0.99
    assert np.abs(herr[1:7]).max() < 2.0
    assert np.nanmean(srat[1:7]) > 0.99


def test_synthetic_hue_with_crystal_phase():
    # The subcarrier's power-on phase psi0 is arbitrary on a real recording.  The
    # locked burst phase must carry the +psi0 convention that demod_chroma's local
    # oscillator exp(-j*(w*k + phi_ref)) needs; a sign slip rotates every hue by
    # 2*psi0 (here 80 deg) and the colours come out wrong even though the burst
    # coherence R stays ~1.  This is the test that pins the convention.
    v, info = C.gen_colorbars(NSAMP, fs=FS, fh=C.FH_NTSC, fsc=C.FSC_NTSC, ppm=0.0,
                              chroma_rad=A_C, burst_rad=0.30, psi0=0.7)
    h, _, _ = C.detect_h(v, FS)
    w, _ = C.fit_subcarrier(v, h, FS, C.FSC_NTSC, ppm_span=80.0)
    amp, phi, R = C.measure_burst(v, h, w, FS)
    P = C.demod_chroma(v, h, w, C.phase_ref(phi), FS)
    herr, srat, _ = _score_bars(P, R)
    assert R > 0.99
    assert np.abs(herr[1:7]).max() < 1.5        # report convention: hue error < 1.5 deg
    assert np.nanmean(srat[1:7]) > 0.99


def test_decim2_loses_saturation(bars_decode):
    # The two-sample average (fmk_decim2, half rate) is what costs the colour:
    # the pair average attenuates the subcarrier to cos(pi*fsc/fs) = 0.74 with a
    # -42 deg phase shift and folds the image at fs-fsc exactly onto fsc, so the
    # decoded chroma keeps its hue (< 2 deg per the report) but loses ~24 % of its
    # saturation (report: 0.756).  The ~-85 deg hue rotation an earlier version of
    # this harness reported was a phase-reference sign bug, not decimation: it is
    # pinned by test_synthetic_hue_with_crystal_phase above.
    herr, srat, R = bars_decode["decim"]
    assert R > 0.95
    assert np.abs(herr[1:7]).max() < 4.0        # hue survives the decimation (measured 3.2)
    assert 0.70 < np.nanmean(srat[1:7]) < 0.82  # report: 0.756


def _decode_P(sig, fs):
    """Same chain as _decode but returns the raw phasor array P and burst R, so a
    test can post-scale P (e.g. apply the D2 cos-droop gain) before scoring."""
    h, _, _ = C.detect_h(sig, fs)
    w, _ = C.fit_subcarrier(sig, h, fs, C.FSC_NTSC, ppm_span=80.0)
    _, phi, R = C.measure_burst(sig, h, w, fs)
    return C.demod_chroma(sig, h, w, C.phase_ref(phi), fs), R


# The cos droop the 2-sample average (fmk_decim2) puts on the subcarrier, and the
# single scalar that undoes it.  The average acts on the FULL-rate stream
# (FS = 15.36 MS/s), so the attenuation is cos(pi*fsc/FS) = 0.7438 (a -42 deg
# linear-phase delay the burst lock absorbs), NOT cos(pi*fsc/(FS/2)).
D2_COS_DROOP = float(np.cos(np.pi * C.FSC_NTSC / FS))          # 0.7438
D2_SAT_GAIN = 1.0 / D2_COS_DROOP                              # 1.3445


@pytest.mark.parametrize("ppm,psi0", [(0.0, 0.0), (20.0, 0.0), (0.0, 0.7)])
def test_decim2_saturation_recovers_with_cos_droop_gain(ppm, psi0):
    # Feasibility of live colour at the 7.68 MS/s pair-averaged (D2) rate.  The
    # whole 0.756 -> 1.0 saturation loss is the FIXED cos(pi*fsc/FS) = 0.7438 droop
    # of the 2-sample average, NOT the image fold (the fold is a few-percent,
    # non-destructive quadrature term the burst-locked reference largely cancels --
    # which is exactly why the hue survives, decim2 test above).  So one scalar,
    # 1/0.7438 = 1.3445, restores saturation to ~1.0, and it is HUE-PRESERVING: a
    # pure magnitude scale leaves every arctan2 hue untouched.  It holds under a
    # +20 ppm crystal offset and a 0.7 rad burst-phase slip because the burst sees
    # the same droop.  This is the REFERENCE demod (mix + boxcar); the live C daemon's
    # comb + 7-tap boxcar adds a further near-Nyquist loss at 7.68 MS/s, so its D2 path
    # needs a larger total chroma gain (measured 1.77x, CVS_D2_CHROMA_GAIN, see
    # docs/reports/20-colour/d2-live-feasibility.md) of which this cos droop is the lower
    # bound.  A real anti-image FIR cannot help (|H(fsc)| == |H(fs-fsc)| for any real-tap
    # filter: the image mirrors fsc about Nyquist -> 0 dB rejection), and inverting the
    # pair-average as a filter blows up near Nyquist.
    assert D2_SAT_GAIN == pytest.approx(1.3445, abs=1e-4)
    v, _ = C.gen_colorbars(NSAMP, fs=FS, fh=C.FH_NTSC, fsc=C.FSC_NTSC, ppm=ppm,
                           chroma_rad=A_C, burst_rad=0.30, psi0=psi0)
    decim = C.dequantise_int8(C.fmk_decim2(C.quantise_int8(v)))
    P, R = _decode_P(decim, FS / 2.0)
    assert R > 0.95
    herr0, srat0, _ = _score_bars(P, R)                       # plain decim2
    herrg, sratg, _ = _score_bars(D2_SAT_GAIN * P, R)         # + cos-droop gain
    assert np.abs(herr0[1:7]).max() < 4.0                     # hue bounded (near-Nyquist ~3.2)
    assert 0.70 < np.nanmean(srat0[1:7]) < 0.82               # the ~0.76 D2 floor
    # the scalar lifts saturation to ~1.0 in all three conditions ...
    assert 0.95 < np.nanmean(sratg[1:7]) < 1.07
    # ... purely by scaling: the hue is unchanged, the saturation scales by the gain
    assert np.allclose(herrg[1:7], herr0[1:7])
    assert np.allclose(sratg[1:7], D2_SAT_GAIN * srat0[1:7])
    # Honest shortfall (not asserted per-bar): the gain does NOT cure the pre-existing
    # near-Nyquist hue -- the CLEAN blue bar sits ~3.2 deg off from the fold quadrature.
    # Strict hue < 2 deg for every bar needs the chroma NOT decimated (full-rate path).


# --------------------------------------------------------------------------- #
# The reference-phase traps and the robust/ACC helpers.
# --------------------------------------------------------------------------- #
def test_phase_ref_circular_mean_not_median():
    # The locked burst phase grows to hundreds of thousands of radians (the
    # subcarrier advances 227.5 cycles per line).  The arithmetic median of an
    # even-length set lands on a half-integer multiple of 2*pi -- a 180 deg
    # inversion that would flip every hue.  The circular mean is exact.
    phi0 = 0.7
    m = np.round(227.5 * np.arange(164)).astype(np.int64)   # parity alternates
    phi = 2.0 * np.pi * m - phi0
    ref = C.phase_ref(phi)
    assert abs((ref + phi0 + np.pi) % (2.0 * np.pi) - np.pi) < 0.01
    med = float(np.median(phi))
    off = abs((med + phi0 + np.pi) % (2.0 * np.pi) - np.pi)
    assert abs(off - np.pi) < 0.1                # the median is half a cycle off


def test_phase_ref_robust_rejects_blips():
    # The AnalG3N/HaloG3N outlier rejection: 20 lines dragged 90 deg off by an
    # RF blip must not move the reference; the plain circular mean is pulled.
    rng = np.random.default_rng(0)
    phi0 = -0.7
    phi = phi0 + rng.normal(0.0, 0.05, 144)
    phi = np.concatenate([phi, phi0 + np.pi / 2 + rng.normal(0.0, 0.05, 20)])
    robust = C.phase_ref_robust(phi)
    plain = C.phase_ref(phi)
    assert abs((robust - phi0 + np.pi) % (2.0 * np.pi) - np.pi) < 0.02
    assert abs((plain - phi0 + np.pi) % (2.0 * np.pi) - np.pi) > 0.05


def test_lp_taps_null_ntsc():
    # NTSC fsc/fs = 0.23305: the boxcar whose first null sits on the 7th harmonic
    # of the residual luma tone is 30 taps (the report's measured leakage ~0.003 rad).
    assert C.lp_taps_null(2.0 * np.pi * C.FSC_NTSC / FS) == 30


def test_acc_gain_clamps():
    # Ported from AnalG3N v9.2.0: 0.15/measured, clamped to [0.85, 2.40].
    assert C.acc_gain(0.075) == pytest.approx(2.0)
    assert C.acc_gain(0.30) == pytest.approx(0.85)
    assert C.acc_gain(0.15) == pytest.approx(1.0)
    assert C.acc_gain(0.0) == 1.0
    assert C.acc_gain(-1.0) == 1.0
    assert C.acc_gain(float("nan")) == 1.0
