#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
fm_ntsc.py — scaffold for the analog-FPV FM/NTSC software demodulator.

Pure software. No device dependency. Designed to run on recorded or synthetic I/Q so it can be
developed and tested without goggles or any special hardware. See demod/README.md for the pipeline
and the latency rules.

This is a SCAFFOLD: the interfaces and docstrings are here; the DSP stages are marked TODO for
contributors. Each stage should land with a unit test that runs on a synthetic or recorded I/Q file.

Dependencies: numpy (optional scipy for filters). Keep it importable without a device.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterator, Optional

try:
    import numpy as np
except ImportError:  # keep the module importable for docs/tests tooling
    np = None  # type: ignore


@dataclass
class DemodConfig:
    sample_rate: float = 25_000_000.0      # I/Q sample rate (>= ~20-25 MSPS for reliable FM-video demod)
    video_bandwidth: float = 4_200_000.0   # NTSC luma bandwidth
    deemphasis_us: float = 0.15            # CCIR 405-1 de-emphasis time constant (microseconds, typical)
    line_freq: float = 15_734.0            # NTSC horizontal line frequency
    field_freq: float = 59.94             # NTSC field rate (interlaced)
    pixel_clock: float = 13_500_000.0      # CVBS sampling clock
    color: bool = False                    # decode chroma (subcarrier 3.579545 MHz) once luma works
    use_pll: bool = True                   # PLL FM demod (better on weak signal) vs. simple discriminator


@dataclass
class Field:
    """One NTSC field as a 2D luma array (+ optional chroma), with a monotonic timestamp (seconds)."""
    luma: "np.ndarray"
    t: float
    chroma: Optional["np.ndarray"] = None
    meta: dict = field(default_factory=dict)


def fm_demodulate(iq: "np.ndarray", cfg: DemodConfig) -> "np.ndarray":
    """Complex I/Q -> baseband composite (CVBS-like) real signal.

    TODO: quadrature discriminator  v[n] = angle(x[n] * conj(x[n-1]))  (cfg.use_pll=False),
    or a PLL-based FM demodulator (cfg.use_pll=True) for better weak-signal lock. Then low-pass to
    cfg.video_bandwidth and apply de-emphasis (one-pole IIR, cfg.deemphasis_us).
    """
    raise NotImplementedError("fm_demodulate: implement the discriminator/PLL + LPF + de-emphasis")


def recover_sync(cvbs: "np.ndarray", cfg: DemodConfig) -> dict:
    """Find NTSC timing in the composite signal.

    TODO: sync-tip clamp (compensate transmitter frequency drift), detect horizontal sync at
    cfg.line_freq, verify vertical/field sync, return line/field boundaries and an adaptive black/
    sync threshold derived from the signal's own level distribution.
    """
    raise NotImplementedError("recover_sync: implement NTSC sync detection")


def decode_fields(cvbs: "np.ndarray", sync: dict, cfg: DemodConfig) -> Iterator[Field]:
    """Yield one Field at a time (low latency: no two-field deinterlace wait).

    TODO: resample each active line to the pixel clock, slice luma (+ chroma around 3.579545 MHz when
    cfg.color), emit a Field as soon as its lines are complete.
    """
    raise NotImplementedError("decode_fields: implement line resample + luma/chroma slice")
    yield  # pragma: no cover  (keeps this a generator)


def demodulate(iq_source: "Iterator[np.ndarray]", cfg: Optional[DemodConfig] = None) -> Iterator[Field]:
    """Top-level: stream of I/Q blocks -> stream of Fields. Compose the stages above.

    The I/Q source is intentionally abstract: a recorded file reader for tests now, and later either an
    authorized goggles I/Q channel (if Phase 1 finds one) or an external receiver (fallback).
    """
    cfg = cfg or DemodConfig()
    if np is None:
        raise RuntimeError("numpy is required to run the demodulator")
    for block in iq_source:
        cvbs = fm_demodulate(block, cfg)
        sync = recover_sync(cvbs, cfg)
        yield from decode_fields(cvbs, sync, cfg)


if __name__ == "__main__":
    print("fm_ntsc scaffold. Stages are TODO; see demod/README.md. Import and test on recorded I/Q.")
