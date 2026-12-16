# Arm-state analysis: why the radio sometimes dumps at 2x and only ~10 % of the signal arrives

Branch: `task/arm-state`. Companion to [`arm-state.md`](arm-state.md) and issue
[#36](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/36).
Level: pro (radio + DMA analysis). This document touches no device: it reasons from the
published numbers in [`arm-state.md`](arm-state.md), [`../KNOWLEDGE.md`](../KNOWLEDGE.md)
("Radio core") and issue #36, and proposes read-only checks for the owner's goggles.

Written by an AI agent (Qwen, local) for the owner (Andrii Shramko). Every number below is
quoted from those sources; §9 lists what could **not** be checked without the register dumps.

---

## 1. The phenomenon, in the numbers we already have

After a bring-up the capture lands in one of three states (15 s check, release flags, ~15 runs):

| State | Coverage (signal that arrives) | Tracker rejects in 15 s |
|---|---|---|
| Good | 92.6–95.3 % | 0–165 |
| Mixed, "53 %" | 51.0–53.3 % | 7459–7938 (about half of the 1 ms readings) |
| 2x, "10 %" | 8.7–12.6 % | 14711–15510 (about every reading) |

No check falls between the classes. The reader's tracker (`apk_trk_update` in
`ap_ph_kernel.h`) refuses a pointer reading that is **further ahead than the clock allows**.
In the 2x state the dump engine writes at 30.72 MS/s all the time, so the pointer runs ahead
of a clock calibrated for 15.36 MS/s and almost every reading is refused; only the clock
catch-ups pass (~10 %).

Four facts constrain any explanation:

- **F1 — the 2x data is a zero-order hold, not a second writer.** The ring "repeats every
  sample: a zero-order hold of a 15.36 MS/s stream; one parity holds 100 % of pairs within 1."
  So the ADC is still producing 15.36 MS/s; the 30.72 MS/s we receive is each sample held for
  two output slots. KNOWLEDGE.md agrees: "the data looks like an oversampled filter output,
  not a second writer."
- **F2 — one register word differs, and it is a bandwidth+channel word.** It reads `0x00040a00`
  when good and `0x00050856` in the 2x state. Parsed as `<bandwidth><channel>`: good = bandwidth
  **4** on channel word `0x0a00`; 2x = bandwidth **5** on channel word `0x0856` (= 5200 MHz),
  which is **stock scan slot 1**. Of 17 candidate words that differ between the two states, this
  is the one the owner reads as "the dump engine is set up for that stock slot."
  The public hook source names these exact words: in `release/v0.1/source/hook_r9/s2_ap_hook.c`
  (`TARGET_G3_1400`, the owner's firmware 01.00.1400), `0x00040a00` is the **stock value of
  `G3_SCAN_SLOT0_A`** (`0x71286ab0`, "bw0 << 16 | nf0", bandwidth 4 on `0x0a00`) and `0x00050856`
  is the **stock value of `G3_SCAN_SLOT1_B`** (`0x71286ac8`, "bw1 << 16 | nf1 mirror", bandwidth 5
  on `0x0856`). The current radio state is a separate word, `L1C_RF_CUR_NF` (`0x71248f7c`,
  "cur_bw << 16 | cur_nf"). So the differing word is a **scan-slot configuration word**, and the
  two states differ by *which stock scan slot the dump engine is set up for* — slot 0 (bandwidth 4)
  or slot 1 (bandwidth 5, `0x0856`).
- **F3 — the rate is latched at bring-up and a channel change does not clear it.** "Two channel
  changes with band-width word 4 everywhere did not clear the 2x state, so the rate seems latched
  at bring-up: in the dump engine, or in how the receive-chain pair is set up." The hook's DMA
  re-arm "sees the rate but can't change it."
- **F4 — in the mixed state the rate does track the channel.** "The dump rate follows the stock
  scan slot: 2x while the radio sits on channel word 0x0856, 1x on 0x0a00." And a channel scan
  that ended on 5200 MHz turned a mixed state good (52 % → 93 %); a tune to 5658 MHz turned a
  mixed state into 2x for a whole run.

## 2. What the numbers already rule out

- **It is not a second DMA writer.** F1 (ZOH, pairs within 1) rules out two independent producers;
  a second writer would give two different streams, not every-sample-repeated.
- **It is not the antenna mask or a longer hold.** "Fixing BAD without a new bring-up: hold — no;
  long arming — 41.5–42.0 %; antenna mask 0x03 — good once, bad once" (KNOWLEDGE.md, DEAD END).
- **It is not the hook build.** "Hook r9 came out good in 13 of 26 bring-ups, hook r13 in 11 of 27
  (Fisher p = 0.59)." The lottery is in the radio bring-up, not in our hook.
- **It is not the slot lock.** Slot lock makes the outcome binary (95.1–95.3 % or ~10 %) but is
  still good only 4 of 6, with and without it. It removes the mixed state, not the lottery.
- **It is not a re-tune/scan/idle/writer trigger on noise.** "37 of 37 r8 stream starts armed first
  time" on noise; none flipped the state. The lottery is decided at bring-up, before any of these.

## 3. Hypotheses for what sets the 2x dump rate

Each hypothesis is tied to the numbers it explains and to a read-only check that would kill it.
They are not mutually exclusive; §6 says which single observation separates them.

### H1 — The dump engine is configured for a *channel-configuration word*, and the lottery is
### which word it catches at bring-up. Band-width 5 (stock slot 1) ⇒ 2x; band-width 4 ⇒ 1x.

**Tied to numbers.** F2: the differing word is bandwidth 5 on `0x0856` in 2x, bandwidth 4 on
`0x0a00` in good. The rate is keyed to the **band-width field** of that word: band-width 5 is the
wider stock-slot channel and the dump engine answers it with 30.72 MS/s; band-width 4 gets 15.36.
F3: the word is written once at bring-up and a later channel change does not re-evaluate it, so the
rate stays latched. F4: in the mixed state the dump engine is still tracking a live scan, so the
rate follows whatever slot the radio is on.

**Why this is the leading reading.** It is the only hypothesis that explains F2 (the exact word),
F3 (the latch) and F4 (the mixed-state tracking) with one mechanism: *the dump engine's output rate
is a function of the channel-configuration word it is pointed at, and bring-up sometimes points it
at stock scan slot 1 (band-width 5, `0x0856`) rather than at the flight channel.*

**What it does not yet explain.** The owner's note that "two channel changes with band-width word 4
everywhere did not clear the 2x state." Under H1 a band-width-4 word should give 1x. The resolution
is that the **latch is in the dump engine's own setup, which the hook's re-arm reaches but the
band-width write does not** (F3: "sees the rate but can't change it"). H1 therefore predicts a
follow-up: the band-width field alone is not the whole key — there is a separate "rate-enable" or
"decimation" bit that the band-width write does not touch. §6 tests exactly this.

**Kill check (read-only).** Dump the differing word (F2) immediately after bring-up, in both states,
over ~10 bring-ups, and read its band-width field each time. H1 predicts the 2x state *always* shows
band-width 5 and the good state *always* band-width 4. If a 2x bring-up ever shows band-width 4, H1
is dead as stated and the key is a different bit.

### H2 — The receive chain runs in a true 2x (oversampled / interleaved) mode; the "ZOH" is two
### near-identical samples of the same input, not digital replication.

**Tied to numbers.** F1: the ring is "a zero-order hold of a 15.36 MS/s stream; one parity holds
100 % of pairs within 1." The phrase "within 1" (not "within 0") is the clue: an exact digital
replication would make each pair differ by 0; pairs that differ by up to 1 LSB are two *independent*
samples of the same analog input (noise on the second sample), i.e. a 2x-sampled or interleaved
receive chain, not a copy.

**Kill check (read-only).** Read the ADC / PLL sample-rate (or interleave-enable) configuration word
after bring-up in both states. H2 predicts the 2x state shows a 30.72 MS/s (or 2x-interleaved) ADC
and the good state 15.36 MS/s. A stronger discriminator: measure the pair difference on a *clean,
strong* signal. Exact replication ⇒ difference exactly 0; two independent samples ⇒ difference
follows the noise floor. If the difference is exactly 0 on a clean signal, H2 is dead and it is
digital replication (H1/H3).

### H3 — The 2x rate is a *race* between the hook bring-up and the stock idle scan: the dump engine
### inherits whatever channel configuration the stock scan was on when bring-up read it.

**Tied to numbers.** The stock idle scan cycles scan slots about every 0.5 s (KNOWLEDGE.md, "Mute-lock").
Stock scan slot 1 is band-width 5 on `0x0856`. If bring-up reads the channel configuration while the
stock scan is sitting on slot 1, the dump engine latches band-width 5 / `0x0856` ⇒ 2x; if the scan is
elsewhere or stopped, it latches the flight channel ⇒ 1x. The lottery is the scan phase at the moment
of bring-up, which is why it is a coin toss.

**What it does not yet explain.** Mute-lock stops the scan and slot lock makes the state binary, yet
the outcome is still good only 4 of 6. If the race were with the *idle scan*, stopping it should push
the outcome toward all-good. It does not, so the race is either with something else that moves, or
H3 is only part of the story.

**Kill check (volatile-only, no register write).** Vary the delay between mute-lock (scan stopped)
and bring-up: e.g. 0 ms vs 2 s. H3 predicts the 2x share falls toward 0 with a long settle delay and
stays ~1/3 with no delay. If the 2x share is unchanged by the delay, H3 is dead.

### H4 — The rate is keyed to the *tuned channel's natural band-width*, and `0x0856` (5200 MHz) sits
### where the radio picks band-width 5, while `0x0a00` picks band-width 4.

**Tied to numbers.** F4: in the mixed state the rate follows the channel (`0x0856` ⇒ 2x, `0x0a00` ⇒ 1x)
even though `CUR_NF` reads band-width 4 for both. So the dump engine is not reading `CUR_NF`'s
band-width; it is using a band-width that depends on the channel. F2: the differing word carries
band-width 5 exactly with `0x0856`.

**What it does not yet explain.** "Two channel changes with band-width word 4 everywhere did not clear
the 2x state" — if the rate were a pure function of the current channel's band-width, forcing band-width
4 should clear it. So H4 needs the same latch caveat as H1: the channel→band-width→rate mapping is
evaluated once at bring-up and then latched.

**Kill check (read-only).** Read the differing word (F2) while stepping the radio through several
channels in a *good* bring-up. H4 predicts the word's band-width field tracks the channel's natural
band-width (5 on `0x0856`, 4 elsewhere). If it stays 4 on every channel, the rate is not keyed to the
channel's band-width and H4 is dead.

## 4. Answer to the owner's question: why does the rate latch follow channel word `0x0856`?

Short answer: **`0x0856` is not special because of its frequency; it is special because it is stock
scan slot 1's channel, and stock scan slot 1 is the one configuration that carries band-width 5. The
dump engine's output rate is keyed to the band-width field of the channel-configuration word it is
pointed at, and band-width 5 appears only together with `0x0856` (stock slot 1).** So "the rate follows
`0x0856`" is a proxy for "the rate follows the band-width field of the dump-engine configuration word,
which is 5 exactly when that word is stock scan slot 1."

The supporting chain, number by number:

1. F2: the differing word is `0x00050856` (band-width 5, `0x0856`) in 2x and `0x00040a00`
   (band-width 4, `0x0a00`) in good. Band-width 5 and channel `0x0856` travel together. The hook
   source pins these to the scan-slot registers: `0x00040a00` is the stock `G3_SCAN_SLOT0_A`
   (`0x71286ab0`), `0x00050856` the stock `G3_SCAN_SLOT1_B` (`0x71286ac8`). The two states differ
   by *which stock scan slot the dump engine is set up for* — slot 0 (band-width 4) or slot 1
   (band-width 5, `0x0856`). The current radio state is the separate `L1C_RF_CUR_NF` word
   (`0x71248f7c`), which is band-width 4 in both mixed-state readings, so the rate is not keyed to
   `CUR_NF` — it is keyed to the scan-slot configuration word.
2. F1: the 2x payload is a ZOH of a 15.36 MS/s stream, so the "2x" is an output-rate/decimation
   choice, not extra analog bandwidth being captured.
3. F3: the word is set once at bring-up and a channel change does not re-evaluate it ⇒ the rate is
   latched.
4. F4: in the mixed state the dump engine still tracks a live scan, so the rate follows the slot the
   radio is on — which is why a scan ending on 5200 MHz could pull a mixed state back to good.

The honest gap: the owner's "band-width word 4 everywhere did not clear the 2x state" (F3) shows the
band-width field alone is not the entire key. The most likely missing piece is a separate
rate/decimation-enable bit inside the dump engine that the band-width write does not touch (§3 H1, §6).
That bit, not the channel word, is where the latch most likely lives.

## 5. The cheapest read-only check that shows where it latches

One register read localises the latch; no writes, no bring-up scripting:

1. After a bring-up that lands in the 2x state, read the single differing word (F2) — the one that
   reads `0x00050856` in 2x and `0x00040a00` in good. If it reads `0x00050856`, the latch is in that
   configuration word (H1/H4). If it reads `0x00040a00` even in the 2x state, the latch is elsewhere
   (the dump engine's own decimation/rate-enable, or the ADC mode — H2/H3) and this word is a red herring.
2. Then read the dump engine's control register `L1C_RXDFE_DUMP_CTL` — `0x71203634` on
   `TARGET_G3_1400` (the owner's firmware 01.00.1400), `0x71202e64` otherwise — together with the live
   dump base pointer `L1C_DUMP_BASE_PTR` (`0x71202780` / `0x71201ddc`); the hook already reads and
   writes these (`get_live_dump_base`, the `L1C_RXDFE_DUMP_CTL + 0x00..0x20` set-up in
   `s2_ap_hook.c`). Read the whole control block (offsets `0x00`–`0x20`) in both states. If a field
   differs and encodes 30.72 vs 15.36 MS/s, the latch is the dump engine's own set-up (H3) and that
   field is H1's "missing bit"; if the block is identical in both states, the rate is latched deeper
   (the RXDFE filter / ADC mode, H2) and the dump control is a red herring.

Step 1 is the cheapest: it is the word the owner already compares, and it either confirms the
configuration-word path (H1/H4) or rules it out and points at the dump engine / ADC (H2/H3).

## 6. Next captures to take (read-only, on the owner's goggles)

These are the observations that would separate the hypotheses. All are read-only; none writes a register.

- **C1 — the scan-slot configuration word across bring-ups.** Dump the F2 word (`G3_SCAN_SLOT0_A`
  `0x71286ab0` / `G3_SCAN_SLOT1_B` `0x71286ac8`) and the current-state word `L1C_RF_CUR_NF`
  (`0x71248f7c`) after ~10 bring-ups, labelling each good / mixed / 2x. Confirms or kills H1's
  band-width prediction (§3 H1) and shows whether the rate tracks `CUR_NF` or the scan-slot word.
- **C2 — the dump engine's control block `L1C_RXDFE_DUMP_CTL` (`0x71203634` on `TARGET_G3_1400`) +
  the live dump base pointer (`0x71202780`).** Read offsets `0x00`–`0x20` in both states. This is the
  "missing bit" H1/H3 predict (§4, §5). Separates the dump-engine latch (H3) from the scan-slot
  configuration path (H1) and the ADC mode (H2).
- **C3 — the ADC / PLL sample-rate word.** Read it in both states. Tests H2 (true 2x ADC) vs digital
  replication. If the ADC word is identical in both states, H2 is dead.
- **C4 — the pair-difference on a clean strong signal.** Measure |sample[2k] − sample[2k+1]| on a clean
  signal. Exactly 0 ⇒ digital replication (H2 dead); noise-floor ⇒ independent samples (H2 alive).
- **C5 — the C1 word while stepping channels in a good bring-up.** Tests H4 (band-width tracks channel).
- **C6 — the 2x share vs mute-lock→bring-up delay.** Tests H3 (the race). Volatile-only timing change,
  no register write.

C1–C3 are the decisive trio: C1 confirms the configuration-word path, C2 finds the latched bit, C3
rules the ADC in or out. With C1–C3 the mechanism is pinned down.

## 7. A proposed reader that reaches good-state coverage from the 2x state

This is the "reader" branch of the issue's either/or (it overlaps [#18](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/18),
the decim2 comparison). It touches no device and needs no register write.

**The premise (F1).** The 2x ring is a ZOH of a 15.36 MS/s stream: every sample is held for two output
slots, and one parity holds 100 % of pairs within 1. So reading **one of each pair** (stride 2, correct
parity) recovers the full 15.36 MS/s signal with no information loss. The constant-2x reader already
proved the recovery is lossless; what it did **not** do is *keep up* — it got 43.45 % coverage with
5835 gaps in 15 s (389 gaps/s) because at 30.72 MS/s the ring wraps twice as fast and the reader's
throughput is half of what the fill rate demands.

**The bottleneck is throughput, not information.** The number to beat is 389 gaps/s. A reader that
keeps one of each pair "is only worth it if it also keeps up" (KNOWLEDGE.md). So the design goal is a
stride-2 reader whose per-sample cost is low enough to drain the ring at 30.72 MS/s.

**The design — a 2x-aware stride-2 decimating reader:**

1. **Lock the parity once, not per sample.** The ring's parity is stable (one parity holds 100 % of
   pairs within 1). Detect the 2x state and lock the correct parity **once** at stream start (from the
   F2 word's band-width field, or from a one-time pointer-pace measurement), then read at stride 2
   without re-checking parity per sample.
2. **Drop the 1x-calibrated clock check.** `apk_trk_update` refuses readings further ahead than a
   15.36 MS/s clock allows; in the 2x state that refuses ~every reading (14711–15510 rejects / 15 s).
   The stride-2 reader does not run that check per sample — the parity lock replaces it. This removes
   the reject path entirely (the constant-2x reader already had 0 rejects, confirming the clock check
   is not the coverage limiter once the rate is known).
3. **Drain in DMA-burst chunks.** Read the ring in 4–8-step bursts (the DMA granularity, `APK_TRK_SLACK`
   is 4096 steps = 0.27 ms at 15.36 MS/s) so the per-chunk overhead is amortised and the reader keeps
   pace with the 2x wrap.
4. **Skip is pointer arithmetic, not processing — decimate before the per-sample work.** The skipped
   sample of each pair costs a pointer increment, not a full per-sample transform; only the kept sample
   is processed. The release build already has a hook for this: round 11's `AP_PH_FLAG_X2` copies every
   other ring step, so the remaining cost is pointer tracking and record framing, not the FM demod of
   the dropped samples. (`AP_PH_FLAG_X2` is in the r11 release build the issue quotes, not in the
   v0.1/hook_r9 source on this branch; the stride-2 idea is the same, the flag name is from the newer
   build. The 389 gaps/s are the reader falling behind on the real pointer's bursts, which a smooth PC
   pointer does not have — the design must track the write pointer at the armdiag 1 ms granularity and
   skip a record when the pointer stalls, rather than hold a constant 2x pace.)

**Cycle budget.** The radio-core kernel runs at 31.9 cycles per sample against a budget of 40.6
(arm-state.md). The stride-2 reader processes the 15.36 MS/s of *kept* samples at ~31.9 cycles/sample
and increments the pointer for the *skipped* samples at a few cycles each. Against the 40.6 cycles per
*kept* sample budget this fits with margin **if** the skip is ≤ ~5 cycles; the constant-2x reader's 43 %
shows the current path exceeds the budget, and the stride-2 + burst design is what brings it under.

**What this does not prove, and the next step.** The cycle arithmetic above is a model, not a
measurement: the real per-sample cost on the Cortex-M7 (cache off, data in slow RAM) and the ring
geometry are not public. So the claim "reaches good-state coverage (≈93 %) from the 2x state" is a
**prediction** that the owner's goggles must confirm: run the stride-2 reader in the 2x state and measure
coverage and gaps. The target is to bring 389 gaps/s down toward the good-state residual (~29 gaps/s,
KNOWLEDGE.md "Coverage").

**The host model** ([`tools/x2ring_model.py`](tools/x2ring_model.py), tested by
[`tests/test_x2ring_model.py`](../../tests/test_x2ring_model.py)) validates the two halves separately:
- *Lossless recovery — proven.* A stride-2 read of the ZOH ring at the correct parity returns the
  15.36 MS/s stream exactly, at both parities (the test asserts this). This is the half that needs no
  hardware.
- *Keep-up — a feasibility calculation, not a measurement.* Anchored on the published numbers (31.9
  cycles/sample kernel, 40.6 budget, 1.46x for a 2x record) and a clock derived from the budget
  (624 MHz), the stride-2 reader costs ~33.9 cycles per ring pair (under the 40.6 budget → keeps up)
  while a full-cost 2x reader costs ~46.6 (over budget → falls behind, matching the constant-2x reader's
  measured 43.45 % / 389 gaps/s). The real clock and ring geometry are not public, so this stays a
  prediction the goggles must confirm.

## 7b. A volatile fix, as the alternative branch

The issue's either/or is satisfied by §7 alone, but there is a concrete volatile fix the hook is already
half-built for, and it is also a diagnostic for §3 H1/H3.

**The fix — force the scan-slot band-width to 4 at bring-up.** The hook already has
`set_bw_code(uint32_t bw)` (`release/v0.1/source/hook_r9/s2_ap_hook.c`, `TARGET_G3_1400`), which writes
the band-width field into the scan-slot registers (`G3_SCAN_SLOT0_A`, `G3_SCAN_SLOT1_BW`,
`G3_SCAN_SLOT0_B`, `G3_SCAN_SLOT1_B`), and `restore_digital_stock()`, which writes the stock values back
(`0x00040a00` / `0x08560001` / `5` / `0x00040a00` / `0x00050856`). Calling `set_bw_code(4)` at bring-up
would set every scan-slot band-width field to 4 — the good state's value — so if the dump engine's rate
is keyed to that field (H1/H4), the 2x state should not appear.

- **What to write:** `set_bw_code(4)` at bring-up, before the capture arms. Volatile: it writes the
  scan-slot registers, which are not on the protected list (no `/system`, no OTP, no bootloader, no
  `/vendor/modem_firmware`, nothing that survives a power cycle).
- **When:** at bring-up, after mute-lock, before the first probe.
- **How to restore:** `restore_digital_stock()` (the hook's existing function) puts the five stock words
  back; a plain bring-up also restores them (KNOWLEDGE.md, "Mute-lock ... a plain bring-up restores them").
- **What it does not touch:** the radio path, the `odji_ctl` verbs, the traces, the ADC/PLL, the dump
  engine's DMA descriptors.

**The caveat that makes it a diagnostic, not a guaranteed cure.** The issue already reports "two channel
changes with band-width word 4 everywhere did not clear the 2x state," and "the hook ... sees the rate
but can't change it." So `set_bw_code(4)` may *not* clear the 2x state — and that outcome is itself the
answer:

- If `set_bw_code(4)` **clears** the 2x state → the dump rate is keyed to the scan-slot band-width field
  (H1/H4 confirmed), and the fix is a one-line volatile write at bring-up.
- If it **does not** clear it → the rate is latched in the dump engine's own DMA/decimation set-up, past
  the scan-slot registers (H3), and the "missing bit" is the dump engine's decimation/rate-enable word —
  exactly what capture C2 (§6) reads. The hook's DMA re-arm "sees the rate but can't change it" fits this:
  the latch is in a register the re-arm reaches but the band-width write does not.

Either way the run localises the latch, which is what the owner asked for. The owner's own re-tune repair
(re-tune to 5200 MHz band-width 4, then the flight channel, each with an 8 s check; ~12 s vs a ~47 s
bring-up if it cures ≥ 2 of 3 bad states) is the parallel volatile track and is the owner's to run; §7
is the contributor-side reader that works even when neither cure lands.

## 8. What I checked, and what I could not check

**Checked against the published numbers:** the three-state classification and its coverage/reject counts;
the ZOH structure of the 2x ring (F1); the differing register word and its band-width/channel parse (F2);
the latch and the "channel change does not clear it" result (F3); the mixed-state channel tracking (F4);
the hook-build independence (Fisher p = 0.59); the slot-lock result; the cycle budget (31.9 vs 40.6) and
the 389 gaps/s number.

**Could not check (needs the owner's goggles / the register dumps, which are "not public yet"):**
- The rest of the register map: the hook source names the scan-slot words (`G3_SCAN_SLOT0_A/B`,
  `G3_SCAN_SLOT1_A/B/BW`) and `L1C_RF_CUR_NF`, but *which* of the 17 candidate words is the dump engine's
  decimation / rate-enable, and the ADC / PLL sample-rate word, are not in the public source. Without them,
  H1's "missing bit," H2 and H3 are predictions, not findings — that is what captures C2/C3 (§6) read.
- The real per-sample cycle cost of the stride-2 reader on the Cortex-M7 (cache off, slow RAM). The §7
  budget is arithmetic, not a measurement.
- Whether the "within 1" pair difference (F1) is quantisation or noise — this decides H2. C4 settles it.
- The exact channel-word→frequency mapping (e.g. the frequency of `0x0a00`), which the issue does not give.

## 9. Plain command list for the real goggles (read-only)

The owner runs these on their unit under the usual Safety rules (volatile only, no OTP, no `/system`,
no bootloader, no `/vendor/modem_firmware`, no power cycle in a script). None of these writes a register.

The scan-slot and current-state words are named in the hook source (`TARGET_G3_1400`), so C1/C5 can
use those addresses directly; C2/C3 need the dump-engine/ADC words from the owner's 17-candidate dump.

```text
# C1 — the scan-slot configuration word (F2) + the current-state word, after each bring-up,
#      labelled good/mixed/2x, ~10 bring-ups. Stock: G3_SCAN_SLOT0_A (0x71286ab0) = 0x00040a00,
#      G3_SCAN_SLOT1_B (0x71286ac8) = 0x00050856. L1C_RF_CUR_NF (0x71248f7c) = cur_bw << 16 | cur_nf. (C1)
read  0x71286ab0 ; read 0x71286ac8 ; read 0x71248f7c

# C2 — the dump engine's control block, in both states. L1C_RXDFE_DUMP_CTL is 0x71203634 on
#      TARGET_G3_1400 (firmware 01.00.1400), 0x71202e64 otherwise; the hook already reads/writes it.
#      Read offsets 0x00-0x20 plus the live dump base pointer L1C_DUMP_BASE_PTR (0x71202780 / 0x71201ddc). (C2)
read  0x71203634+0x00 .. +0x20 ; read 0x71202780

# C3 — the ADC / PLL sample-rate word, in both states. Identical in both states => H2 dead.       (C3)
read  <adc-or-pll-sample-rate>

# C4 — pair difference on a clean strong signal (from a 15 s capture, no register access).
#      |sample[2k] - sample[2k+1]| : exactly 0 => digital replication; noise floor => independent. (C4)

# C5 — the C1 scan-slot word while stepping channels in a GOOD bring-up (tests H4).
read  0x71286ab0 per channel                                                          (C5)

# C6 — the 2x share vs mute-lock -> bring-up delay (0 ms vs 2 s), volatile timing only.
#      No register write; just change the settle delay and count 2x outcomes over ~10 bring-ups.   (C6)
```

C1, C2 and C3 are the decisive set: C1 confirms the scan-slot configuration path, C2 finds the latched
bit, C3 rules the ADC in or out. With those three the mechanism is pinned down.

## 10. Sources

- [`docs/tasks/arm-state.md`](arm-state.md) — the task, every number, and the agent prompt.
- [`docs/KNOWLEDGE.md`](../KNOWLEDGE.md) — "Radio core" table (the ZOH ring, the 17 candidate words,
  the cycle budget, the 389 gaps/s, the slot-lock and hook-build results).
- Issue [#36](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/36) — the 11 December update
  (three states, the late flip, the re-tune repair, the owner's two questions).
- [`release/v0.1/source/hook_r9/stream/ap_ph_kernel.h`](../../release/v0.1/source/hook_r9/stream/ap_ph_kernel.h)
  — `apk_trk_update` (the reject/clock-check the 2x state defeats).
- [`release/v0.1/source/hook_r9/s2_ap_hook.c`](../../release/v0.1/source/hook_r9/s2_ap_hook.c)
  (`TARGET_G3_1400`, the owner's firmware 01.00.1400) — the scan-slot register map
  (`G3_SCAN_SLOT0_A` `0x71286ab0` stock `0x00040a00`, `G3_SCAN_SLOT1_B` `0x71286ac8` stock `0x00050856`,
  `L1C_RF_CUR_NF` `0x71248f7c`), `set_bw_code`, `restore_digital_stock`, `tune_5g_sync`. This is the
  public source the issue points at ("release v0.1 source").