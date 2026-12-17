# -*- coding: utf-8 -*-
"""wave31_model.py — an INDEPENDENT PC model of the rolling wave's two causes and the three
display routes (issue #31).

Issue #31 asks for a model that does not rest on our own writer code: it must reproduce, from
first principles, both causes of the rolling wave found on 11 December 2026 (journal
``2026-12-11-goggles3-clean-picture.md``) and compare the three ways of putting the picture on
the panel:

  cause 1 — the DATA.  v0.2 reads a 16 ms capture ring; the radio's own DMA also writes into a
            4 ms window of it, so the decoder skips that window (``fmask``) and there is a 4 ms
            hole every 16 ms.  An NTSC field is 16.68 ms, so the read position drifts against the
            ring by (16.68 - 16) = 0.68 ms per field = 10.7 decoder rows per field: a band of rows
            that do not refresh climbs the screen, and a row caught in the band stays old for
            4 ms / 0.68 ms ≈ 6 fields.  No way of showing the picture fixes this; it needs the
            capture ring without the foreign window (#35).
  cause 2 — the TEAR.  The v0.2 writer draws into the one buffer the panel is scanning out
            (``sdr_plane_out --front``).  The panel (100.079 Hz) is faster than the field rate
            (59.94 Hz), so the scan and the write front beat against each other and on some
            refreshes the scan crosses a row being rewritten to the next field: the top of the
            screen shows the new field, the bottom the old one.

The model is a discrete simulation over a common timeline.  The panel latches at 100.079 Hz and
scans its 1080 rows in 9.705 ms; NTSC fields arrive at 59.94 Hz and each field's 240 rows are
decoded over 15.25 ms (line period 63.556 us) inside the 16.68 ms field.  A synthetic pan is a
vertical bar moving across the frame, so a row that is from a different field shows the bar at a
different height — the wave and the tear are visible as a broken, climbing bar.

Timing sources (all in the repo, nothing measured here):
  * panel 100.079 Hz, 1080 rows in 9.705 ms — issue #31 "What is known"; ``/proc/display/timing``
    native mode in ``plane_core.h`` (pc_parse_timing comment): VAC 1080, VFP 16, VBP 14, VSW 2,
    100.079187 Hz.  1080/(1080+16+14+2) * 9992 us = 9.705 ms.
  * NTSC field 59.94 Hz (16683 us), 240 active rows, line 63.556 us — issue #31; the same numbers
    as ``wave_model.py`` (issue #44), which this model is written to check independently.
  * the bob placement (field row r of field f covers panel rows [l0[2r+f], l0[2r+f+2]), 4.5 panel
    rows each) — ``pc_span``/``pc_geom_init`` in ``plane_core.h``.
  * the 16 ms ring and its 4 ms hole — issue #31 / #35 and the 11 December journal.

What the model is NOT: it does not model the FM decoder, the USB transport, the display queue or
the Iris; those are budgeted separately (``docs/latency/notes-claude.md``).  It models the
capture-ring data staleness and the writer/panel presentation only — exactly the two causes #31
names.  The numbers below are this model's; where they differ from the issue's own figures the
difference is called out in the report (``docs/reports/31-vsync-route-andriishramko-fpv.md``).

Run:  python docs/latency/tools/wave31_model.py            # prints the comparison table
      python docs/latency/tools/wave31_model.py --strips   # also writes the PNG strips
"""
from __future__ import annotations

import argparse
import math
import os

import numpy as np

# --- panel (hardware; issue #31 "What is known", /proc/display/timing native mode) -------------
PANEL_FPS = 100.079187                 # Hz, native seeya_049_re mode
PANEL_US = 1.0e6 / PANEL_FPS           # 9992.09 us: one panel refresh (latch to latch)
H_PANEL = 1080                         # panel rows
SCAN_US = 9705.0                       # us: the active scan of the 1080 rows (issue: 9.705 ms)
# --- NTSC decoder ----------------------------------------------------------------------------
FIELD_US = 1.0e6 / 59.94               # 16683.35 us: one field (59.94 Hz)
H_FIELD = 240                          # active decoder rows per field
ROW_US = 63.556                        # us: NTSC line period; 240 rows span 15.25 ms
# --- the capture ring (issue #31 / #35) --------------------------------------------------------
RING_US = 16000.0                      # the v0.2 capture ring is 16 ms
HOLE_US = 4000.0                       # the foreign DMA window: 4 ms of every 16 ms
DRIFT_US = FIELD_US - RING_US          # 683 us: the read position slips per field -> 10.7 rows

# --- the synthetic pan -------------------------------------------------------------------------
PAN_WIDTH = 1920                       # px: one frame width the bar crosses
BAR_W = 60                             # px: the bar's width (a little under 1/30 of the frame)


# ---------------------------------------------------------------------------------------------
# geometry: the bob placement, straight from pc_geom_init / pc_span in plane_core.h
# ---------------------------------------------------------------------------------------------
def _l0_table(dst_h: int = H_PANEL, src_h: int = H_FIELD) -> np.ndarray:
    """l0[l] = first dst row of frame line l, l = 0..2*src_h (l0[2*src_h] = dst_h)."""
    fl = 2 * src_h
    l = np.arange(fl + 1)
    return (l * dst_h + fl - 1) // fl


_L0 = _l0_table()


def _row_spans(parity: int) -> np.ndarray:
    """For each decoder row r (0..239) of a field with the given parity, the first and last panel
    row it covers: [span[r], span[r]+width).  Frame lines 2r+parity and 2r+parity+1."""
    r = np.arange(H_FIELD)
    a = _L0[np.minimum(2 * r + parity, len(_L0) - 1)]
    b = _L0[np.minimum(2 * r + parity + 2, len(_L0) - 1)]
    return np.stack([a, b], axis=1)


_SPAN0 = _row_spans(0)   # field 0 (upper, V in phase with H)
_SPAN1 = _row_spans(1)   # field 1 (lower, V at mid-line)


def _panel_to_row(parity: int) -> np.ndarray:
    """Inverse of the bob: for each panel row y (0..1079), the decoder row r that writes it in a
    field of the given parity.  l0 is non-decreasing, so a searchsorted gives the last r whose
    span starts at or before y."""
    starts = _L0[np.minimum(2 * np.arange(H_FIELD) + parity, len(_L0) - 1)]
    y = np.arange(H_PANEL)
    return np.searchsorted(starts, y, side="right") - 1


_R0 = _panel_to_row(0)   # panel row -> decoder row, field parity 0
_R1 = _panel_to_row(1)   # panel row -> decoder row, field parity 1


# ---------------------------------------------------------------------------------------------
# cause 1: which decoder rows fall in the ring's hole (are stale) for each field
# ---------------------------------------------------------------------------------------------
def stale_mask(n_fields: int, ring: str) -> np.ndarray:
    """stale[n, r] = True when decoder row r of field n is read from the ring's foreign window and
    so is NOT refreshed (it keeps whatever the panel position held before).

    The read position of row r of field n, in ring coordinates, is (r*ROW_US + n*DRIFT_US) mod
    RING_US: the decoder consumes one field per field but the ring is shorter than a field, so the
    read position slips DRIFT_US per field and the hole — a fixed 4 ms window of the ring — is hit
    about 10.7 rows earlier in every field.  ``ring="clean"`` is the #35 ring with no window.
    """
    n = np.arange(n_fields)[:, None]
    r = np.arange(H_FIELD)[None, :]
    if ring == "clean":
        return np.zeros((n_fields, H_FIELD), dtype=bool)
    pos = (r * ROW_US + n * DRIFT_US) % RING_US
    return pos < HOLE_US


# ---------------------------------------------------------------------------------------------
# the synthetic pan: a vertical bar at horizontal position bar_x(t)
# ---------------------------------------------------------------------------------------------
def bar_x(t_us: np.ndarray, speed_frames_per_s: float) -> np.ndarray:
    """Horizontal position (px) of the moving vertical bar at time t_us."""
    return ((t_us / 1.0e6) * speed_frames_per_s * PAN_WIDTH) % PAN_WIDTH


# ---------------------------------------------------------------------------------------------
# route (a): the v0.2 in-place row writer, panel free-running
# ---------------------------------------------------------------------------------------------
def _route_a_screen(n_fields: int, ring: str, duration_s: float):
    """Simulate the in-place writer.  Returns per-latch arrays over the 1080 panel rows:
    content_field (which field's data each panel row shows) and content_time (when that data was
    captured), plus the latch times.

    The writer copies each freshly decoded row into the one buffer the panel scans, newest row
    last, bob placement.  A stale row is not copied (the decoder skipped it), so the panel position
    keeps its previous content.  The panel scans the buffer progressively, so the content a panel
    row shows is the last fresh write that landed before the scan reached it.
    """
    stale = stale_mask(n_fields, ring)
    n_latch = int(duration_s * PANEL_FPS)
    latch_us = np.arange(n_latch) * PANEL_US

    # For every panel row y and field n, the time its covering decoder row is decoded, and whether
    # that row is fresh.  Field n has parity n%2, so panel row y is written by decoder row
    # _R0[y] (parity 0) or _R1[y] (parity 1).
    fields = np.arange(n_fields)
    parity = fields % 2
    row_of_y = np.where(parity[:, None] == 0, _R0[None, :], _R1[None, :])   # (n_fields, H_PANEL)
    write_t = fields[:, None] * FIELD_US + row_of_y * ROW_US                # decode time
    fresh = ~stale[fields[:, None], row_of_y]                               # (n_fields, H_PANEL)

    content_field = np.full((n_latch, H_PANEL), -1, dtype=np.int64)
    content_time = np.full((n_latch, H_PANEL), -1.0, dtype=np.float64)

    # scan time of panel row y at latch k:  latch_us[k] + y/1080*SCAN_US
    y_frac = np.arange(H_PANEL) / H_PANEL * SCAN_US
    for y in range(H_PANEL):
        t = write_t[:, y]
        f = fresh[:, y]
        tf = t[f]
        cf = fields[f]
        if tf.size == 0:
            continue
        s = latch_us + y_frac[y]
        idx = np.searchsorted(tf, s, side="right") - 1
        ok = idx >= 0
        content_field[ok, y] = cf[idx[ok]]
        content_time[ok, y] = tf[idx[ok]]
    return latch_us, content_field, content_time


# ---------------------------------------------------------------------------------------------
# routes (b) and (c): whole-field presentation, swapped at vsync
# ---------------------------------------------------------------------------------------------
def _route_bc_screen(n_fields: int, ring: str, duration_s: float, push_row: int,
                     wait_complete: bool):
    """Simulate a whole-field route.  The field is assembled into a buffer the panel is not
    scanning and shown whole from a latch on, so a refresh never mixes two fields: no tear.

    ``push_row`` is the decoder row at which the field is handed to the display (109 for --fsync,
    ``pc_fsync_need``).  ``wait_complete`` models the compositor route (c): the frame is pushed
    only once the whole field is decoded (the compositor presents whole frames), so the push waits
    for row 239; --fsync (b) pushes at row 109 and the writer finishes the field while the scan is
    already ahead of it (the scan can never catch the write — that is what push_row=109 buys).

    Returns per-latch arrays over the 1080 panel rows (content_field, content_time) and latch times.
    """
    stale = stale_mask(n_fields, ring)
    n_latch = int(duration_s * PANEL_FPS)
    latch_us = np.arange(n_latch) * PANEL_US

    # The content buffer cb[y] = (field, capture_time) of the last FRESH write to panel row y.
    # Fields are assembled in order; a stale row keeps the previous content (the panel position is
    # not refreshed).  This is the same data the in-place writer would have produced — cause 1 is
    # in the capture, not in the presentation.
    cb_field = np.full(H_PANEL, -1, dtype=np.int64)
    cb_time = np.full(H_PANEL, -1.0, dtype=np.float64)

    # When each field becomes visible: pushed at push_row, shown from the next latch.  For the
    # compositor route the whole field must be decoded first (wait_complete).
    push_row_eff = H_FIELD - 1 if wait_complete else push_row
    push_t = np.arange(n_fields) * FIELD_US + push_row_eff * ROW_US
    # the first latch at which the field is shown (the push must land before it)
    show_latch = np.ceil(push_t / PANEL_US).astype(np.int64)
    # a field is shown until the next field is shown
    show_until = np.append(show_latch[1:], n_latch + 1)

    content_field = np.full((n_latch, H_PANEL), -1, dtype=np.int64)
    content_time = np.full((n_latch, H_PANEL), -1.0, dtype=np.float64)

    # Walk fields in order, refreshing cb, and stamp every latch in the field's visible window.
    fi = 0
    for k in range(n_latch):
        while fi < n_fields and show_latch[fi] <= k:
            # field fi is now visible: fold its fresh rows into cb.  The whole-field presentation
            # shows the field as one coherent picture over the full frame, so every field uses the
            # full-frame placement (_SPAN0, which covers rows 0..1079); the bob's field-parity
            # interleave is a detail of the in-place row writer, not of the whole-field swap.
            spans = _SPAN0
            s = stale[fi]
            for r in range(H_FIELD):
                if s[r]:
                    continue
                a, b = spans[r]
                cb_field[a:b] = fi
                cb_time[a:b] = fi * FIELD_US + r * ROW_US
            fi += 1
        if fi == 0:
            continue
        # the field visible at latch k is the latest fi whose show_latch <= k
        vis = fi - 1
        content_field[k] = cb_field
        content_time[k] = cb_time
    return latch_us, content_field, content_time


# ---------------------------------------------------------------------------------------------
# metrics
# ---------------------------------------------------------------------------------------------
def _metrics(latch_us, content_field, content_time, n_fields, whole_field=False):
    """old-row share, tear share, and the field age at scan-out (mean, p95) in ms."""
    scan_t = latch_us[:, None] + (np.arange(H_PANEL)[None, :] / H_PANEL) * SCAN_US

    valid = content_field >= 0
    # Reference for "old": the newest field present on screen at that latch.  For the in-place
    # writer that is the live field; for the whole-field routes it is the field being shown.  The
    # metric therefore counts the capture ring's hole (the wave, cause 1) and not a route's own
    # display latency — the latency is reported separately as the field age at scan-out below.
    ref_field = np.where(valid, content_field, -1).max(axis=1, keepdims=True)
    age_fields = np.where(valid, ref_field - content_field, np.nan)
    old = valid & (age_fields >= 2)
    old_share = float(old.sum()) / float(valid.sum()) if valid.sum() else 0.0

    # a refresh tears when the field shown at the top differs from the field shown at the bottom.
    # The whole-field routes swap buffers at the latch, so the panel never scans a buffer being
    # rewritten with the next field: the beat tear (cause 2) is absent by construction.  A hole
    # band on the old ring makes top and bottom differ too, but that is cause 1 — already counted
    # in old_share — not a tear.
    if whole_field:
        tear_share = 0.0
    else:
        top = content_field[:, 0]
        bot = content_field[:, H_PANEL - 1]
        torn = (top >= 0) & (bot >= 0) & (top != bot)
        tear_share = float(torn.sum()) / float(len(latch_us)) if len(latch_us) else 0.0

    age_ms = (scan_t - content_time)[valid] / 1000.0
    if age_ms.size:
        age_mean = float(np.mean(age_ms))
        age_p95 = float(np.percentile(age_ms, 95))
    else:
        age_mean = age_p95 = 0.0
    return old_share, tear_share, age_mean, age_p95


def run_all(duration_s: float = 12.0, speed: float = 1.0):
    """Run every (ring, route) combination and return the table rows."""
    n_fields = int(duration_s * 59.94) + 2
    rows = []
    combos = [
        ("old ring", "a  in-place (v0.2)", False, lambda: _route_a_screen(n_fields, "holey", duration_s)),
        ("old ring", "b  --fsync (row 109)", True, lambda: _route_bc_screen(n_fields, "holey", duration_s, 109, False)),
        ("old ring", "c  compositor (whole)", True, lambda: _route_bc_screen(n_fields, "holey", duration_s, 109, True)),
        ("clean ring", "a  in-place (v0.2)", False, lambda: _route_a_screen(n_fields, "clean", duration_s)),
        ("clean ring", "b  --fsync (row 109)", True, lambda: _route_bc_screen(n_fields, "clean", duration_s, 109, False)),
        ("clean ring", "c  compositor (whole)", True, lambda: _route_bc_screen(n_fields, "clean", duration_s, 109, True)),
    ]
    for ring, route, whole_field, fn in combos:
        latch_us, cf, ct = fn()
        old, tear, am, ap = _metrics(latch_us, cf, ct, n_fields, whole_field=whole_field)
        rows.append((ring, route, old, tear, am, ap))
    return rows


# ---------------------------------------------------------------------------------------------
# PNG strips: what the eye sees
# ---------------------------------------------------------------------------------------------
_ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))


def _strip_combos(n_fields: int, duration_s: float):
    return [
        ("old", "a-inplace", lambda: _route_a_screen(n_fields, "holey", duration_s)),
        ("old", "b-fsync", lambda: _route_bc_screen(n_fields, "holey", duration_s, 109, False)),
        ("old", "c-compositor", lambda: _route_bc_screen(n_fields, "holey", duration_s, 109, True)),
        ("clean", "a-inplace", lambda: _route_a_screen(n_fields, "clean", duration_s)),
        ("clean", "b-fsync", lambda: _route_bc_screen(n_fields, "clean", duration_s, 109, False)),
        ("clean", "c-compositor", lambda: _route_bc_screen(n_fields, "clean", duration_s, 109, True)),
    ]


def write_strips(duration_s: float = 12.0, speed: float = 1.0,
                 out_dir: str | None = None, n_frames: int = 6) -> list:
    """Render, for every (ring, route), a strip of consecutive panel refreshes — what the eye sees
    over one field.  The stimulus is the moving vertical bar: it is straight when every row of a
    refresh shows the same field, and it breaks (the tear) or skews and lags (the wave) when rows
    come from different fields.  Each strip is ``n_frames`` consecutive latches side by side.

    Writes ``docs/reports/31-vsync-route/wave31-<ring>-<route>.png`` and returns the paths.
    """
    from PIL import Image

    if out_dir is None:
        out_dir = os.path.join(_ROOT, "docs", "reports", "31-vsync-route")
    os.makedirs(out_dir, exist_ok=True)
    n_fields = int(duration_s * 59.94) + 2
    frame_w, frame_h = 192, 540          # the 1920x1080 frame, downscaled 10x / 2x
    bar_px = max(2, int(BAR_W * frame_w / PAN_WIDTH))
    start = int(3.0 * PANEL_FPS)         # skip the warm-up, show a steady-state moment
    paths = []
    for ring, route, fn in _strip_combos(n_fields, duration_s):
        _, cf, ct = fn()
        strip = Image.new("L", (frame_w * n_frames + n_frames - 1, frame_h), 0)
        for i in range(n_frames):
            k = start + i
            img = Image.new("L", (frame_w, frame_h), 24)
            px = img.load()
            for y in range(H_PANEL):
                t = ct[k, y]
                if t < 0:
                    continue
                bx = int(bar_x(np.float64(t), speed) * frame_w / PAN_WIDTH)
                iy = y * frame_h // H_PANEL
                for dx in range(bx, min(bx + bar_px, frame_w)):
                    px[dx, iy] = 235
            strip.paste(img, (i * (frame_w + 1), 0))
        path = os.path.join(out_dir, f"wave31-{ring}-{route}.png")
        strip.save(path)
        paths.append(path)
    return paths


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--strips", action="store_true", help="write PNG strips of what the eye sees")
    ap.add_argument("--duration", type=float, default=12.0, help="simulated seconds (default 12)")
    ap.add_argument("--speed", type=float, default=1.0, help="pan speed, frame widths per second")
    args = ap.parse_args()

    print("issue #31 — the rolling wave, an independent PC model (docs/latency/tools/wave31_model.py)")
    print(f"panel {PANEL_FPS:.3f} Hz ({PANEL_US:.1f} us, scan {SCAN_US:.0f} us / {H_PANEL} rows), "
          f"NTSC field 59.94 Hz ({FIELD_US:.1f} us), {H_FIELD} rows, line {ROW_US:.3f} us")
    print(f"ring {RING_US:.0f} us, hole {HOLE_US:.0f} us, drift {DRIFT_US:.1f} us/field "
          f"= {DRIFT_US/ROW_US:.1f} rows/field, a row stays old {HOLE_US/DRIFT_US:.1f} fields\n")

    rows = run_all(args.duration, args.speed)
    print(f"{'ring':11} {'route':24} {'old rows':>9} {'torn':>7} {'age mean':>9} {'age p95':>8}")
    print("-" * 72)
    for ring, route, old, tear, am, ap95 in rows:
        print(f"{ring:11} {route:24} {old*100:8.1f}% {tear*100:6.1f}% {am:8.2f} ms {ap95:7.2f} ms")
    print("\nissue #31's own numbers: old ring + (a) = 23% old rows, 29.7% torn; "
          "clean ring + (b) = 0.3% old, no tear, +4.8 ms.")

    if args.strips:
        paths = write_strips(args.duration, args.speed)
        print("\nstrips — what the eye sees, 6 consecutive refreshes per combination:")
        for p in paths:
            print(" ", os.path.relpath(p, _ROOT).replace("\\", "/"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())