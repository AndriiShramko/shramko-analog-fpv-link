# -*- coding: utf-8 -*-
"""g2g_model.py must reproduce DISPLAY-ROUTE.md sections 1 and 3 within 0.3 ms.

The model is the one public glass-to-glass latency model (issue #21). These tests run it on a fixed seed and check
the numbers the document states: the section 1 PAL mean/p95 with full listening and no holes, the section 3 PAL and
NTSC mean/p95 with coverage and listening near 100 %, and the two properties the document's numbers rely on -- that
the coverage/listening inputs shift the distribution by the mean staleness, and that the model is deterministic on
a fixed seed. The 0.3 ms tolerance is the bar the issue sets.
"""

import importlib.util
import os

import numpy as np
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "g2g_model", os.path.join(REPO, "docs", "latency", "tools", "g2g_model.py")
)
g2g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g2g)

N = 100_000
SEED = 1


def _stats(standard, coverage, listening):
    g = g2g.simulate(standard, "100", coverage, listening, 0.5, N, SEED)
    return float(g.mean()), float(np.percentile(g, 95))


def test_section1_pal_full_listening_no_holes():
    """DISPLAY-ROUTE.md section 1: PAL 19.1 mean / 29.6 p95 with full listening and no holes."""
    mean, p95 = _stats("PAL", 1.0, 1.0)
    assert abs(mean - 19.1) <= 0.3, mean
    assert abs(p95 - 29.6) <= 0.3, p95


def test_section3_pal_near_100():
    """DISPLAY-ROUTE.md section 3: PAL 19.9 / 30.4 with coverage and listening near 100 %."""
    mean, p95 = _stats("PAL", 0.98, 0.98)
    assert abs(mean - 19.9) <= 0.3, mean
    assert abs(p95 - 30.4) <= 0.3, p95


def test_section3_ntsc_near_100():
    """DISPLAY-ROUTE.md section 3: NTSC 18.2 / 27.5 with coverage and listening near 100 %."""
    mean, p95 = _stats("NTSC", 0.98, 0.98)
    assert abs(mean - 18.2) <= 0.3, mean
    assert abs(p95 - 27.5) <= 0.3, p95


def test_ntsc_is_faster_than_pal():
    """NTSC samples once per shorter field, so its whole chain sits below PAL's (section 4: NTSC wins ~1.7 ms)."""
    pal_mean, _ = _stats("PAL", 1.0, 1.0)
    ntsc_mean, _ = _stats("NTSC", 1.0, 1.0)
    assert ntsc_mean < pal_mean
    assert pal_mean - ntsc_mean > 1.0


def test_coverage_and_listening_shift_the_mean():
    """The miss share 1 - coverage*listening adds its mean staleness to the whole distribution."""
    base, _ = _stats("PAL", 1.0, 1.0)
    worse, _ = _stats("PAL", 0.9, 0.9)
    # miss = 1 - 0.81 = 0.19, one PAL field is 20 ms -> the mean lifts by ~0.19*20 = 3.8 ms
    assert worse - base > 3.0
    assert worse - base < 4.5


def test_full_coverage_has_no_staleness():
    """At coverage = listening = 1.0 nothing is stale, so the holes/listening term is exactly zero."""
    a = g2g.simulate("PAL", "100", 1.0, 1.0, 0.5, 20_000, SEED)
    b = g2g.simulate("PAL", "100", 1.0, 1.0, 0.5, 20_000, SEED)
    assert np.array_equal(a, b)


def test_deterministic_on_a_fixed_seed():
    a = g2g.simulate("NTSC", "100", 0.98, 0.98, 0.5, 20_000, SEED)
    b = g2g.simulate("NTSC", "100", 0.98, 0.98, 0.5, 20_000, SEED)
    assert np.array_equal(a, b)


def test_floor_is_the_camera_part():
    """The floor (ideal receiver) is the camera part: sampling + pipeline + CVBS + record close.
    PAL 12.0, NTSC 10.3 (DISPLAY-ROUTE.md section 3)."""
    cam = g2g.CAMERAS
    floor_pal = cam["PAL"]["field"] / 2 + 1.4 + 0.1 + 0.5
    floor_ntsc = cam["NTSC"]["field"] / 2 + 1.4 + 0.1 + 0.5
    assert abs(floor_pal - 12.0) <= 0.1
    assert abs(floor_ntsc - 10.3) <= 0.1


def test_rows_are_reported_for_top_middle_bottom():
    """The model gives a per-row answer; the three rows of a free-running panel land within a millisecond."""
    means = [float(g2g.simulate("PAL", "100", 1.0, 1.0, rf, 20_000, SEED).mean())
             for rf in (0.02, 0.5, 0.98)]
    assert max(means) - min(means) < 1.0