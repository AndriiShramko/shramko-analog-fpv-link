# -*- coding: utf-8 -*-
"""The 2x ring host model (docs/tasks/tools/x2ring_model.py) must hold its two claims.

Issue #36 / arm-state-analysis.md §7: the 2x capture ring is a zero-order hold of a
15.36 MS/s stream, so a stride-2 read at the correct parity recovers the stream
exactly, and a stride-2 reader is the only one of the two readers modelled that fits
the published 40.6-cycle-per-sample budget.
"""

import importlib.util
import os

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "x2ring_model", os.path.join(REPO, "docs", "tasks", "tools", "x2ring_model.py")
)
x2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(x2)


def test_zoh_ring_is_exactly_double():
    signal = x2.make_signal(512)
    ring = x2.zoh_ring(signal)
    assert len(ring) == 2 * len(signal)


def test_stride2_recovers_the_stream_at_both_parities():
    signal = x2.make_signal(512, seed=7)
    ring = x2.zoh_ring(signal)
    assert x2.recover(ring, 0) == signal
    assert x2.recover(ring, 1) == signal


def test_pairs_agree_within_the_published_tolerance():
    # KNOWLEDGE.md: "one parity holds 100 % of pairs within 1".
    ring = x2.zoh_ring(x2.make_signal(512, seed=3))
    assert x2.pair_is_within(ring, 1)


def test_stride2_reader_fits_the_budget_and_full_2x_does_not():
    stride2 = x2.keepup_feasibility(skip_cycles=2.0)
    full2x = x2.keepup_feasibility(skip_cycles=x2.KERNEL_CYCLES * x2.TWOX_COST)
    assert stride2["keeps_up_stride2"] is True
    assert full2x["keeps_up_full2x"] is False
    # The budget per pair is the published 40.6 cycles (clock derived from it).
    assert stride2["cycles_per_pair"] == x2.BUDGET_CYCLES