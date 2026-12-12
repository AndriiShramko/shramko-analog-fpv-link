# Ecosystem verdict, 2026-12-09: what we take, try and skip (Goggles 3 analog)

> **Update 11.12.2026:** superseded in part by [ECOSYSTEM-DEEPDIVE-1211.md](ECOSYSTEM-DEEPDIVE-1211.md) —
> a source-level study of AnalG3N v9.2.0 and free-visor v2.6. It reopens the two-antenna MRC verdict (M3),
> specifies the colour-killer machinery to port (M2/M5), and finds that our `stream_ph.h` and their
> `fm_s8_ap.h` share the same FM-S8 int8 contract (127 codes = π) — the cheapest integration win (M1).

We scanned the neighbouring projects and re-checked every claim of the first scan against our own captures. This is the
result, for everyone who works on the same hardware. Scope: Goggles 3 only.

One change matters more than all others: the stock idle scan (about 0.5 s, three states) still runs under our tune, so
the drone shows in only about 40 % of our records. We take the L1C2 mute-lock idea from free-visor (five code words
that AnalG3N found) behind a read-only word check and a proven restore, and A/B it before the next drone window.

## Sources and credit

- free-visor (mojavemesa-lgtm): <https://github.com/mojavemesa-lgtm/fuck-visor> (MIT). Mute-lock patch, settle gap,
  continuous ring, on-chip FM demod, MRC.
- AnalG3N: found the five mute-lock code words and the 3-tap median despiker (MIT). We credit AnalG3N wherever we use them.
- C5VRX: <https://github.com/Twotoz/C5VRX>. D32-R2 sector demodulator (a receiver).
- triversity: <https://github.com/Twotoz/triversity>. Diversity combining and the rescue PLL (simulation).
- juliensnz: <https://github.com/juliensnz/goggles3-analog>. Dithered loop test.
- OpenDJI: <https://github.com/LAP87/OpenDJI> (MIT). RAW I/Q stream command, display hooks.

## Five claims we re-checked

1. **The mute-lock words apply to our goggles, on one condition.** The patch writes five Thumb-2 code words in L1C2 RAM
   and only if the stock words match. Our pulled images are encrypted, so only a read on the goggles can decide. It is
   a code patch: our restore command does not undo it. Their evidence is one run each, with no image metric.
2. **The stock cycle is in our stream.** A fold of a drone capture peaks at 472-488 ms of index time (our index runs
   about 5 % slow, so the real period is about 0.5 s). Shares of records, high / low / dead: 39.9 / 19.9 / 40.2 % with
   the drone, 42.8 / 20.8 / 36.5 % without. The drone moves the quality only in the high state. This fits our antenna
   selector switching 3.8 times a second.
3. **"One antenna is deaf" holds only partly.** In the high state the first antenna drops a little with the drone
   (205 vs 226), the second a lot (165 vs 227). That is weaker in this geometry, not proven dead.
4. **The settle gap holds and is cheaper than the scan says.** Our raw path already waits two ticks after the stop
   latch; only the live and bench arm path releases it after a bare barrier.
5. **"We are ahead, 50.6 vs 34.6 fields/s" and "the model is in Visor's ballpark" are both refuted.** 50.6 is the PAL
   field clock including 25.8 % flywheel lines. Our 5592 lines/s are 39 % of the 14400 active-row maximum, about
   0.28-0.36 s of usable air per second against free-visor's about 0.37.

## Verdicts

| Item | Verdict | Why | Next step |
|---|---|---|---|
| L1C2 mute-lock (AnalG3N words, via free-visor) | TAKE | Drone in about 40 % of records only; largest gain for lines/s, antenna selection, noise time; volatile write, no flash | Read the 5 words, write only on 5/5 match, no-drone A/B, then drone window 2 |
| Mute-lock restore | TAKE | Our restore command does not undo a code patch | Bring-up without the words plus restore; runtime write-back only after 10 clean bench cycles |
| Slow-start guard | WATCH | Not seen by us yet | Check listening share in the first 5 s after bring-up |
| Settle gap before re-arm | TAKE | Free insurance | Two-tick delay after the stop latch in the arm path |
| Writer-pause flag | TRY | A clean decoder reset point; may explain a 5 % index mismatch | Flag plus a counter, mute-lock off/on |
| Foreign window (ring steps 0x5000-0x14000) | TRY | Present in 28-42 % of records in every state | New ring vs old ring; probe, mute-lock off/on |
| Second antenna re-diagnosis | TRY | Mixed up with the gate cycle | Separate per-antenna captures in drone window 2 |
| Fair metrics: locked fields/s, listening share | TAKE | 50.6 fields/s is a clock, not a quality figure | Counters in the decoder and the daemon status |
| Continuous ring; on-chip FM demod | WE_ARE_BETTER | Windowed reader about 0.37 s/s vs our 86.7-90.5 %; our phase core is exact at 31.4 cycles/step | Pieces of 1.5 KiB are the coverage lever |
| OpenDJI raw I/Q stream command | WE_ARE_BETTER | About 21 % of the air with silent skips | Offline raw captures only |
| RXDFE 30.72 / 61.44 MS/s | SKIP | 2-4x the load on a budget already 77 % used | - |
| OpenDJI display hooks | SKIP | Preload needs a restart of the display process, against our rule | - |
| Two-antenna combining (free-visor, triversity) | WE_ARE_BETTER | Our lanes are incoherent and improper; pre-detection was worse (2.18 vs 0.22 clicks/1000) | Revisit if coherence > 0.9 |
| One-tap I/Q whitening in the table | TRY | Targets the herringbone at no per-sample cost | Offline analysis first |
| C5VRX 32 sectors; reset-on-edge sync | WE_ARE_BETTER | Our phase lattice is 8x finer; PLL residual 0.42 vs raw 0.71 samples | - |
| D32-R2 click suppression | TRY | Catches clicks our symmetric hold misses | Offline trial |
| 3-tap median despiker (AnalG3N) | TRY | Cheapest click fix | Offline trial |
| Rescue PLL (triversity) | WATCH | Simulation only, 3 dB worse on strong signals | One kill test |
| Line lock gain and keep-lock time | TRY | One-line changes | Offline harness |
| C/N estimators | TAKE | As offline labels only | - |
| Colour burst / killer | WATCH | Our core cannot carry PAL chroma yet | Later |
| PLL demod, slicer, Catmull-Rom, temporal median (fpv-drone-analog-rs) | SKIP | Cannot track at 15.36 MS/s; adds latency | - |
| juliensnz dithered loop test | TAKE | Stimulus and detection on one clock, hardware we own | Flip mode, rows probe, loop analysis |
| Per-stage timing printout | TAKE | Shows which stage to attack | Part of the loop report |
| Median, mean, trimmed mean, p95, holes side by side | TRY | Comparable with other published figures | Never trim quantised data |
| GoPro 30 fps preview as latency instrument | SKIP | 33 ms steps, no shared clock | Cross-check only |
| Ruler | TAKE | Free and proven | Keep in the loop |
| LED + phototransistor | WATCH | Comparable with Visor's published figure; about EUR 5 of parts | When parts exist |
| Visor (about 20 ms mean, 8-12 ms lows) and other published figures | WATCH | The bar; lows are not a target | Quote each figure with its quantity |
| Firmware 01.00.1600 | WATCH | Our hook is verified on 01.00.1400 only | Find the 1600 hashes before any port |
| N3 items | SKIP | Out of scope: Goggles 3 only | - |
| Contact other projects; publish upstream | WATCH | We publish and credit here | - |

## Where we are better

- The picture is on the goggles' own screen, through the goggles' own radio, with open code. free-visor shows its picture on a PC, Visor is closed, juliensnz needs a dongle and a Mac.
- A real PAL camera with OSD works live; free-visor has run colour bars only.
- Our stream is continuous: 1 ms records covering 86.7-90.5 % of the time, with GAP/OVERRUN/FOREIGN flags. Theirs is 10.6 ms windows, about 37 %.
- The radio core costs less: exact phase at 31.4 cycles/step, against about 103 cycles/sample for their on-chip demod.
- Diversity and overload: post-detection combining, the overload detector and the herringbone root cause.
- The latency design streams lines (latest wins, no frame store); every stage is timed on one A55 clock.

## Where we are worse

- Listening share: about 60 % of our records carry no drone, because our tune runs over the stock idle scan.
- Usable air per second is about the same as free-visor's, not ahead.
- Endurance: our longest live run is 30 s; they have clean runs of 15-47 min. We also had one M7 reset (ABS8 with the no-yield rule).
- No measured glass-to-glass (model only; Visor has a measured about 20 ms); luma only; 01.00.1400 only.
- No range test, no DVR, no mode switch; the weak second antenna is still unexplained.

## What we must hit to beat Visor

- Glass-to-glass mean < 20 ms with the upper 95 % bound below 20 (at least 300 dithered loop events), p95 <= 30 ms.
- Flat latency: mean shift <= 2 ms and p95 shift <= 5 ms between a strong and a weak signal.
- Time coverage >= 99 %, listening share >= 95 %, no 0.5 s fold peak. Holes alone move the PAL model from about 19.0/29.5 to 20.8/38.4 ms.
- Panel at 100.08 Hz, checked on every run (59.91 Hz costs at least 3 ms).
- Picture: no banding, 0 wrong rows, at least 13000 of 14400 active rows/s on the drone; range at 25 mW comparable to Visor.
- Genlock only if p95 needs it (PAL model about 14.3/23.3 ms).

## Errors found in ECOSYSTEM-SCAN.md

- "88 % coverage" is a ratio of record and gap counts. Drone window 1 time coverage was 68.8 %; today 86.7-90.5 %.
- "31.9 cycles/sample, 483 records/s, the M7 is the limit" is out of date: 31.4 cycles/step, bench 997, live 929 records/s.
- "The mute-lock closes the last 12 % of records" and "the continuous ring fixes our holes" name the wrong mechanism. Our holes come from the M7 time budget; the mute-lock raises the share of covered time in which the radio listens.
- "50.6 vs 34.6, we are ahead" and "model 17.3/26.5 is in Visor's ballpark" are wrong; the model was NTSC, our camera is PAL.
- "Oscar measured with a 240 fps LED": the review names no method. "Visor N3+G3": Goggles 3 only.
- "C5VRX as a test source": it is a receiver. "D32-R2 against our coloured sparkle": our writer outputs grey NV12.
- "triversity +3.2..+8.3 dB as our diversity target" is three ideal coherent branches in simulation.
- "Display hook as interim display path" breaks our rule of not restarting the display process.
- Missing from the scan: free-visor and Visor run 01.00.1600; our hook is verified on 01.00.1400 only.

## Additions to our lanes, each with its test

- Decoder counters: locked fields/s, flywheel share, lines/s of 14400. Test: a drone replay gives locked < 50.6 and flywheel 25.8 +- 1 %.
- Click trial (despiker, adaptive window): at least +1 dB PSNR at 1-20 clicks/1000, no loss on clean captures.
- Adaptive PLL gain: edge residual -20 %, re-lock on fades not slower.
- Settle gap: 200 bench arm/stop cycles with 0 no-start; live coverage stays at 86.7 +- 1 %.
- L1C2 read command (read-only): 5 stock MATCH after a plain bring-up, 5 patched after a mute-lock bring-up.
- Writer-pause flag: with the mute-lock on, pauses drop to about 0 and the index/covered gap (4.9 points) falls below 1.
- Ring A/B plus probe hash: foreign flag at 0 % at equal coverage. Pieces stay first (coverage towards 100 %).
- Loop test: flip two row bands, dither 0-100 ms, log on one monotonic clock; 2 min gives about 600 flips; rows probe error <= 1 row.
- Daemon status: listening share, foreign share, pauses, locked fields/s; replay gives 59.8 +- 1 %.
- Drone window 2 in one batch: read and write the words without the drone (dead share < 5 %, listening >= 80 %); scan once; per-antenna captures 10 s each; live 30 s (lines/s >= 1.5x 5592, <= 1 switch/s); loop test 2 min strong, 2 min weak; then bring-up without the words as same-window baseline and restore.
