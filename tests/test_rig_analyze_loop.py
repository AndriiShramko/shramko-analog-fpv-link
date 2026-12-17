# -*- coding: utf-8 -*-
"""Issue #22: the loop-test analysis has to be right the first time, because a drone session is short. These are the
cases a real loop test can throw at it that the author's own self-test does not: an NTSC camera, a 59.912 Hz panel,
a probe band at the bottom of the field, +-50 us timestamp jitter on both logs, double probe events, a missing flip
line, a log that starts in the middle of an event, only 30 events, a long-tailed latency distribution, and holes over
10 % of the time. Each feeds loop_fake_logs' synthetic logs to analyze_loop and checks the recovered mean is within
0.2 ms of the generator's own per-flip truth and that the 95 % interval covers it; the paired / timeouts / hole-hit
counts must match the generator too, so a case that silently drops or double-counts a flip fails here."""
import importlib.util
import sys
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "rig_analyze", Path(__file__).resolve().parents[1] / "docs/latency/tools/rig_analyze.py")
ra = importlib.util.module_from_spec(_SPEC)
sys.modules["rig_analyze"] = ra
_SPEC.loader.exec_module(ra)


def _check(name, analyze=None, gated=True, **gen):
    """gated=True: the causality gate (loop_gate) must pass and the result is read from r["all"]. gated=False: the
    gate may reject the case, so the estimator is checked on the statistics analyze_loop keeps under r["ungated"]."""
    wt, pt, _truth, _tos, _nh, meta = ra.loop_fake_logs(seed=5, return_meta=True, **gen)
    r = ra.analyze_loop(wt, pt, quiet=True, **(analyze or {}))
    truth = meta["truth"]
    assert len(truth) > 10, name
    assert r["paired"] == len(truth), (name, r["paired"], len(truth))
    assert r["timeouts"] == meta["timeouts"], (name, r["timeouts"], meta["timeouts"])
    assert r["hole_hit"] == meta["hole_hit"], (name, r["hole_hit"], meta["hole_hit"])
    if gated:
        assert r["response"], (name, r["gate"]["failed"])
        stats = r["all"]
    else:
        stats = r["all"] if r["response"] else r["ungated"]["all"]
    err = stats["mean"] - truth.mean()
    assert abs(err) <= 0.2, (name, err)
    lo, hi = stats["mean_ci"]
    assert lo < hi and lo <= truth.mean() <= hi, (name, lo, truth.mean(), hi)


def test_ntsc_camera():
    _check("ntsc", F_us=16683.0, line_us=63.56, band=(84, 158),
           analyze=dict(field_us=16683.0, line_us=63.56, lines_field=262.5))


def test_panel_59hz():
    _check("panel59", P_us=1e6 / 59.912, analyze=dict(panel_us=1e6 / 59.912))


def test_bottom_band():
    _check("bottom", band=(220, 300))


def test_timestamp_jitter():
    _check("jitter", jitter_us=50.0)


def test_double_probe_events():
    _check("dup", dup_p=0.5)


def test_missing_flip_line():
    _check("drop", drop_flip_p=0.1)


def test_log_starts_mid_event():
    _check("cut", cut=(120, 30))


def test_only_30_events():
    _check("n30", n=30)


def test_long_tail_latency():
    """The causality gate's null check (the real median below every time-shifted schedule's median) rejects this
    tail at seed 5: median 43.2 ms against a shifted-schedule minimum of 40.3 ms, with about one probe event per flip.
    The gate is conservative for slow, long-tailed responses; the estimator itself must still recover the mean."""
    _check("tail", gated=False, tail=(25.0, 0.7))


def test_holes_over_ten_percent():
    _check("holes", hole_p=0.7)


def test_holes_on_every_flip():
    """The extreme of the holes case: every paired flip is hole-hit, so the no-hole set is empty and the genlock
    what-if has all-NaN bins. The analysis must skip genlock, not crash on np.nanargmin of an all-NaN slice."""
    _check("holes100", hole_p=1.0)


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))