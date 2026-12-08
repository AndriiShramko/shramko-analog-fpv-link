# SPDX-License-Identifier: AGPL-3.0-or-later
"""Own minimax fit of atan(a), a in [0,1], as a*(c0 + c1 s + c2 s^2 + c3 s^3 [+ c4 s^4]), s = a^2.
Lawson's iteratively reweighted least squares converges to the minimax (equiripple) solution.
Coefficients are rounded to float32 and the max error is checked on a dense float32 grid."""
import numpy as np

def fit(deg):
    a = np.linspace(0.0, 1.0, 20001)
    s = a * a
    A = np.stack([a * s**k for k in range(deg)], axis=1)
    y = np.arctan(a)
    w = np.ones_like(a) / a.size
    for it in range(4000):
        W = np.sqrt(w)
        c, *_ = np.linalg.lstsq(A * W[:, None], y * W, rcond=None)
        e = np.abs(A @ c - y)
        w = w * e
        w /= w.sum()
    return c

def check(c):
    c32 = np.array(c, dtype=np.float32)
    a = np.linspace(0.0, 1.0, 2000001, dtype=np.float32)
    s = a * a
    r = np.zeros_like(a)
    for k in reversed(range(len(c32))):
        r = r * s + c32[k]
    r = r * a
    return float(np.max(np.abs(r.astype(np.float64) - np.arctan(a.astype(np.float64))))), c32

for deg in (4, 5):
    c = fit(deg)
    err, c32 = check(c)
    print(deg, "coefs", ", ".join("%.9ef" % x for x in c32), " max err %.3e rad" % err)
