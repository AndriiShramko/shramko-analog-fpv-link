# v0.11.0-alpha: analog on DJI Goggles 3, DJI Goggles N3 and DJI Goggles 2

**Your analog drone, inside your DJI goggles.** Their own radio picks up its 5.8 GHz picture, in colour, and **Analog** stands in
*Select Aircraft* (*Status > Switch*), next to your DJI air units. You pick Analog or your O4 in the goggles themselves.

This version carries the newest [TinkerGlass analog receiver](https://github.com/tinkerglass-org/tinkerglass-mod-analog), v0.11.0,
and has the same number on purpose: on Goggles 3 it is one and the same receiver, there and here. Our own number before was v0.7.0.

**How to start, on DJI Goggles 3 with firmware 01.00.1600:**
1. Charge the goggles. Close DJI Assistant 2 first, and never start this while the goggles are updating their firmware.
2. Begin with the Temporary mode: `try`, see "Run it". A power-off ends it.
3. In the goggles: *Status > Switch > Analog*, then the band and channel of your camera.
4. Stop a recording first, then leave analog. `end` takes it all down again.

While a command writes, leave the goggles on and connected until you read `OVER`: see "Keep the goggles on while it writes".

**New for Goggles 3 since our v0.7.0, from the TinkerGlass receiver** (v0.7.0 had 0.3.2):
- **All channels on one page.** The menu opens on a grid of bands and channels, at your last channel, and you tune at once.
- **Live Spectrum:** a search that goes on and on and marks the cleanest channel.
- **The antennas in the headband are used too.** The left and the right antenna each come from the fold-out one or the one in
  the headband, whichever adds more.
- **A weak picture is calmer:** less grain and fewer false colours, with softer detail. At the edge of range it tears and jumps less.
- **Fewer false colours with NTSC** on the edges of the flight controller's text and on thin branches.
- **Picture** in the quick bar: brightness, contrast and colour, kept for up to four cameras.
- **Recordings keep every field:** 59.94 a second with NTSC and 50 with PAL. v0.7.0 recorded 29.97 with NTSC. Long ones play
  at the right speed also when single frames were lost on the way.
- **Recording by itself** (`Auto REC`, off until you switch it on): it starts when the picture locks and stops when it has been gone
  for 5 seconds.
- **Two pushes of Back** over the picture are made to start and stop a recording. In our first test a program sent the keys and no recording
  started; a test by hand is next ([#442](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/442)). Use the goggles' Record button: it works.
- **A smaller picture** (`Small`, 1024x768) as one more picture shape.
- **The screen keeps step with the camera** by a small change of its clock.
- **Switched off in analog, then on again:** analog waits until DJI's screen knows its aircraft.
- **The row in Select Aircraft** is now spelled `Analog`.
- **Power save** and **Power off after** are experiments of theirs, and both are off.

**Ours on top, for Goggles 3:**
- **The joystick works while a search runs**, for the ~13 s it takes: over the channels, the tabs and the last results. OK
  tunes when the search has ended, and says so. Then the mark is on the channel you moved it to, or on the best one of the new list.
- **Leaving analog while it records:** if DJI's recorder refuses to stop, it is asked again for 5 seconds, so that the
  recording ends before O4. As soon as you press Record, or DJI starts a recording with the motors, the asking ends.
- **Another program on the goggles can read the picture** while analog is on. See "Another program can read the picture".
- **The commands around it:** a Temporary mode that a power-off ends, a Permanent one with a way back, and checks before
  anything is written.

Everything else in the receiver is theirs, as they released it. What is off in theirs is off here too.

**How this version was checked.** On one pair of DJI Goggles 3, firmware 01.00.1600, 31 December 2026 to 2 January 2027:
- **13 Temporary starts:** every one came up, and after each `end` DJI's screen and radio ran again.
- **With a live drone:** 5 minutes at 59.9 fields a second, 0 lost.
- **Recording works. Stop it before you leave analog:** a recording that is still running at that moment needs a repair before it
  opens. Seen twice: on noise on 1 January, and with a live drone on 2 January.

The rest of this package is checked on a PC. TinkerGlass calls its receiver stable on this firmware, and tested it on the bench and in
flight. What we checked with earlier versions stands under "Checked on real goggles".

**Permanent with this version,** on the same goggles, 2 January 2027: `install` took 51 s, and after a restart of the goggles analog came up
by itself. `remove` took 9 s, and after one more restart the files in `/vendor` equal those from before the install, by SHA-256.

**What comes next,** each a task you can follow or take:
- a recording that closes by itself when you leave analog ([#441](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/441));
- the cause of a crash of DJI's media services, seen once in the 13 starts; that start and its `end` went through ([#440](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/440));
- goggles that answer over USB at every power-on after Screen Cast over the cable ([#443](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/443), and "Screen Cast" below);
- our own measurement of the delay. TinkerGlass filmed about 27 ms from the camera to the eye with its receiver (NTSC, at 240 pictures a
  second, before 18 December 2026).

**New in the commands since v0.7.0:**
- **`end` and `remove` look whether DJI's side is back:** DJI's screen, its radio and its 2.4 GHz service. If one of them does not
  run, the answer is not "done" but `needs_power_cycle`: switch the goggles off and on. `status` says so until they were off.
- **No command is refused because of the battery.** The goggles switch
  themselves off when they need to, so charge them first. Switching the goggles off always ends the Temporary mode.
- **When a `try` or an `end` was cut off, `status` says** whether the goggles' system memory was left open for writing.
- **It says when the goggles must stay on.** See "Keep the goggles on while it writes".
- A Permanent install of v0.7.0 or older is an earlier version of ours (`older_ours`): `remove` it, then install this one.
- **Two goggles on one PC:** `--goggles <name on USB>` (for example `Goggles3-XXXXXXXXXXXXXX`) says which ones to use (with
  `analog_menu.ps1`: the variable `SHRAMKO_GOGGLES`). A Goggles 3 and an Integra report the same serial number to adb, so go by the
  name. When there is any doubt the command refuses and changes nothing.
- **After a session that was cut off the next one starts.** Busy means that a session still works.
- **`SHRAMKO_ADB` names the adb** for every program of the package, as `--adb` and `ANALOG_ADB` do.
- **The same checks everywhere:** `analog_menu.sh` finds Python and hands the command to `analog_cli.py`, which has them all.
- **When something ends half way, the last line says what to do next,** also when the cable came off.

**Goggles N3:** a Try for firmware 01.00.0900 (`models/n3/README.md`). The fix for v0.7.0 is in here: the check now takes what an owner's
goggles really say (issue #73). Use it together with the next Shramko Goggles Link, which has its own part of the fix. What runs on the
goggles is the same as in v0.7.0. We checked it on a PC; the first report of a picture is yours to write, in issue #73. Next for
the N3 is a version made from TinkerGlass' own code, when TinkerGlass releases its platform for it.

**Goggles 2:** a Try (`models/g2/README.md`). The receiver showed live colour NTSC on the OpenDJI maintainer's own Goggles 2 in
December 2026. Here it is checked on a PC, and reports from your Goggles 2 go to issue #75. This version takes over OpenDJI's fix of
a leak of picture memory ([#137](https://github.com/LAP87/OpenDJI/pull/137)).

**Earlier versions, in short:**
- **v0.7.0 (Goggles N3):** the N3 Try starts from the Shramko Goggles Link panel, and everything it writes on an N3 is under
  `/data/local/tmp/odji/`.
- **v0.6.1 (Goggles 3):** Screen Cast and LiveView to a PC. The tinkerglass bundle carries the `network` and `screencast` mods as well
  as `analog`. It is off until you turn it on in the goggles' menu: read "Screen Cast: who can see your picture" below first.
- **v0.6.0:** one package for three goggles. `analog_cli.py` reads the model from the goggles
  (`getprop ro.product.device`) and hands every command to `models/n3/` or `models/g2/`.
  Each model says itself what it can do; a command it cannot do is refused before any change.
  - **N3: Try (gone after power-off), `end`, `pause` and `resume`.** Permanent for the N3 waits for a start file that owners have seen
    go in and out cleanly: on a similar boot path goggles lost their menu or did not start after a reboot, by public reports, so we
    write none on yours. The code is from [analog-n3](https://github.com/TamairNV/analog-n3) (GPL-3.0). Help us get there: issue #73.
  - **Goggles 2: Try and `end`.** The radio chip is brought up from a PC over USB after every power-on (OpenDJI's own bench
    step, which you run yourself after rooting with OpenG2). This module then shows the picture and takes it back down. The
    code is from [OpenDJI](https://github.com/LAP87/OpenDJI) (MIT). Issue #75.
- **v0.5.4:** the joystick moves through the channel list while a search runs.
- **v0.5.3:** `end` and `remove` read the tinkerglass bundle given with `--zip` (the one in this package) when the installed
  tinkerglass is gone, as after a Temporary and a power-off.
- **v0.5.2:**
  - `pause` and `resume` for the Permanent mode: DJI's own screen and O4 now, Analog again later. See "Pause and resume" below.
  - `status` says whether the installed tinkerglass is this package's (`ours`, `ours_reason`) and how its session runs
    (`session`). `install`, `try` and `resume` refuse a tinkerglass this package did not install (`not_ours`) before any change.
  - The backup of the start files and the copy of tinkerglass' tool that `remove` runs live in `/data/shramko-analog`
    (root only, mode 0700). A backup an older version left in `/data/local/tmp/shramko-analog-menu` is only read, never
    changed or deleted.

Everything below is about DJI Goggles 3 with firmware **01.00.1600**.

The tinkerglass that an older version of this package installed has other files than this one, so it counts as an earlier
version's: a Permanent one is reported as `ours` false, `ours_reason` `older_ours` (a running Temporary of theirs, which has no backup, as `other_tinkerglass`), and `install`, `try` and `resume` refuse it before any
change. `remove` (for a Temporary `end`, or a power-off) takes it off; then `install` or `try` puts this one on,
after the power-off that a `remove` of a running Permanent needs anyway (see "Checked on real goggles").

The engine is [tinkerglass](https://github.com/tinkerglass-org/tinkerglass)
by Zuim with its analog mod by MacieGx, network mod by dmitrii-galantsev and screen-cast mod by rodrigoniebla-cyber
(AGPL-3.0-or-later), from the pinned bundle in `menu/`: upstream commit
0274146 with analog 0.11.0 and our add-on, built from source (see `menu/goggles-mods/dist-tinkerglass/README.md`). Who
worked on it: `NOTICE.md`.

## Two modes

| | **Temporary: gone after power-off** | **Permanent: stays in the goggles** |
|---|---|---|
| Command | `try`, then `end` | `install`, then `remove` |
| What you get | Analog in Select Aircraft until you switch the goggles off | Analog in Select Aircraft after every power-on; the PC is for the install alone |
| What it writes | tinkerglass in a RAM disk over `/vendor/tinkerglass`; its settings and log in `/data/tinkerglass` | tinkerglass in `/vendor/tinkerglass`, settings in `/data/tinkerglass`, two small start files in `/cache/upgrade_test` (backed up first, into `/data/shramko-analog` and to this PC) |
| After power-off | nothing of it runs or starts; an empty `/vendor/tinkerglass` and `/data/tinkerglass` stay until you run `end` or `remove` | it starts again by itself |
| How to undo | switch the goggles off, then `end`; or `end` at once | `remove`; or `boot-off` to keep it but not start it at power-on; `pause` for DJI's screen until `resume` or the next power-on |

Both modes set SELinux to permissive until the goggles are switched off; Permanent sets it again at every power-on it
starts at, until `boot-off` or `remove`. Firmware 01.00.1400 has a Temporary mode of its own,
[v0.4.1](../v0.4/README.md), run from a PC. On any other firmware `try`, `install` and `boot-on` refuse and change
nothing, while `status`, `end`, `remove` and `boot-off` start on every firmware. Going back to an older firmware
for analog is not needed and not advised.

One limit of `remove` and `boot-off`: they need SELinux permissive. While Permanent runs it is. When Permanent does not run,
for example after a DJI update, they have to find one address in the goggles' memory first. If they do not find exactly
one, they stop and change nothing. The goggles stay usable: after a DJI update tinkerglass does not start, so you have
DJI's own menu, and its files stay in `/vendor/tinkerglass` until a version of this package that knows the new firmware
removes them. Tell us in issue #57.

`install` runs only on clean goggles: it refuses when tinkerglass is already there (a `try`, an install, one you put
there yourself) or when an earlier one left a folder or a start line; `end` or `remove` clears those first. The backup
of the two start files is refused when they already hold a tinkerglass start, and `remove` checks them every time.

## Keep the goggles on while it writes

`try`, `end`, `install` and `remove` write to the goggles' system memory (`/vendor`) for some seconds. DJI's own start files are in
the same memory. If the goggles lose power just then, these files can be damaged, and such goggles may never start again. We have
not seen this happen. If the goggles still start, DJI Assistant 2 should be able to write their firmware again; we have not tried it on Goggles 3. If they do not start any more,
nobody has shown a way to repair Goggles 3. They keep a second copy of the firmware and may change to it by themselves after a few
failed starts; that was seen once on Goggles 2, not on Goggles 3. So keep them on until you read `OVER`. What to do:

- **A nearly empty battery can switch the goggles off in the middle of a write, so charge them first.**
- **When you read `KEEP THE GOGGLES ON`, do not switch them off and do not unplug them** until you read `OVER`. An `install` says
  it twice, at the beginning and near the end.
- The goggles' screen can be black for some seconds meanwhile. That is normal. Do not switch them off because of it.
- When you read `NOT SURE THAT IT IS OVER`, leave the goggles on and connected for one more minute. Then `status` says whether
  the system memory is still open for writing.

Switching the goggles off always ends the Temporary mode, also when `end` did not go through. Do it only after you have read `OVER`.
When `OVER` did not come (the program was cut off, or it says `NOT SURE`), leave the goggles on and connected for a minute first.

## When the answer is `needs_power_cycle`

Switch the goggles off and on, then run `status`. It means that analog was stopped or removed, and DJI's side was not all as before:

- DJI's screen, its radio or its 2.4 GHz service did not start again in time.
- The Temporary mode had already ended by itself, so nothing had given the radio and the screen back.
- **The analog picture hung and was killed.** The screen's clock then stays as the picture left it, and a video from DJI's Album can
  stop the screen and restart the goggles until they were off and on. The receiver 0.11.0 does the same without our commands:
  whenever analog's picture froze or went black and came back by itself, switch the goggles off and on before you watch a video from
  DJI's Album. The program reads this from the receiver's log, and the receiver empties a long one: after hours in analog it can miss
  it.

`status` goes on saying it until the goggles were off. For that one small file stays in `/data/shramko-analog`; the first command
after the power-on deletes it. What `end` and `remove` always leave on the goggles are two empty folders, `/data/shramko-analog` and `backup` in it.

## What you need

- Windows 10 or 11 is enough. `analog_menu.ps1` downloads adb (Google) and an embeddable Python (python.org) once,
  from their official addresses, and checks each against the SHA-256 in `tools.json`.
- Or any computer with Python 3.9 or newer ([python.org](https://www.python.org/downloads/)) and adb
  ([Android platform-tools](https://developer.android.com/tools/releases/platform-tools)) on PATH, or named with `--adb`,
  `ANALOG_ADB` or `SHRAMKO_ADB` (in this order): run `analog_cli.py`. An adb you name is the only one it uses: when that one does not run, it stops. `analog_menu.sh` (Git Bash, Mac, Linux) takes the same commands and hands them to `analog_cli.py`.
- After a power-on the goggles have no adb. The command then starts Shramko Goggles Link from your Downloads folder, which
  turns on service mode until power-off. **You need Goggles Link 1.10.4 or newer:** older ones do not start beside this version of
  analog. It takes the newest one that is there and checks each by SHA-256: a file it does not know is never started, and from the check until it has ended no other program can change or
  exchange it. The newest version is on
  [the download page](https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/). If Goggles Link is open, close it first.
  The first time on a PC, Windows may ask for permission to set up the USB driver: choose Yes. With no such file the
  command stops with `needs_service_mode` and changes nothing.
- Started this way, Goggles Link turns adb on and reads. Analog, tinkerglass and the goggles' screen program stay as
  they are.
- With Permanent it is the same. adb by itself comes with tinkerglass' USB mode alone (`usb-on`).
- An analog 5.8 GHz camera or drone to look at.

## Run it

Unzip, open PowerShell in `analog-v0.11.0-alpha\v0.11.0`, then:

```powershell
powershell -ExecutionPolicy Bypass -File analog_menu.ps1 status               # read-only
powershell -ExecutionPolicy Bypass -File analog_menu.ps1 try -AcceptRisk      # Temporary
powershell -ExecutionPolicy Bypass -File analog_menu.ps1 end -AcceptRisk
powershell -ExecutionPolicy Bypass -File analog_menu.ps1 install -AcceptRisk  # Permanent
powershell -ExecutionPolicy Bypass -File analog_menu.ps1 remove -AcceptRisk
powershell -ExecutionPolicy Bypass -File analog_menu.ps1 boot-off -AcceptRisk # installed, no start at power-on
powershell -ExecutionPolicy Bypass -File analog_menu.ps1 pause -AcceptRisk    # Permanent: DJI's screen and O4 now
powershell -ExecutionPolicy Bypass -File analog_menu.ps1 resume -AcceptRisk   # Permanent: Analog again
powershell -ExecutionPolicy Bypass -File analog_menu.ps1 usb-off -AcceptRisk  # see "tinkerglass' USB mode" below
```

With Python and adb already there: `python -I analog_cli.py status`, `python -I analog_cli.py try --accept-risk`, and so
on; `--json` makes the last line one JSON object (what Shramko Goggles Link reads). In Git Bash:
`bash analog_menu.sh <command> --accept-risk`.

Then in the goggles: *Status > Switch > Analog*, pick the band and channel of your camera. To go back to digital, pick
your O4 in the same list. The goggles do not go to sleep by themselves in analog and the receiver has no heat limit of its
own, so switch them off when you stop flying. Each run keeps its log in `runs/`; the Permanent backup goes to
`~/ShramkoGogglesLink/analog-menu-backup/`. `end` refuses on a Permanent install (use `remove`); `try` refuses over a
Permanent install. Right after `end` or `remove` the goggles' screen is black for 3 to 10 seconds while DJI's own
screen restarts, then the stock home comes back by itself.

## Pause and resume (Permanent)

`pause` stops tinkerglass' session (`tgd stop`): DJI's own screen program and O4 radio come back within about 30
seconds, and the Analog choice and the start at power-on stay. It checks that DJI's `dji_glasses` and `dji_sdrs_agent`
run again; if one does not, the answer is `needs_power_cycle`: switch the goggles off and on (analog then starts again
at power-on, as before). With nothing running it changes nothing (`was_running: false`).

`resume` starts the session again from this PC and waits up to 75 s for its health check. Such a session lives in
adb's group on the goggles: **it ends when adb restarts on the goggles or their USB layout changes**, and the next
power-on starts analog again as always. `resume` refuses (`o4_armed`) while the analog module last saw an O4
aircraft armed: starting then would make tinkerglass give Analog up for O4. Disarm, switch the goggles off and on.
If a resume is not healthy in time, it stops tinkerglass again, so DJI's screen and O4 run, and the answer says
whether the Analog choice is kept (`mode_kept`).

Both need the Permanent mode; the Temporary one is ended with `end`.

## Screen Cast: who can see your picture

Screen Cast in the goggles' menu starts the picture stream and leaves the USB mode as it is.

- **Over the USB cable** it needs tinkerglass' USB mode. Only `usb-on` turns that on, and it opens more than the picture:
  read the next section first.
- **Over Wi-Fi** you switch on Network, then Screen Cast. The goggles then make a hotspot named `tinkerglass`. Its default
  password is `tinkerglass`, and that is public. While both are on, anyone near you who joins it can watch your live
  picture, with no other password. They can watch only.
- **Silent on USB at the next power-on?** Switch the goggles off and on once more. Seen once with v0.6.1 after Screen Cast over the
  cable; the cause is [#443](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/443).
- **What you can do.** Leave Network off when you do not need it: it is off after an install and after every power-on. Or
  set your own hotspot password, or `Join` with your home Wi-Fi (then everyone on that Wi-Fi can watch). The goggles have
  no keyboard, so names and passwords are set in tinkerglass' web app, over its USB mode: `usb-on`, set it, `usb-off`.

## tinkerglass' USB mode and Shramko Goggles Link

tinkerglass has its own USB mode for its web app and Screen Cast over the cable: when it is on, the Permanent mode's start at
power-on switches the goggles' USB to tinkerglass' layout (bcdDevice 0x0542, its control interfaces next to ADB). In
that layout any program on the PC can also write or delete files on the goggles and run any command there as root
through tinkerglass' link, with no pairing, and Shramko Goggles Link stops on such goggles, so the two do
not fight over one USB. **Only `usb-on` turns the mode on.** `install` turns it off before anything starts, and takes
itself back if it cannot; `boot-on` turns it off too, unless you chose it with `usb-on`, and says what the next power-on
does. So Analog stays in Select Aircraft and Goggles Link works with the goggles. `usb-on` counts from the next power-on,
`usb-off` turns it off again; neither changes the USB of the current power-on. `status --json` reports it as `"tinkerglass_usb": {"now": ..., "at_power_on": ...}`.

With the Permanent mode installed, Shramko Goggles Link 1.7.0 takes SELinux and the goggles' screen program for its
own when it starts its PC screen mode. After you use it, switch the goggles off and on: Analog then works fully again.
Later Goggles Link versions pause tinkerglass first and resume it afterwards.

## What the receiver changes while it runs

All of it is in the goggles' memory, and all of it is gone after a power-off:

- **DJI's radio:** it puts its own small program on the radio, and DJI's radio service and 2.4 GHz service are stopped. So O4
  is off meanwhile. When you leave analog, the radio is loaded with DJI's program again and both services start.
- **The panel's clock:** it is moved a little (at most 250 parts per million), so that the screen keeps step with the
  camera.
- **Memory:** it looks for its own radio buffers in the goggles' free memory. It only reads there.
- **The recorder:** while it records, one instruction in DJI's running recorder is changed, so that every field is kept.

## Another program can read the picture

While analog is on, the receiver offers its decoded picture to one other program on the goggles through a local socket named
`shramko-fpv-ar-tap`. It is made for Shramko FPV AR, and any other program can use it too.

- Only a program that already runs on the goggles, as the same user as the receiver, is let in. Nothing goes out over USB or
  Wi-Fi by this.
- It gets half pictures of 640 by 240 or 288 dots, grey, without colour or sound, as a copy in shared memory. Where the
  goggles' kernel cannot lock that copy against writing, the reader could write into it. It then spoils what it reads itself,
  and your picture stays as it is.
- Any program on the goggles could take that name before the receiver does. So a reader should check who is on the other side.
- One program at a time, and a copy is made while it reads.
- If another program already uses that name, the receiver tries again every 3 seconds until it is free. Your picture goes
  on meanwhile.
- The receiver runs on its own: if the reader hangs or crashes, your picture goes on (tested on a PC).

## Checked on real goggles

**These are checks of earlier versions.** Those of v0.11.0 stand at the top, under "How this version was checked": its receiver and
part of the commands are newer than what was run here.

DJI Goggles 3, firmware 01.00.1600, 30 December 2026, a draft of this package with the receiver 0.9.0: `try`, Analog chosen in
Select Aircraft, left again by the menu, `end`. DJI's screen, its radio and its 2.4 GHz service ran before and after.

DJI Goggles 3, firmware 01.00.1600, 13 December 2026, v0.5.0 and v0.5.1. Proof: frames read from the goggles'
display. The runs of v0.5.2 (`status`, `install`, `pause`, `resume`, `remove`) are in its release notes.

- **Permanent:** after a power-off and on, the goggles started it by themselves; *Status > Switch > Analog* found the
  drone on R1 5658 MHz and showed its picture; picking O4 Air Unit Pro brought the digital link back. `remove` left
  the start files as in the backup.
- **Temporary:** Analog was in Select Aircraft while it ran. After a power-off and on, nothing of it ran or started,
  the start files were stock, and the two folders above were there; `end` deleted them. `end` on a running session
  left nothing behind.
- **The package of that time**, run with `analog_menu.sh`: on one boot `try`, `end`, `install`, the
  refusals over Permanent (`try`, `end`, `install`) and over a running `try` (`install`), and `remove`; after `remove`
  the start files were stock and nothing was left. Then `install`, a power-off and on: Permanent started by itself.
  `remove` on that boot took the start off; the version that ran stays in `/vendor/tinkerglass`, with no start file,
  until the next power-off, and `try` and `install` refuse until then. After the next power-on `remove` clears it. The code in `menu/`
  was the one of Shramko Goggles Link, branch `feat/analog-menu-switch`, commit `fcaca3a`; v0.11.0 changed it (`NOTICE.md`).

## If something goes wrong

If the goggles still start, DJI Assistant 2 should be able to write their firmware again; we have not tried it on Goggles 3. If they do not start any more, nobody has shown a way
to repair Goggles 3 ("Keep the goggles on while it writes" above says more). So everything here is built to fall back
to the stock DJI menu by itself (tinkerglass `docs/safety.md`, its recovery ladder):

1. If the goggles' program crashes 3 times in 2 minutes, or the start is not healthy within 35 s, the stock menu
   comes back. A `try` that is not healthy is ended at once.
2. After 2 boots in a row that never became healthy, the start at power-on pauses by itself. A failure that comes later than
   the health check, about 35 s after the start, does not count: then it starts again at every power-on until you use point 3
   or 4.
3. Tapping BACK again and again from power-on until about 25 s in makes that boot stock DJI only. TinkerGlass checked this
   on goggles (their `docs/safety.md`, "Bypass key at boot").
4. With the USB cable: `boot-off` or `remove`. If `remove` says that the session did not stop, nothing was removed: run
   `boot-off`, switch the goggles off and on, then `remove`.
5. An `install` that was cut off (cable, power, a closed window) does not start at power-on. Leave the goggles on and connected
   for a minute and run `status`. Switch the goggles off and on. Then `remove`, then `install` again.

Nothing is written to `/system`, the bootloader, the boot slot, raw partitions or the radio firmware, and the goggles
are never rebooted by this script.

### With your AI agent

Stuck, or do you want it different? Connect your own AI agent: the box to copy is at
<https://github.com/AndriiShramko/shramko-analog-fpv-link#with-your-ai-agent>. It sees your files, your log (`runs/`) and the
message on your screen; we see what you write to us. So it is usually quicker than a report. Your fix works? Tell your agent
"send it". It shows you everything that becomes public, waits for your yes and opens a pull request. When we take it in, you are
a contributor of the project, under your name. Sending is up to you. Your goggles go on with the official versions, and a
fix gets into them with a new one.

Rather tell a person? Say what you saw: <https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/57>.

## Licences

`analog_cli.py`, `analog_menu.ps1`, `analog_menu.sh` and `menu/orchestrator/` are AGPL-3.0-or-later (`LICENSE`). The tinkerglass bundle is
AGPL-3.0-or-later; its source is the two commits named in `menu/goggles-mods/dist-tinkerglass/README.md` and the patch next to
that file. See `NOTICE.md`.
DJI is a trademark of its owner. This project is independent and unofficial and is not affiliated with, authorized or
endorsed by DJI.
