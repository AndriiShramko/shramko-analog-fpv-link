# `demod/dsp/n3_freeze` — the visible-pause (freeze) counter and its blame

This directory carries one vendored kernel from the N3 analog ecosystem, the next in the
`s2_dcf` (#229) / `n3_agc_step` (#231) / `n3_path_align` (#232) / `n3_gain_map` (#233) /
`s2_rate` (#234) / `dvr_mjpeg` (#235) series: the same upstream, the same pin, the same
vendoring rules.

## What is vendored

`n3_freeze.h` and `test_n3_freeze.c` are carried **unmodified** from
[OpenN3Display](https://github.com/nitinbngowda/OpenN3Display), upstream path
`device/analog-sdr/sdr/`, pinned to commit
`2fa8927fb0a380cc01d7dbeba7575f1363d5bc63` (GPL-3.0-or-later, Copyright (c) 2026 nitinbngowda)
— the same pin as #229/#231/#232/#233/#234/#235. Both files were verified byte-identical to the
pinned commit (`git hash-object` = the API blob sha `07e18afe…` / `f6d9d7cc…`).

## What it is

It counts the **visible pauses of the picture** and names the part that was slow. A freeze is
more than 100 ms (six fields) between two finished pictures while the stream and the signal were
there. The decode worker notes its longest single wait, decode step and picture-file write in
between; the longest of them is the cause (`N3_FREEZE_FILE`, `N3_FREEZE_STREAM`,
`N3_FREEZE_DECODE`, or `N3_FREEZE_OTHER` when nothing it times was slow and the thread simply did
not run). The picture file is on the `/data` disk, so a write to it can wait for the disk —
[analog-n3](https://github.com/TamairNV/analog-n3) measured 290–520 ms, twice in 30 minutes
(commit `032e1bb`, cited in the header).

What is *not* a freeze: a lost signal, and restarts of the stream (retune, antenna check, radio
recovery) — those are counted apart (`n3_freeze_restart`), and only while a picture was up. Time
spent on static (no picture) does not count either.

## Why this repo carries it

It is the freeze diagnostic for the analog video path (#73, mapped in #230): a freeze is the most
complaint-worthy defect in FPV video, and this kernel is what tells a real freeze (and its cause —
the picture file, the stream, or the decode step) apart from a lost signal or a stream restart. It
sits next to the video path this repo already carries — `sdr_plane_out.c` writes the video frames
out and #235's `dvr_mjpeg` records them — so when the N3 hook/daemon flow is wired up, this is how
a pilot's "it stuttered" becomes a number and a blamed part. It has no direct counterpart in this
repo, so the vendored host test is itself the validation, as in #232/#233/#234/#235.

**Integration is the follow-up, not this PR** (like the rest of the series): nothing is wired in.
When the N3 hook/daemon path exists, the decode worker calls `n3_freeze_max` around its wait,
decode step and picture write, and `n3_freeze_shown` after every finished picture.

## Prior art

Eco-scan 2026-12-19 (gh search repos — no new freeze-diagnostic repos in the niche; the N3 analog
ecosystem is mapped in #230): the kernel is OpenN3Display's own code; it cites
[TamairNV/analog-n3](https://github.com/TamairNV/analog-n3) (GPL-3.0-or-later, pushed 2026-12-18)
commit `032e1bb` for the picture-file-write measurement. Nothing of theirs is copied here.
Licence: GPL-3.0-or-later → AGPL-3.0-or-later is a clean one-way combination under AGPLv3 §13; the
vendored files are unmodified and keep their licence.

## The test

`test_n3_freeze.c` (vendored) replays a stream of fields and checks which pauses count and what
they are blamed on:

- a normal field (short wait, decode, picture write) is never counted;
- a 400 ms pause with a blocked picture-file write is `N3_FREEZE_FILE`, counted, with `last_ms`
  and `longest_ms` tracked (the longest stays the longest across later, shorter freezes);
- a 250 ms stream stall is `N3_FREEZE_STREAM`, a 120 ms slow decode is `N3_FREEZE_DECODE`;
- a 60 ms pause — late but under six fields — is not visible as a freeze;
- a pause where nothing timed was slow and the lock held is `N3_FREEZE_OTHER` (the thread did not
  run);
- a lost signal is not our freeze (and the lost flag stays until the next picture);
- time on static (no picture) does not count, even a whole minute of it;
- a stream stall that then costs the lock is still a freeze;
- a stream restart (retune, antenna check, radio recovery) is counted apart, and only while a
  picture was up;
- a slow call recorded before a restart is not blamed for a later pause.

It prints `freeze: ALL PASS` and exits 0. The build artifacts (`*.exe`, `*.pdb`) are not
committed.

## Build and run (zig cc, from the repo root)

```
python -m ziglang cc -O2 -I demod/dsp/n3_freeze -o build_test_n3_freeze.exe demod/dsp/n3_freeze/test_n3_freeze.c -lm
build_test_n3_freeze.exe
```

**Licence combination:** this repository is AGPL-3.0-or-later. Vendoring GPL-3.0-or-later code
into it is a clean one-way combination (the combined work stays AGPL-3.0-or-later); the
vendored files keep their GPL-3.0-or-later licence and are not modified. See `THIRD_PARTY.md`.