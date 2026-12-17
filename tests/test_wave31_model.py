# -*- coding: utf-8 -*-
"""The issue #31 independent rolling-wave model must behave like the goggles it models.

``docs/latency/tools/wave31_model.py`` is an independent PC model of the rolling wave's two causes
(the 4 ms hole every 16 ms in the capture ring, and the tear from writing into the buffer the panel
is scanning) across the three display routes.  These tests pin the physics they are built on — the
panel/field/ring timing, the drift that makes the hole climb the screen, the stale share the hole
leaves, that the whole-field routes do not tear, and the delay ordering the verdict rests on.
"""

import importlib.util
import os

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "wave31_model", os.path.join(REPO, "docs", "latency", "tools", "wave31_model.py")
)
wm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wm)

DURATION = 6.0   # seconds: enough fields/latches for stable shares, fast enough for a test


def test_timing_constants_match_the_issue():
    # Panel 100.079 Hz / 1080 rows, NTSC field 59.94 Hz / 240 rows, ring 16 ms with a 4 ms hole
    # — the numbers issue #31 "What is known" gives.
    assert abs(wm.PANEL_FPS - 100.079) < 0.01
    assert wm.H_PANEL == 1080
    assert wm.H_FIELD == 240
    assert abs(wm.FIELD_US - 16683.0) < 1.0
    assert abs(wm.ROW_US - 63.556) < 0.01
    assert wm.RING_US == 16000.0
    assert wm.HOLE_US == 4000.0


def test_the_hole_climbs_about_ten_rows_a_field_and_stays_old_about_six_fields():
    # The journal: "the hole lands about 10.7 lines earlier in every field" and "the rows in it
    # stay old for about 6 fields".  Both fall out of the ring/field timing.
    rows_per_field = wm.DRIFT_US / wm.ROW_US
    fields_old = wm.HOLE_US / wm.DRIFT_US
    assert 10.0 < rows_per_field < 11.5      # ~10.7
    assert 5.0 < fields_old < 7.0            # ~6


def test_the_clean_ring_has_no_stale_rows_and_the_old_ring_about_a_quarter():
    # cause 1 is the ring's foreign window: with it ~25% of decoder rows are stale, without it none.
    assert wm.stale_mask(200, "clean").sum() == 0
    share = float(wm.stale_mask(200, "holey").mean())
    assert 0.20 < share < 0.30               # ~25%


def test_the_model_reproduces_the_issue_numbers():
    rows = wm.run_all(DURATION)
    # rows: (ring, route, old_share, tear_share, age_mean_ms, age_p95_ms)
    old_a = rows[0]   # old ring + in-place
    clean_a = rows[3]  # clean ring + in-place
    clean_b = rows[4]  # clean ring + --fsync
    clean_c = rows[5]  # clean ring + compositor

    # "23 % of the rows on screen are 2 or more fields old" on the old ring (cause 1).
    assert 0.15 < old_a[2] < 0.30
    # "29.7 % of the panel refreshes show a ... tear" on a clean stream with the in-place writer.
    assert 0.25 < clean_a[3] < 0.40
    # "0.3 % old rows, no tear" with the new ring and the whole-field writer.
    assert clean_b[2] < 0.02
    assert clean_b[3] == 0.0
    assert clean_c[3] == 0.0                 # the compositor route does not tear either


def test_the_whole_field_routes_do_not_tear_on_either_ring():
    rows = wm.run_all(DURATION)
    # (b) and (c) swap a whole field at the latch: the panel never scans a buffer being rewritten,
    # so the beat tear (cause 2) is absent on both rings.
    assert rows[1][3] == 0.0   # old ring + --fsync
    assert rows[2][3] == 0.0   # old ring + compositor
    assert rows[4][3] == 0.0   # clean ring + --fsync
    assert rows[5][3] == 0.0   # clean ring + compositor


def test_the_delay_ordering_the_verdict_rests_on():
    rows = wm.run_all(DURATION)
    clean_a, clean_b, clean_c = rows[3], rows[4], rows[5]
    # The in-place writer is the fastest (a row shows as soon as it is written and scanned);
    # --fsync pays ~+4.8 ms for the whole-field push; the compositor route, modelled as a push at
    # field completion, is slower still.  This ordering is the verdict's delay argument.
    assert clean_a[4] < clean_b[4] < clean_c[4]
    # --fsync costs about the issue's +4.8 ms over the in-place writer.
    assert 3.0 < clean_b[4] - clean_a[4] < 6.5


def test_a_zero_length_run_is_handled_not_crashed():
    # Edge case: a degenerate zero-length run must not crash - it still yields the full
    # 6-row table, with every share a sane fraction.
    rows = wm.run_all(0.0)
    assert len(rows) == 6
    for _ring, _route, old, tear, _age_mean, _age_p95 in rows:
        assert 0.0 <= old <= 1.0
        assert 0.0 <= tear <= 1.0