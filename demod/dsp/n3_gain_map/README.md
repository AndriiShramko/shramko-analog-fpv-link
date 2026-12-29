# `demod/dsp/n3_gain_map` — the N3 receive gain map and the L1C template rewrite

This directory carries one vendored kernel from the N3 analog ecosystem, the next in the
`s2_dcf` (#229) / `n3_agc_step` (#231) / `n3_path_align` (#232) series: the same upstream, the
same vendoring rules. This kernel is refreshed past the series pin to v0.6.3 — see below. It is
the other half of the #231 pair — that kernel's gain
loop decides *which* index the signal level asks for; this one turns the index into the
register codes the N3's RF chips actually read, and makes a gain written once *stick* against
the L1C code that keeps replaying DJI's own templates.

## What is vendored

`n3_gain_map.h` and `test_n3_gain_map.c` are carried **unmodified** from
[OpenN3Display](https://github.com/nitinbngowda/OpenN3Display), upstream path
`device/analog-sdr/sdr/`, pinned to tag **`v0.6.3`**, commit
`9d6d3bab559fba1118f607877ee56fcafb686256` (GPL-3.0-or-later, Copyright (c) 2026 nitinbngowda).
The base port used the series pin `2fa8927fb0a380cc01d7dbeba7575f1363d5bc63`; this refresh moves
the kernel to v0.6.3, which replaces the displayed RSSI's 2 dB-per-index counting with the steps
measured on a quiet channel (`n3_gain_code_atten_tenths`, audit 2026-12-20 — index 0 used to show
25 dB too strong), adds the legacy-hook code table (`n3_gain_code_legacy`) and the sliced template
sweep (`n3_gain_tpl_sweep_n`, what `s2_bw5_v2.h` runs in 64-word pieces). Both files were verified
byte-identical to the v0.6.3 blobs (`git hash-object` = the API blob sha `4082034f…` /
`cb9c2bf6…`).

## The problem it solves (DJI Goggles N3, fw 01.00.0900)

The N3's receive gain lives in r25 (ANT2) and r2d (ANT3) on page 0 of each RF chip; DJI's table
writes a code as `coarse << 5 | fine`. Measured on the goggles at 5.8 GHz, only the *fine* part
changes the level — 2 to 3 dB per code (0x14, 0x34 and 0x54 are the same gain) — and the shipped
steps jump from 0x08 to 0x0e, 15 to 17 dB at one step. The kernel's table moves two codes at a
time (4 to 6 dB), one code at a time at the top, and leaves indices 0, 12 and 13 unchanged, so
the index keeps its meaning for the gain loop, the menu and the config file while the display
keeps counting 2 dB per step.

The gain travels in a2 of `CMD_IQ_FIELD_FM`, with every request: `N3_GAIN_MARK` in the high
half, the code and its complement in the low half, so a stray word — or an older hook reading
a2 as a bandwidth — can never pass for a gain.

The hard part is delivery. The L1C code replays prepared register sequences that carry DJI's
gain (0x26/0x47), and prepares new ones all the time, so a gain written once does not last.
[analog-n3](https://github.com/TamairNV/analog-n3) (GPL-3.0-or-later, TamairNV) found this on
the same firmware and rewrites the templates a slice per epoch; its measurement notes are in
[`findings/sdr/n3-gain-and-floor.md`](https://github.com/TamairNV/analog-n3/blob/n3-port/findings/sdr/n3-gain-and-floor.md)
(2026-12-12): the noise floor is fixed whatever the front-end setting, the CH1 r25/r2d fine
field is a real gain *after* the noise-setting stage, and the coarse/fine structure comes from
`fw/rf_nvram.bin`. The kernel here is OpenN3Display's own version of that idea: it remembers
what it changed (`n3_gain_tpl_t`), so a step reaches the known templates at once
(`n3_gain_tpl_known`) and digital mode gets DJI's values back (`n3_gain_tpl_restore`), and a
slice per epoch (`n3_gain_tpl_sweep`, 512 words — analog-n3 saw holes when it swept the whole
region at once) picks up the templates L1C has prepared since. Memory L1C has used for
something else is left alone.

## Why this repo carries it

It completes the N3 gain path (#73, mapped in #230): `n3_agc_step` (#231) is the loop that
decides the index from the signal level; `n3_gain_map` is what makes that index real on the
radio — the register codes, the request word and the template rewrite that survives L1C. This
repo's existing gain counterpart is [`release/v0.2/rx_gain.py`](../../../release/v0.2/rx_gain.py),
which re-implements AnalG3N's receiver gain for the **Goggles 3** RF chips; that table does not
transfer to the N3 (analog-n3 measured it: the G3 `g_g3_gain_r25` "~44 dB span" table does not
apply, and the N3's CH1 gain register sits after the noise-setting stage), so there is no
numerical comparison harness here — the vendored host test is the validation, as in #232.

**Integration is the follow-up, not this PR** (like #229/#231/#232): nothing is wired in. When
the N3 hook/daemon path exists, the loop's index goes out in a2 of `CMD_IQ_FIELD_FM` and this
kernel turns it into r25/r2d writes plus the template sweep.

## The test

`test_n3_gain_map.c` (vendored) checks five things:

- **the steps** — the corrected table against the shipped one: every step moves 1 or 2 codes,
  no step uses bits that do nothing, the displayed attenuation is monotonic (in-band and legacy),
  indices 0/12/13 keep the shipped range, and the premise holds (the shipped table's worst jump
  is 6 codes, 0x08 → 0x0e);
- **the displayed RSSI** (v0.6.3, audit 2026-12-20) — the attenuation follows the steps measured
  on a quiet channel in ANALOG_RESEARCH 34.7, not 2 dB per index: every index within 0.5 dB of
  the measured sum, index 0 shows 49 dB (it used to be shown 25 dB too strong), and the legacy
  hook codes agree with the measured ones for the same code;
- **the request word** — pack/unpack round trip for all 14 indices, exactly 14 of 65536
  payloads accepted, legacy words (0, 4, 5) and a million random words refused, the USB form
  of `CMD_SET_RX_GAIN` well formed;
- **the template sweep** — on a copy of the L1C memory layout (14328 words): a slice sweep
  finds all four prepared templates with exactly 8 words changed, a gain step reaches all known
  ones at once, a template L1C has rebuilt over is skipped, `n3_gain_tpl_restore` puts DJI's
  values back everywhere except where L1C has written since, and a list that overflows
  `N3_GAIN_TPL_MAX` leaves the rest alone, and eight 64-word `n3_gain_tpl_sweep_n` pieces (what
  `s2_bw5_v2.h` runs) do exactly what one 512-word slice does, across the region wrap too;
- **the delivery delay** — `test_agc_delay` replays a near VTX through `n3_agc_step` (#231)
  with the in-band a2 delivery: because a gain step reaches the radio with the request *after*
  the queued one, two levels still belong to the old gain, so the in-band path needs one extra
  stale epoch (`n3_agc_inband`) — with it the in-band settle lands exactly on the USB-path
  settle, without it it overshoots.

**Dependency:** `test_n3_gain_map.c` includes `n3_agc_step.h` — the kernel vendored by #231
(same pin, same upstream directory). Merge #231 first, or both together; until then the test
builds against a checkout of #231 (see below).

## Build and run (zig cc, from the repo root)

After #231 is merged (its `demod/dsp/n3_agc/` in the tree):

```
python -m ziglang cc -O2 -I demod/dsp/n3_gain_map -I demod/dsp/n3_agc -o build_test_n3_gain_map.exe demod/dsp/n3_gain_map/test_n3_gain_map.c -lm
build_test_n3_gain_map.exe
```

It prints `test_n3_gain_map: OK` and exits 0. Before #231 is merged, point the second `-I` at
a checkout of the #231 branch (where `demod/dsp/n3_agc/n3_agc_step.h` lives). The build
artifacts (`*.exe`, `*.pdb`) are not committed.

**Licence combination:** this repository is AGPL-3.0-or-later. Vendoring GPL-3.0-or-later code
into it is a clean one-way combination (the combined work stays AGPL-3.0-or-later); the
vendored files keep their GPL-3.0-or-later licence and are not modified. See `THIRD_PARTY.md`.