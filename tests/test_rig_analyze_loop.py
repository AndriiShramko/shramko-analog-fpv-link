# SPDX-License-Identifier: AGPL-3.0-or-later
"""The loop-test analysis on synthetic logs beyond its own self-test (issue #22).

Each case builds synthetic writer + probe logs with a known truth (rig_analyze.loop_fake_logs) and checks that
analyze_loop recovers the true mean within 0.2 ms and that its bootstrap 95 % interval covers the true mean.
The cases: an NTSC camera (field 16683 us, 262.5 lines, 63.56 us a line); a panel at 59.912 Hz; the probe band
at the bottom of the field; +-50 us timestamp jitter on both logs; double probe events; a missing flip line; a
log that starts in the middle of an event; only 30 events; a long-tailed latency distribution; holes over 10 %
of the time. Run: python -X utf8 -I -m pytest -q tests. Part of Shramko Analog FPV Link.
"""
import importlib.util
import os

import numpy as np
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "rig_analyze", os.path.join(REPO, "docs", "latency", "tools", "rig_analyze.py")
)
rig = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rig)


def _recover(wt, pt, truth, **kw):
    """analyze_loop on synthetic logs; assert the mean is within 0.2 ms of the truth and its 95 % CI covers it."""
    r = rig.analyze_loop(wt, pt, quiet=True, **kw)
    assert r["paired"] > 0
    mean = r["all"]["mean"]
    lo, hi = r["all"]["mean_ci"]
    assert abs(mean - truth.mean()) <= 0.2, (mean, truth.mean())
    assert lo <= truth.mean() <= hi, (lo, truth.mean(), hi)
    return r


def test_ntsc_camera():
    # NTSC: field 16683 us, 262.5 lines, 63.56 us a line; the probe band at the top of the field
    wt, pt, truth, tos, nh = rig.loop_fake_logs(seed=11, field_us=16683.0, line_us=63.56,
                                                rows_lo=100, rows_hi=161)
    r = _recover(wt, pt, truth, field_us=16683.0, line_us=63.56, lines_field=262.5)
    assert r["timeouts"] == tos and r["panel_us"] == 9992


def test_panel_at_59912_hz():
    wt, pt, truth, tos, nh = rig.loop_fake_logs(seed=12, panel_us=16691.0)
    r = _recover(wt, pt, truth)
    assert r["panel_us"] == 16691


def test_probe_band_at_the_bottom_of_the_field():
    # PAL, probe band rows 250-310 of a 312.5-line field
    wt, pt, truth, tos, nh = rig.loop_fake_logs(seed=13, rows_lo=250, rows_hi=311)
    r = _recover(wt, pt, truth, lines_field=312.5, line_us=64.0)
    # the field-end variant shifts by (312.5 - row) * 64 us, small for a bottom band
    assert r["field_end"]["mean"] < r["all"]["mean"] + 4.0


def test_timestamp_jitter_both_logs():
    wt, pt, truth, tos, nh = rig.loop_fake_logs(seed=14, jitter_us=50)
    _recover(wt, pt, truth)


def test_double_probe_events():
    # a second same-polarity probe 2 ms after each detection: the first one must win
    wt, pt, truth, tos, nh = rig.loop_fake_logs(seed=15, double_events=True)
    r = _recover(wt, pt, truth)
    assert r["probes"] > r["paired"]


def test_missing_flip_line():
    # one writer line lost: its probes stay in the log, unpaired; the rest must still be exact
    wt, pt, truth, tos, nh = rig.loop_fake_logs(seed=16, drop_flip=123)
    r = _recover(wt, pt, truth)
    assert r["flips"] == 599


def test_log_starts_in_the_middle_of_an_event():
    # a truncated probe line plus one probe before the first flip: both must be ignored
    wt, pt, truth, tos, nh = rig.loop_fake_logs(seed=17, orphan_probe=True)
    _recover(wt, pt, truth)


def test_only_30_events():
    wt, pt, truth, tos, nh = rig.loop_fake_logs(n=30, seed=18)
    r = _recover(wt, pt, truth)
    assert r["paired"] >= 25


def test_long_tailed_latency_distribution():
    # 10 % of the detections get +20..+50 ms: the mean must still recover, the CI must stay honest
    wt, pt, truth, tos, nh = rig.loop_fake_logs(seed=19, long_tail_frac=0.10, long_tail_ms=(20.0, 50.0))
    r = _recover(wt, pt, truth)
    assert r["all"]["p95"] > r["all"]["mean"]


def test_holes_over_10_percent_of_the_time():
    wt, pt, truth, tos, nh = rig.loop_fake_logs(seed=20, hole_frac=0.15)
    r = _recover(wt, pt, truth)
    assert r["hole_hit"] >= nh and r["hole_hit"] <= r["paired"]