# Prior art: raven QuadFusion vs the weighted MRC this repo ships

Issue [#225](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/225) asked what
[raven-analog/raven](https://github.com/raven-analog/raven)'s **QuadFusion** is, next to the
four-antenna combining this repo already ships. This directory answers it with code, not prose:
it runs **both real combiners** over the same synthetic four-antenna I/Q and measures how alike
they are.

## Verdict

**QuadFusion is not a new technique. It is the same reference-antenna weighted maximal-ratio
combiner (weighted MRC) that this repo already ships**, extended to four antennas and run on the
radio's idle CP core. The lineage is stated by raven's own source: `quad.h` credits *upstream
tinkglass* for the `IQ8X4` input format (`IQP_FMT_IQ8X4`, fw 1600), for the 0.47 LSB bias
(`QUAD8_BIAS_Q8`, from tinkglass `mods/analog view/view.c`) and for the stride-4 averaging
(`pk_span8x4_4`). tinkglass is the project whose `cp_mrc4` / `mrc4` this repo already carries
(see [`../tinkglass-cp-mrc-vs-ours-2026-12-16.md`](../tinkglass-cp-mrc-vs-ours-2026-12-16.md),
issue #189). raven's contribution is an integer Q13 implementation of that family on the Sparrow2
CP core, plus dead-chain handling for stock N3 — not new mathematics.

The host comparison below confirms it numerically: on identical input the two combiners' combined
streams correlate at **0.999+**, i.e. they are the same signal up to a complex gain.

## The two combiners

Both take the radio's `IQ8X4` dump — four chains of signed 8-bit I/Q, one 8-byte record per sample
instant, chain *a*'s I in byte `2a` and its Q in byte `2a+1` (`iq_pack.h` `IQP_FMT_IQ8X4`) — and
reduce them to one stream by a per-antenna complex weight referenced to the strongest antenna:

| | raven QuadFusion (this directory) | ours (`release/v0.4/.../view/mrc4.c`) |
|---|---|---|
| weight estimate | `quad8_weights`: moment-based envelope (`2*m2^2 - m4`), reference = best signal/noise, correlation of each chain with the reference, reliability scaling, phase kept consistent with the previous weights | `weights`: correlation of each chain with the strongest, `conj(c)/sqrt(p_r)` |
| weight representation | integer Q13 (`wI \| wQ<<16`), `sum|w| <= 8192` | int8, `sum|W| <= 254` |
| combine | `quad8_iq` (scalar reference of the CP kernel): `sum_a w_a * x_a`, `>> 6`, + 0.47 LSB bias | `mrc4_iq`: `sum_a W_a * x_a` |
| runs on | the Sparrow2 **CP** core (mailbox job, `rk_cp_pipe.h`) | host / NEON fallback (the AP hook streams phase) |
| dead chains | detected, given zero weight (`quad8_weights`) | weighted ~0 (correlation with noise) |

The difference is number representation and which core runs it — the algorithm is the same family.

## The comparison

`test_quadfusion_vs_mrc4.c` runs **both real implementations** (raven's vendored `quad.c` +
`quad8_ref.c`; our shipped `mrc4.c`) over three synthetic four-antenna `IQ8X4` scenes and measures
the complex correlation (scale- and phase-offset invariant) between:

1. each combiner's combined stream and the strongest chain's own I/Q — *does it lock the strongest
   antenna?*
2. the two combiners' combined streams — *are they the same technique?*

Scenes: one strong chain with three weaker ones; a dead chain (exact zero, as stock N3 leaves two
of the four) with a different strongest chain; four near-equal chains.

Measured on the host (zig cc 0.17.1, x64), 2026-12-19:

```
== strongest chain 0, three weaker chains
    raven QuadFusion locks the strongest chain   0.9982   ok
    our mrc4 locks the strongest chain           1.0000   ok
    the two combiners agree with each other      0.9987   ok
== chain 0 dead, strongest chain 2
    raven QuadFusion locks the strongest chain   0.9983   ok
    our mrc4 locks the strongest chain           1.0000   ok
    the two combiners agree with each other      0.9988   ok
== four near-equal chains
    raven QuadFusion locks the strongest chain   0.9984   ok
    our mrc4 locks the strongest chain           0.9986   ok
    the two combiners agree with each other      1.0000   ok
PASS
```

Both combiners lock the strongest chain in every scene (including the dead-chain and the
strongest-is-chain-2 cases), and they agree with each other at 0.999+. That is the evidence for the
verdict: **QuadFusion and our shipped combiner are the same weighted-MRC technique.** There is no
new capability here to port — the one thing raven does that we do not is run it on the CP core as an
integer kernel, which our AP-hook streaming path does not need (see the tinkglass comparison above).

## Build and run (host, no goggles)

Needs a C compiler; `python -m ziglang cc` is this repo's host compiler (the same one
`tests/test_synth_iq.py` falls back to). From the repository root:

```
python -m ziglang cc -O2 \
  -I docs/latency/prior-art/raven \
  -I release/v0.4/source/tinkerglass-analog/view \
  docs/latency/prior-art/raven/test_quadfusion_vs_mrc4.c \
  docs/latency/prior-art/raven/quad.c \
  docs/latency/prior-art/raven/quad8_ref.c \
  docs/latency/prior-art/raven/quad_angle.c \
  release/v0.4/source/tinkerglass-analog/view/mrc4.c \
  -o test_quadfusion_vs_mrc4
./test_quadfusion_vs_mrc4
```

It prints the correlations and a `PASS`/`FAIL` verdict; the exit code is non-zero on `FAIL`.

## What is vendored here, and under which licence

Byte-for-byte from **raven-analog/raven @ `e411663bcc9d41129eede4f6e5df1ef04aa383ee`**
(AGPL-3.0-or-later per its README/NOTICE; the repository carries no per-file SPDX header and no
LICENSE file — see issue #225):

- `quad.c`, `quad.h` — `s2/demods/fm_quad/` (the QuadFusion weight estimation and ring)
- `quad8_ref.c` — `host/tests/data/` (the scalar host reference of the CP combine/phase kernels)
- `gen_angle.py` — `s2/demods/fm_quad/` (generates the FM phase LUT)

`quad_angle.c` is **generated** from that `gen_angle.py` (`python gen_angle.py > quad_angle.c`);
this combined-I/Q comparison does not read the table, but the symbol must resolve for the vendored
`quad8_ref.c` to link.

raven is AGPL-3.0-or-later, the same licence as this repository, so vendoring the pinned snapshot is
compatible; it is recorded in [`THIRD_PARTY.md`](../../../THIRD_PARTY.md). The vendored files are
left unmodified so they stay recognisable as upstream; the comparison harness
(`test_quadfusion_vs_mrc4.c`) is ours (AGPL-3.0-or-later).