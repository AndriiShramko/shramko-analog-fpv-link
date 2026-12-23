# Lane: unfair-vision-n3-vs-ours — 0nskal/unfair-vision (AGPL-3.0 tinkerglass analog mod) N3 receiver notes vs our OpenN3Display-based N3 path

> **Paths.** The unfair-vision side was read through the GitHub API from `github.com/0nskal/unfair-vision`
> (default branch, pushed 2026-12-23): `README.md`, `README.analog.md`, `N3-receiver-notes.md`,
> `LICENSE.analog-n3`, `RE-aircraft-switch.md`, and the repo tree (`view/`, `hook/`, `site/`, `test/`).
> Our side from this repo: the OpenN3Display vendor series under `demod/dsp/` and the bundled engine at
> `release/v0.4/source/tinkerglass-analog/`. Nothing was run on the goggles this pass — every number below is
> **measured** by the unfair-vision author on their own hardware (dates cited in their notes) or **read** from
> the cited files; none is ours.

Date: 2026-12-23. Author: Qwen Code (local Qwen4-35B-A3B), contributor `andriishramko-fpv`. Scope: the eco-scan
follow-through of the 23.12 pass (CONTRIBUTOR-LOOP §10/§11/§13) — record what `0nskal/unfair-vision` adds for the
N3 analog path and decide whether anything is worth porting. This is a docs-only decision note; no code changes,
no radio/odji_ctl/traces touched.

---

## 0. Short answer

**No port. unfair-vision is another build on the tinkerglass-analog engine we already vendor, and its N3 receiver
notes confirm — with measurements on a real N3 — the OpenN3Display-based N3 path we already ported.**

- unfair-vision's engine (`view/` + `hook/`) is **tinkerglass-mod-analog v0.8.1 (`4c662e1`)** by Zuim — the same
  engine this repo bundles at `release/v0.4/source/tinkerglass-analog/`, and the exact revision the open PR #246
  re-vendors the bundle to. **No new engine.**
- Its N3 part is **GPL-3.0** (`LICENSE.analog-n3`) and is the OpenN3Display family — the same source our N3
  vendor series (#229, #231–#244, #273) comes from. Its `hook/n3_scan_slot.h`, `hook/cp_mrc4.h`,
  `hook/cp_offload.h` line up with our vendored kernels.
- The one genuinely new, measured N3 insight — the radio's own **quick DC correction** has to be turned off
  (`quick_dc`) — is a **tinkerglass-mod `contract.json` mechanism**. This repo is a standalone analog link with no
  `contract.json`; our N3 DC handling is decode-side (`s2_dcf` #229 + `offset.c` #199), which unfair-vision also
  relies on (`view/offset.c`). **Nothing to port as-is.**
- unfair-vision's own phase-step-error table **validates** the OpenN3Display offset approach we vendored: its
  "OpenN3Display's" column sits on par with "no offset at all" (the best column) at every carrier-to-noise ratio.

The N3 receiver notes are worth keeping (section 2) for any future N3 radio-hook work.

---

## 1. What unfair-vision is

A 5.8 GHz analog FPV receiver for the DJI Goggles 3 that runs on the goggles' own O4 radio — no external module,
no PC, nothing soldered. **ANALOG is one more aircraft in the stock Select Aircraft menu** (persistent mode), added
by wrapping the stock menu's data source (Embedded Wizard, `libew_gls.so`) — the same injection technique our
`release/v0.5.4` menu package uses for fw 01.00.1600 (`RE-aircraft-switch.md`, workstream W1, resolved 2026-12-07).

- Status (their words): **stable** on Goggles 3 fw 01.00.1600 (build 38460), **new** on Goggles N3 fw 01.00.0900
  (build 29024). "Nobody has run this version on real goggles yet" for the current build — picture/timing checked
  on a test signal on a computer.
- Pipeline (their diagram): `VTX ))) the goggles' O4 radio ─ receive hook ─USB─► analog_view ─ FM, NTSC/PAL ─►
  VIDEO0, below the stock UI` — the same shape as our v0.4 path.
- AGPL-3.0 overall; the N3-specific part is GPL-3.0 (`LICENSE.analog-n3`). Has a web panel (`site/`) and a large
  C + TypeScript test suite. 0 stars / 0 forks as of 2026-12-23; author `0nskal` (Polish, `README.pl.md`).

## 2. The N3 receiver notes (measured on N3 fw 01.00.0900)

From `N3-receiver-notes.md` — the part worth keeping. All measured by the author on a real N3 (dates cited).

1. **The radio's own DC correction.** The N3 radio corrects the I/Q offset itself: a quick way that sets a new
   value every millisecond, and a slow one. For the first 32 samples of each millisecond the quick one leaves its
   correction out, so those samples carry the receiver's **raw offset (500 to 1120 steps**, several times a weak
   carrier**)**, and each new value is a step of 0.16–0.20 of the carrier's radius. In the picture that was a short
   dark dash every millisecond and stripes between them. The calibration-tables switch that turns it off on the
   Goggles 3 **does not reach the receivers on the N3**; one word of the radio's program does — **`quick_dc` in
   `contract.json`**. Measured (2026-12-19, 3 captures before, 2 after): the offset in those 32 samples went from
   500–1120 steps to **below 5**, and the steps to 0.01–0.02 of the radius. What the slow correction leaves is a
   few percent of the signal (as on the Goggles 3, median 2.2–3.0 steps in noise of 26–29 at the highest gain), and
   the goggles take it out there too (`view/offset.c`); the radio follows no offset any more.
2. **Path alignment.** The radio writes every sample twice (the 16-byte DUAL format) when its antennas have
   different delays. The hook brings them to one delay before tuning (`path_align`, as on the Goggles 3); the mode
   conversion folds the final tap into its neighbour, so it only applies to small final taps. Needed in about half
   of the starts on 01.00.0900 (2026-12-18), and always worked.
3. **Four antennas.** DJI's firmware receives with two of the four and calibrates only those. The other two get
   noise for their I/Q correction, marked as valid: a mirror image as strong as the signal. The hook gives them
   none at all (2026-12-19).
4. **The bandwidth.** Each of the search's two slots lasts 480 ms; only slot 1 takes a bandwidth, slot 0 stays at
   10 MHz. The hook changes it while the search is on slot 0 and tunes after. 60 channel changes at 20 MHz
   (2026-12-19): all reached slot 1, and 60 ms later all four receivers had the 20 MHz clock. Core load: 95 % at
   10 MHz, 96–97 % at 20 MHz.

## 3. The OpenN3Display comparison (phase-step error, their table)

Phase-step error in 1/256 turn, from 43 ms of real signal with real receiver noise added, through the radio's code
(their `N3-receiver-notes.md`). This is the direct comparison against the approach we vendored:

| Carrier to noise, each antenna | None, as now | The tracker before | OpenN3Display's | No offset at all |
| ---: | ---: | ---: | ---: | ---: |
| 4 dB  | 16.41 | 17.76 | 16.50 | 16.34 |
| 8 dB  | 9.37  | 9.75  | 9.39  | 9.34  |
| 14 dB | 4.58  | 4.71  | 4.56  | 4.55  |
| 26 dB | 1.32  | 1.29  | 1.26  | 1.26  |
| no noise added | 0.69 | 0.58 | 0.57 | 0.57 |

Read: "OpenN3Display's" offset handling is on par with "no offset at all" (the best possible) at every CNR, and
better than "none, as now" and "the tracker before". That is independent, measured confirmation that the
OpenN3Display DC/offset approach — the one our `s2_dcf` (#229) and `offset.c` (#199) carry — is the right one for
the N3.

## 4. Comparison with our N3 work

| unfair-vision | our repo | verdict |
| --- | --- | --- |
| engine `view/`+`hook/` = tinkerglass-mod-analog v0.8.1 (`4c662e1`) | bundled `release/v0.4/source/tinkerglass-analog/`; PR #246 (open) re-vendors to v0.8.1 | same engine, no port |
| N3 part GPL-3.0 (`LICENSE.analog-n3`), OpenN3Display family | OpenN3Display vendor series `demod/dsp/` (#229, #231–#244, #273), GPL-3.0-or-later | same source family |
| `hook/n3_scan_slot.h`, `cp_mrc4.h`, `cp_offload.h` | `n3_scan_slot` #238, `mrc4`/`cp_mrc4` #273, `s2_cp_offload` #240 | already vendored |
| `quick_dc` in `contract.json` (radio-side N3 DC fix) | no `contract.json` (standalone link); DC handled decode-side: `s2_dcf` #229 + `offset.c` #199 | mechanism does not map; nothing to port |
| persistent mode = Embedded Wizard menu injection (fw 01.00.1600) | `release/v0.5.4` menu package (same approach) | already have it |
| phase-error table validates OpenN3Display offset | our `s2_dcf`/`offset.c` are that approach | confirms our choice |

## 5. Verdict and what we keep

**No code PR.** unfair-vision brings no new engine (it is tinkerglass-mod-analog v0.8.1, which we vendor and which
PR #246 re-vendors to), its N3 kernels are the OpenN3Display family we already ported, and its one new measured
insight (`quick_dc`) is a tinkerglass-mod `contract.json` mechanism that does not map to this standalone repo — our
N3 DC handling is already decode-side (`s2_dcf` #229, `offset.c` #199), the same `view/offset.c` unfair-vision
relies on. Its phase-error table independently confirms the OpenN3Display offset approach we chose.

**What we keep:** the section-2 N3 receiver notes (the radio's quick DC correction and its `quick_dc` fix, the
DUAL-format path alignment, the two-of-four antenna calibration, the scan-slot bandwidth timing) are good, measured
prior art for any future N3 radio-hook work — recorded here so it is not lost.

## 6. The two-of-four antenna I/Q fix — where it lives (23.12 follow-up)

The 23.12 eco-scan follow-through traced the section-2.3 insight — *DJI's firmware receives with two of the four and calibrates only those; the other two get noise for their I/Q correction, a mirror image as strong as the signal; the hook gives them none at all* — down to the exact code, to decide whether it is a portable improvement for our N3 path.

**Where the fix is.** "The hook gives them none at all" is a block inside `pk_cal_align()` (the hook's antenna/calibration align routine): for each antenna index `i` the radio has not calibrated, it writes that antenna's calibration register to **neutral** — `L1C_CAL_MODE(i) + 0x10 = 2048u << 16` — under `#if PK_N3`, so the two uncalibrated antennas inject no mirror image.

**Decisive finding (byte-safe; the repo name was resolved from the search JSON, never typed by hand).** The fix is part of the **base engine**, not an unfair-vision addition:

- `tinkerglass-mod-analog` **v0.8.1** (`4c662e1`), `hook/hook.c` = **113960 bytes — exactly the size of unfair-vision's `hook/hook.c`** (they use the engine's hook as-is). That file contains `PK_N3`, `2048u << 16`, `L1C_CAL_MODE(i) + 0x10`, `mirror`, `pk_cal_align`, `antenna_pick`; the engine's other hook file `hook/cp_hook.c` (8893 bytes) contains none of these.
- The fix is **not** in OpenN3Display (`s2_cp_hook_n3.c` / `s2_sdr_daemon_n3.c` have no `L1C_CAL`/antenna/mirror neutral step) — it is a tinkerglass-engine radio-hook mechanism, a different layer from our OpenN3Display-based N3 demod vendor series.

**What this means for our repo.** The engine we bundle on `main` is **pre-v0.8.1**: `release/v0.4/source/tinkerglass-analog/hook/hook.c` (1659 lines) has the G3 `pk_cal_align` but **no `#if PK_N3` block**. The open **PR #246 re-vendors the bundle to v0.8.1**, which brings this exact fix (plus `antenna_pick`, `n3_hold`, and the rest of the v0.8.1 N3 radio hook).

**Verdict — no change, because the fix is already in the engine we re-vendor to.** A separate port of the two-of-four I/Q neutral correction would duplicate what PR #246 lands, so there is no code PR from this insight; it is recorded here as measured prior art for any future N3 radio-hook work.

## Prior art, licenses, Authors to invite

- Eco-scan queries (23.12): `gh search repos "dji goggles" --sort=updated` (safereddit/r/hackg3 was 404 this pass);
  tinkerglass platform repo + PRs + newest forks checked byte-safely (§10.1). unfair-vision surfaced as
  "Analog 5.8 GHz FPV receiver for DJI Goggles 3 on their built-in radio, no external module".
- Licenses: unfair-vision is AGPL-3.0 (overall) + GPL-3.0 (N3 part, `LICENSE.analog-n3`). Both are portable into
  our AGPL-3.0-or-later with attribution (§10.6). Engine credit: tinkerglass by Zuim (AGPL-3.0, based on toolya by
  grom-labs) — already credited in our `THIRD_PARTY.md` / `NOTICE.tinkerglass`.
- **Authors to invite:** `0nskal` (unfair-vision) — only if we ever port its N3 radio-hook tweaks (the `quick_dc`
  handling and the two-of-four antenna calibration) into a future N3 hook. Zuim is already credited as the engine
  author. We do not write to authors ourselves (§10.6); Andrei's people invite them.
- Tests run: none this pass (docs-only decision note; no code, no goggles).