# Shramko Analog FPV Link v0.5.4-alpha

A fix of v0.5.3-alpha for DJI Goggles 3 on firmware 01.00.1600.

`analog-v0.5.4-alpha.zip` — sha256 `702c6aa5ff2c62fe68883eed7a6f8995dde1024484f4716cfea57c9f4ced18ab`, 1731470 bytes

## What was broken

Over a live analog picture you open the goggles' analog menu (quick bar > Search), see the channels, and cannot move
through the list. While a search runs (about 13 s) the menu showed the list of the last search and ignored every
button but BACK.

## What changed

- The joystick moves over the list while the search runs.
- OK during the search shows "Searching: OK works when it ends".
- After the search the selection stays on the same channel when the new list has it (or on the All channels row).

Only the analog mod's channel menu changed: in the tinkerglass bundle this package installs, now
`tinkerglass-0.3.0-dev-f5042f0-shramko1.zip`, one program (`mods/analog/bin/channels`) is rebuilt from tinkerglass
commit f5042f0 with our patch. Every other file is the one of v0.5.0 to v0.5.3. The patch, the hashes and how it was
built are in the package, `menu/goggles-mods/dist-tinkerglass/`.

## What stays the same

The receiver and the picture, Temporary and Permanent (`try`/`end`, `install`/`remove`), `pause`/`resume`, the start
at power-on and what is written on the goggles are as in v0.5.3-alpha. The CLI contract for Shramko Goggles Link
(`menu-cli/1`: verbs, result fields, codes) is unchanged; `pinned_bundle` still says `0.3.0-dev-f5042f0`, the version
tinkerglass itself reports. Release notes of v0.5.3: https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.5.3-alpha

## Upgrade from v0.5.3

As from any older version of this package. The bundle's files differ, so v0.5.4 installs into its own folder and
takes a tinkerglass that v0.5.3 (or v0.5.0 to v0.5.2) installed for an earlier version's:

- **Permanent:** `status` says `ours` false, `ours_reason` `older_ours`, and `install`, `try` and `resume` refuse with
  `not_ours` before any change. Run `remove` with v0.5.4 (it takes it off and puts back the start files from the
  backup), switch the goggles off and on, then `install`. In Shramko Goggles Link: Remove, then Install.
- **Temporary** of v0.5.3 that still runs: it shows as `older_ours` when a backup of this package is on the goggles
  from an earlier Permanent, otherwise as `other_tinkerglass`. `end` it (v0.5.4's `end` takes it off) or switch the
  goggles off and on, then `try` or `install`.

## Credits

tinkerglass by Zuim and its analog mod by MacieGx (AGPL-3.0-or-later), based on toolya — https://toolya.dev — and
natartos by grom-labs. The bundle in this release is modified (by Andrii Shramko on 2026-12-14); the dated notice is in
`menu/goggles-mods/dist-tinkerglass/README.md` and `NOTICE.tinkerglass`.

## Security

security: items 1–9 OK. The pinned bundle and its SHA-256 are in the program, as before; the only new binary is
built from tinkerglass f5042f0 and the patch shipped next to it, with no build paths inside; nothing new listens,
downloads or runs what comes from the network; consent (`--accept-risk`) and the ways back (`end`, `remove`) are
unchanged.

Checked offline: `release/tests/test_analog_cli_v054.py` (the v0.5.3 cases on v0.5.4, plus checks that only
`channels` differs from the upstream-built bundle and that a v0.5.3 Permanent counts as `older_ours`).

Checked on DJI Goggles 3, firmware 01.00.1600, 14.12.2026, without a drone:
- the new `channels` in a v0.5.3 Temporary: the console path (More > tinkerglass > Mods > Analog FPV > Band and
  channel) and the quick bar path (Search, OK OK): the selection moves during the search, OK shows the note, and after
  the search it stays on R1 or on All channels; BACK closes;
- this zip: `status` over the v0.5.3 Temporary (`older_ours`), `end`, `try` (healthy, the new folder, the new
  `channels` on the goggles), Select Aircraft > ANALOG: the list moves once the first search has rows; no crash,
  `dji_glasses` restarted only by `try`.
The same list over a live picture was checked before the fix with a drone on R1: the joystick moves it once the search
has ended.
