# Credits: the open work this project is built on

Shramko Analog FPV Link stands on other people's open work. This page names them in plain words: who they are,
what we use and where it sits here. Licence details are in [THIRD_PARTY.md](THIRD_PARTY.md) and in each release's
`NOTICE.md`.

If you wrote one of these and we described it wrong, or we used your work and left you out, open an issue or write
in [Discussions](https://github.com/AndriiShramko/shramko-analog-fpv-link/discussions). Fixing that comes first.

## What runs on the goggles

| Who | Their project | What we use | Where it is here |
|---|---|---|---|
| [Zuim](https://github.com/zuim) and the [tinkerglass contributors](https://github.com/tinkerglass-org/tinkerglass/graphs/contributors) | [tinkerglass](https://github.com/tinkerglass-org/tinkerglass) (AGPL-3.0-or-later) | On firmware 01.00.1600 both modes run tinkerglass from a pinned bundle (`0.3.0-dev`, commit `f5042f0`), unmodified up to v0.5.3; v0.5.4 adds our patch of the analog mod's channel list ([dist-tinkerglass](release/v0.5.4/menu/goggles-mods/dist-tinkerglass/README.md)). v0.4 builds its radio hook, decoder and display writer from source. | [release/v0.5](release/v0.5/README.md), [v0.4](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md) |
| [MacieGx](https://github.com/MacieGx) | the analog mod for tinkerglass (AGPL-3.0-or-later) | The ANALOG entry in the goggles' own *Select Aircraft* list comes from this mod, in the same pinned bundle. | [release/v0.5](release/v0.5/README.md) |
| [LAP87](https://github.com/LAP87) | [OpenDJI](https://github.com/LAP87/OpenDJI) (MIT) | The way into the goggles' own radio: the volatile hook on the Sparrow2 radio core, and `s2_sdr_daemon` as the base of our patch. | [THIRD_PARTY.md](THIRD_PARTY.md), [`opendji_s2_sdr_daemon_snap.patch`](demod/cvbs_snap/opendji_s2_sdr_daemon_snap.patch) |
| [Zuim](https://github.com/zuim) | the Eyepiece bridge, [natartos PR #5](https://github.com/grom-labs/natartos/pull/5) (AGPL-3.0-or-later) | Ported into our video writer `sdr_plane_out.c`: frames go straight onto the goggles' video plane. | [THIRD_PARTY.md](THIRD_PARTY.md) |
| [grom-labs](https://github.com/grom-labs) | [natartos](https://github.com/grom-labs/natartos) and [toolya](https://toolya.dev) (AGPL-3.0) | natartos is the base the Eyepiece bridge builds on; toolya is our reference for the session root and framebuffer output. | [THIRD_PARTY.md](THIRD_PARTY.md) |
| [0x796935](https://github.com/0x796935) | [AnalG3N](https://github.com/0x796935/AnalG3N) (MIT up to `0df2675`, GPL-3.0-or-later from `2365b05`) | The receiver gain method (re-implemented in v0.2 `rx_gain.py`), the mute-lock words, the slot lock, and the phase-reference and despiker ideas in our decoder. | [THIRD_PARTY.md](THIRD_PARTY.md), [KNOWLEDGE.md](docs/KNOWLEDGE.md#credit) |
| [mojavemesa-lgtm](https://github.com/mojavemesa-lgtm) | [free-visor](https://github.com/mojavemesa-lgtm/fuck-visor) (GPL-3.0-or-later) | The mute-lock words (free-visor and AnalG3N publish the same ones, and they match on our firmware) and the finding about the stock radio's idle scan cycle. | [KNOWLEDGE.md](docs/KNOWLEDGE.md#credit) |
| [MacieGx](https://github.com/MacieGx), [TamairNV](https://github.com/TamairNV), [wrexik](https://github.com/wrexik) and [LAP87](https://github.com/LAP87) | [tinkerglass-mod-analog](https://github.com/tinkerglass-org/tinkerglass-mod-analog) v0.8.1 (AGPL-3.0-or-later, parts GPL-3.0-or-later / MIT) | The N3 analog base in v0.7.0: analog receive on **four** antennas on the N3 (flown on several real N3s). It supersedes the earlier two-antenna [analog-n3](https://github.com/TamairNV/analog-n3) (its author marked it old). We build our binaries from this source; **volatile, receive only**. We have no N3 here — not verified by us, N3 owners fly it. | [release/v0.4](release/v0.4/README.md) (#246) |
| MacieGx with Maciej Wojtasik, Dmitrii Galantsev, Kryštof Šebek, Daniel Martínez Bandera, Steffen Vogel, Benedikt Kleiner and Lars | [tinkerglass-mod-analog](https://github.com/tinkerglass-org/tinkerglass-mod-analog) v0.9.0 (AGPL-3.0-or-later) | The analog receiver in the bundle of v0.8.0 for Goggles 3: the channel matrix, the live spectrum, recording and album, picture timing that follows the camera. We build it from their source with our add-on and the fixes of the next row. | [release/v0.8.0](release/v0.8.0/README.md) |
| [MacieGx](https://github.com/MacieGx) and TheHotseat ([MangoLambda](https://github.com/MangoLambda)) | fixes in [tinkerglass-mod-analog](https://github.com/tinkerglass-org/tinkerglass-mod-analog) after v0.9.0 (AGPL-3.0-or-later) | Taken over as they are for v0.8.0. MacieGx: analog that was on at power-off waits for DJI's screen at the next start (`88b1fb8`, `b966e4a`, `74724da`, `d75c5ed`), and the frame times of long recordings (`ed20b4e`, `d76a018`). TheHotseat: bounds of packed radio frames (`badbb84`). | [dist-tinkerglass](release/v0.8.0/menu/goggles-mods/dist-tinkerglass/README.md) |
| [unRealityWorks](https://github.com/unRealityWorks) | [OpenG2](https://github.com/unRealityWorks/OpenG2) (MIT) | The owner's own root ADB on a Goggles 2 — the way the internal-radio G2 Try reaches the goggle. We never root or downgrade the goggles; this stays the owner's own bench step. | [release/v0.6.0/models/g2](release/v0.6.0/models/g2/NOTICE.md) |

[`addon/`](addon/README.md) adds our own changes to a pinned
[tinkerglass-mod-analog](https://github.com/tinkerglass-org/tinkerglass-mod-analog), now v0.11.0, whose files we do not change. The
receiver is the work of its authors, who are named in [its README](https://github.com/tinkerglass-org/tinkerglass-mod-analog#credits).
What is new in v0.10.0 and v0.11.0 is, by their release notes, from
[dmitrii-galantsev](https://github.com/dmitrii-galantsev), [LeoArs06](https://github.com/LeoArs06),
[MangoLambda](https://github.com/MangoLambda), [juliensnz](https://github.com/juliensnz),
[Tangzlol-FPV](https://github.com/Tangzlol-FPV), [MacieGx](https://github.com/MacieGx),
[zuim](https://github.com/zuim), [LAP87](https://github.com/LAP87), [alexmchughdev](https://github.com/alexmchughdev),
[stv0g](https://github.com/stv0g), [mishanw](https://github.com/mishanw), [wrexik](https://github.com/wrexik) and
[Auburn](https://github.com/Auburn) (fpvDROID), who also gave the ideas behind several of the picture filters.
Fixes that it does not have yet are carried as patches with author and commit in `addon/borrowed/`. There are none now: the seven
we carried on v0.9.0, by [MacieGx](https://github.com/MacieGx) and TheHotseat ([MangoLambda](https://github.com/MangoLambda)), are
all in v0.11.0. `addon/src/far_tap.h` is from our own Shramko FPV AR.

## Ideas and methods we learned from

- [juliensnz/goggles3-analog](https://github.com/juliensnz/goggles3-analog) (AGPL-3.0): the closed-loop flip test
  with dither; its field-end variant is in [`rig_analyze.py`](docs/latency/tools/rig_analyze.py).
- [fpvDROID](https://github.com/Auburn/fpvDROID) and kepyur: writing lines into the front buffer as they are
  decoded. Ideas only, no code.
- [tinkerglass](https://github.com/tinkerglass-org/tinkerglass) `pcdisplay_bridge` and
  [eyepiece-pc](https://github.com/tinkerglass-org/eyepiece-pc): descriptor and stride rules, `timing_set`, the
  never-queue rule.
- [ggurov/dji-goggles3-display-unit](https://github.com/ggurov/dji-goggles3-display-unit): Goggles 3 internals
  (no licence file, so facts only).
- [Ammaar-Alam/goggles-bridge](https://github.com/Ammaar-Alam/goggles-bridge): DJI USB video-input research.
- [djAI](https://github.com/SkinyShark/djAI), [goggles3-analog-sdr](https://github.com/pdrohm/goggles3-analog-sdr),
  [OpenGoggles](https://github.com/morrob955/OpenGoggles) and
  [Rosiv-analog-rx](https://github.com/Zeyphers/Rosiv-analog-rx): compared point by point in
  [DECODE-DISPLAY-COMPARE.md](docs/latency/DECODE-DISPLAY-COMPARE.md).
- SDRangel, sigutils, SDR++, ld-decode, RGBtoHDMI, OSSC, HDZero, liquid-dsp, dump978 and more: the full survey and
  what each one taught us is in [PRIOR-ART.md](docs/latency/PRIOR-ART.md).
- [nitinbngowda/OpenN3Display](https://github.com/nitinbngowda/OpenN3Display) (GPL-3.0-or-later, `main`/`dev` —
  **not** its PolyForm Strict v0.4.x tags): N3 analog reception research. The N3 base in v0.7.0 is
  tinkerglass-mod-analog v0.8.1, **not** OpenN3Display: its `main`/v0.6.3 drops four antennas to one on some N3s
  ([#62](https://github.com/nitinbngowda/OpenN3Display/issues/62)), fixed only in `dev`. From OpenN3Display we take
  only what v0.8.1 lacks, each item checked against `dev`. Studied / prior-art; not verified by us.
- [E420Z/DJI-GOGGLE-N3-ADB-ROOT-SHELL-APP](https://github.com/E420Z/DJI-GOGGLE-N3-ADB-ROOT-SHELL-APP) (AGPL-3.0):
  the measured finding that the N3 video plane runs at 60 Hz during 60 fps video (from its dmesg), and the
  LCDC-writeback path. Facts and measurements only, no code.

## In the folder `ar-gates/`

Virtual race gates, a separate program beside the analog one. The whole list, with what was taken and where it sits: [ar-gates/CREDITS.md](ar-gates/CREDITS.md).

| Who | Their project | What we use | Where it is here |
|---|---|---|---|
| [Quintin-Online](https://github.com/Quintin-Online) | [WhoopGates](https://github.com/Quintin-Online/tinkerglass-mod-whoopgates) (AGPL-3.0-or-later) | The drawing of the gates and the way onto the display: our `tube.c` and `plane.c` are made from its files. | `ar-gates/goggles/` |
| [Saqoosha](https://github.com/Saqoosha) | [ghostline](https://github.com/Saqoosha/ghostline) (MIT) | The program that finds the camera's place in live video, changed. | `ar-gates/tracker/ghostline/` |
| [juliensnz](https://github.com/juliensnz) | [OverLap](https://github.com/juliensnz/tinkerglass-mod-overlap) (AGPL-3.0-or-later) | Through WhoopGates: the display part comes after its `pane.c`. | `ar-gates/goggles/layer/plane.c` |
| [Benedikt Kleiner](https://github.com/bkleiner) | [fpvOS for tinkerglass](https://github.com/bkleiner/tinkerglass-mod-fpvos) (AGPL-3.0-or-later) | How the goggles' 2D engine is called. | `ar-gates/goggles/c2d/engine.c` |

## How we credit

- The author and the project are named here, in the file we wrote from their work, and in the release notes of the
  version that ships it.
- Code we copy keeps its licence header and copyright. When we port someone's code, the commit carries a
  `Co-authored-by:` line for them.
- An idea we re-implement from a description gets a line here and in the file.
- From a project with no licence, or one whose licence does not combine with ours, we take facts and ideas only.

## Your work and this project

- If you work on one of these projects, please keep sending your work there. When we move to a newer tinkerglass,
  the release notes name the authors of what it brings.
- If you would also like to work on the parts that exist only here (the Windows starter, the temporary mode, our
  streaming decoder, the latency tools), the tasks are in the [contributor guide](docs/contribute/README.md), with
  pages for [OpenIPC and digital FPV developers](docs/contribute/for-openipc-digital-fpv.md) and
  [SDR and DSP people](docs/contribute/for-sdr-dsp.md). Your commits stay yours.
- If this project is useful to you, a ⭐ on GitHub helps other pilots and developers find it.
