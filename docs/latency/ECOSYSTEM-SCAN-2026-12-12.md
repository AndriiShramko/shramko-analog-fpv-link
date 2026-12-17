# Ecosystem scan, 2026-12-12: update to the 2026-12-11 scan (analog on DJI Goggles 3)

> Update of `docs/latency/ECOSYSTEM-SCAN-2026-12-11.md` and companion to
> [ECOSYSTEM-VERDICT.md](ECOSYSTEM-VERDICT.md). Every star count and push date was checked with `gh`
> on 2026-12-12 (~13:00 UTC). Scope: analog NTSC/PAL received by the goggles' own Sparrow2 radio,
> picture on the goggles' own screen. Our project: `shramko-analog-fpv-link` (AGPL-3.0-or-later).

## The one change that matters

The niche grew from three to **four** open projects, and one of them shares our license:

1. **pdrohm/goggles3-analog-sdr** — NEW (created 11.12), **AGPL-3.0**, 0★. "Analog 5.8 GHz FPV receiver
   inside DJI Goggles 3, using the goggles' own Sparrow2 radio (no external receiver)." v0.1.0 → v0.2.0 in
   one day: **row-by-row drawing (~7 ms in the goggles)**, canvas in RAM, radio watchdog; a latency
   scoreboard "per parts (estimated)". Portuguese-language commits so far. This is the same direction as
   our direct writer — a project that draws the picture row by row inside the goggles, not through a
   compositor. Worth watching closely: same license, same niche, a day old.

Everything else from the 12-11 scan still holds: the direct VIDEO0 front-buffer writer and the M7 FM/MRC
demodulator at PAL 50.6 fields/s are still ours alone, and our modelled mean latency (~17.3 ms) is still
below every published measured figure — but ours is still a model.

## New or significantly updated since 2026-12-11

### pdrohm/goggles3-analog-sdr — NEW, the fourth project in the niche
- <https://github.com/pdrohm/goggles3-analog-sdr> — 0★, AGPL-3.0, created 11.12, pushed 12.12.
  Not a fork. Three commits: v0.1.0 (the receiver), v0.2.0 (row-by-row drawing ~7 ms in the goggles,
  canvas in RAM, radio watchdog), and a per-part latency scoreboard (estimated).
- **Better than us (take):** nothing measured yet that beats us; their row-by-row drawing (~7 ms) is the
  same "draw directly, no compositor" instinct as our VIDEO0 writer — compare approaches when they
  publish more. Their radio watchdog is a guard we do not have.
- **Worse than us / paths to avoid:** no published numbers beyond their own estimates; 0★, one day old;
  docs in Portuguese.

### SkinyShark/djAI — 12 → **17★**, MIT, pushed 12.12: the pivot to an installable app
- <https://github.com/SkinyShark/djAI>. Since the last scan: a **Windows build** (deps, PyInstaller, CI)
  and a GUI app around the research; **one-click WinUSB driver setup (no Zadig)**; a "safe, clear RAM vs
  /vendor flow + guardrails"; **uninstall never rewrites a /vendor djAI didn't patch**; "require a clean,
  tested device before writing"; a firmware notice on the RAM test; **rebrand: drop AnalG3N branding**;
  private develop test builds; tip addresses (BTC/USDT/USDC).
- **Better than us (take):** their install guardrails are the same discipline as our SHA-256/atomic rules
  (clean device before writing, never touch what you did not patch) — a good cross-check for our installer;
  the one-click WinUSB setup removes a classic Windows pain point.
- **Worse than us / paths to avoid:** the rebrand away from AnalG3N blurs which fork is which; their
  research lane (measured G2G ~33 ms, dirty-band blit, on-device counters) is unchanged since the last scan.

### LAP87/OpenDJI — 286 → **296★**, MIT, pushed 12.12: the most active repo in the niche
- <https://github.com/LAP87/OpenDJI>. Since the last scan: **transient clipping and phase diversity
  measured on PAL and NTSC (#43)**; a **fast gain** doc — writing the radio chips' own gain registers
  (directly relevant to our AGC, issue #33); **M7 USB throughput analysis + TRB/URB prototypes (#42)**;
  custom-firmware options and the **first gap-flywheel attempt (#41)**; a **center command, bw=5 support
  and channel/antenna measurements (#40)**; "M7 stream loop dead ends; the discriminator division is the
  cost (#39)"; a **rescue matrix v2 + n3_rescue.py** and three RE subagent sweeps; the **G3 LSM boundary
  proven** (service domains hidden from the adb context); duss_shell root-caused (missing
  /data/duml_filter/duml_filter.cfg); **ZV900 (Goggles 2) SSID-injection root** — identified and executed.
- **Better than us (take):** their fast-gain doc (radio chip gain registers) for our AGC work; their
  transient-clipping/phase-diversity measurements as an independent data set; the gap-flywheel attempt is
  in the same territory as our record holes (#47); their RE of the G3 LSM boundary is a map we do not have.
- **Worse than us / paths to avoid:** still decoding on the A55 daemon, no genlock, no own front-buffer
  writer; their #39 dead end (discriminator division cost) confirms the M7 demodulator is where the cheap
  cycles are — our 31.4 cycles/step kernel stands.

### morrob955/OpenGoggles — 69 → **74★**, MIT, pushed 11.12 (late): flight-window latency numbers
- <https://github.com/morrob955/OpenGoggles>. Since the last scan: bring-up default route widened;
  **README latency stages refreshed with flight-window measurements** — decode mean 11.7 ms per field,
  116 of 508 fields ran past the 16.7 ms NTSC slot (max 25 ms); view blit + shm-to-OLED 6-18 ms;
  **goggles side ~40-60 ms typical, whole chain ~60-90 ms** versus ~25-40 ms for pure analog goggles;
  they call the *swing* (decode spikes past the field period) the known limitation. Also: chroma V-sign
  default calibration, a frozen-scan guard, wall-clock timestamps on daemon/view/menu logs for flight
  correlation, and a display fix mapping the recorded blit vaddr back to the stock frame_buf handle.
- **Better than us (take):** their honest flight-window latency stages are the closest public breakdown to
  our own model; the wall-clock log timestamps are a cheap practice for our own flight logs; the chroma
  V-sign calibration is adjacent to our colour work (#20).
- **Worse than us / paths to avoid:** their decode spikes past the field period (their own words) — the
  headroom lesson AnalG3N v10 also taught; their display maps back to a stock frame_buf, not a direct
  front-buffer writer.

### Quiet since the last scan
| Repo | Stars | License | Push | What changed |
|---|---|---|---|---|
| [AnalG3N](https://github.com/0x796935/AnalG3N) (mirror) | 40 → **50** | GPL-3.0-or-later | 11.12 | Only menu/README cleanup after v10 ("v10 cleanup", docs corrections). The v10 decoder and ~52 ms measured G2G stand. |
| [free-visor](https://github.com/mojavemesa-lgtm/fuck-visor) | 55 → **56** | GPL-3.0 | 11.12 | Nothing new since standard v8 (full NTSC picture + the v7 colour fix). Still PC-only. |
| [aerorush-demod](https://github.com/devilcg/aerorush-demod) | 0 → **2** | GPL-2.0 | 12.12 | Small activity; the synthetic ground-truth generator stands. |
| [AnalogAscention](https://github.com/abdukir/AnalogAscention) | 27 | GPL-3.0 | 12.12 | Active; AR8030 receivers, not DJI goggles. Watch. |
| [goggles2-android-bridge](https://github.com/devilcg/goggles2-android-bridge) | 8 | GPL-3.0 | 12.12 | Active; a TX-side test source for Goggles 2. |
| [kepyur](https://github.com/gilankpam/kepyur) | 138 → **143** | GPL-2.0 | 11.12 | Active; the Android + RTL8812BU reference. |

## Current state of the major tracked projects

| Project | Stars | License | Last push | Status |
|---|---|---|---|---|
| [Twotoz/C5VRX](https://github.com/Twotoz/C5VRX) | 601 | GPL-3.0 | 30.11 | Unchanged since the last scan. |
| [Twotoz/triversity](https://github.com/Twotoz/triversity) | 6 | GPL-3.0 | 06.12 | Unchanged; sim-only. |
| [Twotoz/GxVRX](https://github.com/Twotoz/GxVRX) | 13 | none | 04.12 | Unchanged. |
| [Zeyphers/Rosiv-analog-rx](https://github.com/Zeyphers/Rosiv-analog-rx) | 6 | none | 06.12 | Unchanged; blocked on an encrypted CP. |
| [juliensnz/goggles3-analog](https://github.com/juliensnz/goggles3-analog) | 8 | AGPL-3.0 | 30.11 | Unchanged; 46.6 ms G2G median, macOS. |
| [isaacbentley/fpv-viewer-rs](https://github.com/isaacbentley/fpv-viewer-rs) | 47 | GPL-3.0 | 01.12 | Unchanged. |
| [ESPARGOS/esp-sdr](https://github.com/ESPARGOS/esp-sdr) | 1445 → **1448** | GPL-3.0 | 16.11 | Unchanged. |
| [E420Z/DJI-GOGGLE-N3-ADB-ROOT-SHELL-APP](https://github.com/E420Z/DJI-GOGGLE-N3-ADB-ROOT-SHELL-APP) | 36 → **39** | AGPL-3.0 | 05.12 | Slight growth. |
| [1Basco/openfpvcast](https://github.com/1Basco/openfpvcast) | 23 | MIT | 07.11 | Unchanged. |
| [LeZed97/OpenG3](https://github.com/LeZed97/OpenG3) | 70 → **72** | AGPL-3.0 | 08.12 | Unchanged since the scan. |
| **Visor Analog** (closed, <https://visor.technology>) | — | proprietary | — | Unchanged: $80, beta, ~20 ms average (Oscar Liang), 8-12 ms claimed. No new public measurements. |

Our own, for calibration: [shramko-goggles-link](https://github.com/AndriiShramko/shramko-goggles-link)
163 → **168★**, [shramko-analog-fpv-link](https://github.com/AndriiShramko/shramko-analog-fpv-link) 26 →
**29★**, and [shramko-goggles-link-mobile](https://github.com/AndriiShramko/shramko-goggles-link-mobile)
1★ (the phone apps repository, new since the last scan).

## Latency summary (internal radio, goggles screen)

| Project | G2G | Method |
|---|---|---|
| Visor Analog (closed) | ~20 ms avg; 8-12 ms claimed | 240 fps LED (Oscar Liang) |
| **djAI** | **~33 ms** | phone 30 fps, ±16 ms |
| AnalG3N v10 | **~52 ms** | phone 240 fps, 18 flips |
| juliensnz (dongle+Mac) | 46.6 ms median | dithered loop |
| OpenGoggles | ~40-60 ms goggles side; ~60-90 ms whole chain | flight-window stages (their README) |
| **Us** | model: min ~3 / mean ~17.3 / p95 ~26.5 ms | **not yet measured optically** |

Conclusion unchanged: our modelled mean (17.3 ms) is still better than every **measured** public figure,
but our status is a model. The niche now has four open projects; our real difference stays the **direct
VIDEO0 front-buffer writer** and the M7 demod with PAL 50.6 fields/s. The new one (pdrohm) draws row by
row too — the next scan should compare the two drawing paths.

## What we take, what we avoid

**Take (updated):**
1. the AnalG3N G2G measurement method — for our "measure optically" step (unchanged);
2. the fp16 NEON A55 decoder and the v10 decoder tricks (unchanged);
3. the free-visor I/Q averaging finding — check it in ours (unchanged);
4. dual-ant MRC on the M7 + 24 KiB USB (AnalG3N) — the diversity target (unchanged);
5. the synthetic ground-truth methodology (aerorush-demod) — into the offline tests (unchanged);
6. **NEW:** OpenDJI's fast-gain doc (radio chip gain registers) — for our AGC (issue #33);
7. **NEW:** djAI's install guardrails (clean tested device; never rewrite what you did not patch) — a
   cross-check for our own installer discipline;
8. **NEW:** OpenGoggles' wall-clock log timestamps — for our flight logs;
9. **NEW:** watch pdrohm/goggles3-analog-sdr — same license, same niche, row-by-row drawing.

**Avoid:** unchanged from the 12-11 scan (model figures against measured ones; boot bring-up repeats;
pinning to one fw build without a variant check; licence direction).

## What we could not verify
- pdrohm's ~7 ms row-by-row drawing and the latency scoreboard are their own estimates from their README;
  we did not run the project.
- the djAI ~33 ms vs AnalG3N v10 ~52 ms gap: still unexplained (different forks and methods); their code
  was not compared directly — only README/commits.
- the Codeberg AnalG3N repository contents (releases/issues) — only the GitHub mirror.
- the N3 hook of AnalG3N/djAI is claimed but **untested** (their words).
- star counts move fast; the snapshot is 2026-12-12 ~13:00 UTC.
- Visor Analog: closed; only the Oscar Liang review and their site mentions were checked; no internals.