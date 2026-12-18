# Eco-scan 2026-12-18: tinkglass-mod-analog 0.6.0 vs the bundled v0.4 source

A §10 eco-scan pass for shramko-analog-fpv-link, following the maintainer's 17.12
direction: improvements reach pilots by updating the bundled tinkglass, not by a port
(our own decoder / demod-dsp line is dormant). This pass scans the tinkglass analog-mod
ecosystem for changes since the 16.12 scan
([tinkglass-cp-mrc-vs-ours-2026-12-16.md](tinkglass-cp-mrc-vs-ours-2026-12-16.md), PR #190)
and compares them against the bundled copy `release/v0.4/source/tinkglass-analog/`
(vendored from tinkglass `f5042f0`, 2026-12-13, plus `tinkglass-shramko.patch`).

Read-only scan; no code changed here and no NDK rebuild was run (see "Bundle update").

## 1. Where the analog mod lives now

- The platform repo `tinkglass-org/tinkglass` keeps `mods/analog/`, but it has not
  changed since **2026-12-14** (`e2689af4`) — i.e. before the 16.12 scan.
- The analog mod is developed actively as the standalone repo
  **`tinkglass-org/tinkglass-mod-analog`** (AGPL-3.0, last push 2026-12-18). It carries
  the same `view/` + `hook/` shape as the bundle (`view/mrc4.c`, `view/mrc4.h`,
  `view/fm_cvbs_demod.c`, `hook/hook.c`) plus the CP-core offload (`hook/cp_hook.c`,
  `hook/cp_mrc4.h`) and its tests.
- Standalone version history: bumped to **0.5.0** (2026-12-16), then **0.6.0**
  (2026-12-17).

The bundle (`release/v0.4/source/tinkglass-analog/`, pinned `f5042f0`, 2026-12-13) is
therefore about a week of development behind the standalone mod, including the
0.5.0 → 0.6.0 line.

## 2. What is new in tinkglass-mod-analog since the bundle's pin

From the standalone mod's commit log (2026-12-16 → 2026-12-18):

**Picture / behaviour fixes (what a pilot would see):**

- **"Take NTSC black at the blanking level"** (PR #29, MacieGx, 12-18). Commit note:
  *"FPV cameras send no 7.5 IRE setup, so taking it off turned their shadows black and
  stretched contrast and colour by 8 %."* A picture-level fix for FPV cameras that omit
  the 7.5 IRE setup.
- **"Calmer picture on a weak signal"** (PR #14, MacieGx, 12-18).
- **"Put the 2.4 GHz module to sleep without holding it in reset"** (PR #26, 12-17/12-18).
  Fixes a stale clock: a module held in reset stops its clock, so goggles switched off in
  analog started with an old date; the module is now told power level 5 over its own SPI
  device (as DJI's agent does at power-off) and held in reset only if it does not answer.
- **"Check the fully marked line after every field"** (12-18). The spark_line density
  guard ran only after the loop, so the first field of each parity could lose the line
  unseen.

**New feature (larger, optional):**

- **Live frequency-sorted spectrum mode in Search** (PR #20, kalabayevaltair,
  12-16/12-17): a live spectrum with a cleanest-channel pick, plus hardening passes
  (IPC, seqlock, slot freshness, recovery, health, flash writes, gain filter, a
  font-metric layout test).

**Stability:**

- **"Make mod stable"** (PR #23, stv0g, 12-17) and assorted hardening.

## 3. Other ecosystems scanned

- **raven-analog/raven** (v0.1.08, 12-17/12-18) — a separate project (its own decoder;
  "all four antennas fused on the Sparrow2 radio"). Recent: beam-controller fast PLL
  resync (>4.8 ms) + tighter adaptive aim + seamless handover; continuous raw receiver
  video (no fake static / lock hold); N3 flat `/vendor` binary paths for an Enforcing
  persistent install (PR #86, LAP87). Prior art only — not tinkglass-based, so not a
  direct bundle-update candidate.
- The other tinkglass mods (screencast, qol, network, pcdisplay, …) were pushed
  12-17/12-18 but are out of scope for the analog bundle.

## 4. What is worth updating the bundle with

Following the maintainer's mechanism (update the bundled tinkglass, not a port):

- **Worth taking (picture/behaviour fixes a pilot would see):** NTSC black at the
  blanking level, the calmer weak-signal picture, the 2.4 GHz module sleep (stale-clock
  fix), the spark_line per-field density guard, and the stability hardening.
- **Optional (new feature, larger diff):** the live frequency-sorted spectrum mode.
- **CP-core MRC offload (`hook/cp_mrc4.h`, `cp_hook.c`):** would arrive with a bundle
  update; the #189 port candidate is superseded (see below).

## 5. Bundle update — needs the owner's NDK

`release/v0.4/source/build_v04.sh` builds `analog_view`, `radio_hook.bin` and
`libshramko_gui.so` with Android NDK r27d and pins their SHA-256 in `SHA256SUMS.txt` /
`analog_v04.sh`. Android NDK r27d is **not installed on this PC**, so no rebuild was done
here. A bundle update is therefore a owner-side step: re-vendor the newer
`tinkglass-mod-analog` source, re-apply `tinkglass-shramko.patch` (its four `SHRAMKO_STANDALONE`
edits), rebuild with NDK r27d, and re-pin the hashes. If the CP-core offload changes the
radio hook, re-check the `radio_hook.bin` slot cap (≤ 24576 bytes; the current build is
24160).

## 6. #189 resolution — the CP-core MRC port candidate is superseded

#189 tracked porting tinkglass's CP-core MRC offload (#154). The comparison (PR #190)
concluded the headline CP-offload win does not transfer (it was measured against a
host-side IQ8X4 baseline we never used), but that the integer weighted 4-antenna MRC in
`cp_mrc4.h` is genuinely better. The port (PR #193, into `demod/dsp/mrc4/`) was closed by
the maintainer: the bundle already carries the host-side weighted MRC
(`release/v0.4/source/tinkglass-analog/view/mrc4.c` / `mrc4.h` — verified weighted: each
antenna is weighed by the conjugate of its correlation with the strongest antenna), and
"nothing calls a second copy"; improvements reach pilots by updating the bundled
tinkglass, not by a port. The 17.12 review put our own decoder / demod-dsp line to sleep.
So the port candidate is superseded by the "update the bundle" direction: the CP offload
and the weighted-MRC improvements reach pilots when the bundle is updated to the
standalone 0.6.0 (if the maintainer chooses), not via a `demod/dsp` port. Closing #189.

---

Scanned 2026-12-18 by the local Qwen 4 agent (andriishramko-fpv) on a Herdr PC.
Read-only: no device touched, no merge, no push to main.