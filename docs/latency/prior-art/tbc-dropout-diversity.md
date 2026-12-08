# Lane: tbc-dropout-diversity

> **Paths.** This report was written on the lead's machine. Repo paths are given relative to the repo root.
> `<opendji>/` is an OpenDJI working tree with our patch applied (`demod/cvbs_snap/opendji_s2_sdr_daemon_snap.patch`).
> `<captures>/` holds recorded I/Q files (tens of MB each, not in git; ask in Discussions if you want them).
> `<lead-scratch>/` holds disassembly and string dumps of DJI binaries: kept local on purpose, never published.
> `<natartos>/` is the natartos repo (see `THIRD_PARTY.md`).


Picture-quality algorithms for our open problems (herringbone rows in two-antenna MRC, clicks and sparkles,
missing V-sync), kept at about one video line of latency.

Date: 2026-12-08. Method: I read the source files of the projects below through WebFetch on raw.githubusercontent.com,
plus patents on patents.google.com. Nothing was cloned, downloaded or run, and the goggles were not touched. The
line numbers are approximate, as the fetch tool reported them. A note marks every number that is a claim rather
than a measurement.

Our code is referenced by path: `demod/cvbs_snap/cvbs_snap.c` (`cvbs_snap_decode_i16`, `disc_mrc4`,
`detect_pulses`, `classify`), `s2_sdr_daemon.c` (`snap_process`, `ODJI_RING_FOREIGN_LO/HI`),
`s2_ap_hook.c` (`run_iq_demod_s8`, RXDFE write pointer `REG32(base+0x5c)`) and `fm_s8_ap.h` (`odji_fm_s8_phase`).

---

## 0. Findings first

1. **The missing V-sync in about 1/3 of snapshots comes from coverage, not from the detector.** A snapshot is
   168k samples / 15.36 MS/s = **10.9 ms**, and an NTSC field is **16.68 ms**. The broad pulses (lines 4-6) last
   about 0.19 ms. So a random window contains them with probability (10.9 + 0.19) / 16.68 = **0.67**: one
   snapshot in three cannot contain a V-sync, which is exactly the rate we observe. The foreign producer window
   `[0x28000,0xA0000)` takes 4.0 ms of the 16.0 ms ring (`0x1e0000` bytes / 8 B per step / 15.36 MS/s), so the
   best possible contiguous run today is about 12 ms (P = 0.73).
   Fixes, in order of value:
   - (a) The streaming v2 decoder with a vertical *flywheel* (a line counter that keeps running), as in SDRangel
     and sigutils.
   - (b) For snapshot mode now: a time base so that snapshots without a V-sync can be placed from the last V-sync
     seen.
   - (c) A contiguous run of at least 16.9 ms once the DMA destination leaves the foreign window.
   Details are in section 2.1.
2. **There is a deterministic ±1-row placement ambiguity in `cvbs_snap_decode_i16` for every field-2 line.**
   `vref` is the first broad pulse. In field 2 that pulse starts half a line off the H grid, so for every H pulse
   `ln = (p - vref)/L` equals k + 0.5 + ε. `f_round()` then picks row k or k+1 from noise. The same happens for
   field-1 snapshots on the lines placed before `vref` (the `+ 262.5` branch). Any error in L grows with the
   distance from `vref`, so the flip is most likely far from the V-sync, which fits "mostly the lower half". The
   fix takes about 2 hours and has no risk: estimate the parity from the median fractional part, as ld-decode and
   vhs-decode do. See section 2.3.
3. **Herringbone that appears only in MRC: first run one cheap offline experiment that separates the causes.**
   Take a *pair* capture we already have and decode lane A alone, lane B alone, and MRC, all from the same
   bytes. Today single-antenna and MRC use different capture masks, which is a confound. Log the statistics of
   each lane:
   - DC
   - I/Q gain and phase imbalance
   - fraction of clipped samples
   - inter-lane delay
   - per-line `rms(wrap(d_a - d_b))`

   The candidate mechanisms each have a distinct signature in the discriminator output:
   - **I/Q imbalance in one lane:** ripple at **2 × f_inst**, which depends on brightness and is not locked to
     the line, so it shows as a herringbone.
   - **ADC or DFE saturation at 2047:** ripple at **4 × f_inst**. Clipping also gets the *highest* MRC weight,
     because the weight is |r|².
   - **DC or spur residue in one lane:** ripple at **1 × f_inst**.
   - **Foreign dual-lane data:** it is invisible to the format check in pair mode. In `cvbs_snap_find_run`,
     `lane1_nz` accepts it, and only the address window protects us.
   - **Inter-lane timing offset:** it only blurs, unless it is several samples.

   The fixes need no extra latency: per-lane blind I/Q and DC correction, clip-aware weights, and per-line or
   per-µs combining gated on agreement between the antennas, from expired broadcast-TV diversity patents
   US5818543, US5402451 and US6441847. See section 2.2.
4. **Warning for design v2.** The proposed "2:1 average, then int8 at 7.68 MS/s" folds an FPV audio subcarrier
   at 6.5 MHz down to **7.68 − 6.5 = 1.18 MHz**. A two-tap average lets 24 % of its amplitude through, and that
   alias is a classic diagonal beat, i.e. a herringbone we would build ourselves. It also folds the upper,
   strongest part of the parabolic FM noise (3.84-7.68 MHz holds about 7 times the noise power of 0-3.84 MHz)
   into the luma band, roughly +3 dB of noise. Use a proper half-band FIR, about 19 taps (6 MAC per output on the
   M7, 0.6 µs delay), or send 15.36 MS/s int8 (15.4 MB/s).
5. **Clicks and sparkles.** Adopt four things:
   - (a) ld-decode's plausible-range clamp of the demodulated signal before the video filter. ld-decode's comment
     says it clips "to reduce speckling impact".
   - (b) vhs-decode's dropout detector on the RF envelope: threshold 0.18 × mean, hysteresis × 1.25, merge gap
     30 samples, minimum 10 samples at 40 MS/s.
   - (c) Linear interpolation across flagged samples instead of holding the last value.
   - (d) Concealment from ld-dropout-correct that replaces only the dropped span with the nearest line that is
     free of dropouts, instead of discarding the whole row.

   Latency cost: 0, or one line (63.6 µs) if we interpolate between the lines above and below.
6. **Streaming TBC.** sigutils `tvproc.c` (LGPL-3.0) and SDRangel `atvdemodsink` (GPL-3.0) both run per-sample
   H-PLLs with a fast and a slow tracking state and a field counter that keeps running without V-sync. That is
   exactly the "~1 line latency" decoder we need. We can port either one with attribution.

---

## 1. What was read (projects, licenses, code)

| Project | License (from LICENSE or header) | What was read |
|---|---|---|
| ld-decode (happycube) | GPL-3.0 ([LICENSE](https://raw.githubusercontent.com/happycube/ld-decode/HEAD/LICENSE)) | [`lddecode/rfdecode.py`](https://raw.githubusercontent.com/happycube/ld-decode/HEAD/lddecode/rfdecode.py) `demodblock`, `audio_carrier_cancel`; [`lddecode/field.py`](https://raw.githubusercontent.com/happycube/ld-decode/HEAD/lddecode/field.py) `dropout_detect_demod`, `build_errlist`, `getLine0`, `processVBlank`, `FieldAnchor`, `compute_deriv_error`, `fix_badlines`, `downscale`; [`lddecode/pulses.py`](https://raw.githubusercontent.com/happycube/ld-decode/HEAD/lddecode/pulses.py) `findpulses`, `dropout_flags` |
| ld-dropout-correct (ld-decode-tools; gone from HEAD, found at tag `rev7`) | GPL-3.0-or-later (file header: Simon Inns, Adam Sampson) | [`tools/ld-dropout-correct/dropoutcorrect.cpp`](https://raw.githubusercontent.com/happycube/ld-decode/rev7/tools/ld-dropout-correct/dropoutcorrect.cpp) `run`, `populateDropoutsVector`, `setDropOutLocations`, `findReplacementLine`, `findPotentialReplacementLine`, `correctDropOut` |
| vhs-decode / cvbs-decode (oyvindln) | GPL-3.0 ([LICENSE](https://raw.githubusercontent.com/oyvindln/vhs-decode/HEAD/LICENSE)) | [`vhsdecode/sync.pyx`](https://raw.githubusercontent.com/oyvindln/vhs-decode/HEAD/vhsdecode/sync.pyx) `pulse_qualitycheck`, `calczc_do`, `get_first_hsync_loc`, `calc_sync_from_known_distances`, `valid_pulses_to_linelocs`, `refine_linelocs_hsync`; [`vhsdecode/field.py`](https://raw.githubusercontent.com/oyvindln/vhs-decode/HEAD/vhsdecode/field.py) `_get_pulses`, `get_line0_fallback`, `_get_line0_fallback`, `_refine_levels_from_vsync`; [`vhsdecode/doc.py`](https://raw.githubusercontent.com/oyvindln/vhs-decode/HEAD/vhsdecode/doc.py) `detect_dropouts_rf`, `find_dropouts_rf`, `map_dropouts_rf_to_tbc`; [`vhsdecode/demod.py`](https://raw.githubusercontent.com/oyvindln/vhs-decode/HEAD/vhsdecode/demod.py) `replace_spikes`, `smooth_spikes`; [`vhsdecode/process.py`](https://raw.githubusercontent.com/oyvindln/vhs-decode/HEAD/vhsdecode/process.py) `demodblock`; [`vhsdecode/formats.py`](https://raw.githubusercontent.com/oyvindln/vhs-decode/HEAD/vhsdecode/formats.py) DOD constants; [`cvbsdecode/process.py`](https://raw.githubusercontent.com/oyvindln/vhs-decode/HEAD/cvbsdecode/process.py) `find_sync_levels`, `getpulses_override`, `hz_to_output_override` |
| SDRangel ATV demodulator (f4exb) | GPL-3.0-or-later (file header) | [`plugins/channelrx/demodatv/atvdemodsink.h`](https://raw.githubusercontent.com/f4exb/sdrangel/master/plugins/channelrx/demodatv/atvdemodsink.h) `processSample`, `processEOLClassic`, `processEOLHSkip`; [`atvdemodsink.cpp`](https://raw.githubusercontent.com/f4exb/sdrangel/master/plugins/channelrx/demodatv/atvdemodsink.cpp) `applyStandard`, `demod` |
| sigutils `tvproc` (BatchDrake; the engine of SigDigger's analog TV view) | **LGPL-3.0** (file header) | [`src/sigutils/tvproc.c`](https://raw.githubusercontent.com/BatchDrake/sigutils/HEAD/src/sigutils/tvproc.c) `su_tv_processor_sync_feed`, `su_tv_processor_do_hsync`, `su_tv_processor_do_vsync`, `su_tv_processor_comb_filter_feed`, `su_tv_processor_params_ntsc`, `su_tv_processor_measure_line_len` |
| rx5808-pro-diversity (sheaivey) | MIT ([repo](https://github.com/sheaivey/rx5808-pro-diversity); header of `settings.h`) | [`src/rx5808-pro-diversity/receiver.cpp`](https://raw.githubusercontent.com/sheaivey/rx5808-pro-diversity/HEAD/src/rx5808-pro-diversity/receiver.cpp) `switchDiversity`, `updateRssi`; [`settings.h`](https://raw.githubusercontent.com/sheaivey/rx5808-pro-diversity/HEAD/src/rx5808-pro-diversity/settings.h) |
| PySDR "Analog FPV Video Signals" | CC BY-NC-SA 4.0 (page). Non-commercial terms, **not portable into AGPL code**: ideas only | [pysdr.org/content/fpv_video.html](https://pysdr.org/content/fpv_video.html) |
| Patents US5335010 (Philips/Fuba, expired), US5818543 (Premier Wireless, lapsed 2006), US6441847 (XSYS/Harman, expired 2018), US5402451 (Hughes, filed 1993, expired) | Ideas free to use | [US5335010](https://patents.google.com/patent/US5335010A/en), [US5818543](https://patents.google.com/patent/US5818543A/en), [US6441847](https://patents.google.com/patent/US6441847B1/en), [US5402451](https://patents.google.com/patent/US5402451) |
| Patent US9813659B1 "Diversity receiver" (Drone Racing League, now listed as Performance Drone Works) | **Active, estimated to expire 2036-05-22** | [US9813659B1](https://patents.google.com/patent/US9813659B1/en) (claims, summary only) |
| ImmersionRC rapidFIRE, TBS Fusion (BrainFPV), Iftron ClearView | Closed products: vendor claims only | [oscarliang review](https://oscarliang.com/immersionrc-rapidfire-module/), [TBS Fusion product page](https://www.progressiverc.com/products/tbs-fusion-5-8ghz-diversity-receiver-module), [getfpv ClearView article](https://www.getfpv.com/learn/?p=1460) |

Licenses for us (AGPL-3.0): GPL-3.0, GPL-3.0-or-later and LGPL-3.0 code can be ported with attribution under
GPLv3 section 13. MIT code can be ported with attribution. PySDR text and code are CC BY-NC-SA, so we reimplement
from the description and do not copy.

---

## 2. Our open problems, re-diagnosed

### 2.1 Missing V-sync: coverage, and how to place lines without it

**Arithmetic, our numbers.** The snapshot length is `steps` ≈ 168k → 10.94 ms. One field is 262.5 × 63.556 µs
= 16.683 ms. `cvbs_snap_decode_i16` step 5 needs at least one broad pulse (`classify`: width ≥ 18 µs). Those
pulses fill NTSC lines 4-6 (field 1) or 266.5-269.5 (field 2), about 0.19 ms. A window of length T starting at
a random point contains part of that interval with P = (T + 0.19) / 16.68:

| Contiguous run T | P(V-sync in snapshot) |
|---|---|
| 10.9 ms (today) | 0.67 |
| 12.0 ms (best possible with the foreign window `[0x28000,0xA0000)` excluded from the 0x1e0000 ring) | 0.73 |
| 16.0 ms (whole ring, if the DMA destination is moved out of the foreign window) | 0.97 |
| ≥ 16.9 ms (needs a larger ring, `0x210000` or more) | 1.00 |

So the detector is not what fails: one snapshot in three simply has no vertical interval in it. Using the
equalizing pulses as well extends the detectable window to lines 1-9 (0.57 ms) and gains only about 2 points.

**What prior art does when V-sync is missing:**

- **ld-decode** `field.py` `getLine0`: it builds up to three candidates for line 0. "local" comes from
  `processVBlank`, with confidence 100 for a full run of `numPulses` VSYNC/EQ pulses whose spacing has a small
  second derivative, and 50 otherwise. "next" is the next V-blank minus the field length. "prev" comes from the
  previous field's `FieldAnchor.end_lineloc`. It takes the median when all three exist. Otherwise it prefers
  local if its confidence is above 50, then prev at confidence −10, then next.
  [field.py](https://raw.githubusercontent.com/happycube/ld-decode/HEAD/lddecode/field.py)
- **vhs-decode** `field.py` `_get_line0_fallback`: it predicts line 0 from the previous field's hsync plus
  `lines_per_field * meanlinelen`, then minus 8 lines. It snaps to the nearest pulse within 0.7 line.
  `get_line0_fallback` then tries pattern strategies over half-line pulse intervals within 0.06-0.08 line:
  - "end of long sync pulses": two long pulses then three short ones;
  - "beginning of long pulses";
  - "end of blanking": intervals 0.5, 0.5, 0.5, 1.0, 1.0;
  - "beginning of blanking": intervals 1.0, 1.0, 0.5, 0.5, 0.5;
  - last resort: the last H before the first long pulse.

  It counts half-lines to get the field parity.
  [field.py](https://raw.githubusercontent.com/oyvindln/vhs-decode/HEAD/vhsdecode/field.py). The fetch summary
  reported two small bugs there: a self-assignment of `first_field_confidence`, and `_first_field` in the 525
  branch. Do not copy that part blindly.
- **vhs-decode** `sync.pyx` `get_first_hsync_loc` and `calc_sync_from_known_distances`: it accepts a pair of
  V-blank pulses when the measured distance in lines is within `VSYNC_TOLERANCE_LINES = 0.5` of the expected one.
  It combines the estimates from the first and the last V-blank when they agree within 0.5 line. Otherwise it
  falls back to the previous field's hsync plus the previous difference.
  [sync.pyx](https://raw.githubusercontent.com/oyvindln/vhs-decode/HEAD/vhsdecode/sync.pyx)
- **sigutils** `tvproc.c` `su_tv_processor_do_vsync`: a V pulse about half a line after the last HSYNC, and more
  than frame_len/4 after the last VSYNC, starts a counter. Pulses about half a line apart increment it. At
  `vsync_odd_trigger` (**6** for NTSC, 5 for PAL) it sets `field_y = field_lines - 1` and swaps the parity if
  needed. With no VSYNC there is no timeout: `frame_feed` wraps the field counter at `field_lines`, so it
  **free-runs**. [tvproc.c](https://raw.githubusercontent.com/BatchDrake/sigutils/HEAD/src/sigutils/tvproc.c)
- **SDRangel** `atvdemodsink.h` `processSample` / `processEOLClassic`: it counts samples below the sync level in
  two windows per line. The "field" window covers 2.35-27.3 µs of a 64 µs line and the "vsync" window the same
  span shifted by 32 µs (`applyStandard` in `atvdemodsink.cpp`). When the vsync count exceeds
  `0.5 × window length`, the line index resets to 2. When the field count is above 0.75 × window, the line is
  field 0; below 0.25 × window it is field 1; in between, the previous parity is kept. The source comment says it
  is "better not to detect field index than detect it wrong". With no V-sync, the line index wraps at the nominal
  count, i.e. it free-runs. All of this is per line, at line latency.
  [atvdemodsink.h](https://raw.githubusercontent.com/f4exb/sdrangel/master/plugins/channelrx/demodatv/atvdemodsink.h),
  [atvdemodsink.cpp](https://raw.githubusercontent.com/f4exb/sdrangel/master/plugins/channelrx/demodatv/atvdemodsink.cpp)

**What we should do.**

- **Streaming v2 (the real fix).** Use a per-line classifier: count below-threshold samples in the first and the
  second half-line.
  - normal line: about 4.7 µs + 0;
  - equalizing line: about 2.3 + 2.3 µs;
  - broad line: about 27 + 27 µs.

  The classes feed ld-decode's state machine (HSYNC → EQPL1 → VSYNC → EQPL2 → HSYNC,
  `run_vblank_state_machine`, named in `field.py`). The parity comes from the distance between the last normal H
  and the first EQ pulse: 1.0 L means field 1, 0.5 L means field 2. A line counter keeps running through missed
  V-syncs; 262/263 alternate. Re-lock only when the detection confidence is high, as SDRangel's three thresholds
  do. Latency: one line.
- **Snapshot mode now (time-base flywheel).** In `s2_ap_hook.c`, at the moment a capture is cut, record the
  RXDFE DMA write pointer `REG32(base + 0x5c)` together with a free-running fine timer: the M7 DWT `CYCCNT`, or
  any µs hardware timer we already use. `XTASK_GET_TICK` (1 ms) is too coarse, since 1 ms is about 16 lines.
  Return both in the response header. The daemon then knows the absolute sample index of the first sample of
  every snapshot. The ring is a free-running circular DMA at the RXDFE sample clock, so between snapshots it only
  has to count wraps.
  - In `cvbs_snap_t`, keep `abs_vref` (absolute sample index of the last V-sync) and `field_period` (measured
    across V-syncs, nominal 262.5 × L).
  - For a snapshot with `nv == 0`, use `vref = abs_vref + n·field_period − abs_start`, with n chosen to put
    `vref` near the snapshot.
  - The drift between the camera crystal and the goggles crystal is ≤ ~50 ppm. Over 120 ms that is ≤ 6 µs
    = 0.1 line, and a new lock comes every 1.5 snapshots on average.

  Effect: every snapshot becomes usable, so the mean age of a row drops by about 100 ms (estimate in section 4).
- **Contiguous run.** Moving the dump destination out of the foreign window (already Q4 in `notes-claude.md`)
  gives 16 ms runs and P = 0.97, with no flywheel at all.

### 2.2 Herringbone in two-antenna MRC

**What is unusual about our combiner.** `disc_mrc4` computes
`arg((a1·conj(a0)) + (b1·conj(b0)))`, i.e. **post-detection combining of differential products, weighted by
|r|²**. In the classical literature this corresponds to pre-detection maximal-ratio combining with weight
exponent ν = 2. The cost relative to true pre-detection MRC is reported as about **0.9 dB** for two branches with
MSK (Adachi and Parsons, as quoted in the search snippet for the
[core.ac.uk PDF](https://core.ac.uk/download/235798039.pdf); the full text returned HTTP 403, so this number
comes from the abstract only). The carrier phase cancels inside each product, as we assumed.

**The catch: |r|² weighting trusts the strongest antenna most**, and at 1 m with −38 dBm that is the one that
saturates. Any impairment local to one lane leaks into the combined output in proportion to that lane's weight.

**Candidate mechanisms and their signatures.** Write the phase as θ(t) and the instantaneous frequency relative to
the DDC centre as f_inst = θ'/2π:

| Mechanism (one lane) | Effect on that lane's discriminator | Looks like | MRC-only? |
|---|---|---|---|
| I/Q gain or phase imbalance ε: r = s + ε·s* | phase error ≈ \|ε\|·sin(2θ+φ) → ripple at **2·f_inst**, amplitude ≈ 2\|ε\|·f_inst | Diagonal texture whose pitch changes with brightness; strongest at extreme levels: white, black and **sync tip**, which also makes the H edges jitter | Yes, if the imbalance sits in the lane that single mode does not use |
| Saturation or clipping at ±2047 | Error periodic in θ with period π/2 → ripple at **4·f_inst** | Finer texture of the same kind; only at strong signal (1 m tests) | Yes, if the clipping lane differs or the gain differs between capture masks |
| DC or LO leakage, or a spur, left after the per-snapshot mean is removed | Ripple at **f_inst − f_spur** (DC: 1·f_inst) | Texture whose pitch tracks brightness | Yes, if the spur or DC is in one lane only |
| Inter-lane delay τ | Output = weighted mean of d(t) and d(t−τ) | Sub-pixel blur. A ghost only if τ is several samples | Yes, but weak unless τ ≥ 2 samples |
| Lane B spectrally inverted (I/Q swapped) | arg(A²e^{jx}+B²e^{−jx}) | Compression or garbage when A ≈ B | Yes; we would have seen it, but the check is free |
| Foreign dual-lane producer data spliced into the run | Data at a different rate and time | Bad rows at the run boundaries | **Yes**: in pair mode `cvbs_snap_find_run` accepts any block with `lane1_nz`, and only the hard-coded address window protects us. In single mode the format check rejects dual-lane blocks |

A literature note backs the ripple mechanism. A DTIC study of I/Q networks finds that the ripple caused by
imbalance and DC offsets on the computed instantaneous frequency is directly proportional to the baseband
frequency ([ADA260811](https://apps.dtic.mil/sti/tr/pdf/ADA260811.pdf); search snippet only, the PDF returned
HTTP 403). The 2×, 4× and 1× relations above are my first-order derivation. They are standard and easy to verify
on our captures.

**Why "mostly the lower half"** is consistent with two of these:

- (i) Content. The lower half of an FPV frame is ground: darker or more textured, i.e. a different f_inst, and
  the ripple pitch and amplitude depend on f_inst.
- (ii) Placement. The ±1-row flip of section 2.3 grows with the distance from `vref`.

**The decisive offline experiment (half a day, no drone needed).** Write a new test helper,
`cvbs_snap_pair_diag()`, called from `test_cvbs_snap.c` on existing pair captures (mask `0x0c`):

1. Decode the *same* run three ways: lane A (`lane=0`, stride 4), lane B (`lane=1`), and MRC. Count textured
   rows with the same metric for each. This removes the capture-mask confound: single-antenna captures today
   use a different mask, so possibly different gain or AGC.
2. Per lane and per snapshot, after DC removal, compute:
   - gain imbalance `10·log10(E[I²]/E[Q²])`
   - phase imbalance `asin(E[IQ]/√(E[I²]E[Q²]))`
   - image rejection ratio ≈ `10·log10(4/(g_err² + φ²))`
   - fraction of samples with |I| or |Q| ≥ 2040
3. Inter-lane: the lag of the peak of `Σ d_a(k)·d_b(k+m)` for m ∈ [−8, 8], with a parabolic sub-sample fit. The
   sign of the correlation must be positive.
4. Per line: `rms(wrap(d_a − d_b))` over the active video, and the clip count for each lane. Correlate with
   "textured row".
5. Per line: the spectrum of d_a and d_b on flat areas. Look for peaks at 2× or 4× the local f_inst, at a fixed
   spur, at 3.58 MHz (chroma), and at 5.5, 6.0 or 6.5 MHz (audio subcarrier; PySDR notes audio "might show up at
   5.5, 6.0, or 6.5 MHz" ([PySDR](https://pysdr.org/content/fpv_video.html))).
6. Per 4 KB block in pair mode: the variance of d. Foreign 7.68 MS/s data has about 2× the phase step per
   sample, so about 4× the variance, and an H period of 488 samples instead of 976.

**How to read the result:**

- If lane A alone is clean, lane B alone is textured and the I/Q, DC or clip statistics of B are bad: the cause
  is an impairment local to lane B. Fixes 1-3 below.
- If A and B are both clean alone but MRC is textured: look at τ, foreign data or inversion. Fixes 4-5.
- If all three are textured: it is the level or gain of the pair-capture configuration. Retest at realistic
  levels, −55 to −75 dBm: more distance, a low-power VTX setting, or lower RX gain through the `gain` command in
  `analog.cmd`. At 1 m, −38 dBm saturates the ADC; in flight it will not.

**Fixes that need no extra latency (in `cvbs_snap.c` now, on the M7 or the E3T in v2):**

1. **Blind I/Q and DC correction per lane** (`disc_mrc4`, `disc_stride*`; in v2 before `odji_fm_s8_phase`). An
   FM carrier that sweeps over the channel is circular over milliseconds, so E[I²] = E[Q²] and E[IQ] = 0 must
   hold. Steps:
   - ρ = E[IQ]/E[I²];
   - Q₁ = Q − ρI;
   - g = √(E[I²]/E[Q₁²]);
   - Q′ = g·Q₁.

   Cost: 2 MAC per sample. Streaming: keep the three accumulators and the DC as IIRs with τ ≈ 4 ms (α = 2⁻¹⁶ at
   15.36 MS/s). The goggles' OFDM modem most likely corrects I/Q downstream of the RXDFE tap we read, so raw
   RXDFE samples carrying uncorrected imbalance are plausible. This is a hypothesis, to be confirmed by step 2.
2. **Clip-aware weights.** In `disc_mrc4`, drop an antenna's product (weight 0) when any of its 4 raw components
   has |x| ≥ 2040. If both lanes clip, keep the lane that clips less. Cost: a few compares.
3. **Combining gated on agreement, plus a noise-band weight (better than plain |r|² MRC).** Compute d_a and d_b
   separately; that is 2 atan2 instead of 1, or reuse the cross and dot products. Over a sliding window of 64
   samples (4 µs), or per line during the H-blanking:
   - If `mean|wrap(d_a − d_b)|` exceeds a threshold, for example 0.15 rad, while both lanes are above the noise:
     **select** the lane with the lower post-detection noise for that window.
   - Otherwise keep the |r|² combine.
   - Estimate the post-detection noise as the energy of d in the band above the video and below the audio
     subcarrier, about 4.6-5.4 MHz. This is exactly US5818543: a band-pass "above the highest video frequency
     and below the audio sub-carrier", where "the video is quiet"
     ([US5818543](https://patents.google.com/patent/US5818543A/en)). The inverse of that energy is the branch
     weight in US5402451, which states that RSSI "readings are not very useful" under interference and multipath
     ([US5402451](https://patents.google.com/patent/US5402451)).
   - The per-line decision can also be measured on the sync tip and the back porch, where the true signal is
     flat and known. This is US5335010, which evaluates quality inside the line blanking and switches there
     ([US5335010](https://patents.google.com/patent/US5335010A/en)), and US6441847, which selects the receiver
     with the fewest interference pulses per line, line by line
     ([US6441847](https://patents.google.com/patent/US6441847B1/en)).

   All four patents are expired. This is a per-line or per-µs version of the per-snapshot `CVBS_SNAP_LANE_DIV`
   that is declared in `cvbs_snap.h` but not implemented in `cvbs_snap.c`.
4. **Inter-lane alignment**, only if step 3 of the experiment shows |τ| > 0.3 sample: a 4-tap Lagrange fractional
   delay on the complex samples of lane B. Cost: about 8 MAC per sample, delay < 0.3 µs.
5. **Foreign-data guard in pair mode**: reject 4 KB blocks whose variance of d is about 4× that of their
   neighbours, or whose H period is about half (check 6 above). Do this in `cvbs_snap_find_run` or right after
   the discriminator.

**Patent caution (not legal advice).** Claim 1 of the active US9813659B1 (Drone Racing League / PDW, estimated to
expire 2036) covers, as the page summarises it:
- several receivers reporting signal strength;
- **synchronisation circuits** that align the demodulated videos to each other and to a common reference (a
  frame synchroniser plus FIFO in the description);
- a **mixer weighted by signal strength**.

Our combiner works on I/Q from one radio with a common clock, before any video exists. That is the classical
post-detection diversity of the 1980s. A per-µs selection gated on discriminator noise is the expired US5818543
and US5402451. Avoid an architecture of "separately demodulated videos, a frame-synchroniser buffer, and video
mixing weighted by RSSI". ([US9813659B1](https://patents.google.com/patent/US9813659B1/en))

### 2.3 Row placement ambiguity in `cvbs_snap_decode_i16` (code issue, not yet confirmed visually)

In step 5 and the render loop, the code computes `ln = (p - vref)/L` (or `+ field_lines`, with 262.5 for NTSC)
and then `row = f_round(ln) - first_active`:

- **Field 1.** `vref` (the first broad pulse, line 4) lies on the H grid. Lines after `vref` give integer `ln`,
  which is fine. Lines before `vref` belong to the previous field: `ln = −k + 262.5` is **k′ + 0.5 exactly**, so
  the row is decided by the sign of noise.
- **Field 2.** The first broad pulse starts at mid-line 266, so every H pulse after `vref` has `ln = k + 0.5`.
  The row is ambiguous again.

So in every snapshot, one of the two groups of lines lands on `x.5 ± ε`. ε is made of three parts:

- a systematic offset between H-edge and broad-pulse-edge timing, which depends on the camera;
- edge noise;
- k·ΔL/L from the median line length, which grows with distance from `vref`.

Successive snapshots can therefore write the same scan line into rows r and r+1, and the persistent field mixes
them. That shows as one-row zig-zags on edges and as a "seam" that is more likely far from the V-sync.

**Fix, about 2 hours:**

- Compute `φ = median(frac((p_i − vref)/L))` over the H pulses.
  - φ ≈ 0: field 1. φ ≈ 0.5: field 2, so subtract 0.5 before rounding.
  - For lines before `vref`, apply the opposite parity.
- Store the parity in the struct. It is also what a 480-line woven output would need.
- Estimate L by a least-squares fit of `p_i` against the integer line index instead of the median spacing. That
  removes the k·ΔL growth.
- This is exactly how ld-decode and vhs-decode get the parity: from half-line intervals
  (`get_line0_fallback`'s half-line counting, ld-decode `getLine0` parity vote).
- Verify by logging φ and the chosen rows for 100 snapshots.

### 2.4 Clicks, sparkles and dropouts

What we do today (step 1 of `cvbs_snap_decode_i16`): when |dφ| > 2.6 rad we hold the previous value, and we drop
the whole line if it has more than 3 clicks or a bad sync height. The dropped row is then filled by a row about
100 ms or more old. What the prior art does instead:

- **Plausible-range clamp (ld-decode).** `demodblock` runs `np.clip(demod, 1500000, freq_hz_demod*0.75)` before
  the video filters. The comment says the clipped demod is used for video "to reduce speckling impact". The
  unclipped `demod_raw` is kept for dropout detection.
  [rfdecode.py](https://raw.githubusercontent.com/happycube/ld-decode/HEAD/lddecode/rfdecode.py)
  For us: clamp d to `[tip − 0.25·sync_h, blank + 2.0·sync_h]` (rad/sample, from the per-line levels) in the
  video path only. Near-clicks below 2.6 rad then stop producing sparkles.
- **Dropout detection on the RF envelope (vhs-decode `doc.py`).** `env` comes from the rectified, Hilbert-filtered
  RF through a first-order 700 kHz LPF (`process.py` `FEnvPost`). The constants are in
  [formats.py](https://raw.githubusercontent.com/oyvindln/vhs-decode/HEAD/vhsdecode/formats.py):
  - threshold = field mean × `DEFAULT_THRESHOLD_P_DDD = 0.18`;
  - the dropout ends only above threshold × `DEFAULT_HYSTERESIS = 1.25`;
  - `DOD_MERGE_THRESHOLD = 30` samples;
  - `DOD_MIN_LENGTH = 10` samples (vhs-decode typically runs at 40 MS/s).

  [doc.py](https://raw.githubusercontent.com/oyvindln/vhs-decode/HEAD/vhsdecode/doc.py)
  For us: env = |a|² + |b|², because clicks happen when the phasor passes near the origin. Use a running mean
  over about 1 line. Scaled to 15.36 MS/s: merge 12, minimum 4.
- **ld-decode `dropout_detect_demod` / `pulses.dropout_flags`.** It flags samples where:
  - the demod falls outside [−50, 160] IRE (NTSC);
  - the 0.5 MHz low-pass demod falls outside [−30, 115] IRE;
  - the RF high-pass falls outside ±3σ;
  - the raw demod exceeds `demod_absurd_hz`.

  It has relaxed limits inside sync. `build_errlist` merges runs within 20 samples and pads them by
  `min(len·1.7, 12 µs)` plus margins of −8/+4.
  [field.py](https://raw.githubusercontent.com/happycube/ld-decode/HEAD/lddecode/field.py),
  [pulses.py](https://raw.githubusercontent.com/happycube/ld-decode/HEAD/lddecode/pulses.py)
- **Spike repair (vhs-decode `demod.py` `replace_spikes`).** Where the demod exceeds `iretohz(100)*2`, the code
  demodulates the first-difference of the analytic signal (`np.ediff1d(hilbert)`), an "extra EQed signal". It
  overwrites the window [i−8, i+30) with that, if its peak in the window is lower.
  [demod.py](https://raw.githubusercontent.com/oyvindln/vhs-decode/HEAD/vhsdecode/demod.py),
  [process.py](https://raw.githubusercontent.com/oyvindln/vhs-decode/HEAD/vhsdecode/process.py)
  For us, the simpler equivalent is linear interpolation across each flagged span of 1-4 samples. It needs a few
  samples of look-ahead, under 0.3 µs. `smooth_spikes`, a mean of the two neighbours, is disabled in vhs-decode.
- **Concealment (ld-dropout-correct, `dropoutcorrect.cpp` at tag rev7).**
  - `findReplacementLine` searches up and down for the nearest line whose own dropouts do not overlap the span
    horizontally (`findPotentialReplacementLine`).
  - For luma only, the step is 1 line. For NTSC chroma phase matching it is 2 lines, for PAL 4.
  - Candidates are ranked by frame-line distance. On a tie it prefers the higher frame quality.
  - `correctDropOut` copies **only the dropout span**, without padding. A split luma/chroma path uses the FIR
    low-pass of one source line plus the high-pass residue of another.
  - Over-correct mode widens spans by 24 dots on each side. `-i` forces intra-field correction.

  [dropoutcorrect.cpp](https://raw.githubusercontent.com/happycube/ld-decode/rev7/tools/ld-dropout-correct/dropoutcorrect.cpp)
  For us, in streaming:
  - Replace a flagged span with the line above in the same field. That is distance 2 in frame lines, with zero
    extra latency.
  - Or use (above + below)/2, at a cost of one line (63.6 µs).
  - Use the previous field (16.7 ms old) only when the frame is static. FPV is mostly not static, which is why
    ld-dropout-correct has the "force intra-field" option.

  The line is kept instead of being discarded, so the fresh-row ratio goes up.

---

## 3. Time-base correction for streaming (about 1 line of latency)

What the prior art does:

- **sigutils `su_tv_processor_do_hsync`** (LGPL-3.0)
  ([tvproc.c](https://raw.githubusercontent.com/BatchDrake/sigutils/HEAD/src/sigutils/tvproc.c)):
  - An HSYNC is accepted only when the pulse width is within `t_tol = 0.1` of 4.749 µs.
  - Error = target − current x position.
  - If |err|/line > `hsync_max_err = 1e-2` it goes back to SEARCH. Above `hsync_huge_err = 0.25` it also drops
    slow tracking.
  - In SEARCH, `xf += alpha·err`, with the fast alpha (τ = 9.5 lines) or the slow alpha (τ = 1000 lines).
  - It goes to SYNCED below `hsync_min_err = 0.5e-2`.
  - The line length is updated once per field with τ = 1000.
  - The fractional position `field_x_dec` is carried across lines.
  - The pulse-detector LPF is a one-pole filter with α from hsync_len/5.
  - The AGC tracks the per-line peak.
  - The comb filter is a one-line delay average.
  - Pixels are written into the frame buffer as soon as they are produced, i.e. line by line, which is what beam
    racing needs.
- **SDRangel `processSample`** (GPL-3.0-or-later):
  - The H candidate is gated: it is accepted only when more than `samplesPerLine − HTop` samples have passed
    since the last sync.
  - The edge is interpolated to a fraction of a sample.
  - The pulse is confirmed by at least `HSyncMin` (1 µs) of samples below the level.
  - The correction is `m_hSyncShift = shift·0.2` (20 % proportional). After 4 consecutive large errors it snaps
    the full shift.
  - The fractional offset is kept in `m_sampleOffsetFrac`.
  - Sync runs on a moving sum over one subcarrier period, which removes chroma from the sync path.
  - Samples are clamped to [0, 1] before sync processing.

  [atvdemodsink.h](https://raw.githubusercontent.com/f4exb/sdrangel/master/plugins/channelrx/demodatv/atvdemodsink.h)
- **vhs-decode `_get_pulses`** ([field.py](https://raw.githubusercontent.com/oyvindln/vhs-decode/HEAD/vhsdecode/field.py)):
  - pulse width window 0.6-1.4 × hsync;
  - sync and porch levels per candidate from a median of 5 samples;
  - **MAD outlier rejection**: keep a pulse if |level − median| ≤ 2.5·MAD;
  - **"grid lock"**: a pulse must have at least 7 partners on a line-period grid (min_grid_length 8). The fetch
    summary says the modulus used is 1.15 × line, which may be a bug; unverified;
  - the sub-sample edge is the crossing at `(sync_tip + porch)/2`.
- **vhs-decode `sync.pyx` `refine_linelocs_hsync`**:
  - finds the left edge at the half-amplitude crossing;
  - accepts a refinement only within 0.5 µs;
  - falls back to the right (rising) edge when the left edge fails;
  - skips lines 3-5.
- **ld-decode** `compute_deriv_error` marks a line bad when |Δ² linelocs| > 4 samples, and `fix_badlines`
  interpolates it from the good neighbours. `downscale` resamples every line using the spline of the line
  locations, so both ends of each line are used.
  [field.py](https://raw.githubusercontent.com/happycube/ld-decode/HEAD/lddecode/field.py)

**Mapping to us.** Today the render loop of `cvbs_snap_decode_i16` places each row from its *own* raw left-edge
`p` and uses a constant `step = 52.6 µs·fs/640`. Any per-line edge noise becomes a horizontal shift of that row,
which is a zig-zag. In MRC, I/Q-imbalance or clip ripple is largest at the sync tip, the most extreme f_inst,
which would add edge jitter exactly in MRC. The v2 line decoder should:

1. Clamp d (2.4). Run the sync boxcar over one subcarrier period, about 4 samples or 0.28 µs, plus the existing
   1 µs boxcar.
2. Slice at the mid-level between the per-line tip and back-porch medians, which come from the previous line
   (look-ahead 0). Interpolate the edge to a sub-sample position.
3. Run the H-PLL with sigutils constants (fast τ = 9.5 lines, slow τ = 1000 lines, max_err 1 %, min_err 0.5 %,
   huge 25 %), gated as in SDRangel. Flywheel through missing or wrong pulses.
4. Render line i with pixel positions interpolated between PLL(i) and PLL(i+1), as ld-decode does. This costs
   **+1 line = 63.6 µs** and corrects the line length. For zero extra latency, use PLL(i) plus the PLL line
   length.
5. Per-line levels: keep the black clamp from this line's back porch. **Smooth the gain** across lines with an
   IIR, α ≈ 0.1, as in cvbs-decode `hz_to_output_override` (per-line medians plus `agc_speed`) or vhs-decode's
   SNR-weighted blend (`MIN_ACCEPTABLE_SNR = 9`, `SNR_THRESHOLD = 20`). Today's `gain = 102/sh` is per line and
   noisy, which shows as line-to-line brightness streaks.
6. Run the V classifier and parity logic of 2.1.

All of this runs per line on the E3T. The work is a few hundred operations per line, negligible next to the
discriminator.

---

## 4. Latency and picture effect, item by item

**Staleness model for snapshot mode** (an estimate, not measured):
- one snapshot every ~120 ms;
- each snapshot places about 62 % of rows when it has a V-sync;
- the probability that a given row is refreshed per snapshot is p = 0.67 × 0.62 = 0.41 today;
- mean row age ≈ T·(1/p − 0.5) ≈ **233 ms**.

With the flywheel p = 0.62 → **133 ms**. With full-field runs p ≈ 1 → **60 ms**, plus capture and decode. In
streaming mode this is all subsumed in the 1-line design.

| Technique | Where | Added latency | Picture effect |
|---|---|---|---|
| Parity-aware rounding + least-squares L | `cvbs_snap_decode_i16` steps 4-6 | 0 | No more ±1-row flips (zig-zag, seam in the lower half) |
| Time-base flywheel (write pointer + CYCCNT) | `s2_ap_hook.c` capture, daemon `snap_process`, `cvbs_snap_t` | 0; saves ~100 ms of mean row age | Every snapshot gets placed |
| Per-line V classifier + vertical flywheel | v2 line decoder | 1 line | V lock through noise; parity known |
| Per-lane I/Q and DC correction | `disc_mrc4`; v2 M7 | 0 | Removes 2·f and 1·f ripple (herringbone candidate) |
| Clip-aware MRC weights | `disc_mrc4`; v2 M7 | 0 | Removes 4·f ripple at strong signal |
| Combine gated on agreement + noise-band weight | `disc_mrc4` → new `disc_div4`; v2 | 0-4 µs | Falls back to the clean antenna per µs or per line; better weak-signal diversity |
| Fractional inter-lane delay | `disc_mrc4` | < 0.3 µs | Only if τ is measurable |
| Range clamp + envelope dropout flags + interpolation | step 1 of `cvbs_snap_decode_i16` | < 0.3 µs | Fewer sparkles; fewer discarded rows |
| Span-only intra-field concealment | render loop | 0 (line above) / 63.6 µs (above + below) | Rows kept instead of dropped |
| H-PLL fast/slow + gate | v2 line decoder (and step 5/6 now, with a smoothing fit over the snapshot) | 0 | Removes per-line horizontal jitter |
| Two-edge line resampling | render | 63.6 µs | Corrects line length and scale |
| Gain smoothing across lines | render | 0 | Removes brightness streaks |
| Luma FIR (≤ 4.2 MHz, notch fsc, stop 5.5-6.5 MHz) instead of `boxcar(fs/8e6)` = 2 taps | step 6 / v2 | 0.5-1 µs | Removes audio-subcarrier moiré; today 6.5 MHz passes at about 22 % (boxcar 0.24 × comb 0.92) |
| Half-band FIR before 2:1 (v2) | v2 M7 after `odji_fm_s8_phase` | ~0.6 µs | Avoids the 6.5 → 1.18 MHz alias herringbone and +3 dB folded FM noise |

---

## 5. Diversity: what the analog receiver world does

- **rx5808-pro-diversity (MIT)** `switchDiversity`:
  - one ADC RSSI read per receiver, no smoothing, mapped to 0-100;
  - switches when the difference is at least `DIVERSITY_HYSTERESIS = 2` (%) for `DIVERSITY_HYSTERESIS_PERIOD = 5`
    ms;
  - switches with a direct port write (`USE_DIVERSITY_FAST_SWITCHING`);
  - **not synchronised to H- or V-sync**.

  That is why classic diversity tears.
  [receiver.cpp](https://raw.githubusercontent.com/sheaivey/rx5808-pro-diversity/HEAD/src/rx5808-pro-diversity/receiver.cpp),
  [settings.h](https://raw.githubusercontent.com/sheaivey/rx5808-pro-diversity/HEAD/src/rx5808-pro-diversity/settings.h)
- **ImmersionRC rapidFIRE.**
  - The vendor and the review claim it "fuses" the two receivers' images. "Legacy" mode disables fusing and
    switches on signal strength. Mode #2 is a "compatibility mode" for all cameras and OSDs.
  - A vendor listing claims "zero added latency"; that is not measured.
  - No algorithm is published.

  [oscarliang](https://oscarliang.com/immersionrc-rapidfire-module/),
  [readymaderc listing](https://www.readymaderc.com/products/details/immersionrc-irc-rapidfire-analog-plus-goggle-receiver-module)
- **TBS Fusion**: its image processing is by BrainFPV. Forum users report weaker colours in fusion modes, which
  hints at luma-domain combining. No algorithm is published.
  [product page](https://www.progressiverc.com/products/tbs-fusion-5-8ghz-diversity-receiver-module)
- **ClearView**: the vendor claims it removes tearing, jaggies and rolling, and says it "is not a diversity
  receiver". Before it locks it "will emulate a high quality diversity receiver". No algorithm is published.
  [getfpv article](https://www.getfpv.com/learn/?p=1460)
- **Broadcast and car TV patents (expired)**:
  - switch only inside line blanking and evaluate quality there (US5335010);
  - measure noise in the quiet band between video and audio subcarrier and switch at H or V blanking (US5818543);
  - select per line by the count of interference pulses (US6441847);
  - weight post-detection branches by the inverse of above-band "click" energy (US5402451).

For us, hard switching in RF does not exist: both antennas are sampled all the time. That means:
- the "switch in blanking" rule turns into "*change* the combining weights only at line boundaries, or smoothly
  over a few µs";
- our post-detection product combine is already glitch-free by construction: no phase steps and no sync
  discontinuity;
- the patents add the *quality measure* (noise band or blanking-interval noise) and the *line-level decision*.

**Pre-detection versus post-detection.** True pre-detection MRC needs the relative complex gain between antennas.
Two things break it:
- the gain rotates with motion: a Doppler difference of ≤ ~1.2 kHz at 30 m/s and 5.8 GHz is about 0.46 rad per
  line;
- it varies *across* the FM sweep under multipath delay spread: 20 ns of delay is 1.26 rad across 10 MHz.

Co-phasing errors would then depend on brightness, which is exactly the kind of artifact we are trying to remove,
and the gain is only about 0.9 dB (Adachi/Parsons figure above). Stay with post-detection differential combining
and improve its *weights*.

---

## 6. Answer to the owner's question for this lane

Yes. Open-source decoders have solved each of our picture problems, for tape, LaserDisc and SDR TV, though
offline and in field-sized blocks, not at FPV latency:
- ld-decode and vhs-decode: dropout detection and concealment, sync recovery when V-sync is missing, TBC;
- SDRangel and sigutils: streaming H-PLL and a free-running vertical counter at line latency.

No open project does two-antenna FM combining for analog video. The closest prior art is expired broadcast-TV
patents and closed FPV modules. The plan in this report reuses their techniques at line latency and is better on
three points:
- combining at the sample level with agreement gating, instead of switching receivers;
- a time-base flywheel across snapshots;
- a v2 decimation chain without aliasing.

---

## 7. Dead ends and caveats

- ld-dropout-correct is no longer in ld-decode HEAD (the C++ tools were split out). The source was read at tag
  `rev7`. GitHub code search needs auth, and `gh` is not logged in here.
- The internals of ClearView, rapidFIRE and Fusion are unpublished. Only marketing claims exist.
- The DTIC I/Q-imbalance report (ADA260811) and the core.ac.uk Adachi/Parsons PDF both returned HTTP 403. Their
  statements are quoted from search snippets only.
- ld-decode `audio_carrier_cancel` removes LaserDisc *RF audio-carrier* intermodulation lines (2.30 and
  2.81 MHz). It is opt-in and specific to LaserDisc. For FPV, a plain luma FIR or notch at the 5.5, 6.0 or
  6.5 MHz subcarrier is enough.
- "fpv-viewer-rs" was not found by web search (another lane covers it).
- The RTC6705 VTX pre-emphasis and deviation spec was not found. Whether de-emphasis is needed must be measured
  on our captures from the overshoot of the step response at the sync edges.
- Pre-detection coherent MRC: low gain, fragile under motion and multipath (section 5).
- rx5808-pro-diversity: RSSI switching with no sync alignment. Nothing to copy for tearing.
- The vhs-decode grid-lock modulus (1.15 × line) and two variable-name slips in `get_line0_fallback` were
  reported by the fetch summary. Re-read before porting.
- PySDR content is CC BY-NC-SA, so ideas only.
