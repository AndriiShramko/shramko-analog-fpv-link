# SPDX-License-Identifier: AGPL-3.0-or-later
"""Generate the synthetic glass-to-glass fixtures for g2g_video.py.

Every clip is 160x64 grey at 240 fps: a stimulus square (left) toggles at dithered times and
an 'eyepiece' square (right) follows a known delay later, both integrated over the frame like
a 360-degree shutter (16 sub-samples). A manifest.json next to the clips records the ground
truth: the per-event delays, the regions, the noise, the frame rate and the expected outcome.

  python -X utf8 -I make_g2g_videos.py <outdir>

Fixtures (see G2G-METHOD.md):
  known_08ms known_20ms known_33ms known_45ms known_50ms  fixed delays in ms (45/50 are slow)
  jitter_25ms        25 ms +- 4 ms uniform jitter
  noise_30ms         30 ms with gaussian sensor noise (sigma 25 codes)
  noresponse         the eyepiece square never changes           (negative control)
  noise_eye          eyepiece transitions at random times, not caused by the stimulus
                                                       (negative control)
  weak_stim          stimulus amplitude 22 codes, below the 30-code visibility minimum
                                                       (refusal control: the stimulus was not seen)

The clips are synthetic: they verify the tool, never the goggles. No latency of the real
system is implied by any of them.
"""
import json
import os
import subprocess
import sys

import numpy as np

FPS = 240.0
W, H = 160, 64
DUR = 10.0                 # seconds
N_SUB = 16                 # exposure sub-samples per frame (360-degree shutter)
BG, AMP = 20, 200          # grey background and square amplitude, codes
STIM_ROI = (16, 16, 32, 32)    # x, y, w, h  (left square)
EYE_ROI = (112, 16, 32, 32)    # x, y, w, h  (right square)
MIN_SPAN = 30.0            # visibility minimum the tool enforces, codes

FIXTURES = [
    # name,          base ms, jitter ms, noise sd, stim amp, eye mode,   expect
    ("known_08ms",     8.333,  0.0, 0.0, 200, "follow",  "RESPONSE"),
    ("known_20ms",    20.0,    0.0, 0.0, 200, "follow",  "RESPONSE"),
    ("known_33ms",    33.0,    0.0, 0.0, 200, "follow",  "RESPONSE"),
    ("known_45ms",    45.0,    0.0, 0.0, 200, "follow",  "RESPONSE"),
    ("known_50ms",    50.0,    0.0, 0.0, 200, "follow",  "RESPONSE"),
    ("jitter_25ms",   25.0,    4.0, 0.0, 200, "follow",  "RESPONSE"),
    ("noise_30ms",    30.0,    0.0, 25.0, 200, "follow", "RESPONSE"),
    ("noresponse",     0.0,    0.0, 0.0, 200, "flat",    "NO RESPONSE"),
    ("noise_eye",      0.0,    0.0, 0.0, 200, "random",  "NO RESPONSE"),
    ("weak_stim",     25.0,    0.0, 0.0,  22, "follow",  "NO STIMULUS"),
]


def schedule(dur, rng, start=0.3, lo=0.15, hi=0.40):
    """Dithered stimulus toggle times: the spacing is random, so a shifted schedule of the
    same events cannot realign with the eyepiece (the null needs that)."""
    t, out = start, []
    while t < dur - 0.5:
        out.append(t)
        t += rng.uniform(lo, hi)
    return np.array(out)


def level(ts, events):
    """Square-wave level (0/1) at times ts after toggling at each event time."""
    return (np.searchsorted(events, ts, side="right") % 2).astype(float)


def build(name, base_ms, jitter_ms, noise_sd, stim_amp, eye_mode, expect, seed, outdir):
    rng = np.random.default_rng(seed)
    tog = schedule(DUR, rng)
    if eye_mode == "follow":
        lat = np.full(len(tog), base_ms / 1000.0)
        if jitter_ms:
            lat = lat + rng.uniform(-jitter_ms, jitter_ms, len(tog)) / 1000.0
        eye_ev = np.sort(tog + lat)
        truth = {"true_mean_ms": float(lat.mean() * 1000.0),
                 "true_min_ms": float(lat.min() * 1000.0),
                 "true_max_ms": float(lat.max() * 1000.0),
                 "true_per_event_ms": [float(v * 1000.0) for v in lat]}
    elif eye_mode == "random":
        # eyepiece transitions at random times, three times as many as the stimulus: they
        # exist and are visible, but none of them is caused by the stimulus
        eye_ev = np.sort(rng.uniform(0.5, DUR - 0.5, 3 * len(tog)))
        truth = {"true_mean_ms": None, "note": "eyepiece transitions are not caused by the stimulus"}
    else:  # flat
        eye_ev = np.zeros(0)
        truth = {"true_mean_ms": None, "note": "the eyepiece never changes"}

    path = os.path.join(outdir, name + ".mp4")
    p = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray",
         "-s", "%dx%d" % (W, H), "-r", str(FPS), "-i", "-",
         "-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv420p", path],
        stdin=subprocess.PIPE)
    for k in range(int(DUR * FPS)):
        ts = (k + np.linspace(0, 1, N_SUB, endpoint=False)) / FPS
        s = level(ts, tog).mean()
        e = level(ts, eye_ev).mean() if len(eye_ev) else 0.0
        img = np.full((H, W), BG, np.uint8)
        img[STIM_ROI[1]:STIM_ROI[1] + STIM_ROI[3], STIM_ROI[0]:STIM_ROI[0] + STIM_ROI[2]] = \
            int(round(BG + stim_amp * s))
        img[EYE_ROI[1]:EYE_ROI[1] + EYE_ROI[3], EYE_ROI[0]:EYE_ROI[0] + EYE_ROI[2]] = \
            int(round(BG + AMP * e))
        if noise_sd:
            img = np.clip(img.astype(np.float64) + rng.normal(0, noise_sd, img.shape), 0, 255)
            img = img.astype(np.uint8)
        p.stdin.write(img.tobytes())
    p.stdin.close()
    p.wait()
    if p.returncode != 0:
        raise SystemExit("ffmpeg failed for %s" % name)

    truth.update(fixture=name, file=os.path.basename(path), expect=expect, fps=FPS,
                 frame_ms=1000.0 / FPS, stim_roi=list(STIM_ROI), eye_roi=list(EYE_ROI),
                 stim_name="stimulus square (screen flash region, left)",
                 eye_name="eyepiece square (right eyepiece as worn)",
                 stim_amp_codes=stim_amp, eye_amp_codes=AMP if eye_mode != "flat" else 0,
                 noise_sd_codes=noise_sd, jitter_ms=jitter_ms or None,
                 stimulus_events=int(len(tog)), min_span_codes=MIN_SPAN)
    return truth


def main(argv):
    if len(argv) < 1:
        raise SystemExit("usage: make_g2g_videos.py <outdir>")
    outdir = argv[0]
    os.makedirs(outdir, exist_ok=True)
    manifest = {"generator": os.path.basename(__file__), "note":
                "synthetic fixtures: they verify the analysis tool, not the goggles",
                "fixtures": []}
    for i, (name, base, jit, noise, amp, mode, expect) in enumerate(FIXTURES):
        manifest["fixtures"].append(build(name, base, jit, noise, amp, mode, expect,
                                          seed=1000 + i, outdir=outdir))
        print("wrote %s.mp4 (expect %s)" % (name, expect))
    mp = os.path.join(outdir, "manifest.json")
    with open(mp, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=1)
    print("wrote manifest.json (%d fixtures)" % len(manifest["fixtures"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
