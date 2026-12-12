# -*- coding: utf-8 -*-
"""Issue #34 — combining the two antennas in the live stream: host harness.

The live stream sends one antenna per 1 ms chunk (PH_FLAG_SELECT) or both combined
(PH_FLAG_MRC, the product-domain conjugate-product sum of fm_mrc_lut.h's fmk_mrc_block).
This harness runs the antsel gate (demod/dsp/antsel/antsel.c, ported to integer Python
below — rho = |sum z^2| / sum|z|^2 in Q16, threshold 0.5, the DIV 3x rule, the dwell)
over both modes on:

  - synthetic two-antenna FM streams (both weak, one fades, one overloads), where the
    clean phase step is known, so tip SNR is measured against it exactly;
  - the real pair captures t_a0c / b5_0c, where the lines written and clicks come from
    the established decoder (fm_ntsc.SnapDecoder) and the antsel decision is checked
    against the DIV agreement test_antsel.c already pins.

Acceptance (issue #34):
  1. combining beats selection on the both-weak case (tip SNR);
  2. the gated combining is never worse than selection by more than 1 dB of tip SNR;
  3. an overloaded or distorted antenna makes the gate fall back to selection.

The product-domain MRC here is the same arithmetic as fmk_mrc_block: z = a1*conj(a0) +
b1*conj(b0), angle(z) quantised to the FM-S8 contract (127 codes == pi). The antsel port
is checked against the two real-capture decisions test_antsel.c pins (t_a0c -> MRC,
b5_0c -> lane 1). The synthetic cases are static, so the gate's decision is constant
over the ~20 chunks (the dwell is 1000 chunks): the phase stream is computed in the
mode the gate chose.

Run:  pytest -q tests/test_combining.py
"""

import importlib.util
import os
import sys

import numpy as np
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(REPO, "demod", "data")
sys.path.insert(0, os.path.join(REPO, "demod"))
spec = importlib.util.spec_from_file_location(
    "fm_ntsc", os.path.join(REPO, "demod", "fm_ntsc.py")
)
fm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fm)

FS = 15360000.0
CHUNK = 15360              # one 1 ms chunk at 15.36 MS/s (stream_ph.h PH_CHUNK_SAMPLES)
CODES_PER_PI = 127         # the FM-S8 contract (stream_ph.h / fm_mrc_lut.h)
PI = np.pi

# --- antsel tunables (antsel.h), kept as integers exactly as in C -----------------
ANSEL_RHO_OVERLOAD_Q16 = 32768     # rho >= 0.5
ANSEL_POWER_FLOOR = 1024
ANSEL_MRC_RATIO_NUM = 3
ANSEL_MIN_DWELL_CHUNKS = 1000
ANSEL_Q_SMOOTH_SHIFT = 3
LANE_A, LANE_B, LANE_MRC = 0, 1, 2


# --------------------------------------------------------------------------- #
# antsel, ported from antsel.c (integer Q16, the same arithmetic)
# --------------------------------------------------------------------------- #
def _isqrt(v):
    """antsel_isqrt: floor(sqrt(v)) by the digit-by-digit method, v >= 0."""
    if v <= 0:
        return 0
    res, bit = 0, 1 << 62
    while bit > v:
        bit >>= 2
    while bit:
        if v >= res + bit:
            v -= res + bit
            res = (res >> 1) + bit
        else:
            res >>= 1
        bit >>= 2
    return res


def antsel_lane_q(iq, lane):
    """antsel_stats_reset/step/finalize over one chunk -> (power, rho_q16).
    iq is the flat [Ia,Qa,Ib,Qb] int16 stream."""
    n = iq.size // 4
    k = np.arange(n)
    ia = iq[4 * k + 2 * lane].astype(np.int64)
    qa = iq[4 * k + 2 * lane + 1].astype(np.int64)
    s_ii = int(np.sum(ia * ia))
    s_qq = int(np.sum(qa * qa))
    s_iq = int(np.sum(ia * qa))
    p = s_ii + s_qq
    power = p // n if n else 0
    if p <= 0:
        return power, 0
    re = s_ii - s_qq
    im = s_iq
    re_q16 = (re << 16) // p if re >= 0 else -(((-re) << 16) // p)
    im_q16 = (im << 16) // p if im >= 0 else -(((-im) << 16) // p)
    return power, _isqrt(re_q16 * re_q16 + 4 * im_q16 * im_q16)


class Antsel:
    """antsel_init/antsel_update, ported. Returns ANSEL_LANE_A/B/MRC per chunk."""

    def __init__(self):
        self.lane = LANE_A
        self.q_s = [0, 0]
        self.dwell = ANSEL_MIN_DWELL_CHUNKS
        self.primed = False

    def update(self, qa, qb, la, lb):
        qa = max(0, qa)
        qb = max(0, qb)
        if not self.primed:
            self.q_s = [qa, qb]
            self.primed = True
        else:
            self.q_s[0] += (qa - self.q_s[0]) >> ANSEL_Q_SMOOTH_SHIFT
            self.q_s[1] += (qb - self.q_s[1]) >> ANSEL_Q_SMOOTH_SHIFT
        self.dwell += 1
        a_bad = la[1] >= ANSEL_RHO_OVERLOAD_Q16 or la[0] < ANSEL_POWER_FLOOR
        b_bad = lb[1] >= ANSEL_RHO_OVERLOAD_Q16 or lb[0] < ANSEL_POWER_FLOOR
        if a_bad and not b_bad:
            want = LANE_B
        elif b_bad and not a_bad:
            want = LANE_A
        elif a_bad and b_bad:
            want = self.lane
        else:
            qa_s, qb_s = self.q_s
            if qa_s > ANSEL_MRC_RATIO_NUM * qb_s:
                want = LANE_B
            elif qb_s > ANSEL_MRC_RATIO_NUM * qa_s:
                want = LANE_A
            else:
                want = LANE_MRC
        immediate = a_bad or b_bad
        if want != self.lane and (immediate or self.dwell >= ANSEL_MIN_DWELL_CHUNKS):
            self.lane = want
            self.dwell = 0
        return self.lane


def lane_quality(iq, lane):
    """test_antsel.c lane_quality_ref: mean squared second difference of the FM phase,
    sampled every 48 steps — the 'q' metric (lower is cleaner) antsel_update consumes."""
    n = iq.size // 4
    k = np.arange(n)
    mi = int(np.sum(iq[4 * k + 2 * lane].astype(np.int64)))
    mq = int(np.sum(iq[4 * k + 2 * lane + 1].astype(np.int64)))
    dci, dcq = mi / n, mq / n
    acc, cnt = 0.0, 0
    for kk in range(0, n - 3, 48):
        d = []
        for j in range(3):
            b0 = 4 * (kk + j)
            b1 = 4 * (kk + j + 1)
            ai = iq[b0 + 2 * lane] - dci
            aq = iq[b0 + 2 * lane + 1] - dcq
            bi = iq[b1 + 2 * lane] - dci
            bq = iq[b1 + 2 * lane + 1] - dcq
            d.append(np.arctan2(ai * bq - aq * bi, ai * bi + aq * bq))
        if any(abs(x) > 2.6 for x in d):
            acc += 4.0
            cnt += 1
            continue
        h = d[1] - 0.5 * (d[0] + d[2])
        acc += h * h
        cnt += 1
    return acc / cnt if cnt else 1e3


# --------------------------------------------------------------------------- #
# the two discriminator modes, matching fm_mrc_lut.h (FM-S8: 127 codes == pi)
# --------------------------------------------------------------------------- #
def _quantise_int8(phase):
    q = np.round(np.asarray(phase, dtype=np.float64) * (CODES_PER_PI / PI))
    return np.clip(q, -CODES_PER_PI, CODES_PER_PI).astype(np.int8)


def _dequantise_int8(codes):
    return np.asarray(codes, dtype=np.float64) * (PI / CODES_PER_PI)


def phase_stream(iq, mode, lane=0):
    """The int8 FM phase stream the radio core would send, dequantised to rad/sample.

    mode 'mrc':    angle(a1*conj(a0) + b1*conj(b0))   (fmk_mrc_block, both antennas)
    mode 'single': angle(a1*conj(a0)) of the chosen lane (fmk_one_block)
    Length n-1 (the differential product needs the previous sample).
    """
    n = iq.size // 4
    k = np.arange(n)
    ai = iq[4 * k + 0].astype(np.float64)
    aq = iq[4 * k + 1].astype(np.float64)
    bi = iq[4 * k + 2].astype(np.float64)
    bq = iq[4 * k + 3].astype(np.float64)
    if mode == "single":
        ci, cq = (ai, aq) if lane == 0 else (bi, bq)
        prod = (ci[1:] + 1j * cq[1:]) * np.conj(ci[:-1] + 1j * cq[:-1])
    else:
        za = ai[1:] + 1j * aq[1:]
        zpa = ai[:-1] + 1j * aq[:-1]
        zb = bi[1:] + 1j * bq[1:]
        zpb = bi[:-1] + 1j * bq[:-1]
        prod = za * np.conj(zpa) + zb * np.conj(zpb)
    phase = np.arctan2(prod.imag, prod.real)
    return _dequantise_int8(_quantise_int8(phase))


def tip_snr_db(phase, clean, active):
    """Video SNR of the decoded phase stream against the clean reference, on the
    active samples, mean error removed — test_fm_mrc_lut.c's snr_db, in numpy.
    The differential product yields n-1 steps, so everything is trimmed to the
    common length before measuring."""
    L = min(len(phase), len(clean), len(active))
    phase = np.asarray(phase, dtype=np.float64)[:L]
    clean = np.asarray(clean, dtype=np.float64)[:L]
    active = np.asarray(active, dtype=bool)[:L]
    m = active
    mean = clean[m].mean()
    me = (phase[m] - clean[m]).mean()
    sp = np.sum((clean[m] - mean) ** 2)
    npow = np.sum((phase[m] - clean[m] - me) ** 2)
    return 10.0 * np.log10(sp / npow) if npow > 0 else 99.0


def clicks_per_ms(phase):
    """FM clicks (|phase step| > 2.6 rad, the decoder's threshold) per ms."""
    return int(np.count_nonzero(np.abs(np.asarray(phase)) > 2.6)) / (len(phase) / FS * 1000.0)


# --------------------------------------------------------------------------- #
# synthetic two-antenna FM (test_fm_mrc_lut.c's generator, vectorised)
# --------------------------------------------------------------------------- #
def make_video(n):
    """NTSC-like clean phase steps (rad/sample): sync tip, porch, active ramp+multiburst,
    and the active-sample mask the SNR is measured on. 976 samples per line."""
    nlines = n // 976
    s = np.arange(976)
    g = np.zeros(nlines * 976)
    active = np.zeros(nlines * 976, dtype=bool)
    porch = (s >= 145) & (s < 950)
    t = (s - 145) / 805.0
    ramp = np.where(t < 0.4, t / 0.4, 0.5)
    for ln in range(nlines):
        base = ln * 976
        f = 0.5e6 + 3.5e6 * np.clip((t - 0.4) / 0.6, 0, 1)
        multiburst = 0.5 + 0.4 * np.sin(2 * PI * f * (base + s) / FS)
        luma = np.where(t < 0.4, ramp, multiburst)
        y = np.where(s < 72, -1.25, np.where(s < 145, -0.27,
                      np.where(s < 950, -0.27 + 1.57 * luma, -0.27)))
        g[base:base + 976] = y
        active[base:base + 976] = (s > 160) & (s < 940)
    return g[:n], active[:n]


def make_pair_iq(clean_phase, amp_a, amp_b, theta, snr_db, seed=0, imbalance_b=0.0):
    """Two-antenna I/Q from the clean phase steps: lane a at amp_a; lane b at amp_b with
    a fixed phase offset theta and an optional quadrature imbalance (rho ~ sin(err)),
    plus complex Gaussian noise set by snr_db. Returns the flat [Ia,Qa,Ib,Qb] int16."""
    rng = np.random.default_rng(seed)
    n = len(clean_phase)
    # integrate so the differential product (phase step) reproduces clean_phase[i]
    # exactly at index i — ph[0]=0, ph[i+1]-ph[i]=clean_phase[i] — no off-by-one
    # between the decoded stream and the reference the SNR is measured against.
    ph = np.zeros(n)
    ph[1:] = np.cumsum(clean_phase[:-1])
    sig = 0.5 * (amp_a ** 2 + amp_b ** 2) / 2.0
    sigma = np.sqrt(sig / (10.0 ** (snr_db / 10.0)) / 2.0)
    ia = amp_a * np.cos(ph) + sigma * rng.standard_normal(n)
    qa = amp_a * np.sin(ph) + sigma * rng.standard_normal(n)
    phb = ph + theta
    ib = amp_b * np.cos(phb) + sigma * rng.standard_normal(n)
    qb = amp_b * np.sin(phb - imbalance_b) + sigma * rng.standard_normal(n)

    def clip(x):
        return np.clip(np.round(x), -2048, 2047).astype(np.int16)
    iq = np.empty(4 * n, dtype=np.int16)
    iq[0::4], iq[1::4], iq[2::4], iq[3::4] = clip(ia), clip(qa), clip(ib), clip(qb)
    return iq


def gate_decision(iq):
    """Run the antsel gate over the 1 ms chunks; the synthetic cases are static so the
    decision is constant — return the mode the live stream would run in."""
    n = iq.size // 4
    sel = Antsel()
    decisions = []
    for c0 in range(0, n - CHUNK, CHUNK):
        chunk = iq[4 * c0: 4 * (c0 + CHUNK)]
        la = antsel_lane_q(chunk, 0)
        lb = antsel_lane_q(chunk, 1)
        qa = int(lane_quality(chunk, 0) * 1000.0)
        qb = int(lane_quality(chunk, 1) * 1000.0)
        decisions.append(sel.update(qa, qb, la, lb))
    # the decision after the first chunk is held (dwell 1000 > the ~20 chunks here)
    return decisions[1] if len(decisions) > 1 else decisions[0], decisions


def gated_phase(iq):
    """The phase stream the live decoder sees: the mode the antsel gate chose."""
    decision, _ = gate_decision(iq)
    if decision == LANE_MRC:
        return phase_stream(iq, "mrc"), decision
    return phase_stream(iq, "single", decision), decision


# --------------------------------------------------------------------------- #
# the tests
# --------------------------------------------------------------------------- #
def _synthetic_case(amp_a, amp_b, snr, theta=0.0, imbalance_b=0.0, seed=0):
    clean, active = make_video(int(FS * 0.02))     # ~20 ms, ~314 lines
    iq = make_pair_iq(clean, amp_a, amp_b, theta, snr, seed=seed, imbalance_b=imbalance_b)
    return iq, clean, active


def test_antsel_port_matches_real_captures():
    """The antsel port must reproduce the two decisions test_antsel.c pins on the real
    pair captures: t_a0c -> MRC (both lanes mild, combine), b5_0c -> lane 1."""
    for name, expect in (("t_a0c", LANE_MRC), ("b5_0c", LANE_B)):
        path = os.path.join(DATA, name + ".iq")
        if not os.path.exists(path):
            pytest.skip("%s not present" % name)
        raw = np.fromfile(path, dtype="<i2")
        la = antsel_lane_q(raw, 0)
        lb = antsel_lane_q(raw, 1)
        qa = int(lane_quality(raw, 0) * 1000.0)
        qb = int(lane_quality(raw, 1) * 1000.0)
        sel = Antsel()
        lane = sel.update(qa, qb, la, lb)
        assert lane == expect, "%s: antsel port picked lane %d, DIV expects %d" % (name, lane, expect)


def test_combining_beats_selection_both_weak():
    """Acceptance 1: on the both-weak case the gate combines and beats the best single
    lane on tip SNR (the noise averaging of the product-domain sum)."""
    iq, clean, active = _synthetic_case(amp_a=120, amp_b=100, snr=9.0, seed=1)
    gated, decision = gated_phase(iq)
    snr_mrc = tip_snr_db(phase_stream(iq, "mrc"), clean, active)
    snr_sel = max(tip_snr_db(phase_stream(iq, "single", 0), clean, active),
                  tip_snr_db(phase_stream(iq, "single", 1), clean, active))
    print("\nboth-weak: gate -> %s, MRC tip SNR %.2f dB, best single %.2f dB, gated %.2f dB"
          % ("MRC" if decision == LANE_MRC else "lane %d" % decision,
             snr_mrc, snr_sel, tip_snr_db(gated, clean, active)))
    assert decision == LANE_MRC, "both clean and comparable -> the gate must combine"
    assert snr_mrc > snr_sel, "MRC must beat the best single lane on the both-weak case"


def test_gated_never_worse_than_selection():
    """Acceptance 2: across the synthetic cases the gated combining is never worse than
    the best single-lane selection by more than 1 dB of tip SNR."""
    cases = [
        dict(amp_a=1500, amp_b=1500, snr=30.0, seed=2),                   # strong equal
        dict(amp_a=1500, amp_b=500, snr=25.0, theta=2.5, seed=3),         # one weaker
        dict(amp_a=300, amp_b=250, snr=18.0, seed=4),                     # medium
        dict(amp_a=120, amp_b=100, snr=9.0, seed=5),                      # both weak
        dict(amp_a=1500, amp_b=1500, snr=30.0, imbalance_b=0.8, seed=6),  # b imbalanced
    ]
    worst = 0.0
    for kw in cases:
        iq, clean, active = _synthetic_case(**kw)
        gated, decision = gated_phase(iq)
        snr_sel = max(tip_snr_db(phase_stream(iq, "single", 0), clean, active),
                      tip_snr_db(phase_stream(iq, "single", 1), clean, active))
        snr_gated = tip_snr_db(gated, clean, active)
        drop = snr_sel - snr_gated
        worst = max(worst, drop)
        print("\ncase %s: gate -> %s, gated %.2f dB, best single %.2f dB (drop %.2f dB)"
              % (kw, "MRC" if decision == LANE_MRC else "lane %d" % decision,
                 snr_gated, snr_sel, drop))
        assert drop <= 1.0, "gated worse than selection by %.2f dB (> 1 dB) in %s" % (drop, kw)
    print("\nworst gated-vs-selection tip SNR drop across cases: %.2f dB" % worst)


def test_overloaded_lane_falls_back_to_selection():
    """Acceptance 3: a distorted (quadrature-imbalanced, high-rho) lane makes the gate
    leave it and select the clean sibling — it must not combine onto the bad lane."""
    iq, clean, active = _synthetic_case(amp_a=1000, amp_b=1000, snr=30.0,
                                        imbalance_b=45.0 * PI / 180.0, seed=7)
    c0 = 100
    chunk = iq[4 * c0: 4 * (c0 + CHUNK)]
    la = antsel_lane_q(chunk, 0)
    lb = antsel_lane_q(chunk, 1)
    print("\nrho lane a %.3f, lane b %.3f (overload threshold 0.5)"
          % (la[1] / 65536.0, lb[1] / 65536.0))
    assert lb[1] >= ANSEL_RHO_OVERLOAD_Q16, "imbalanced lane b must read as overloaded"
    assert la[1] < ANSEL_RHO_OVERLOAD_Q16, "clean lane a must read as clean"
    sel = Antsel()
    sel.lane = LANE_B           # sitting on the lane that is about to be rejected
    sel.primed = True
    sel.q_s = [100, 100]
    qa = int(lane_quality(chunk, 0) * 1000.0)
    qb = int(lane_quality(chunk, 1) * 1000.0)
    lane = sel.update(qa, qb, la, lb)
    assert lane == LANE_A, "with lane b overloaded the gate must pick the clean lane A, got %d" % lane
    # and the gated stream must not be the MRC of the bad pair
    gated, decision = gated_phase(iq)
    assert decision == LANE_A, "the gate must fall back to selection (lane A), got %d" % decision


def test_real_captures_lines_and_clicks():
    """The real pair captures through the established decoder: combining (MRC) vs
    selection (DIV). t_a0c keeps the MRC picture; b5_0c's distorted lane 0 makes DIV
    pick lane 1 where blind MRC loses lines."""
    results = {}
    for name in ("t_a0c", "b5_0c"):
        path = os.path.join(DATA, name + ".iq")
        if not os.path.exists(path):
            pytest.skip("%s not present" % name)
        iq = fm._read_iq(path)
        steps = iq.size // 4
        row = {}
        for lane, tag in ((fm.LANE_MRC, "mrc"), (fm.LANE_DIV, "div")):
            st = fm.SnapDecoder()
            st.decode_i16(iq, steps, 4, lane, 15360000)
            row[tag] = (st.lines_written, st.clicks_pm)
        results[name] = row
        print("\n%s: MRC %d lines %d clicks/1000 | DIV %d lines %d clicks/1000"
              % (name, row["mrc"][0], row["mrc"][1], row["div"][0], row["div"][1]))
    assert results["t_a0c"]["mrc"][0] >= results["t_a0c"]["div"][0], \
        "t_a0c: MRC must keep at least the DIV picture"
    assert results["b5_0c"]["div"][0] > results["b5_0c"]["mrc"][0], \
        "b5_0c: selection (DIV) must beat blind MRC on lines when one lane is distorted"
