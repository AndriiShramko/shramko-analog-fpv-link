# SPDX-License-Identifier: AGPL-3.0-or-later
"""Vertical jaggedness of decoded fields: mean |row(i) - row(i+1)| over pairs of written rows, after removing
each row's mean (so brightness steps between rows do not count, only shapes that shift sideways or scatter).
Usage: python -P vjag.py a.pgm b.pgm ...  Prints the whole field and its top/bottom halves."""
import sys
import numpy as np


def load_pgm(p):
    with open(p, "rb") as f:
        assert f.readline().strip() == b"P5"
        w, h = map(int, f.readline().split())
        f.readline()
        return np.frombuffer(f.read(w * h), np.uint8).reshape(h, w)


def jag(im, r0, r1):
    x = im[r0:r1, 8:632].astype(np.float64)
    written = x.std(axis=1) > 1.0
    x = x - x.mean(axis=1, keepdims=True)
    d = [np.abs(x[i] - x[i + 1]).mean() for i in range(len(x) - 1) if written[i] and written[i + 1]]
    return (np.mean(d) if d else float("nan")), len(d)


for p in sys.argv[1:]:
    im = load_pgm(p)
    h = im.shape[0]
    a, na = jag(im, 0, h)
    t, nt = jag(im, 0, h // 2)
    b, nb = jag(im, h // 2, h)
    print(f"{p:50s} all {a:6.2f} ({na:3d} pairs)  top {t:6.2f} ({nt:3d})  bottom {b:6.2f} ({nb:3d})")
