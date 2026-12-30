# H2 overload-model fidelity: measurement-first investigation report (draft)

**Status: work in progress.** This is a separate draft contribution from PR #30. It adds a report
and one offline measurement helper; it does **not** change `demod/synth`, the decoder, the
combining logic, any committed fixture, or any production overload model. **No replacement
overload model is proposed or validated here.** The maintainer invited this work separately in
his review of PR #30 (2026-12-11T09:04:55Z): "the overload model can follow in its own PR".

Sources are public upstream artifacts only. No hardware, no goggles, no device interaction, no
private recordings, no new measurement campaign. This report is a consolidation and a
reproducibility plan for existing public evidence; it contains **no new measurement of the real
recordings** by the author of this report.

## 0. How to read the evidence

| Tag | Meaning |
|---|---|
| **[U]** | Upstream-reported finding: a number or conclusion published by the maintainer or a merged upstream report, **not reproduced here**. |
| **[D]** | Derived: algebra applied to published numbers, reproducible on paper, **not executed** here. |
| **[H]** | Hypothesis with a named falsifier; **not validated**. |
| **[S]** | Simulated / offline self-test of the helper script on synthetic data only; no real recording involved. |

The distinction matters: most of the numbers below are **[U]** or **[D]**, so this draft must not
be read as an independent reproduction of the upstream measurements. Reproduction is the first
remaining task, in §6.

## 1. Where the evidence comes from (exact public references)

| Ref | Artifact | Revision / date |
|---|---|---|
| U1 | [PR #30 maintainer review](https://github.com/AndriiShramko/shramko-analog-fpv-link/pull/30) (`COMMENTED`) | 2026-12-11T09:04:55Z |
| U2 | [`demod/data/raw-2026-12-11/README.md` and `SHA256SUMS.txt`](https://github.com/AndriiShramko/shramko-analog-fpv-link/tree/main/demod/data/raw-2026-12-11) | `main` @ `ba84635fcc` |
| U3 | [Issue #32](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/32) — body ("first numbers" section) and maintainer comment | body as published; comment 2026-12-11T09:06:00Z |
| U4 | [PR #40 merge comment](https://github.com/AndriiShramko/shramko-analog-fpv-link/pull/40) and its [report](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/collab/analog-low-latency/docs/reports/32-iq-collapse-andriishramko-fpv.md) | merged as `d33bd7c` into `collab/analog-low-latency`, 2026-12-11T09:05:52Z |
| U5 | [`demod/data/README.md`](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/demod/data/README.md) (per-lane statistics, `t_a0c`, `b5_0c`) | `main` @ `ba84635fcc` |
| U6 | [PR #30 body](https://github.com/AndriiShramko/shramko-analog-fpv-link/pull/30) and `demod/synth/gen_iq.py` | head `2e43a68` (corrections), originally `472863e` |
| U7 | [Issue #17](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/17), [issue #34](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/34) | #17 assigned to jonkers71; #34 not assigned to us |
| U8 | [Issue #33](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/33) / [PR #43](https://github.com/AndriiShramko/shramko-analog-fpv-link/pull/43) | maintainer: gain controller must not rely on post-tap `rho` alone |

Data licence: `demod/data` is CC BY 4.0 (U2). This contribution is offered under the project's
AGPL-3.0-or-later licence (inbound = outbound, DCO 1.1), and quotes only public upstream text and
numbers with the links above.

## 2. Findings supported by existing evidence

### 2.1 Upstream-reported findings **[U]** (not reproduced here)

- U2's README table: `w5-near-on-post` rms 1881, rail share 0.016 %, whole-file circularity
  **0.778**, per-1024 median/p90 **0.95/0.96**; `w7-near-on-post` 1888, 0.062 %, **0.801**,
  **0.97/0.99**. `w6-mid-on-adc`: rms 2569, **100 %** of steps have I or Q at ±2047, yet
  circularity **0.034** (0.08/0.37 per block). Drone-off controls: rms 67–94, circularity
  0.016–0.287 whole-file, 0.05–0.17 per-block medians.
- The post tap is **settled**: 8-byte `[I_a,Q_a,I_b,Q_b]`, 15.36 MS/s, 30 720 steps = 2.000 ms
  per 245 760-byte file, lane `b` invalid under mask `0x04`. About **1.3 %** of steps repeat the
  previous step (runs up to 20+), a ring/DMA artefact. The **`adc` tap is not settled**; U3 upgrades
  this to "likely 30.72 MS/s", still **not proven**.
- U3's maintainer comment: "all the dump numbers reproduce"; DC removal, a saturating decimation
  filter and a digital gain stage **do not** collapse the clipped ADC samples; which stage creates
  the one-axis collapse remains open; whether converter clipping accompanies it is open. The
  same-moment post/ADC pair at DJI gain and at gain 0 is on the maintainer's next radio window (a
  hardware capture, **not** one of our offline experiments).
- U3's issue body ("first numbers"): a synthetic carrier with the same circularity, made by a
  linear imbalance, returns to **24.5 dB** after the same per-block I/Q correction; and five
  independent discriminators (ideal, float, product-sum, AnalG3N's, ours) give **60–176 phase
  slips/ms** and tip SNR −5…+4 dB on the same 2 ms, versus 0 slips / 30–36 dB on a synthetic
  carrier at the same level.
- U4: the I/Q-imbalance fit matches Gaussian noise and the drone-off dump just as well (0.78 / 42°),
  because `z − k·conj(z)` has circularity `2k/(1+k²)` for **any** circular input; the stage is not
  identified. A per-block I/Q correction lifts real sync-tip SNR only to **2–7 dB**. Collapse axis
  ≈ **42°**; post-tap 1 ms rms/peak/circularity separate the files as cleanly as the ADC clip
  share.
- U6 (PR #30 body): clean lanes match well — `rho` 0.013–0.026 real vs 0.020–0.022 synthetic,
  image rejection 38.5–43.9 dB vs ≈39 dB, decoded lines 156/149/62 vs 155/149/62. Overloaded
  behaviour does not: lane 1 101 vs 31, MRC 142 vs 24, DIV 142 vs 24. The PR itself states the
  overload model does not reproduce the nonlinear discriminator transfer or deep envelope nulls.
- U5 per-lane real statistics (`t_a0c` lane 0 `rho` 0.415, rms 1735, rail 1.6 ‰, clicks 38 ‰,
  0 lines / 98 rejected; lane 1 `rho` 0.329, 101 lines; `b5_0c` lane 0 0 lines, lane 1 62,
  MRC 23, DIV 62). Decoded-line counts are **version-dependent** (101 vs 102 for the same file
  across upstream revisions) and are never a fitting target.

### 2.2 Conditional conclusions **[D]** (algebra on published numbers; no physical mechanism claimed)

1. **`rho` is non-identifying.** U4's identity means a fitted image coefficient is a one-parameter
   description of an ellipse, not evidence of an I/Q-imbalance *mechanism*. Any diagnostic must use
   at least one observable a static image cannot produce. This also motivates U8's #33/#43 request.
2. **A symmetric magnitude limiter preserves phase, hence circularity.** The 100 %-clipped / 0.034
   ADC tap and the 0.016–0.062 %-rail / 0.778–0.801 post tap are a controlled contrast: the
   impropriety is created *between* the taps, not at the converter. **Provisional** until the `adc`
   tap identity is settled.
3. **Axis rotation.** Whole-file 0.778–0.801 against per-1024 medians 0.95–0.97 implies the fitted
   axis varies on a timescale slower than 1 024 steps (≈67 µs at 15.36 MS/s) and faster than the
   2 ms file. **Conditional** on the estimator-bias calibration in D0.
4. **A static widely-linear image is not sufficient.** 2–7 dB vs 24.5 dB correction recovery means
   either the image varies within a block, is frequency- or amplitude-dependent, or a second
   mechanism dominates.
5. **`(rho, null depth)` as a two-parameter discriminator.** For a static image,
   `rho = 2|α|/(1+|α|²)` and `|z|min = A(1−|α|)`; for a static additive term
   `rho = 2(c/A)/(1+(c/A)²)`, `|z|min = A(1−c/A)`. At per-block `rho = 0.95` the image form
   predicts ≈ −11.2 dB null and can reach the measured −15.9 dB p1 at `rho ≈ 0.967`; the additive
   form needs `rho ≈ 0.985`, off by 0.035, and cannot coexist with whole-file 0.778. This removes
   the older numerical advantage of the additive spur without proving an image.
6. **Combining is envelope-weighted.** For `d = arg(a[k+1]a*[k] + b[k+1]b*[k])`, lane weight is
   the envelope product, so a loud corrupt lane is inherited; MRC beating both lanes requires
   non-coincident corruption across lanes. A memoryless monotonic `tanh` compressor cannot create
   envelope nulls, and two lanes sharing one transmitted phase, scan state and impairment law are
   statistically degenerate for any combining test.

### 2.3 Hypotheses **[H]** (ranked, none validated)

| Rank | Hypothesis | Falsifier |
|---|---|---|
| 1 | H1′: per-lane frequency-selective widely-linear impairment with block-varying phase, after a symmetric limiter | `α` constant across amplitude bins **and** a correctly specified multi-tap inverse restores ≥20 dB → static filter |
| 2 | H2-s: static per-block widely-linear image (the null model; what the generator already does) | within-block `α` scatter ≫ between-block scatter, or correction ≪ 24.5 dB on real |
| 3 | H3: DC-centred complex notch as a co-factor (C5: blanking −0.134 vs −0.704 rad/sample, tip preserved at −1.30) | minima not in the porch/blanking window, or no dip in `|H1(f)|` near 0 Hz |
| 4 | H4: asymmetric/separate-axis limiting or amplitude-dependent quadrature stage | `α` flat across amplitude bins and no `kπ/2` phase clustering |
| 5 | H5: episodic additive carrier-centred spur/DC | stationary per-1 ms `rho`, nulls at fixed instantaneous frequency |
| 6 | H6: AGC/gain-state hysteresis as the gating state | smooth continuous `α` variation with no discrete states |
| 7 | H7: combiner/decoder contributes to the 101→142 reversal | ordering identical across combiner harnesses |
| 8 | H8: multipath/channel notch (null source only; a real-valued channel preserves circularity) | notch frequency identical per lane, depth different ⇒ receiver-side |
| 9 | H9: measurement/estimator artefacts (gating) | D0 bias ≪ the 0.778 ↔ 0.95 gap and artefacts change no conclusion |
| 10 | H10: digital decimation/filter artefact, measurement-window effect, or non-representative regime | tap/stage inventory or wider capture set; partly outside offline scope |

Ranking is by joint coverage of §2.1–2.2 weighted by cost to falsify, **not** by evidence of a
physical cause.

## 3. Real-versus-synthetic fidelity discrepancies

| Observable | Real (upstream-reported) | Current synthetic bench (PR #30 head `2e43a68`) | Reading |
|---|---|---|---|
| Clean-lane `rho`, image rejection, decoded lines | 0.013–0.026; 38.5–43.9 dB; 156/149/62 | 0.020–0.022; ≈39 dB; 155/149/62 | Clean-lane model matches; keep it unchanged |
| `t_a0c` lane 0 `|z|` p1/median | 282 / 1757 = −15.9 dB | no coherent nulls (tanh is monotone; peaks 1994–2033, rails 0.0 ‰) | Structural gap: a null needs subtraction or selectivity |
| Rail share, overloaded lanes | 0.3–2.5 ‰; ADC tap 100 % | 0.0 ‰ | Model is on the wrong side of the rail |
| Transfer slope / correlation (16-sample means) | 0.55 / 0.66; tip preserved, video collapsed | 0.90 / 0.96 | Frequency-selective behaviour absent |
| Per-block I/Q correction recovery | 2–7 dB tip SNR | 24.5 dB on the synthetic carrier | Static image is not a complete model of the real signal |
| Combining direction on overloaded pair | lane 1 101 → MRC 142 (improves) | 31 → 24 (degrades) | Direction reversed; counts are **not** targets |
| Pair structure | lanes ~0.94 correlated, independent impairments | one phase/scan state, shared impairment law, `--fades 0` ⇒ identical levels | Pair degenerate for combining tests |
| Post-tap circularity (new dumps) | 0.778–0.801 whole-file, 0.95–0.97 per 1 024 | no equivalent observable defined | New joint target set needed |

The current generator implements a single-tap, frequency-independent widely-linear rotation/gain,
a `K·tanh(·)` compressor with `K = 2000` (effectively inactive at these levels), tiny `dc` defaults
and an improper *noise* term for `imd`. It therefore matches the statistic that §2.2.1 declares
non-identifying and lacks every discriminating observable. This is a **structural** finding, not a
tuning gap; "rho matches" must be retired as an acceptance test.

## 4. Diagnostic methodology and reproducibility

### 4.1 Helper: `h2_metrics.py`

The accompanying `h2_metrics.py` is a numpy-only, deterministic, offline helper that computes the
pre-registered metrics from the public `.iq` dumps. It does not modify any file, makes no network
calls, touches no device and writes no recording. Verify it on synthetic data first:

```
python3 -I -B docs/reports/h2-overload-fidelity/h2_metrics.py --self-test
```

Then, from a checkout containing `demod/data/raw-2026-12-11/` (on `main`):

```
shasum -a 256 -c demod/data/raw-2026-12-11/SHA256SUMS.txt
python3 -I -B docs/reports/h2-overload-fidelity/h2_metrics.py \
    --data-dir demod/data/raw-2026-12-11 --output d0_baseline.json
```

`--self-test` prints a JSON object with `verdict` for a known-circular synthetic signal and is
**simulated**, not a result about the radio; it exits non-zero when a check fails. `--data-dir`
computes, per file and per block length
(64/256/1024/4096): rms, signed rail counts at ±2047, mean-removed circularity
`|mean(z²)|/mean(|z|²)` (whole file, per-block median/p90), `|z|` percentiles, the fitted axis
`0.5·arg(mean(z²))` and its circular SD, the mean-removed complex conjugate projection
`r = Σy²/Σ|y|²` of `y = z − mean(z)` (fields `projection_abs`, `projection_arg_rad`,
`projection_residual_fraction`, whole file, per 1 024-step block and per `|z|` decile), and the
repeated-step census. `|r|` is the circularity `ρ`; `r` is a projection statistic, **not** a
forward image coefficient (§4.2). It reads the 8-byte `[I_a,Q_a,I_b,Q_b]`
layout and lane `a` only (mask `0x04`, lane `b` invalid). For `adc` files it reports results under
both 15.36 and 30.72 MS/s interpretations without choosing one.

**Schema migration (this correction).** The projection JSON keys are now
`conjugate_projection_whole_file`, `conjugate_projection_per_1024` and
`conjugate_projection_amplitude_bins`; the former `k_whole_file`, `k_per_1024`,
`k_amplitude_bins` and `fit_k_on_image` keys and the function name `fit_k` are retired. Nothing in
the repository consumes the old keys, so there is no compatibility shim: a model-derived forward
coefficient is never written under a projection key. For the projection fields, empty or
non-finite estimator input yields `null` (undefined statistics) and zero-variance input keeps
`0.0`; the JSON the helper writes is strict (no `NaN` or `Infinity`). An `.iq` file that is empty or
not a whole number of 8-byte steps stops the command line before anything is measured: one line with
its name and size on stderr, exit code 1.

Record with every run: file SHA-256 against `SHA256SUMS.txt`, Python and numpy versions, the
script's SHA-256, the exact command line, and the commit of every upstream file read. Publish the
JSON output, not plots only. **Pre-register thresholds before looking at the result; never tune to
decoded-line counts.**

### 4.2 Pre-registered metric dictionary

| Symbol | Definition | Notes |
|---|---|---|
| `rho` | `|mean(z²)| / mean(|z|²)`, mean-removed | block length always stated |
| `rho_1024` | same over non-overlapping 1 024-step blocks | median, p90, full distribution |
| `axis` | `0.5·arg(mean(z²))` | circular SD across blocks |
| `r` (conjugate projection) | `r = Σy²/Σ|y|²` for `y = z − mean(z)`; `|r|` = circularity, `arg r` = projection phase, residual `1 − |r|²` | projection statistic only — **not** an identifiable forward image coefficient; under the proper-source single-tap model `y = x + k·conj(x)` it equals `2k/(1+|k|²)`, which needs explicit assumptions and a `|k| ≤ 1` branch. Report `|r|`, `arg r`, residual per conditioning |
| `p1/median` | 1st percentile of `|z|` over its median, in dB | gated to drone-on / high state |
| `rail_pm` | share with any component at ±2047 | signed counts too |
| `repeat_frac` | share of steps equal to the previous step | artefact census |
| `slips_ms`, `recovery_db` | discriminator phase slips/ms; SNR or phase-variance gain after correction | name the discriminator / definition in the output |

Forbidden as targets: decoded-line counts, `rho` alone, "sync height" as a gain, any quantity
without a stated block length, any cross-revision comparison of line counts.

### 4.3 Experiment sequence, gates and confounders

| ID | Question | Priority | Gate |
|---|---|---|---|
| D0 | Estimator-bias curve on known-circular synthetic at rms 60/95/1880; repeat-step census; `adc` dual-rate report | P0 | **G0**: if 1 024-step bias ≥ 0.15 in circularity, axis rotation is not established — stop and re-derive |
| D1 | Tap contrast: does a symmetric limiter reproduce the ADC file's statistics? | P0/P1 | G0 continues; failure means the ADC tap is not what it appears |
| D7 | Four-combiner dry-runs (selection, arg-sum MRC, weight-capped, null-masked) on identical real and synthetic data | P0 | **G1**: if the combiner alone explains the direction, stop generator work |
| D2 | `(rho, null depth)` against the image and additive loci | P1 | decides image-family vs additive-family |
| D3 | Null location: fixed instantaneous frequency (filter) vs fixed carrier phase (additive), plus porch window on `t_a0c` | P1 | H3 co-factor |
| D4 | **Decisive:** conjugate projection `r` per 1 024/256/64 and per `|z|` decile; change-point detection | P1 | selects any future stage; no generator change without it |
| D5 | Per-1 ms `rho`, rail/null burstiness, cross-correlation with rms | P2 | H5/H6 |
| D6 | `arg z` histogram `kπ/2` test, signed rail asymmetry | P2 | H4; report counts (≈5 samples at 0.016 %) |
| D8 | Inter-lane error correlation on `t_a0c`/`b5_0c` (raw dumps are single-antenna) | P1 | decorrelation fix vs null-structure fix |
| D9 | Multi-tap widely-linear inverse; `|H1(f)|`, `|H2(f)|`, recovery | P2 | H1′ vs H2-s |

Dependency: `D0 → D1 → D2/D3/D6`; `D7 → (no combiner explanation) → D4 → D5/D8 → D9`.
Confounders: `adc` rate/centre unsettled (U3 "likely 30.72 MS/s", unproven), 1 024-sample
circularity bias, 1.3 % repeated-step DMA artefact, scan-state confounding of the older p1
figure, self-reference bias in fitting the conjugate projection to an already-collapsed signal,
version-dependent line
counts, single-gain/single-unit/2 ms windows, and no same-moment post/ADC pair. Report every
number both with and without artefact excision where D0 says it matters.

### 4.4 Relationship to the maintainer's own diagnostic work

Issue #32 and PR #40 ask *which stage* collapses the signal; this draft asks *which declared
statistics the synthetic bench must reproduce*. They overlap in the `adc` rate question and in
U4's non-identifiability result, but they are not the same task. U3's same-moment post/ADC pair
and gain-0 captures are hardware work on the maintainer's next radio window; they cannot be
substituted by any offline script here. U8's #33/#43 request (gain controller must not rely on
post-tap `rho` alone) is consistent with §2.2.1 and is not changed by this draft.

## 5. Limitations and unresolved hypotheses

- No run in this report reproduced a real-recording number; §2.1 is **[U]**, §2.2 is **[D]**, §2.3
  is **[H]**, §4.1's self-test is **[S]**. The first deliverable of the next phase is reproduction.
- The `adc` tap's rate and centre frequency remain open (U3: "likely 30.72 MS/s", not proven);
  every statement about the converter stage is provisional.
- `rho` is a non-identifying statistic; no mechanism claim may be attached to it (U4).
- Raw dumps: 2–4 ms, single antenna (mask `0x04`), one unit, firmware 01.00.1400, stock gain
  (`r25` = 22) only, no gain-0 dump, no two-antenna overloaded capture, no same-moment post/ADC
  pair. Inter-lane correlation must come from `t_a0c`/`b5_0c` (U5).
- The overload fixture is a **controlled impairment**, never qualification evidence for MRC,
  diversity combining or herringbone compensation. This wording exists in PR #30 and is preserved.
- Line counts vary across upstream revisions (101 vs 102 for `t_a0c` single lane, 63 vs 62 for
  `b5_0c` DIV); they are observations, not targets.
- Unresolved: is the 0.95 per-block circularity an estimator artefact (D0)? Does the −15.9 dB p1
  survive high-state gating (D2)? Does `α` vary with time or amplitude (D4)? Is the notch
  receiver-side or channel-side (D8/D9)? Does the combiner contribute to 101→142 (D7)? Are
  `t_a0c`/`b5_0c` representative of the near-drone regime (not established)? Do 2 ms dumps
  represent steady-state overload (no steady-state claim)?
- A physical mechanism is **not** identified, and the ranked hypotheses in §2.3 are not findings.
- Scope of this draft: documentation plus a measurement helper only. No `demod/synth` change, no
  decoder/combiner/`antsel` change, no fixture regeneration, no device binaries, no hardware.

## 6. Remaining diagnostic work and acceptance criteria

**Phase A (measurement only, authorised scope of this draft):** run D0 → D1 → D7 → D2 → D3 →
D4 → D8 → D5 → D6 → D9 with the helper, publish one JSON per experiment (`verdict` and
`limitations` fields) and a table of which hypotheses survive, which are killed and what remains
non-identifiable. Expected effort ≈11.5 h of offline numpy work; D0/D1/D7/D2/D4 ≈6 h produce the
decision. **A documented negative result is a legitimate deliverable**: if the real impairment is
not representable by a linear widely-linear model, the correct output is that measurement report,
not a tuned fixture.

**Phase B (conditional, not part of this draft):** only if D0 passes, D7 does not implicate the
combiner, D4 identifies a conditioning, D2/D3 agree and D8 produces a correlation number, may an
opt-in, default-off impairment stage chain be designed in a separate contribution. Properties that
must hold: deterministic (same seed ⇒ byte-identical, stages off ⇒ identical to the `472863e`
fixtures); explicit ground truth in the truth JSON; independently gated stages; `legacy` default;
fixtures generated at test time, never committed; numpy only; one parameter set across scenarios,
no per-file tuning; scanner 0 BLOCK.

**Acceptance criteria (A1–A6, for a future model, not claimed here):**
1. Joint statistical targets on ≥3 independent real scenarios (`w5-near-on-post`,
   `w7-near-on-post`, one `adc` case, plus the two-lane pairs where the observable exists), one
   parameter set.
2. Joint, not marginal, targets: whole-file circularity, per-block distribution, axis rotation,
   per-block projection residual (`1 − |r|²`, the least-squares residual of the conjugate
   projection — not a post-correction residual), rail share, rms, `|z|` p1/median, clicks/ms,
   post-correction slip rate. Matching circularity but not the projection residual **fails**.
3. Combining **direction** correct on ≥8/10 seeds (overload-like pair ⇒ MRC > best single;
   clean+distorted ⇒ selection ≥ MRC). Never target 101/142/31/24.
4. Byte-identity for existing seeds with new flags off; tests green; scanner clean; no `.iq`
   committed.
5. Declared non-identifiability and the §5 limitation list in any merged text.
6. A documented negative result is acceptable and is the correct deliverable where D1–D5 show the
   real impairment is not representable by the candidate family.

**Stop rules:** D0 failure (bias/artefacts) ⇒ stop and re-derive; D7 implicates the combiner ⇒ fix
the harness before any generator work; D4/D8 missing ⇒ no generator change; any upstream
instruction that the collapse is out of scope for the synthetic bench ⇒ keep the fixtures as
accepted plus this documented limitation, and do no H2 work.

## 7. Attribution, licence and status of this contribution

Consolidated from public upstream artifacts (§1) and existing public research notes (an
issue-#17 workpack, plus an H2 workpack, diagnostic matrix and review handover). Prepared with
Hy4 (OpenCode) as a
documentation/tooling contribution; no independent reproduction of the upstream measurements has
been performed by the author, and no independent acceptance of this draft is claimed. The data
quoted is CC BY 4.0; this contribution is offered under AGPL-3.0-or-later (inbound = outbound)
with DCO 1.1 sign-off. No personal declarations are made on anyone's behalf.

**Draft status:** opened as a draft so the measurement plan and its limits are visible. What
remains is the Phase A reproduction and diagnostic runs, not a model change. It is separate from
PR #30 and must not be described as fixing, replacing or validating the overload model.
