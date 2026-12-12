# What every start-script message means, and what to do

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

## 1. A good run, in order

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

### The live status line, field by field
`live R1 5658 MHz | std NTSC | lines/s 14079 | rows 97.9 % | listen 100.0 % | coverage 100.0 % | foreign 0.0 % | antenna A`

- **std** — the video standard the decoder locked (NTSC or PAL).
- **lines/s** — video lines decoded per second (healthy NTSC is in the thousands).
- **rows %** — how much of the screen is being refreshed.
- **listen %** — how much of the time the radio is actually listening (mute-lock aims for ~100 %).
- **coverage %** — how complete the field is.
- **foreign %** — samples from the wrong (foreign) ring; on ring C this should stay 0.
- **antenna** — which of the two antennas is stronger right now (A or B).

---

## 2. When something is wrong

Grouped by the stage where it appears.

### Before the radio starts (pre-flight, service mode, SELinux, firmware, install)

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

### While the radio starts (bring-up and the "arm lottery")

- `bring-up N (…) rc=<non-zero>` — a bring-up attempt failed (rc other than 0); the script tries again up to 6 times.
- `arm BAD on bring-up N of max 6 (…): the capture is in its bad state at random (the arm lottery); one more bring-up, about 45 s` — **normal.** The capture sometimes comes up bad; the script simply retries. No action.
- `bring-up N of max 6 not ready (no PONG or fast failed; …)` — one attempt did not answer; it retries.
- `NO PONG after <label>` — the radio did not answer a ping on this try; it retries (3 pings with waits). Only a problem if it leads to a `STOP`.
- `STOP: no PONG after <label> (the exit trap restores)` — the link went silent; the run stops and restores.
- `STOP: no working bring-up in N tries (…); stop and start again` — the radio never came up. **Do:** start again; power-cycle the goggles if it repeats.
- `STOP: the capture does not start (arm NOSTART after N bring-ups, …); stop and start again` — the capture produced no records. **Do:** start again.
- `STOP: arm <state> after all N bring-ups (…): the picture would lose many lines. Stop and start again …` — the capture never reached GOOD. **Do:** start again for a new try; power-cycle if it keeps happening.
- `REFUSED: ring C: the bring-up log has no 's2_ap_hook_g3.bin: 24380 B' line (not the r13 hook?); … no picture` — the wrong hook loaded. `not documented yet, please report it` (re-download the release zip; attach the bring-up log).

### Finding the picture (scan, tune, RX gain)

- `no channel above <dBm> dBm yet: is the video transmitter on? scanning again` — nothing seen yet; it keeps scanning. **Do:** switch the video transmitter on.
- `NO TRANSMITTER: no channel above <dBm> dBm in 90 s` — no signal found in 90 s; the run stops. **Do:** turn on the transmitter / check the antenna, then start again.
- `the scan broke the arm state: one repair bring-up` — normal; the scan disturbed the capture, so it re-does one bring-up.
- `tune <ch> <MHz>: <N> video lines in 3 s` — a tuned channel; **> 2000** lines means real video, fewer means little or none.
- `NO VIDEO on the strongest channels (lines <= 2000 in 3 s): is the camera an analog PAL/NTSC one?` — strong carriers but no decodable video; the run stops. **Do:** confirm the camera outputs **analog PAL/NTSC** (not a digital link).
- `!!! no video on <MHz> yet: check the transmitter channel; the live run starts anyway` — with `--channel`/`--freq` only: the chosen channel shows no video yet, but the live run continues. **Do:** check the transmitter is on that channel.
- `REFUSED: RX gain index <n> not proven: read-back '…' …: no picture; the stock gain is restored now` — the receiver gain could not be set/verified. **Do:** try `--gain stock`, or a different `--gain` index, and start again.

### While the picture runs (live)

- `!!! ring C reads foreign records (…): the old ring is read (hook not r13?), expect the rolling wave` — the stream is reading the wrong ring; expect a rolling-wave artefact. **Do:** stop and start again so the correct (r13) hook loads.
- `!!! writer rc=<n>: NO PICTURE (…)` — the on-screen writer ended early, so nothing is drawn; the run stops. `not documented yet, please report it` (attach the writer output and summary).

### At the end (restore)

- `== restoring (exit rc=… at: …), about a minute: do not unplug, do not press Ctrl-C again` — the restore is running; **wait, do not unplug.**
- `!!! RX gain <label> (our mode): restore read-back '…' (…)` — the gain read-back after restore was not the stock value; the script still finishes the rest of the restore.
- `!!! NOT FULLY RESTORED: power the goggles off and on (everything we change is undone by a reboot)` — the restore did not fully confirm. **Do:** power the goggles off and on before using them with a DJI drone.
- `RESTORED: DJI digital mode back; service mode and SELinux stay until you power the goggles off` — all good. Power-cycle before flying a DJI drone; service mode and SELinux clear on power-off.

---

*If you hit a message that is not listed here, or one marked "not documented yet, please report it",
open an issue with your `summary.txt` and the status lines. (Documents this file is based on:
`release/v0.3.1/analog_start.sh`, `analog_common.sh`, `analog_stop.sh`, and `release/v0.3.1/README.md`.)*
