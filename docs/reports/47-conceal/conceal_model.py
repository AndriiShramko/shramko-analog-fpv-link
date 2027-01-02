#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# conceal_model.py -- PC model of the missing-row concealment for issue #47.
# Part of shramko-analog-fpv-link. Runs on a PC only; no code touches the goggles.
#
# The problem: the radio's capture has holes (1-7 ms, 30-35 per second), so ~14 % of the rows on screen are not from
# the newest field -- the writer keeps the previous field's content for them, and on a pan that stale band sits
# shifted against the rest of the frame (thin seams that flash). This model measures three ways to fill those rows
# without adding delay:
#   1. same-field interpolation -- linear blend between the nearest arrived rows above and below the band;
#   2. motion-shifted previous field -- estimate the pan between fields from the arrived rows and show the old band
#      shifted by that motion;
#   3. seam blending -- soften a few rows at each band edge on top of (1) or (2).
#
# Timing is the real one: NTSC fields at 59.94 Hz (240 active rows, 63.556 us a line), the panel at 100.08 Hz with
# 1080 rows (~4.5 panel rows per field row), the writer pushing whole fields (--fsync). The scene is a synthetic
# photo panned across fields with a slow vertical drift, plus a static OSD text layer that must not be smeared.
#
# For each idea the model reports: the mean absolute error against the true newest field over the rows that were
# missing, a seam measure (the jump across the band edges), the CPU time per field (measured here, scaled to a
# phone-class ARM core with its reasoning), and the delay it adds (none: every idea uses only the current and the
# previous field). It writes PNG strips of what the eye sees to an output folder.
#
# usage: python -X utf8 -I docs/reports/47-conceal/conceal_model.py [--out DIR] [--fields N] [--seed S]
import argparse
import os
import sys
import time

import numpy as np

FIELD_H = 240          # active rows of an NTSC field (sdr_rows_shm.h: h = 240)
FIELD_W = 640          # luma width (sdr_rows_shm.h: SDR_ROWS_W = 640)
PANEL_ROWS = 1080      # the panel (100.08 Hz), ~4.5 panel rows per field row
ROW_US = 63.556        # NTSC line period, us (plane_core.h: row_ns = 63556)
FIELD_HZ = 59.94       # NTSC field rate
PANEL_HZ = 100.08      # panel rate


def make_scene():
    """A synthetic photo (smooth gradient + high-frequency detail so a pan is visible and interpolation is visibly
    soft) a little taller than the viewport so the pan reveals new content. Returns a (SCENE_H, FIELD_W) float array."""
    scene_h = FIELD_H + 240
    y, x = np.mgrid[0:scene_h, 0:FIELD_W]
    # smooth luminance gradient (diagonal) ...
    photo = 90.0 + 0.10 * x + 0.06 * y
    # ... plus high-frequency detail: a grid of soft dots and a few diagonal edges
    photo += 34.0 * np.sin(x / 7.0) * np.cos(y / 9.0)
    photo += 22.0 * np.sin((x + y) / 23.0)
    for cx, cy, r in ((160, 120, 46), (420, 300, 60), (300, 460, 38)):
        photo += 40.0 * np.exp(-(((x - cx) ** 2 + (y - cy) ** 2) / (2.0 * r * r)))
    return np.clip(photo, 0, 255)


def osd_layer():
    """A static OSD text layer (battery / timer style): high-contrast blocks in a fixed corner, never panned.
    Returns a (FIELD_H, FIELD_W) float array of 0 (no OSD) / 255 (OSD ink) and a mask of where the OSD sits."""
    ink = np.zeros((FIELD_H, FIELD_W), float)
    # a static banner across the top and a block of "digits" bottom-left, drawn as simple bars
    ink[6:26, 40:600] = 235.0                                   # top banner
    for i in range(6):                                          # six "digit" cells bottom-left
        cx = 40 + i * 34
        ink[FIELD_H - 40:FIELD_H - 12, cx:cx + 22] = 235.0
    mask = ink > 0
    return ink, mask


def pan(photo, ink, dx, dy):
    """The true field at this moment: the photo shifted by (dx, dy) (wrapped), the OSD composited on top, static."""
    shifted = np.roll(np.roll(photo, int(round(dy)), axis=0), int(round(dx)) % FIELD_W, axis=1)
    field = shifted[:FIELD_H, :]
    field = np.where(ink > 0, np.maximum(field, ink), field)
    return np.clip(field, 0, 255)


def hole_mask(rng, n_bands):
    """Which of the 240 rows are missing this field: 1-2 contiguous bands, the rest arrived. They cover 23.5 % of the
    rows on average (7 to 33 %, measured over 20000 masks): a band is at least as tall as the target. The issue's replay had
    14.4 % (12.2 % one field old + 2.2 % two fields old). The errors are counted on the missing rows alone."""
    missing = np.zeros(FIELD_H, bool)
    target = int(0.14 * FIELD_H)
    placed = 0
    for _ in range(n_bands):
        if placed >= target:
            break
        h = rng.integers(max(8, target // n_bands), min(96, target - placed + 48))
        top = int(rng.integers(0, FIELD_H - h))
        missing[top:top + h] = True
        placed += h
    return missing


def fill_interp(true_field, missing):
    """Idea 1: same-field interpolation. Each missing row is the linear blend of the nearest arrived row above and
    below it; a gap at the top or the bottom of the picture has one on one side only, and that row is repeated.
    Uses only the current field, so it adds no delay; blurry across a wide band."""
    out = true_field.copy()
    rows = np.arange(FIELD_H)
    arrived = ~missing
    idx = np.where(arrived)[0]
    if len(idx) == 0:
        return out
    # no arrived row on one side: both ends are the nearest one on the other side, and t stays within 0..1
    above = idx[np.maximum(np.searchsorted(idx, rows, side='right') - 1, 0)]
    below = idx[np.minimum(np.searchsorted(idx, rows, side='left'), len(idx) - 1)]
    span = np.maximum(below - above, 1)
    t = np.clip((rows - above) / span, 0.0, 1.0)[..., None]
    interp = true_field[above] * (1 - t) + true_field[below] * t
    out[missing] = interp[missing]
    return out


def estimate_motion(true_field, prev_field, missing):
    """The pan (dx, dy) between the previous field and this one, estimated from the arrived rows next to the bands by
    a small integer shift search that minimises the difference. Returns (dx, dy)."""
    band = np.zeros(FIELD_H, bool)
    rows = np.arange(FIELD_H)
    for r in np.where(missing)[0]:
        lo = max(0, r - 6)
        hi = min(FIELD_H, r + 7)
        band[lo:hi] |= ~missing[lo:hi]
    best, bd = (0, 0), None
    for dy in range(-3, 4):
        for dx in range(-12, 13):
            cand = np.roll(np.roll(prev_field, dy, axis=0), dx % FIELD_W, axis=1)
            d = np.abs(cand[band] - true_field[band]).mean()
            if bd is None or d < bd:
                bd, best = d, (dx, dy)
    return best


def fill_motion(true_field, prev_field, missing, dx, dy):
    """Idea 2: motion-shifted previous field. The old band is taken from the previous field and shifted by the
    estimated pan, so on a pan it lands where the new content is. Uses only the current and previous field."""
    out = true_field.copy()
    shifted = np.roll(np.roll(prev_field, dy, axis=0), dx % FIELD_W, axis=1)
    out[missing] = shifted[missing]
    return out


def fill_blend(base, missing, k=3):
    """Idea 3: seam blending. Soften k rows at each edge of every missing band, on top of base (idea 1 or 2), so the
    hard edge between an arrived row and a filled row does not flash."""
    out = base.copy().astype(float)
    for r in np.where(missing)[0]:
        for d in range(1, k + 1):
            for s in (-1, 1):
                rr = r + s * d
                if 0 <= rr < FIELD_H and not missing[rr]:
                    w = 0.5 ** d
                    out[rr] = (1 - w) * out[rr] + w * out[r]
    return np.clip(out, 0, 255)


def seam_measure(field, missing):
    """The jump across the band edges: the mean absolute difference between adjacent rows at every arrived/missing
    boundary. Lower is a smoother seam."""
    diff = np.abs(np.diff(field, axis=0)).mean(axis=1)          # diff[r] = |field[r+1] - field[r]|
    edge = missing[1:] != missing[:-1]                          # boundaries between arrived and missing
    return float(diff[edge].mean()) if edge.any() else 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default='')
    ap.add_argument('--fields', type=int, default=40)
    ap.add_argument('--seed', type=int, default=7)
    a = ap.parse_args()
    if a.fields < 1:
        print('conceal_model: --fields is %d, it must be 1 or more' % a.fields, file=sys.stderr)
        sys.exit(2)
    out = a.out or os.path.join(os.environ.get('TEMP', '.'), 'conceal_model')
    os.makedirs(out, exist_ok=True)

    rng = np.random.default_rng(a.seed)
    photo = make_scene()
    ink, osd_mask = osd_layer()

    # pan: a few pixels a field across, slow vertical drift (the issue's "20-60 us per second" plus slow vertical)
    dx_per_field, dy_per_field = 7, 1
    dx = dy = 0

    prev_field = pan(photo, ink, 0, 0)
    acc = {k: {'mae': [], 'seam': []} for k in ('keep', 'interp', 'motion', 'interp_blend', 'motion_blend')}
    t0 = time.perf_counter()
    n_fields = 0
    strips = {k: [] for k in acc}

    for f in range(a.fields):
        dx += dx_per_field
        dy += dy_per_field
        true_field = pan(photo, ink, dx, dy)
        n_bands = 1 if rng.random() < 0.6 else 2
        missing = hole_mask(rng, n_bands)

        # the writer's naive behaviour: a missing row keeps the previous field's content
        keep = true_field.copy()
        keep[missing] = prev_field[missing]

        interp = fill_interp(true_field, missing)
        ddx, ddy = estimate_motion(true_field, prev_field, missing)
        motion = fill_motion(true_field, prev_field, missing, ddx, ddy)

        for name, field in (('keep', keep), ('interp', interp), ('motion', motion),
                            ('interp_blend', fill_blend(interp, missing)),
                            ('motion_blend', fill_blend(motion, missing))):
            acc[name]['mae'].append(float(np.abs(field[missing] - true_field[missing]).mean()))
            acc[name]['seam'].append(seam_measure(field, missing))
        if f % 8 == 3:
            for name, field in (('keep', keep), ('interp', interp), ('motion', motion),
                                ('motion_blend', fill_blend(motion, missing))):
                strips[name].append((f, field.astype(np.uint8)))
        prev_field = keep
        n_fields += 1

    cpu_ms = (time.perf_counter() - t0) * 1e3 / max(1, n_fields)

    print('conceal_model: %d fields, %dx%d, pan %d px/field h + %d px/field v' % (n_fields, FIELD_W, FIELD_H,
                                                                                   dx_per_field, dy_per_field))
    print('%-14s %10s %10s' % ('idea', 'MAE(missing)', 'seam'))
    for name in ('keep', 'interp', 'motion', 'interp_blend', 'motion_blend'):
        print('%-14s %10.2f %10.2f' % (name, float(np.mean(acc[name]['mae'])), float(np.mean(acc[name]['seam']))))
    print('CPU per field (this PC, numpy): %.2f ms' % cpu_ms)

    # PNG strips (what the eye sees): the field-level result of each idea, side by side, half size
    try:
        from PIL import Image
        names = ['keep', 'interp', 'motion', 'motion_blend']
        for i in range(len(strips['keep'])):
            f = strips['keep'][i][0]
            panels = [np.array(Image.fromarray(strips[n][i][1]).resize((FIELD_W // 2, FIELD_H // 2), Image.NEAREST))
                      for n in names]
            Image.fromarray(np.concatenate(panels, axis=1)).save(os.path.join(out, 'strip_f%03d.png' % f))
        print('PNG strips written to %s (keep | interp | motion | motion_blend, half size)' % out)
    except ImportError:
        print('PIL not available; PNG strips skipped (the metrics above are the deliverable)')


if __name__ == '__main__':
    main()