# `demod/dsp/path_align` — the N3 dual-antenna ring-format aligner

This directory carries one vendored kernel from the N3 analog ecosystem, the next in the
`s2_dcf` (#229) / `n3_agc_step` (#231) series: the same upstream, the same pin, the same
vendoring rules. Unlike those two it has no counterpart in this repo to compare against —
the kernel's own host test is the validation, and the relevance below is the argument for
carrying it.

## What is vendored

`n3_path_align.h` and `test_n3_path_align.c` are carried **unmodified** from
[OpenN3Display](https://github.com/nitinbngowda/OpenN3Display), upstream path
`device/analog-sdr/sdr/`, pinned to commit
`2fa8927fb0a380cc01d7dbeba7575f1363d5bc63` (GPL-3.0-or-later, Copyright (c) 2026 nitinbngowda)
— the same pin as #229 and #231. Both files were verified byte-identical to the pinned commit
(`git hash-object` = the API blob sha `2b2f0aed…` / `f8bfce41…`). The header is OpenN3Display's
own code; it points at its `docs/REFERENCES.md` for the sources of the idea and the addresses.

## The problem it solves (DJI Goggles N3, fw 01.00.0900)

The radio measures each antenna's delay at start-up and stores it as a whole number of samples
(the "path mode", 2 or 3) plus a 4-tap filter for the rest. When ANT2 and ANT3 end up with
*different* modes, the N3 dump engine writes **16 bytes a sample** — and a combiner tuned for
the 8-byte layout (what this repo's dual-antenna path reads: `antsel` in `demod/dsp/`, and the
`pair.c` / `mrc4` ports from the #193/#204 line of work, all built around the 4×int16 dump of
`demod/data/raw-2026-12-11/`) is too slow for it, or reads the wrong layout outright.

The kernel's fix is exact, not approximate: a delay of 3 with taps `(a b c d)` **is** a delay
of 2 with taps `(0 a b c d)`, so the mode-3 antenna can be moved to mode 2 and both antennas
share one ring format. There is no fifth tap — `d` joins `c` — so the move is only accepted
when `d` is small (`d * 32 <= sum(taps)`), and the test proves the moved filter keeps the same
delay and level: under 0.1 dB and 1 degree of phase across the whole 10 MHz channel.

The kernel is RAM-only and careful about ownership: it is armed only after the 16-byte format
was actually seen (`path_align_arm`), applied right before a channel switch (the radio reads
the table then, `path_align_apply`), and put back before DJI gets the radio
(`path_align_restore`) — and a part the radio has re-measured since is left as it is. Every
refusal is reported (`PA_SAME`, `PA_BAD_ENTRY`, `PA_BAD_COPY`, `PA_BAD_TAPS`, `PA_NO_WRITE`),
and a write that did not stick is undone.

## Why this repo carries it

It is the enabler for the N3 dual-antenna story (#73, mapped in #230): with the ring format
aligned, the N3 dump stays 8 bytes a sample and this repo's combiner path can run on N3 at
full speed. OpenN3Display runs it in their N3 stack; vendoring it here keeps the kernel, its
test and the attribution in one place for when the N3 hook/daemon path is wired up.

**Integration is the follow-up, not this PR** (like #229/#231): arm it after the 16-byte
format is seen, apply it before a channel switch, restore it before DJI gets the radio — in
the N3 hook/daemon flow, once there is one.

## The test

`test_n3_path_align.c` (vendored) replaces the radio's calibration memory with an array and
checks: a one-antenna session is never touched; equal modes are a no-op (`PA_SAME`); only the
odd antenna is moved, its taps become `(0 a b c+d)`, the frequency response is preserved under
0.1 dB / 1° over the channel, a second tune changes nothing more, and `path_align_restore`
puts everything back; busy/uncalibrated/unknown-mode entries and bad tap sets are refused with
the matching report code and zero writes; a stuck write is undone (`PA_NO_WRITE`); and a
newer calibration the radio measured in between is never overwritten.

**Licence combination:** this repository is AGPL-3.0-or-later. Vendoring GPL-3.0-or-later code
into it is a clean one-way combination (the combined work stays AGPL-3.0-or-later); the
vendored files keep their GPL-3.0-or-later licence and are not modified. See `THIRD_PARTY.md`.

## Build and run (zig cc, from the repo root)

```
python -m ziglang cc -O2 -I demod/dsp/path_align -o build_test_n3_path_align.exe demod/dsp/path_align/test_n3_path_align.c -lm
build_test_n3_path_align.exe
```

It prints `path align: all tests passed` and exits 0. The build artifacts (`*.exe`, `*.pdb`)
are not committed.