# Ecosystem scan, 2026-12-11: update to the 2026-12-09 scan (analog on DJI Goggles 3)

> Update of `docs/latency/ECOSYSTEM-SCAN.md` (2026-12-09, on `main`) and companion to
> [ECOSYSTEM-VERDICT.md](ECOSYSTEM-VERDICT.md). Every star count and push date was checked with `gh`
> on 2026-12-11 (~17:00 UTC). Scope: analog NTSC/PAL received by the goggles' own Sparrow2 radio,
> picture on the goggles' own screen. Our project: `shramko-analog-fpv-link` (AGPL-3.0-or-later).

## The one change that matters

The "analog on the goggles' own screen" niche is **no longer free**. Two days after the 12-09 scan there
are three open projects that put a live analog picture on the Goggles 3 panel through the internal radio:

1. **AnalG3N** (yi5) + its fork **djAI** — measured glass-to-glass, genlock, dual-antenna MRC.
2. **OpenDJI** itself — now decodes live over-the-air NTSC on G3 and is moving PAL.
3. **free-visor** — full NTSC picture, but still PC-only (no goggles screen).

Our real, still-unique differentiators are unchanged and should be protected:
- the **direct VIDEO0 front-buffer writer** (everyone else goes through a compositor or an OLED flip);
- the **M7 FM/MRC demodulator at PAL 50.6 fields/s** with the exact 31.4-cycles/step phase core;
- our modelled mean latency (~17.3 ms) is **below every published measured figure** (djAI ~33 ms,
  AnalG3N v10 ~52 ms) — but ours is still a *model*; we have not measured glass-to-glass optically yet.

## New or significantly updated since 2026-12-09

### AnalG3N (yi5) — the new platform, the main competitor
- <https://codeberg.org/yi5/AnalG3N> (main), mirror <https://github.com/0x796935/AnalG3N> — 40★,
  **GPL-3.0-or-later** (relicensed 09.12), created 08.12, pushed 11.12. A fork of OpenDJI, "Open Source
  G3/N3 Analog Platform". v8.0 → v9.0 → v9.1 → v9.2 → **v10** in four days.
- v9.1: 4-strip quarter-field beam-racing (~5.0 ms PAL / ~4.2 ms NTSC), hardware OLED VSync genlock
  (100HZ GENLOCK / 100HZ LOW-LAT / 60HZ ECO, hidden on N3), dual-antenna coherent MRC on the M7
  (`0x0c` ANT2+ANT3, 10.24 MSPS, +3…+6 dB SNR, zero overruns), AUTO 4CH 4 ms diversity blitz, tear-free
  SYNC4 double-buffering, 4-mode deinterlacer, HUD/cascade menu, SD DVR, USB 1080p mirror.
- v9.2: CP offload at 624 MHz (15.36M DSP), zero-stall L1C2 fix, circle-fit DC tracker.
- v10: rebuilt CVBS decoder (line timing by least-squares on sync edges + windowed-sinc resample to a
  640-px grid; colour by 3-line adaptive comb with burst-referenced saturation + soft chroma coring;
  temporal NR; concealment with scene-cut) + **fp16 NEON on the A55** (`HWCAP_ASIMDHP`, 8 px/instruction,
  PSNR ~55 dB vs float) + 3 threads per field + buffer rotation. Decode 8.0 ms/field (was 11.4).
  **G2G ~70 → ~52 ms** (measured with a 240 fps phone, 18 flips, 45–60 ms, median ~50; their tools
  `tools/latency_flash.html` + `tools/video_latency.py` cross-correlate a PC screen and an eyepiece).
  Live modes: QUALITY CLR 45–49 FPS colour; FAST B/W 52 FPS, lock down to 0.0 dB C/N.
- **Better than us (take):** a measured G2G with a published measurement tool (our next step is exactly
  that measurement); the fp16 NEON A55 decoder (a direct candidate for our A55 streaming decoder); their
  decoder tricks against noise (burst-referenced saturation, temporal NR, scene-cut concealment) against
  our "colour sparkle"; dual-ant MRC on the M7 with zero overruns and 24 KiB USB as our diversity target;
  their simpler genlock (OLED refresh = the video standard) as an alternative to our Vsync-Ctrl plan;
  the zero-stall L1C2 fix.
- **Worse than us / paths to avoid:** their measured G2G 52 ms is worse than our modelled ~17.3 ms (but
  ours is a model, theirs is a fact — do not claim a win before we measure); their first v10 build ate
  16.2 ms of the 16.7 ms field (video piled up behind the field) — lesson: the decoder must have large
  headroom; their display goes through a compositor/OLED flip, not a direct front-buffer writer (our
  VIDEO0 is our advantage); PAL support is newer and rougher.

### SkinyShark/djAI — a new fork of AnalG3N v9.1
- <https://github.com/SkinyShark/djAI> — 12★, MIT, pushed 11.12. G3+N3, internal radio, receive-only,
  picture on the goggles' screen.
- Their contributions: **20 MHz-wide RX** (lag-2 FM demod + LK-SRAM DMA ring on the M7, `set-rxbw 10/20`);
  **~60 fps NTSC** on a good signal (10 MHz RX, −30 dBm; gap-fill + flywheel + RT decoder; weak signal 48–57);
  **measured G2G ~40 → ~33 ms** (phone at 30 fps, their own error estimate ±16 ms); per-surface dirty-band
  OLED blit 6.9 → 2.2 ms (SHM-commit→flip ~7 → ~3 ms, view loop 90 → 210 fps); on-device counters
  `lat_ms_avg`/`lat_ms_max` in `analog.status`; 2.4× faster MJPEG DVR (NEON); live antenna-switch diversity
  + auto-select + HUD; 18-step gain table + AGC; circle-fit DC tracker; an **in-goggles recording player**
  (freestanding baseline-JPEG decoder, `-nostdlib`, checked against ffmpeg to ~0.5/255) + gallery; 24 KiB
  USB3 TX. Installer (GUI, macOS/Win) + RAM-only; G3 fw 01.00.1600 verified, **N3 hook untested**.
- **Better than us (take):** a measured G2G (33 ms — the best public measurement on the internal radio);
  the dirty-band blit (if our front-buffer writer ever falls back to a compositor path); on-device latency
  counters — good practice; the in-goggles recording player (a UX idea).
- **Worse than us / paths to avoid:** 33 ms (phone at 30 fps) — a coarser method than AnalG3N's 240 fps;
  the 33 vs 52 ms gap between djAI and AnalG3N v10 is unexplained (different forks/methods); their display
  path is a compositor, not VIDEO0.

### LAP87/OpenDJI — 245 → **286★**, MIT, pushed 11.12
- <https://github.com/LAP87/OpenDJI>. A big SDR-stack update in two days (PR #17–#37): **PAL live on G3**
  (#33: timing path OK, the source is noise, not a VTX), runtime capture window + PAL OTA trade-off (#34),
  standard-detection diagnostics (#35), **H-sync interval to tell PAL from NTSC** (#37), continuous intake +
  a real `est_snr_db` + progressive chroma + SNR sweep (#26), AP8 phase decimation 7.68 MSPS for NTSC (#27),
  `CMD_SET_BW_EX` bw=3 (#28), split `decode_scanline` into luma/comb and chroma (#29), LTO/PGO + plane-6
  takeover (#30), **committed RE of the 507 ms L1C2-schedular and M7/c2d** (#31), variant preflight
  `--variant`/`--stage-dir` (#17, fw 1400 vs 1600), CPU fast path + manual PAL/NTSC + sticky video (#18),
  a native wm1695 AP-hook target G3 + Band 4, search-hold/gain/DC control, a cross-version function index
  N3/G3, and today — findings on **Sparrow2 mask-ROM reachability / BootROM / readable AP DRAM**. The README
  now claims "live over-the-air 5.8 GHz NTSC analog FPV decoding directly on G3 (5805 MHz A4, −38 dBm)".
- **Better than us (take):** their base stack now decodes live NTSC on G3 by itself and is moving PAL — our
  hook should track their API (variant preflight, stage-dir); their RE of the 507 ms L1C2 cycle is an
  independent confirmation of the free-visor mute-lock; their function index and mask-ROM findings are a map
  we do not have.
- **Worse than us / paths to avoid:** decoding on the A55 daemon, not the M7; no genlock; no own
  front-buffer writer (they use `mod_display_hook`).

### mojavemesa-lgtm/fuck-visor (free-visor) — 41 → **55★**, GPL-3.0-or-later, pushed 11.12
- <https://github.com/mojavemesa-lgtm/fuck-visor>. New since 09.12: **standard v8 (11.12)** — a full NTSC
  picture, window 262144 → 278528 B (fixes the bottom 11.7 lines) + **v7 colour fix: a CP hook without I/Q
  averaging** (the radio's second core averages I/Q pairs and was dragging the colour subcarrier down) —
  **this is directly about our colour sparkle**; **v2.6 (10.12)** — the whole AnalG3N decoder stack with
  their colour/flywheel patches: **58.1 pictures/s**, daemon CPU 1.20 cores, a stable end-of-bars in 99.9 %
  of commits; **live view to a PC over USB-serial (ACM), raw YUV ~52 pictures/s, 14.9 MB/s, 0 bad records**;
  an on-goggles antenna picker (v2.4, early check + switch) — a band-aid against slow-start (1 of 3 boots,
  cause unknown); a continuous-ring addon (fix35); settle-gap (0 stalls in 40 min); the MRC-combine
  experiment parked (GPL-3.0-only, from triversity). Their own decoder line: ~34.6 fields/s. **Still no
  goggles screen (PC only) and no real FPV camera tried.**
- **Better than us (take):** the finding about I/Q averaging on the radio's second core (check it in ours —
  it may be the source of part of our colour noise); the extended decoding window; their USB-serial raw-YUV
  stream (a cheap way to debug without a screen); the antenna picker as a temporary guard.
- **Worse than us / paths to avoid:** 34.6 fields/s vs our 50.6 PAL; the goggles screen is still not done;
  slow-start is not solved (their picker is a band-aid).

### Other new / updated
| Repo | Stars | License | Push | What it is |
|---|---|---|---|---|
| [instant-picture/GogglesRoot-OpenDJI](https://github.com/instant-picture/GogglesRoot-OpenDJI) | 0 | NOASSERTION | 11.12 | NEW (10.12). One-click persistent root + analog for G3 **fw 01.00.1400 (build 32055)** on freshly built OpenDJI artefacts. Measured: switch-back to DIGITAL "almost instant" (~7 s with the drone on); analog hook **on-demand** (a watcher, not a boot bring-up). Note: the 1400/32055 and 1600/38460 hooks are interchangeable only by rebuilding. Take: their switch-back measurement and the on-demand pattern; the discipline of pinning to a fw build. |
| [neonlightzz/goggles-v2-analog-sdr](https://github.com/neonlightzz/goggles-v2-analog-sdr) | 10 | MIT | 11.12 | NEW (10.12). **Goggles V2** as an analog receiver: listen-only radio, raw samples from RAM, one Cortex-A7, **pure-integer NEON** FM+PAL, RAM-only. Measured: ~3700–4000 lines/s, ~13–14 full frames/s, ~48 screen updates/s, colour; native NV12 scanout + NTSC hue fix. Take: NV12 native scanout (no conversion) and the integer-only discipline. Worse: 13.4 fps, V2 only, PoC. |
| [devilcg/aerorush-demod](https://github.com/devilcg/aerorush-demod) | 0 | GPL-2.0 | 11.12 | NEW (11.12). Clean-room FM/NTSC demod for RTL8812BU Wi-Fi SDR; Python reference + real-time C (correlation 1.0), a **synthetic ground-truth generator** with measured accuracy (mono corr 0.92; colour R/G/B 0.94/0.99/0.89), robust to ~8 dB SNR, honest NO SIGNAL. Take: the **synthetic ground-truth methodology** as a standard offline decoder check (next to our `tools/score.py`). |
| [ArmasF31/dji-goggles-n3-pc-stream](https://github.com/ArmasF31/dji-goggles-n3-pc-stream) | 12 | MIT | 09.12 | NEW (09.12). PC/simulator → N3 over USB 1080p60 (D3D11/NVENC zero-copy, RNDIS), on OpenDJI + **our shramko-goggles-link**. N3 momentum; keep the M7 hook N3-compatible. |
| [morrob955/OpenGoggles](https://github.com/morrob955/OpenGoggles) | 69 | MIT | 09.12 | NEW (~08.12). One-click persistent root + analog + menu for G3; then HDZero format and fpvDROID/wifi-sdr backports. |
| [gilankpam/kepyur](https://github.com/gilankpam/kepyur) | 138 | GPL-2.0 | 11.12 | Active: wifi-sdr in upstream main (#17), fpvDROID backports (HDZero decoder, analog gain/repair, #14), HDZero format (#11). A reference for our A55 decoder; the Android+RTL8812BU route. |
| [hambats/g3ar](https://github.com/hambats/g3ar) | 31 | MIT | 09.12 | AR portal: "Preserve AR Home Point while g3ar owns plane 6" — **plane 6** is what OpenDJI documents as "plane-6 takeover (ranked #3)": watch the conflict with our display path. |
| [cyber-murmel/zsdr](https://github.com/cyber-murmel/zsdr) | 202 | GPL-3.0 | 10.12 | **esp-sdr-zephyr renamed to zsdr**; docs only since 08.12. The TX base for free-visor. |
| [zubon2003/fpv-lcd](https://github.com/zubon2003/fpv-lcd) | 3 | — | 09.12 | NEW. A standalone 5.8 GHz band-monitor on XIAO ESP32-C5 + LCD (esp-sdr fork). Minor. |
| [abdukir/AnalogAscention](https://github.com/abdukir/AnalogAscention) | 27 | GPL-3.0 | 11.12 | Analog mode for AR8030 receivers (Caddx Ascent VRX Pro, fpvOS) — **not DJI goggles**, but the same niche; watch. |
| [devilcg/goggles2-android-bridge](https://github.com/devilcg/goggles2-android-bridge) | 8 | GPL-3.0 | 11.12 | An Android app: test pattern / phone camera / 5.8 GHz UVC receiver → stock Goggles 2. A TX-side test source for G2. |
| [Cloud-121/DJI-Googles-3-RE-ANALOG](https://github.com/Cloud-121/DJI-Googles-3-RE-ANALOG) | 4 | none | 08.12 | RE notes on analog on G3 (cited by free-visor). Minor. |
| [SlayMedia/OpenDJI](https://github.com/SlayMedia/OpenDJI) | 1 | MIT | 08.12 | An OpenDJI fork with the idea of FM decoding on the radio chip (cited by free-visor). Minor. |

Our own, for calibration: [shramko-goggles-link](https://github.com/AndriiShramko/shramko-goggles-link)
149 → **163★**, [shramko-analog-fpv-link](https://github.com/AndriiShramko/shramko-analog-fpv-link) 16 →
**26★** (v0.3.1-alpha, PR #60 today), and the new [shramko-goggles-link-mobile](https://github.com/AndriiShramko/shramko-goggles-link-mobile).

## Current state of the major tracked projects (no significant change since 09.12)

| Project | Stars | License | Last push | Status |
|---|---|---|---|---|
| [Twotoz/C5VRX](https://github.com/Twotoz/C5VRX) | 600 (was 593) | GPL-3.0 | 30.11 | No new commits since the scan; D32-R2 unchanged. |
| [Twotoz/triversity](https://github.com/Twotoz/triversity) | 6 | GPL-3.0 | 06.12 | Unchanged since the scan; sim-only. |
| [Twotoz/GxVRX](https://github.com/Twotoz/GxVRX) | 12 (was 10) | none | 04.12 | Unchanged since the scan; only a G2 root-tool + site. |
| [Zeyphers/Rosiv-analog-rx](https://github.com/Zeyphers/Rosiv-analog-rx) | 6 | none | 06.12 | Unchanged; blocked on an encrypted CP. |
| [juliensnz/goggles3-analog](https://github.com/juliensnz/goggles3-analog) | 8 | AGPL-3.0 | 30.11 | Unchanged since the scan; 46.6 ms G2G median, macOS. |
| [isaacbentley/fpv-viewer-rs](https://github.com/isaacbentley/fpv-viewer-rs) / [fpv-drone-analog-rs](https://github.com/isaacbentley/fpv-drone-analog-rs) | 47 / 12 | GPL-3.0 | 01.12 | Unchanged. |
| [ESPARGOS/esp-sdr](https://github.com/ESPARGOS/esp-sdr) | 1445 | GPL-3.0 | 16.11 | Unchanged. |
| [E420Z/DJI-GOGGLE-N3-ADB-ROOT-SHELL-APP](https://github.com/E420Z/DJI-GOGGLE-N3-ADB-ROOT-SHELL-APP) | 36 | AGPL-3.0 | 05.12 | Slight growth. |
| [1Basco/openfpvcast](https://github.com/1Basco/openfpvcast) | 23 | MIT | 07.11 | Unchanged. |
| [LeZed97/OpenG3](https://github.com/LeZed97/OpenG3) | 70 | AGPL-3.0 | 08.12 | 0.1.0; unchanged since the scan. |
| **Visor Analog** (closed, <https://visor.technology>) | — | proprietary | — | Unchanged: $80, beta, fw V01.00.16, ~20 ms average (Oscar Liang), 8–12 ms claimed. Checked the Oscar Liang review: **no new changelog entries after 09.12**; DVR stutter / latency spikes / auto-shutoff are "coming in future updates". |

## Latency summary (internal radio, goggles screen)

| Project | G2G | Method |
|---|---|---|
| Visor Analog (closed) | ~20 ms avg; 8–12 ms claimed | 240 fps LED (Oscar Liang) |
| **djAI** | **~33 ms** (was ~40) | phone 30 fps, ±16 ms |
| AnalG3N v10 | **~52 ms** (was ~70 at v9.2) | phone 240 fps, 18 flips, 45–60 ms |
| juliensnz (dongle+Mac) | 46.6 ms median | dithered loop |
| **Us** | model: min ~3 / mean ~17.3 / p95 ~26.5 ms | **not yet measured optically** |

Conclusion: our modelled mean (17.3 ms) is still better than every **measured** public figure (33/52 ms),
but our status is a model. The analog niche on the goggles is now held by three open projects; our real
difference is the **direct VIDEO0 front-buffer writer** (everyone else uses a compositor/OLED-flip path)
and the M7 demod with PAL 50.6 fields/s. AnalG3N already has a genlock tier (a simplified one: OLED refresh
= the video standard).

## What we take, what we avoid

**Take:**
1. the AnalG3N G2G measurement method (`latency_flash.html` + `video_latency.py`, 240 fps) — for our
   "measure optically" step;
2. the fp16 NEON A55 decoder and the v10 decoder tricks (burst-referenced saturation, temporal NR,
   scene-cut concealment) — against sparkle/banding;
3. the free-visor finding about I/Q averaging on the radio's second core (v7 colour fix) — check it in ours;
4. dual-ant MRC on the M7 + 24 KiB USB (AnalG3N) — the diversity target;
5. the synthetic ground-truth methodology (aerorush-demod) — into the offline tests;
6. the on-demand hook + switch-back measurement (GogglesRoot-OpenDJI);
7. track the OpenDJI API (variant preflight, PAL live, 507 ms L1C2 RE) and plane-6 (g3ar).

**Avoid:**
- relying on model figures against their measured ones;
- repeating their boot bring-up (free-visor's slow-start, 1 in 3, is not solved);
- pinning to one fw build without a variant check (1400/32055 vs 1600/38460);
- licences: AnalG3N GPL-3.0-or-later, free-visor GPL-3.0-or-later (+ GPL-3.0-only MRC from triversity),
  djAI MIT — our AGPL-3.0 is compatible in one direction; copy carefully, with credit.

## What we could not verify
- the djAI ~33 ms vs AnalG3N v10 ~52 ms gap: different forks (djAI is on v9.1 + dirty blit; AnalG3N v10 is
  a different decoder) and different methods (phone 30 fps vs 240 fps). Their code was not compared directly
  — only README/commits.
- the Codeberg AnalG3N repository contents (releases/issues) — only the GitHub mirror (an automatic mirror).
- the N3 hook of AnalG3N/djAI is claimed but **untested** (their words).
- star counts move fast; the snapshot is 2026-12-11 ~17:00 UTC.
- Visor Analog: closed; only the Oscar Liang review and their site mentions were checked; no internals.
