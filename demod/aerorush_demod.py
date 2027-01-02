#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 AERORUSH FPV (Cheonan - Asan FPV drone team).
#
# The outline (DemodConfig, Field and the signatures of the four main functions) comes from the first
# version of demod/fm_ntsc.py in this project (commit 91e3c9b). Everything inside is an independent
# implementation by AERORUSH FPV; no code from fpvDROID, kepyur or wifi-sdr. We hold the copyright on
# that implementation, contributed to Shramko Analog FPV Link under AGPL-3.0-or-later (inbound = outbound).
"""
aerorush_demod.py — AERORUSH analog-FPV FM/NTSC software demodulator (v0.1).

Pure software. No device dependency. Runs on recorded or synthetic I/Q, so it is developed and tested
without goggles or a drone. Grown from the first working decode (2026-12-11).

Pipeline:
    I/Q  -> FM discriminator (+ LPF to video bandwidth, + de-emphasis)
         -> NTSC sync recovery (sync-tip clamp, horizontal line lock, adaptive threshold)
         -> per-line resample + TBC black clamp -> Field (field-at-a-time, no deinterlace wait)

Textbook NTSC-over-FM chain (quadrature discriminator, 3.579545 MHz chroma notch for clean luma,
sync-tip line lock, back-porch black clamp). Decodes real FPV captures into a readable field (OSD,
crosshair and scene legible).

Status: FM/NTSC luma, sync recovery, colour (demodulate_color) and two-antenna diversity *selection*
(demodulate_diversity*) are implemented and tested. What is NOT done yet: true per-line MRC combining
(the diversity here is selection-based), weak-signal PLL lock, multi-snapshot field assembly, and the
real-time + Android (NDK) port.

Dependencies: numpy.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterator, Optional

try:
    import numpy as np
except ImportError:  # keep the module importable for docs/tests tooling
    np = None  # type: ignore


@dataclass
class DemodConfig:
    sample_rate: float = 25_000_000.0      # I/Q sample rate (recorded demod/data is 15.36e6)
    video_bandwidth: float = 4_200_000.0   # NTSC luma bandwidth
    deemphasis_us: float = 0.15            # CCIR de-emphasis time constant (microseconds)
    line_freq: float = 15_734.0            # NTSC horizontal line frequency
    field_freq: float = 59.94              # NTSC field rate (interlaced)
    pixel_clock: float = 13_500_000.0      # CVBS sampling clock
    color: bool = False                    # decode chroma (3.579545 MHz) if a coherent burst is present
    use_pll: bool = False                  # PLL FM demod vs. simple discriminator (discriminator here)
    out_width: int = 640                   # active-line resample width
    subcarrier: float = 3_579_545.0        # NTSC colour subcarrier
    coherence_min: float = 0.30            # field coherence below this = dead/garbage (conservative usable flag)


@dataclass
class Field:
    """One NTSC field as a 2D luma array (+ optional chroma), with a monotonic timestamp (seconds)."""
    luma: "np.ndarray"
    t: float
    chroma: Optional["np.ndarray"] = None
    meta: dict = field(default_factory=dict)


# ---------------------------------------------------------------------------- DSP helpers

def _fir_lowpass(x, fs, fc, n=31):
    t = np.arange(n) - (n - 1) / 2
    h = np.sinc(2 * fc / fs * t) * np.hanning(n)
    h /= h.sum()
    return np.convolve(x, h, mode="same").astype(np.float32)


def _fir_notch(x, fs, f0, bw, n=63):
    t = np.arange(n) - (n - 1) / 2
    bp = 2 * (bw / fs) * np.sinc(2 * (bw / fs) * t) * np.cos(2 * np.pi * f0 / fs * t) * np.hanning(n)
    imp = np.zeros(n, np.float32); imp[(n - 1) // 2] = 1.0
    return np.convolve(x, imp - bp, mode="same").astype(np.float32)


def _field_coherence(rows):
    """Mean correlation between adjacent scan lines — how vertically coherent the picture is.
    A live antenna's field is 0.5-0.9; a dead/overloaded chain is near zero."""
    if rows is None or len(rows) < 3:
        return 0.0
    a = rows[1:] - rows[1:].mean(axis=1, keepdims=True)
    b = rows[:-1] - rows[:-1].mean(axis=1, keepdims=True)
    den = np.sqrt((a * a).sum(axis=1) * (b * b).sum(axis=1)) + 1e-9
    return float(np.mean((a * b).sum(axis=1) / den))


def _deemphasis(x, fs, tau_us):
    # one-pole IIR de-emphasis
    if tau_us <= 0:
        return x
    a = np.exp(-1.0 / (fs * tau_us * 1e-6))
    y = np.empty_like(x)
    acc = 0.0
    for i in range(x.size):              # short signals; fine for offline/recorded I/Q
        acc = (1 - a) * x[i] + a * acc
        y[i] = acc
    return y


# ---------------------------------------------------------------------------- pipeline stages

def fm_demodulate(iq: "np.ndarray", cfg: DemodConfig) -> "np.ndarray":
    """Complex I/Q -> baseband composite (CVBS-like) real signal.

    Quadrature discriminator  v[n] = angle(x[n] * conj(x[n-1])), impulse ("FM click") clip, low-pass to
    cfg.video_bandwidth, and de-emphasis (one-pole IIR, cfg.deemphasis_us).
    """
    x = np.asarray(iq, dtype=np.complex64)
    v = np.angle(x[1:] * np.conj(x[:-1])).astype(np.float32)
    m = np.median(v); s = 1.4826 * np.median(np.abs(v - m)) + 1e-9
    v = np.clip(v, m - 6 * s, m + 6 * s)                       # drop FM clicks
    v = _deemphasis(v, cfg.sample_rate, cfg.deemphasis_us)
    return _fir_lowpass(v, cfg.sample_rate, cfg.video_bandwidth)


def recover_sync(cvbs: "np.ndarray", cfg: DemodConfig) -> dict:
    """Find NTSC timing in the composite signal.

    Heavy LPF for a clean sync edge, sync-tip = low percentile of the level distribution (adaptive
    threshold), horizontal lock at cfg.line_freq by snapping detected sync tips to the expected period.
    """
    spl = cfg.sample_rate / cfg.line_freq
    s = _fir_lowpass(cvbs, cfg.sample_rate, 0.3e6)
    lo = np.percentile(s, 2.0); med = np.median(s)
    thr = lo + 0.35 * (med - lo)
    below = s < thr
    tips = np.where((~below[:-1]) & (below[1:]))[0] + 1
    if tips.size == 0:
        return {"line_starts": [], "spl": spl, "threshold": float(thr)}
    starts = [int(tips[0])]; pos = tips[0]; win = 0.12 * spl
    while pos + spl < cvbs.size:
        pred = pos + spl
        cand = tips[(tips > pred - win) & (tips < pred + win)]
        nxt = cand[np.argmin(np.abs(cand - pred))] if cand.size else pred
        starts.append(int(round(nxt))); pos = nxt
    return {"line_starts": starts, "spl": spl, "threshold": float(thr)}


def decode_fields(cvbs: "np.ndarray", sync: dict, cfg: DemodConfig) -> Iterator[Field]:
    """Yield one Field (per ring snapshot here): resample each active line, TBC-clamp to the back porch,
    stack. Chroma is attempted only when cfg.color and a coherent burst is present (else None)."""
    fs = cfg.sample_rate
    starts = sync.get("line_starts", [])
    if not starts:
        return
    luma_src = _fir_lowpass(_fir_notch(cvbs, fs, cfg.subcarrier, 1.1e6), fs, 3.2e6)  # notch herringbone
    sync_m = _fir_lowpass(cvbs, fs, 0.5e6)                                           # for the sync-height gate
    sync_w = int(round(4.7e-6 * fs))
    bp0 = sync_w + int(round(1.5e-6 * fs)); bp1 = bp0 + int(round(2.5e-6 * fs))      # back porch (black)
    a0 = int(round(9.4e-6 * fs)); a1 = a0 + int(round(52.0e-6 * fs))                 # active video
    W = a1 - a0
    idx = np.arange(W)
    xs = np.linspace(0, W - 1, cfg.out_width)

    # per-line measurements: sync height (back porch - sync tip) and FM-click count in the active video
    meas = []
    for s0 in starts:
        if s0 + a1 > luma_src.size:
            meas.append(None); continue
        tip = float(sync_m[s0:s0 + sync_w].min())
        porch = float(np.median(sync_m[s0 + bp0:s0 + bp1]))
        dj = np.abs(np.diff(cvbs[s0 + a0:s0 + a1]))
        thr = np.median(dj) + 8 * (1.4826 * np.median(np.abs(dj - np.median(dj))) + 1e-9)
        meas.append((s0, porch - tip, int(np.count_nonzero(dj > thr))))

    sh = np.array([m[1] for m in meas if m is not None], np.float32)
    msh = float(np.median(sh)) if sh.size else 1.0

    # Per-line sync-height gate, then flywheel coast (a bad line is replaced by the last good one, so no
    # flashing garbage row). A clean line's sync pulse is a consistent depth; a dropout/noise line is not.
    # (FM clicks are already clipped in fm_demodulate; sharp picture edges are not "clicks", so the click
    #  count is kept in meta for information only, not gated on. Per-line *video* gating is a later stage:
    #  vertical correlation does not separate a herringbone-garbage line from real content, since the
    #  herringbone is itself vertically periodic.)
    rows = []; good_rows = []; last_good = None; n_good = 0; n_coast = 0
    for m in meas:
        sync_ok = m is not None and (0.6 * msh <= m[1] <= 1.6 * msh)
        if sync_ok:
            s0 = m[0]
            black = np.median(luma_src[s0 + bp0:s0 + bp1])
            last_good = np.interp(xs, idx, luma_src[s0 + a0:s0 + a1] - black)
            rows.append(last_good); good_rows.append(last_good); n_good += 1
        elif last_good is not None:
            rows.append(last_good); n_coast += 1
        # else: no good line yet — skip leading garbage
    if not rows:
        return
    y = np.asarray(rows, np.float32)
    blk = np.percentile(y, 4); wht = np.percentile(y, 99)
    y = np.clip((y - blk) / (wht - blk + 1e-6), 0, 1).astype(np.float32)
    # Field coherence = mean correlation between adjacent *good* scan lines (coasted duplicates would
    # read as 1.0 and inflate it, so they are excluded). A live antenna's picture is vertically coherent
    # (~0.5-0.9); a dead/overloaded chain is near zero. Used to pick the better antenna in diversity, and
    # as a conservative usability flag (threshold only catches the obviously dead captures, not a
    # herringbone capture like s4_3 that is coherent but not real video — that needs a later stage).
    coh = _field_coherence(np.asarray(good_rows, np.float32)) if len(good_rows) >= 3 else 0.0
    usable = coh >= cfg.coherence_min
    yield Field(luma=y, t=0.0, chroma=None,
                meta={"lines": len(rows), "good": n_good, "coasted": n_coast,
                      "coherence": coh, "usable": bool(usable),
                      "spl": sync["spl"], "color": False,
                      "note": "monochrome; sync-height gate + flywheel coast"})


def demodulate(iq_source: "Iterator[np.ndarray]", cfg: Optional[DemodConfig] = None) -> Iterator[Field]:
    """Top-level: stream of I/Q blocks -> stream of Fields. Composes the stages above."""
    cfg = cfg or DemodConfig()
    if np is None:
        raise RuntimeError("numpy is required to run the demodulator")
    import dataclasses
    for block in iq_source:
        c = cfg
        if cfg.sample_rate <= 0:                 # auto-detect the rate from the line periodicity
            rate, _ = detect_sample_rate(block)
            c = dataclasses.replace(cfg, sample_rate=rate)
        cvbs = fm_demodulate(block, c)
        sync = recover_sync(cvbs, c)
        for fld in decode_fields(cvbs, sync, c):
            fld.meta.setdefault("sample_rate", c.sample_rate)
            yield fld


def synth_ntsc_fm(image, cfg: Optional["DemodConfig"] = None, deviation_hz: float = 3_000_000.0,
                  noise: float = 0.0, seed: int = 0):
    """Synthesize an FM-modulated NTSC-over-FM I/Q stream from a known grayscale image (ground truth),
    so the demodulator can be tested end to end without hardware. `image` is 2D (lines x cols), 0..1.
    Levels: sync tip < black(0) < white(1). Returns complex64 baseband I/Q at cfg.sample_rate."""
    cfg = cfg or DemodConfig()
    fs = cfg.sample_rate if cfg.sample_rate > 0 else 15_360_000.0
    img = np.clip(np.asarray(image, np.float32), 0.0, 1.0)
    spl = int(round(fs / cfg.line_freq))
    sync_w = int(round(4.7e-6 * fs))
    a0 = int(round(9.4e-6 * fs)); aw = int(round(52.0e-6 * fs))
    SYNC, BLACK, WHITE = -0.4, 0.0, 1.0
    comp = np.full((img.shape[0], spl), BLACK, np.float32)
    comp[:, :sync_w] = SYNC
    xs = np.linspace(0, img.shape[1] - 1, aw)
    for i in range(img.shape[0]):
        comp[i, a0:a0 + aw] = BLACK + (WHITE - BLACK) * np.interp(xs, np.arange(img.shape[1]), img[i])
    comp = comp.reshape(-1)
    phase = np.cumsum(2 * np.pi * deviation_hz / fs * comp).astype(np.float64)
    iq = np.exp(1j * phase).astype(np.complex64)
    if noise > 0:
        rng = np.random.default_rng(seed)
        iq = iq + (noise * (rng.standard_normal(iq.size) + 1j * rng.standard_normal(iq.size))).astype(np.complex64)
    return iq


def synth_ntsc_fm_color(rgb, cfg: Optional["DemodConfig"] = None, deviation_hz: float = 3_000_000.0,
                        burst_amp: float = 0.3, chroma_amp: float = 0.5, noise: float = 0.0, seed: int = 0):
    """Synthesize a COLOUR NTSC-over-FM I/Q stream from a known RGB image (ground truth): luma plus a
    3.579545 MHz chroma subcarrier (U*sin + V*cos) and a colour burst at 180 deg on the back porch."""
    cfg = cfg or DemodConfig()
    fs = cfg.sample_rate if cfg.sample_rate > 0 else 15_360_000.0
    rgb = np.clip(np.asarray(rgb, np.float32), 0, 1)
    H, W = rgb.shape[:2]
    Y = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    U = 0.492 * (rgb[..., 2] - Y); V = 0.877 * (rgb[..., 0] - Y)
    spl = int(round(fs / cfg.line_freq)); sw = int(round(4.7e-6 * fs))
    a0 = int(round(9.4e-6 * fs)); aw = int(round(52.0e-6 * fs))
    bq0 = sw + int(round(0.6e-6 * fs)); bq1 = bq0 + int(round(2.5e-6 * fs))
    SYNC, BLACK = -0.4, 0.0
    comp = np.full((H, spl), BLACK, np.float32); comp[:, :sw] = SYNC
    xs = np.linspace(0, W - 1, aw); ci = np.arange(W)
    wline = (2 * np.pi * cfg.subcarrier / fs * np.arange(H * spl)).reshape(H, spl)
    for i in range(H):
        yv = np.interp(xs, ci, Y[i]); uv = np.interp(xs, ci, U[i]); vv = np.interp(xs, ci, V[i])
        ph = wline[i, a0:a0 + aw]
        comp[i, a0:a0 + aw] = yv + chroma_amp * (uv * np.sin(ph) + vv * np.cos(ph))
        comp[i, bq0:bq1] = BLACK + burst_amp * np.sin(wline[i, bq0:bq1] + np.pi)
    comp = comp.reshape(-1)
    iq = np.exp(1j * np.cumsum(2 * np.pi * deviation_hz / fs * comp)).astype(np.complex64)
    if noise > 0:
        rng = np.random.default_rng(seed)
        iq = iq + (noise * (rng.standard_normal(iq.size) + 1j * rng.standard_normal(iq.size))).astype(np.complex64)
    return iq


def demodulate_color(iq, cfg: Optional["DemodConfig"] = None, chroma_gain: float = 0.5):
    """Decode a colour NTSC-over-FM stream to RGB (burst-locked chroma). Returns a Field whose `chroma`
    is the (H, out_width, 3) RGB image, meta['color']=True and meta['burst_coherence'] in 0..1 (how
    phase-stable the colour burst is: ~1 for real colour, low for a monochrome source where chroma is
    just noise)."""
    cfg = cfg or DemodConfig()
    import dataclasses
    c = cfg if cfg.sample_rate > 0 else dataclasses.replace(cfg, sample_rate=detect_sample_rate(iq)[0])
    fs = c.sample_rate
    cvbs = fm_demodulate(iq, c); sync = recover_sync(cvbs, c); starts = sync["line_starts"]
    luma = _fir_lowpass(_fir_notch(cvbs, fs, c.subcarrier, 1.1e6), fs, 3.2e6)
    chroma_bp = cvbs - _fir_notch(cvbs, fs, c.subcarrier, 1.1e6)
    ref = np.exp(-1j * 2 * np.pi * c.subcarrier / fs * np.arange(cvbs.size)).astype(np.complex64)
    cde = (chroma_bp * ref).astype(np.complex64)
    sw = int(round(4.7e-6 * fs)); a0 = int(round(9.4e-6 * fs)); aw = int(round(52.0e-6 * fs))
    bq0 = sw + int(round(0.6e-6 * fs)); bq1 = bq0 + int(round(2.5e-6 * fs))
    bp0 = sw + int(round(1.5e-6 * fs)); bp1 = bp0 + int(round(2.5e-6 * fs))
    xo = np.linspace(0, aw - 1, c.out_width); io = np.arange(aw)
    klp = int(round(fs / 1.2e6)); klp += (klp + 1) % 2; ker = np.ones(klp, np.float32) / klp
    Ys, Us, Vs, bursts = [], [], [], []
    for s0 in starts:
        if s0 + a0 + aw > cvbs.size:
            continue
        blk = np.median(luma[s0 + bp0:s0 + bp1])
        Bb = cde[s0 + bq0:s0 + bq1].mean(); bursts.append(Bb)
        cact = cde[s0 + a0:s0 + a0 + aw] * np.exp(-1j * (np.angle(Bb) - np.pi))   # burst(180) -> +U axis
        cu = np.convolve(cact.real, ker, "same"); cv = np.convolve(cact.imag, ker, "same")
        g = chroma_gain / (abs(Bb) + 1e-9)
        Ys.append(np.interp(xo, io, luma[s0 + a0:s0 + a0 + aw] - blk))
        Us.append(np.interp(xo, io, cu) * g); Vs.append(np.interp(xo, io, cv) * g)
    if not Ys:
        return None
    Yf = np.asarray(Ys, np.float32); Uf = np.asarray(Us, np.float32); Vf = np.asarray(Vs, np.float32)
    blk = np.percentile(Yf, 4); wht = np.percentile(Yf, 99)
    Yn = np.clip((Yf - blk) / (wht - blk + 1e-6), 0, 1)
    rgb = np.clip(np.stack([Yn + 1.140 * Vf, Yn - 0.395 * Uf - 0.581 * Vf, Yn + 2.032 * Uf], -1), 0, 1).astype(np.float32)
    b = np.asarray(bursts); bc = float(abs(np.mean(b / (np.abs(b) + 1e-9)))) if b.size else 0.0
    return Field(luma=Yn, t=0.0, chroma=rgb,
                 meta={"lines": len(Ys), "color": True, "burst_coherence": bc,
                       "sample_rate": fs, "note": "colour: burst-locked chroma -> RGB"})


def detect_sample_rate(iq, candidates=(7_680_000.0, 15_360_000.0, 30_720_000.0),
                       line_freq: float = 15_734.264):
    """Auto-detect the I/Q sample rate from the NTSC line periodicity (line = 63.556 us, fixed in time).
    FFT autocorrelation of the FM-demod signal peaks at the line period in samples; rate = lag * line_freq,
    snapped to the nearest candidate. Returns (rate, lag_samples)."""
    x = np.asarray(iq, dtype=np.complex64)
    v = np.angle(x[1:] * np.conj(x[:-1])).astype(np.float32)
    v = v - v.mean()
    n = 1 << int(np.ceil(np.log2(v.size * 2)))
    F = np.fft.rfft(v, n)
    ac = np.fft.irfft(F * np.conj(F), n)[:v.size]
    lo = int((min(candidates) / line_freq) * 0.8)
    hi = min(int((max(candidates) / line_freq) * 1.2), ac.size - 1)
    lag = lo + int(np.argmax(ac[lo:hi]))
    rate = lag * line_freq
    return float(min(candidates, key=lambda c: abs(c - rate))), lag


def read_iq_single(path: str) -> "np.ndarray":
    """Read a `single` recording: raw signed 16-bit LE, interleaved [I, Q].
    A recording cut short may end inside a sample: that last incomplete sample is left out."""
    v = np.fromfile(path, dtype="<i2").astype(np.float32)
    v = v[:v.size - v.size % 2]
    return (v[0::2] + 1j * v[1::2]).astype(np.complex64)


def read_iq_pair(path: str):
    """Read a `pair` recording (two RX chains): 16-bit LE [Ia, Qa, Ib, Qb]. Returns (lane0, lane1).
    An incomplete last sample is left out, as in read_iq_single."""
    v = np.fromfile(path, dtype="<i2").astype(np.float32)
    v = v[:v.size - v.size % 4].reshape(-1, 4)
    za = (v[:, 0] + 1j * v[:, 1]).astype(np.complex64)
    zb = (v[:, 2] + 1j * v[:, 3]).astype(np.complex64)
    return za, zb


def _lane_prep(iq, cfg):
    """Internal: FM-demod + luma/sync-signal + line starts for one lane. Returns (luma, sm, starts, c)."""
    import dataclasses
    c = cfg if cfg.sample_rate > 0 else dataclasses.replace(cfg, sample_rate=detect_sample_rate(iq)[0])
    fs = c.sample_rate
    cvbs = fm_demodulate(iq, c); starts = recover_sync(cvbs, c)["line_starts"]
    luma = _fir_lowpass(_fir_notch(cvbs, fs, c.subcarrier, 1.1e6), fs, 3.2e6)
    sm = _fir_lowpass(cvbs, fs, 0.5e6)
    return luma, sm, starts, c


def _lane_extract(luma, sm, starts, c):
    """Internal: per-line (resampled active row, sync height, good flag, noise residual) at the given
    line starts. Noise residual (row minus its smoothed self) is the per-line video-quality metric —
    it separates real video from noise, unlike sync height which survives video noise."""
    fs = c.sample_rate
    sw = int(round(4.7e-6 * fs)); bp0 = sw + int(round(1.5e-6 * fs)); bp1 = bp0 + int(round(2.5e-6 * fs))
    a0 = int(round(9.4e-6 * fs)); a1 = a0 + int(round(52.0e-6 * fs)); W = a1 - a0
    xs = np.linspace(0, W - 1, c.out_width); idx = np.arange(W); ker = np.ones(9, np.float32) / 9
    rows, sh = [], []
    for s0 in starts:
        if s0 < 0 or s0 + a1 > luma.size:
            rows.append(np.zeros(c.out_width, np.float32)); sh.append(0.0); continue
        tip = float(sm[s0:s0 + sw].min()); porch = float(np.median(sm[s0 + bp0:s0 + bp1]))
        black = np.median(luma[s0 + bp0:s0 + bp1])
        rows.append(np.interp(xs, idx, luma[s0 + a0:s0 + a1] - black)); sh.append(porch - tip)
    rows = np.asarray(rows, np.float32); sh = np.asarray(sh, np.float32)
    msh = float(np.median(sh[sh > 0])) if np.any(sh > 0) else 1.0
    good = (sh >= 0.6 * msh) & (sh <= 1.6 * msh)
    noise = np.array([float(np.std(r - np.convolve(r, ker, "same"))) for r in rows], np.float32) if len(rows) else np.zeros(0, np.float32)
    return rows, sh, good, noise


def demodulate_diversity_perline(lane0: "np.ndarray", lane1: "np.ndarray",
                                 cfg: Optional[DemodConfig] = None) -> Optional[Field]:
    """Per-line two-antenna diversity: for each scan line, take the antenna whose line is good and, when
    both are good, the quieter one. Recovers a full picture when each antenna fades on a different part of the frame,
    which whole-field selection cannot. Falls back to coast where neither line is good."""
    cfg = cfg or DemodConfig()
    if cfg.sample_rate <= 0:                 # one clock feeds both antennas: the rate comes from the better one,
        import dataclasses                   # a dead antenna gives a wrong rate (b5_0c.iq: 7.68 for 30.72 MS/s)
        best = demodulate_diversity(lane0, lane1, cfg)
        if best is None:
            return None
        cfg = dataclasses.replace(cfg, sample_rate=best.meta["sample_rate"])
    L0 = _lane_prep(lane0, cfg); L1 = _lane_prep(lane1, cfg)
    rate = L0[3].sample_rate
    # share one line grid so row i of each lane is the same scan line. Use the lane whose own sync found
    # more lines as the reference grid, and extract both lanes at it.
    e0a = _lane_extract(*L0); e1a = _lane_extract(*L1)
    ref = L0[2] if int(e0a[2].sum()) >= int(e1a[2].sum()) else L1[2]
    r0, s0, g0, nz0 = _lane_extract(L0[0], L0[1], ref, L0[3])
    r1, s1, g1, nz1 = _lane_extract(L1[0], L1[1], ref, L1[3])
    n = min(len(r0), len(r1))
    if n == 0:
        return None
    out, good_rows, last = [], [], None
    picks = [0, 0]
    for i in range(n):
        pick = None
        if g0[i] and g1[i]:
            pick = 0 if nz0[i] <= nz1[i] else 1     # both sync-ok: take the quieter (less noisy) line
        elif g0[i]:
            pick = 0
        elif g1[i]:
            pick = 1
        if pick is not None:
            row = r0[i] if pick == 0 else r1[i]
            last = row; good_rows.append(row); out.append(row); picks[pick] += 1
        elif last is not None:
            out.append(last)
    if not out:
        return None
    y = np.asarray(out, np.float32)
    blk = np.percentile(y, 4); wht = np.percentile(y, 99)
    y = np.clip((y - blk) / (wht - blk + 1e-6), 0, 1).astype(np.float32)
    coh = _field_coherence(np.asarray(good_rows, np.float32)) if len(good_rows) >= 3 else 0.0
    return Field(luma=y, t=0.0, chroma=None,
                 meta={"lines": len(out), "good": len(good_rows), "coherence": coh,
                       "usable": bool(coh >= cfg.coherence_min), "sample_rate": rate,
                       "diversity": {"mode": "per-line", "from_lane0": picks[0], "from_lane1": picks[1]}})


def demodulate_diversity(lane0: "np.ndarray", lane1: "np.ndarray",
                         cfg: Optional[DemodConfig] = None) -> Optional[Field]:
    """Two-antenna diversity *selection*: decode each lane, keep the field with the higher vertical
    coherence (the live antenna — sync-line count alone is fooled by a coherent-looking garbage chain).
    (A first, simple diversity; true per-line MRC combining is a later roadmap stage.)"""
    cfg = cfg or DemodConfig()
    fa = next(demodulate(iter([lane0]), cfg), None)
    fb = next(demodulate(iter([lane1]), cfg), None)
    ca = fa.meta["coherence"] if fa else -1.0
    cb = fb.meta["coherence"] if fb else -1.0
    best = fa if ca >= cb else fb
    if best is not None:
        best.meta["diversity"] = {"lane0_coh": round(ca, 3), "lane1_coh": round(cb, 3),
                                  "picked": 0 if ca >= cb else 1}
    return best


if __name__ == "__main__":
    import argparse
    import sys
    if np is None:
        sys.exit("numpy required")
    ap = argparse.ArgumentParser(description="AERORUSH analog-FPV FM/NTSC demodulator")
    ap.add_argument("input", help="recorded I/Q (.iq), 16-bit LE interleaved")
    ap.add_argument("output", help="output PGM")
    ap.add_argument("--rate", type=float, default=0.0, help="I/Q sample rate in Hz; 0 = auto-detect")
    ap.add_argument("--pair", action="store_true", help="two-antenna pair capture (uses diversity)")
    a = ap.parse_args()
    if a.rate and not 1e6 <= a.rate <= 1e8:      # 15.36 (MS/s) would never end
        sys.exit("--rate %g: give it in Hz, for example 15360000, or 0 to detect it" % a.rate)
    cfg = DemodConfig(sample_rate=a.rate)
    try:
        lanes = read_iq_pair(a.input) if a.pair else (read_iq_single(a.input),)
    except OSError as exc:
        sys.exit("%s: cannot read file: %s" % (a.input, exc.strerror or exc))
    if lanes[0].size < 4000:                     # two lines at 30.72 MS/s, the highest rate
        sys.exit("%s: recording is too short to hold a picture" % a.input)
    if a.pair:
        fld = demodulate_diversity(lanes[0], lanes[1], cfg)
    else:
        fld = next(demodulate(iter(lanes), cfg), None)
    if fld is None:
        sys.exit("no field decoded")
    img = (np.repeat(fld.luma, 2, axis=0) * 255).astype(np.uint8)
    with open(a.output, "wb") as f:
        f.write(("P5\n%d %d\n255\n" % (img.shape[1], img.shape[0])).encode())
        f.write(img.tobytes())
    print("%s -> %s  (%dx%d, good=%d coherence=%.3f usable=%s rate=%.2f MS/s%s)" % (
        a.input, a.output, img.shape[1], img.shape[0], fld.meta["good"], fld.meta["coherence"],
        fld.meta["usable"], fld.meta.get("sample_rate", cfg.sample_rate) / 1e6,
        ", diversity lane%d" % fld.meta["diversity"]["picked"] if "diversity" in fld.meta else ""))
    sys.exit(0)
