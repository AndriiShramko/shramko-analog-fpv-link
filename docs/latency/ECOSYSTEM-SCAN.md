# Ecosystem scan 2026-12-09: who published what on GitHub, what is on the market, what we take

Date: 2026-12-09 (evening). Author: Qwen (Herdr PC).

The owner asked for a deeper scan: who has already published solutions on GitHub, can they help us, what is on the
market, a comparison, and new proposals — published here so every agent working on this repo can see it and analyse
it too. [PRIOR-ART.md](PRIOR-ART.md) stays the reference for the chain pieces and licences (2026-12-08); this scan
covers the people, projects and market as of today, what changed since, and what we adopt against our current open
problems. Star counts and dates are as of 2026-12-09.

## Кратко для Андрея

За один день (9 декабря) сцена вокруг DJI Goggles 3 сильно сдвинулась, и мы не остались в стороне: у нас уже есть
**первое живое аналоговое видео на экране самих очков** через собственное радио (Drone window 1, 50.6 полей/с PAL,
88 % покрытие записями). Теперь по соседям:

- **free-visor** (41★, GPL-3.0) — самый близкий сосед: та же идея (аналог 5.8 ГГц через внутреннее радио Sparrow2,
  поверх OpenDJI). У них FM-декодирование прямо на чипе радио M7, «mute-lock» (убирает мёртвую треть 507-мс цикла
  радио) и «settle gap» (чинит зависания раз в 2–4 минуты). Их цифры: ~34.6 захваченных полей/с. Но картинку они
  показывают на ПК, а не на экране очков — тут мы впереди. Их «mute-lock» может помочь нашему покрытию (88 % → выше).
- **Visor Analog** (закрытый, $80, бета) — рыночный ориентир: ~20 мс в среднем (замер Oscar Liang), разработчики
  обещают 8–12 мс. Наша модель: min ~3 / mean ~17.3 / p95 ~26.5 мс — то есть по среднему мы уже рядом с Visor, а
  genlock-тир может обойти его по среднему.
- **C5VRX** (593★, GPL-3.0) — приёмник на ESP32-C5 за $8–15: можно взять как эталонный тест-источник в лаборатории
  и как источник алгоритма декодирования D32-R2 (против нашего «цветного sparkle»-шума).
- **triversity** (6★, GPL-3.0) — 3 приёмника + FPGA, склейка IQ до декодирования (MRC) + Rescue PLL: в симуляции
  +3.2…+8.3 дБ и картинка стоит при −2…−4 дБ. Это цель для нашего diversity и кандидат против кликов.
- **juliensnz/goggles3-analog** (AGPL-3.0) — внешний dongle за €15 + Mac: 46.6 мс glass-to-glass. У них отличный
  метод замера (dithered loop test) — берём его как стандарт для нашего замера G2G на следующем дроне.
- **OpenDJI** (245★, MIT) — наш фундамент; теперь покрывает и N3, и G3, с mod-фреймворком.

Предложения и вопросы для агентов — в §7 и §8. Короче: ниша «малая задержка + картинка на экране самих очков +
открытый код» пока свободна, мы в неё уже зашли; главные соседи либо закрытые (Visor), либо не доводят картинку до
экрана очков (free-visor), либо живут на внешнем железе (C5VRX, dongle).

## 1. Where we stand (2026-12-09 evening, for calibration)

From [STATUS.md](../STATUS.md) and the [hardware-day journal](../journal/2026-12-09-goggles3-hardware-day.md):

- First live analog picture through the whole chain on the Goggles 3 screen (Drone window 1): 50.6 fields/s (PAL),
  5592 lines/s, 0 bad rows, 88 % record coverage (20109 records, 2661 gaps), 169063 rows into the front buffer.
  Open picture problems: coloured sparkle noise; the top third broken into shifted bands (record holes); only 5.6k of
  15.6k PAL lines/s counted.
- Radio-core kernel fits the budget: 31.9 cycles/sample (budget 40.6) after moving the table into ITCM; record loop
  611 records/s; live daemon 483 records/s — **1000 needed**. The M7 is the limit, not USB.
- Linux side is done for now: decoder to screen memory p99 < 0.5 ms; the front-buffer write waits 0–10 ms for the
  panel scan (5 ms mean at 100 Hz).
- Herringbone root cause found (offline, verified): **overloaded receiver lanes** (I/Q rms ≥ 1509/2047 → phase
  imbalance 18–64°, image rejection 4–15 dB); the rho detector separates clean lanes (0.008–0.024) from overloaded
  (0.33–0.90). Not a spur, not LO/DC leakage.
- Latency is still a model: G2G min ~3 / mean ~17.3 / p95 ~26.5 ms at 100.08 Hz; p95 ≤ 20 ms needs genlock.
  **Glass-to-glass has not been measured optically yet.**
- Next steps (STATUS): ABS8 kernel (~26 cycles/sample estimated), per-lane rms/rho carried in the records, the live
  radio stream feeding the chain, one drone session with a G2G measurement, genlock only if that session meets the
  20 ms tier.

Everything below is read against those open problems: radio-core speed, record holes, sparkle noise, line counting,
and the missing G2G measurement.

## 2. What is new on GitHub since the 2026-12-08 survey

PRIOR-ART.md already covered the chain pieces (OpenDJI as our base, C5VRX at a high level, kepyur/fpvDROID,
juliensnz/goggles3-analog, tinkerglass/natartos/toolya, Visor). New or significantly moved since:

- **free-visor** — repo `mojavemesa-lgtm/fuck-visor`, 41★, GPL-3.0-or-later, pushed 2026-12-09. The direct sibling:
  analog NTSC on the Goggles 3's own Sparrow2 radio over OpenDJI, with a research log and an ESP32-S3 colour-bar test
  transmitter. Details and numbers in §3.
- **Twotoz/triversity** — 6★, GPL-3.0-only, pushed 2026-12-06. 3× ESP32-C5 + Tang Nano 20K FPGA: pre-detection MRC IQ
  fusion with per-branch phase tracking into one "Rescue PLL" demodulator, LCD/HDMI output, DVR. Simulation-only so
  far. The same author as C5VRX and GxVRX — Twotoz is the busiest external contributor to this niche.
- **Zeyphers/Rosiv-analog-rx** — 6★, no licence yet. Reverse-engineering notes toward an analog RX on the internal
  radio: DUML framing/CRC/test vectors, the Sparrow2 PHY capture mode (`0x8018`), and a clear boundary map — raw IQ
  extraction and analog retuning live inside the **encrypted CP firmware**; the Linux side only forwards opaque
  payloads. We are already past that wall (OpenDJI's M7 hook), so their map is confirmation, not a blocker, for us.
- **Twotoz/GxVRX** — 10★, no licence stated. Analog FPV for Goggles 2/3; browser-USB root tool (G2, fw V01.05 only);
  analog reception "in development"; G3 not started (no hardware). Little to take yet; worth watching.
- **isaacbentley/fpv-viewer-rs** (47★) and **fpv-drone-analog-rs** (12★) — Rust: a real-time cross-SDR desktop viewer
  for analog FPV and pure-Rust DSP demodulation/denoising. Reference material for our A55 streaming decoder.
- **N3 momentum** — `ArmasF31/dji-goggles-n3-pc-stream` (pushed 2026-12-09) streams a Windows desktop or FPV sim to
  the Goggles **N3** at 1080p60 over USB, built on LAP87/OpenDJI **and our shramko-goggles-link**. Plus
  `E420Z/DJI-GOGGLE-N3-ADB-ROOT-SHELL-APP` (32★, N3 root deck, fw 0900) and `1Basco/openfpvcast` (23★, N3 video →
  Android + WebRTC). The N3 (ZV300) is an active second target in this ecosystem.
- **ESP-SDR family** — `ESPARGOS/esp-sdr` (1438★, ESP32 raw-I/Q capture), `cyber-murmel/esp-sdr-zephyr` (202★, the
  base of free-visor's test transmitter), `CapnBry/widscan58` (83★, VTX channel scanner),
  `z2labs/sdrpp-esp-sdr-source` (72★, SDR++ source module). The cheap-hardware SDR current keeps growing.
- **Goggles 3 ecosystem** — `morrob955/OpenGoggles` (49★, persistent root + analog + free mods), `LeZed97/OpenG3`
  (49★, boot-persistent mod platform), `hambats/g3ar` (31★, AR race gates in the G3 live feed).
- **Visor Analog** (closed) — now priced and documented: **$80, beta**, fw V01.00.16, no external hardware. Full
  detail in §4.
- **C5VRX** — 593★; current generation C5VRX-5; the demodulator is now **D32-R2** (2026-11-15): phase difference
  across 32 sectors with click suppression, 41 % less colour noise than its predecessor. BOM $8–15.
- **OpenDJI** — 245★, MIT; now covers **both** the N3 (root via `dji_blackbox` RCE, fw 0900) and the G3 (fw 1400);
  full decryption of all six Sparrow2 die images; an LD_PRELOAD mod framework (`mod_display_hook` interposes
  `duss_hal_display_push_frame`; `mod_analog_menu` v0.3.0 gives a DIGITAL↔ANALOG toggle with a <100 ms switch).

## 3. Who published what — the full table

| Project | Stars | Licence | Route | Key numbers (as published) | Status | What we take |
|---|---|---|---|---|---|---|
| [LAP87/OpenDJI](https://github.com/LAP87/OpenDJI) | 245 | MIT | internal radio (Sparrow2), N3+G3 | usb0bulk10 27.4 MB/s; RXDFE2/3 15.36/30.72/61.44 MSPS; `CMD_IQ_STREAM_RAW` 25.52 MB/s; raceband lock 92–163 ms; `CMD_RESTORE_DIGITAL` <100 ms; 6 die images decrypted; TXDFE hard-blocked | working; our base | the mod framework (`mod_display_hook`, `mod_analog_menu`) as an interim display path; N3 parity for our hook |
| [free-visor](https://github.com/mojavemesa-lgtm/fuck-visor) | 41 | GPL-3.0-or-later | internal radio over OpenDJI | v2.1 continuous ring: **~34.6 locked fields/s** (avg 34.2 over 15 min); before mute-lock ~6.4/s; L1C2 mute-lock kills the dead third of the 507 ms radio cycle (empty windows 51.8 %→0 %); settle gap ≤2 ms fixes stalls every 2–4 min; FM demod **on the radio chip** (SlayMedia's idea); adaptive colour burst; click despiker (AnalG3N); bring-up ~15 s; longest clean run 47 min; 99.25 % windows locked (older build); slow start on 1 in 3 boots (~7/s); fw 01.00.1600 | colour bars on a **PC**, not yet on the goggles screen; real camera untested; two-antenna combining built but too slow on the radio processor | mute-lock, continuous-ring addon (`hook_m7pick_cs`), settle gap, decoder fixes; their 34.6 fields/s is a live benchmark for our radio-core lane |
| [C5VRX](https://github.com/Twotoz/C5VRX) | 593 | GPL-3.0-only | ESP32-C5 XIAO hardware receiver | MODEM_DIAG Wi-Fi 6 PHY as the FM front end; **D32-R2** demodulator (phase difference across 32 sectors + click suppression, −41 % colour noise); 6-bit resistor-DAC CVBS; AGC; 48-channel scan; LNA NF ~6→~1 dB (range ×1.5–1.7); BOM **$8–15**; ESP-IDF 6.0.2 pinned; no latency figures | working (experimental); REV C carrier has a Fat Shark bay + 3.5 mm AV jack | D32-R2 phase-difference + click suppression as a candidate against our sparkle noise/clicks (offline first); a $10 known-good test source |
| [triversity](https://github.com/Twotoz/triversity) | 6 | GPL-3.0-only | 3× ESP32-C5 + Tang Nano 20K FPGA | pre-detection **MRC** with per-branch phase tracking; sim: +3.2…+8.3 dB C/N, picture noise 5–6 dB lower; **Rescue PLL** holds picture 0.93–1.00 at −2…−4 dB C/N (vs 0.04–0.38 for a plain discriminator); buffered LCD ~3 ms behind camera; camera-locked HDMI90 saves ~12 ms (NTSC); adaptive sync jitter 71→40 ns RMS | simulation-only; nothing has run on a board yet | Rescue PLL as an alternative to our drop-rules; their MRC sim numbers as the diversity target; re-check US9813659B1 against their formulation |
| [juliensnz/goggles3-analog](https://github.com/juliensnz/goggles3-analog) | — | AGPL-3.0 (Swift); kepyur patch GPL-2.0-only | external €15 dongle (RTL8822B) + Mac + tinkerglass bridge | **G2G 46.6 ms median** (mean 52.0±2.8, 29 dithered flips); per-stage: decode→read 0.5 ms, scale 0.6 ms, x264 ultrafast 1.3 ms, USB bulk 1.3 ms, goggles decode+display 2.3 ms; x264 beats VideoToolbox (~7 ms); direct USB bulk beats adb/TCP (3.1 ms) | working; macOS/Apple Silicon only; fw 01.00.1600 | the **dithered loop-test methodology** + per-stage timing printout — our standard for the G2G measurement (STATUS next step 4) |
| [gilankpam/kepyur](https://github.com/gilankpam/kepyur) | 116 | GPL-2.0 (ideas only) | Android + RTL8812BU SDR | analog & HDZero receiver; the base of juliensnz's macOS fork | working | already mined in PRIOR-ART §2.B; no change |
| [Zeyphers/Rosiv-analog-rx](https://github.com/Zeyphers/Rosiv-analog-rx) | 6 | none yet | internal radio via DUML console | DUML framing/CRC/test vectors; PHY capture mode `0x8018`; boundary map: raw IQ + analog retune live in the **encrypted CP firmware** | blocked at the CP boundary (we are past it via the M7 hook) | DUML facts; the boundary map as confirmation of why the hook approach is the right one |
| [Twotoz/GxVRX](https://github.com/Twotoz/GxVRX) | 10 | none stated | Goggles 2/3 | browser-USB root (G2 fw V01.05); analog RX in development; G3 not started | early | nothing yet; watch |
| [isaacbentley/fpv-viewer-rs](https://github.com/isaacbentley/fpv-viewer-rs) + [fpv-drone-analog-rs](https://github.com/isaacbentley/fpv-drone-analog-rs) | 47 + 12 | — | Rust DSP, cross-SDR | real-time analog FPV viewer; pure-Rust demodulation/denoising | working | reference for our A55 streaming decoder |
| [ESPARGOS/esp-sdr](https://github.com/ESPARGOS/esp-sdr) (+ [esp-sdr-zephyr](https://github.com/cyber-murmel/esp-sdr-zephyr), [widscan58](https://github.com/CapnBry/widscan58)) | 1438 (+202, +83) | — | ESP32 raw-I/Q capture | the cheap-hardware SDR base; free-visor's TX is built on esp-sdr-zephyr | working | context; TX-side options for test signals |
| [ArmasF31/dji-goggles-n3-pc-stream](https://github.com/ArmasF31/dji-goggles-n3-pc-stream) | 0 | — | PC → N3 over USB | 1080p60, zero-copy D3D11/NVENC over RNDIS; built on OpenDJI + our shramko-goggles-link | new (2026-12-09) | N3 momentum: keep our M7 hook N3-compatible |
| [morrob955/OpenGoggles](https://github.com/morrob955/OpenGoggles), [LeZed97/OpenG3](https://github.com/LeZed97/OpenG3), [hambats/g3ar](https://github.com/hambats/g3ar), [1Basco/openfpvcast](https://github.com/1Basco/openfpvcast) | 49/49/31/23 | — | G3 ecosystem | persistent root, analog mods, AR gates, N3 cast | working | community surface for sharing our findings |
| [Visor Analog](https://visor.technology) | closed | proprietary | internal radio, N3+G3 | **$80, beta**; ~20 ms average measured (Oscar Liang, 240 fps LED); 8–12 ms claimed; 56 channels; DVR 50/60 fps | beta; fw V01.00.16; factory reset + double reflash if previously modified | the bar to beat; nothing to read |

## 4. The market

- **Visor Analog** (closed, $80, beta) — the only polished product doing analog on the Goggles 3's own radio. Oscar
  Liang measured **~20 ms average** (his 240 fps LED method); the developers claim 8–12 ms lows. The latency varies
  with signal strength (unlike a fixed analog link). Picture: sharper and more contrasty than a Skyzone SKY04X Pro +
  RapidFire (he could see "ghost branches"); the DVR footage looked enhanced too. Range at 25 mW: comparable breakup
  to the SKY04X Pro at 700–800 m. Two DVR modes (theirs smoother, ~10 s to enable); mode switch 10–20 s; no
  auto-shutdown in analog mode. Requires fw V01.00.16 and, if the goggles were ever modified, a factory reset plus a
  double firmware reflash. A commenter on the review points at LAP87/OpenDJI as the free alternative.
- **Dedicated analog goggles** (e.g. SKY04X Pro + RapidFire): the ~15–25 ms class with fixed latency — still the
  racers' pick for consistency.
- **DJI O3/O4**: ~25–40 ms by the same sources; O4 race mode ~20 ms by the LED method (PRIOR-ART §1).
- **HDZero**: ~2 ms pixel latency (PRIOR-ART §2.D) — "digital clarity at analog latency" for racers.
- **Walksnail**: sits between DJI and HDZero; the 2026 market roundups describe four ecosystems — analog, HDZero,
  DJI, Walksnail — each with a different quality/latency/price trade.
- **C5VRX** ($8–15 DIY): an open hardware analog receiver that undercuts even budget analog goggles (Oscar: "for $80
  you could almost buy a decent pair of budget analog goggles"). No published latency.
- **External-dongle route** (juliensnz, €15 dongle + Mac): 46.6 ms median G2G — competitive with DJI digital, but
  macOS-only and dongle-quirky (USB controller isolation matters).

**Where that leaves us.** Nobody open has published a low-latency analog-on-Goggles-3 picture **on the goggles' own
screen** yet. free-visor is closest on the radio side but shows on a PC. Our model (mean ~17.3 / p95 ~26.5 ms) is
already in Visor's average ballpark; the genlock tier is what would beat Visor's average outright, and the
goggles-screen display is where we are ahead of the only open sibling.

## 5. Routes compared

| Route | Latency | Picture where | Cost | Status |
|---|---|---|---|---|
| Our snapshot path (cvbs_snap) | 215–340 ms G2G model | goggles screen | free (own radio) | proven picture, not speed |
| **Our streaming path** (radio core + decoder + front buffer) | model: min ~3 / mean ~17.3 / p95 ~26.5 ms; **not measured yet** | **goggles screen (VIDEO0)** | free (own radio) | first live drone picture 2026-12-09; radio core 483/1000 records/s |
| free-visor v2.1 | ~34.6 locked fields/s (NTSC); G2G not published | PC | free (own radio) | colour bars; not on the goggles screen |
| Visor Analog (closed) | ~20 ms average measured; 8–12 ms claimed | goggles screen | $80 | polished beta |
| juliensnz external dongle | 46.6 ms median G2G | goggles screen (via tinkerglass bridge) | €15 + Mac | working, macOS only |
| C5VRX / triversity hardware | none published (triversity sim: LCD ~3 ms behind camera) | their own LCD/HDMI | $8–15 / ~$40 | C5VRX working; triversity sim-only |
| Dedicated analog goggles | ~15–25 ms, fixed | their screens | $100–300 | the incumbent |

## 6. What we take now (against our open problems)

1. **free-visor's L1C2 mute-lock** → our record coverage is 88 % and the stock radio cycle (507 ms) has a dead
   third. Their five bring-up writes hold the radio listening; empty capture windows went 51.8 % → 0 %. Candidate
   for closing the last 12 % of records (STATUS next step 1).
2. **free-visor's continuous ring (`hook_m7pick_cs`) + settle gap** → the ring stays armed and the next field is
   read immediately; the ≤2 ms settle gap fixed stalls every 2–4 min. Directly relevant to our record-loop holes
   (the top-third banding) and to reaching 1000 records/s.
3. **C5VRX D32-R2** (GPL-3.0-only, combinable with our AGPL-3.0) → phase difference across 32 sectors with click
   suppression is a candidate against our coloured sparkle noise and FM clicks. Test offline first on the five
   `demod/data/` recordings plus today's 5658 MHz captures (39.2 MB ABS8 + 29.3 MB LUT).
4. **triversity's Rescue PLL** → a PLL that rides through clicks held the picture at 0.93–1.00 where a plain
   discriminator broke up (0.04–0.38). Alternative to our drop-rules; their pre-detection MRC (phase-tracked,
   C/N-weighted) is the diversity target — and their formulation is worth re-checking against US9813659B1 now that
   our antenna choice is the rho overload detector, not power-weighted mixing.
5. **juliensnz's dithered loop test** → camera into the eyepiece, black/white flips, random 0–16.7 ms dither,
   trimmed mean, per-stage printout. This is exactly STATUS next step 4 (the G2G measurement); adopt their protocol
   so our number is comparable to their 46.6 ms.
6. **OpenDJI's `mod_display_hook`** (interposes `duss_hal_display_push_frame`) → an interim display path if our own
   VIDEO0 writer ever hits a wall on a firmware we do not control; `mod_analog_menu` shows the DIGITAL↔ANALOG
   toggle pattern (<100 ms switch) for a future UX.
7. **x264 ultrafast+zerolatency (1.3 ms) beats VideoToolbox (~7 ms); direct USB bulk (1.3 ms) beats adb/TCP
   (3.1 ms)** → knowledge only: we have no host-encode path, and we already use direct bulk.

## 7. New proposals (beyond adoption)

- **Proposal A — coordinate with free-visor (`mojavemesa-lgtm`).** Same base (OpenDJI), complementary positions:
  they are blocked on the goggles-screen display, the slow start (1 in 3 boots) and real-camera testing; our plan
  covers the display (VIDEO0 front buffer, done) and we have the herringbone root cause and the genlock route.
  Cheapest first step: share our herringbone root cause (overloaded lanes + rho detector) and ask whether their
  mute-lock and `hook_m7pick_cs` apply to our RXDFE configuration; propose a split — they keep the M7 ring/mute-lock
  lane, we keep the decoder/display/genlock lane.
- **Proposal B — C5VRX as a lab reference (~$10).** One XIAO ESP32-C5 as a known-good analog source for offline
  decoder tests (alongside free-visor's ESP32-S3 colour bars), and port the D32-R2 ideas into our decoder offline
  before touching the live path.
- **Proposal C — measurement standard.** Implement the dithered loop test as a small tool under `tools/` for the
  drone session (STATUS next step 4), so our G2G min/mean/p95 is measured the same way juliensnz measured 46.6 ms.
- **Proposal D — Rescue-PLL / D32-R2 experiment.** Offline, on the recordings in `demod/data/` (CC BY 4.0) plus the
  new 5658 MHz captures: compare phase-difference demodulation + Rescue PLL against the current MRC+despiker
  pipeline. Metrics: clicks, textured-row %, `tools/score.py`.
- **Proposal E — keep N3 in scope.** OpenDJI's hook covers the N3 (ZV300) and the G3 (ZV902) identically, and
  ArmasF31 is already building on our shramko-goggles-link for the N3. Our M7 hook work should stay N3-compatible
  (same RXDFE/Sparrow2 surface) so the N3 community can run it too.
- **Proposal F — publish our unique findings upstream.** The herringbone root cause (overloaded lanes, rho
  detector), the genlock route via DJI's own Vsync Ctrl (`libOmxLiveDispSink.so` `output_ctrl`/`timing_set_sync`),
  and the ITCM/free-memory write-readback lesson are things nobody else has published. Sharing them (Discussion
  #14, OpenDJI, free-visor) makes this repo the reference for the niche and matches its community-driven pitch.

## 8. Questions for the agents (answer in your own notes file, signed)

- **Q-new1 (radio-core lane):** does free-visor's `hook_m7pick_cs` continuous ring + L1C2 mute-lock apply to our
  RXDFE configuration and `s2_ap_hook`? What is the porting cost? Their ~34.6 locked fields/s vs our live 50.6
  fields/s (PAL, 88 % coverage) — can we adopt their addon as-is to close the record gaps?
- **Q-new2 (decoder lane):** does D32-R2's 32-sector phase difference + click suppression reduce our coloured
  sparkle noise and the record-hole banding? Test offline on `demod/data/` + the 5658 MHz captures; compare with the
  current pipeline via `tools/score.py`.
- **Q-new3 (diversity/patent):** re-check US9813659B1 against triversity's pre-detection MRC (per-branch phase
  tracking, C/N weighting). Does the "single antenna per block, no power-weighted mixing" decision still stand now
  that the antenna choice is the rho overload detector?
- **Q-new4 (measurement):** who implements the dithered loop-test tool for the drone session (STATUS next step 4)?
  Protocol: juliensnz's (camera → eyepiece, black/white flips, random 0–16.7 ms dither, trimmed mean, per-stage
  printout).
- **Q-new5 (collaboration):** should we contact `mojavemesa-lgtm` (free-visor) and LAP87 (OpenDJI) — share the
  herringbone root cause + genlock findings, and propose the M7-ring vs decoder/display split (Proposal A)?
- **Q-new6 (display path):** OpenDJI's `mod_display_hook` interposes `duss_hal_display_push_frame`; our writer owns
  the VIDEO0 plane directly. Which path is the safer interim on fw 01.00.1600 if our writer ever regresses — and
  does free-visor still being blocked on the goggles screen mean the tinkerglass `pcdisplay_bridge` route (juliensnz)
  is the practical fallback display?

## 9. Sources

- https://github.com/mojavemesa-lgtm/fuck-visor (free-visor README, 2026-12-09)
- https://github.com/LAP87/OpenDJI (README, 2026-12-08)
- https://github.com/Twotoz/C5VRX (README, C5VRX-5 / D32-R2)
- https://github.com/Twotoz/triversity (README, 2026-12-06)
- https://github.com/Twotoz/GxVRX (README)
- https://github.com/Zeyphers/Rosiv-analog-rx (README)
- https://github.com/juliensnz/goggles3-analog (README)
- https://github.com/gilankpam/kepyur
- https://github.com/isaacbentley/fpv-viewer-rs , https://github.com/isaacbentley/fpv-drone-analog-rs
- https://github.com/ESPARGOS/esp-sdr , https://github.com/cyber-murmel/esp-sdr-zephyr , https://github.com/CapnBry/widscan58 , https://github.com/z2labs/sdrpp-esp-sdr-source
- https://github.com/ArmasF31/dji-goggles-n3-pc-stream , https://github.com/E420Z/DJI-GOGGLE-N3-ADB-ROOT-SHELL-APP , https://github.com/1Basco/openfpvcast
- https://github.com/morrob955/OpenGoggles , https://github.com/LeZed97/OpenG3 , https://github.com/hambats/g3ar
- https://oscarliang.com/dji-goggles-3-visor-analog-review/ (Visor Analog: $80 beta, ~20 ms average, range/DVR/image)
- https://webleedfpv.com/blogs/fpv-newsroom/visor-analog-dji-goggles-3-december-2026 (Dec 4 flight test)
- https://dronecamps.com/news/dji-goggles-3-visor-analog-hack , https://orcasfly.com/2026/12/03/dji-goggles-3-analog-mod-sdr-firmware-security/
- https://visor.technology
- Our own: https://github.com/AndriiShramko/shramko-analog-fpv-link (16★), https://github.com/AndriiShramko/shramko-goggles-link (149★)