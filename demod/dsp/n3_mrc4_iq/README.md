# n3_mrc4_iq — coherent 4-antenna MRC I/Q combiner + IQ demod (OpenN3Display dev HEAD `9f0dbc8d`)

Vendor port of the OpenN3Display N3 I/Q pipeline for the analog low-latency work: a
fixed-point coherent **4-antenna Maximal-Ratio Combining (MRC)** kernel that takes four
antenna chains of 8-bit complex baseband (IQ8X4 ring slots) and emits one combined int8
I/Q stream, plus its companion **IQ demod** (6 MHz IF low-pass FIR + FM discriminator +
envelope click blanker) that turns the combined I/Q into FM video baseband.

Both kernels were introduced in OpenN3Display **v0.6.3** and are pinned here to OpenN3Display **dev HEAD** (commit
`9f0dbc8d40cf2d6b014cec1abb5e5cdb2772b167`, 2026-12-22, GPL-3.0-or-later), ported under AGPL-3.0 section 13 (GPL-3.0 code combines with ours; the
SPDX headers are kept). Repinned from v0.6.3 (`9d6d3bab`) to dev HEAD so the prior-art matches current upstream: dev HEAD compacted the IQ8X4 ring slot to 8 B/sample (one path mode across all four chains; v0.6.3 used 16 B) and folded in the step-5 fast path that was on the `feat/analog-latency-cpu-opt` branch — the combiner output is byte-identical (host digest `bf25f7a9`, re-verified). See [`THIRD_PARTY.md`](../../../THIRD_PARTY.md).

## Why this port — the v0.6.3 finding

The headline v0.6.3 improvement is an **unbiased 4-antenna MRC reference weight**
(`n3_mrc4_iq.h`): the reference chain's weight comes from the strongest *non-reference*
chain's cross-correlation magnitude (`max_other`), not from the reference's own
noise-biased self-dot product `E|z_ref|^2 = |h_r|^2 + sigma^2`. Cross-correlating two
antennas cancels uncorrelated noise, so at weak SNR the reference is no longer
over-weighted — upstream measures **+1.25 to +4.0 dB** cleaner weak-signal MRC. The host
test below reproduces a weak-signal benchmark at **+4.54 dB** (coherent 4-ant MRC vs
differential 4-ant MRC, noise_sd=15, >= 10x fewer clicks).

This is the same weighted-MRC family the shipped bundle already carries (the floating
point `view/mrc4.c` from tinkerglass); `n3_mrc4_iq.h` is the fixed-point I/Q-domain kernel
for the Sparrow2 CP hook, and it is the piece the N3 low-latency pipeline needs.

## Files

| file | what |
|---|---|
| `n3_mrc4_iq.h` | the kernel: fixed-point coherent 4-antenna MRC (weight update + 15M/30M combine), `-nostdlib`-clean, includes only `<stdint.h>` |
| `n3_iq_demod.h` | companion: A55 complex-baseband 6 MHz IF LPF FIR + FM discriminator + click blanker; NEON path on aarch64, scalar path elsewhere |
| `test_n3_iq_pipeline.c` | host unit test + SNR benchmark (7 checks) — runs on x64 with no goggles |
| `test_neon_emul.h` | host-only plain-C model of the AArch64 NEON intrinsics `n3_iq_demod.h` uses (pinned to dev HEAD `9f0dbc8d`): lets the NEON path be built and compared on x86; never included by device code |

## Run the host test (no goggles)

Plain C11 + `<math.h>`; on x64 it builds the scalar path of both kernels:

```
python -m ziglang cc -O2 -I demod/dsp/n3_mrc4_iq -o test_n3_iq_pipeline demod/dsp/n3_mrc4_iq/test_n3_iq_pipeline.c -lm
./test_n3_iq_pipeline   # prints the benchmark, ends with ALL PASS
```

On aarch64 (the Sparrow2 CP / the goggles) the NEON path is selected by `__aarch64__`
(`n3_iq_demod.h`). The same test can be built a second time on x86 with the NEON path
emulated in plain C (`test_neon_emul.h`, pinned to dev HEAD `9f0dbc8d`) and must produce the same digest — this is what OpenN3Display's
`tests/test_iq_mrc.py` checks on its side:

```
python -m ziglang cc -O2 -DN3_IQ_NEON -include demod/dsp/n3_mrc4_iq/test_neon_emul.h -I demod/dsp/n3_mrc4_iq -o test_n3_iq_pipeline_neon demod/dsp/n3_mrc4_iq/test_n3_iq_pipeline.c -lm
./test_n3_iq_pipeline_neon   # ends with ALL PASS, same digest bf25f7a9 as the scalar build
```

## What the test checks

1. Coherent phase alignment across four arbitrary phases + a large RX1 DC offset (15M steady tone, mean_err < 2.0).
2. Exact continuity across arbitrary chunk splits (FIR + discriminator state).
3. 30.72 -> 15.36 MSPS pair-averaged steady tone (mean_err < 2.0).
4. Weak-signal FM threshold: coherent 4-ant MRC + LPF + click blank vs differential 4-ant MRC -> **> 4.0 dB** gain and >= 10x fewer clicks (measured +4.54 dB here).
5. Output digest over every `n3_iq_demod_block` path (LPF/click on-off, odd splits, weak and full-scale random I/Q).
5b. Step-5 LUT-hold kernel (`n3_iq_lut_hold`) against the serial per-sample reference: 0 mismatches over dependency-free (fast) and blanked tiles, every length 0..256.
6. MRC weight-phase stability over 400 updates of a weak near-equal-power 4-chain signal (< 3 deg step, 0 reference switches) and tracking a 90 deg turn of one chain (< 10 deg error).

## Scope

- Vendor port of OpenN3Display pinned to dev HEAD `9f0dbc8d` (2026-12-22); the kernels were introduced at v0.6.3 (`9d6d3bab`) and the dependency-free step-5 fast path `n3_iq_lut_hold` (first seen on `feat/analog-latency-cpu-opt@83bb3714`, 2026-12-22 eco-scan find) is now in dev HEAD: byte-identical output (host digest `bf25f7a9` unchanged, re-verified here), no behavioural edits by us. Prior art: [`docs/prior-art/n3-iq-lut-hold-2026-12-22.md`](../../../docs/prior-art/n3-iq-lut-hold-2026-12-22.md).
- Nothing here is wired into the live pipeline yet — it lands in `demod/dsp/` ahead of
  the N3 bring-up that consumes it, the same state as the other vendored kernels.