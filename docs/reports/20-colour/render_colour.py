# SPDX-License-Identifier: AGPL-3.0-or-later
# -*- coding: utf-8 -*-
"""Render the issue #20 colour figures and print the per-field cost.

Every real-recording figure is luma (the established fm_ntsc.py 3-tap-comb
renderer) next to the colour row decoded by demod/dsp/chroma/chroma.py
(continuous-subcarrier burst lock + synchronous demod, ACC-style burst-referenced
chroma scale).  The synthetic figure stacks the same decoder over the three
chains the issue asks about: float phase, int8 @ 127 codes == pi, int8+fmk_decim2.

Writes next to this script:  s8_1_colour.png  s8_6_colour.png  bars_chains.png
and prints the stage timings (host numpy, this PC) for the report's cost section.

Run from the repo root:  python -X utf8 docs/reports/20-colour/render_colour.py
"""
import os
import sys
import time

import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(REPO, "demod"))
sys.path.insert(0, os.path.join(REPO, "demod", "dsp", "chroma"))
import fm_ntsc as F        # noqa: E402
import chroma as C         # noqa: E402

DATA = os.path.join(REPO, "demod", "data")
FS = C.FS_NTSC


def load_disc(path):
    """FM discriminator output of one single [I,Q] int16 recording, exactly the
    way the luma path computes it (fm_ntsc.SnapDecoder.decode_i16, single lane)."""
    raw = np.fromfile(path, dtype="<i2")
    steps = raw.size // 2
    n = steps - 1
    dc_i = np.float32(int(raw[0::2][:steps].sum(dtype=np.int64))) / np.float32(steps)
    dc_q = np.float32(int(raw[1::2][:steps].sum(dtype=np.int64))) / np.float32(steps)
    d = F._disc_single(raw, 0, 2, dc_i, dc_q, n)
    click = np.abs(d) > np.float32(2.6)
    vi = np.where(click, -1, np.arange(n, dtype=np.int64))
    lv = np.maximum.accumulate(vi)
    d = np.where(lv >= 0, d[np.maximum(lv, 0)], np.float32(0.0)).astype(np.float32)
    return d.astype(np.float64), n


def decode_colour(d, h_pos, fs, ppm_span=80.0):
    """The chroma chain on one stream: fit the subcarrier, measure the burst,
    robust phase reference, synchronous demod.  Returns (P, amp, phi_ref, R, t)."""
    t = {}
    t0 = time.perf_counter()
    w, _ = C.fit_subcarrier(d, h_pos, fs, C.FSC_NTSC, ppm_span=ppm_span)
    t["fit_subcarrier"] = time.perf_counter() - t0
    t0 = time.perf_counter()
    amp, phi, R = C.measure_burst(d, h_pos, w, fs)
    t["measure_burst"] = time.perf_counter() - t0
    t0 = time.perf_counter()
    phi_ref = C.phase_ref_robust(phi)
    t["phase_ref_robust"] = time.perf_counter() - t0
    t0 = time.perf_counter()
    P = C.demod_chroma(d, h_pos, w, phi_ref, fs)
    t["demod_chroma"] = time.perf_counter() - t0
    return P, w, amp, phi_ref, R, t


def render_luma_rows(d, h_pos, fs):
    """Luma rows in detection order with the fm_ntsc.py per-line renderer (3-tap
    half-subcarrier comb on the fs/8 boxcar, sync-height normalisation), using
    demod_chroma's line-fit condition so the rows align 1:1 with its P rows."""
    us = fs / 1e6
    a0, ad = C.ACT_US
    i0 = int(a0 * us)
    i1 = int(ad * us)
    step = (ad * us) / F.W
    half = 0.5 * fs / C.FSC_NTSC
    g_v = F._boxcar(d.astype(np.float32), F._round_i(np.float32(fs) / np.float32(8.0e6)))
    n = len(d)
    rows = np.full((len(h_pos), F.W), np.nan)
    for i, p in enumerate(h_pos):
        pi = int(p)
        if pi + i0 + i1 + 2 >= n:
            continue
        lt = F._window_mean(d, pi + int(1.0 * us), pi + int(3.5 * us))
        lb = F._window_mean(d, pi + int(5.6 * us), pi + int(8.6 * us))
        sh = lb - lt
        if sh <= 0:
            continue
        gain = 102.0 / sh
        bias = -lb * gain + 0.5
        xs = np.arange(F.W, dtype=np.float64)
        pos = pi + a0 * us + xs * step
        pm = pos - half
        pp = pos + half
        qi = pos.astype(np.int64); mi = pm.astype(np.int64); pi_ = pp.astype(np.int64)
        f0 = pos - qi; fm = pm - mi; fp = pp - pi_
        c0 = g_v[qi] + f0 * (g_v[qi + 1] - g_v[qi])
        cm = g_v[mi] + fm * (g_v[mi + 1] - g_v[mi])
        cp = g_v[pi_] + fp * (g_v[pi_ + 1] - g_v[pi_])
        y = 0.5 * c0 + 0.25 * (cm + cp)
        rows[i] = np.clip(y * gain + bias, 0.0, 255.0)
    return rows


def colour_from_P(P, luma, amp_med):
    """(gray, color) uint8 arrays from the demodulated phasors.  The chroma scale
    is burst-referenced (ACC idea) at the SMPTE 170M levels: burst 20 IRE, NTSC
    U/V weights 0.492/0.877 converted per axis to BT.601 (chroma.uv_from_phasor).
    The former single 1/(1.5 * burst) scale came from the synthetic model and
    over-amplified real chroma (U x2.7, V x3.8)."""
    good = np.isfinite(P).all(axis=1) & np.isfinite(luma).all(axis=1)
    y = luma[good] / 255.0
    # render_luma_rows maps blanking to 0 and 100 IRE to 255 (sync = 40 IRE -> 102 codes,
    # no setup subtracted), so the chroma span is per 100 IRE as well: setup=0.
    U, V = C.uv_from_phasor(P[good], amp_med, setup=0.0)   # SMPTE 170M: burst on -U
    rgb = np.clip(C.yuv_to_rgb(y, U, V), 0.0, 1.0)
    return luma[good].astype(np.uint8), (rgb * 255).astype(np.uint8)


def save_side_by_side(gray, color, path):
    h = gray.shape[0]
    sep = np.full((h, 4, 3), 255, np.uint8)
    img = np.concatenate([np.repeat(gray[:, :, None], 3, axis=2), sep, color], axis=1)
    Image.fromarray(img).save(path)
    print("wrote %s (%dx%d)" % (os.path.basename(path), img.shape[1], img.shape[0]))


def render_recording(name):
    d, n = load_disc(os.path.join(DATA, name + ".iq"))
    t0 = time.perf_counter()
    h, tip, blank = C.detect_h(d, FS)
    t_detect = time.perf_counter() - t0
    P, w, amp, phi_ref, R, t = decode_colour(d, h, FS)
    luma = render_luma_rows(d, h, FS)
    amp_med = float(np.median(amp))
    gray, color = colour_from_P(P, luma, amp_med)
    save_side_by_side(gray, color, os.path.join(HERE, name + "_colour.png"))
    ppm = (w * FS / (2.0 * np.pi) / C.FSC_NTSC - 1.0) * 1e6
    print("%s: %d H lines, burst amp %.3f rad, R=%.3f, phi_ref=%+.1f deg, subcarrier %+.1f ppm"
          % (name, len(h), amp_med, R, np.degrees(phi_ref), ppm))
    print("   stage timings (host numpy, this PC): detect_h %.1f ms, fit_subcarrier %.1f ms,"
          " measure_burst %.1f ms, phase_ref_robust %.1f ms, demod_chroma %.1f ms"
          % (t_detect * 1e3, t["fit_subcarrier"] * 1e3, t["measure_burst"] * 1e3,
             t["phase_ref_robust"] * 1e3, t["demod_chroma"] * 1e3))
    return t_detect, t


def render_bars_figure():
    """The three chains the issue asks about, one decoded line each: float,
    int8 @ 127==pi, int8+fmk_decim2.  Stacked with labels."""
    v, info = C.gen_colorbars(int(FS * 0.0300), fs=FS, fh=C.FH_NTSC,
                              fsc=C.FSC_NTSC, ppm=0.0, ntsc_levels=True)
    cases = [
        ("float phase", v, FS),
        ("int8 @ 127 codes == pi", C.dequantise_int8(C.quantise_int8(v)), FS),
        ("int8 + fmk_decim2 (2-sample avg, 7.68 MS/s)",
         C.dequantise_int8(C.fmk_decim2(C.quantise_int8(v))), FS / 2.0),
    ]
    strips, labels = [], []
    for tag, sig, fs in cases:
        h, _, _ = C.detect_h(sig, fs)
        P, w, amp, phi_ref, R, _ = decode_colour(sig, h, fs)
        luma = render_luma_rows(sig, h, fs)
        gray, color = colour_from_P(P, luma, float(np.median(amp)))
        rows = np.arange(gray.shape[0])
        mid = rows[len(rows) // 2]
        # one decoded line, upscaled x3 vertically so the bars are readable
        strips.append(np.repeat(color[mid:mid + 1], 3, axis=0))   # (3, 640, 3)
        labels.append("%s   (burst R=%.3f)" % (tag, R))
    sep = 18
    lab_h = 16
    total_h = sum(s.shape[0] for s in strips) + len(strips) * (sep + lab_h)
    canvas = np.full((total_h, strips[0].shape[1], 3), 24, np.uint8)
    img = Image.fromarray(canvas)
    draw = ImageDraw.Draw(img)
    y = 0
    for strip, lab in zip(strips, labels):
        draw.rectangle([0, y, img.width, y + lab_h], fill=(24, 24, 24))
        draw.text((4, y + 2), lab, fill=(255, 255, 255))
        y += lab_h
        img.paste(Image.fromarray(strip), (0, y))
        y += strip.shape[0] + sep
    out = os.path.join(HERE, "bars_chains.png")
    img.save(out)
    print("wrote %s" % os.path.basename(out))


if __name__ == "__main__":
    render_recording("s8_1")
    render_recording("s8_6")
    render_bars_figure()
