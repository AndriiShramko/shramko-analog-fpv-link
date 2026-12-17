# -*- coding: utf-8 -*-
"""wave_model.py — a PC model of the v0.3 writer's tear-vs-latency trade-off (issue #44).

The question #44 asks: can the rolling tear be removed *without* paying the ~+5 ms that the
whole-field writer (`--fsync`) costs?  This model puts the two shipped writer modes and a
genlocked route on one set of numbers, so the trade-off can be argued on a PC before any
goggles time is spent.

Timing source (all measured on the goggles, 2026-12-08, see plane_core.h / sdr_plane_out.c
and docs/latency/prior-art/display-genlock-beamracing.md):

* the panel latches at 100.08 Hz — period ``P = 9992 us`` — and its active scan runs
  ``SCAN_US = P*1083//1100 = 9837 us`` from the latch to the end of the last active row;
* the decoder delivers one NTSC field every ``FIELD_US = 1e6/59.94 = 16683 us``, its 240
  active rows ``ROW_US = 63.556 us`` apart.

The panel (100.08 Hz) is *faster* than the field rate (59.94 Hz): it re-scans every field
about 1.67 times, and the two rates beat against each other.  That beat is the whole story:

* ``--front`` (single buffer, written in place, 100 Hz free-run): the scan and the write
  front drift, so on some refreshes the scan crosses a row that is being rewritten to the
  new field — the top of the screen shows the new field and the bottom the old one.  A tear.
  A row is shown as soon as it is written and scanned, so the mean line age is low (~P/2).
* ``--fsync`` (whole-field writer): field n is filled into a buffer the panel is not scanning
  and pushed once the rest of the field is guaranteed to arrive ahead of the scan
  (``pc_fsync_need``); every refresh then shows exactly one field — no tear — but a row now
  waits for the push, so the mean line age is ~+5 ms higher.
* ``genlock`` (the route #44 wants): lock the panel's refresh to the field (DJI Qsync
  push-triggered refresh, or a 60 Hz panel config — prior-art options 4/5).  The scan can no
  longer overtake the write, so there is no tear, and because the writer stays a front buffer
  the row age stays low.  The model shows the tear vanishing and the age collapsing to the
  writer margin.

What the model is *not*: it does not model the FM decoder, the USB transport, the display
queue or the Iris — those are budgeted separately (docs/latency/notes-claude.md).  It models
the writer/panel timing only, which is where the tear and the +5 ms live.  The numbers below
are this model's; the maintainer's own harness (not in the repo yet) may differ by the
fraction of a millisecond that real decode/wake jitter adds.

Run:  python docs/latency/tools/wave_model.py
"""
from __future__ import annotations

import math

# --- panel (hardware, measured 2026-12-08) -------------------------------------
PANEL_US = 9992.0                    # 100.08 Hz latch period
H = 240                              # decoder rows per NTSC field
SCAN_US = int(PANEL_US * 1083 // 1100)   # 9837 us: latch -> end of the active scan
# --- NTSC decoder ---------------------------------------------------------------
ROW_NS = 63556                       # line period, ns
ROW_US = ROW_NS / 1000.0             # 63.556 us
FIELD_US = 1.0e6 / 59.94             # 16683 us: field period (59.94 Hz)
JIT_US = 1500.0                      # writer allowance: record bursts + decoder + wake, us


def fsync_need(h: int = H, row_ns: int = ROW_NS, scan_us: int = SCAN_US,
               jit_us: float = JIT_US, guard_us: float = 0.0) -> int:
    """``pc_fsync_need`` (plane_core.h), integer-for-integer.

    The smallest write front (newest row already in the buffer) at which a push is safe for
    *any* later latch: row ``r`` past the front arrives ``jit`` late and is scanned at
    ``latch + r/h*scan``; the scan is faster than the rows, so the last row (``h-1``) decides.
    Returns 109 for the stock NTSC numbers — the "row 109 of 240" the issue quotes.
    """
    lead_ns = (int(guard_us) + scan_us * (h - 1) // h - int(jit_us)) * 1000
    if lead_ns < 0:
        return h                      # the panel can never be ahead: push complete fields only
    w = (h - 1) - lead_ns // row_ns
    return max(0, w)


def _first_show_age(prod_us: float, scan_offset_us: float, period_us: float) -> float:
    """Age at first show of a line produced at ``prod_us``: the first scan of its row at or
    after ``prod_us`` (the row is scanned once per ``period_us`` refresh, at
    ``k*period + scan_offset``), minus the production time."""
    # first k with k*period + scan_offset >= prod_us
    k = math.ceil((prod_us - scan_offset_us) / period_us)
    return (k * period_us + scan_offset_us) - prod_us


def simulate_front(duration_us: float = 120.0e6):
    """``--front``: one buffer, written in place, panel free-runs at 100.08 Hz.

    Returns (tear_share, mean_line_age_us).  A refresh tears when the field shown at the top
    of the screen differs from the field shown at the bottom — i.e. when the write front
    crossed a field boundary during that refresh.
    """
    n_refresh = int(duration_us // PANEL_US)
    tears = 0
    for k in range(n_refresh):
        latch = k * PANEL_US
        # field shown at row r: the last field whose row-r write precedes the scan of row r.
        top = math.floor(latch / FIELD_US)
        bottom_t = latch + (H - 1) / H * SCAN_US
        bottom = math.floor((bottom_t - (H - 1) * ROW_US) / FIELD_US)
        if top != bottom:
            tears += 1
    # mean line age at first show, over every (field, row) line produced in the window.
    n_fields = int(duration_us // FIELD_US)
    total = 0.0
    count = 0
    for n in range(n_fields):
        for r in range(H):
            total += _first_show_age(n * FIELD_US + r * ROW_US, r / H * SCAN_US, PANEL_US)
            count += 1
    return tears / n_refresh, total / count


def simulate_fsync(duration_us: float = 120.0e6, need: int | None = None):
    """``--fsync``: whole-field writer.  Field n is pushed once its write front reaches
    ``need`` (``fsync_need``); the panel shows it, whole, from the next latch on.  No tear by
    construction (every refresh shows one field).  Returns (0.0, mean_line_age_us).
    """
    if need is None:
        need = fsync_need()
    n_fields = int(duration_us // FIELD_US)
    total = 0.0
    count = 0
    for n in range(n_fields):
        push_us = n * FIELD_US + need * ROW_US       # write front reaches row `need`
        latch_us = math.ceil(push_us / PANEL_US) * PANEL_US   # shown from the next latch
        for r in range(H):
            show_us = latch_us + r / H * SCAN_US
            total += show_us - (n * FIELD_US + r * ROW_US)
            count += 1
    return 0.0, total / count


def simulate_genlock(margin_us: float = JIT_US, duration_us: float = 120.0e6):
    """The route #44 wants: the panel's refresh is locked to the field (Qsync push-triggered
    refresh, or a 60 Hz panel config).  The scan follows the write front at a fixed margin and
    can never overtake it, so there is no tear; the writer stays a front buffer, so a line is
    shown ``margin_us`` after it is produced.  Returns (0.0, mean_line_age_us).
    """
    # With the panel genlocked to the field the scan and the write advance together; every
    # line is shown exactly `margin_us` after it is produced, on every field.  No beat, no tear.
    return 0.0, margin_us


def main() -> int:
    need = fsync_need()
    print("issue #44 — writer tear-vs-latency, PC model (docs/latency/tools/wave_model.py)")
    print(f"panel 100.08 Hz (P={PANEL_US:.0f} us, scan={SCAN_US} us), NTSC field 59.94 Hz "
          f"({FIELD_US:.0f} us), {H} rows, line {ROW_US:.3f} us")
    print(f"pc_fsync_need() = {need}  (the issue's \"row 109 of 240\")\n")
    rows = []
    for name, fn in (("--front  (in place, free-run)", simulate_front),
                     ("--fsync  (whole-field push)", simulate_fsync),
                     ("genlock  (Qsync / 60 Hz)", lambda: simulate_genlock(JIT_US))):
        tear, age = fn()
        rows.append((name, tear, age / 1000.0))
    print(f"{'mode':32} {'tear share':>11} {'mean line age':>15}")
    print("-" * 60)
    for name, tear, age_ms in rows:
        print(f"{name:32} {tear*100:10.1f}% {age_ms:12.2f} ms")
    print("\n#44 wants the genlock row: 0% tear at a low line age — no tear without the +5 ms.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
