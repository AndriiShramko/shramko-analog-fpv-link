# antsel — per-lane statistics, overload-aware antenna choice, level match

Issue [#19](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/19). Freestanding C99, integer only
(no libc, no libm): it links into both the Cortex-M7 radio-core hook (statistics + selection) and the A55 daemon
(level match). The wire contract is [`demod/stream/stream_ph.h`](../../stream/stream_ph.h) (`ph_hdr_t.lane`,
`.q_a`/`.q_b`); the diversity rule it has to agree with is `CVBS_SNAP_LANE_DIV` in
[`demod/cvbs_snap`](../../cvbs_snap/README.md).

## What it adds

The streaming path sends **one receive lane per 1 ms chunk**. Two things were open:

1. **Overload.** With the drone close a lane overloads (I/Q rms at or above ~1509 of 2047). Its noise metric can
   still look fine, but its quadrature is broken (phase imbalance 18–64°, image rejection 4–15 dB) and that paints
   the herringbone texture into the picture. The old selector had no overload notion, so it could sit on the
   overloaded lane.
2. **Flicker.** The first drone window switched lanes ~3.8 times a second, and every switch stepped the brightness
   because the two receive chains have different discriminator offsets and gains (on `t_a0c` the sync tip is
   −1.25 vs −1.30 rad/sample, the blanking −0.27 vs −0.70).

`antsel` answers both:

- **`antsel_stats_*`** fold one lane's I/Q over a chunk into three integer sums and turn them into the lane's mean
  power and **rho = |Σz²| / Σ|z|²**, an integer overload statistic (Q16, integer square root only — no float).
- **`antsel_update`** picks the next chunk's lane. It leaves an overloaded (or faded) lane within one chunk, and
  while both lanes are clean it applies the DIV rule (a lane more than 3× quieter wins alone, otherwise combine as
  MRC) behind a dwell that allows **at most one switch per second**.
- **`antsel_level_*`** track each lane's sync tip and blanking with a slow IIR and return an offset+gain that maps
  both lanes onto one reference, so a switch carries no brightness step.

## The overload statistic, and why the threshold is 0.5

rho = |Σz²| / Σ|z|² with z = I + jQ. For a lane in proper quadrature the two quadrature products cancel and rho is
tiny; a clipped or imbalanced lane makes Σz² grow. On the 15 recorded lanes of the herringbone study rho separates
clean (0.008–0.024) from overloaded (0.33–0.90) with a wide margin.

The threshold `ANSEL_RHO_OVERLOAD_Q16` is set at **0.5**, above the bottom of that overloaded range, on purpose. The
pair recording the selector must agree with DIV on — `t_a0c` — keeps a clean 142-line picture *by combining both
lanes* while its two lanes sit at rho 0.33–0.41. A threshold below 0.41 would call one of them overloaded and force
a single lane, disagreeing with DIV. So the rule the module actually enforces is:

- a lane with rho ≥ 0.5 **and** a clean sibling is avoided (left within one chunk);
- mildly imbalanced lanes (rho 0.33–0.5) are **combined** (MRC), which is exactly what DIV does on `t_a0c`;
- the severe end of the overloaded range (rho > 0.5, up to 0.90 on the recorded lanes) is what gets avoided.

`b5_0c` is the clean single-lane case: lane 1 at rho 0.013, lane 0 at 0.42, and the DIV quality ratio (lane 1 is
more than 3× quieter) picks lane 1 — which `antsel_update` reproduces. Both agreements are checked by
`test_antsel` against the real files.

## M7 cycle estimate

The only per-sample work is `antsel_stats_step`: three signed multiply-accumulates (`i·i`, `q·q`, `i·q` into int64).
On the Cortex-M7 the multiplier issues one per cycle and the three accumulators are independent, so they pipeline at
**~3 cycles per sampled step**. The statistics are per chunk (15360 samples at 15.36 MS/s), and the caller feeds them
at a stride: at the intended **stride 2** that is **~1.5 cycles per sample per lane — inside the issue's ~2-cycle
target** — and at stride 4 it is ~0.75. The rho/power finish (two divisions and an integer square root) runs **once
per chunk per lane**, off the hot path (~100 cycles total, ~0.007 cycles/sample amortised).

Two notes for the port:

- The ring already stores each lane as a packed 32-bit word `[I,Q]`. On the M7 the three sums can be had with
  `SMLAD` (I²+Q²), `SMLSD` (I²−Q²) and one `SMLAD` against a byte-swapped copy (2·I·Q) — three instructions, no
  int64 register pairs — if the portable C version ever needs squeezing further. The strided version above already
  meets the budget, so this is recorded, not required.
- The exact cycle count should be confirmed with `CMD_AP_BENCH` on the real core (the estimate above is from the
  instruction mix, not a measurement on the goggles).

## Tests

`test_antsel.c` is a host harness. The synthetic tests need no hardware and no data; the real-data tests need the
pair recordings and are skipped without them:

```sh
# from the repository root; zig as the C compiler: python -m pip install ziglang
python -m ziglang cc -O2 -I demod/dsp/antsel -o test_antsel \
    demod/dsp/antsel/test_antsel.c demod/dsp/antsel/antsel.c -lm
./test_antsel demod/data/t_a0c.iq demod/data/b5_0c.iq
```

It checks the issue's acceptance list: the overload statistic separates a clean lane (rho 0.000) from a 45°-imbalanced
one (rho 0.707); an overloaded lane is left within one chunk; a clean pair switches at most once a second (5 switches
in 5 s); a faded lane (below the power floor) is not chosen; two noisy lanes do not crash the selector; the level
match maps both lanes' sync tip and blanking onto one reference (0 grey levels of step); and on `t_a0c` / `b5_0c` the
selector picks the same lane as `cvbs_snap` DIV (MRC and lane 1).

## Files

| File | What |
|---|---|
| [`antsel.h`](antsel.h) | the API and the tunables (`ANSEL_RHO_OVERLOAD_Q16`, `ANSEL_POWER_FLOOR`, `ANSEL_MIN_DWELL_CHUNKS`, `ANSEL_MRC_RATIO_NUM`) |
| [`antsel.c`](antsel.c) | the implementation, integer only |
| [`test_antsel.c`](test_antsel.c) | the host harness above |

## Licence

AGPL-3.0-or-later, like the rest of the repository.