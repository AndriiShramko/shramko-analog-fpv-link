# Prior art — `n3_iq_lut_hold`: the dependency-free step-5 LUT fast path (2026-12-22 eco-scan find)

The single most valuable NEW find of the **2026-12-22** eco-scan (goal 969288d5; the last clean pass
was 20.12, and the OpenN3Display v0.6.3 MRC I/Q port of the same day is PR #273, already in the
comparison set). Landed here as an extension of the vendored `demod/dsp/n3_mrc4_iq/` on branch
`task/n3-mrc4-iq` (PR #273), because the fast path lives inside the very file that PR vendored.

## The find

`n3_iq_lut_hold` — OpenN3Display commit `83bb3714` on branch `feat/analog-latency-cpu-opt`
(2026-12-22, **1 commit ahead of `main`/v0.6.3 `9d6d3bab`; not yet merged upstream**). It replaces the
serial step-5 "LUT + blank hold" loop inside `n3_iq_demod_block` with a tile-level kernel: step 4 now
OR-s together the tile's blank bits (`any_blank`), and a tile with **no** blanked sample (click blanker
off, or a clean locked carrier — the common case on a steady FPV link) takes a plain 4-wide table
lookup with no carried dependency, which the N3's in-order A55 can overlap. A tile that does contain a
blank takes exactly the serial hold path as before. The output is **byte-identical** to the v0.6.3
serial loop (the host digest is unchanged — see Tests).

## Why it matters

The serial blank-hold was the only carried dependency in the decode tile. Removing it on clean tiles
shortens the decode critical path on the N3's in-order A55 — a direct step for the analog low-latency
work (Andrei's priority: analog FPV on the N3 + Goggles 2). It changes no pixel and no behaviour: a
pure speedup of the vendored IQ demod.

## Prior-art comparison

| Source | What it is | Status here |
|---|---|---|
| OpenN3Display v0.6.3 `n3_iq_demod.h` (`9d6d3bab`) | serial step-5 LUT + blank hold | already vendored (PR #273) |
| OpenN3Display `83bb3714` `n3_iq_lut_hold` | dependency-free step-5 fast path, byte-identical output | **landed in this PR** (post-v0.6.3) |

The same `n3_iq_demod.h` kernel; `83bb3714` only adds the fast path and the `any_blank` accumulation in
step 4. `n3_mrc4_iq.h` (the MRC combiner) is untouched and stays pinned to v0.6.3.

## What is ours

No behavioural edits. The vendored `n3_iq_demod.h` and the host test are moved to OpenN3Display
`83bb3714` (SPDX headers kept); `n3_mrc4_iq.h` stays at v0.6.3 `9d6d3bab`. Combined under AGPL-3.0
section 13 (GPL-3.0-or-later code with ours). The `THIRD_PARTY.md` pin is updated accordingly.

## Tests run (no goggles)

- Host test `demod/dsp/n3_mrc4_iq/test_n3_iq_pipeline.c` (zig cc, x64 scalar path): **ALL PASS**,
  including the new check **5b** — `n3_iq_lut_hold` against the serial per-sample reference:
  **0 mismatches over 576 dependency-free (fast) and 1424 blanked tiles**, every length 0..256.
- Digest invariance: the v0.6.3 baseline build and the `83bb3714` build both print `digest=bf25f7a9`,
  proving the fast path is byte-identical to the serial loop it replaces.

## Upstream status / re-sync note

`83bb3714` sits on the unmerged upstream feature branch `feat/analog-latency-cpu-opt`. If it changes
before it lands in OpenN3Display `main`, re-sync the vendored `n3_iq_demod.h` + host test to the merged
commit and re-run the host test (the digest must stay `bf25f7a9`).

## Authors to invite

- **nitinbngowda** (OpenN3Display) — author of the step-5 fast path.

## Update 2026-12-23 — fast path now in dev HEAD

The follow-up noted above is done. The `feat/analog-latency-cpu-opt@83bb3714` step-5 fast path is now
in OpenN3Display dev HEAD `9f0dbc8d40cf2d6b014cec1abb5e5cdb2772b167` (2026-12-22). During the PR
maintainer sweep the vendored `n3_iq_demod.h`, `n3_mrc4_iq.h`, `test_neon_emul.h` and the host test
were repinned from v0.6.3 / `83bb3714` to dev HEAD; the host test was re-run and the digest stays
`bf25f7a9` (byte-identical).