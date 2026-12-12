"""Plot the I/Q collapse (issue #32) with PIL — no matplotlib on this box.

Three panels side by side:
  1. the hard-limited adc tap (drone on) — still goes round a circle;
  2. the collapsed post tap (drone close) — lies on one line;
  3. the I/Q imbalance model that reproduces the collapse (z - 0.48*conj(z), rotated 132 deg).

Writes collapse.png next to this script. Each panel is autoscaled to its own data.
"""
import os
import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.abspath(os.path.join(HERE, '..', '..', '..', 'demod', 'data', 'raw-2026-12-11'))

PANEL = 560
GAP = 24
TOP = 30


def load_lane_a(name):
    v = np.fromfile(os.path.join(DATA, name + '.iq'), dtype='<i2').reshape(-1, 4)
    return v[:, 0].astype(float) + 1j * v[:, 1]


def main():
    adc = load_lane_a('w6-mid-on-adc')
    post = load_lane_a('w5-near-on-post')
    model = np.exp(1j * np.deg2rad(132.0)) * (adc - 0.48 * np.conj(adc))

    W = PANEL * 3 + GAP * 2
    H = PANEL + TOP
    arr = np.full((H, W, 3), 255, dtype=np.uint8)

    titles = ['adc tap, drone on: hard-limited, circular',
              'post tap, drone close: collapsed to one line',
              'model: z - 0.48*conj(z), rotated 132 deg']
    for x0, z, title in ((0, adc, titles[0]),
                         (PANEL + GAP, post, titles[1]),
                         (2 * (PANEL + GAP), model, titles[2])):
        lim = float(max(np.abs(z.real).max(), np.abs(z.imag).max())) * 1.15
        cx = x0 + PANEL // 2
        cy = TOP + PANEL // 2
        scale = (PANEL // 2 - 12) / lim
        xs = np.round(cx + z.real * scale).astype(int)
        ys = np.round(cy - z.imag * scale).astype(int)
        ok = (xs >= x0) & (xs < x0 + PANEL) & (ys >= TOP) & (ys < TOP + PANEL)
        arr[ys[ok], xs[ok]] = (0, 102, 204)

    img = Image.fromarray(arr)
    draw = ImageDraw.Draw(img)
    for x0, title in ((0, titles[0]), (PANEL + GAP, titles[1]), (2 * (PANEL + GAP), titles[2])):
        draw.text((x0 + 6, 8), title, fill=(20, 20, 20))
    out = os.path.join(HERE, 'collapse.png')
    img.save(out)
    print('wrote', out, '(%dx%d)' % (W, H))


if __name__ == '__main__':
    main()