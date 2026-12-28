# dist-tinkerglass

The tinkerglass bundle that "Analog in the goggles' own menu" installs on DJI Goggles 3 with firmware 01.00.1600. It
carries three mods next to the core: **analog** 0.9.0 (ANALOG as one more aircraft in the stock Select Aircraft menu),
**network** 0.3.0 and **screencast** 0.5.0 (Screen Cast / LiveView to a PC).

Screen Cast does not switch the USB mode. Over the USB cable it needs tinkerglass' USB mode, which only `usb-on` turns on.
With Network and Screen Cast both on, anyone who joins the goggles' hotspot sees the live picture, and its default password
is public. What you can do about it: "Screen Cast: who can see your picture" in the README at the top of the package.

- **Bundle:** the zip in this folder. Its name, its SHA-256 and the mod it is built from are in
  `../../orchestrator/bundle_pin.py`, the one place that names them; `SHA256SUMS.txt` here has the same SHA-256.
- **Platform:** <https://github.com/tinkerglass-org/tinkerglass/commit/0274146026e1a9c7ed356454fd2ff2709ceb27d8>
  (merge of #290; SDK 1.6.0).
- **Analog mod:** <https://github.com/tinkerglass-org/tinkerglass-mod-analog>, tag v0.9.0, commit
  `bae86d2436886f311a7defcb132ba024c169c86f`.
- **Built from source by Andrii Shramko on 2026-12-28.** No program in it is changed. Two things differ from a plain
  upstream build, and neither is code: `bundle.json` carries a fixed build time, and the list of screenshots (`images`)
  is left out of the analog mod's `mod.json`, because a local build would put 6.5 MB of pictures on the goggles.

## Why this commit

It is the oldest one that has all four: the SDK ^1.5.0 that analog 0.9.0 asks for, firmware 01.00.1600 of Goggles 3 and
01.00.0900 of Goggles N3 in its contract, the USB layout with RNDIS and the SD card (upstream #190), and radio images
built with the addresses of the goggles they are for (#290). Upstream's own workflow builds analog 0.9.0 with the same
commit. Its USB mode reports bcdDevice 0x0542 (0x0541 in v0.6.1 and v0.7.0) and has no video interface any more.

## Build it yourself

    python -X utf8 release/build_bundle_v0.8.0.py --mod-dir <the mod at v0.9.0> --ndk <NDK r27b> --node <Node 24.24.0> --out <folder>

The script (in the repository) compares the mod and the finished zip with `bundle_pin.py` and writes nothing when one
differs. It checks out the platform commit in a new folder and builds with Android NDK r27b
(`27.1.12297006`), Node 24.24.0, pnpm 12.23.0 and `SOURCE_DATE_EPOCH=1797808452`, the time of the commit. Two builds in
different folders gave the same bytes. Upstream makes one bundle per goggles model since SDK 1.5; the script also
builds the one for Goggles N3 (`zv300`), which this package does not carry or install.

## Checks before anything is installed

`menu/orchestrator/analog_menu.py` refuses any other zip (the SHA-256 is in the code, in `bundle_pin.py`, and is never
read from this folder) and compares every file inside with `bundle.json`. The list of files it installs is the same,
byte for byte, as upstream's own planner makes for this bundle.

## Licence and authors

AGPL-3.0-or-later (`LICENSE.tinkerglass`). tinkerglass is by Zuim and is based on toolya (https://toolya.dev) and
natartos by grom-labs. The analog mod is by MacieGx with yi5, LAP87 and its contributors, the network mod by
dmitrii-galantsev, the screen-cast mod by rodrigoniebla-cyber.

**Attribution** (NOTICE section 7(b) of upstream, kept as asked): **toolya — https://toolya.dev**. See
`NOTICE.tinkerglass` and `../../../NOTICE.md`. Not affiliated with DJI.
