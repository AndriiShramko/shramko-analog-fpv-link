# agc — automatic receiver gain for range (issue #33)

Spec and code for the automatic receiver-gain controller: the controller (`agc.h`/`agc.c`),
the closed-loop simulator (`sim_agc.py`), the host harness (`test_agc.c`) and the hardware
sweep that measures the real index-to-level map. Gain index 0 is the **lowest** gain and index
13 the **highest** (issue #33: "v0.2 sets the receiver gain to index 0 (the lowest)"), so the
controller raises the index to add gain and lowers it to take gain away.

> **Status: step-down only (hypothesis).** Raising the gain is compiled out (`AGC_RAISE_ENABLED 0`): the
> raise rule cannot tell a clean signal from a weak one, and `rho` alone misses the clipped overload
> measured at 3-5 m. The index-to-level maps and noise model in `sim_agc.py` (which still mirrors the
> raise-enabled controller) are hypotheses, not fitted to measurements. Nothing calls this code yet.

## The problem

v0.1's noise was receiver overload. v0.2 sets the receiver gain to index 0 at start and the
picture is clean — but gain 0 was only tested to 5 m. Far away the signal is weak and a higher
gain is needed, and in flight the distance changes constantly. So the gain must follow the
signal, and it must not hunt.

The gain is written by `release/v0.2/rx_gain.py` (`set N`, N = 0..13). The controller below
never writes anything itself: it only decides **which index** to ask for, and the existing
volatile path (`rx_gain.py set N`, ~210-225 register writes + read-back) does the write. A
power cycle still brings DJI's stock gain back, and the stop path is unchanged.

## Signals the controller uses (all already exist today)

| signal | where it lives | per | what it tells |
|---|---|---|---|
| `rho = \|Σz²\| / Σ\|z\|²` | `demod/dsp/antsel` (integer Q16) | 1 ms chunk, per lane | overload: 0.008-0.024 clean, 0.33-0.90 overloaded (#32 explains why) |
| `q_a`, `q_b` | `stream_ph.h` (`ph_hdr_t`) | 1 ms chunk, per antenna | noise floor; lower is cleaner, `0xffff` = not measured |
| noisy lines / re-locks | the decoder (`cvbs_snap`) | per field | picture quality after the discriminator |

`rho` is the primary overload signal (it is the circularity metric #32 reproduces: a hard-limited
converter fed into the RXDFE quadrature stage collapses, and `rho` rises). `q_a`/`q_b` give the
weak-signal side. The per-field noisy-line count is the slow, picture-level confirmation.

## The unknown: the index-to-level map

The index→r25 register table is known (`rx_gain.py`: `R25 = [0,2,4,6,8,14,15,16,17,18,19,20,22,23]`,
index 12 = stock 22). The index→**carrier level (dB)** map is **not** known and is not linear:
index 9 changed the register but not the carrier level; index 0 dropped it a lot; there are no
measured points between them, and there may be a flat region around r25 18-22. The simulator
therefore tries at least three plausible maps, including one with a flat region, and the
controller is checked to behave on every one of them (or the report says which maps it needs).

## Controller design

The controller is a slow outer loop around the fast antenna selector (`antsel`). It changes the
gain index at most once per second and only when the evidence is consistent, so it never hunts.
It keeps `rho` inside a **target band**: the bottom is the top of the clean range
(`AGC_RHO_CLEAN_Q16` ≈ 0.024), the top is `AGC_RHO_STRONG_Q16` ≈ 0.10. The band top sits well
below the overload threshold (`AGC_RHO_OVERLOAD_Q16` = 0.5, the same value `antsel` and the #32
analysis use), so the carrier never has to reach the overload range for the controller to react.

- **Target band.** Keep `rho` inside [0.024, 0.10]. Below the band the signal is clean but weak
  and the gain can go up; above the band the carrier is getting strong and the gain comes down.
  The per-field noisy-line count (ceiling `AGC_NOISY_CEILING` = 16) is a secondary guard on the
  raise side, so a "weak signal" move never walks into a noisy picture.
- **Step rule.** Move one index at a time. Raise the index (more gain) only when the signal is
  clean but weak: `rho` under the band bottom and the picture still mostly clean. Lower the index
  (less gain) when `rho` is over the band top. The two thresholds are far apart — that is the dead
  band below.
- **Rate limit.** At most one index change per second, and only after a full second of
  consistent (smoothed) evidence. This is the anti-hunt rule: a change is never made on a
  single noisy measurement.
- **Hysteresis.** The "raise gain" threshold (`rho` < 0.024) and the "lower gain" threshold
  (`rho` > 0.10) are separated by a dead band, so a signal sitting anywhere in `rho` ∈ [0.024,
  0.10] is held and does not oscillate between two indices. The steady-state check (fixed
  distance, all three maps) confirms the controller converges on one index and holds it.
- **Overload rule.** When `rho` is over the band top — and a fortiori when it is over the 0.5
  overload threshold — drop the gain one index per dwell; the picture is noise until it does.
  This is the case #32 is about: the converter is hard-limited and the quadrature stage collapses
  the signal. Acting at the band top rather than at the overload threshold is what lets the
  controller track a fast approach *before* it overloads.
- **Weak-signal rule.** A weak (far) signal is clean, so `rho` is low; the controller then raises
  the gain one step per dwell, and the `rho` feedback stops it as soon as the level climbs back
  into the dead band — it never walks a weak signal into overload, because the moment `rho`
  leaves the clean range the raising stops.
- **Write failure.** If `rx_gain.py set N` reports a write failure or a read-back mismatch, the
  controller **holds the current gain** (does not retry in a loop, does not flap) and leaves the
  stop path as it is. The next dwell may try again only if the signal evidence still asks for it.

## Acceptance (from the issue)

- No hunting: at most 1 change per second in steady state, and no flipping between two indices.
- Overload is left within a time the report states and justifies.
- The controller works on every index-to-level map tried, or the report says which maps it needs.
- `python -X utf8 -I security/scan_contribution.py --all` shows 0 BLOCK.

## Files

| file | what |
|---|---|
| `agc.h` / `agc.c` | the controller: integer-only, no libc, takes `rho`, `q_a`, `q_b`, noisy-line counts; returns the next gain index (or "hold") |
| `sim_agc.py` | the closed-loop simulator: level model (3 index→level maps incl. the flat region), flight profile 0.3 m→300 m→0.3 m in 60 s + a fast low pass, noise model fitted to the issue's table; runs the flight and the steady-state checks and writes `sim_agc_<map>.png` (level / index / noisy lines) |
| `test_agc.c` | host harness (`test_agc`): the no-hunt, rate-limit, overload-escape, write-failure and all-map convergence checks against the real `agc.c` |
| `README.md` | this spec + the hardware-sweep list below |

Run the simulator and the harness from a checkout:

```
python -X utf8 demod/dsp/agc/sim_agc.py          # boot index 0 (what v0.2 uses); or: ... sim_agc.py 12
python -m ziglang cc -O2 -I demod/dsp/agc -o test_agc demod/dsp/agc/test_agc.c demod/dsp/agc/agc.c -lm
./test_agc
```

## The smallest hardware sweep to measure the real index-to-level map

We do not know the index→carrier-level map, and the controller is deliberately written to be
robust on every plausible one. To collapse the uncertainty to a single map, run this on the
goggles (drone on R1 5658 MHz, firmware 01.00.1400, same setup as the issue #33 table). Each
point: set the gain with `rx_gain.py set N`, hold the drone at a **fixed** distance, and log for
**60 s** the same fields the issue table already has — per-antenna scan rms and peak, the
per-field noisy-line count, and (if the build has it) `rho` per lane from `antsel`. Fixed
distance is the point: it removes the path-loss variable so the only thing that changes between
points is the gain.

1. **Index 0** at 0.3 m and at 5 m — the two anchors we already have (lowest gain).
2. **Index 12 (stock, r25 22)** at 0.3 m and at 5 m — the other anchor (DJI's default).
3. **Index 6** (r25 14, the middle of the register table) at 5 m — one point between the anchors.
4. **Index 9** (r25 18) at 5 m — the issue saw it change the register but not the level; confirm.
5. **Index 10, 11** (r25 19, 20) at 5 m — fill the suspected flat region around r25 18-22.
6. **Index 3** (r25 6) at 5 m — check whether the low end is linear or stepped.

That is 10 short logs (a few minutes each). What it answers: whether the map is linear, stepped,
or flat around r25 18-22, and where the clean-window top (`AGC_RHO_STRONG_Q16`) should sit on the
real hardware. With those points the simulator's three maps collapse to the measured one and the
controller's two thresholds can be finalised. **Nothing persistent is written** — every point goes
through the same volatile `rx_gain.py set N` path, and at the end DJI's stock value (22) is
restored, exactly as the stop path does today.