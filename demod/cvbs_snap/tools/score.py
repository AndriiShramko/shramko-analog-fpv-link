# SPDX-License-Identifier: AGPL-3.0-or-later
"""Texture score of decoded fields: per written row, the share of AC power at horizontal periods 5..16 px
(the herringbone band, metric M1 of the stale-rows analysis), thresholded at the p99 of a clean reference field.
Usage: python -P score.py ref.pgm a.pgm [b.pgm ...]   (also writes a side-by-side PNG of the inputs)"""
import os
import sys
import numpy as np


def load_pgm(p):
    with open(p, "rb") as f:
        assert f.readline().strip() == b"P5"
        w, h = map(int, f.readline().split())
        f.readline()
        return np.frombuffer(f.read(w * h), np.uint8).reshape(h, w)


def share(img):
    x = img[:, 8:632].astype(np.float64)
    x = x - x.mean(axis=1, keepdims=True)
    w = np.hanning(x.shape[1])
    P = np.abs(np.fft.rfft(x * w, axis=1)) ** 2
    f = np.fft.rfftfreq(x.shape[1])
    per = np.where(f > 0, 1.0 / np.maximum(f, 1e-12), 1e12)
    band = (per >= 5) & (per <= 16)
    return P[:, band].sum(axis=1) / (P[:, 1:].sum(axis=1) + 1e-9)


if len(sys.argv) < 3:
    print("usage: python -P score.py ref.pgm a.pgm [b.pgm ...]  (needs the clean reference and at least one picture)", file=sys.stderr)
    sys.exit(2)
ref = load_pgm(sys.argv[1])
rs = share(ref)[8:]
thr = float(np.percentile(rs, 99))
print(f"threshold (ref p99) = {thr:.3f}")
imgs = []
for p in sys.argv[2:]:
    im = load_pgm(p)
    imgs.append(im)
    written = im[:, 8:632].std(axis=1) > 1.0
    s = share(im)
    tex = (s > thr) & written
    print(f"{p:60s} written={int(written.sum()):3d} textured={int(tex.sum()):3d} ({(tex.sum() / max(1, written.sum())) * 100:5.1f}%)  median share={np.median(s[written]) if written.any() else 0:.3f}")
try:
    from PIL import Image
    h = max(i.shape[0] for i in imgs)
    canvas = np.zeros((h, sum(i.shape[1] for i in imgs) + 8 * (len(imgs) - 1)), np.uint8)
    x = 0
    for i in imgs:
        canvas[: i.shape[0], x: x + i.shape[1]] = i
        x += i.shape[1] + 8
    first = sys.argv[2]
    out = os.path.join(os.path.dirname(first), os.path.splitext(os.path.basename(first))[0] + "_compare.png")
    Image.fromarray(canvas).resize((canvas.shape[1], canvas.shape[0] * 2), Image.NEAREST).save(out)
    print("wrote", out)
except ImportError:
    pass
