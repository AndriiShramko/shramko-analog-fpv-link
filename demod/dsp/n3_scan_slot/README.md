# `demod/dsp/n3_scan_slot` — which of L1C's two scan slots a 20 MHz tune lands on

This directory carries one vendored kernel from the N3 analog ecosystem, the next in the
`s2_dcf` (#229) / `n3_agc_step` (#231) / `n3_path_align` (#232) / `n3_gain_map` (#233) /
`s2_rate` (#234) / `dvr_mjpeg` (#235) / `n3_freeze` (#236) / `n3_rt_budget` (#237) series: the
same upstream, the same pin, the same vendoring rules.

## What is vendored

`n3_scan_slot.h` and `test_n3_scan_slot.c` are carried **unmodified** from
[OpenN3Display](https://github.com/nitinbngowda/OpenN3Display), upstream path
`device/analog-sdr/sdr/`, pinned to commit
`2fa8927fb0a380cc01d7dbeba7575f1363d5bc63` (GPL-3.0-or-later, Copyright (c) 2026 nitinbngowda)
— the same pin as #229/#231/#232/#233/#234/#235/#236/#237. Both files were verified
byte-identical to the pinned commit (`git hash-object` = the API blob sha `597a8f0f…` /
`29abfb20…`).

## What it is

Which of L1C's two scan slots a 20 MHz tune must land on (N3 fw 01.00.0900). L1C alternates
between two slots until the slot hold stops it; each slot has its own channel (high half of
`0x71253324`, low half of `0x71253328`) and its own bandwidth code in `0x7125331c` (byte 0 =
number of slots (2), byte 1 = slot 0, byte 2 = slot 1). Stock is `0x00050402`, with slot 0 on
`0x0a00` and slot 1 on `0x0856`; the Goggles 3 table has the same two pairs spelled out.

The hook writes **byte 2 only**: byte 1 = 5 resets the radio in
[TamairNV/analog-n3](https://github.com/TamairNV/analog-n3). With both slots on the same channel
the hold then catches slot 0 (10 MHz, 15.36 MSPS) or slot 1 (20 MHz, 30.72 MSPS) by chance — 3
and 4 of 7 bench starts. So at 20 MHz slot 0 gets a neighbour channel for the time of the tune,
and "CUR_NF reached nf" can only mean slot 1. No value is written that the radio has not had
before. The kernel is derived from register values and bench captures, not from L1C code (live
check: OpenN3Display's AR section 34).

## Why this repo carries it

It is the N3 tune/scan logic (#73, mapped in #230): the hook's tune flow has to know which slot a
20 MHz tune lands on, and the slot hold is probabilistic unless slot 0 is parked on a neighbour
channel — this kernel makes "CUR_NF reached nf" deterministic for the N3 hook/daemon tune path.
It sits next to the N3 radio path this repo is building toward; when the N3 hook/daemon flow is
wired up, the tune uses `n3_slot0_nf` to park slot 0 and `n3_tune_wait_ms` to bound the wait. It
has no direct counterpart in this repo, so the vendored host test is itself the validation, as in
#232/#233/#234/#235/#236/#237.

**Integration is the follow-up, not this PR** (like the rest of the series): nothing is wired in.

## Prior art

Eco-scan 2026-12-19 (gh search repos — no new scan-slot repos in the niche; the N3 analog
ecosystem is mapped in #230): the kernel is OpenN3Display's own code; it cites
[TamairNV/analog-n3](https://github.com/TamairNV/analog-n3) (GPL-3.0-or-later, pushed 2026-12-18)
for the "byte 1 = 5 resets the radio" behaviour, and is derived from register values and bench
captures. Nothing of theirs is copied here. Licence: GPL-3.0-or-later → AGPL-3.0-or-later is a
clean one-way combination under AGPLv3 §13; the vendored files are unmodified and keep their
licence.

## The test

`test_n3_scan_slot.c` (vendored) models L1C's two scan slots — it moves to the other slot every
480 ms while the hold is released, and takes that slot's channel and bandwidth — and checks:

- the stock bandwidth word of N3 01.00.0900 (slot 0 = `0x0a00` at code 4, slot 1 = `0x0856` at
  code 5) and `n3_slots_differ`;
- at 10 MHz both slots carry nf, exactly as before (slot 0 unchanged across the whole band);
- at 20 MHz slot 0 is parked on a neighbour that is neither nf nor the channel L1C is on now,
  within the band and within ±2 of nf, for every nf and every current channel;
- the tune wait is 800 ms at equal bandwidths and at least two slot changes when detuned;
- 2 000 starts at a random phase, each with the daemon's hop (nf + 1, then nf): with the
  deterministic slot-0 parking the 20 MHz slot is reached **2000 of 2000** times, while the
  shipped both-slots-on-nf arrangement reaches it only about half the time (the test asserts the
  shipped rate stays between n/4 and 3n/4 — the "3 and 4 of 7" bench result, reproduced).

It prints `PASS` and exits 0. The build artifacts (`*.exe`, `*.pdb`) are not committed.

## Build and run (zig cc, from the repo root)

```
python -m ziglang cc -O2 -I demod/dsp/n3_scan_slot -o build_test_n3_scan_slot.exe demod/dsp/n3_scan_slot/test_n3_scan_slot.c -lm
build_test_n3_scan_slot.exe
```

**Licence combination:** this repository is AGPL-3.0-or-later. Vendoring GPL-3.0-or-later code
into it is a clean one-way combination (the combined work stays AGPL-3.0-or-later); the
vendored files keep their GPL-3.0-or-later licence and are not modified. See `THIRD_PARTY.md`.