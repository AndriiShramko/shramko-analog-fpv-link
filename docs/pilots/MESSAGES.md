# What every message means, and what to do

**Do not want to search here yourself?** [Connect your own AI agent](../../README.md#with-your-ai-agent): it reads this page and your log, and tells you what to do.

A plain-language guide to the lines the project's packages print, for pilots who are not reading the code. Find the
package you ran:

| You ran | Goggles firmware | Section |
|---|---|---|
| `analog_menu.ps1`, `analog_cli.py` or `analog_menu.sh` (the menu package: `try`, `install`, `pause`, `resume`, `remove`, ...) | 01.00.1600 | [The menu package (v0.6.0)](#the-menu-package-v060-firmware-01001600) |
| `START-HERE-WINDOWS.cmd` (the one-click package) | 01.00.1400 | [The one-click package (v0.4.2)](#the-one-click-package-v042-firmware-01001400) |
| `analog_start.sh` / `analog_stop.sh` | 01.00.1400 | [The start script (v0.3.1)](#the-start-script-v031-analog_startsh) |

Every message is quoted from the code. Where part of a line changes from run to run (a folder, a number, a file
name), it is shown as `<like this>`, and `...` stands for text left out. After each message, the file it comes from
is in brackets.

---

## The menu package (v0.6.0, firmware 01.00.1600)

These are the lines of [release/v0.6.0](../../release/v0.6.0/README.md), the version the
[signed list](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/channel/analog-channel.json) recommends for
01.00.1600 (Shramko Goggles Link 1.7.1 or newer runs the same version from its Analog panel). v0.5.2 to v0.5.4 print
the same lines on Goggles 3, with their own version number and one small difference, named below. There are three ways
to run it, and they print a little differently:

- **`analog_menu.ps1`** (Windows): it gets adb and Python once, then runs `analog_cli.py`. You see its own few lines
  and then everything `analog_cli.py` prints.
- **`analog_cli.py`** (any computer with Python and adb): the main program. Its lines start with the time
  (`12:34:56 ...`), and the last line is `DONE: ...` or `STOPPED: ...` (a mistyped command or option prints only its
  error; with `--json` the last line is one JSON object, for programs).
- **`analog_menu.sh`** (Git Bash, Mac, Linux): it does the same checks itself. Its last line is `DONE: <command>`,
  `REFUSED: <reason>` (one of its own checks; nothing was changed) or `FAILED: <command> (exit <n>); the log is
  <folder>/run.txt`: `analog_menu.py` stopped, and the line just above says why (exit 3 there means it refused before
  any change).

All three hand the work on the goggles to `menu/orchestrator/analog_menu.py`, and its lines appear in the same
window. They are listed here too, because they are the ones that say why a command stopped.

**How to read the end of a run** (`analog_cli.py`, also through `analog_menu.ps1`):

| What you see | Meaning | Exit code |
|---|---|---|
| `DONE: <text>` | the command did what `<text>` says | 0 |
| `REFUSED: <reason>`, then `STOPPED: <reason>` | it stopped **before changing anything** on the goggles | 3 |
| `FAILED: <reason>`, then `STOPPED: <reason>` | it did not finish. It may have stopped before any change (the reason then ends `nothing was changed`) or partway: read the reason, it says what to do | 1 |
| `STOPPED: cannot create the run folder <folder> (<reason>)` | it could not make its log folder on this PC | 1 |
| `STOPPED: <command> changes the goggles: read README.md, then add --accept-risk` | you left out `--accept-risk` (`-AcceptRisk` in PowerShell) | 2 |
| `usage: analog_cli.py ...` and `analog_cli.py: error: ...`, or one short line about an option, such as `--label: 1 to 40 of A-Z a-z 0-9 . _ -` | a typo in the command word or an option (for example `--accept-risk`) | 64 |

Each run keeps its log in its own folder, `runs/<date>-<time>-<command>` next to the scripts (`timeline.txt`, with
`result.json` from `analog_cli.py` or `run.txt` from `analog_menu.sh`). Attach that folder's files when you report a problem on
[issue #57](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/57), the address the package itself
names.

### 1. A good run, in order

**The start of every command**

- `Downloading once: <what> from <address>` (`analog_menu.ps1`): the first time on this PC it downloads adb (from
  Google) or Python (from python.org) and checks it against the SHA-256 in `tools.json`. Wait; later runs skip this.
- `Shramko Analog FPV Link v0.6.0-alpha: <command> (run folder <folder>)` (`analog_cli.py`, `analog_menu.sh`): the
  run has started; its log goes to `<folder>`.
- `Shramko Goggles Link: turning on service mode until the goggles are switched off (up to 10 min)`
  (`analog_cli.py`), or `Shramko Goggles Link: turning on service mode, until the goggles are switched off (up to 10
  min; follow its window if it asks)` (`analog_menu.sh`): adb could not see the goggles, which is normal after a
  power-on, so the Shramko Goggles Link installer from your Downloads runs to turn service mode on. **Do:** wait, and
  follow its window if it asks you something.
- `running: analog_menu.py <command>` (`analog_cli.py`, `analog_menu.sh`): the checks on the PC passed, and the work
  on the goggles begins. `end` and `remove` show `uninstall` here.
- `SELinux is already permissive (switched since the goggles were powered on).` (`analog_menu.py`): SELinux was
  already switched to permissive earlier in this power-on, so nothing needs doing. The other SELinux lines come from
  the shared SELinux step in `menu/orchestrator/deploy_goggles3.py`. The indented ones are progress. If instead you see
  `SELinux report (read-back mismatch)`, a block of recovery steps, `The goggles stopped answering during setup...`, or
  a final line that starts `SelinuxWriteMismatch:` or `SelinuxNoAnswer:`, stop there. **Do:** switch the goggles off
  and on (that sets SELinux back) and report it with the run folder. That shared block was written for Shramko
  Goggles Link: its `--uninstall` and reflash steps are not for this package, whose way back is `status`, then `end`
  or `remove`.

**`try` (Temporary)**, from `analog_menu.py` unless marked:

- `Stopping the running tinkerglass session...`: only when one was running; it is replaced.
- `Uploading <n> files...`, then `Loading it into the goggles' memory...`, then `Starting...`
- `Waiting for the health check (up to <n> s after the UI starts)...`: the goggles' screen program restarts with
  tinkerglass. Wait.
- `Running until the goggles are switched off: pick ANALOG in Status > Switch.`
- `DONE: ANALOG is in the goggles' Select Aircraft list until you switch the goggles off.` (`analog_cli.py`)
  **Do:** in the goggles open *Status > Switch*, pick *ANALOG*, then the band and channel of your camera.

**`install` (Permanent)**, from `analog_menu.py` unless marked:

- `Backup written to <folder> (<n> trigger file(s), <n> absent)`: the two start files of the goggles were copied to
  this PC first, so that `remove` can check against them later.
- `Uploading <n> files...`, `Installing (atomic swap)...`, `Starting...`, `Waiting for the health check (up to <n> s
  after the UI starts)...`
- `Installed and running; it starts at power-on; its own USB mode is off.`
- `DONE: ANALOG is installed: it is in Select Aircraft after every power-on. tinkerglass' own USB mode is off.`
  (`analog_cli.py`) **Do:** pick *ANALOG* in *Status > Switch*. From now on it is there after every power-on, with no
  PC.

**In the goggles' analog menu** (both modes; the analog mod's `channels` program on the goggles, changed in v0.5.4):

- `Searching: OK works when it ends`: you pressed OK while a channel search runs (quick bar > Search; it takes about
  13 s). The joystick already moves over the list. **Do:** wait for the search to end, then press OK. After the
  search the selection stays on the same channel when the new list has it, otherwise on the All channels row.

**`end` and `remove`**, from `analog_menu.py` unless marked:

- `Removing tinkerglass...` or `Clearing what is left: <what>`: the second one is for a tinkerglass that can no longer
  answer, or for what an earlier one left behind.
- `Nothing is installed.`
- `SELinux stays permissive until the goggles are switched off; switching them off and on sets it back.`
- `DONE: The Temporary mode is ended; nothing of it is left on the goggles.` (`analog_cli.py`, after `end`)
- `DONE: Nothing of ours runs or is left on the goggles.` (`analog_cli.py`), or `nothing of ours runs or is left on
  the goggles` (`analog_menu.sh`): `end` found nothing to end.
- `DONE: Removed: the goggles are back to stock, checked against the backup.` (`analog_cli.py`, after `remove`)
- `DONE: Removed: tinkerglass and its start lines are gone; no backup of this version was there to compare the start
  files with.` (`analog_cli.py`): the same, but the start files could not be compared, because this version of the
  package took no backup on these goggles. Nothing to do.

Right after `end` or `remove` the goggles' screen is black for 3 to 10 seconds while DJI's own screen program
restarts; then the normal home screen comes back by itself.

Notes `remove` may print before it finishes (`analog_menu.py`). They are not errors:

- `<n> version(s) still in use (its USB mode runs until power-off) stay in /vendor/tinkerglass without any start
  file: they never start again, and Remove clears them after the next power-on.` **Do:** switch the goggles off and
  on, then run `remove` once more.
- `No backup to compare <file> with.`: there was no backup to check that start file against.
- `<file> changed since the backup, without any tinkerglass line in it.`: DJI's own program rewrites that file at
  every power-on; a change without a tinkerglass line in it is DJI's, not ours.
- `<file> is missing, though the backup an older version left says it was there.`: an older version's backup is
  only read, never trusted, so this is a note, not an error.

**`pause` and `resume`** (Permanent only), from `analog_menu.py` unless marked:

- `Pausing: tinkerglass stops its apps and gives the screen back to DJI (up to 30 s)...`
- `Paused: DJI's screen and O4 run; the ANALOG choice and the start at power-on stay.`
- `DONE: Paused: the goggles show DJI's own screen and O4 works. The ANALOG choice and the start at power-on stay;
  resume (or the next power-on) starts analog again.` (`analog_cli.py`)
- `Nothing was running: the goggles already show DJI's own screen.` (also as the `DONE:` line): `pause` found
  nothing to stop and changed nothing.
- `Starting tinkerglass from this PC...`, `Waiting for the health check (up to <n> s after the UI starts)...`,
  `Running again: ANALOG is in Select Aircraft.`
- `DONE: Analog runs again: ANALOG is in Select Aircraft.` (`analog_cli.py`). A session started by `resume` ends when
  adb restarts on the goggles or their USB layout changes; the next power-on starts analog again as always.
- `It already runs.`, then `DONE: Analog already runs: ANALOG is in Select Aircraft.` (`analog_cli.py`): there was
  nothing to resume.

**The other commands** (`analog_cli.py`):

- `DONE: It stays installed but does not start at power-on.` (`boot-off`)
- `DONE: It starts at power-on again.` (`boot-on`)
- `DONE: From the next power-on tinkerglass' own USB mode stays off: Shramko Goggles Link works with these goggles,
  and ANALOG stays in Select Aircraft.` (`usb-off`)
- `DONE: From the next power-on tinkerglass' own USB mode is on again (its web app and PC Display use it; any program
  on this PC can then write files on the goggles; Shramko Goggles Link stops on goggles in it).` (`usb-on`)
- `DONE: State of the goggles: <state>.` (`status`, after the full status printed above it). `<state>` is one of the
  words below (`analog_menu.py`).

| State | Meaning | What to do |
|---|---|---|
| `not_installed` | nothing of tinkerglass is on the goggles | `try` or `install` |
| `temporary_until_power_off` | a `try` runs; it stops at power-off, but its empty folders stay until `end` | `end` (now, or after a power-off) |
| `on_at_power_on` | Permanent: it starts at every power-on | nothing; `pause`, `boot-off` or `remove` when you want |
| `installed_not_at_power_on` | Permanent, but it does not start at power-on (after `boot-off`) | `boot-on` to start it at power-on again |
| `turned_off` | installed, but switched off completely | `boot-on` turns it on again |
| `paused_after_failed_starts` | the start at power-on paused itself after starts that never became healthy | report it; `remove` takes it off |
| `firmware_changed` | DJI's firmware changed since the install, so the start is skipped at every power-on | `remove`; then `install` only if the goggles still have 01.00.1600 (on any other firmware it refuses) |
| `leftovers` | nothing runs or starts, but folders or a start line of an earlier tinkerglass are there | `remove` clears them |
| `unknown` | tinkerglass on the goggles gave no usable status | `remove` clears it |

### 2. When something is wrong

#### Before anything is changed (the PC, the package, the command)

- `Usage: analog_menu.ps1 <status|try|end|install|remove|boot-off|boot-on|usb-off|usb-on|pause|resume> [-AcceptRisk]
  [-Json]. Read README.md first.` (`analog_menu.ps1`): the command word is missing or misspelled.
- `unknown argument <X> (see the head of this file)` (`analog_menu.sh`): a typo after the command. A wrong command
  word makes it print the list of commands from the head of the file instead.
- `STOPPED: <reason>` and `Nothing was changed on your goggles. Help: <link to issue #57>` (`analog_menu.ps1`): the
  PowerShell script stopped before it ran anything. The reasons are:
  - `This needs 64-bit Windows 10 or 11.`
  - `A helper program is missing and -Offline is set: <what>`. **Do:** run it once without `-Offline`.
  - `The download failed: <reason>`. **Do:** check the internet connection and try again.
  - `The downloaded file does not match the pinned SHA-256 (got <12 characters>); it was thrown away and not used.`
    **Do:** try again later; if it repeats, report it.
  - `adb was not found after unpacking.` or `Python was not found after unpacking.` **Do:** delete the tools folder
    (`%LOCALAPPDATA%\ShramkoAnalogFPVLink\tools` unless you gave `-ToolsDir`) so both are downloaded again; if it
    repeats, report it.
  - `-ExpectDevice: ...`, `-ExpectIncremental: ...`, `-Label: ...`: an option has a wrong value. These three are for
    programs that start the package; you can leave them out.
  - `-GogglesLinkSetup: the path of an existing installer file`: `-GogglesLinkSetup <installer>` names the Shramko
    Goggles Link installer when it is not in Downloads (the PowerShell form of `--ggl-setup`). **Do:** give the full
    path of the `.exe`.
- `STOPPED: <command> changes the goggles: read README.md, then add --accept-risk` (`analog_cli.py`), or a `RISK
  NOTICE.` that ends `If you accept this, run the same command again with --accept-risk at the end.`
  (`analog_menu.sh`): every command except `status` needs you to accept the risk. **Do:** read the README, then run
  the same command with `--accept-risk` (`-AcceptRisk` in PowerShell).
- `--label: 1 to 40 of A-Z a-z 0-9 . _ -`, `--serial: 1 to 64 of A-Z a-z 0-9 . _ : -, not starting with -` (also
  `--expect-device: ...`), `--expect-incremental: 1 to 12 digits` (`analog_cli.py`): an option has a wrong value.
- `cannot create the run folder <folder>` (`analog_cli.py`, `analog_menu.sh`): the PC would not let it make its log
  folder. **Do:** unzip the package to a folder you can write to (for example in Documents) and run it from there.
- `REFUSED: these files differ from the pinned SHA-256: <files>; download the release again` (`analog_cli.py`), or
  `REFUSED: the files of this release differ from SHA256SUMS.txt: download the release again` or `REFUSED:
  menu/goggles-mods/dist-tinkerglass: the tinkerglass zip is not the pinned one` (`analog_menu.sh`): a file of the
  package is changed or damaged, or `analog_cli.py` found a program file that is not part of the package (shown
  with `(not in the package)`). `analog_menu.sh` also says this when the computer has no `sha256sum` tool.
  **Do:** download the release zip again and unzip it into a new, empty folder.
- `REFUSED: another session holds <lock folder> (<who>); if none runs, delete that folder` (`analog_cli.py`,
  `analog_menu.sh`): another run is using these goggles. **Do:** wait for it to end; if none is running, delete that
  folder and start again.
- `REFUSED: DJI Assistant 2 or its DJIService is running: close DJI Assistant 2 first; never start this during a
  firmware update; nothing was changed` (`analog_cli.py`), or `REFUSED: DJI Assistant 2 or its DJIService is running:
  close DJI Assistant 2 first (Shramko Goggles Link would close it, and that can cut a firmware update off)`
  (`analog_menu.sh`). **Do:** close DJI Assistant 2. If it is updating the goggles, let the update finish first.
- `REFUSED: Python 3.9 or newer not found: install it from python.org, or set ANALOG_PY to python.exe` and `REFUSED:
  adb not found: install Android platform-tools and put adb on PATH, or set ANALOG_ADB` (`analog_menu.sh`), or
  `REFUSED: adb does not run (<adb>): install Android platform-tools or pass --adb` (`analog_cli.py`). **Do:** install
  what it names. On Windows, `analog_menu.ps1` gets both by itself.

#### Finding the goggles (service mode and USB)

- `REFUSED: adb does not see the goggles, and no Shramko Goggles Link installer (1.6.6 to 1.7.0) with a known SHA-256
  was found to turn on service mode: download it from <page> into Downloads, or pass --ggl-setup` (`analog_cli.py`),
  or `REFUSED: no adb, and no Shramko Goggles Link installer (1.6.6 to 1.7.0) with a known SHA-256 in Downloads:
  download it from <page> or set ANALOG_GGL_SETUP` (`analog_menu.sh`): after a power-on the goggles need service mode,
  and the installer that turns it on is not in Downloads (or it is a version the package does not know). **Do:**
  download Shramko Goggles Link 1.6.6 to 1.7.0 from the page into Downloads, and start again.
- `REFUSED: Shramko Goggles Link could not turn on service mode (<reason>)` (`analog_cli.py`). **Do:** switch the
  goggles off and on, wait for the DJI picture, and start again.
- `REFUSED: no adb device 3 minutes after Shramko Goggles Link (see <folder>/goggles_link.txt)` (`analog_cli.py`), or
  `... 3 min after ...` (`analog_menu.sh`): service mode did not come up. **Do:** use a USB port on the PC itself
  (not a hub), switch the goggles off and on, wait for the DJI picture, start again. `goggles_link.txt` in the run
  folder has the installer's own report.
- `REFUSED: adb does not see the goggles: turn on service mode first; nothing was started` (`analog_cli.py`): only
  when a program started it with `--no-service-mode`; that program turns service mode on itself. **Do:** press *Check my
  goggles* in the Analog panel again. If it repeats: close DJI Assistant 2 and other programs that use adb, switch the
  goggles off and on, and use a USB port on the PC itself (not a hub).
- `adb does not see the goggles: switch them on, connect the USB cable and try again` (`analog_menu.py`): the goggles
  dropped off USB. **Do:** what it says.
- `REFUSED: more than one adb device: leave only the DJI goggles connected` (`analog_cli.py`), or `... leave only the DJI
  Goggles 3 connected` (`analog_menu.sh`, and `analog_cli.py` up to v0.5.4). **Do:** unplug phones and other Android
  devices.
- `REFUSED: the adb device is not a DJI Goggles 3 (e3t_zv902)` (`analog_cli.py`, `analog_menu.sh`), or `these are not
  DJI Goggles 3 (model <model>); the analog menu is offered for Goggles 3 only; nothing was changed`
  (`analog_menu.py`): these are other goggles, or not goggles at all. `analog_cli.py` also takes DJI Goggles N3 and DJI
  Goggles 2, see [below](#dji-goggles-n3-and-dji-goggles-2-experimental).
- `REFUSED: the adb device has a serial number this program does not pass on: <serial>` (`analog_cli.py`): the one
  device adb sees has an unusual serial number, so it is not taken for the goggles. Nothing was changed. **Do:**
  unplug everything but the DJI Goggles 3 and start again; if it repeats, report it.
- `REFUSED: the adb device is <serial>, not <serial>` and `... not the expected <serial>: nothing was changed`, `...
  the goggles have firmware build <build>, not the expected <build>: nothing was changed` (`analog_cli.py`): a program
  that started the package asked for other goggles than the ones on USB. Nothing was changed.

#### The firmware, the package and the goggles' folders (nothing of analog is changed)

From `analog_menu.py`; `analog_cli.py` shows each one as `REFUSED:` or `FAILED:` and then `STOPPED:`. Some of them
come after SELinux was already set to permissive; that stays until the goggles are switched off.

- `these goggles have firmware 01.00.1400: the goggles' own menu needs 01.00.1600; nothing was changed`: on
  01.00.1400 use the [one-click package](#the-one-click-package-v042-firmware-01001400) instead.
- `this firmware (build <build>, <number>) is not one the goggles' own analog menu supports; nothing was changed`:
  `try`, `install`, `resume`, `boot-on` and `usb-on` refuse on any firmware but 01.00.1600. `status`, `end`, `remove`,
  `pause` and `boot-off` still work, so the way out never depends on the firmware. **Do not** change your firmware
  for this.
- `the tinkerglass bundle is not the pinned one (SHA-256 differs); nothing was changed`, `the tinkerglass bundle
  failed its check (<reason>); nothing was changed`, `the tinkerglass bundle cannot be read (<reason>)`: the
  tinkerglass zip in `menu/` is damaged. **Do:** download the release again. (In v0.5.2 only, Shramko Goggles Link's
  Clean up and Remove could also stop with `the tinkerglass bundle cannot be read` after a Temporary and a power-off;
  v0.5.3 fixed that.)
- `<what> (<folder>): Remove takes it off with its settings, then Install puts ours on; nothing was changed`
  (`install`, `try`, `resume`): the tinkerglass on the goggles is not this package's. `<what>` is one of:
  - `a tinkerglass this package did not install is on these goggles`
  - `tinkerglass with other mods than this package installs is on these goggles`
  - `an earlier version of this package installed tinkerglass on these goggles`
  - `this package's tinkerglass is on these goggles, but without our backup of the start files`

  **Do:** `remove`, then `install`. `remove` also deletes that tinkerglass' own settings. Coming from v0.5.3 or older,
  v0.6.0 sees the earlier tinkerglass this way (its bundle has one file changed): `remove` (or `end`) first, then
  `install` (or `try`). A Permanent install made by v0.5.4 is the same tinkerglass and can stay.
- `tinkerglass is already on these goggles (<state>): End or Remove it first; nothing was changed` (`install`):
  **Do:** `end` a Temporary, `remove` a Permanent, then `install`.
- `an earlier tinkerglass left <what> on these goggles: Remove clears it; nothing was changed` (`install`; it may
  also end `nothing else was changed (SELinux stays permissive until the goggles are switched off)`). **Do:** `remove`,
  then `install`.
- `<file> already holds a tinkerglass start: Remove it first; nothing was changed` (`install`), or `<file> still
  holds a tinkerglass start: Remove it first; nothing else was changed (SELinux stays permissive until the goggles are
  switched off)` (`try`). **Do:** `remove` first.
- `Permanent is installed on these goggles: use it, or Remove it first; nothing was changed` (`try`): Permanent is
  already there. **Do:** pick *ANALOG* in *Status > Switch*, or `remove` it before a `try`.
- `tinkerglass' USB mode still runs on these goggles: switch them off and on first; nothing else was changed (SELinux
  stays permissive until then)` (`try`). **Do:** switch the goggles off and on, then `try` again.
- `REFUSED: the goggles have the Permanent mode (state <state>): use remove to take it off` (`analog_cli.py`,
  `analog_menu.sh`, after `end`): `end` is only for the Temporary mode. **Do:** `remove` (or `pause` for DJI's
  screen now).
- `REFUSED: status failed: <reason>` (`analog_cli.py`, `analog_menu.sh`, after `end`): `end` reads the state first,
  and that read failed. **Do:** switch the goggles off and on and run `end` again.
- `the analog menu is not installed on these goggles: there is nothing to pause; nothing was changed`, `... there is
  nothing to resume; nothing was changed`, and `the analog menu is not installed on these goggles` (`boot-off`,
  `boot-on`, `usb-off`, `usb-on`): nothing to act on.
- `the Temporary mode runs on these goggles: pause is for the Permanent one, End ends the Temporary; nothing was
  changed` and `the Temporary mode runs on these goggles: resume is for the Permanent one; nothing was changed`.
  **Do:** `end` ends a Temporary.
- `it is turned off (boot-never): boot-on turns it on again; nothing was changed` (`resume`). **Do:** `boot-on`.
- `the DJI firmware changed since the install: Remove, then Install; nothing was changed` (`resume`). **Do:**
  `remove`; `install` again only works while the goggles have 01.00.1600. Do not change the firmware for this.
- `an O4 aircraft was armed when analog last looked: starting now would make the goggles forget ANALOG; disarm it,
  then switch the goggles off and on; nothing was changed` (`resume`): starting now would hand ANALOG over to the O4.
  **Do:** disarm the O4 aircraft, switch the goggles off and on (analog starts by itself at power-on).
- `a RAM try is running: switch the goggles off and on first` (`boot-on`). **Do:** what it says.
- `SELinux could not be switched to permissive on these goggles; nothing was changed`. **Do:** switch the goggles off
  and on and try again; if it repeats, report it.
- `the adb shell on these goggles is not root; nothing was changed`, `<folder> is not a folder only root or system can
  write to (<reason>); nothing was changed`, `<folder> is not a folder of root with mode 0700 (<reason>): delete it as
  root, then try again; nothing was changed`, `<path> could not be checked on the goggles (<reason>); nothing was
  changed`: the package's folder on the goggles is not as expected. **Do:** report it with the run folder.
- `the start files in <folder> could not be read; nothing was changed`, `<file> could not be read (<reason>); nothing
  was changed`, `the copy of <file> on the goggles does not match the original; nothing was changed`, `the copy of
  <file> on this PC does not match the goggles; nothing was changed` (`install`): the backup could not be made, so
  nothing was installed. **Do:** switch the goggles off and on and try again; if it repeats, report it.
- `the upload folder <folder> could not be made safely (a symlink or a leftover is in the way): nothing was changed;
  Remove clears leftovers` (`install`, `try`). **Do:** `remove`, then try again.

#### While it starts (`install`, `try`, `resume`)

From `analog_menu.py`. `analog_cli.py` shows these as `FAILED:` and `STOPPED:`, and then reads the state of the
goggles once more.

- `It did not become healthy; taking it back...`, then `the analog menu did not start healthy on the goggles and was
  taken back; they run stock` (`install`): the goggles are back to stock. **Do:** switch them off and on and try once
  more; if it repeats, report it with the run folder.
- `It did not become healthy; ending it...`, then `the temporary analog did not start healthy and was ended; the
  goggles run stock` (`try`): the same for the Temporary mode.
- `the analog menu did not start healthy, and taking it back failed (<reason>): press Check, then Remove` (`install`):
  **Do:** run `status`, then `remove`.
- `tinkerglass did not confirm the RAM install; it was not started and was taken back` (`try`), and `tinkerglass was
  committed but returned no install id; it was not started` (`install`). **Do:** run `status`; if anything is left,
  `end` or `remove` it, then try again.
- `tinkerglass started well but was not settled: <reason>` (`install`). **Do:** report it with the run folder.
- `installed and running, but tinkerglass' own USB mode could not be turned off (<reason>), so it no longer starts at
  power-on: run usb-off, then boot-on`, or `..., nor its start at power-on (<reason>): run usb-off before the next
  power-on` (`install`): ANALOG runs now, but one setting did not take. **Do:** run the commands the line names.
- `tinkerglass on the goggles gave no usable status (<reason>)`, `tgd <step>: no answer (<output>)`, or another error
  text from tinkerglass' own tool (`analog_menu.py`, any command that works on the goggles): tinkerglass did not answer
  as expected. **Do:** run `status`, then `end` (Temporary) or `remove` (anything else); `remove` uses the package's
  own copy of the tool when the installed one is broken. Report it with the run folder.
- `It did not become healthy: stopping it again (review 7)...`, then `it did not become healthy within <n> s and was
  stopped: DJI's screen and O4 run; switch the goggles off and on to start it as at every power-on.` (`resume`). If
  it ends `tinkerglass gave ANALOG up: at the next power-on the goggles start with DJI's O4; pick ANALOG again in
  Select Aircraft.`, the ANALOG choice was lost too. **Do:** switch the goggles off and on; pick *ANALOG* again if the
  line says so.

#### Stopping (`pause`, `resume`) and removing

- `the tinkerglass session did not stop (<reason>): switch the goggles off and on` (`analog_menu.py`). **Do:** what
  it says.
- `paused, but DJI's <program> did not come back within <n> s: switch the goggles off and on (analog starts again at
  power-on as before)` (after `pause`), or `it did not become healthy and was stopped, but DJI's <program> did not
  come back within <n> s: ...` (after `resume`) (`analog_menu.py`; `analog_cli.py` ends with exit code 1 and
  `needs_power_cycle`): tinkerglass stopped, but DJI's screen or radio program did not start again by itself. **Do:**
  switch the goggles off and on.
- `after the removal: <what is left>. Switch the goggles off and on, then press Check, then End or Remove again. The
  copy of the two start files is on this PC in ShramkoGogglesLink/analog-menu-backup.` (`analog_menu.py`): `end` or
  `remove` could not clear everything. **Do:** switch the goggles off and on, run `status`, then `end` or `remove`
  again. If a start file is still wrong, its original is in the backup folder named in the line.

#### Rare: the program itself

- `FAILED: <error>: <details> (report it: <link to issue #57>)` (`analog_cli.py`): an error the program did not
  expect. **Do:** report it with the run folder.
- `analog_menu.py refused its arguments (<n>)`, `analog_menu.py ended with exit code <n>`, `status after the failure
  failed too: <reason>`, `status after <command> failed: <reason>` (`analog_cli.py`): the program could not finish its
  own checks. **Do:** run `status`; report it with the run folder.

#### DJI Goggles N3 and DJI Goggles 2 (experimental)

Since v0.6.0 `analog_cli.py` reads the model from the goggles and hands the command to a separate part for N3 or Goggles
2. The project has not run these parts on such goggles. Their own messages are not listed on this page; the lines around
them (`analog_cli.py`) are:

- `<goggles>: handing <command> to models/<n3 or g2>`: the right part was found and starts. The lines after it that begin
  with `[n3]` or `[g2]` come from that part.
- `REFUSED: analog for <goggles> is not in this package; nothing was changed`: the package has no part for these goggles.
  **Do:** download the release again; if it repeats, report it.
- `<goggles>: <command> did not answer in 900 s; switch the goggles off and on to be sure they are back to stock`. **Do:**
  what it says.
- `<goggles>: models/<n3 or g2> gave no answer (exit <n>)`: that part stopped without saying why. **Do:** report it with
  the run folder.

Reports go to [issue #73](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/73) for N3 and
[issue #75](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/75) for Goggles 2.

---

## The one-click package (v0.4.2, firmware 01.00.1400)

These are the lines of [release/oneclick-v0.4/src](../../release/oneclick-v0.4/README.md): `START-HERE-WINDOWS.cmd`
starts `_oneclick/launcher.ps1` (the first window), which opens a second window, **"status"**, run by
`_oneclick/oneclick_run.sh`. Between its own lines, the status window shows the lines of the start script it runs,
`_app/v0.4/analog_v04.sh` ([release/v0.4](../../release/v0.4/README.md)). That script uses the v0.3.1 pre-flight
(lock, service mode, SELinux, firmware check), so those lines and their refusals are the ones in
[the v0.3.1 part](#before-the-radio-starts-pre-flight-service-mode-selinux-firmware-install); its main lines of its
own are in section 2 below.

### 1. A good run, in order

**The first window** (`launcher.ps1`):

- `SHRAMKO ANALOG FPV LINK v0.4.2-alpha - one-click start`, then two lines about what it is: colour from an analog
  camera in DJI Goggles 3 (firmware 01.00.1400 only), nothing left after a power-off.
- `RISK NOTICE (short; the full texts are SAFETY.md and DISCLAIMER.md in this folder)` and its points, then
  `Type R to read the full texts, YES to accept the risk and go on, anything else to quit`. **Do:** type `R` to open
  SAFETY.md and DISCLAIMER.md, then `YES` **in capital letters** to go on (`yes` in small letters counts as no). Anything else ends with `You did not accept. Nothing was done.
  Closing.` (With `-AcceptRisk` you see `Risk accepted with -AcceptRisk.` instead.)
- `Step 1 of 4: helper programs`: the first time it downloads adb, Python and Git Bash (Git Bash only when Git for
  Windows is not on the PC): `Downloading: <what>`, `From: <address>  (<n> MB, once; please wait)`, `Checksum OK.`,
  `Unpacking Git Bash (a minute or two)...`. Then `adb: ...`, `python: ...` and `bash: ...` name what it found. Later
  runs skip the downloads.
- `Step 2 of 4: Shramko Goggles Link`, then `Using: <installer file>`: the installer it found in Downloads. It is only
  run in a quiet check mode, not installed. `Note: this package was tested with Goggles Link <version>. A newer one
  should work; if the start is refused, tell us in the report.` is a note, not an error.
- `Step 3 of 4: set-up (a minute)`, `DJI goggles seen on USB.`, then `Before you go on:` and its three points
  (goggles on with the DJI picture; drone and analog transmitter ON before the start, NTSC, lowest power, one to
  three metres away; no double-tap while analog runs), and `Press Enter to start`.
- `Step 4 of 4: running (second window)`, with `The channel is searched for.` or `Channel <channel> = <MHz> MHz, no
  search.` (when you started with `-Channel R1`).

**The status window** (`oneclick_run.sh`):

- `ANALOG FPV LINK IS STARTING` and its points: the drone and transmitter must be ON (NTSC); 2 to 3 minutes of
  preparation and channel search; `When a line with the word 'live' appears, look into the goggles: the colour picture
  is coming.`; no double-tap; `TO STOP: press ENTER in this window. (Ctrl+C does the same.)`; the restore takes about
  a minute, do not unplug or close the window.
- When the run ends (you pressed Enter, the time ran out, or it stopped by itself): `How it ended (exit code <n>):`
  and the plain-words ending (section 3).
- `REPORT FOR THE TESTERS: <zip>`, `Please attach it to issue #57 and tell us what camera and transmitter you used and
  what you saw:` and a link. The zip has the logs, with the user name, serial numbers and MAC addresses masked
  (`collect_report.py`).

**Back in the first window** (`launcher.ps1`):

- `The status window has closed (exit code <n>).`, `HOW IT ENDED` and the same `How it ended ...` lines again, then
  `Report for the testers: <zip>` and `Attach it to issue #57 and tell us your camera, transmitter and what you saw:
  <link>`. It names the newest report zip in the runs folder: if the status window said the zip could not be made,
  attach that run folder's files instead.
- `Switch the goggles off and on before you use them with a DJI drone.`, then `Press Enter to close this window`.

The link printed after "issue #57" goes to
[issue #134](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/134), the test report for v0.4.2. Put
your report there.

### 2. The start script's own lines in the status window

From `release/v0.4/analog_v04.sh`, in the order they come:

- `channel search: looking for your transmitter (is the drone on?)`, then `channel search: <channel>, <MHz> MHz
  (estimated <dBm> dBm)`: it found your transmitter. (Skipped when you gave `-Channel`.)
- `NO VIDEO on any channel: is the drone on, with an analog camera and its video transmitter?`: nothing to show; the
  run restores and ends. **Do:** switch the transmitter on before the start; camera analog and NTSC.
- `video plane: free`, or `video plane: DJI still feeds it; waiting up to <n> s. If the goggles show their CAMERA
  VIEW, double-tap them ONCE`: DJI's camera view still holds the screen. **Do:** only while this line waits, and only
  if the goggles show their camera view, double-tap them once. `video plane: free after <n> s` means it worked.
- `radio: restart with the hook (DJI's radio service stops while it runs)`, then `live: <MHz> MHz for <s> s`: the
  picture starts. Look into the goggles; do not double-tap them now.
- `RESTORED: DJI radio firmware and panel back; service mode and SELinux stay until you power the goggles off`: the
  restore after the run went well.
- `RESTORED: stopped before the radio or the screen was touched; there was nothing to put back`: the run stopped
  before it changed anything.
- `!!! NOT FULLY RESTORED: ... - power the goggles off and on (everything v0.4 changes is undone by a reboot)`.
  **Do:** switch the goggles off and on.

### 3. How it ended (the plain-words ending)

`oneclick_run.sh` reads the run's `summary.txt` and prints one of these endings, in the status window and again in
the first window.

- `The goggles are back to normal (DJI digital mode). Service mode stays on until you switch them off.` and `Switch
  the goggles off and on before you use them with a DJI drone.`: the restore went well. It also shows after a run that
  was stopped before the picture started; whether you saw a picture is in the lines above. **Do:** switch the goggles
  off and on before you fly a DJI drone.
- `No video: is the drone on, with an analog camera set to NTSC, one to three metres from the goggles?` and `(If it is
  on and still no picture: is the camera analog, not digital? Set it to NTSC and try again.)` **Do:** what it says;
  switch the transmitter on **before** the start.
- `Close DJI Assistant 2 first. If it is updating your goggles, let the update finish; do not start this during a
  firmware update.`
- `The goggles have a firmware this package does not work with. Only DJI Goggles 3 with firmware 01.00.1400 is
  supported.` and `Please do not update the goggles to try this.` On 01.00.1600 use
  [the menu package](#the-menu-package-v060-firmware-01001600).
- `The device on USB is not a DJI Goggles 3. This package works with Goggles 3 only. Nothing was changed.`
- `More than one device answers on USB (a phone?). Unplug everything except the goggles and start again.`
- `The goggles did not show up after Shramko Goggles Link ran. Switch the goggles off and on, wait for the DJI
  picture,` / `plug the cable into a USB port on the PC itself (not a hub or a dock), and start again.`
- `The goggles were not ready. Wait until you see the DJI screen in them, then start again. If a run was cut off` /
  `before, switch the goggles off and on first.`
- `Shramko Goggles Link was not found. Download its installer once from the page the launcher showed, keep it in
  Downloads, start again.`
- `Shramko Goggles Link did not give the report this start needs. Switch the goggles off and on, wait for the DJI
  picture, start again.`
- `Another run is still marked as active. If none is running, delete the lock folder named in the line above and start
  again.` **Do:** make sure no other status window is open, then delete the lock folder. Its path is in the `REFUSED:
  another session holds ...` line in the status window and in the run's `summary.txt` (the first window does not
  repeat it).
- `A file of this package was changed or damaged. Download the zip again from the release page and extract it
  fresh.`
- `DJI's own picture kept the screen. If the goggles show their camera view, double-tap them once; if they show a blue`
  / `live view, switch them off and on. Then start again.`
- `The radio did not come up in a good state this time. Switch the goggles off and on, then start again;` / `if it
  repeats, tell us in issue #57.`: put that report on issue #134, like the zip.
- `The start was stopped. The reason is in the line that starts with REFUSED:`, followed by up to two `REFUSED:`
  lines: a refusal with no plain words of its own. Refusals about the lock, service mode, SELinux or the firmware are
  in [the v0.3.1 part](#before-the-radio-starts-pre-flight-service-mode-selinux-firmware-install). The others come from
  v0.4's own checks (for example `the goggles copies differ from the pinned sha256`, `radio image set incomplete`,
  `dji_glasses with the GUI library did not start`). **Do:** switch the goggles off and on, start again, and if it
  repeats send the report zip.
- `The run ended in a way this program has no plain words for. Look at summary.txt in the run folder or send the
  report zip.`

After some of these endings one more line says how the restore went:

- `The goggles are back to normal (DJI digital mode). Switch the goggles off and on before you use them with a DJI
  drone.`
- `!!! The goggles may not be fully back to normal. Switch them OFF and ON now: that undoes everything this program
  changed.` **Do:** switch the goggles off and on now. (It can also be the only ending line.)

### 4. When something is wrong in the first window

Every stop in `launcher.ps1` reads `STOPPED: <reason>`, then `Nothing was changed on your goggles. If you need help,
say what this window showed in:` and a link. Then `Press Enter to close this window`, and Windows' own `Press any key
to continue . . .` (from `START-HERE-WINDOWS.cmd`).

- `STOPPED: Close DJI Assistant 2 first. If it is updating your goggles, let the update finish; do not start this
  during a firmware update.` **Do:** close DJI Assistant 2; never during a firmware update.
- `STOPPED: This needs 64-bit Windows 10 or 11.` and `STOPPED: This needs Windows PowerShell 5.1 (it comes with Windows
  10 and 11).`
- `STOPPED: -Minutes must be 0 (that is 60) to 60.`, `STOPPED: -Channel must look like R1 (band letter and number).`,
  `STOPPED: Channel <channel> (<MHz> MHz) is outside what the goggles' radio is used for here (5472 to 5967 MHz).`: a
  wrong `-Minutes` or `-Channel`. **Do:** fix it, or leave it out (the channel is then searched for).
- `STOPPED: The risk was not accepted (-NoPause asks nothing: pass -AcceptRisk).`: started by a program with
  `-NoPause`; it must pass `-AcceptRisk`.
- `STOPPED: The download failed (<reason>). Check your internet connection and try again.`
- `STOPPED: The downloaded file does not match the checksum this package expects (got <a>, want <b>). It was thrown
  away and not used. Try again; if it repeats, a network filter may be changing the file.`
- `STOPPED: A helper program is missing and -Offline is set: <what>`. **Do:** run it once without `-Offline`.
- `STOPPED: adb was not found after unpacking.`, `STOPPED: Python was not found after unpacking.`, `STOPPED: Git Bash
  did not unpack (exit code <n>).`, `STOPPED: Git Bash was not found after unpacking.` **Do:** delete the tools
  folder (`%LOCALAPPDATA%\ShramkoAnalogFPV\tools`, see READ-ME-FIRST.txt) so they are downloaded again; if it repeats,
  report it.
- `The installer of Shramko Goggles Link is needed once: it switches the goggles to service mode.`, then `I open the
  download page now. Save ShramkoGogglesLink-Setup-<version>.exe in your Downloads folder.` and `When the file is in
  Downloads press Enter (or type Q to quit)`. **Do:** download it into Downloads (the page asks for an e-mail address
  first) and press Enter. You do not install it. If it is still missing: `STOPPED: The Shramko Goggles Link installer
  was not found in Downloads.`
- `Ignoring <file>: its SHA-256 is not in this package, so it is not run. Download a current Goggles Link installer
  from the page (an older or damaged file is not used).` and `Note: <file> is not one this package knows (its SHA-256
  is not in tools.json): it is not run.`: that installer file is skipped. **Do:** download a current one. `Going on
  without an installer: that works only if the goggles are in service mode already.` follows when you named such a
  file with `-GogglesLinkSetup`.
- `I cannot see DJI goggles on USB.` and `Switch the goggles on, wait for the DJI picture, plug the USB-C cable into a
  USB port on the PC itself (not a hub).`, then `Press Enter to look again, S to go on anyway, Q to quit`. **Do:**
  what it says, then Enter. (With `-NoPause`: `STOPPED: No DJI goggles were seen on USB.`)
- `The last run did not end cleanly (its window was closed?). Putting the goggles back to normal first...`: the last
  run was cut off, so the launcher restores first. Wait.
- `The status window was closed before the restore. Putting the goggles back to normal now (about a minute)...`:
  wait; do not unplug.
- `  The run finished.`, `  No video: is the drone on, with an analog camera set to NTSC?` or `  The run ended with
  exit code <n>. The report zip below has the logs.`: shown under `HOW IT ENDED` when the status window left no
  plain-words ending.

### 5. When something is wrong in the status window

- `The start did not finish cleanly (exit code <n>). Putting the goggles back to normal now (about a minute).`: the
  start script ended without its own restore, so the status window restores. Wait; do not unplug.
- `(The report zip could not be made. The logs are in <folder>.)`: attach the files from that folder instead.
- `No consent given: start this from START-HERE-WINDOWS.cmd.`: `oneclick_run.sh` was started on its own. **Do:**
  start `START-HERE-WINDOWS.cmd`.
- `Cannot create <folder>`: the runs folder (`%USERPROFILE%\shramko-analog-runs` unless you gave `-RunsDir`) could not
  be made (a full disk, or a `-RunsDir` you cannot write to). From the launcher this usually shows up as a red
  PowerShell error in the first window instead. **Do:** free some space, or give a `-RunsDir` you can write to.

### 6. Stopping by hand

`START-HERE-WINDOWS.cmd -StopOnly` (from READ-ME-FIRST.txt, for when the status window was closed or the PC slept).
It skips the risk notice but still shows `Step 1 of 4: helper programs`, and it can stop with the DJI Assistant 2
line above. Then:

- `Putting the goggles back to normal in a second window...`, and in that window `Putting the goggles back to normal
  (about a minute). Do not unplug and do not close this window.` (`oneclick_run.sh`), then the ending and `Report:
  <zip>`. That window closes by itself when it is done: its ending is kept in `RESULT.txt` in the newest
  `<date>-<time>-stop` folder in `%USERPROFILE%\shramko-analog-runs`.
- `Done (exit code <n>). Switching the goggles off and on also undoes everything.` (`launcher.ps1`). If the exit code
  is not 0, switch the goggles off and on.

---

## The start script (v0.3.1, `analog_start.sh`)

A plain-language guide to the lines `analog_start.sh` and `analog_stop.sh` print, for pilots
who are not reading the shell code. It is built from the v0.3.1 scripts
(`release/v0.3.1/analog_start.sh`, `analog_common.sh`, `analog_stop.sh`) and from a real
`bash analog_start.sh --dry` run, which walks the whole path with canned goggle output and
ends in `RESTORED`.

**How to read the markers.** A line's first word tells you how worried to be:

| Marker | Meaning | Does the run stop? |
|---|---|---|
| (none) | normal progress | no |
| `arm BAD …` | normal — the "arm lottery", the script just tries again | no |
| `!!!` | warning — something is off, but the run keeps going | no |
| `NO …` | the run could not find a transmitter, video or the link | yes |
| `STOP: …` | the radio would not come up well enough | yes (restores first) |
| `REFUSED: …` | a safety/pre-flight check failed before anything was touched | yes |

Everything the script writes is also saved to `summary.txt` in the run folder (its path is the
last line, after `Summary:`). Attach that file when you report a result.

On **any** stop, Ctrl-C, or error, `analog_start.sh` restores by itself (RX gain back to stock,
a plain bring-up, restore ×3, `fast 0`, video plane off). If the window was closed hard, run
`bash analog_stop.sh`. A power-cycle of the goggles also undoes everything the project changes.

---

### 1. A good run, in order

These are the lines of a healthy session, in the order they appear:

- `== Shramko Analog FPV Link v0.3.1-alpha start -> <folder>` — the run started; `<folder>` is where its files go.
- `host: …` — your OS, bash and python versions.
- `release files match SHA256SUMS.txt` — the downloaded files are intact.
- `adb up, DJI Goggles 3 (e3t_zv902), dji_glasses running` — the goggles are in service mode and talking.
- `SELinux: permissive already` **or** `SELinux: one byte write …` + `SELinux: permissive after N checks` — SELinux is set to permissive (volatile, until power-off).
- `firmware: Sparrow2 radio images match 01.00.1400 (8 files)` — the radio firmware is the supported one.
- `goggles: dji_glasses …, crash dumps …, /data: …` — a snapshot of the goggles before work begins.
- `path: ring C … | daemon … | writer --fsync` — which internal path this run uses (ring C is the default, clean one).
- `bring-up N (…) rc=0` — the radio hook loaded (rc=0 is good).
- `words bN: PATCHED` — the mute-lock words took (the radio listens all the time).
- `fast 57000 OK` — the fast tune succeeded.
- `arm check bN: GOOD (records …, covered … %, trk_rejects …)` — the capture is healthy (GOOD = covered ≥ 88 % and trk_rejects < 1000).
- `radio ready: mute-lock ON, arm GOOD after N bring-up(s) …` — the radio is ready.
- `scan N: 68 channels; strongest: R1 5658 MHz -38 dBm; …` — the band scan and the strongest channels found.
- `tune <ch> <MHz>: N video lines in 3 s` — a channel was tuned; more than 2000 lines means real video.
- `RX gain: index 0 (r25 0) set, read-back CH0 0 CH1 0 OK | …` — the receiver gain was set and read back.
- `== LIVE on <ch> <MHz>, …: the picture is in the RIGHT eyepiece (display VOP 0). Ctrl-C stops and restores.` — video is live, in the **right** eyepiece.
- `live <ch> <MHz> | std NTSC | lines/s … | rows … % | listen … % | coverage … % | foreign … % | antenna A/B` — one line per live second (see below).
- `piece 1: N live s, std NTSC, lines/s mean … rows mean … %, …` — a summary every 120 live seconds.
- `writer: mode shm+fsync | panel: vop 0 active mode … Hz | gui-hide: …` — the on-screen writer's state.
- `writer fsync[final]: fields …, pushed at row >= 109: …, push errors 0, …` — the writer's final tally (push errors 0 is good).
- On stop/Ctrl-C: `== restoring (exit rc=… at: …), about a minute: do not unplug, do not press Ctrl-C again`.
- `RX gain exit (our mode): stock restored, read-back CH0 22 CH1 22` — gain put back.
- `restore exit (try 1): RESTORE_DIGITAL status=0x00000000 …` — DJI mode restored.
- `fast 0 OK`, `words exit: STOCK`, `plane 4: … -> off` — the pieces of the restore, all back to stock.
- `RESTORED: DJI digital mode back; service mode and SELinux stay until you power the goggles off` — **the goal line.** You are back to normal; power-cycle before flying with a DJI drone.
- `end: …` and `Summary: <path>` — the run folder's summary file.

#### The live status line, field by field
`live R1 5658 MHz | std NTSC | lines/s 14079 | rows 97.9 % | listen 100.0 % | coverage 100.0 % | foreign 0.0 % | antenna A`

- **std** — the video standard the decoder locked (NTSC or PAL).
- **lines/s** — video lines decoded per second (healthy NTSC is in the thousands).
- **rows %** — how much of the screen is being refreshed.
- **listen %** — how much of the time the radio is actually listening (mute-lock aims for ~100 %).
- **coverage %** — how complete the field is.
- **foreign %** — samples from the wrong (foreign) ring; on ring C this should stay 0.
- **antenna** — which of the two antennas is stronger right now (A or B).

---

### 2. When something is wrong

Grouped by the stage where it appears.

#### Before the radio starts (pre-flight, service mode, SELinux, firmware, install)

- `REFUSED: another session holds <lock> (…); if none runs, delete that folder` — another copy is already running against these goggles. If none is, delete the named lock folder and start again.
- `REFUSED: SHA256SUMS.txt lists fewer than the 13 files to check (download the release zip again)` — the release is incomplete. **Do:** download the release zip again.
- `REFUSED: release files differ from SHA256SUMS.txt (download the release zip again)` — a release file is altered or corrupt. **Do:** download the release zip again.
- `REFUSED: adb not found: install Android platform-tools or set ANALOG_ADB to adb.exe` — no `adb`. **Do:** install Android platform-tools, or point `ANALOG_ADB` at `adb.exe`.
- `REFUSED: less than 100 MB free on the PC for <folder>` — free up disk on the PC.
- `REFUSED: less than 50 MB free on the goggles' /data` — the goggles' storage is nearly full.
- `REFUSED: no adb device 3 min after Goggles Link` — the goggles did not enter service mode in time. **Do:** re-check the USB cable and that Shramko Goggles Link turned service mode on; start again.
- `REFUSED: more than one adb device: leave only the DJI Goggles 3 connected` — unplug other Android/adb devices.
- `REFUSED: the adb device is not a DJI Goggles 3 (e3t_zv902)` — the connected device is not Goggles 3. **Do:** connect the Goggles 3.
- `REFUSED: dji_glasses not running 3 min after adb came up: wait for the DJI screen, then start again` — the goggles' own software was not up yet. **Do:** wait for the DJI screen, then start again.
- `REFUSED: Shramko Goggles Link 1.6.6 not found at <path> (set ANALOG_GGL_SETUP)` — the setup exe is not where expected. **Do:** put it in Downloads or set `ANALOG_GGL_SETUP`.
- `REFUSED: the goggles report firmware <ver>; this release works on 01.00.1400 only` — wrong firmware. **Do:** this release supports **01.00.1400 only**; do not change your firmware for it.
- `REFUSED: the SELinux report does not show exactly one address … : nothing written` — the SELinux pre-check did not match; nothing was written. `not documented yet, please report it` (attach `goggles_link.txt` and the summary).
- `REFUSED: the 4 bytes at … read … not 0x01000100 (enforcing): nothing written` — the SELinux state was not the expected value; nothing written. `not documented yet, please report it`.
- `REFUSED: the SELinux byte reads … after the write, not 0x00: power the goggles off and on` — the SELinux write did not take. **Do:** power the goggles off and on.
- `REFUSED: the kernel still says enforcing 60 s after the write: run the start again in a minute` — SELinux had not flipped yet. **Do:** wait a minute and start again.
- `REFUSED: the Sparrow2 radio images differ from 01.00.1400: this release works on firmware 01.00.1400 only` — the radio firmware is not the supported build. **Do:** use firmware 01.00.1400.
- `REFUSED: goggles copy of <file> has sha … , need …` — a program pushed to the goggles did not verify. `not documented yet, please report it` (re-download the release zip and try once more).

#### While the radio starts (bring-up and the "arm lottery")

- `bring-up N (…) rc=<non-zero>` — a bring-up attempt failed (rc other than 0); the script tries again up to 6 times.
- `arm BAD on bring-up N of max 6 (…): the capture is in its bad state at random (the arm lottery); one more bring-up, about 45 s` — **normal.** The capture sometimes comes up bad; the script simply retries. No action.
- `bring-up N of max 6 not ready (no PONG or fast failed; …)` — one attempt did not answer; it retries.
- `NO PONG after <label>` — the radio did not answer a ping on this try; it retries (3 pings with waits). Only a problem if it leads to a `STOP`.
- `STOP: no PONG after <label> (the exit trap restores)` — the link went silent; the run stops and restores.
- `STOP: no working bring-up in N tries (…); stop and start again` — the radio never came up. **Do:** start again; power-cycle the goggles if it repeats.
- `STOP: the capture does not start (arm NOSTART after N bring-ups, …); stop and start again` — the capture produced no records. **Do:** start again.
- `STOP: arm <state> after all N bring-ups (…): the picture would lose many lines. Stop and start again …` — the capture never reached GOOD. **Do:** start again for a new try; power-cycle if it keeps happening.
- `REFUSED: ring C: the bring-up log has no 's2_ap_hook_g3.bin: 24380 B' line (not the r13 hook?); … no picture` — the wrong hook loaded. `not documented yet, please report it` (re-download the release zip; attach the bring-up log).

#### Finding the picture (scan, tune, RX gain)

- `no channel above <dBm> dBm yet: is the video transmitter on? scanning again` — nothing seen yet; it keeps scanning. **Do:** switch the video transmitter on.
- `NO TRANSMITTER: no channel above <dBm> dBm in 90 s` — no signal found in 90 s; the run stops. **Do:** turn on the transmitter / check the antenna, then start again.
- `the scan broke the arm state: one repair bring-up` — normal; the scan disturbed the capture, so it re-does one bring-up.
- `tune <ch> <MHz>: <N> video lines in 3 s` — a tuned channel; **> 2000** lines means real video, fewer means little or none.
- `NO VIDEO on the strongest channels (lines <= 2000 in 3 s): is the camera an analog PAL/NTSC one?` — strong carriers but no decodable video; the run stops. **Do:** confirm the camera outputs **analog PAL/NTSC** (not a digital link).
- `!!! no video on <MHz> yet: check the transmitter channel; the live run starts anyway` — with `--channel`/`--freq` only: the chosen channel shows no video yet, but the live run continues. **Do:** check the transmitter is on that channel.
- `REFUSED: RX gain index <n> not proven: read-back '…' …: no picture; the stock gain is restored now` — the receiver gain could not be set/verified. **Do:** try `--gain stock`, or a different `--gain` index, and start again.

#### While the picture runs (live)

- `!!! ring C reads foreign records (…): the old ring is read (hook not r13?), expect the rolling wave` — the stream is reading the wrong ring; expect a rolling-wave artefact. **Do:** stop and start again so the correct (r13) hook loads.
- `!!! writer rc=<n>: NO PICTURE (…)` — the on-screen writer ended early, so nothing is drawn; the run stops. `not documented yet, please report it` (attach the writer output and summary).

#### At the end (restore)

- `== restoring (exit rc=… at: …), about a minute: do not unplug, do not press Ctrl-C again` — the restore is running; **wait, do not unplug.**
- `!!! RX gain <label> (our mode): restore read-back '…' (…)` — the gain read-back after restore was not the stock value; the script still finishes the rest of the restore.
- `!!! NOT FULLY RESTORED: power the goggles off and on (everything we change is undone by a reboot)` — the restore did not fully confirm. **Do:** power the goggles off and on before using them with a DJI drone.
- `RESTORED: DJI digital mode back; service mode and SELinux stay until you power the goggles off` — all good. Power-cycle before flying a DJI drone; service mode and SELinux clear on power-off.

---

*If you hit a message that is not listed here, or one marked "not documented yet, please report it",
open an issue with your `summary.txt` and the status lines. (Documents this file is based on:
`release/v0.3.1/analog_start.sh`, `analog_common.sh`, `analog_stop.sh`, and `release/v0.3.1/README.md`.)*

### 3. Typos and a missing `--accept-risk`

From a second draft of this page (#120).

#### If you mistyped the command

These appear before anything else happens, and nothing on the goggles is touched.

- **`unknown argument <X> (see: bash analog_start.sh --help)`** — the command has a typo. Run
  `bash analog_start.sh --help` to see the options.
- **`--channel <X> is not in the receiver's table: ...`** — that channel is not one of the 68 the receiver scans. Use
  one from the table the message prints.
- **`--freq <X> is not in the receiver's table (MHz): ...`** — that frequency is not in the table. Use one from the
  table the message prints.
- **`--gain needs 0..13 or stock`** — the receiver gain must be a number from 0 to 13, or the word `stock`.
- **`--minutes needs a whole number`**, **`--chunk needs a whole number of seconds`**, **`--chunk: 10 to 3000 s`**,
  **`ANALOG_SPAN_S: 60 to 3600 s (the writer's limit)`** — a number is missing or out of its allowed range.
- **`--ring needs c or old`**, **`--writer needs fsync or front`** — those two test-only options take one of the two
  named values.

#### If you run it without `--accept-risk`

Running `bash analog_start.sh` on its own (without `--accept-risk`, and without `--dry` or `--help`) prints the
**RISK NOTICE** and stops. This is normal: the project will not touch the goggles until you accept the risk. Read
[SAFETY.md](../../release/v0.3.1/SAFETY.md) and
[DISCLAIMER.md](../../release/v0.3.1/DISCLAIMER.md), then start with `bash analog_start.sh --accept-risk`.

---

*Every message above is quoted from the scripts and the release README. If you see a message that is not here, or one
whose "what to do" turned out to be wrong, please report it on the
[issue tracker](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues) with your `summary.txt` — that is how
this page stays honest.*
