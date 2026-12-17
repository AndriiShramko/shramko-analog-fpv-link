# dist-tinkerglass

The tinkerglass bundle that the "Analog in the goggles' own menu" feature installs on DJI Goggles 3 with firmware 01.00.1600.

- File: `tinkerglass-0.3.0-dev-f5042f0.zip`, SHA-256 `d1f2f30648288a326166c221151be9229c0285ba0a90d32162fd8094b274b454` (see `SHA256SUMS.txt`).
- Source: https://github.com/tinkerglass-org/tinkerglass/commit/f5042f0e659ed44044d432cf1161fec74ce1bbb6, built unmodified with `../tinkerglass/build.sh` (`--mods=analog`; the analog mod is off by default upstream).
- Licence: AGPL-3.0-or-later. The corresponding source is that commit. tinkerglass is by Zuim and is based on toolya and natartos by grom-labs; the analog mod is by MacieGx.
- Attribution (NOTICE section 7(b) of upstream, kept as asked): **toolya — https://toolya.dev**. See `../../NOTICE` and `../../THIRD_PARTY.md`.
- The build is not byte-reproducible (`bundle.json` has a `built` time), so this zip is the pinned artefact. `orchestrator/analog_menu.py` refuses any other zip and checks every file inside against `bundle.json`.
- Not affiliated with DJI.
