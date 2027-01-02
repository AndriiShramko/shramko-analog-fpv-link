# dist-tinkerglass

The tinkerglass bundle that "Analog in the goggles' own menu" installs on DJI Goggles 3 with firmware 01.00.1600. It
carries three mods next to the core: **analog** 0.11.0 (Analog as one more aircraft in the stock Select Aircraft menu),
**network** 0.3.0 and **screencast** 0.5.0 (Screen Cast / LiveView to a PC).

Screen Cast does not switch the USB mode. Over the USB cable it needs tinkerglass' USB mode, which only `usb-on` turns on.
With Network and Screen Cast both on, anyone who joins the goggles' hotspot sees the live picture, and its default password
is public. What you can do about it: "Screen Cast: who can see your picture" in the README at the top of the package.

- **Bundle:** the zip in this folder. Its name, its SHA-256 and the mod it is built from are in
  `../../orchestrator/bundle_pin.py`, the one place that names them; `SHA256SUMS.txt` here has the same SHA-256.
- **Platform:** <https://github.com/tinkerglass-org/tinkerglass/commit/0274146026e1a9c7ed356454fd2ff2709ceb27d8>
  (merge of #290; SDK 1.6.0).
- **Analog mod:** <https://github.com/tinkerglass-org/tinkerglass-mod-analog>, tag v0.11.0, commit
  `aa861f961c38309f946aae69f21e63e66662eec0`.
- **Built from source, and the analog mod modified by Andrii Shramko between 2026-12-28 and 2026-12-31.** What is changed is the next section. Two
  more things differ from a plain upstream build, and neither is code: `bundle.json` carries a fixed build time, and the list
  of screenshots (`images`) is left out of the analog mod's `mod.json`, because a local build would put 6.5 MB of pictures on
  the goggles.

## What we changed in the analog mod

The core, `network` and `screencast` are upstream's, byte for byte. In the analog mod three programs differ from the same build
without our layer, and the two lists that name them. The build script makes both bundles and stops at any other difference. With
our three features left out (`addon/port.py --features none`) every program comes out as upstream's, byte for byte;
`tests/test_addon.py` builds both and compares. All settings and their defaults are upstream's.

| File in `mods/analog/` | Why it differs (all of it is ours) |
|---|---|
| `analog.so` | DJI's recorder is asked again, for 5 s or until somebody presses, when it does not stop as analog is left |
| `bin/channels` | The joystick works while a search runs |
| `bin/analog_view` | Another program on the goggles can read the decoded picture through the local socket `shramko-fpv-ar-tap` |
| `release.json`, and `bundle.json` of the zip | They name the files above with size and SHA-256, and the mod's capabilities, one line more than upstream's |

The mod's own description in `mod.json` names the local socket, as its last capability.

**The source** is upstream's commit above with `tinkerglass-mod-analog-0.11.0-shramko.patch` from this folder. The same comes from the
folder `addon/` of <https://github.com/AndriiShramko/shramko-analog-fpv-link> at the commit `ADDON_COMMIT` in `bundle_pin.py`. All of it is AGPL-3.0-or-later.

## Why this commit of the platform

Upstream's own workflow of analog 0.11.0 builds with it. It has the SDK ^1.5.0 that analog 0.11.0 asks for (it is 1.6.0),
firmware 01.00.1600 of Goggles 3 in its contract, the USB layout with RNDIS and the SD card (upstream #190), and radio images built
with the addresses of the goggles they are for (#290). Its USB mode reports bcdDevice 0x0542 (0x0541 in v0.6.1 and v0.7.0)
and has no video interface any more.

## Build it yourself

    python -X utf8 release/build_bundle_v0.11.0.py --ndk <NDK r27b> --node <Node 24.24.0> --out <folder>

The script (in the repository, with the folder `addon/` of the commit above) makes the mod tree with `addon/port.py`. A tree you
give it with `--mod-dir` is made a second time and has to be the same. It compares the tree and the finished zip with
`bundle_pin.py` and writes no bundle when one differs. It checks out the platform commit in a new folder and builds with
Android NDK r27b
(`27.1.12297006`), the platform's own SDK 1.6.0 headers (`addon/upstream.json` names the same ones for the add-on's own tests), Node 24.24.0, pnpm 12.23.0 and `SOURCE_DATE_EPOCH=1797808452`, the time of the commit. Two builds in
different folders gave the same bytes. Upstream makes one bundle per goggles model since SDK 1.5; the script also
builds the one for Goggles N3 (`zv300`), which this package does not carry or install.

## Checks before anything is installed

`menu/orchestrator/analog_menu.py` refuses any other zip (the SHA-256 is in the code, in `bundle_pin.py`, and is never
read from this folder) and compares every file inside with `bundle.json`. The list of files it installs is the same,
byte for byte, as upstream's own planner makes for this bundle.

## Licence and authors

AGPL-3.0-or-later (`LICENSE.tinkerglass`). tinkerglass is by Zuim and is based on toolya (https://toolya.dev) and
natartos by grom-labs. The analog mod is by MacieGx with yi5, LAP87 and its contributors, the network mod by
dmitrii-galantsev, the screen-cast mod by rodrigoniebla-cyber. What is new in its versions 0.10.0 and 0.11.0 is from
[MacieGx](https://github.com/MacieGx),
[dmitrii-galantsev](https://github.com/dmitrii-galantsev),
[LeoArs06](https://github.com/LeoArs06), TheHotseat ([MangoLambda](https://github.com/MangoLambda)),
[juliensnz](https://github.com/juliensnz), [Tangzlol-FPV](https://github.com/Tangzlol-FPV), [zuim](https://github.com/zuim), [LAP87](https://github.com/LAP87), [alexmchughdev](https://github.com/alexmchughdev), [stv0g](https://github.com/stv0g), [mishanw](https://github.com/mishanw), [wrexik](https://github.com/wrexik), [Auburn](https://github.com/Auburn) (fpvDROID). The changes above are by Andrii Shramko.

**Attribution** (NOTICE section 7(b) of upstream, kept as asked): **toolya — https://toolya.dev**. See
`NOTICE.tinkerglass`, `THIRD-PARTY-NOTICES.tinkerglass`, `THIRD-PARTY-NOTICES.analog` and `../../../NOTICE.md`. Not affiliated with DJI.
