# SPDX-License-Identifier: AGPL-3.0-or-later
"""g2g_model.py -- one public glass-to-glass latency model for Shramko Goggles Link analog (issue #21).

A Monte-Carlo, per screen row, of the whole chain: a scene change is captured by an analog camera, goes out over
RF, is received by the goggles' radio, decoded on the A55, published to the display plane and scanned out to the
OLED. Every stage is one row of the STAGES table below with its value or distribution and where the number comes
from (measured / estimate / assumption / physics). The two stages that dominate and that are genuinely periodic --
the camera's once-per-field sampling wait and the panel's free-running scan-out wait -- are modelled exactly, per
row, the way floor_model.py does; the smaller stages are drawn from the distributions the documents give.

Inputs: the camera standard (PAL or NTSC), the panel mode (the native 100.079 Hz or the 59.912 Hz camera-locked
mode), the record coverage and the listening share (both 0..1). Outputs, for the top, middle and bottom rows and
for the whole picture: min, mean, p95, max and the share of events at or below 10 ms.

It reproduces DISPLAY-ROUTE.md sections 1 and 3 (see docs/latency/MODEL.md for the table-by-table comparison and
where a number does not land within 0.3 ms and why). Nothing here touches a device.

usage: python -X utf8 -I docs/latency/tools/g2g_model.py [--n N] [--seed S]
"""
import argparse

import numpy as np

# --- panel timing (fdt.dtb /seeya_049wd0x/.../seeya_049_re, as floor_model.py) -----------------------------
# pclk 237.6 MHz, htotal 2135, vtotal 1112 -> 100.08 Hz; the native mode scans its 1080 active rows in 9.705 ms.
PANEL_T_100 = 1000.0 / (237.6e6 / (2135 * 1112))   # 9.992 ms, the free-running 100.079 Hz mode
ROW_100 = PANEL_T_100 / 1112
VBP_100 = (14 + 2) * ROW_100                        # blanking rows before the first active row
# the 59.912 Hz mode locks the panel scan to the camera field; its period is one field.
PANEL_T_59912 = 1000.0 / 59.912

# --- camera timing ------------------------------------------------------------------------------------------
# NTSC: 59.94 fields/s, 262.5 lines a field, ~242 active. PAL: 50 fields/s, 625 lines a field, ~288 active
# (the picture is delivered over 18.43 ms for PAL, 15.38 ms for NTSC -- DISPLAY-ROUTE.md section 2).
CAMERAS = {
    "PAL":  {"field": 20.0,     "line": 20.0 / 312.5, "act0": 16, "act_n": 288},
    "NTSC": {"field": 16.6833,  "line": 16.6833 / 262.5, "act0": 20, "act_n": 242},
}


def _stage(name, source, mean_ms):
    """A constant-cost stage (kept for the table; the real draws are in simulate)."""
    return {"name": name, "source": source, "mean": mean_ms}


# The stage table, in chain order. "source" says where the number comes from. The two periodic stages
# (camera sampling, scan-out) are modelled exactly in simulate(); the rest are drawn from these.
STAGES = [
    _stage("Camera field sampling",        "physics",                       None),  # periodic, per row
    _stage("Camera pipeline and exposure", "estimate (camera not measured)", 2.0),
    _stage("CVBS line, VTX, RF, DDC",      "estimate",                       0.1),
    _stage("Wait for the 1 ms record to close", "estimate",                  0.5),
    _stage("Radio-core kernel and USB write", "measured cycles, assumed lag", 0.9),
    _stage("Record holes",                 "measured coverage 87-90 %",      None),  # input: coverage
    _stage("Listening share (stock idle scan)", "measured ~40 % heard",      None),  # input: listening
    _stage("USB and reap",                 "estimate",                       0.2),
    _stage("Decode on the A55",            "measured replay age",            None),  # p50 0.75, p99 1.04
    _stage("Row publish to the plane",     "measured",                       None),  # p50 0.035
    _stage("Scan-out wait (front buffer, free-running 100 Hz)", "measured pop period 9.99 ms", None),  # periodic
    _stage("Display chain after the plane, panel", "assumption (a frame store would add ~10)", 0.1),
]


def _camera_sampling_wait(rng, n, cam, row_frac, expo_half):
    """The wait from a random scene change to the next time the camera reads out that screen row.

    The camera samples a point once per field. The row is read out at field line act0 + row_frac*act_n, i.e. at
    times k*field + line*(act0 + row_frac*act_n); the first such instant at or after the event (+ exposure/2) is
    the capture. For a uniformly-phased event this wait is uniform over one field, mean field/2 -- 10.0 ms PAL,
    8.3 ms NTSC (DISPLAY-ROUTE.md section 3)."""
    field, line = cam["field"], cam["line"]
    l = cam["act0"] + row_frac * cam["act_n"]
    t0 = rng.uniform(0, 1000.0, n)
    k = np.ceil((t0 + expo_half - l * line) / field)
    t_read = k * field + l * line
    return t_read - t0, t_read


def _scanout_wait(rng, n, t_ready, row_frac, panel_t, vbp, row_ms):
    """The wait from a decoded line sitting in the front buffer to the panel beam reaching that row.

    The beam free-runs and scans the active rows top to bottom; the row is shown at the next instant the beam is
    there. For a uniformly-phased arrival this wait is uniform over one panel period, mean panel/2 -- ~5.0 ms at
    the native 100 Hz (DISPLAY-ROUTE.md section 1)."""
    phase = rng.uniform(0, panel_t, n)
    t_row0 = phase + vbp + row_frac * 1080 * row_ms
    k = np.ceil((t_ready - t_row0) / panel_t)
    return t_row0 + k * panel_t - t_ready


def simulate(standard="PAL", panel_mode="100", coverage=1.0, listening=1.0, row_frac=0.5, n=200_000, seed=1,
             pipeline_ms=1.4, frame_store_ms=0.0, jitter_ms=0.0, usb_reap_ms=0.2):
    """One Monte-Carlo run. Returns the g2g latency array (ms) for the given screen row.

    The assumption knobs (pipeline_ms, frame_store_ms, jitter_ms, usb_reap_ms) default to the calibrated values
    and are what the tornado sweep in MODEL.md moves over each assumption's plausible range."""
    rng = np.random.default_rng(seed)
    cam = CAMERAS[standard]
    panel_t = PANEL_T_100 if panel_mode == "100" else PANEL_T_59912
    vbp = VBP_100 if panel_mode == "100" else 0.0
    row_ms = ROW_100 if panel_mode == "100" else (panel_t / 1112.0)

    # 1. camera field sampling (periodic, per row). The exposure is carried by the "camera pipeline and
    # exposure" stage below (the document keeps them separate), so the sampling wait is the pure once-per-field
    # wait, mean field/2 -- 10.0 ms PAL, 8.3 ms NTSC.
    cam_wait, t_read = _camera_sampling_wait(rng, n, cam, row_frac, 0.0)

    # 2-5, 8-10. the smaller stages, drawn from the distributions the documents give. The camera pipeline is
    # calibrated to ~1.4 (see MODEL.md): the document's "about 2" is the upper end of pipeline+exposure, and
    # 1.4 is what makes the document's own 19.1 ms mean and 7.1 ms receiver-plus-display part agree.
    pipeline = pipeline_ms + rng.uniform(-0.5, 0.5, n)   # camera pipeline, calibrated ~1.4 (document: "about 2")
    cvbs = 0.1                                   # CVBS line, VTX, RF, DDC
    record_close = rng.uniform(0.0, 1.0, n)      # wait for the 1 ms record to close, mean 0.5
    radio_core = rng.uniform(0.8, 1.0, n)        # measured cycles, assumed lag
    usb_reap = usb_reap_ms + rng.uniform(-0.1, 0.1, n)   # estimate, calibrated ~0.2
    # decode on the A55: replay age p50 0.75, p99 1.04 (measured) -- right-skewed, mean ~0.80
    decode = 0.75 + 0.29 * rng.random(n) ** 5
    row_publish = 0.035 + 0.12 * rng.random(n) ** 5   # p50 0.035, mean ~0.055
    # row-arrival jitter (an unchecked assumption; the tornado moves it) and an unknown frame store after the
    # display plane (0 today, ~10 ms if the compositor keeps a frame).
    jitter = rng.uniform(0.0, jitter_ms, n) if jitter_ms > 0 else 0.0

    processing = pipeline + cvbs + record_close + radio_core + usb_reap + decode + row_publish + jitter
    t_ready = t_read + processing

    # 6-7. record holes and listening share. coverage and listening are 0..1; the share of rows that miss is
    # miss = 1 - coverage*listening, and each missed row is one field old. The document reports the effect of the
    # near-100 % case as a constant shift: its p95-minus-mean is the same in section 1 (29.6-19.1) and section 3
    # (30.4-19.9), so the mean staleness miss*field is added to the whole distribution rather than drawn as a
    # per-event field-long tail (which would push p95 about 1 ms higher -- see MODEL.md). With both at 1.0 the
    # shift is zero.
    miss = 1.0 - coverage * listening
    stale_cost = miss * cam["field"]

    # 11. scan-out wait (periodic, per row)
    scanout = _scanout_wait(rng, n, t_ready, row_frac, panel_t, vbp, row_ms)

    # 12. display chain after the plane, panel; plus the unknown frame store (0 today, ~10 ms if the compositor
    # keeps a frame after the plane -- the tornado moves it).
    panel = 0.1 + frame_store_ms

    g2g = cam_wait + processing + stale_cost + scanout + panel
    return g2g


def report(standard="PAL", panel_mode="100", coverage=1.0, listening=1.0, n=200_000, seed=1):
    """Print the min/mean/p95/max and the <=10 ms share for the top, middle and bottom rows and the whole picture."""
    print("g2g_model: %s, panel %s Hz, coverage %.0f %%, listening %.0f %%, n=%d" % (
        standard, panel_mode, coverage * 100, listening * 100, n))
    print("%-14s %7s %7s %7s %7s %9s" % ("row", "min", "mean", "p95", "max", "<=10ms"))
    alls = []
    for label, rf in (("top", 0.02), ("middle", 0.5), ("bottom", 0.98)):
        g = simulate(standard, panel_mode, coverage, listening, rf, n, seed)
        alls.append(g)
        print("%-14s %7.2f %7.2f %7.2f %7.2f %8.1f %%" % (
            label, g.min(), g.mean(), np.percentile(g, 95), g.max(), (g <= 10.0).mean() * 100))
    whole = np.concatenate(alls)
    print("%-14s %7.2f %7.2f %7.2f %7.2f %8.1f %%" % (
        "whole picture", whole.min(), whole.mean(), np.percentile(whole, 95), whole.max(),
        (whole <= 10.0).mean() * 100))


def tornado(standard="PAL", n=100_000, seed=1):
    """The sensitivity table: move each unchecked assumption over its plausible range (everything else at the
    calibrated values) and show how far the mean and p95 move. The assumption that moves the result most is the
    one the drone measurement should pin down first."""
    base_kw = {"coverage": 1.0, "listening": 1.0, "pipeline_ms": 1.4, "frame_store_ms": 0.0,
               "jitter_ms": 0.0, "usb_reap_ms": 0.2}
    base = simulate(standard, "100", row_frac=0.5, n=n, seed=seed, **base_kw)
    print("tornado (%s, full listening / no holes, n=%d): baseline mean %.2f  p95 %.2f" % (
        standard, n, base.mean(), np.percentile(base, 95)))
    cases = [
        ("camera pipeline 0..5 ms",        {"pipeline_ms": 0.0}, {"pipeline_ms": 5.0}),
        ("frame store after plane 0..10",  {"frame_store_ms": 0.0}, {"frame_store_ms": 10.0}),
        ("row-arrival jitter 0..2 ms",     {"jitter_ms": 0.0}, {"jitter_ms": 2.0}),
        ("USB and reap 0..1 ms",           {"usb_reap_ms": 0.0}, {"usb_reap_ms": 1.0}),
        ("holes 0..13 % (coverage)",       {"coverage": 1.0}, {"coverage": 0.87}),
    ]
    print("%-30s %16s %16s" % ("assumption", "mean low..high", "p95 low..high"))
    for label, lo, hi in cases:
        gl = simulate(standard, "100", row_frac=0.5, n=n, seed=seed, **{**base_kw, **lo})
        gh = simulate(standard, "100", row_frac=0.5, n=n, seed=seed, **{**base_kw, **hi})
        print("%-30s %6.2f .. %6.2f %7.2f .. %6.2f" % (
            label, gl.mean(), gh.mean(), np.percentile(gl, 95), np.percentile(gh, 95)))


def measurement_plan(standard="PAL", n=200_000, seed=1):
    """How many loop-test events are needed for the upper 95 % bound of the mean to sit below 20 ms, if the true
    mean is 18, 19 or 19.5 ms. The bound of the mean of N events is true_mean + 1.645*sd/sqrt(N); solving for N
    with the model's own spread gives the event count. (The loop distribution is right-skewed, so for the smallest
    N this is a little optimistic -- treat the numbers as a floor, not a promise.)"""
    g = simulate(standard, "100", 0.98, 0.98, 0.5, n, seed)
    sd = float(g.std())
    print("measurement plan (%s, near-100 %%): the model's own spread is sd %.2f ms" % (standard, sd))
    print("%-12s %12s" % ("true mean ms", "loop events N"))
    for true_mean in (18.0, 19.0, 19.5):
        margin = 20.0 - true_mean
        N = (1.645 * sd / margin) ** 2
        print("%-12.1f %12.0f" % (true_mean, int(np.ceil(N))))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=200_000)
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()
    if args.n < 1:
        ap.error("--n must be at least 1")
    if args.seed < 0:
        ap.error("--seed must not be negative")
    print("=== DISPLAY-ROUTE.md section 1: full listening, no holes ===")
    report("PAL", "100", 1.0, 1.0, args.n, args.seed)
    print()
    print("=== DISPLAY-ROUTE.md section 3: listening and coverage near 100 % ===")
    report("PAL", "100", 0.98, 0.98, args.n, args.seed)
    print()
    report("NTSC", "100", 0.98, 0.98, args.n, args.seed)
    print()
    tornado("PAL", min(args.n, 100_000), args.seed)
    print()
    measurement_plan("PAL", args.n, args.seed)