# dist-tinkerglass

The tinkerglass bundle that the "Analog in the goggles' own menu" feature installs on DJI Goggles 3 with firmware 01.00.1600.

**Modified by Andrii Shramko on 2026-12-14:** this is a modified tinkerglass, not an upstream build. In the analog
mod's channel list (`mods/analog/channels.c`) the joystick now moves over the list while a search runs, OK shows
"Searching: OK works when it ends", and after the search the selection stays on the same channel when the new list has
it (or on the All channels row). Upstream draws the previous results for the ~13 s of a search and drops every key but BACK/EXIT.

- File: `tinkerglass-0.3.0-dev-f5042f0-shramko1.zip`, SHA-256 `4f049007ebab28a5826888c52ba6e8024e444d2ac160fc4fd07f37225f2031ad`, 1608832 bytes (see `SHA256SUMS.txt`).
- Base: https://github.com/tinkerglass-org/tinkerglass/commit/f5042f0e659ed44044d432cf1161fec74ce1bbb6 with `--mods=analog` (the analog mod is off by default upstream).
- The change: `tinkerglass-f5042f0-shramko1-menu-search-nav.patch` in this folder, a git diff of `mods/analog/channels.c` against that commit. The corresponding source is that commit with this patch applied.
- What differs from the upstream-built bundle `tinkerglass-0.3.0-dev-f5042f0.zip` (SHA-256 `d1f2f30648288a326166c221151be9229c0285ba0a90d32162fd8094b274b454`, the one in v0.5.0 to v0.5.3): only `files/mods/analog/bin/channels` and its entry in `bundle.json`. That file was SHA-256 `ef8eb69f04b25d96b0438543c02f68421c9b951746895e6bfcbbbbeed7e00aa4` (80400 bytes) and is now `4043d9bbc3818c3ab5174e173ba01cd7c66a656340446b0c1bfae8529847a012` (81984 bytes). Every other file in the zip is byte-identical, including the rest of `bundle.json` (its version `0.3.0-dev-f5042f0` and its `built` time).
- How it was built (locally): tinkerglass f5042f0 with the patch applied, `node --experimental-transform-types host/cli/src/main.ts dev build` (Node 22.13) with Android NDK r26d. Only `mods/analog/bin/channels` was taken from that build and put into the upstream-built bundle, with its new SHA-256 and size in `bundle.json`. The rest of that build was not used, because the upstream-built bundle was made with NDK r27d.
- Licence: AGPL-3.0-or-later; the patch is under the same licence. tinkerglass is by Zuim and is based on toolya and natartos by grom-labs; the analog mod is by MacieGx.
- Attribution (NOTICE section 7(b) of upstream, kept as asked): **toolya — https://toolya.dev**. See `NOTICE.tinkerglass` and `../../../NOTICE.md`.
- The build is not byte-reproducible (`bundle.json` has a `built` time), so this zip is the pinned artefact. `menu/orchestrator/analog_menu.py` refuses any other zip and checks every file inside against `bundle.json`.
- Not affiliated with DJI.
