# tinkerglass-analog eco-scan, 2026-12-21: the bundle moves to v0.8.1

**Target.** tinkerglass-mod-analog, tag `v0.8.1` = commit `5f036ad2474ec0f4dcc39ba19ee7df42abdf3329` (2026-12-21),
`https://github.com/tinkerglass-org/tinkerglass-mod-analog`. The v0.8.1 commit is the merge of PR #41 (`n3-hook-fix`);
the v0.8.x line carries the Goggles N3 work.

**Previous state.** The bundle (`release/v0.4/source/tinkerglass-analog/`) was at v0.7.0 (`ca6d0a88...`, the
2026-12-19 eco-scan). The maintainer's direction (PR #194) is that improvements reach the pilots by updating the
bundled tinkerglass, not by a standalone port — so the bundle is re-vendored to v0.8.1 rather than ported beside it.

## What v0.8.x adds over v0.7.0

The re-vendor diff (view/ + hook/, v0.7.0 -> v0.8.1): 21 files, +1033 / -267. The headline work:

- **Goggles N3 support** — `hook/n3_scan_slot.h` (new, GPL-3.0-or-later, ported from OpenN3Display v0.4.2
  `sdr/n3_scan_slot.h`, combined under AGPLv3 section 13): deterministic 20 MHz scan-slot selection on Goggles N3
  (e3t_zv300, fw 01.00.0900). `hook/hook.c` includes it, and the v0.8.1 `n3-hook-fix` (PR #41) lands in the N3
  radio hook. Further N3 radio/loader/pacing updates land in the existing units (`hook/hook.c`, `view/load.c`,
  `view/radio.c`, `view/pace.h`).
- **The panel stop path, upstream** — v0.8.x adds `screen_back()` (screen.c) and the `panel` verb (view.c) itself.
  They do what the Shramko patch's `screen_panel()` did: put the panel's default mode back after a killed run, so
  DJI's media service does not crash on 0 Hz. This makes the patch's `screen_panel()`, its `screen.h` declaration
  and its `panel` verb redundant.

## Compatibility with the Shramko patch

The patch shrinks from 5 files to 4. The three pieces v0.8.x now provides upstream — `screen_panel()` (screen.c),
its `screen.h` declaration, and the `panel` verb (view.c) — are dropped from the patch. What remains, unchanged in
spirit: the `sdk/tg_contract.h` `TG_PATH_*` block (the platform `sdk/` is kept; its commit f5042f0 is unchanged
between v0.7.0 and v0.8.1), the `lease_take()`/`lease_give()` no-ops (v0.8.1 still has the same code to wrap), the
`version` verb (now reporting v0.8.1, `5f036ad2`), and the two `scan:allow device-safety` comments in `view/load.c`.
The lease no-op's context is identical to v0.7.0, so that hunk re-applies cleanly. `tinkerglass-shramko.patch` is
regenerated against the v0.8.1 sources (4 files: `sdk/tg_contract.h`, `view/screen.c`, `view/view.c`,
`view/load.c`).

## Licences

The N3 code is GPL-3.0-or-later (OpenN3Display), so the bundle now also carries the upstream `LICENSE.analog-n3`
(GPL-3.0 text) at the bundle root, next to `LICENSE.tinkerglass` (AGPL-3.0-or-later) and `view/LICENSE.OpenDJI`
(MIT). `build_v04.sh`'s header notes the N3 code.

## Line endings

The re-vendor clone checks the sources out with CRLF (`core.autocrlf=true`); the bundle is kept LF (`.gitattributes`
is `* -text`). Every re-vendored `view/` and `hook/` file, and the new `LICENSE.analog-n3`, were normalised to LF
before committing, so the diff carries content only.

## Done here / left for the maintainer

Done: `view/` and `hook/` re-vendored to v0.8.1 (LF), the Shramko patch re-applied and regenerated (4 files),
`LICENSE.analog-n3` added, `PATCHES.md` and `build_v04.sh` pins updated.

Left for the maintainer (owner-rights; NDK r27d is not on this machine, so nothing was rebuilt or run here):

- Rebuild `bin/analog_view`, `bin/radio_hook.bin` and `libshramko_gui.so` with NDK r27d (27.3.13750724) and refresh
  `../SHA256SUMS.txt` and the pins in `../analog_v04.sh`.

## Verification

- `tinkerglass-shramko.patch` -> 4 files, LF, hunks against the v0.8.1 sources.
- No build was run here (no NDK r27d); the maintainer's rebuild is the verification.
