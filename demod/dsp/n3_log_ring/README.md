# `demod/dsp/n3_log_ring` — log lines handed from a real-time thread to the background one

This directory carries one vendored kernel from the N3 analog ecosystem, the next in the
`s2_dcf` (#229) / `n3_agc_step` (#231) / `n3_path_align` (#232) / `n3_gain_map` (#233) /
`s2_rate` (#234) / `dvr_mjpeg` (#235) / `n3_freeze` (#236) / `n3_rt_budget` (#237) /
`n3_scan_slot` (#238) series: the same upstream, the same pin, the same vendoring rules. It is
the last kernel of the series with a host test.

## What is vendored

`n3_log_ring.h` and `test_n3_log_ring.c` are carried **unmodified** from
[OpenN3Display](https://github.com/nitinbngowda/OpenN3Display), upstream path
`device/analog-sdr/sdr/`, pinned to commit
`2fa8927fb0a380cc01d7dbeba7575f1363d5bc63` (GPL-3.0-or-later, Copyright (c) 2026 nitinbngowda)
— the same pin as #229/#231/#232/#233/#234/#235/#236/#237/#238. Both files were verified
byte-identical to the pinned commit (`git hash-object` = the API blob sha `e0db03c9…` /
`1ba60ee4…`).

## What it is

It hands log lines from one real-time thread to the background thread. The log is a file on
`/data`; a write there can wait for the disk — [TamairNV/analog-n3](https://github.com/TamairNV/analog-n3)
measured up to 147 ms (commit `032e1bb`, cited in the header) — and the video or USB thread would
wait with it. Here the writer only copies the line and **never waits**: when the ring is full the
line is dropped and counted. One writer and one reader per ring. The ring is 16384 bytes (a power
of two; a `[perf]` line is under 600 bytes every 2 s). The writer is all-or-nothing per line, and
the byte counters wrap at 2^32.

## Why this repo carries it

It is the logging path for the N3 hook/daemon (#73, mapped in #230): the real-time video/USB
thread must not block on a `/data` disk write just to log a line. This ring lets the RT thread
hand the line to the background thread without waiting — dropped and counted when full — which is
the same `/data`-write-latency finding #236's `n3_freeze` blames picture writes on. It has no
direct counterpart in this repo, so the vendored host test is itself the validation, as in
#232/#233/#234/#235/#236/#237/#238.

**Integration is the follow-up, not this PR** (like the rest of the series): nothing is wired in.
When the N3 hook/daemon flow exists, the RT thread calls `n3_log_put` and the background thread
drains with `n3_log_peek` / `n3_log_take`.

## Prior art

Eco-scan 2026-12-19 (gh search repos — no new log-ring repos in the niche; the N3 analog
ecosystem is mapped in #230): the kernel is OpenN3Display's own code; it cites
[TamairNV/analog-n3](https://github.com/TamairNV/analog-n3) (GPL-3.0-or-later, pushed 2026-12-18)
commit `032e1bb` for the `/data`-write measurement (up to 147 ms). Nothing of theirs is copied
here. Licence: GPL-3.0-or-later → AGPL-3.0-or-later is a clean one-way combination under AGPLv3
§13; the vendored files are unmodified and keep their licence.

## The test

`test_n3_log_ring.c` (vendored) checks:

- a new ring is empty, and `n3_log_put` / `n3_log_peek` / `n3_log_take` move lines unchanged;
- a full ring is all-or-nothing and the writer never waits: a line longer than the ring is
  refused and counted (`drops`), a line that fits exactly is accepted, a line without room is
  refused and counted, the last free bytes are accepted, and the bytes after a full ring are
  correct;
- the byte counters wrap at 2^32 without corrupting the data;
- two threads — a pthread producer writes 200 000 lines while the main thread drains: every line
  that arrives is whole and in order (the id increases and the payload length matches the id), and
  `seen + drops == 200000` (the test prints `two threads: 199956 lines, 44 dropped`).

It prints `log ring: ALL PASS` and exits 0. The build artifacts (`*.exe`, `*.pdb`) are not
committed.

## Build and run (zig cc, from the repo root)

```
python -m ziglang cc -O2 -I demod/dsp/n3_log_ring -o build_test_n3_log_ring.exe demod/dsp/n3_log_ring/test_n3_log_ring.c -lpthread
build_test_n3_log_ring.exe
```

The test uses `pthread_create` / `pthread_join`; on this Windows host zig cc links winpthreads
with `-lpthread` (verified: the test builds and passes). The build artifacts (`*.exe`, `*.pdb`)
are not committed.

**Licence combination:** this repository is AGPL-3.0-or-later. Vendoring GPL-3.0-or-later code
into it is a clean one-way combination (the combined work stays AGPL-3.0-or-later); the
vendored files keep their GPL-3.0-or-later licence and are not modified. See `THIRD_PARTY.md`.