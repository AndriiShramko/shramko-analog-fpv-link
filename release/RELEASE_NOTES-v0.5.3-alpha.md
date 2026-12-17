# Shramko Analog FPV Link v0.5.3-alpha

A fix of v0.5.2-alpha for DJI Goggles 3 on firmware 01.00.1600. Alpha: for the bench and for testing, never fly with it.

## What was broken

When the tinkerglass that analog runs in is gone from the goggles (a Temporary or Try stays only until the goggles are
switched off and leaves its empty folders `/vendor/tinkerglass` and `/data/tinkerglass` behind), `end` and `remove`
clear what is left with the tinkerglass tool from the pinned bundle. v0.5.2 did not take that bundle from `--zip`,
which `analog_cli.py` always passes, but from the folder of the program that ran it. Shramko Goggles Link runs the
package inside its own program, where that bundle is not, so the step failed with "the tinkerglass bundle cannot be
read (No such file or directory)".

## Who was affected

Shramko Goggles Link 1.7.1's analog panel: **Clean up** (state `leftovers`) and **Remove** after a Temporary when the
goggles had been switched off. The same step takes back a failed install or try. Running `analog_menu.ps1`,
`analog_menu.sh` or `analog_cli.py` yourself from the unzipped folder was not affected.

## What changed

- `uninstall` and every removal inside `install` and `try` now use the bundle given with `--zip`.
- With no `--zip`, the bundle is looked up as before, then in the package's own
  `menu/goggles-mods/dist-tinkerglass` when the program's folder does not have it.

Nothing else changed: the commands, their results, the tinkerglass bundle installed on the goggles
(`tinkerglass-0.3.0-dev-f5042f0.zip`, the same as in v0.5.0 to v0.5.2) and what is written on the goggles are as in
v0.5.2-alpha. Its release notes: https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.5.2-alpha

Checked offline: `release/tests/test_analog_cli_v053.py` runs `uninstall` as a frozen program would, with the
leftovers of a Temporary, and fails on v0.5.2's code. Not run on goggles before this release.
