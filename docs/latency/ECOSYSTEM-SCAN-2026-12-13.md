# Ecosystem scan for v0.4 (13 December 2026): OpenDJI, tinkerglass, their forks and neighbours

Goal: v0.4 takes the best working analog pipeline for DJI Goggles 3 that exists in the open and runs it inside our
launcher's safety envelope (goggles lock, service mode through Shramko Goggles Link, restore on every exit, `RESTORED`
check, report zip, volatile only). Everything below was read from the projects' own repositories at the commits named;
nothing of theirs was run on the PC. Numbers are the authors' own unless we say "ours".

Legend: **[M]** measured by the author on a real Goggles 3; **[S]** synthetic or replayed on a PC; **[C]** claim without
a number.

## What we read

| Project | Commit | Licence | Analog path in one line |
|---|---|---|---|
| [tinkerglass-org/tinkerglass](https://github.com/tinkerglass-org/tinkerglass) `mods/analog` | `f5042f0` (13.12) | AGPL-3.0-or-later; OpenDJI-derived files MIT; toolya 7(b) attribution | M7 RAM hook, 8-bit phase at 15.36 MS/s on a spare USB bulk channel, 4-antenna MRC, colour NTSC decoder with a sync flywheel, NV12 into the HAL video plane VIDEO0 with line-synchronous writes and panel timing at 59.94 Hz |
| [LAP87/OpenDJI](https://github.com/LAP87/OpenDJI) `sdr/` | `558e612` (13.12) | MIT | M7 RAM hook; default route `host16` = int16 snapshots of a few ms every 69-129 ms; decoder with chroma; picture into `sdr-canvas.bin`, shown by `mod_sdr_view` preloaded into `dji_glasses` |
| OpenDJI forks (67) | per fork | MIT, AnalG3N GPL | 2 forks ahead on current history (zjywlive, AnalG3N), 6 extra on the old history (SlayMedia, MacieGx, FelipeCris, lustered, syjjx, rachmataditiya) |
| tinkerglass forks (27) | per fork | AGPL | 25 mirrors; lingxin14520 = UI re-skin; m8n6/G3-HDZero = early analog commits + HDZero bench receiver |
| AnalG3N (Codeberg `yi5`) | `58dc75d` (12.12, deprecated) | GPL-3.0-or-later | v10 decoder for int8 FM at 15.36 MS/s (our format), fp16 NEON renderer |
| SkinyShark/djAI | `82a186d` | MIT file, AGPL parts | AnalG3N lineage, hook gap-fill markers, UI-surface blit |
| morrob955/OpenGoggles | `938a80d` | MIT file, GPL/AGPL parts | OpenDJI + AnalG3N, colour killer, persistent boot command |
| instant-picture/GogglesRoot-OpenDJI | `e8fb393` | MIT | prebuilt OpenDJI snapshot + boot command |
| pdrohm/goggles3-analog-sdr | `2d9ecad` | AGPL-3.0 | built on our `wip/stream-lanes` + OpenDJI; field clock, NEON colour |
| mojavemesa-lgtm/fuck-visor | `8ec6c49` | GPL-3.0-or-later | decoder on a PC over USB serial; field flywheel (bars test only) |

## Evidence that matters for the choice

- **tinkerglass** [M]: about 27 ms camera-to-eye on NTSC (240 fps film, one camera; a Skyzone 04X Pro measured 21.5 ms
  with the same camera); colour NTSC at 60 fields/s; 9 min flight on 4 antennas at 20 MHz with no radio restart and at
  most 0.04 % of samples lost per 10 s; 60/60 starts and channel changes. [S] sync flywheel on replayed weak recordings:
  bad fields 23 to 0, lines in the wrong row 16.4 % to 0 (`mods/analog/SYNC.md`). The mod is in `main` and PR previews,
  not in a release; one user report of a working picture (issue #136). Open issue #137: DJI's 2.4 GHz remote radio keeps
  transmitting while analog is on (fix in their open PR #140); our v0.3.1 has the same behaviour.
- **OpenDJI** [M] on Goggles 3 fw 01.00.1400: about 2-16 fields/s, vertical lock 0-50 % of the time, the only live G3
  frame is grey and torn (`findings/sdr/assets/g3-pal-live-5865-2026-12-10.png`). Its "colour, 27 ms" figures are quoted
  from tinkerglass and AnalG3N (`findings/mods-and-ui/analog-ecosystem-and-borrowables.md`). The gap-aware decoder
  code is synthetic only: the daemon never calls `fm_cvbs_set_gap`.
- **AnalG3N v10** [M]: about 52 ms glass-to-glass (240 fps phone, 18 flips), decode 8.0 ms per field.
- **djAI** [M]: about 33 ms at 30 fps phone film (resolution about 16 ms). **OpenGoggles**: 60-90 ms estimate.
  **goggles3-analog-sdr**: 7 ms software only. **fuck-visor**: no goggles display.
- **Ours, v0.3.1** [M]: mono, about 82 % of picture rows refreshed live, occasional horizontally shifted bars, latency
  not measured by the causal gate (30-50 ms model estimate).

## Device writes and root (what we never take)

| Project | Persistent writes | Root |
|---|---|---|
| tinkerglass platform | `/vendor/tinkerglass/**` (install), `/data/tinkerglass/**`, `/cache/upgrade_test/` boot command | DUML ADB enable + one `/dev/mem` write for permissive SELinux; `LD_PRELOAD` into `dji_glasses` |
| tinkerglass analog mod alone | none (radio only in RAM; radio images read from `/vendor/modem_firmware/sparrow2/za530_pro`, calibration read from `/cali/sdr/nvram`) | needs the platform's screen lease (we bypass it, see below) |
| AnalG3N, djAI (option A) | `/vendor/odji`, replaced `gps.default.so` | SELinux permissive |
| OpenGoggles, GogglesRoot, goggles3-analog-sdr | `/cache/upgrade_test` boot command | session root |
| OpenDJI analog | `/data/local/tmp/odji` only | session root over DUML |
| fuck-visor | none | — |

No project writes the bootloader, OTP or the radio's flash (grep for `fastboot flash`, `dd of=`, `/dev/block`, `otp`,
`efuse`, `setprop persist` found none). Prebuilt binaries: tinkerglass and OpenDJI commit none; AnalG3N, djAI,
OpenGoggles, GogglesRoot and goggles3-analog-sdr ship device binaries; OpenGoggles also tracks `adb.exe`.

## Decision table

| # | Piece | Decision | Why |
|---|---|---|---|
| 1 | tinkerglass radio hook `hook/hook.c` + loader `view/load.c` (radio restart with the za530_pro image set, band table, stock restore) | **take as-is**, built from source | the only pipeline with a measured clean colour picture and ~27 ms; `load.c` checks the radio image's start words and refuses on a mismatch, so a firmware difference is caught before anything is written |
| 2 | tinkerglass decoder `view/fm_cvbs_demod.c` (colour NTSC, sync flywheel, click filters, hold lost lines, temporal filter) | **take as-is** | the flywheel is the measured cure for our shifted bars [S]; colour is what v0.3.1 lacks |
| 3 | tinkerglass 4-antenna MRC `view/mrc4.c` + in-hook fast gain | **take as-is** | part of the same pipeline; 9 min flight without a radio restart [M] |
| 4 | tinkerglass screen `view/screen.c`, `pace.h`, `picture.c` (HAL VIDEO0, NV12, lines written 1-2 ms before scan-out, panel at 59.94 Hz) | **adapt** | needs tinkerglass's `core.display` lease inside its preloaded `dji_glasses`; v0.4 builds it with `SHRAMKO_STANDALONE` (no lease, no joystick bar) and adds `analog_view panel` to put the panel's own timing back on the stop path |
| 5 | tinkerglass service, preload, Select Aircraft row, recorder, quick bar | **don't take** | needs `LD_PRELOAD` into `dji_glasses` and the platform runtime; our menu entry is the Goggles Link analog button |
| 6 | tinkerglass platform: DUML root, `/dev/mem` SELinux write, `tgd`, `/vendor` install, boot command | **don't take** | persistence and root: we have service mode through Goggles Link |
| 7 | OpenDJI `host16` snapshot route, `sdr-canvas.bin`, `mod_sdr_view` | **ours is better** | snapshots of a few ms every ~100 ms give 2-16 fields/s on G3 [M]; display needs a preload |
| 8 | OpenDJI `rx_diversity.c`, `center` command | **don't take** | tinkerglass MRC on 4 antennas replaces lane selection |
| 9 | OpenDJI search hold (stock RX duty 35 % to 100 %) | **don't take now** | measured only on fw 1600; the fw 1400 addresses are not reversed: issue for contributors |
| 10 | SlayMedia `s2_addr_guard.h` TX / address guards | **don't take in v0.4** | tinkerglass's hook already refuses TXDFE writes; the guard is a good test idea for later |
| 11 | zjywlive gap re-arm / relock fixes, seqlock canvas, AP8 streamed fields | **don't take** | synthetic only; the tinkerglass flywheel and stream cover the same faults with measurements |
| 12 | AnalG3N v10 decoder, fp16 NEON | **don't take in v0.4** | deprecated, 52 ms measured; the NEON renderer is a CPU idea for later |
| 13 | AnalG3N / djAI / OpenGoggles / GogglesRoot installers (`/vendor/odji`, `gps.default.so`, boot command) | **never** | persistent changes to the goggles |
| 14 | goggles3-analog-sdr field clock, fuck-visor field flywheel | **don't take** | same fault class as row 2; kept as references |
| 15 | our launcher: lock, service mode, SELinux step, restore, `RESTORED` check, report zip, one-click | **ours is better**, keep | none of the others has a tested restore path and a refusal before any change |
| 16 | our ABS8 hook, streaming decoder, VOP plane-0 writer (v0.3.1) | **keep as fallback** | `--engine v03` stays until v0.4 passes the drone test |

Bootloader, OTP and radio firmware: never touched, by any piece we take.

## Licences for v0.4

tinkerglass is AGPL-3.0-or-later like us: the files are taken at commit `f5042f0` with their headers, its `NOTICE`
(including the toolya attribution, AGPL section 7(b)) and `view/LICENSE.OpenDJI` (MIT, LAP87) for the OpenDJI-derived
files. Our changes are marked `SHRAMKO_STANDALONE` in the source and listed in `release/v0.4/source/PATCHES.md`.
