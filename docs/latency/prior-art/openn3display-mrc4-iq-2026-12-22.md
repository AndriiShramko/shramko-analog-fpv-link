# Prior art — OpenN3Display v0.6.3 coherent 4-antenna MRC I/Q (eco-scan 2026-12-22)

Eco-scan pass **2026-12-22** (§10 — due; the last pass was 20.12). Best portable finding:
OpenN3Display **v0.6.3** (published 21.12.2026) — ported unchanged to `demod/dsp/n3_mrc4_iq/`
(branch `task/n3-mrc4-iq`, this PR).

## Queries and sources run (2026-12-22)

- **§10.1 the tinkerglass mod platform** (`github.com/tinkerglass-org/tinkerglass` and the org's analog
  repos): `gh api orgs/<org>/repos?per_page=100 --paginate` -> analog repos;
  `gh api repos/<org>/<analog-repo>/releases/latest`; `gh pr list --repo <org>/tinkerglass --state all
  --limit 30` (open **and** merged) + a fork scan. Result: the bundled analog module's latest release
  is still **v0.8.1** (already re-vendored in PR #246 — no re-vendor needed), and **0** of the last
  30 PRs are analog/decoder/demod-related.
- **§10.7 r/hackg3**: `https://www.reddit.com/r/hackg3/new.json` + the safereddit mirror + PullPush —
  all unreachable today (404 / 403 / empty) -> covered by the §10.7 fallback
  `gh search repos "dji goggles" --sort=updated`; the only new thing since 20.12 is OpenN3Display v0.6.3.
- **OpenN3Display** (`github.com/nitinbngowda/OpenN3Display`): releases -> **v0.6.3**
  (21.12.2026, commit `9d6d3bab559fba1118f607877ee56fcafb686256`).
- **§11.3 per model**: N3 — OpenN3Display v0.6.3 (ported here) + E420Z (reference only);
  Goggles 2 — paused (no hardware on this bench); Integra — #74 recon (PR #271).

## The finding — unbiased 4-antenna MRC reference weight

The v0.6.3 headline analog improvement: in the coherent 4-antenna MRC the reference chain's weight
comes from the strongest *non-reference* chain's cross-correlation magnitude (`max_other`), not from
the reference's own noise-biased self-dot product `E|z_ref|^2 = |h_r|^2 + sigma^2`. Cross-correlating
two antennas cancels uncorrelated noise, so at weak SNR the reference is no longer over-weighted —
upstream measures **+1.25 to +4.0 dB** cleaner weak-signal MRC.

## Prior-art comparison

| Source | What it is | License | Status here |
|---|---|---|---|
| tinkerglass `view/mrc4.c` | floating-point weighted 4-antenna MRC | AGPL-3.0 | already bundled (release/v0.4) |
| OpenN3Display v0.6.3 `n3_mrc4_iq.h` + `n3_iq_demod.h` | **fixed-point** coherent 4-antenna MRC I/Q combiner + IQ demod (6 MHz IF LPF + FM discriminator + click blanker; NEON on aarch64) | GPL-3.0-or-later | **ported in this PR**, pinned to `9d6d3bab` |

Same weighted-MRC family; `n3_mrc4_iq.h` is the fixed-point I/Q-domain piece for the N3 / Sparrow2 CP
hook that the floating-point bundled kernel does not cover.

## What is ours

No behavioural edits — a vendor port unchanged (SPDX headers kept) + the `THIRD_PARTY.md` pin + this
note + running the host test. Combined under AGPL-3.0 section 13 (GPL-3.0 code with ours).

## Authors to invite

- **nitinbngowda** (OpenN3Display) — author of the v0.6.3 MRC I/Q kernel.

## Tests run (no goggles)

- Host test `demod/dsp/n3_mrc4_iq/test_n3_iq_pipeline.c` (zig cc, x64 scalar path): **ALL PASS** —
  6 checks, weak-signal SNR benchmark **+4.54 dB** (>= 10x fewer clicks than differential MRC),
  MRC weight-phase stability (< 3 deg/update, 0 reference switches).
- `python -X utf8 -I security/scan_contribution.py --all` = **0 BLOCK**.

## Update 2026-12-23 — repinned to dev HEAD

During the PR maintainer sweep the vendored kernels were repinned from v0.6.3 (`9d6d3bab`) to
OpenN3Display dev HEAD `9f0dbc8d40cf2d6b014cec1abb5e5cdb2772b167` (2026-12-22) so the prior-art
matches current upstream. dev HEAD compacted the IQ8X4 ring slot to 8 B/sample (v0.6.3 used 16 B)
and folded in the step-5 fast path. The combiner output is byte-identical — the host test was re-run
(**ALL PASS**, digest `bf25f7a9` unchanged).