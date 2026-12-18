#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
fm_ntsc.py — the readable numpy reference decoder for analog-FPV FM/CVBS (NTSC / PAL).

A stage-for-stage port of the C oracle `demod/cvbs_snap/cvbs_snap.c`
(`cvbs_snap_decode_i16`), so the two agree on the five goggles recordings in
`demod/data/` (formats and expected numbers: `demod/data/README.md`). The C is
freestanding and tuned for the goggles' processors; this port is the test oracle and
the way for a signal-processing contributor to read and experiment in an afternoon
(issue #23). Readable before fast: the C's float32 arithmetic and its exact edge
behaviours (median = sorted[n//2], round = trunc(x +- 0.5), boxcar edges, the
histogram percentile scan, the C's own atan2 fit) are reproduced on purpose.

Pipeline, as in the C: DC of the chosen lane(s) and the diversity probe; FM
discriminator (quadrature, or post-detection MRC combine) + click clamp; sample-rate
detection by pulse classification at 7.68 / 15.36 / 30.72 MSPS; sync levels from the
H pulses; line numbers from the first broad V-sync pulse with the field-parity
fraction removed; the per-line quality gate; video low-pass + half-subcarrier chroma
notch; and a TBC-style level/gain clamp from the median of the +-4 neighbouring lines.
Each snapshot is decoded on its own; only the persistent field carries over.

CLI (the same contract as `demod/data/decode_data.c`):

    python demod/fm_ntsc.py out.pgm file.iq single|pair [file2.iq single|pair ...]
                            [--lane 0|1|mrc|div] [--fs-auto]

The printed summary has the same fields as `decode_data`; the PGM is the 640x240
grey field. Dependencies: numpy.
"""
from __future__ import annotations

import argparse
import sys

import numpy as np

# --- constants, exactly as in cvbs_snap.c --------------------------------------
PI = np.float32(3.14159265358979)
HALF_PI = np.float32(1.57079632679489)
MAX_PULSES = 2048
MAX_H = 1024
HIST_BINS = 2048
LINE_CLICKS_MAX = 3
DIV_RATIO = np.float32(3.0)
DESPIKE_GATE = np.float32(1.7)   # AnalG3N despiker outlier gate (rad); > this dev -> median. 1.7 is above the largest legit deviation on the real recordings (1.5512 rad on s8_6, 0.8195 on s8_1) so clean video stays bit-identical, and below a true +/-pi click's ~3.1 rad; what stays under it on overloaded s4_3 is the clamp's job.
LANE_MRC = 2
LANE_DIV = 3
W = 640                 # CVBS_SNAP_W
H_MAX = 288             # CVBS_SNAP_H_MAX
MAX_N = 262144          # CVBS_SNAP_MAX_N
BG = 16                 # cvbs_snap_init fills the field with 16

# The C's own minimax atan2 fit (demod/cvbs_snap/tools/atan_fit.py, float32, max
# error 8.1e-5 rad). np.arctan2 would differ by up to that much per sample and could
# flip a click or a pulse edge, so the same polynomial is evaluated here.
_AC0 = np.float32(-3.898638114e-02)
_AC1 = np.float32(1.462642699e-01)
_AC2 = np.float32(-3.211748898e-01)
_AC3 = np.float32(9.992138147e-01)


def _atan2(y, x):
    """The C's f_atan2: swap to |minor|/|major|, odd polynomial, quadrant fixes.
    All float32, same operation order as the C."""
    ax = np.abs(x)
    ay = np.abs(y)
    swap = ay > ax
    mn = np.where(swap, ax, ay)
    mx = np.where(swap, ay, ax)
    a = mn / (mx + np.float32(1e-20))
    s = a * a
    r = (((_AC0 * s + _AC1) * s + _AC2) * s + _AC3) * a
    r = np.where(swap, HALF_PI - r, r)
    r = np.where(x < 0, PI - r, r)
    r = np.where(y < 0, -r, r)
    return r.astype(np.float32, copy=False)


def _round_i(x):
    """The C's f_round for a scalar, as an int: (int)(x >= 0 ? x + 0.5 : x - 0.5).
    The truncation goes through the C's float32->int conversion, so it is exact."""
    x = np.float32(x)
    return int(x + np.float32(0.5)) if x >= 0 else int(x - np.float32(0.5))


def _floor(x):
    """The C's f_floor: truncation, then one less when x < trunc(x). Equals floor()."""
    return np.floor(x).astype(np.float32, copy=False)


def _median(a):
    """The C's median_f: sort, take a[n//2] — the UPPER middle for even n, not the mean."""
    a = np.sort(a)
    return a[len(a) // 2] if len(a) else np.float32(0.0)


def _boxcar(inp, length):
    """The C's centered boxcar: window [k-h, k-h+len), h = len//2, float64 accumulation,
    float32 output, edges clamped to the first/last full window. len==2 is the C's
    special case (out[0] = in[0], then 0.5*(in[k-1]+in[k]))."""
    n = len(inp)
    length = max(1, int(length))
    if length == 1 or n < 2 * length + 2:
        return inp.copy()
    h = length // 2
    if length == 2:
        out = inp.copy()
        out[1:] = (inp[:-1] + inp[1:]) * np.float32(0.5)
        return out
    inv = 1.0 / length                      # float64, as the C
    cs = np.concatenate(([0.0], np.cumsum(inp.astype(np.float64))))
    k0, k1 = h, n - (length - h)
    ks = np.arange(k0, k1 + 1)
    acc = cs[ks - h + length] - cs[ks - h]
    out = np.empty(n, dtype=np.float32)
    out[k0:k1 + 1] = (acc * inv).astype(np.float32)
    out[:k0] = out[k0]
    out[k1 + 1:] = out[k1]
    return out


def _pct2(v, n, pct_a, pct_b):
    """The C's pct2_hist: two percentiles of v[0..n) over [-pi, pi] from one histogram
    of every 4th sample. Thresholds are strict (>), the bin centre is reported."""
    vs = v[::4]
    scale = np.float32(HIST_BINS) / (np.float32(2.0) * PI)
    b = np.clip(((vs + PI) * scale).astype(np.int64), 0, HIST_BINS - 1)
    hist = np.bincount(b, minlength=HIST_BINS)
    cnt = np.float32(len(vs))
    ta = int(np.uint32(cnt * np.float32(pct_a) * np.float32(0.01)))
    tb = int(np.uint32(cnt * np.float32(pct_b) * np.float32(0.01)))
    cum = np.cumsum(hist)
    out_a = np.float32(PI)
    out_b = np.float32(PI)
    oa = np.nonzero(cum > ta)[0]
    ob = np.nonzero(cum > tb)[0]
    if len(oa):
        out_a = ((np.float32(oa[0]) + np.float32(0.5)) / scale) - PI
    if len(ob):
        out_b = ((np.float32(ob[0]) + np.float32(0.5)) / scale) - PI
    return out_a, out_b


def _detect_pulses(s, n, thr):
    """The C's detect_pulses: below-threshold runs of the boxcarred discriminator, with
    the sub-sample start interpolated between s[st-1] and s[st]. A run still open at
    the end is dropped, as in the C loop (k < n). Returns (pos, w) float32 arrays."""
    b = np.empty(n, dtype=bool)
    b[0] = False
    b[1:] = s[1:] < thr
    prev = np.empty(n, dtype=bool)
    prev[0] = False
    prev[1:] = b[:-1]
    rise = np.nonzero(b & ~prev)[0]
    fall = np.nonzero((~b) & prev)[0]
    m = min(len(rise), len(fall))
    rise = rise[:m]
    fall = fall[:m]
    npul = min(len(rise), MAX_PULSES)
    rise = rise[:npul]
    fall = fall[:npul]
    a0 = s[rise - 1]
    a1 = s[rise]
    # float32 division order exactly as the C: (a0 - thr) / (a0 - a1). The denominator
    # is forced non-zero so the where() does not warn on the a0 == a1 samples.
    den = np.where(a0 != a1, a0 - a1, np.float32(1.0))
    fr = np.where(a0 != a1, ((a0 - thr) / den).astype(np.float32), np.float32(0.0))
    pos = ((rise.astype(np.float32) - np.float32(1.0)) + fr).astype(np.float32)
    w = (fall - rise).astype(np.float32)
    return pos, w


def _classify(pos, w, fs, br_max=16):
    """The C's classify: pulse widths in microseconds decide H (3.5-6.5 us), EQ
    (1.5-3.5 us) or broad (>= 18 us). Returns (h_pos, n_eq, n_broad, br_pos)."""
    us = np.float32(fs) * np.float32(1e-6)
    wu = w / us
    is_h = (wu >= np.float32(3.5)) & (wu <= np.float32(6.5))
    is_eq = (wu >= np.float32(1.5)) & (wu < np.float32(3.5))
    is_br = wu >= np.float32(18.0)
    h_pos = pos[is_h][:MAX_H]
    return h_pos, int(np.count_nonzero(is_eq)), int(np.count_nonzero(is_br)), pos[is_br][:br_max]


def _count_nominal(h_pos, fs):
    """The C's count_nominal: H spacings within 3 % of the nominal line period."""
    nom = np.float32(fs) / np.float32(15734.2657)
    if len(h_pos) < 2:
        return 0
    sp = h_pos[1:] - h_pos[:-1]
    return int(np.count_nonzero(np.abs(sp - nom) < np.float32(0.03) * nom))


def _window_mean(a, i0, i1):
    """The C's window_mean over [i0, i1), clamped to the buffer, float32 accumulation."""
    i0 = max(0, int(i0))
    i1 = min(len(a), int(i1))
    if i1 <= i0:
        return np.float32(0.0)
    return np.float32(np.sum(a[i0:i1], dtype=np.float32) / np.float32(i1 - i0))


def _lane_quality(raw, ks):
    """The C's lane_quality: mean squared second difference of the raw discriminator on
    every 48th sample; a |d| > 2.6 sample counts as 4.0."""
    if len(ks) == 0:
        return np.float32(1.0e3)
    d0, d1, d2 = raw[ks], raw[ks + 1], raw[ks + 2]
    big = (np.abs(d0) > np.float32(2.6)) | (np.abs(d1) > np.float32(2.6)) | (np.abs(d2) > np.float32(2.6))
    h = d1 - np.float32(0.5) * (d0 + d2)
    contrib = np.where(big, np.float64(4.0), (h * h).astype(np.float64))
    return np.float32(contrib.sum() / len(ks))


def _line_frac(uf, d):
    """The C's line_frac: the expected fractional line position, signed around a whole
    line (-0.25..0.25) or near half a line (0.25..0.75)."""
    h = uf + d
    h = h - _floor(h)
    return np.where(h >= np.float32(0.75), h - np.float32(1.0), h)


def _disc_single(iq, li, stride, dci, dcq, n):
    """FM discriminator of one lane (the C's disc_stride4 / disc_stride2 / disc_generic):
    the atan2 of the differential product between consecutive samples of that lane.
    li is the int16 offset of the lane inside the stride (0 or 2 for a pair file)."""
    I = iq[li::stride][:n + 1].astype(np.float32)
    Q = iq[(li + 1)::stride][:n + 1].astype(np.float32)
    ai = I[:n] - dci
    aq = Q[:n] - dcq
    bi = I[1:n + 1] - dci
    bq = Q[1:n + 1] - dcq
    return _atan2(ai * bq - aq * bi, ai * bi + aq * bq)


def _disc_mrc(iq, dci, dcq, dbi, dbq, n):
    """Post-detection combine of two antennas sampled together (the C's disc_mrc4): the
    arg of the summed differential products. Each product carries its antenna's power as
    weight and the carrier phases cancel inside each product, so no phase alignment is
    needed and a fading antenna stops producing clicks."""
    s4 = iq[:4 * (n + 1)].reshape(n + 1, 4).astype(np.float32)
    a0i = s4[:n, 0] - dci
    a0q = s4[:n, 1] - dcq
    a1i = s4[1:n + 1, 0] - dci
    a1q = s4[1:n + 1, 1] - dcq
    b0i = s4[:n, 2] - dbi
    b0q = s4[:n, 3] - dbq
    b1i = s4[1:n + 1, 2] - dbi
    b1q = s4[1:n + 1, 3] - dbq
    rea = a0i * a1i + a0q * a1q
    ima = a0i * a1q - a0q * a1i
    reb = b0i * b1i + b0q * b1q
    imb = b0i * b1q - b0q * b1i
    return _atan2(ima + imb, rea + reb)


def _despike_3tap_median(bb, gate):
    """Outlier-gated 3-tap median despiker (AnalG3N, sdr/fm_cvbs_demod.c despike_bb_sample,
    reimplemented — not copied). Replaces a baseband sample with the median of its three
    neighbours only when it deviates from that median by more than `gate`, so clean video is
    left bit-identical and single-sample FM clicks (±pi phase jumps) are removed. Returns a
    new array; the first and last samples are never touched (no neighbours)."""
    n = len(bb)
    out = bb.copy()
    if n < 3:
        return out
    s0 = bb[:-2]
    s1 = bb[1:-1]
    s2 = bb[2:]
    lo = np.minimum(np.minimum(s0, s1), s2)
    hi = np.maximum(np.maximum(s0, s1), s2)
    med = s0 + s1 + s2 - lo - hi
    dev = np.abs(s1 - med)
    out[1:-1] = np.where(dev > gate, med, s1)
    return out


class SnapDecoder:
    """The persistent decoder state, mirroring cvbs_snap_t: the field (luma + which
    snapshot last wrote each row) survives across decode_i16 calls; the diagnostics
    describe the last snapshot. One instance per run, exactly like decode_data's g_st.
    As in the C, only seq / lines_written / vref / n_h / n_eq / n_broad / lines_rejected
    are reset per snapshot — the rate, levels and quality diagnostics carry over."""

    def __init__(self):
        self.luma = np.full((H_MAX, W), BG, dtype=np.uint8)
        self.row_seq = np.zeros(H_MAX, dtype=np.uint32)
        self.out_h = 240
        self.is_pal = False
        self.seq = 0
        self.last_good_seq = 0
        self.fs = 0
        self.n_h = 0
        self.n_eq = 0
        self.n_broad = 0
        self.lines_written = 0
        self.lines_rejected = 0
        self.lane_a_weight_pm = 0
        self.lane_q_a = 0.0
        self.lane_q_b = 0.0
        self.ln_frac_x1000 = 0
        self.clicks_pm = 0
        self.line_samples = 0.0
        self.tip = 0.0
        self.blank = 0.0
        self.vref = 0
        self._g_c = None            # click flags of the last snapshot (uint8, length n)
        self.despike = 0            # 1 = run the AnalG3N despiker ahead of the clamp (issue #72, default off)
        self.noclamp = 0            # 1 = skip the hold-last-good clamp; despiker runs alone (issue #72 step-1)

    def decode_i16(self, iq, n_in, stride, lane, fs_hint):
        """Decode one time-contiguous snapshot of int16 I/Q, as cvbs_snap_decode_i16.

        iq: flat int16 array; stride int16 per complex step (2 = single [I,Q],
        4 = pair [Ia,Qa,Ib,Qb]); lane: 0, 1, LANE_MRC or LANE_DIV (stride 4 only);
        fs_hint: 0 = auto-detect, else the sample rate in Hz. Returns lines written.
        """
        self.seq += 1
        self.lines_written = 0
        self.vref = 0
        self.n_h = self.n_eq = self.n_broad = 0
        if stride < 2:
            stride = 2
        if n_in > MAX_N:
            n_in = MAX_N
        if n_in < 20000:
            return 0
        n = n_in - 1                          # discriminator length
        mrc = (lane in (LANE_MRC, LANE_DIV)) and stride == 4
        div = mrc and lane == LANE_DIV
        li = 0 if mrc else 2 * (lane & 1)
        self.lines_rejected = 0

        # --- 0. DC of the lane(s): (float)sum / (float)n_in, as the C --------------
        if mrc:
            steps = iq[:n_in * 4].reshape(n_in, 4)
            dc_i = np.float32(int(steps[:, 0].sum(dtype=np.int64))) / np.float32(n_in)
            dc_q = np.float32(int(steps[:, 1].sum(dtype=np.int64))) / np.float32(n_in)
            db_i = np.float32(int(steps[:, 2].sum(dtype=np.int64))) / np.float32(n_in)
            db_q = np.float32(int(steps[:, 3].sum(dtype=np.int64))) / np.float32(n_in)
        else:
            dc_i = np.float32(int(iq[li::stride][:n_in].sum(dtype=np.int64))) / np.float32(n_in)
            dc_q = np.float32(int(iq[(li + 1)::stride][:n_in].sum(dtype=np.int64))) / np.float32(n_in)
            db_i, db_q = dc_i, dc_q
        self.lane_a_weight_pm = 500 if mrc else (0 if li else 1000)

        if div:
            # Diversity: combine both antennas unless one is clearly noisier (or
            # distorted), then take the other one alone for this whole snapshot.
            # Switching per snapshot, not per line, keeps the levels consistent.
            ks = np.arange(0, n - 3, 48)
            qa = _lane_quality(_disc_single(iq, 0, stride, dc_i, dc_q, n), ks)
            qb = _lane_quality(_disc_single(iq, 2, stride, db_i, db_q, n), ks)
            self.lane_q_a = float(qa)
            self.lane_q_b = float(qb)
            if qa > DIV_RATIO * qb:
                mrc, li = False, 2
                dc_i, dc_q = db_i, db_q
                self.lane_a_weight_pm = 0
            elif qb > DIV_RATIO * qa:
                mrc, li = False, 0
                self.lane_a_weight_pm = 1000

        # --- 1. FM discriminator + despiker + click clamp --------------------------
        if mrc:
            d = _disc_mrc(iq, dc_i, dc_q, db_i, db_q, n)
        else:
            d = _disc_single(iq, li, stride, dc_i, dc_q, n)
        # despiker (AnalG3N 3-tap median), behind self.despike (issue #72, default off):
        # drop single-sample FM clicks before the clamp; the hold-last-good clamp below
        # still catches whatever outliers remain. With the flag off the path is unchanged.
        if self.despike:
            d = _despike_3tap_median(d, DESPIKE_GATE)
        click = np.abs(d) > np.float32(2.6)
        self.clicks_pm = (int(np.count_nonzero(click)) * 1000) // n
        self._g_c = click.astype(np.uint8)
        # The clamp holds the last good value; the C's last_good starts at 0.0, so a
        # click before any good sample yields 0.0. Vectorised as a carry-forward.
        # With self.noclamp the hold-last-good is skipped (clicks still counted above),
        # so the despiker can be measured in isolation (issue #72 step-1 three-way analysis).
        if not self.noclamp:
            valid_idx = np.where(click, -1, np.arange(n, dtype=np.int64))
            last_valid = np.maximum.accumulate(valid_idx)
            d = np.where(last_valid >= 0, d[np.maximum(last_valid, 0)], np.float32(0.0)).astype(np.float32)
        if self.clicks_pm > 250:
            return 0          # whole snapshot unusable: keep the previous rows

        # --- 2. sample rate: classify with each candidate, keep the one with most
        #        nominal H spacings (the C's cand[] order: 15.36, 7.68, 30.72 MSPS) ---
        def _slice(c):
            """boxcar + percentile threshold + pulse detection at rate c (the C's
            repeated boxcar/pct2/threshold/detect_pulses block)."""
            s = _boxcar(d, _round_i(np.float32(c) * np.float32(1e-6)))
            tip0, med = _pct2(s, n, 1.5, 50.0)
            thr = tip0 + np.float32(0.3) * (med - tip0)
            pos, w = _detect_pulses(s, n, thr)
            return s, pos, w, thr

        cand = (np.float32(15360000.0), np.float32(7680000.0), np.float32(30720000.0))
        fs = np.float32(0.0)
        s_fs = np.float32(0.0)          # rate g_s / np currently belong to
        tip0 = np.float32(0.0)
        thr = np.float32(0.0)
        hint_good = -1
        if fs_hint != 0:
            # cheap path: try the expected rate first
            c = np.float32(fs_hint)
            s, pos, w, thr = _slice(c)
            s_fs = c
            nh0, _, _, _ = _classify(pos, w, c)
            hint_good = _count_nominal(nh0, c)
            if hint_good >= 20:
                fs = c
        if fs == 0.0:
            # auto: the RXDFE may run at 7.68 / 15.36 / 30.72 MSPS
            best_good = hint_good
            best_fs = np.float32(fs_hint) if fs_hint else np.float32(15360000.0)
            for c in cand:
                if np.float32(fs_hint) == c:
                    continue
                s, pos, w, thr = _slice(c)
                s_fs = c
                nh, _, _, _ = _classify(pos, w, c)
                good = _count_nominal(nh, c)
                if good > best_good:
                    best_good, best_fs = good, c
            fs = best_fs
        us = fs * np.float32(1e-6)
        if s_fs != fs:
            s, pos, w, thr = _slice(fs)
        self.fs = int(fs)
        nh, n_eq, n_broad, br_pos = _classify(pos, w, fs)
        if len(nh) < 16:
            return 0

        # --- 3. levels from the H pulses themselves: tip [1.0,3.5] us, back porch
        #        [5.6,8.6] us, each the median over all H pulses ---
        nl = min(len(nh), MAX_H)
        tmp_a = np.empty(MAX_H, dtype=np.float32)
        tmp_b = np.empty(MAX_H, dtype=np.float32)
        tmp_c = np.empty(MAX_H, dtype=np.float32)
        for i in range(nl):
            p = int(nh[i])
            if p + int(np.float32(8.6) * us) >= n:
                break
            tmp_a[i] = _window_mean(d, p + int(np.float32(1.0) * us), p + int(np.float32(3.5) * us))
            tmp_b[i] = _window_mean(d, p + int(np.float32(5.6) * us), p + int(np.float32(8.6) * us))
            nl = i + 1
        tip = _median(tmp_a[:nl])
        blank = _median(tmp_b[:nl])
        sync_h = blank - tip
        if sync_h < np.float32(0.05):
            return 0
        thr = np.float32(0.5) * (tip + blank)
        pos, w = _detect_pulses(s, n, thr)
        nh, n_eq, n_broad, br_pos = _classify(pos, w, fs)
        self.n_h = len(nh)
        self.n_eq = n_eq
        self.n_broad = n_broad
        self.tip = float(tip)
        self.blank = float(blank)
        if len(nh) < 16:
            return 0

        # --- 4. line period and standard ---
        nom = fs / np.float32(15734.2657)
        ng = 0
        for i in range(1, len(nh)):
            if ng >= MAX_H:
                break
            sp = nh[i] - nh[i - 1]
            if np.abs(sp - nom) < np.float32(0.03) * nom:
                tmp_a[ng] = sp
                ng += 1
        L = _median(tmp_a[:ng]) if ng > 8 else nom
        self.line_samples = float(L)
        rate = fs / L
        is_pal = abs(rate - np.float32(15625.0)) < abs(rate - np.float32(15734.2657))
        if is_pal != self.is_pal:
            self.is_pal = is_pal
            self.out_h = 288 if is_pal else 240
            self.row_seq[:] = 0
        field_lines = np.float32(312.5) if is_pal else np.float32(262.5)
        first_active = 22 if is_pal else 17      # lines after the first broad pulse
        out_h = self.out_h

        # --- 5. vertical references: the first broad pulse of each cluster, and the
        #        field-parity fraction uf (the common fractional line number) ---
        vref = []
        for i in range(min(n_broad, len(br_pos))):
            if len(vref) >= 4:
                break
            if len(vref) == 0 or br_pos[i] - vref[-1] > np.float32(100.0) * L:
                vref.append(br_pos[i])
        if not vref:
            return 0
        self.vref = 1
        vref = np.array(vref, dtype=np.float32)
        vd = np.array([-np.float32(0.5) * _round_i(np.float32(2.0) * ((vref[v] - vref[0]) / L))
                       for v in range(len(vref))], dtype=np.float32)
        uf = np.float32(0.0)
        c = min(len(nh), MAX_H)
        u = (nh[:c] - vref[0]) / L
        tmp_c[:c] = u - _floor(u)
        if c >= 8:
            m0 = _median(tmp_c[:c])
            f = tmp_c[:c] + np.float32(0.5)
            tmp_c[:c] = np.where(f >= np.float32(1.0), f - np.float32(1.0), f)
            m1 = _median(tmp_c[:c]) - np.float32(0.5)   # median around the 0/1 wrap
            uf = m1 if np.abs(m1) < np.float32(0.25) else m0
        self.ln_frac_x1000 = int(_line_frac(uf, np.float32(0.0)) * np.float32(1000.0))

        # --- 6. video low-pass + chroma notch (half-subcarrier comb) and line render ---
        g_v = _boxcar(d, _round_i(fs / np.float32(8.0e6)))
        fsc = np.float32(4433618.75) if is_pal else np.float32(3579545.45)
        half = np.float32(0.5) * fs / fsc
        act0 = (np.float32(10.5) if is_pal else np.float32(9.5)) * us
        actd = (np.float32(52.0) if is_pal else np.float32(52.6)) * us
        step = actd / np.float32(W)
        sync_glob = blank - tip
        written = 0
        rejected = 0
        # Line levels for the TBC-style clamp: porch (lb) and sync height (sh) of every
        # line, later smoothed with a +-4 line median. The porch is the FM carrier at
        # blanking, which only drifts slowly, so one noisy porch must not shift a row.
        nlv = min(len(nh), MAX_H)
        for i in range(nlv):
            pi = int(nh[i])
            lt = _window_mean(d, pi + int(np.float32(1.0) * us), pi + int(np.float32(3.5) * us))
            lb = _window_mean(d, pi + int(np.float32(5.6) * us), pi + int(np.float32(8.6) * us))
            tmp_a[i] = lb
            tmp_b[i] = lb - lt

        for i in range(len(nh)):
            p = nh[i]
            vb = -1
            for v in range(len(vref)):
                if vref[v] <= p:
                    vb = v
            if vb >= 0:
                ln = (p - vref[vb]) / L
                lf = _line_frac(uf, vd[vb])
            else:
                ln = (p - vref[0]) / L + field_lines
                lf = _line_frac(uf, field_lines)
            row = _round_i(ln - lf) - first_active
            if row < 0 or row >= out_h:
                continue
            if self.row_seq[row] == self.seq:
                continue
            pi = int(p)
            if p + act0 + actd + half + np.float32(2.0) >= np.float32(n):
                continue
            lt = _window_mean(d, pi + int(np.float32(1.0) * us), pi + int(np.float32(3.5) * us))
            lb = _window_mean(d, pi + int(np.float32(5.6) * us), pi + int(np.float32(8.6) * us))
            sh = lb - lt
            # Per-line quality gate: FM clicks inside the line, or a sync height far
            # from the field's, mean this line is noise -> keep the older row.
            ce = min(pi + int(act0 + actd + half) + 2, n)
            nc = int(self._g_c[pi:ce].sum())
            if nc > LINE_CLICKS_MAX or not (sh > np.float32(0.6) * sync_glob and sh < np.float32(1.6) * sync_glob):
                rejected += 1
                continue
            # 40 IRE sync height -> 100 IRE = 255: gain = 255 * 40 / (100 * sh).
            # Level and gain come from the median of the neighbouring lines that look
            # like this one (sync height within the gate), not from this line alone.
            lb_m, sh_m = lb, sh
            if i < nlv:
                wl, ws = [], []
                for j in range(max(0, i - 4), min(nlv, i + 5)):
                    if np.abs(nh[j] - nh[i]) > np.float32(6.0) * L:
                        continue
                    shj = tmp_b[j]
                    if not (shj > np.float32(0.6) * sync_glob and shj < np.float32(1.6) * sync_glob):
                        continue
                    wl.append(tmp_a[j])
                    ws.append(shj)
                if len(wl) >= 3:
                    lb_m = _median(np.array(wl, dtype=np.float32))
                    sh_m = _median(np.array(ws, dtype=np.float32))
            lb = lb_m
            gain = np.float32(102.0) / sh_m

            if p + act0 - half - np.float32(1.0) < np.float32(0.0):
                continue
            base = p + act0
            bias = -lb * gain + np.float32(0.5)
            # The C reads g_v[i0+1] etc. unguarded; the buffer is MAX_N long and the
            # line window ends before n, so the +1 read stays inside the allocation.
            xs = np.arange(W, dtype=np.float32)
            pos = base + xs * step
            pm = pos - half
            pp = pos + half
            i0 = pos.astype(np.int64)
            im = pm.astype(np.int64)
            ip = pp.astype(np.int64)
            f0 = pos - i0.astype(np.float32)
            fm = pm - im.astype(np.float32)
            fp = pp - ip.astype(np.float32)
            c0 = g_v[i0] + f0 * (g_v[i0 + 1] - g_v[i0])
            cm = g_v[im] + fm * (g_v[im + 1] - g_v[im])
            cp = g_v[ip] + fp * (g_v[ip + 1] - g_v[ip])
            y = np.float32(0.5) * c0 + np.float32(0.25) * (cm + cp)
            val = y * gain + bias
            val = np.clip(val, np.float32(0.0), np.float32(255.0))
            self.luma[row, :] = val.astype(np.uint8)
            self.row_seq[row] = self.seq
            written += 1
        self.lines_written = written
        self.lines_rejected = rejected
        if written > 0:
            self.last_good_seq = self.seq
        return written


# --------------------------------------------------------------------------- #
# CLI: the same contract as demod/data/decode_data.c
# --------------------------------------------------------------------------- #

def _read_iq(path):
    """Raw signed 16-bit little-endian I/Q, exactly as fopen/fread in decode_data.c."""
    with open(path, "rb") as fh:
        data = fh.read()
    return np.frombuffer(data, dtype="<i2")


def _write_pgm(path, luma, out_h):
    with open(path, "wb") as fh:
        fh.write(b"P5\n%d %d\n255\n" % (W, out_h))
        fh.write(luma[:out_h, :].tobytes())


def _summary_line(name, nb, steps, stride, st):
    return ("%s: %d B steps=%d stride=%d  fs=%d L=%.2f H=%d EQ=%d BR=%d vref=%d clicks=%d/1000 "
            "lines=%d rej=%d wa=%d qa=%.4f qb=%.4f fr=%d  tip=%.3f blank=%.3f\n" % (
                name, nb, steps, stride, st.fs, st.line_samples, st.n_h, st.n_eq, st.n_broad,
                st.vref, st.clicks_pm, st.lines_written, st.lines_rejected, st.lane_a_weight_pm,
                st.lane_q_a, st.lane_q_b, st.ln_frac_x1000, st.tip, st.blank))


def main(argv=None):
    """usage: fm_ntsc.py out.pgm file.iq single|pair [file2.iq single|pair ...]
                      [--lane 0|1|mrc|div] [--fs-auto]
    The same fields as decode_data: LANE=0|1|mrc|div picks the pair-file lane (default 0),
    FS_AUTO=1 detects the sample rate (default: hint 15.36 MS/s)."""
    ap = argparse.ArgumentParser(description="numpy reference decoder for analog-FPV FM/CVBS (issue #23)")
    ap.add_argument("out", help="output PGM path (the 640x240 grey field)")
    ap.add_argument("files", nargs="+", help="file.iq single|pair pairs, decoded in order into one field")
    ap.add_argument("--lane", default="0", choices=["0", "1", "mrc", "div"],
                    help="which lane of a pair file, or both combined (default 0)")
    ap.add_argument("--fs-auto", action="store_true", help="detect the sample rate (default: hint 15.36 MS/s)")
    args = ap.parse_args(argv)

    lane = {"0": 0, "1": 1, "mrc": LANE_MRC, "div": LANE_DIV}[args.lane]
    fs_hint = 0 if args.fs_auto else 15360000
    st = SnapDecoder()
    for i in range(0, len(args.files), 2):
        path, fmt = args.files[i], args.files[i + 1]
        stride = 4 if fmt == "pair" else 2
        iq = _read_iq(path)
        nb = iq.nbytes
        steps = nb // (2 * stride)
        st.decode_i16(iq, steps, stride, lane if stride == 4 else 0, fs_hint)
        print(_summary_line(path, nb, steps, stride, st), end="")
    filled = int(np.count_nonzero(st.row_seq[:st.out_h]))
    print("field rows filled %d/%d" % (filled, st.out_h))
    _write_pgm(args.out, st.luma, st.out_h)
    return 0


if __name__ == "__main__":
    sys.exit(main())