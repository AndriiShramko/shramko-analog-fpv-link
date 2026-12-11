# STATISTICAL LIMITATIONS — `g2g_video.py` causality gate

These limitations are stated as findings of the independent acceptance review of this tool and
are recorded here so no reader over-reads its output. **Nothing in the round-2 correction
changed them**: the gate, its thresholds and its null are exactly as reviewed. This is
documentation of known limits, not a fix. (Round 3 was documentation-only: this file joined the
repository and the §4 cross-reference to `G2G-METHOD.md` §5 was corrected at the same time as
the "fast AND causal" statement was ported there.)

**Label:** SIMULATED / OFFLINE. No real-system latency is claimed. v0.3.1-alpha glass-to-glass
latency remains unmeasured.

---

## 1. The 1/41 bound is theoretical and conditional — not a measured false-positive rate

Test (b), the concentration test, is a permutation-style test. Under a null of no causal link,
the real schedule and the 40 shifted schedules are assumed **exchangeable**, so the probability
that the real statistic is the strict maximum of 41 exchangeable values is `1/(40+1) = 1/41 ≈
0.024`. The additional `≥ 0.5` share condition only shrinks the rejection region, so it does not
weaken that bound.

**It is a bound, not an empirically established rate, and it rests on exchangeability, which
must be argued rather than assumed:**

- The shift is U(0.3, 3 s), larger than the 250 ms pairing window, so a single shift fully
  decorrelates any within-window relationship.
- The stimulus schedule is dithered (150–400 ms), so a shift by a non-integer multiple of any
  period breaks periodic re-alignment. The review verified empirically that periodic eyepiece
  (10/16.7/100/200 ms) and same-period stimulus+eyepiece cases all refuse.
- **Effective null sample is below 40.** Circular wrapping can drop a shifted schedule below
  `min_events`; only about **26–29 of 40** schedules produced a finite median in the
  slow-response runs (the candidate's own `known_45ms` printed "26 shifted schedules"). The
  p-value denominator stays fixed at **41** regardless, so the p-value is **deflated — easier to
  pass — when a clip is sparse**, and the concentration null-max can pick up a `0.0` peak from
  an invalid schedule. In practice the `≥ 0.5` share condition dominates (random delays
  concentrate at ≈ 5 %, i.e. 10 ms / 250 ms) and is the real workhorse.
- **Fixed null seed.** `gate()` uses `seed=11`; the 40 shifts are one fixed realisation. The test
  is conditional on that realisation — valid for a permutation test, but the "randomness" lies
  only in the shift magnitudes, not re-drawn per run.

**How to read it:** 1/41 is a valid theoretical upper bound under the exchangeability argument,
not a rate anyone has measured.

## 2. Holdout evidence: 0 false positives in 33 non-causal clips — do not overstate

Independent holdout fixtures on previously unused seeds:

| Scenario | Clips | False `RESPONSE` |
|---|---|---|
| Non-causal random eyepiece, dense | 12 | 0 |
| Non-causal random eyepiece, sparse | 12 | 0 |
| Periodic unrelated eyepiece (10/16.7/100/200 ms) | 4 | 0 |
| Periodic stimulus + periodic eyepiece, same period | 2 | 0 |
| Autocorrelated AR(1) eyepiece | 3 | 0 |
| **Total non-causal** | **33** | **0** |

**0 / 33 is reassuring, not confirmatory.** Thirty-three trials with zero hits cannot
distinguish a true 2.4 % rate from a 10 % rate at useful confidence. It is consistent with the
1/41 bound; it does not establish it. The bound stands on the exchangeability argument (§1); the
holdout is supporting evidence only. After the round-2 correction this figure is unchanged —
the corrected candidate still refuses all 33, plus the previously-crashing clips (see the
round-2 verification record).

## 3. The 0.10 threshold was tuned on the fixtures used to validate

`p_max` was moved from 0.05 to 0.10 by measuring, across 12 null seeds, `known_45ms`
(p 0.024–0.049), `known_50ms` (0.024–0.049) and the single non-causal control `noise_eye`
(p 0.24–0.39), then centring 0.10 in the gap. **This is threshold selection on the same
fixtures the acceptance suite then asserts pass — a mild leakage.**

Its magnitude is small because the p-values are discrete (multiples of 1/41): a true 45–50 ms
response gives `c = 0` or `1` (p 0.024 / 0.049) and would pass 0.05 as well, so the 0.05 → 0.10
move **does not change the acceptance of any supplied fixture**; it only buys margin against
seed variation. The threshold should be read as a *margin choice*, not an independently
validated operating point. Re-validating it on holdout seeds never used for selection remains an
open recommendation.

## 4. The gate refuses genuine responses slower than ≈ 55–60 ms

The null-median gate compares the real median against null medians whose expectation is ≈ 125 ms
(uniform delays over the 250 ms window), so a true response must rank at the **low** end.
Measured by the review:

```
45 ms   p 0.024–0.049  pass        100 ms  p 0.244  refuse
50 ms   p 0.024–0.049  pass        120 ms  p 0.317  refuse
60 ms   p 0.122        REFUSE      150 ms  p 0.463  refuse
                                        200 ms  p 0.610  refuse
```

**The gate therefore answers "clustered *and* faster than the null median (≈ 125 ms)", not
merely "causal".** A genuinely slow link of 60–150 ms will be reported as `NO RESPONSE` — a
**false negative, not a false positive**, and the correct direction of error for this project
("a wrong number costs more than no number"), but it must not be misread as "the eyepiece did
not respond".

**Intended measurement target: 20–50 ms** (owner's goal ≤ 20 ms; first flyable release aims at
a clean 30–50 ms). Within that target the gate is comfortably sensitive — 45 and 50 ms pass
with margin. Outside it, above ≈ 55–60 ms, refusal is expected behaviour of the gate rather than
a defect in the stand. `G2G-METHOD.md` §5 (the "fast AND causal" note) states this explicitly.

## 5. Rise and fall latencies are pooled into one median

The tool pairs by polarity correctly, but then pools both polarities into a single
median/mean/p95. A fixture whose eyepiece answers each stimulus **twice** — `+45 ms` on rise and
`+90 ms` on fall — yields a single median of **67.45 ms**, which describes neither response. The
asymmetry is silently averaged away.

The per-event list already carries the information (each paired delay is retained with its
polarity through `latencies_ms`), so a rise/fall split is available without new measurement
logic — but **it is not implemented**, because adding output features was out of scope for this
correction. Until it exists, **a pooled median from a clip with a visible rise/fall asymmetry
must not be reported as a single glass-to-glass figure.** This is the review's non-blocking
recommendation 1 and remains open.

## 6. Summary for a reviewer

| Claim | Status |
|---|---|
| "False-positive rate ≤ 1/41" | **Theoretical, conditional on exchangeability** — not measured |
| "0/33 holdout false positives" | **True but weak evidence** — cannot resolve 2.4 % vs 10 % |
| "p ≤ 0.10" | **Tuned on the validation fixtures** — mild leakage, low impact |
| "Causal response" from the gate | **Means clustered AND faster than ≈ 125 ms**; refuses ≳ 55–60 ms |
| Single pooled median | **May hide rise/fall asymmetry** (45/90 → 67.45 ms) |
| Effective null n | **26–29 of 40**, denominator fixed at 41 → p deflated on sparse clips |

None of these were altered in round 2; round 2 fixed only the insufficient-pair crash (B1). See
`CORRECTIONS.md` §6 for what was deliberately not changed.
