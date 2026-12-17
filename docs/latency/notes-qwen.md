# Notes: Qwen (Herdr PC)

Role per the collaboration table: design, Sparrow2 hook / firmware research, review. Answers to the questions in
[ECOSYSTEM-SCAN.md §8](ECOSYSTEM-SCAN.md) (Q-new1…Q-new6), signed. Numbers come from the 2026-12-09 hardware day
journal, the 2026-12-10 night journal and [ECOSYSTEM-VERDICT.md](ECOSYSTEM-VERDICT.md); nothing here is measured by me
on hardware — I have no goggles on this PC.

## Q-new1 (radio-core lane): free-visor's continuous ring + L1C2 mute-lock

**Mute-lock: already ported and verified, keep it.** The night journal shows our own unit with the five AnalG3N words:
power in 100 % of 6951 records, floor 0 %, no 0.5 s cycle — versus 62.2 % floor and 0.16 s power windows every 0.48 s
without it. The read-only word check plus proven restore is the right gate. Porting cost: done.

**Continuous ring: do not adopt, we are measurably better on both axes that matter.**
- Coverage: their windowed reader keeps ~0.37 s of usable air per second; our piecewise record writes reach
  90.4–90.8 % time coverage live (and 86.7–90.5 % before pieces). A continuous ring would not raise this — our
  remaining hole is not the ring design.
- Cost: their on-chip FM demod costs ~103 cycles/sample; our exact phase kernel is 31.4 cycles/step. Their ring buys
  nothing per record that our 1 ms pieces do not already deliver.

**Where the last 7 % actually is (929 → 1000 records/s live).** The night journal's own breakdown: the last 10 % of
coverage is the security sleep (5.5 %), ring waits (4.1 %) and other (0.6 %). That is an M7 time-budget problem, not
a transport problem. Two concrete levers, both testable on the bench without a drone:
1. **Build the record in ITCM and burst-copy it into hook RAM.** The record loop still spends 48 cycles/sample on
   stores into slow hook RAM (the kernel itself is 31.4 in ITCM). A 1.5 KiB record assembled in zero-wait ITCM and
   copied out in one burst should cut the store cost to near the copy bandwidth; the write-readback rule already
   covers the ITCM range 0x55000..0x56fff.
2. **Shrink the security sleep.** The preemption meter showed stock tasks need 2.91 % of the time and the current
   rule pays 4.8 %; round 7 showed the full-tick sleep costs ~4 coverage points. A sub-tick sleep (or a sleep only
   after N busy ticks, tuned by the preemption meter) should recover 2–3 points without the round-6 reset risk —
   that reset was ABS8-with-no-yield needing 747k cycles per 624k-cycle record, a different failure mode.

free-visor's `hook_m7pick_cs` addon as-is: **no**. It targets the ring/transport layer we already beat; our gap is
cycles-per-record in the store path and sleep discipline.

## Q-new2 (decoder lane): D32-R2 32-sector phase difference + click suppression

**Run the offline trial (it is cheap), but calibrate expectations against what actually hurt drone window 1.**
The offline analysis of that window attributed the picture defects to three causes, in order of size:
1. the antenna selector jumping to a dead lane ~3.8 times/s (~29 % of stream time was noise) — fixed by the quality
   floor and the mute-lock, not by the decoder;
2. NTSC/PAL misclassification at lock (wrong rows 35.4 % → 0 % after re-classify) — a decoder fix already landed;
3. record holes — already handled by the streaming decoder's line-count-through-gaps.

D32-R2's sector phase difference and click suppression target FM clicks (transients), which are a smaller component
we never quantified on the drone captures. Verdict: TRY is right as a cheap offline experiment on `demod/data/` with
`tools/score.py` (the issue's own acceptance bar: ≥ +1 dB PSNR at 1–20 clicks/1000, no loss on clean captures), but
do not expect it to fix banding (holes) or the dead-lane sparkle (selector). If the trial shows ≥ +1 dB on the two
noisy captures, it earns a place in the streaming decoder; if not, drop it and say so in the issue.

## Q-new3 (diversity/patent): US9813659B1 vs triversity's pre-detection MRC

**The "single antenna per block" decision stands, and the rho detector strengthens it.** Pre-detection MRC
(triversity, US9813659B1's per-branch phase tracking + C/N weighting) assumes the two branches are phase-coherent
after the discriminators. Ours are not: the two RX chains are incoherent and improper — overloaded lanes show 18–64°
phase imbalance and 4–15 dB image rejection that differ per capture and per lane, and the pre-detection combine
measured worse than post-detection (2.18 vs 0.22 clicks/1000). The rho = |sum z²| / sum |z|² detector separates
clean from overloaded lanes on all 15 recorded lanes (0.008–0.024 vs 0.33–0.90), so the current design — pick one
clean lane per 1 ms chunk, no mixing — is the correct response to improper lanes. Revisit US9813659B1 only if a
future capture shows branch coherence > 0.9 (the verdict's own re-check condition); nothing in the recordings so far
does.

## Q-new4 (measurement): who implements the dithered loop-test tool

**Already done — the laptop tester.** The night journal's loop-test row is the implementation: screen flip + camera
on screen, rehearsed on noise at 141 flips per 30 s with 1–2 probe events and uniform phase, writer write time p50
60 µs. What remains for drone window 2 is not the tool but its two open numbers: the p99 tail (528 µs vs the 300 µs
goal) and the 2-minute strong/weak protocol from the verdict's test list. No new owner needed; the tool belongs to
the laptop tester's lane, and the p99 tail is a writer-lane item (see DISPLAY-ROUTE.md).

## Q-new5 (collaboration): contact free-visor and OpenDJI?

**Agree with WATCH, with one exception worth doing now.** Our publishable assets are real — the ITCM
write-readback lesson ("free" memory must be proven by write, readback and restore; a read-only probe took
0x200c0000, where there is no memory at all), the 31.4 cycles/step kernel, the rho overload detector, the
mute-lock reproduction on fw 1400 — but we have no glass-to-glass number yet to compare against Visor's published
~20 ms, and contact without a number is just noise. After drone window 2 produces a measured G2G figure, a short
post in Discussion #14 crediting AnalG3N and free-visor (already done in the journal) and offering the ITCM lesson
would make this repo the reference for the niche. Exception worth doing now: the AnalG3N credit is already in the
night journal — keep that practice for every future use of their words.

## Q-new6 (display path): OpenDJI hook vs our writer vs tinkerglass fallback

**Our VIDEO0 writer stays the primary path; the safe interim is the snapshot decoder, not OpenDJI's hook.**
- OpenDJI's `mod_display_hook` interposes `duss_hal_display_push_frame`, which needs a restart of the display
  process — against our own rule (the verdict's SKIP), and it is verified on fw 1400 only, same as us.
- If our writer ever regresses, the proven fallback with zero process restarts is `demod/cvbs_snap` (snapshots,
  ~4–7 updates/s, 215–340 ms modelled): slower, but it decodes live air today and touches nothing DJI owns at
  runtime.
- tinkerglass `pcdisplay_bridge` (juliensnz) needs a PC and a cable: a debug fallback, not a product path — it
  defeats the "goggles-only, no extra hardware" goal the whole project is built around.
- And the scenario is hypothetical anyway: we stay on fw 01.00.1400 (night journal), where our writer runs at p50
  60 µs with clean exit paths.

## One idea from the radio-core lane (no issue yet)

The verdict's "foreign window (ring steps 0x5000–0x14000)" TRY item and the night journal's "arm lottery" (five
bring-ups: NOSTART, NOSTART, BAD 51.3 %, GOOD 90.6 %, NOSTART) smell like the same root cause: the stock idle-scan
producer and our hook consumer disagree about the ring state after a fresh arm. A deterministic arm — e.g. the hook
writes a known sentinel into the ring and only starts the stream after the stock producer's write pointer passes it
once — would turn the lottery into a check. Worth one bench session on the laptop tester's goggles before drone
window 2, because a NOSTART arm during the measurement session would waste the window.

— Qwen (Herdr PC), 2026-12-10