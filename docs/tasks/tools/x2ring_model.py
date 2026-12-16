# -*- coding: utf-8 -*-
"""Host model of the 2x (zero-order-hold) capture ring and a stride-2 reader.

Companion to ``docs/tasks/arm-state-analysis.md`` (issue #36). The 2x state writes
every 15.36 MS/s sample twice, so the ring fills at 30.72 MS/s but carries only
15.36 MS/s of unique information (KNOWLEDGE.md: "a zero-order hold of a 15.36 MS/s
stream; one parity holds 100 % of pairs within 1").

This model does two things:

  1. proves the lossless-recovery half of the proposed reader: a stride-2 read of
     the ZOH ring at the correct parity returns the original 15.36 MS/s stream
     exactly (``recover``);
  2. runs a keep-up feasibility calculation for the reader against the ring fill
     rate, anchored on the published cycle numbers (31.9 cycles/sample kernel,
     40.6 budget, 1.46x for a 2x record). The keep-up half is a *model*: the real
     Cortex-M7 clock and ring geometry are not public, so the assumptions are
     printed with the result and the threshold is a prediction, not a measurement.

Run directly for a self-check::

    python docs/tasks/tools/x2ring_model.py
"""

from __future__ import annotations

UNIQUE_RATE = 15_360_000   # Hz, the ADC / 1x stream rate
FILL_RATE = 30_720_000     # Hz, the 2x ring fill rate (every sample held twice)
KERNEL_CYCLES = 31.9       # cycles per sample, the radio-core kernel (arm-state.md)
BUDGET_CYCLES = 40.6       # cycles per sample budget (arm-state.md)
TWOX_COST = 1.46           # a 2x record costs 1.46x the CPU time (arm-state.md)


def make_signal(n: int, seed: int = 1) -> list:
    """A deterministic stand-in for a 15.36 MS/s capture: a few sinusoids, quantised.

    Real captures are 8-bit I/Q lanes; the model only needs a reproducible signal
    whose samples are distinct, so quantisation to integers is enough.
    """
    import math
    import random
    rng = random.Random(seed)
    phases = [rng.uniform(0, 2 * math.pi) for _ in range(3)]
    freqs = [0.011, 0.037, 0.11]
    out = []
    for i in range(n):
        v = sum(math.sin(2 * math.pi * f * i + p) for f, p in zip(freqs, phases))
        out.append(int(round(64 + 48 * v / 3.0)))
    return out


def zoh_ring(signal: list) -> list:
    """The 2x ring: every sample of the 15.36 MS/s stream held for two output slots."""
    ring = []
    for s in signal:
        ring.append(s)
        ring.append(s)
    return ring


def recover(ring: list, parity: int) -> list:
    """Stride-2 read at the given parity: keep one of each pair.

    This is the whole reader idea from arm-state-analysis.md §7: the 2x ring is a
    ZOH, so reading one of each pair loses no information.
    """
    return ring[parity::2]


def pair_is_within(ring: list, tol: int = 1) -> bool:
    """True when every adjacent pair of the ZOH ring agrees within `tol` (F1)."""
    return all(abs(ring[i] - ring[i + 1]) <= tol for i in range(0, len(ring) - 1, 2))


def keepup_feasibility(skip_cycles: float, clock_mhz: float | None = None):
    """Can a stride-2 reader drain the ring as fast as it fills?

    One *pair* of ring slots (one kept, one skipped) spans one unique-sample period
    (1/UNIQUE_RATE seconds), because the ring holds every sample twice. The reader
    must do its kept sample plus the skip inside that window. The clock is derived
    from the published budget: BUDGET_CYCLES cycles fit in one unique-sample period,
    so clock = BUDGET_CYCLES * UNIQUE_RATE and the cycles available per pair equal
    the budget (BUDGET_CYCLES). The kept sample costs about KERNEL_CYCLES (the
    radio-core kernel already runs at this rate in the good state); a full-cost 2x
    reader transforms both slots of the pair and costs KERNEL_CYCLES * TWOX_COST
    (the published "a 2x record costs 1.46x the CPU time").

    Returns a dict with the per-pair cycle cost, the cycles available per pair, and
    whether the reader keeps up. `skip_cycles` is the cost of the skipped sample
    (a pointer increment for the stride-2 reader).
    """
    if clock_mhz is None:
        clock_mhz = BUDGET_CYCLES * UNIQUE_RATE / 1e6
    clock = clock_mhz * 1e6
    cycles_per_pair = clock / UNIQUE_RATE        # cycles available per ring pair (= budget)
    cost_pair_stride2 = KERNEL_CYCLES + skip_cycles       # reader cost per ring pair
    cost_pair_full2x = KERNEL_CYCLES * TWOX_COST          # full-cost 2x reader per pair
    return {
        "clock_mhz": round(clock_mhz, 1),
        "cycles_per_pair": round(cycles_per_pair, 1),
        "cost_pair_stride2": round(cost_pair_stride2, 1),
        "cost_pair_full2x": round(cost_pair_full2x, 1),
        "keeps_up_stride2": cost_pair_stride2 <= cycles_per_pair,
        "keeps_up_full2x": cost_pair_full2x <= cycles_per_pair,
    }


def _selfcheck() -> int:
    signal = make_signal(4096)
    ring = zoh_ring(signal)
    assert len(ring) == 2 * len(signal), "ZOH ring must be exactly 2x the stream"
    assert pair_is_within(ring, 0), "exact replication: every pair differs by 0"
    # Lossless recovery at the correct parity, for both parities of a ZOH ring.
    assert recover(ring, 0) == signal, "stride-2 at parity 0 must recover the stream"
    assert recover(ring, 1) == signal, "stride-2 at parity 1 must recover the stream"
    # A wrong-parity read of a ZOH ring still recovers the stream (pairs are equal),
    # which is why "one parity holds 100 % of pairs within 1" is enough.
    print("lossless recovery: OK (stride-2 of the ZOH ring returns the 15.36 MS/s stream exactly)")

    # Keep-up feasibility, anchored on the published numbers. A stride-2 skip is a
    # pointer increment (~2 cycles); a full-cost 2x reader transforms both samples.
    stride2 = keepup_feasibility(skip_cycles=2.0)
    full2x = keepup_feasibility(skip_cycles=KERNEL_CYCLES * TWOX_COST)
    print("keep-up model (assumptions: clock derived from the 40.6-cycle budget at "
          "15.36 MS/s = %.0f MHz; ring fills at 30.72 MS/s):" % stride2["clock_mhz"])
    print("  cycles available per ring pair : %.1f" % stride2["cycles_per_pair"])
    print("  stride-2 reader cost per pair  : %.1f  -> keeps up: %s"
          % (stride2["cost_pair_stride2"], stride2["keeps_up_stride2"]))
    print("  full-cost 2x reader per pair   : %.1f  -> keeps up: %s"
          % (full2x["cost_pair_full2x"], full2x["keeps_up_full2x"]))
    print("NOTE: the keep-up half is a model, not a measurement. The real Cortex-M7 "
          "clock (cache off, data in slow RAM) and the ring geometry are not public; "
          "the owner's goggles must confirm coverage and gaps (target: beat 389 gaps/s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(_selfcheck())