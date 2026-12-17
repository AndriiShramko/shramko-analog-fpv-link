# -*- coding: utf-8 -*-
"""The issue #44 writer wave/tear model must behave like the writer it models.

``docs/latency/tools/wave_model.py`` puts the two shipped writer modes (``--front``,
``--fsync``) and the genlocked route #44 asks for on one set of numbers.  These tests pin the
physics they are built on — the panel/field timing, the ``pc_fsync_need`` push row, the tear
that the 100.08/59.94 Hz beat produces in ``--front``, the ~+5 ms the whole-field writer costs,
and that locking the panel to the field removes the tear without paying it.
"""

import importlib.util
import os

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "wave_model", os.path.join(REPO, "docs", "latency", "tools", "wave_model.py")
)
wm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wm)

DURATION_US = 20.0e6   # 20 s: enough beat cycles for stable shares, fast enough for a test


def test_timing_constants_match_the_hardware():
    # Panel 100.08 Hz, NTSC field 59.94 Hz, 240 rows — the numbers the issue and plane_core.h use.
    assert wm.PANEL_US == 9992.0
    assert wm.H == 240
    assert wm.SCAN_US == 9837
    assert abs(wm.FIELD_US - 16683.3) < 1.0
    assert abs(wm.ROW_US - 63.556) < 0.001


def test_fsync_need_is_the_row_the_issue_quotes():
    # "hands that buffer to the panel only once row 109 of 240 is written" (issue #44).
    assert wm.fsync_need() == 109


def test_fsync_need_moves_earlier_with_less_allowance():
    # The push row is the smallest write front that is still safe; a smaller writer allowance
    # (jit) lets the push happen earlier, which is the lever the "smaller push threshold" idea uses.
    assert wm.fsync_need(jit_us=0) < wm.fsync_need(jit_us=1500)


def test_front_tears_and_is_fast():
    tear, age_us = wm.simulate_front(duration_us=DURATION_US)
    assert 0.20 < tear < 0.45            # the beat tears roughly a third of the refreshes
    assert 4000.0 < age_us < 6000.0      # ~P/2: a line shows as soon as it is written and scanned


def test_fsync_does_not_tear():
    tear, _ = wm.simulate_fsync(duration_us=DURATION_US)
    assert tear == 0.0                   # every refresh shows exactly one field


def test_fsync_costs_about_five_ms_over_front():
    _, front_us = wm.simulate_front(duration_us=DURATION_US)
    _, fsync_us = wm.simulate_fsync(duration_us=DURATION_US)
    # The issue: "mean age of a line when it first shows: 4.96 ms before, 9.75 ms with it".
    assert 3000.0 < fsync_us - front_us < 6500.0


def test_genlock_removes_the_tear_without_the_penalty():
    # #44's done-when: no tear at a mean line age close to (here: below) the --front 4.96 ms.
    tear, age_us = wm.simulate_genlock(margin_us=wm.JIT_US)
    _, fsync_us = wm.simulate_fsync(duration_us=DURATION_US)
    assert tear == 0.0
    assert age_us < 4960.0               # no tear, and not the whole-field writer's +5 ms
    assert age_us < fsync_us


if __name__ == "__main__":
    import sys
    sys.exit(__import__("pytest").main([__file__, "-q"]))
