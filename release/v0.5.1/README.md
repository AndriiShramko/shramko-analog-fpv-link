# v0.5.1-alpha: analog in the goggles' own menu (firmware 01.00.1600)

**New in v0.5.1:** no Git Bash needed. `analog_cli.py` runs the same commands with Python and adb, and `analog_menu.ps1` brings both (pinned, checked by SHA-256) on Windows. Shramko Goggles Link runs `analog_cli.py` from its own Analog panel. The code on the goggles' side is the same as v0.5.0.

**Alpha, bench only, never to fly.** DJI Goggles 3 with firmware **01.00.1600**. Close DJI Assistant 2 first, and never
start this while the goggles are updating their firmware.

This release puts **ANALOG** in the goggles' *Select Aircraft* list (*Status > Switch*), next to your DJI air units.
You pick ANALOG or your O4 in the goggles themselves. The engine is [tinkerglass](https://github.com/tinkerglass-org/tinkerglass)
by Zuim with its analog mod by MacieGx (AGPL-3.0-or-later), from the pinned, unmodified bundle in `menu/`.

## Two modes

| | **Temporary: gone after power-off** | **Permanent: stays in the goggles** |
|---|---|---|
| Command | `try`, then `end` | `install`, then `remove` |
| What you get | ANALOG in Select Aircraft until you switch the goggles off | ANALOG in Select Aircraft after every power-on, no PC needed after the install |
| What it writes | tinkerglass in a RAM disk over `/vendor/tinkerglass`; its settings and log in `/data/tinkerglass` | tinkerglass in `/vendor/tinkerglass`, settings in `/data/tinkerglass`, two small start files in `/cache/upgrade_test` (backed up first) |
| After power-off | nothing of it runs or starts; an empty `/vendor/tinkerglass` and `/data/tinkerglass` stay until you run `end` or `remove` | it starts again by itself |
| How to undo | switch the goggles off, then `end`; or `end` at once | `remove`; or `boot-off` to keep it but not start it at power-on |

Both modes set SELinux to permissive until the goggles are switched off; Permanent sets it again at every power-on it
starts at, until `boot-off` or `remove`. Firmware 01.00.1400 has no menu mode: its Temporary mode is
[v0.4.1](../v0.4/README.md), run from a PC. On any other firmware `try`, `install` and `boot-on` refuse and change
nothing, while `status`, `end`, `remove` and `boot-off` still work: the way out never depends on the firmware. Going
back to an older firmware for analog is not needed and not advised.

`install` runs only on clean goggles: it refuses when tinkerglass is already there (a `try`, an install, one you put
there yourself) or when an earlier one left a folder or a start line; `end` or `remove` clears those first. The backup
of the two start files is refused when they already hold a tinkerglass start, and `remove` checks them every time.

## What you need

- Windows 10 or 11: nothing else. `analog_menu.ps1` downloads adb (Google) and an embeddable Python (python.org) once,
  from their official addresses, and checks each against the SHA-256 in `tools.json`.
- Or any computer with Python 3.9 or newer ([python.org](https://www.python.org/downloads/)) and adb
  ([Android platform-tools](https://developer.android.com/tools/releases/platform-tools)) on PATH or in `ANALOG_ADB`:
  run `analog_cli.py`. `analog_menu.sh` (Git Bash, Mac, Linux) still works as in v0.5.0.
- After a power-on the goggles have no adb. The script then runs the Shramko Goggles Link installer from your
  Downloads folder to turn on service mode until power-off (versions 1.6.6 to 1.7.0, checked by SHA-256; download:
  <https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/>). While the Permanent mode runs, adb is there by itself.
- An analog 5.8 GHz camera or drone to look at.

## Run it

Unzip, open PowerShell in `analog-v0.5.1-alpha\v0.5.1`, then:

```powershell
powershell -ExecutionPolicy Bypass -File analog_menu.ps1 status               # read-only
powershell -ExecutionPolicy Bypass -File analog_menu.ps1 try -AcceptRisk      # Temporary
powershell -ExecutionPolicy Bypass -File analog_menu.ps1 end -AcceptRisk
powershell -ExecutionPolicy Bypass -File analog_menu.ps1 install -AcceptRisk  # Permanent
powershell -ExecutionPolicy Bypass -File analog_menu.ps1 remove -AcceptRisk
powershell -ExecutionPolicy Bypass -File analog_menu.ps1 boot-off -AcceptRisk # installed, no start at power-on
powershell -ExecutionPolicy Bypass -File analog_menu.ps1 usb-off -AcceptRisk  # see "tinkerglass' USB mode" below
```

With Python and adb already there: `python analog_cli.py status`, `python analog_cli.py try --accept-risk`, and so
on; `--json` makes the last line one JSON object (what Shramko Goggles Link reads). In Git Bash:
`bash analog_menu.sh <command> --accept-risk` as in v0.5.0.

Then in the goggles: *Status > Switch > ANALOG*, pick the band and channel of your camera. To go back to digital, pick
your O4 in the same list. Each run keeps its log in `runs/`; the Permanent backup goes to
`~/ShramkoGogglesLink/analog-menu-backup/`. `end` refuses on a Permanent install (use `remove`); `try` refuses over a
Permanent install. Right after `end` or `remove` the goggles' screen is black for 3 to 10 seconds while DJI's own
screen restarts, then the stock home comes back by itself.

## tinkerglass' USB mode and Shramko Goggles Link

tinkerglass has its own USB mode for its web app and PC Display: when it is on, the Permanent mode's start at
power-on switches the goggles' USB to tinkerglass' layout (bcdDevice 0x0540, its control and video interfaces next to
ADB). In that layout any program on the PC can also write or delete files on the goggles (all but `/system` and
`/vendor`) through tinkerglass' link, with no pairing, and Shramko Goggles Link stops on such goggles, so the two do
not fight over one USB. **`install` leaves the mode off**: ANALOG stays in Select Aircraft and Goggles Link works with
the goggles. `usb-on` turns it on from the next power-on, `usb-off` turns it off again; neither changes the USB of the
current power-on. `status --json` reports it as `"tinkerglass_usb": {"now": ..., "at_power_on": ...}`.

With the Permanent mode installed, Shramko Goggles Link 1.7.0 takes SELinux and the goggles' screen program for its
own when it starts its PC screen mode. After you use it, switch the goggles off and on: ANALOG then works fully again.
The next Goggles Link leaves both to tinkerglass.

## Checked on real goggles

DJI Goggles 3, firmware 01.00.1600, 13 December 2026. Proof: frames read from the goggles' display, not camera shots.

- **Permanent:** after a power-off and on, the goggles started it by themselves; *Status > Switch > ANALOG* found the
  drone on R1 5658 MHz and showed its picture; picking O4 Air Unit Pro brought the digital link back. `remove` left
  the start files as in the backup.
- **Temporary:** ANALOG was in Select Aircraft while it ran. After a power-off and on, nothing of it ran or started,
  the start files were stock, and the two folders above were there; `end` deleted them. `end` on a running session
  left nothing behind.
- **This package** (the files in this zip, run with `analog_menu.sh`): on one boot `try`, `end`, `install`, the
  refusals over Permanent (`try`, `end`, `install`) and over a running `try` (`install`), and `remove`; after `remove`
  the start files were stock and nothing was left. Then `install`, a power-off and on: Permanent started by itself.
  `remove` on that boot took the start off; the version that ran stays in `/vendor/tinkerglass`, with no start file,
  until the next power-off, and `try` and `install` refuse until then. After the next power-on `remove` clears it. The code in `menu/` is the same that was checked above (Shramko Goggles Link, branch
  `feat/analog-menu-switch`, commit `fcaca3a`; two docstrings have a serial number masked).

## If something goes wrong

These goggles have no recovery partition and no known way to reflash them, so everything here is built to fall back
to the stock DJI menu by itself (tinkerglass `docs/safety.md`, its recovery ladder):

1. If the goggles' program crashes 3 times in 2 minutes, or the start is not healthy within 35 s, the stock menu
   comes back. A `try` that is not healthy is ended at once.
2. After 2 boots in a row that never became healthy, the start at power-on pauses by itself.
3. In tinkerglass' code, tapping BACK again and again from power-on until about 25 s in makes that boot stock DJI
   only. This was not tried on goggles here.
4. With the USB cable: `boot-off` or `remove`.

Nothing is written to `/system`, the bootloader, the boot slot, raw partitions or the radio firmware, and the goggles
are never rebooted by this script. Report what you saw:
<https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/57>.

## Licences

`analog_cli.py`, `analog_menu.ps1`, `analog_menu.sh` and `menu/orchestrator/` are AGPL-3.0-or-later (`LICENSE`). The tinkerglass bundle is
AGPL-3.0-or-later; its source is the commit named in `menu/goggles-mods/dist-tinkerglass/README.md`. See `NOTICE.md`.
DJI is a trademark of its owner. This project is independent and unofficial and is not affiliated with, authorized or
endorsed by DJI.
