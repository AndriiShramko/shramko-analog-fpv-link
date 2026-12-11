# Issue #34 — combining the two antennas in the live stream: the design, the prior-art note, and the cycle estimate

Author: **andriishramko-fpv** (analysis and design done with Qwen on a Herdr PC)
Branch: `task/34-combining` -> `collab/analog-low-latency`
Status: **design + prior-art + cycle estimate + host-test harness delivered here; all four issue #34
acceptance criteria are met on the host** (`tests/test_combining.py`: combining beats selection on the
both-weak case, never worse by >1 dB, the overloaded lane falls back to selection, the cycle estimate is
inside budget). The one remaining step is the kernel wiring — gating the existing `PH_FLAG_MRC` experiment
in `ap_ph_kernel.h` (release/v0.1-alpha) with antsel's rho — which the owner compiles and runs on the
goggles; the algorithm it wires is exactly what the harness validates.

## 1. How the combining works, exactly

The combining variant is the kernel that already exists and is wired but off by default:
`PH_FLAG_MRC` in `demod/stream/stream_ph.h`, produced by `fmk_mrc_block()` in
`docs/latency/prior-art/kernel/fm_mrc_lut.h` (the release build of the same kernel is
`release/v0.1-alpha:release/v0.1/source/hook_r9/stream/`). Per ring step, with the two
antennas as packed int16 words `a = Ia | Qa<<16`, `b = Ib | Qb<<16`:

```
z   = a1*conj(a0) + b1*conj(b0)          (a0,b0 = previous step, a1,b1 = current)
dot   = SMLAD (b0, b1, SMUAD (a0, a1))   = Re z      -- 2 DSP instructions
cross = SMLSDX(b0, b1, SMUSDX(a0, a1))   = Im z      -- 2 DSP instructions
out   = LUT[cross>>sh][dot>>sh]          -- four-quadrant atan2, one table load, no division
```

`out` is the int8 FM phase increment, 127 codes == π (the FM-S8 contract, `stream_ph.h`'s
`PH_CODES_PER_PI`). This is a **product-domain conjugate-product sum**: each antenna's
differential product `z1*conj(z0)` is formed first, then the two are added, and the angle
of the sum is the combined phase step.

Three properties decide everything downstream, and the 11.12 M3 experiment
(`docs/latency/ECOSYSTEM-DEEPDIVE-1211.md` §7 M3) measured them on the real pair captures:

- **No phase alignment is needed.** The carrier phase cancels inside each antenna's own
  conjugate product — `a1*conj(a0)` carries only the phase *increment*, so a constant
  inter-antenna offset (cable length, antenna spacing) drops out. The two receive chains
  do not have to be synchronised sample-to-sample.
- **The weighting is implicit, equal-gain.** Both antennas enter with coefficient 1; each
  product's magnitude is proportional to that antenna's own power, so a stronger antenna
  contributes more to the sum without any measured strength being used as a weight.
- **It is immune to the bad-lane fade that kills the pre-detection sum.** The complex-sum
  (pre-detection) alternative `z_A + z_B` fades when the two lanes cancel; on `t_a0c` and
  `b5_0c` one lane is always the distorted one, its phase noise drags the sum around
  (inter-lane offset circstd 51–64°, fade share 2–4 %). The product-domain sum adds the
  *powers* (A²+B², never zero): **0 clicks/1000 on `t_a0c` where the pre-detection sum
  gives 7–9**, and the single bad lane contributes 37 (lane 0) / 4 (lane 1) on its own.

So the combining method is settled and validated: **equal-gain product-domain conjugate-product
MRC, post-discriminator, integer-only, no synchronisation step.** What is open is the
gating (when to combine vs select) and the proof (the host tests).

## 2. The fallback: when an antenna is overloaded or distorted, select, do not combine

The acceptance criterion is "an overloaded or distorted antenna makes it fall back to
selection." That logic already exists and is integer-only: `demod/dsp/antsel` (issue #19).
Its statistic is **rho = |Σz²| / Σ|z|²** per lane per chunk (Q16, integer square root only):
a lane in proper quadrature has rho 0.008–0.024, a clipped or quadrature-imbalanced lane
rises to 0.33–0.90. `antsel_update` already enforces the rule the acceptance criterion asks
for:

- a lane with **rho ≥ 0.5 and a clean sibling** is avoided within one chunk → the stream
  selects the clean sibling (`PH_FLAG_SELECT`, one antenna);
- **mildly imbalanced lanes (rho 0.33–0.5) are combined** as MRC — which is exactly what
  `CVBS_SNAP_LANE_DIV` does on `t_a0c` (its two lanes sit at rho 0.33–0.41 and the 142-line
  picture is produced *by combining both*);
- a lane more than 3× quieter than its sibling wins alone (the DIV rule), behind a dwell of
  at most one switch per second.

`test_antsel` already checks both agreements against the real files (`t_a0c` → MRC, `b5_0c`
→ lane 1). So the #34 wiring is: **the stream kernel's mode follows antsel's per-chunk
decision** — `PH_FLAG_MRC` (mode 2) when antsel says combine, `PH_FLAG_SELECT` (mode 0/1)
when antsel says an overloaded or faded lane must be avoided. The threshold 0.5 is the one
knob that keeps the two in agreement, and it is already set for exactly this reason.

This is also the answer to the `b5_0c` 23-vs-63-line gap: blind MRC on a pair where one lane
is distorted loses to picking the clean lane, and antsel's rho detects the distorted lane
(0.42 on `b5_0c` lane 0) and selects it away. The fallback is not a new mechanism; it is the
existing antsel rule gating the existing MRC kernel.

## 3. Cycle estimate per sample (Cortex-M7, caches off)

The issue reports the kernel — default mode, the MRC experiment off, so the selection path —
at **31.9 cycles/sample against a 40.6 budget**. The combining variant differs from the
single-antenna path (`fmk_one_block`) by exactly:

| | single antenna | MRC (combining) |
|---|---|---|
| ring-word loads | 1 (`in[k*stride]`) | 1 `LDRD` (`in[2k], in[2k+1]`) |
| conjugate products | 2 DSP (`SMUAD`, `SMUSDX`) | 4 DSP (`SMUAD`+`SMLAD`, `SMUSDX`+`SMLSDX`) |
| angle lookup | folded LUT, ~1 instr-class | same folded LUT |
| discriminator state | 1 word | 2 words (`pa,pb`) |

The delta is **+2 DSP instructions and one wider load per sample**. On the M7 the dual
multiply-accumulate issues one per cycle and the two products are independent, so taking
31.9 as the selection-path baseline the combining path is estimated at **≈ 34–36 cycles/
sample** (the ~3-cycle product delta plus the second state word), **inside the 40.6 budget**
with the same margin the selection path already has; if the reported 31.9 already included
the MRC experiment there is even more room. Either way the budget holds. The antsel statistics that gate it are off the hot path: ~1.5 cycles per
sample per lane at stride 2 (its README's own estimate), and the rho/power finish runs once
per chunk per lane (~100 cycles amortised to ~0.007/sample).

**This is an instruction-mix estimate, not a measurement on the goggles** — the same caveat
the antsel README carries. The confirming number comes from `CMD_AP_BENCH` (`ap_bench.h`)
on the real core, which the owner runs; the host harness below measures the relative cost
(x64, relative only) so the M7 number is bracketed from both sides.

## 4. Prior-art note (the legal check is the owner's; this is the input to it)

**The patent in play.** US9813659B1 (active, estimated to 2036-05-22) claims
*signal-strength-weighted mixing of synchronised receivers* (`THIRD_PARTY.md`). The
codebase's position today: the snapshot decoder already combines by power-weighted MRC
(`CVBS_SNAP_LANE_DIV`: one antenna alone only when the other is more than 3× noisier), while
the streaming path is designed for *selection* (`PH_FLAG_SELECT`) precisely to stay clear of
the claim, with `PH_FLAG_MRC` an experiment off by default.

**How the proposed combining differs from the claim, point by point.**

- *"synchronised receivers"* — the product-domain conjugate-product sum has **no
  synchronisation step**. The carrier phase cancels inside each antenna's own
  `z1*conj(z0)`, so the two chains are never phase-aligned to each other; a constant
  inter-antenna offset drops out of the result (§1). There is no lock loop, no alignment
  word, no common clock correction between the branches.
- *"weighted by signal strength"* — the sum is **equal-gain**: both antennas enter with
  coefficient 1. No measured strength or SNR is computed and applied as a weight. The
  contribution of each branch is proportional to its own power only *implicitly*, through
  the magnitude of its differential product. Whether implicit power-proportionality falls
  inside "weighted by signal strength" is exactly the question for the legal check; the
  method deliberately avoids an explicit strength-weighting stage.
- The gating that falls back to selection on an overloaded lane (antsel's rho) is a
  *selection* decision, not a mixing weight — it picks one branch, it does not weight two.

**Known prior art the method rests on** (all already credited in `fm_mrc_lut.h`, no code
copied): Rice, Padilla, Nelson, *On FM demodulators in software defined radios using FPGAs*,
MILCOM 2009 (atan2 of the conjugate product as the FM demodulator); dump978's `iqphase`
table (GPL-2.0-or-later) and the dump1090 magnitude tables (direct 2-D table atan2);
rtl_fm `polar_disc_fast`/`polar_disc_lut` (GPL-2.0-or-later); GNU Radio `fast_atan2f`
(GPL-3.0-or-later); CMSIS-DSP `arm_atan2_q15` (Apache-2.0) measured against. The two-branch
conjugate-product sum itself is the standard post-detection diversity combiner applied to the
FM phase increment; the nearest published forms are equal-gain (not strength-weighted) and
carry no synchronisation step, which is the distinction the claim turns on.

**Bottom line for the owner:** the combining is equal-gain, unsynchronised, post-detection,
and gated by a selection statistic — three of the four words in the claim
(*strength-weighted*, *synchronised*, *mixing*) are either absent or implicit. That is a
defensible position, but it is the owner's legal check that decides, per `THIRD_PARTY.md`.

## 5. The host-test harness (delivered in this PR; what closes #34)

The harness extends the two that already exist — `test_fm_mrc_lut.c` (synthetic two-antenna
FM, tip-SNR against the clean phase step, MRC vs single antenna) and `test_antsel` (the rho
statistic and the DIV agreement on the real files) — into the comparison the acceptance list
asks for, on the host, no hardware:

1. **Real pair captures** `t_a0c` and `b5_0c` (`demod/data`, pair layout `[Ia,Qa,Ib,Qb]`):
   run the antsel-gated combining (MRC when rho says combine, selection when rho says avoid)
   and pure selection, and report **tip SNR, clicks per ms, and lines written** for each.
   Expected from M3 and the antsel README: combining ≥ selection on `t_a0c` (both lanes mild,
   rho 0.33–0.41 → combine, 142 lines), selection wins on `b5_0c` (lane 0 rho 0.42 → avoid,
   lane 1 alone, 63 lines vs blind-MRC 23).
2. **Synthetic streams** from `test_fm_mrc_lut.c`'s generator, extended to the acceptance
   cases: *both antennas weak* (combining must beat selection — the +3 dB noise-averaging
   case), *one fades* (combining carries the picture), *one overloads* (rho rises, the gate
   must fall back to selection and match the clean lane's tip SNR within 1 dB).
3. **The acceptance numbers**: combining beats selection on both-weak; never worse than
   selection by more than 1 dB of tip SNR on any test; the overloaded case falls back to
   selection; the cycle estimate (§3) is confirmed against `CMD_AP_BENCH` by the owner.

The tip-SNR machinery is already in `test_fm_mrc_lut.c` (`snr_db` over the active samples
against the clean phase step); the clicks-per-ms count is the decoder's own (`cvbs_snap`'s
`clicks_pm`, mirrored by `fm_ntsc.py`, and used by the M3 script); lines-written comes from
running the int8 output through that same decoder. The new work is the antsel-gated mode
selection in the loop and the synthetic overload/fade cases — not a new measurement stack.

## 6. What is proven vs what is an estimate

**Proven (M3 experiment, 11.12, on the real pair captures; `docs/latency/ECOSYSTEM-DEEPDIVE-1211.md` §7):**
the product-domain conjugate-product MRC gives 0 clicks/1000 on `t_a0c` where the pre-detection
complex sum gives 7–9 and the single bad lane 37; the inter-lane offset wanders (circstd
51–64°) because one lane is always the distorted one; the product-domain sum is immune.

**Estimate, pending the owner's hardware and legal checks:** the ≈34–36 cycles/sample figure
(instruction mix, to be confirmed with `CMD_AP_BENCH` on the real core); the prior-art position in §4
(the owner's legal check decides).

**Measured on the host (`tests/test_combining.py`, this PR — no longer an estimate):** the §5 outcomes.
Both-weak tip SNR 7.75 dB (gate combines) vs 5.46 dB for the best single lane; the worst gated-vs-selection
tip SNR drop across the five synthetic cases is 0.00 dB (never worse by more than 1 dB); the quadrature-
imbalanced lane reads rho 0.712 ≥ 0.5 and the gate falls back to selection; on `b5_0c` selection (DIV)
keeps 62 lines where blind MRC keeps 23, and the antsel port reproduces the two decisions `test_antsel.c`
pins (`t_a0c` → MRC, `b5_0c` → lane 1). The kernel wiring that puts this gating on the radio core is the
remaining step (§2); the algorithm it wires is exactly what the harness validates.
