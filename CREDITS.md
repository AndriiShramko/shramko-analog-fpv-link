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
