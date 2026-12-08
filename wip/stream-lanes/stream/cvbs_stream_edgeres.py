"""Proof 3 diagnosis: per-row horizontal shift stream vs cvbs_snap, and each decoder's sync-edge residual against a
straight-line H reference (the source's line period is constant over a ~10 ms snapshot).
usage: python3 -P edgeres.py <dump_pll> <dump_raw> <mine.pgm> <snap.pgm> [step_samples_per_px]
dump lines: row field sync flags e thr L  (test_cvbs_stream --dump)"""
import sys
import numpy as np

def pgm(fn):
    b = open(fn, 'rb').read()
    parts = b.split(maxsplit=4)
    w, h = int(parts[1]), int(parts[2])
    return np.frombuffer(parts[4][:w * h], np.uint8).reshape(h, w).astype(float)

def dump(fn):
    d = {}
    for ln in open(fn):
        r, f, s, fl, e, thr, L = ln.split()
        d[int(r)] = (int(fl), float(e), float(thr), float(L))
    return d

dp, dr = dump(sys.argv[1]), dump(sys.argv[2])
mine, snap = pgm(sys.argv[3]), pgm(sys.argv[4])
step = float(sys.argv[5]) if len(sys.argv) > 5 else 52.6 * 15.36 / 640.0
x = np.arange(640.0)

def best_shift(a, b):
    """d (px) minimising sum (a[x] - b[x + d])^2 over x in 40..600, b linearly interpolated"""
    xs = x[40:600]
    ds = np.arange(-4.0, 4.0001, 0.05)
    err = [np.mean((a[40:600] - np.interp(xs + d, x, b)) ** 2) for d in ds]
    i = int(np.argmin(err))
    return ds[i], err[i], np.mean((a[40:600] - b[40:600]) ** 2)

rows = [r for r in sorted(dp) if not (dp[r][0] & 4) and snap[r].any() and mine[r].any()]
sh, e0, e1 = [], [], []
for r in rows:
    d, eb, ez = best_shift(mine[r], snap[r])
    sh.append(d); e0.append(ez); e1.append(eb)
sh = np.array(sh)
mse0, mse1 = np.mean(e0), np.mean(e1)
print(f"common clean rows {len(rows)}: PSNR as is {10*np.log10(255**2/mse0):.2f} dB, after the best sub-pixel shift per row "
      f"{10*np.log10(255**2/mse1):.2f} dB; shift snap vs stream px: mean {sh.mean():+.2f} rms {np.sqrt(np.mean(sh**2)):.2f} "
      f"sd {sh.std():.2f}")
# straight-line H reference through the stream's raw edges (pll a=1), robust (2 passes, 3 sigma)
rr = np.array([r for r in sorted(dr) if r in dp])
er = np.array([dr[r][1] for r in rr])
m = np.ones(len(rr), bool)
for _ in range(3):
    A = np.vstack([np.ones(m.sum()), rr[m]]).T
    c, *_ = np.linalg.lstsq(A, er[m], rcond=None)
    res = er - (c[0] + c[1] * rr)
    s = np.std(res[m])
    m = np.abs(res) < 3 * s + 0.5
print(f"line fit through {m.sum()} of {len(rr)} raw stream edges: L = {c[1]:.4f} samples")
fit = dict(zip(rr, c[0] + c[1] * rr))
rp = np.array([dp[r][1] - fit[r] for r in rows])
rraw = np.array([dr[r][1] - fit[r] if r in dr else np.nan for r in rows])
rs = rp - sh * step              # snap's edge: its row content sits d px right of ours -> its edge is d*step earlier
for name, v in (("stream PLL (a=0.25)", rp), ("stream raw edges (a=1)", rraw), ("cvbs_snap (from row shift)", rs)):
    v = v[~np.isnan(v)]
    print(f"  residual vs line fit, {name:28s}: rms {np.sqrt(np.mean((v - v.mean())**2)):.2f} samples "
          f"(mean {v.mean():+.2f}, max |.| {np.max(np.abs(v - v.mean())):.2f}) n={len(v)}")
def robust(v):
    v = v[~np.isnan(v)]
    return 1.4826 * np.median(np.abs(v - np.median(v)))
print(f"  robust sigma (1.4826 MAD): stream PLL {robust(rp):.2f}, stream raw {robust(rraw):.2f}, snap {robust(rs):.2f} samples")
# after the per-row shift, a per-row gain + offset fit (levels: causal 9-line clamp vs snap's centred +-4 window)
se1, se2 = [], []
for r, d in zip(rows, sh):
    b = np.interp(x[40:600] + d, x, snap[r]); a = mine[r][40:600]
    A = np.vstack([a, np.ones_like(a)]).T
    k, *_ = np.linalg.lstsq(A, b, rcond=None)
    se1.append(np.mean((a - b) ** 2)); se2.append(np.mean((A @ k - b) ** 2))
print(f"after the shift: PSNR {10*np.log10(255**2/np.mean(se1)):.2f} dB, plus per-row gain+offset {10*np.log10(255**2/np.mean(se2)):.2f} dB")
if len(sys.argv) > 6:
    # estimator check: the stream's own raw-edge render vs its PLL render, true shift known from the dumps
    mraw = pgm(sys.argv[6])
    err = []
    for r in rows:
        if r not in dr or not mraw[r].any():
            continue
        d, _, _ = best_shift(mine[r], mraw[r])
        err.append(d + (dr[r][1] - dp[r][1]) / step)
    err = np.array(err)
    print(f"shift estimator check on {len(err)} rows: error rms {np.sqrt(np.mean(err**2)):.3f} px "
          f"({np.sqrt(np.mean(err**2)) * step:.3f} samples), max {np.max(np.abs(err)):.3f} px")
thr = np.array([dp[r][2] for r in rows])
print(f"stream slicer level over these rows: mean {thr.mean():.2f} codes, sd {thr.std():.2f}")
