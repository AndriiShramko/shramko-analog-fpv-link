# SPDX-License-Identifier: AGPL-3.0-or-later
"""Synthetic 240 fps clip to self-test rig_analyze.py video: a stimulus square toggles at random
times; the 'eyepiece' square follows 20 ms + U(0,16.7) ms later, with exposure integration."""
import subprocess
import sys

import numpy as np

out = sys.argv[1] if len(sys.argv) > 1 else "test240.mp4"
fps, dur = 240.0, 20.0
rng = np.random.default_rng(3)
tog, t, lat = [], 0.3, []
while t < dur - 0.5:
    tog.append(t)
    lat.append(0.020 + rng.uniform(0, 1 / 59.94))
    t += rng.uniform(0.15, 0.4)
tog, lat = np.array(tog), np.array(lat)


def level(tt, events):
    return (np.searchsorted(events, tt, side="right") % 2).astype(float)


W, H = 160, 64
p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", "%dx%d" % (W, H),
                      "-r", str(fps), "-i", "-", "-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv420p", out],
                     stdin=subprocess.PIPE)
eye_ev = np.sort(tog + lat)
for k in range(int(dur * fps)):
    ts = (k + np.linspace(0, 1, 16, endpoint=False)) / fps        # integrate over the frame (360 deg shutter)
    s = level(ts, tog).mean()
    e = level(ts, eye_ev).mean()
    img = np.zeros((H, W), np.uint8)
    img[16:48, 16:48] = int(20 + 200 * s)
    img[16:48, 112:144] = int(20 + 200 * e)
    p.stdin.write(img.tobytes())
p.stdin.close()
p.wait()
print("truth mean %.2f ms min %.2f max %.2f n=%d" % (lat.mean() * 1e3, lat.min() * 1e3, lat.max() * 1e3, len(lat)))
