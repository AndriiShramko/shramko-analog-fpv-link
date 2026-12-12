#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""compare_chroma.py -- the colour port's PC gate: the live decoder's shm UV (colour_gate P_rows.bin) against the offline
reference demod/dsp/chroma/chroma.py (shramko-analog-fpv-link main, as docs/reports/20-colour/render_colour.py runs it:
fit_subcarrier, measure_burst, phase_ref_robust, synchronous demod, U/V = -P / (1.5 * median burst amp)).

The reference phasor is evaluated on the live decoder's own pixel grid (sync index + 9.5 us + x * 52.6 us / 640), so
only the chroma differs; Cb/Cr codes = 128 + 255 * (U, V) (full-range BT.601, the shm convention), averaged over the
pixel pair the shm stores. Prints the per-pair |dU| |dV| statistics and writes P_side.png: reference | live, both on
the live luma, rows in time order (each row drawn twice).

usage: python -X utf8 compare_chroma.py REFROOT in.iq P_rows.bin OUTPREFIX
  REFROOT: a tree with demod/fm_ntsc.py and demod/dsp/chroma/chroma.py (git archive of the public repo's main)
"""
import os
import sys

import numpy as np
from PIL import Image

ref, iq, rows_bin, outp = sys.argv[1:5]
sys.path.insert(0, os.path.join(ref, "demod"))
sys.path.insert(0, os.path.join(ref, "demod", "dsp", "chroma"))
import fm_ntsc as F   # noqa: E402
import chroma as C    # noqa: E402

FS = C.FS_NTSC
W = 640


def load_disc(path):
    """render_colour.py load_disc: single [I,Q] int16 -> discriminator, clicks held."""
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
    return d.astype(np.float64)


def ycc_rgb(y, cb, cr):
    cb = cb - 128.0
    cr = cr - 128.0
    rgb = np.stack([y + 1.402 * cr, y - 0.344136 * cb - 0.714136 * cr, y + 1.772 * cb], axis=-1)
    return np.clip(rgb + 0.5, 0, 255).astype(np.uint8)


d = load_disc(iq)
h, tip, blank = C.detect_h(d, FS)
w, _ = C.fit_subcarrier(d, h, FS, C.FSC_NTSC, ppm_span=80.0)
amp, phi, R = C.measure_burst(d, h, w, FS)
phi_ref = C.phase_ref_robust(phi)
amp_med = float(np.median(amp))
kk = np.arange(len(d), dtype=np.float64)
lp = C._boxcar_lp(d * np.exp(-1j * (w * kk + phi_ref)), C.lp_taps_null(w))

rec = np.dtype([("row", "<i4"), ("field", "<i4"), ("si", "<i8"), ("y", "u1", W), ("uv", "u1", W)])
rows = np.fromfile(rows_bin, dtype=rec)
rows = rows[np.argsort(rows["si"])]
us = FS / 1e6
step = 52.6 * us / W
xs = np.arange(W, dtype=np.float64)
DOFF = -1          # ph sample k (fmk_one_block) = disc sample k - 1 of load_disc (angle of z[k] * conj(z[k-1]))
ref_cb, ref_cr, dsync = [], [], []
for r in rows:
    p0 = float(r["si"] + DOFF)
    pos = p0 + 9.5 * us + xs * step
    i0 = pos.astype(np.int64)
    f0 = pos - i0
    P = 2.0 * (lp[i0] + f0 * (lp[i0 + 1] - lp[i0]))
    U = -P.real / (1.5 * amp_med)
    V = -P.imag / (1.5 * amp_med)
    cb = np.clip(128.0 + 255.0 * U, 0, 255)
    cr = np.clip(128.0 + 255.0 * V, 0, 255)
    ref_cb.append(0.5 * (cb[0::2] + cb[1::2]))
    ref_cr.append(0.5 * (cr[0::2] + cr[1::2]))
    dsync.append(float(h[np.argmin(np.abs(h - p0))] - p0))
ref_cb = np.array(ref_cb)
ref_cr = np.array(ref_cr)
my_cb = rows["uv"][:, 0::2].astype(np.float64)
my_cr = rows["uv"][:, 1::2].astype(np.float64)
on = ~((my_cb == 128).all(axis=1) & (my_cr == 128).all(axis=1))
du = np.abs(my_cb[on] - ref_cb[on]).ravel()
dv = np.abs(my_cr[on] - ref_cr[on]).ravel()
a = np.concatenate([ref_cb[on].ravel() - 128, ref_cr[on].ravel() - 128])
b = np.concatenate([my_cb[on].ravel() - 128, my_cr[on].ravel() - 128])
gain = float(np.dot(a, b) / max(np.dot(a, a), 1e-9))          # live = gain * reference (least squares)
zr = (ref_cb[on] - 128) + 1j * (ref_cr[on] - 128)
zm = (my_cb[on] - 128) + 1j * (my_cr[on] - 128)
strong = np.abs(zr) > 8
hue = np.degrees(np.angle(zm[strong] * np.conj(zr[strong]))) if strong.any() else np.array([np.nan])
print("ref: %d H lines, burst amp median %.4f rad, R %.3f, subcarrier %+.1f ppm" % (
    len(h), amp_med, R, (w * FS / (2 * np.pi) / C.FSC_NTSC - 1) * 1e6))
print("rows %d, colour rows %d, sync offset ref-live median %+.2f samples" % (len(rows), int(on.sum()), float(np.median(dsync))))
print("|dU| median %.2f  <=2 %.3f  <=8 %.3f   |dV| median %.2f  <=2 %.3f  <=8 %.3f" % (
    np.median(du), np.mean(du <= 2), np.mean(du <= 8), np.median(dv), np.mean(dv <= 2), np.mean(dv <= 8)))
print("chroma |C-128| median ref %.2f live %.2f; gain live/ref %.3f; hue live-ref median %+.1f deg (|ref| > 8: %d pairs)" % (
    float(np.median(np.abs(a))), float(np.median(np.abs(b))), gain, float(np.median(hue)), int(strong.sum())))
# env SWEEP=1: the same statistics for the live chroma scaled after the fact (U by g, V by g * kv; kv = 1 the decoder's
# NTSC-correct U/V ratio, kv = 1.1467 / 0.8131 the reference's symmetric one); clipping ignored, a guide for CVS_UV_GAIN
if os.environ.get("SWEEP"):
    for kv in (1.0, 1.14673 / 0.81312):
        for g in (1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.8):
            su = np.abs(128 + g * (my_cb[on] - 128) - ref_cb[on]).ravel()
            sv = np.abs(128 + g * kv * (my_cr[on] - 128) - ref_cr[on]).ravel()
            print("sweep kv %.3f g %.1f: |dU| med %.2f <=2 %.3f <=8 %.3f  |dV| med %.2f <=2 %.3f <=8 %.3f" % (
                kv, g, np.median(su), np.mean(su <= 2), np.mean(su <= 8), np.median(sv), np.mean(sv <= 2), np.mean(sv <= 8)))
# picture: reference | live, both on the live luma, rows in time order
y = rows["y"].astype(np.float64)
up = lambda c: np.repeat(c, 2, axis=1)
left = ycc_rgb(y, up(ref_cb), up(ref_cr))
right = ycc_rgb(y, up(my_cb), up(my_cr))
sep = np.full((len(rows), 6, 3), 255, np.uint8)
img = np.repeat(np.concatenate([left, sep, right], axis=1), 2, axis=0)
Image.fromarray(img).save(outp + "_side.png")
print("wrote %s_side.png (%dx%d): chroma.py reference | live decoder" % (outp, img.shape[1], img.shape[0]))
