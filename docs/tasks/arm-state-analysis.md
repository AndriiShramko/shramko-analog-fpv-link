# Arm-state analysis: why the radio sometimes streams at ~10 % coverage

Issue [#36](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/36), task
[`docs/tasks/arm-state.md`](arm-state.md). PC-only analysis: it rests on the published numbers
([`docs/KNOWLEDGE.md`](../KNOWLEDGE.md), "Radio core"; the issue body; the task file) and on the
public hook source [`release/v0.3/source/hook_r13/s2_ap_hook.c`](../../release/v0.3/source/hook_r13/s2_ap_hook.c)
(`TARGET_G3_1400`, firmware 01.00.1400). No device was touched.

**What I could not check.** The register dumps and the coverage rows are not public yet, so I could
not pin down *which* of the 17 candidate words is the rate key, nor whether a bandwidth-word write
takes after bring-up. The kill tests below are what would settle both on the goggles.

## The three states, in numbers

| State | Coverage | Plain reader | A reader that knows the rate |
|---|---|---|---|
| Good | 92.6–95.3 % | 95.16 % | 94.97 % (X2 v2) |
| Mixed ("53 %") | 51.0–53.3 % | ~50 % | — |
| Pure 2x ("10 %") | 8.7–12.6 % | 9.995 %, 15267 rejects / 15 s | 43.45 %, 0 rejects, 5835 gaps (389/s) |

## What is already proven

- **The 2x ring is a zero-order hold.** Every 15.36 MS/s sample is repeated twice; parity 0 holds
  100 % of pairs within 1. Reading one of each pair therefore loses *no information* — the 10 % state
  is a coverage/reader problem, not a lost-signal problem.
- **The rate is exact, not jitter.** The dump runs at 30.72 MS/s in the 2x state and 15.36 MS/s in the
  good state.
- **The rate is latched per bring-up/scan.** It moves only on a scan or a re-tune (52 → 93 % after a
  scan; 10 → 86 % on a 5200 MHz probe), never on its own between them.
- **The plain reader's rejects are the clock check.** A pointer that runs ahead of the 1x clock is
  refused (`apk_trk_update`); a reader that knows the rate is 2x gets 0 rejects (constant-2x 43.45 %,
  X2 v2 43.43 %). So the 10 % → 43 % jump is purely "stop refusing the 2x pointer".

## The lead, from the hook source

The hook defines the two stock scan slots (`TARGET_G3_1400`):

| Register | Address | Stock value | Meaning |
|---|---|---|---|
| `G3_SCAN_SLOT0_A` / `_B` | `0x71286ab0` / `0x71286ac4` | `0x00040a00` | bandwidth word **4**, channel word `0x0a00` |
| `G3_SCAN_SLOT1_B` | `0x71286ac8` | `0x00050856` | bandwidth word **5**, channel word `0x0856` (5200 MHz) |

The register that differs between the good and the 2x state reads exactly these two stock values
(`0x00040a00` good, `0x00050856` in 2x). So the maintainer's reading — *"the dump engine is set up for
that stock slot"* — is that **the 2x state is the radio sitting on a bandwidth-5 configuration (stock
scan slot 1), and the dump inherits that slot's rate.** The four hypotheses below are ways to make
that precise and to kill it.

## Hypotheses for what sets the 2x dump rate

### H1 — the dump rate follows the active scan-slot bandwidth word
The RXDFE dump runs at the sample rate of the slot the radio is actually on: bandwidth 5 → 30.72 MS/s
(2x), bandwidth 4 → 15.36 MS/s (1x). The bring-up lottery is which slot's configuration the radio
latches.
- **Explains:** the differing register equals the slot-1 vs slot-0 stock values; "the dump engine is
  set up for that stock slot"; the state moves on a scan (a scan re-tunes the slots); the 5200 MHz
  probe (slot 1's channel).
- **Strains:** the slot lock (both slots on one channel) is still good only 4 of 6 — if the rate were
  purely the slot's bandwidth the lock should make it deterministic; and a tune to 5658 MHz turned a
  mixed state into 2x, which is not slot 1's 5200 MHz channel.
- **Kill test (read-only):** read the active bandwidth word and channel word right after a bad and a
  good bring-up (`L1C_RF_CUR_NF` plus the two slot registers). If bad is always bandwidth 5 and good
  always bandwidth 4, H1 stands; a bandwidth-4 state that still dumps at 2x kills it.

### H2 — the 2x data is an oversampled filter output, not a second writer
There is one writer; in the 2x state the RXDFE filter runs oversampled (×2, zero-order hold) and the
dump engine faithfully records it. This is the filter's normal oversample mode, not a defect to remove.
- **Explains:** "the data looks like an oversampled filter output, not a second writer"; the ring
  repeats every sample (parity 0 holds 100 % of pairs within 1).
- **Status:** near-proven by the ZOH observation. It reframes #36 — the fix is not to find a second
  writer but to either stop the oversample or read it correctly.
- **Kill test:** check the whole ring, not only parity 0 — is *every* consecutive pair exactly equal (a
  pure ZOH)? If some pairs differ by more than 1, it is not a pure ZOH and a second component exists.

### H3 — the rate is latched in the dump engine's DMA set-up, out of the hook's reach
The dump rate is fixed in the RXDFE dump engine's DMA configuration at bring-up. The hook's DMA re-arm
sees the rate butcannot change it — which is why a longer hold and re-tunes did not cure it.
- **Explains:** "the hook can't change the rate. Its DMA re-arm sees the rate but can't change it; a
  longer hold did not cure it"; "the rate seems latched at bring-up: in the dump engine, or in how the
  receive-chain pair is set up."
- **Kill test (read-only):** read the dump engine's control register (`L1C_RXDFE_DUMP_CTL` and the dump
  base pointer the hook already reads at `0x71201ddc`/`0x71202780`) right after a bad and a good
  bring-up. If it encodes 30.72 vs 15.36 MS/s, H3 holds; a volatile write of the good value after
  bring-up is then the fix to test.

### H4 — the trigger is the scan landing on the 5200 MHz slot
The lottery is which channel the radio's scan settles on; landing on 5200 MHz (slot 1's channel,
bandwidth 5) latches the 2x dump.
- **Strains:** window 3's only good probe was on 5200 MHz, and a tune to 5658 MHz turned a mixed state
  into 2x — the channel↔rate mapping is not clean. This reads more like a correlate than a cause.
- **Kill test:** log the active channel word together with the dump rate (armdiag's 1 ms pointer rate)
  across many bring-ups and scans. If the rate flips only on the 5200 MHz channel, H4 holds; if it flips
  on other channels too, the channel is a red herring and H1/H3 are the cause.

## The cheapest read-only check that would settle it

One read-only probe, run after each bring-up and after each scan, with no writes — safe under the
task's rules:

1. `L1C_RF_CUR_NF` — the state word the tracker already keys on.
2. `G3_SCAN_SLOT0_A` and `G3_SCAN_SLOT1_B` — the active bandwidth + channel words.
3. `L1C_RXDFE_DUMP_CTL` and the dump base pointer — the dump engine's configuration.
4. armdiag's 1 ms pointer rate — the 1x / 2x / stall classes.

Correlating these four over ~20 bring-ups separates H1 (bandwidth word), H3 (dump-engine latch) and H4
(channel) in a single window. This is the observation I would run first.

## A volatile fix to test (with restore)

If H1/H3 hold, the fix is a bandwidth-word write at bring-up:

- **What:** after the radio comes up, read the active bandwidth word; if it is 5 (the 2x state), write
  bandwidth 4 with the hook's existing `set_bw_code(4)` — it already writes the slot-0/slot-1 mirrors —
  then re-check the dump rate.
- **When:** in the bring-up sequence, right after `restore_digital_stock()` and before the stream
  starts — the same place the slot lock acts.
- **Restore:** `restore_digital_stock()` already restores the stock words (slot 0 `0x00040a00`, slot 1
  `0x00050856`), so the teardown path is unchanged; the fix writes nothing that survives a power cycle.
- **Forbidden areas:** no OTP, no bootloader, no `/vendor/modem_firmware`, no Iris registers, no
  display-processor registers — this touches only the RXDFE scan-slot/bandwidth words the hook already
  writes.
- **Caveat:** the task says the hook "can't change the rate", so this write may not take. That is
  exactly what the goggles run would show: if the rate stays 2x after `set_bw_code(4)`, the rate is
  latched deeper (H3) and the fix must move to the dump-engine DMA control.

## The reader direction (overlaps #18)

Whatever sets the rate, the 2x ring is a ZOH, so a reader that keeps one of each pair loses no
information and only has to *keep up*. The constant-2x reader reaches 43.45 % with 389 gaps/s; the
number to beat is those gaps.

- A 2x record costs ≈1.46× the CPU time against the 40.6 cycles/sample budget, so the plain per-sample
  path overruns. The lever is to decimate *before* the per-sample work: round 11's `AP_PH_FLAG_X2`
  already copies every other ring step, so the remaining cost is pointer tracking and record framing,
  not the FM demod of the dropped samples.
- The 389 gaps/s are the reader falling behind on the real pointer's bursts, which a smooth PC pointer
  does not have (X2 v1's lesson). The design to model is one that tracks the write pointer at the
  armdiag 1 ms granularity — the rate the tracker already classifies cleanly (BAD x1 349 / x2 211 /
  stall 32) — and skips a record whenever the pointer stalls, rather than holding a constant 2x pace.
- This is the #18 overlap: decimating the 2x dump to a clean 15.36 MS/s stream at the reader, within
  budget, is the same work as #18's decimate-by-2.

## What I could not check

- Which of the 17 candidate words is the rate key (the register dump is not public); the kill tests
  above pin it down.
- Whether the bandwidth-word write takes after bring-up (needs the goggles run).
- The exact pointer-burst statistics in the *pure* 2x state (only the mixed-state classes are
  published).

## Model and method

Reasoned from the published numbers and the public hook source; no device was touched. Worked with
Qwen 4 (local) on a Herdr PC.
