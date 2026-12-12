# What the start script tells you, and what to do

For testers with the goggles on the table. The start script (`analog_start.sh`) talks a lot; some of what it says is
bad news, some is perfectly normal. This page lists what a tester can see, in plain words: first a good run from top
to bottom, then the problem lines grouped by when they appear. Every meaning here comes from the scripts themselves
(`release/v0.3.1/analog_start.sh`, `analog_common.sh`, `analog_stop.sh`) and from the release
[README](../../release/v0.3.1/README.md); where neither says what to do, the line says so. You can watch a good run
without any goggles: `bash analog_start.sh --dry` in `release/v0.3.1` ends with `RESTORED`.

The `==` lines are banners, the `!!!` lines are problems, `REFUSED:` means the script stopped before touching the
goggles, `STOP:` means it stopped after touching them (the restore still runs), `NO` means it could not find a
signal. A timestamp like `14:43:19` in front of a line is the clock; it is not part of the message.

## A good run, in the order you see it

These are the normal lines of a successful start (from `--dry`, which prints the same order with real goggles
answers). Nothing here is a problem.

| Line you see | What it means |
|---|---|
| `== Shramko Analog FPV Link v0.3.1-alpha start -> <folder>` | the run has started; `<folder>` is where the logs go (`~/shramko-analog-runs/<date-time>/`) |
| `  host: MINGW64_NT..., bash ..., python: ...` | your PC's Git Bash and Python, which the run needs |
| `  release files match SHA256SUMS.txt` | every program in the release is the one it should be (the hashes match) — normal |
| `14:43:19 adb up, DJI Goggles 3 (e3t_zv902), dji_glasses running` | the goggles are connected in service mode and DJI's own video program is running — normal |
| `SELinux: permissive already` or `SELinux: one byte write at 0x17B6649 (volatile, until power-off)` then `SELinux: permissive after N checks` | the goggles' security (SELinux) is switched off until you power them off, so our programs can run — normal |
| `firmware: Sparrow2 radio images match 01.00.1400 (8 files)` | the goggles' radio firmware is the one this release supports — normal |
| `goggles: dji_glasses 977, crash dumps 5, /data: ...` | the goggles' state before we touch them (process id, crash dumps, free space) — normal, for the report |
| `path: ring C (hook r13 ...) \| daemon r13gw flags=... \| writer --fsync` | which sample ring and video writer this run uses (the v0.3.1 defaults) — normal |
| `14:43:20 bring-up 1 (b1, mute-lock, ...) rc=0 \| ...` | the radio bring-up, attempt 1; `rc=0` means it succeeded — normal |
| `ping OK after b1 \| dji_glasses 977 \| cores 5` | the radio answers a ping and DJI's program is still alive — normal |
| `14:43:20 words b1: PATCHED` | the mute-lock words (which keep DJI's own audio from interfering) are in place — normal |
| `  fast 57000 OK` | the radio is set to the fast capture mode — normal |
| `arm check b1: BAD (...)` then `arm BAD on bring-up 1 of max 6 (...): the capture is in its bad state at random (the arm lottery); one more bring-up, about 45 s` | the capture started in its bad state; this is the "arm lottery" (README, Known issues). The script simply tries again — normal, it retries on its own |
| `radio ready: mute-lock ON, arm GOOD after 2 bring-up(s) in 2 s` | the radio is ready and the capture is in its good state — normal |
| `scan 1: 68 channels; strongest: R1 5658 MHz -38 dBm; ...` | the channel scan found your transmitter (the strongest channels, in dBm) — normal |
| `arm check after_scan: GOOD (...)` | the capture is still in its good state after the scan — normal |
| `  tune R1 5658 MHz: 18802 video lines in 3 s` | the radio tuned to your channel and is decoding video lines — normal |
| `RX gain: index 0 (r25 0) set, read-back CH0 0 CH1 0 OK \| ...` | the receiver gain is set to the clean-picture value and reads back correctly — normal |
| `== LIVE on R1 5658 MHz, RX gain 0, ring c, writer fsync: the picture is in the RIGHT eyepiece (display VOP 0). Ctrl-C stops and restores.` | the picture is live. Put the goggles on and look with the right eye — this is the moment you asked for |
| `  live span 1: one daemon + writer run of 1800 s, no restart inside it; a stats line every 120 live s` | the live run will go for 30 minutes without a restart (v0.3.1 removed the black gap) — normal |
| `14:43:23 live R1 5658 MHz \| std NTSC \| lines/s 14079 \| rows 97.9 % \| listen 100.0 % \| coverage 100.0 % \| foreign 0.0 % \| antenna A` | one status line per second: the channel, the video standard, how many lines are decoded, how much of the picture is refreshed, and `foreign 0.0 %` (which must stay at 0) — normal |
| `  piece 1: 18 live s, std NTSC, lines/s mean 13319 ...` | a summary of one 2-minute piece of the live run — normal |
| `  writer: mode shm+fsync \| panel: vop 0 active mode 100.079187 Hz \| gui-hide: ...` | the video writer's mode and the panel it draws on — normal |
| `  writer fsync[final]: fields 893, pushed at row >= 109: 891, ...` | the whole-field writer's final tally (how many fields it pushed and where) — normal |
| `14:43:24 == restoring (exit rc=130 at: live span 1 (piece 1)), about a minute: do not unplug, do not press Ctrl-C again` | you pressed Ctrl-C (or the run ended); the restore is starting. Wait about a minute, do not unplug — normal |
| `RX gain exit (our mode): stock restored, read-back CH0 22 CH1 22` | the receiver gain is back to the stock value DJI set — normal |
| `14:43:24 bring-up 3 (exit, plain, ...) rc=0 \| ...` | a plain radio bring-up as part of the restore — normal |
| `14:43:24 restore exit (try 1): RESTORE_DIGITAL status=0x00000000 ...` | the radio is put back to DJI's digital mode — normal |
| `  fast 0 OK` | the radio leaves the fast capture mode — normal |
| `14:43:25 words exit: STOCK` | the mute-lock words are back to stock — normal |
| `14:43:25 plane 4:  blending : pos: 0-0, order: 0, alpha: 0, alg: 0 -> off` | the video plane is switched off (our picture is no longer drawn) — normal |
| `restore: words STOCK \| plane 4 off \| RX gain stock (DJI mode: ...) \| dji_glasses 977 (same) \| crash dumps 5 (none new)` | the restore summary: everything is back, DJI's program is the same one, no new crashes — normal |
| `RESTORED: DJI digital mode back; service mode and SELinux stay until you power the goggles off` | the run is over and the goggles are back to DJI's mode. Switch them off and on before you fly with a DJI drone (README) — normal, this is the good ending |
| `end: 2026-12-12 14:43:25, exit rc=130 at: RX gain check` | the run ended (`rc=130` is Ctrl-C) — normal |
| `Summary: <path>  (attach it with the status lines to an issue: ...)` | where the log file is; attach it to a report if you want to (README, "Report your result") |

## Before the radio starts

These appear in the first seconds, while the script checks the PC, the release and the goggles. Most are `REFUSED:`
— the script stopped and changed nothing on the goggles.

| Line you see | What it means | What to do |
|---|---|---|
| `RISK NOTICE - read SAFETY.md and DISCLAIMER.md ...` (then the script exits) | you started a live run without `--accept-risk`; the script will not touch anything until you accept the risk | Read SAFETY.md and DISCLAIMER.md, then run `bash analog_start.sh --accept-risk` |
| `REFUSED: adb not found: install Android platform-tools or set ANALOG_ADB to adb.exe` | the PC has no `adb` (the Android tool the script talks through) | Install Android platform-tools, or set `ANALOG_ADB` to the folder with `adb.exe` |
| `REFUSED: less than 100 MB free on the PC for <folder>` | the PC's disk is too full for the logs | Free up space on the PC, or point `ANALOG_OUT` at a fuller disk |
| `REFUSED: release files differ from SHA256SUMS.txt (download the release zip again)` | one of the release programs is not the one it should be (a hash differs) | Download the release zip again and unzip it fresh |
| `REFUSED: SHA256SUMS.txt lists fewer than the 13 files to check (download the release zip again)` | the release folder is incomplete | Download the release zip again and unzip it fresh |
| `REFUSED: another session holds <lock> (...); if none runs, delete that folder` | a previous run did not finish cleanly and still holds the lock | If no run is going, delete the lock folder the message names; if one is going, wait for it |
| `REFUSED: Shramko Goggles Link 1.6.6 not found at <path> (set ANALOG_GGL_SETUP)` | the program that turns on the goggles' service mode is missing | Install Shramko Goggles Link 1.6.6, or set `ANALOG_GGL_SETUP` to its folder |
| `REFUSED: the goggles report firmware <ver>; this release works on 01.00.1400 only` | the goggles' firmware is not 01.00.1400 | This release only supports 01.00.1400; do not update the firmware if you want to try it (README, Requirements) |
| `REFUSED: no adb device 3 min after Goggles Link` | the goggles did not come up in service mode within 3 minutes | Wait for the goggles, then start again; if it repeats, power the goggles off and on |
| `REFUSED: more than one adb device: leave only the DJI Goggles 3 connected` | more than one Android device is plugged in | Unplug everything except the DJI Goggles 3 |
| `REFUSED: the adb device is not a DJI Goggles 3 (e3t_zv902)` | the connected device is not a Goggles 3 | Connect the DJI Goggles 3 (this release does not run on other goggles) |
| `REFUSED: dji_glasses not running 3 min after adb came up: wait for the DJI screen, then start again` | DJI's own video program is not up yet | Wait until the goggles show DJI's screen (about a minute), then start again (README, "If it refuses to start") |
| `REFUSED: less than 50 MB free on the goggles' /data` | the goggles' own storage is too full | Free space on the goggles, or delete what you can from them |
| `REFUSED: the SELinux report does not show exactly one address 0x17B6648: nothing written` | the SELinux step could not find the one byte it needs to flip; nothing was changed | not documented yet, please report it |
| `REFUSED: the 4 bytes at 0x17B6648 read <val>, not 0x01000100 (enforcing): nothing written` | the SELinux byte is not in the expected state; nothing was changed | not documented yet, please report it |
| `REFUSED: the SELinux byte reads <val> after the write, not 0x00: power the goggles off and on` | the SELinux write did not take | Power the goggles off and on, then start again |
| `REFUSED: the kernel still says enforcing 60 s after the write: run the start again in a minute` | SELinux is still on a minute after the write | Wait a minute and run the start again |
| `REFUSED: the Sparrow2 radio images differ from 01.00.1400: this release works on firmware 01.00.1400 only` | the goggles' radio firmware is not the supported one | This release only supports 01.00.1400 (README, Requirements) |
| `REFUSED: goggles copy of <file> has sha <val>, need <val>` | a program already on the goggles is a different version | not documented yet, please report it |
| `REFUSED: ring C: the bring-up log has no 's2_ap_hook_g3.bin: 24380 B' line (not the r13 hook?); RING_C flags on an older hook read the old ring without a word: no picture` | the radio bring-up used the wrong hook, so the ring-C flags would silently read the old ring | not documented yet, please report it |

## While the radio starts

These appear during the bring-up and the arm lottery, before the picture.

| Line you see | What it means | What to do |
|---|---|---|
| `NO PONG after <label>` | the radio did not answer a ping | the script retries a few times; if it keeps happening, the next line is a `STOP:` |
| `STOP: no PONG after <label> (the exit trap restores)` | the radio never answered; the run stops and restores | wait for the restore, then start again; if it repeats, power the goggles off and on |
| `arm check <label>: BAD (...)` then `arm BAD on bring-up N of max 6 (...): the capture is in its bad state at random (the arm lottery); one more bring-up, about 45 s` | the capture started in its bad state; this is random (the arm lottery, README) | nothing — the script tries again on its own, up to 6 times |
| `bring-up N of max 6 not ready (no PONG or fast failed; ...)` | a bring-up attempt failed outright | the script tries again; if all 6 fail, the next line is a `STOP:` |
| `STOP: no working bring-up in 6 tries (...); stop and start again` | none of the 6 bring-ups worked | start again; if it repeats, power the goggles off and on |
| `STOP: the capture does not start (arm NOSTART after 6 bring-ups, ...); stop and start again` | the capture never started in any attempt | start again; if it repeats, power the goggles off and on |
| `STOP: arm BAD after all 6 bring-ups (...): the picture would lose many lines. Stop and start again for a new try (power the goggles off and on if it repeats)` | all 6 attempts landed in the bad state | start again for a new try; power the goggles off and on if it repeats |
| `no mute-lock (words <state>): this session runs without it, plain bring-up` | the mute-lock words did not apply, so the run continues without them | nothing — the run continues in plain mode |
| `NO TRANSMITTER: no channel above -55 dBm in 90 s` | the scan found no transmitter on any of the 68 channels | switch the camera and video transmitter on (lowest power, NTSC) and start again |
| `no channel above -55 dBm yet: is the video transmitter on? scanning again` | the scan is repeating because nothing was found yet | switch the transmitter on; the script keeps scanning for up to 90 s |
| `NO VIDEO on the strongest channels (lines <= 2000 in 3 s): is the camera an analog PAL/NTSC one?` | the strongest channels carry no video | check the camera is an analog PAL/NTSC one and on the channel the scan named; set it to NTSC (README, Known issues) |

## While the picture runs

These appear after `== LIVE`, while the picture is on the goggles.

| Line you see | What it means | What to do |
|---|---|---|
| `!!! no video on <freq> yet: check the transmitter channel; the live run starts anyway` | you used `--channel`/`--freq` and that channel has no video yet | check the transmitter is on that channel; the run starts regardless |
| `!!! ring C reads foreign records (foreign=<val>): the old ring is read (hook not r13?), expect the rolling wave` | the live stream is reading records from another program; `foreign` should stay 0.0 % | stop and report it (README, step 7: "foreign must stay 0.0 %. If it goes above 0, the script prints a !!! line; stop and report it") |
| `!!! writer rc=<val>: NO PICTURE (<detail>)` | the video writer stopped without finishing; there is no picture | the run stops at once; wait for the restore, then start again |
| `!!! RX gain <label> (our mode): restore read-back '<val>' (...)` | the receiver gain did not read back as stock during the restore | not documented yet, please report it |

## At the end

These appear when the run stops (Ctrl-C, `--minutes`, or an error) and the restore runs.

| Line you see | What it means | What to do |
|---|---|---|
| `== restoring (exit rc=<val> at: <stage>), about a minute: do not unplug, do not press Ctrl-C again` | the restore is starting | wait about a minute; do not unplug, do not press Ctrl-C again |
| `RESTORED: DJI digital mode back; service mode and SELinux stay until you power the goggles off` | the good ending: everything is back to DJI's mode | switch the goggles off and on before you use them with a DJI drone (README) |
| `!!! NOT FULLY RESTORED: power the goggles off and on (everything we change is undone by a reboot)` | the restore did not fully succeed | power the goggles off and on; a reboot undoes everything this project changes |
| `no adb: the goggles are not in service mode, so nothing of ours runs (a power cycle returns stock)` (from `analog_stop.sh`) | the goggles are not in service mode, so there is nothing to restore | a power cycle returns them to stock |
| `SELinux is enforcing: none of our programs can be running; nothing to restore` (from `analog_stop.sh`) | SELinux is on, so our programs are not running | nothing to restore |

## If the window was closed, the PC slept or the cable was pulled

`analog_start.sh` restores by itself on Ctrl-C, on an error and at the end. If it could not (the window was closed
hard, the PC slept, the cable was pulled), reconnect and run `bash analog_stop.sh` — it does the same restore. Or
switch the goggles off and on; a power cycle undoes everything this project changes (README, "Stop and restore by
hand").