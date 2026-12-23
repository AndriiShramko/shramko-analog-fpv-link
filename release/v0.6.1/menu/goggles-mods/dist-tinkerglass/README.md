# dist-tinkerglass

The tinkerglass bundle that the "Analog in the goggles' own menu" feature installs on DJI Goggles 3 with firmware
01.00.1600. v0.6.1 installs three mods: **analog** (ANALOG as one more aircraft in the stock Select Aircraft menu),
**network** and **screencast** (Screen Cast / LiveView to a PC over tinkerglass' own USB mode).

**Built from source, not a swap (changed from v0.6.0).** v0.4–v0.6.0 took one file (`mods/analog/bin/channels`) from a
local build and put it into an upstream-built, analog-only bundle. v0.6.1 is a full build from source at upstream
commit `90f9dfc` with our patch applied, and it is byte-reproducible.

**Why 90f9dfc:** it contains upstream PR [#190](https://github.com/tinkerglass-org/tinkerglass/pull/190)
("usb: bring back RNDIS and the SD card"), which the Screen Cast / LiveView path needs. tinkerglass' own `tgd` at this
commit refuses an older `boot.rc` from before the new USB layout, so a hybrid of old core and new mods is not possible —
the whole bundle is from this one commit.

**Our change (shramko1), Modified by Andrii Shramko on 2026-12-14:** `tinkerglass-90f9dfc-shramko1-menu-search-nav.patch` in this folder, a git diff of
`mods/analog/channels.c` against `90f9dfc`. In the analog mod's channel list the joystick now moves over the list while
a search runs, OK shows "Searching: OK works when it ends", and after the search the selection stays on the same
channel when the new list has it (or on the All channels row). Upstream draws the previous results for the ~13 s of a
search and drops every key but BACK/EXIT. `mods/analog/channels.c` is byte-identical at `f5042f0` and `90f9dfc`, so this
is the same change this package has carried since v0.5.4.

- **Bundle:** `tinkerglass-0.5.0-dev-90f9dfc-shramko1.zip`, SHA-256 `2835bee65aaefd9d156c448282d31ef7e1736f65df821dd9070e2970eca6e784`, 652874 bytes (see `SHA256SUMS.txt`).
- **Base:** https://github.com/tinkerglass-org/tinkerglass/commit/90f9dfc94f486417ef50e165d5603a19f1b03ce4 (Merge PR #200; contains #190).
- **Contents:** `bundle.json` `schema` 2, `sdk` 1.4.0, version `0.5.0-dev-90f9dfc`. Modules (8): core.display 1.1.0,
  core.hub 1.0.0, core.link 1.1.1, core.menu 1.1.0, core.settings 1.6.0, analog 0.3.2, network 0.3.0, screencast 0.4.0.
  `boot.rc` carries the #190 USB layout `tinkerglass,rndis,mass_storage` (bcdDevice 0x0541).
- **Built with** `./tg dev build --only=analog,network,screencast` (the build carries the named mods and the core).
  Node 24.24.0, pnpm 12.23.0 (corepack), Android NDK **r27b** (`27.1.12297006`, the version upstream pins in
  `docs/dev.md`; NDK r26d fails to compile `device/runtime/tgd/install.c` — `getentropy` needs the Android API 28
  headers r27 ships). Target `aarch64-linux-android28`.
- **Byte-reproducible.** Two independent builds produced the identical zip. The only field the build does not fix is
  `bundle.json` `built`; it is pinned with `SOURCE_DATE_EPOCH=1797552327` (the commit time of 90f9dfc), so `built` is
  `2026-12-18T00:05:27.000Z`. (Upstream's `host/cli/src/build.ts` is patched by one line to honor `SOURCE_DATE_EPOCH`;
  that line is in the shramko1 source tree used for the build. Zip entry times are already fixed by
  `host/core/src/bundle.ts`.) To reproduce: check out `90f9dfc`, apply the patch, set `SOURCE_DATE_EPOCH=1797552327`,
  run the build with NDK r27b, and the SHA-256 above must match.
- **Licence:** AGPL-3.0-or-later; the patch is under the same licence. tinkerglass is by Zuim and is based on toolya
  (https://toolya.dev) and natartos by grom-labs; the analog mod is by MacieGx, the network mod by dmitrii-galantsev,
  the screen-cast mod by rodrigoniebla-cyber.
- **Attribution** (NOTICE section 7(b) of upstream, kept as asked): **toolya — https://toolya.dev**. See
  `NOTICE.tinkerglass` and `../../../NOTICE.md`.
- **The pinned artefact is this zip.** `menu/orchestrator/analog_menu.py` refuses any other zip (its `PINNED_SHA256` is
  the value above, in the code — never read from this folder) and checks every file inside against `bundle.json` before
  it installs. It installs the analog, network and screencast mods (`INSTALL_MODS`).
- Not affiliated with DJI.
