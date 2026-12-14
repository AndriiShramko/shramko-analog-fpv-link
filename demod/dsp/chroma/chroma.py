#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# -*- coding: utf-8 -*-
"""
chroma.py -- offline NTSC/PAL colour prototype for issue #20 (shramko-analog-fpv-link).

Answers, with numbers, the four questions in the issue:

  1. Is the colour burst visible in the demod/data recordings after the FM
     discriminator at 15.36 MS/s, and with what SNR?            -> measure_burst()
  2. On synthetic colour bars FM-modulated with our levels, what is the colour
     error (hue / saturation / deltaE) after a standard decoder, (a) from float
     phase, (b) after int8 quantisation at 127 codes == pi, (c) after the
     two-sample average (fmk_decim2)?                           -> run_experiment()
  3. The cheapest fix if colour does not survive.               -> report
  4. A chroma decoder on the A55: cost per line and the delay.  -> report

Signal model (confirmed against demod/stream/stream_ph.h and the M7 kernel
docs/latency/prior-art/kernel/fm_mrc_lut.h): the radio core sends the FM phase
increment arg(z[k]*conj(z[k-1])) -- exactly what demod/fm_ntsc.py's discriminator
computes -- as one signed byte per sample, quantised so PH_CODES_PER_PI (127)
codes == pi rad.  The composite video therefore *is* the phase increment, in
rad/sample, at the measured VTX levels (sync tip -1.25, blanking -0.27, black
-0.17, white +1.30).  "Two-sample average" is fmk_decim2(): the int8 codes are
averaged in pairs and the result runs at half rate (7.68 MS/s) -- a cheap 2:1
decimation that is *not* a half-band filter, so it both attenuates and aliases
the colour subcarrier.

The colour subcarrier is a free-running crystal: its phase is continuous in
absolute sample time (psi[k] = w*k + phi0), not reset per line.  A nominal
frequency compensation therefore smears over a few hundred lines unless w is
estimated from the signal; fit_subcarrier() does that from the burst and reaches
a burst-phase coherence R = 0.994 on the clean single-antenna recordings
(s8_1/s8_6, +20 ppm above the nominal subcarrier).

The subcarrier tracking here (fit_subcarrier, an offline grid search over the
whole recording) is the offline-optimal form of the same physics that two
real-time decoders implement causally: AnalG3N v9.2.0 estimates the per-line
phase advance from consecutive burst pairs and rotates every line before its
280-line coherent sum (sdr/fm_cvbs_demod.c, "280-line coherent frame color
burst lock"), and free-visor averages burst vectors over a +/-12-line local
window.  The equivalence and the full comparison are in
docs/latency/ECOSYSTEM-DEEPDIVE-1211.md, section 3.

Everything is numpy, float32/float64, no libc, so the same arithmetic can be
ported to the A55 (and the C oracle) line for line.  Readable before fast.
"""
from __future__ import annotations

import numpy as np

# --- the measured VTX levels, rad/sample (gen_ntsc_fm.py header) ----------------
TIP, BLANK, BLACK, WHITE = -1.25, -0.27, -0.17, 1.30
CODES_PER_PI = 127                 # PH_CODES_PER_PI (stream_ph.h / FM-S8 contract)

FS_NTSC = 15.36e6
FH_NTSC = 15734.2657
FSC_NTSC = 3579545.45              # 227.5 * FH_NTSC
FS_PAL = 15.36e6
FH_PAL = 15625.0
FSC_PAL = 4433618.75

# Burst window after the H-sync edge, in microseconds.  Measured on s8_1/s8_6 the
# burst energy sits at +5.5..+7.8 us (peak ~ +6.5 us); the owner quotes 5.3..7.8.
BURST_US = (5.4, 7.8)
# Burst AMPLITUDE window: the flat top only.  Measured on s8_1/s8_6 (|LO-locked mean|,
# 0.2 us steps) the envelope rises 5.4..5.8 us, is flat ~0.26 rad over 5.8..7.8 us and
# falls by 8.2 us; a Goertzel over BURST_US includes the rising edge and reads ~10 %
# low (0.237 vs 0.26 rad), which inflates every burst-referenced saturation by ~11 %.
BURST_AMP_US = (5.9, 7.6)
# Active video start (us after the H-sync edge) and duration, NTSC.
ACT_US = (9.5, 52.6)


# --------------------------------------------------------------------------- #
# int8 contract (stream_ph.h): codes_per_pi codes == pi rad, round half away.
# --------------------------------------------------------------------------- #
def quantise_int8(v):
    """The M7 output contract: round(v * 127 / pi), clip to [-127, 127], int8."""
    q = np.round(np.asarray(v, dtype=np.float64) * (CODES_PER_PI / np.pi))
    return np.clip(q, -CODES_PER_PI, CODES_PER_PI).astype(np.int8)


def dequantise_int8(c):
    """The consumer side: int8 code -> phase increment in rad/sample."""
    return np.asarray(c, dtype=np.float64) * (np.pi / CODES_PER_PI)


def fmk_decim2(codes):
    """Exactly docs/latency/prior-art/kernel/fm_mrc_lut.h fmk_decim2(): average each
    consecutive pair of int8 codes (round half away from zero), output half rate.
    This is the 'two-sample average' kernel variant the issue asks about."""
    c = np.asarray(codes, dtype=np.int32)
    m = c.size // 2
    s = c[0:2 * m:2] + c[1:2 * m + 1:2]
    return ((s + np.where(s >= 0, 1, -1)) // 2).astype(np.int8)


# --------------------------------------------------------------------------- #
# Synthetic colour bars with a real colour subcarrier and burst.
# --------------------------------------------------------------------------- #
# BT.601 colour-difference scaling (the consistent analog pair):
#   U = 0.564*(B-Y), V = 0.713*(R-Y);  inverse  R=Y+1.402V, G=Y-0.344U-0.714V, B=Y+1.772U.
_KU, _KV = 0.564, 0.713


def rgb_to_yuv(rgb):
    """rgb: (..., 3) in [0,1] -> (Y, U, V) with the BT.601 scaling above."""
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    y = 0.299 * r + 0.587 * g + 0.114 * b
    u = _KU * (b - y)
    v = _KV * (r - y)
    return y, u, v


def yuv_to_rgb(y, u, v):
    r = y + 1.402 * v
    g = y - 0.344 * u - 0.714 * v
    b = y + 1.772 * u
    return np.stack([r, g, b], axis=-1)


# The eight classic bars (SMPTE-ish order), full saturation, plus the luma they carry.
BAR_RGB = np.array([
    [1.00, 1.00, 1.00],   # white
    [1.00, 1.00, 0.00],   # yellow
    [0.00, 1.00, 1.00],   # cyan
    [0.00, 1.00, 0.00],   # green
    [1.00, 0.00, 1.00],   # magenta
    [1.00, 0.00, 0.00],   # red
    [0.00, 0.00, 1.00],   # blue
    [0.00, 0.00, 0.00],   # black
], dtype=np.float64)
BAR_NAMES = ["white", "yellow", "cyan", "green", "magenta", "red", "blue", "black"]


def gen_colorbars(nsamp, fs=FS_NTSC, fh=FH_NTSC, fsc=FSC_NTSC, ppm=0.0, start_line=0.0,
                  chroma_rad=0.45, burst_rad=0.30, n_bars=8, seed=0, psi0=0.0,
                  ntsc_levels=False):
    """Synthetic NTSC/PAL colour-bar composite video as FM phase increments (rad/sample).

    Returns (v, info) where v is float64 phase increments and info carries the ground
    truth (line length L in samples, the subcarrier advance w, the per-bar Y/U/V and the
    sample window of each bar on an active line) so the decoder output can be scored.

    The composite video is built exactly like the luma-only reference generator
    (gen_ntsc_fm.py): H sync 4.7 us at TIP, blanking elsewhere, the 5-tap binomial band
    limit, then the colour subcarrier and burst are added on the active line.  The colour
    subcarrier phase is continuous in absolute sample time (psi[k] = w*k), the free-running
    crystal model confirmed on the real recordings.

    ntsc_levels=True replaces chroma_rad/burst_rad by the SMPTE 170M levels relative to
    the luma span: burst 20 IRE, U_ntsc = 0.925*0.492*(B-Y), V_ntsc = 0.925*0.877*(R-Y)
    with 100 IRE = WHITE - BLANK.  That is the signal uv_from_phasor() is scaled for.
    """
    L = fs / (fh * (1.0 + ppm * 1e-6))          # samples per line
    w = 2.0 * np.pi * fsc / fs                  # subcarrier advance, rad/sample
    us = fs / 1e6

    k = np.arange(nsamp, dtype=np.float64) + start_line * L
    ln = np.floor(k / L).astype(np.int64)       # absolute line index
    u = k - ln * L                              # samples into the line
    uu = u / us                                 # us into the line

    v = np.full(nsamp, BLANK, dtype=np.float64)
    # H sync pulse (first 4.7 us of every line) and the vertical-interval broad pulses.
    v[uu < 4.7] = TIP

    # Active video window: ACT_US, split into n_bars equal bars.
    a0, ad = ACT_US
    bar_w = ad / n_bars
    act = (uu >= a0) & (uu < a0 + ad)
    blk = np.floor((uu - a0) / bar_w).astype(np.int64)
    blk = np.clip(blk, 0, n_bars - 1)

    # Per-bar Y/U/V from the classic bar colours.
    y_bar, u_bar, v_bar = rgb_to_yuv(BAR_RGB[:n_bars])
    # Luma: map the bar's BT.601 Y (0..1) onto the measured black..white levels.
    luma = BLACK + (WHITE - BLACK) * y_bar[blk]
    v[act] = luma[act]

    # Band limit on the luma+sync only: the same 5-tap binomial (~0.2 us rise) the
    # reference generator uses.  mode='same' is zero-phase for this symmetric kernel and
    # keeps the length, so no crop is needed and the time base is preserved.
    vf = np.convolve(v, np.array([1, 4, 6, 4, 1]) / 16.0, mode="same")

    # The colour subcarrier and burst are added AFTER the band limit, at full amplitude:
    # the real VTX/RXDFE chain passes 3.58 MHz (the burst is clearly visible in the
    # demod/data recordings), so the 5-tap binomial is only the luma rise-time model and
    # must not attenuate the chroma.  Continuous absolute phase psi = w*k + psi0
    # (free-running crystal at an arbitrary power-on phase psi0), the model confirmed
    # on the real recordings.
    # SMPTE 170M: burst at 180 deg on the B-Y axis, V leads U; demod gives U = -Re P, V = -Im P.
    psi = w * k + psi0
    if ntsc_levels:
        ire100 = WHITE - BLANK
        burst_rad = ire100 * NTSC_BURST_IRE / 100.0
        cu = ire100 * (1.0 - NTSC_SETUP) * _NTSC_KU / _KU      # BT.601 U -> NTSC U, in rad
        cv = ire100 * (1.0 - NTSC_SETUP) * _NTSC_KV / _KV
        chroma = cu * u_bar[blk] * np.cos(psi) - cv * v_bar[blk] * np.sin(psi)
    else:
        chroma = chroma_rad * (u_bar[blk] * np.cos(psi) - v_bar[blk] * np.sin(psi))
    vf[act] += chroma[act]
    # Colour burst in the back porch (BURST_US), a fixed reference tone at the cos axis.
    b0, b1 = BURST_US
    burst = (uu >= b0) & (uu < b1)
    vf[burst] -= burst_rad * np.cos(psi[burst])

    info = {
        "L": L, "w": w, "fs": fs, "n_bars": n_bars, "bar_w_us": bar_w, "psi0": psi0,
        "yuv": np.stack([y_bar, u_bar, v_bar], axis=-1),
        "bar_px": (np.arange(n_bars) + 0.5) * bar_w / ad,   # bar centre as a 0..1 fraction
    }
    return vf, info


# --------------------------------------------------------------------------- #
# The decoder.  Reuses demod/fm_ntsc.py's sync primitives so the line geometry is
# identical to the luma path; the colour part is new.
# --------------------------------------------------------------------------- #
def detect_h(v, fs):
    """H-sync positions of a phase-increment / discriminator stream, using exactly the
    fm_ntsc.py primitives (boxcar -> percentile threshold -> pulse detection -> classify),
    so the line geometry matches the luma path.  v is the float rad/sample stream."""
    from fm_ntsc import (_boxcar, _pct2, _detect_pulses, _classify, _round_i, _window_mean, _median)
    v = np.asarray(v, dtype=np.float32)
    n = len(v)
    s = _boxcar(v, _round_i(np.float32(fs) * np.float32(1e-6)))
    tip0, med = _pct2(s, n, 1.5, 50.0)
    thr = tip0 + np.float32(0.3) * (med - tip0)
    pos, w = _detect_pulses(s, n, thr)
    h_pos, _, _, _ = _classify(pos, w, np.float32(fs))
    # refine the threshold from the H-pulse tip vs the back porch, as fm_ntsc does
    us = np.float32(fs) * np.float32(1e-6)
    nl = min(len(h_pos), 1024)
    tmp = np.empty(nl, dtype=np.float32); tmpb = np.empty(nl, dtype=np.float32)
    for i in range(nl):
        p = int(h_pos[i])
        if p + int(np.float32(8.6) * us) >= n:
            break
        tmp[i] = _window_mean(v, p + int(np.float32(1.0) * us), p + int(np.float32(3.5) * us))
        tmpb[i] = _window_mean(v, p + int(np.float32(5.6) * us), p + int(np.float32(8.6) * us))
        nl = i + 1
    tip = _median(tmp[:nl]); blank = _median(tmpb[:nl])
    thr2 = np.float32(0.5) * (tip + blank)
    pos2, w2 = _detect_pulses(s, n, thr2)
    h2, _, _, _ = _classify(pos2, w2, np.float32(fs))
    return h2.astype(np.float64), float(tip), float(blank)


def _goertzel(x, w):
    """Amplitude and phase of x at per-sample angular frequency w (window-local)."""
    k = np.arange(len(x), dtype=np.float64)
    re = np.sum(x * np.cos(w * k))
    im = np.sum(x * np.sin(w * k))
    return 2.0 * np.sqrt(re * re + im * im) / len(x), np.arctan2(im, re)


def _circstd(ph):
    r = np.abs(np.mean(np.exp(1j * ph)))
    return float(np.degrees(np.sqrt(-2.0 * np.log(max(r, 1e-12)))))


def fit_subcarrier(d, h_pos, fs, fsc_nom, ppm_span=200.0):
    """Estimate the subcarrier advance w (rad/sample) from the burst coherence.

    The burst is a free-running-crystal tone, so its phase is w*k + phi0 in absolute
    sample time.  A nominal-frequency compensation smears over a few hundred lines
    unless w is right.  For each candidate w we measure the per-line burst phase with a
    window-local Goertzel and *lock* it by adding back w*(absolute window start) -- the
    raw window-local vector would otherwise rotate ~227.5 cycles/line and cancel.  The
    locked phase is constant only when w matches the signal, so the mean resultant length
    of exp(j*locked) peaks at the true w.  Returns (w, R).
    """
    d = np.asarray(d, dtype=np.float64)
    n = len(d)
    us = fs / 1e6
    i0 = int(BURST_US[0] * us)
    i1 = int(BURST_US[1] * us)
    kk = np.arange(i1 - i0, dtype=np.float64)
    w_nom = 2.0 * np.pi * fsc_nom / fs
    best_w, best_R = w_nom, -1.0
    for ppm in np.linspace(-ppm_span, ppm_span, 401):
        w = 2.0 * np.pi * fsc_nom * (1.0 + ppm * 1e-6) / fs
        cs, sn = np.cos(w * kk), np.sin(w * kk)
        locked = []
        for p in h_pos:
            pi = int(p)
            if pi + i1 + 2 >= n:
                break
            x = d[pi + i0: pi + i1]
            re = np.sum(x * cs); im = np.sum(x * sn)
            # lock: remove the continuous subcarrier rotation at the absolute position
            locked.append(np.arctan2(im, re) + w * (pi + i0))
        if len(locked) < 20:
            continue
        R = float(np.abs(np.mean(np.exp(1j * np.array(locked)))))
        if R > best_R:
            best_R, best_w = R, w
    return best_w, best_R


def measure_burst(d, h_pos, w, fs):
    """Per-line burst amplitude and phase-locked phase on the real recordings.

    Returns (amp, phi_locked, R) where phi_locked is the subcarrier phase at absolute
    sample 0 (the +psi0 convention demod_chroma's local oscillator exp(-j*(w*k + phi_ref))
    needs), and R is its mean resultant length (1.0 = perfectly coherent).

    Sign convention: the window-local Goertzel correlates with exp(+j*w*k), so for a
    burst cos(w*k + psi0) starting at absolute position P = sync_pos + burst start its
    raw phase is ph = -(w*P + psi0).  The locked phase is therefore -(ph + w*P) = +psi0
    (mod 2*pi); adding w*P with the wrong sign would rotate every decoded hue by
    2*psi0 -- invisible on the psi0 = 0 synthetic bars, fatal on a real recording whose
    power-on phase is arbitrary.  tests/test_chroma.py pins this with psi0 = 0.7.
    """
    d = np.asarray(d, dtype=np.float64)
    n = len(d)
    us = fs / 1e6
    i0 = int(BURST_US[0] * us)
    i1 = int(BURST_US[1] * us)
    kk = np.arange(i1 - i0, dtype=np.float64)
    cs, sn = np.cos(w * kk), np.sin(w * kk)
    j0 = int(BURST_AMP_US[0] * us)
    j1 = int(BURST_AMP_US[1] * us)
    amp, phi, pos = [], [], []
    for p in h_pos:
        pi = int(p)
        if pi + i1 + 2 >= n:
            break
        x = d[pi + i0: pi + i1]
        _, ph = _goertzel(x, w)
        a, _ = _goertzel(d[pi + j0: pi + j1], w)    # amplitude from the flat top only
        amp.append(a)
        # lock to the continuous subcarrier: -(raw phase + w*absolute position) = +psi0
        phi.append(-(ph + w * (pi + i0)))
        pos.append(pi)
    amp = np.array(amp); phi = np.array(phi)
    R = float(np.abs(np.mean(np.exp(1j * phi))))
    return amp, phi, R


def phase_ref(phi):
    """The constant colour reference for the synchronous demodulator: the CIRCULAR mean of
    the per-line locked burst phase from measure_burst.

    np.median of the raw locked phase is wrong.  measure_burst locks each line to the
    subcarrier phase at absolute sample 0, so the locked values grow to hundreds of
    thousands of radians (the subcarrier advances ~227.5 cycles/line).  Their arithmetic
    median lands on an arbitrary point -- with an even line count it falls on a
    half-integer multiple of 2*pi, a half-cycle (180 deg) off the true reference, which
    would invert every hue.  The circular mean (mean of the unit vectors) is the coherent
    average and is what exp(-j*phi_ref) in demod_chroma needs.
    """
    phi = np.asarray(phi, dtype=np.float64)
    return float(np.angle(np.mean(np.exp(1j * phi))))


def phase_ref_robust(phi, reject_deg=60.0):
    """The colour reference with outlier rejection: circular mean, drop the lines
    more than `reject_deg` off it, circular mean again.

    Ported idea from AnalG3N v9.2.0 (sdr/fm_cvbs_demod.c, "Outlier rejection
    (adapted from HaloG3N)"): one RF blip must not drag the burst average of a
    whole strip.  AnalG3N splits the lines into even/odd parity groups because a
    PAL burst swings +-90 deg per line; for the offline NTSC reference one
    coherent mean is enough.  Returns the circular mean of the kept lines."""
    phi = np.asarray(phi, dtype=np.float64)
    if phi.size == 0:
        return phase_ref(phi)
    ref = phase_ref(phi)
    dev = np.abs((phi - ref + np.pi) % (2.0 * np.pi) - np.pi)
    keep = dev <= np.radians(reject_deg)
    if int(keep.sum()) >= max(8, phi.size // 4):
        ref = phase_ref(phi[keep])
    return ref


def acc_gain(measured_amp, nominal=0.15, lo=0.85, hi=2.40):
    """Automatic Color Control gain, ported from AnalG3N v9.2.0
    (sdr/fm_cvbs_demod.c, the ACC block): normalise the chroma gain by the
    measured burst amplitude (nominal 0.15 of the 100-IRE span), clamped to
    [lo, hi].  It compensates the RF/video filter rolloff at the subcarrier so
    the saturation does not pump with signal strength.  Apply it to the
    demodulated phasor per line: P * acc_gain(amp_line)."""
    if not np.isfinite(measured_amp) or measured_amp <= 0.0:
        return 1.0
    return float(np.clip(nominal / measured_amp, lo, hi))


# SMPTE 170M (NTSC-M) levels for the burst-referenced chroma scale.  In units of
# 100 IRE (blanking to reference white) the burst is 20 IRE peak (40 IRE p-p) on the
# -(B-Y) axis and the chroma is U_ntsc = 0.925*0.492*(B-Y), V_ntsc = 0.925*0.877*(R-Y)
# (0.925: the 7.5 IRE setup, which the VTX levels show: black sits 0.10 rad, ~6.4 %,
# above blanking).  BT.601 wants U = 0.564*(B-Y), V = 0.713*(R-Y), so U and V need
# DIFFERENT gains from the NTSC phasor: 0.564/0.492 = 1.146 and 0.713/0.877 = 0.813.
NTSC_BURST_IRE = 20.0
NTSC_SETUP = 0.075
_NTSC_KU, _NTSC_KV = 0.492, 0.877


def uv_from_phasor(P, burst_amp, setup=NTSC_SETUP):
    """BT.601 (U, V) from demod_chroma's phasor P, scaled by the measured burst.

    The burst amplitude (rad) fixes the chroma scale: rad per 100 IRE = burst_amp *
    100 / NTSC_BURST_IRE, and one unit of Y (black..white) is (1 - setup) of that.
    The NTSC phasor carries U and V with the 0.492 / 0.877 weights, so each axis is
    converted to the BT.601 0.564 / 0.713 weights separately.  Burst on -U (SMPTE
    170M): U = -Re P, V = -Im P before scaling.

    An earlier renderer divided both axes by 1.5 * burst_amp -- the ratio of the
    synthetic model gen_colorbars(chroma_rad=0.45, burst_rad=0.30) with BT.601 weights,
    not of a real NTSC signal -- which over-amplified U by 2.7x and V by 3.8x on real
    recordings and turned a small camera colour cast into a strong green/teal one."""
    span = burst_amp * (100.0 / NTSC_BURST_IRE) * (1.0 - setup)   # rad per unit of Y
    U = -np.real(P) / span * (_KU / _NTSC_KU)
    V = -np.imag(P) / span * (_KV / _NTSC_KV)
    return U, V


def lp_taps_null(w, target=30):
    """Boxcar length whose first null sits on the residual luma tone at per-sample
    frequency w.  A centered N-tap boxcar has |H(f)| = |sin(pi f N) / (N sin(pi f))|, zero
    whenever f*N is a non-zero integer; with f = w/(2*pi) cycles/sample the nearest such N
    to `target` nulls the leaked luma (the DC-in-a-bar luma lands at -fsc after mixing).
    For NTSC fsc/fs = 0.23305, so N = 30 puts the null on the 7th harmonic -- measured
    leakage drops to ~0.003 rad.  Returns an odd-ish int >= 3."""
    f = w / (2.0 * np.pi)
    if f <= 0:
        return target
    k = max(1, int(round(target * f)))
    return max(3, int(round(k / f)))


def demod_chroma(d, h_pos, w, phi_ref, fs, lp_taps=None):
    """Synchronous chroma demodulator: per-line I/Q at the pixel centres.

    Mixes the active video by exp(-j*(w*k + phi_ref)) and low-passes it (a boxcar whose
    length nulls the residual luma tone at -fsc -- lp_taps_null(w) by default), then samples
    the complex phasor at W pixel centres per line exactly like the luma renderer.  Returns
    P, a (nlines, W) complex array of chroma phasors (I - j*Q scaled by the chroma amplitude).
    """
    from fm_ntsc import W as PW                          # reuse the pixel grid
    d = np.asarray(d, dtype=np.float64)
    n = len(d)
    us = fs / 1e6
    a0, ad = ACT_US
    step = (ad * us) / PW
    if lp_taps is None:
        lp_taps = lp_taps_null(w)
    # Mixed signal over the whole buffer, then a boxcar low-pass.
    kk = np.arange(n, dtype=np.float64)
    mixed = d * np.exp(-1j * (w * kk + phi_ref))
    lp = _boxcar_lp(mixed, lp_taps)
    P = np.full((len(h_pos), PW), np.nan, dtype=np.complex128)
    for i, p in enumerate(h_pos):
        pi = int(p)
        if pi + int(a0 * us) + int(ad * us) + 2 >= n:
            continue
        xs = np.arange(PW, dtype=np.float64)
        pos = pi + a0 * us + xs * step
        i0 = pos.astype(np.int64)
        f0 = pos - i0.astype(np.float64)
        c0 = lp[i0] + f0 * (lp[i0 + 1] - lp[i0])
        P[i] = 2.0 * c0
    return P


def _boxcar_lp(x, taps):
    """Centered boxcar low-pass of a complex array (float64), edges clamped."""
    taps = max(1, int(taps))
    n = len(x)
    if taps == 1 or n < 2 * taps + 2:
        return x.copy()
    h = taps // 2
    cs = np.concatenate(([0.0 + 0j], np.cumsum(x)))
    k0, k1 = h, n - (taps - h)
    ks = np.arange(k0, k1 + 1)
    acc = cs[ks - h + taps] - cs[ks - h]
    out = np.empty(n, dtype=np.complex128)
    out[k0:k1 + 1] = acc / taps
    out[:k0] = out[k0]
    out[k1 + 1:] = out[k1]
    return out