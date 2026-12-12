"""bars_check.py -- colour lane (12.12.2026): decoded 75 % colour bars (gen_bars_ph --full --cbars through colour_gate)
against BT.601. Reads colour_gate's P_rows.bin (per row: int32 row, int32 field, int64 sync_index, 640 Y, 640 UV) and
writes P_bars.png (woven frame) plus a table: per bar the measured Y, Cb, Cr, the expected Cb, Cr on the measured luma
scale (white - black = 0.75 of full RGB), hue error in degrees and saturation ratio (measured / expected chroma length).
usage: python bars_check.py P [--gain G]    (--gain: what a CVS_UV_GAIN of G would give, applied to Cb-128, Cr-128)
"""
import sys, struct, math
import numpy as np
from PIL import Image

pre = sys.argv[1]
gain = float(sys.argv[sys.argv.index('--gain') + 1]) if '--gain' in sys.argv else 1.0
raw = open(pre + '_rows.bin', 'rb').read()
REC = 16 + 640 + 640
n = len(raw) // REC
Y = np.zeros((288, 640), np.float32); U = np.zeros((288, 640), np.float32); got = np.zeros(288, bool)
fld = {}
for i in range(n):
    r, f, si = struct.unpack_from('<iiq', raw, i * REC)
    if 0 <= r < 288:
        Y[r] = np.frombuffer(raw, np.uint8, 640, i * REC + 16)
        U[r] = np.frombuffer(raw, np.uint8, 640, i * REC + 656)
        got[r] = True
rows = np.where(got)[0]
cb = U[:, 0::2].repeat(2, 1); cr = U[:, 1::2].repeat(2, 1)
cb = 128 + (cb - 128) * gain; cr = 128 + (cr - 128) * gain
# woven picture (rows as stored: the shm row index is the panel row of its field)
yy, uu, vv = Y - 0, cb - 128, cr - 128
rgb = np.stack([yy + 1.402 * vv, yy - 0.344136 * uu - 0.714136 * vv, yy + 1.772 * uu], -1)
Image.fromarray(np.clip(rgb[rows.min():rows.max() + 1], 0, 255).astype(np.uint8)).resize((640, 480)).save(pre + '_bars.png')
# bars area: rows 40..170 of the shm (field lines 190+ hold the grey ramp)
band = rows[(rows >= 40) & (rows <= 160)]
ramp = rows[rows >= 185]
ym = np.median(Y[band], 0); um = np.median(cb[band], 0); vm = np.median(cr[band], 0)
# bar edges from the luma: 8 equal bars between the first and last column of non-blank picture
act = np.where(ym > ym.min() + 3)[0]
x0, x1 = act.min(), act.max()
RGB = [(.75, .75, .75), (.75, .75, 0), (0, .75, .75), (0, .75, 0), (.75, 0, .75), (.75, 0, 0), (0, 0, .75), (0, 0, 0)]
NAMES = ['white', 'yellow', 'cyan', 'green', 'magenta', 'red', 'blue', 'black']
w = (x1 - x0 + 1) / 7.5   # 8 equal bars from x0; the black bar is cut by the line end (seen: ~80 px per bar)
meas = []
for b in range(8):
    c0 = int(x0 + (b + 0.25) * w); c1 = int(x0 + (b + 0.75) * w)
    c1 = min(c1, 639); c0 = min(c0, c1 - 1)
    meas.append((float(np.median(ym[c0:c1])), float(np.median(um[c0:c1])), float(np.median(vm[c0:c1]))))
yw, yb = meas[0][0], meas[7][0]
k = (yw - yb) / 0.75
print(f"rows {len(rows)} (bars {len(band)}, ramp {len(ramp)}); luma white {yw:.1f} black {yb:.1f} -> {k:.1f} codes per unit RGB; gain {gain}")
print("bar      Y      Cb    Cr  | exp Cb  Cr  | hue err  sat ratio")
herrs, srats = [], []
for b, (nm, (r, g, bl)) in enumerate(zip(NAMES, RGB)):
    ly = 0.299 * r + 0.587 * g + 0.114 * bl
    ecb = 128 + 0.564 * (bl - ly) * k; ecr = 128 + 0.713 * (r - ly) * k
    my, mcb, mcr = meas[b]
    el = math.hypot(ecb - 128, ecr - 128); ml = math.hypot(mcb - 128, mcr - 128)
    if el > 5:
        he = math.degrees(math.atan2(mcr - 128, mcb - 128) - math.atan2(ecr - 128, ecb - 128))
        he = (he + 180) % 360 - 180; sr = ml / el; herrs.append(he); srats.append(sr)
        tail = f"{he:+7.1f}  {sr:6.2f}"
    else:
        tail = f"  (grey: chroma length {ml:.1f})"
    print(f"{nm:8s} {my:5.1f} {mcb:6.1f} {mcr:5.1f} | {ecb:6.1f} {ecr:5.1f} | {tail}")
if herrs:
    print(f"colour bars: median |hue err| {np.median(np.abs(herrs)):.1f} deg, median sat ratio {np.median(srats):.2f}")
if len(ramp):
    gl = np.hypot(np.median(cb[ramp][:, x0:x1], 0) - 128, np.median(cr[ramp][:, x0:x1], 0) - 128)
    print(f"grey ramp: chroma length median {np.median(gl):.1f}, max {gl.max():.1f} codes")
