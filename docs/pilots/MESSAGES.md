# What every message of the start script means, and what to do

Plain answers for people who fly FPV but do not write software. The start script talks a lot while it runs. Some of
what it says is bad news, some is perfectly normal. This page tells you, for each message, what happened, whether it
is normal or a problem, and what to do now.

Every message below comes from the three scripts in the release folder
([`analog_start.sh`](../../release/v0.3.1/analog_start.sh),
[`analog_common.sh`](../../release/v0.3.1/analog_common.sh),
[`analog_stop.sh`](../../release/v0.3.1/analog_stop.sh)) and from the
[release README](../../release/v0.3.1/README.md). Where neither of them says what to do, this page says
*not documented yet, please report it* rather than guess.

You can watch a whole good run without any goggles: in the release folder, run `bash analog_start.sh --dry`. It
prints every command and answers with real recorded goggles output, and it ends with `RESTORED`. The first section
below is that good run, line by line.

## A good run, from top to bottom

These are the normal lines, in the order you see them. The three milestones are **radio ready**, **LIVE** and
**RESTORED**. Times and numbers are examples from one run; yours will differ.

1. `== Shramko Analog FPV Link v0.3.1-alpha start -> <folder>` — the run has begun. The folder is where everything
   from this session is saved (the summary, the logs). In `--dry` mode the line adds `[DRY]`. Normal. Nothing to do.
2. `  host: MINGW64_NT-..., bash ..., python: Python 3.x` — the PC environment the run is using. Normal.
3. `  release files match SHA256SUMS.txt` — every program in the release folder is intact (its fingerprint matches
   the list the release ships). Normal. If a file were damaged you would get a `REFUSED` line here.
4. `adb up, DJI Goggles 3 (e3t_zv902), dji_glasses running` — the goggles are connected over USB and DJI's own video
   service is running. Normal. (Before this the script quietly checks the PC has `adb`, takes a one-run-at-a-time
   lock, and checks the PC has free disk space.)
5. `SELinux: permissive already` — the goggles' security setting is already in the state this project needs. Normal.
   If it were not, the script would turn it on and print `SELinux: permissive after N checks` a moment later. Both
   are normal.
6. `firmware: Sparrow2 radio images match 01.00.1400 (8 files)` — the goggles' radio firmware is the one this
   release was built for. Normal. This is the check that the goggles are on firmware 01.00.1400.
7. `goggles: dji_glasses 977, crash dumps 5, /data: ...` — a snapshot of the goggles' state before the run starts,
   so the end of the run can prove nothing was left behind. Normal.
8. `path: ring C (hook r13 ...) | daemon r13gw ... | writer --fsync` — which internal path this run uses. This is
   the default, the clean one (no rolling wave, no tear). Normal.
9. `bring-up 1 (b1, mute-lock, s2_ap_hook_g3_r13.bin, CLI s2_usb3_ctl_b13) rc=0 | ...` — the first radio "wake-up"
   attempt. `rc=0` means it succeeded. Normal. The script may do up to six of these (see the arm lottery below).
10. `    [+] MUTELOCK applied 5/5: ...` — the mute-lock (the five settings that quiet DJI's own side while the
    analog picture is up) was applied. Normal.
11. `  ping OK after b1 | dji_glasses 977 | cores 5` — the radio is answering. Normal. You will see a `ping OK` line
    after each step; it just means the radio is still responsive.
12. `words b1: PATCHED` — the mute-lock settings read back as applied. Normal.
13. `  fast 57000 OK` — the radio is set to the speed the scan and the picture need. Normal.
14. `arm check b1: BAD (records 7960, covered 50.861 %, trk_rejects 7164)` — the first wake-up came up in the bad
    state. **This is normal.** It is the "arm lottery": after a wake-up the capture starts good or bad at random, so
    the script tries again. See the problem section for when it stops being normal.
15. `arm BAD on bring-up 1 of max 6 (...): the capture is in its bad state at random (the arm lottery); one more
    bring-up, about 45 s` — the script is retrying. Normal. Nothing to do.
16. `arm check b2: GOOD (records 14193, covered 93.862 %, trk_rejects 0)` — the second wake-up came up good. Normal.
17. **`radio ready: mute-lock ON, arm GOOD after 2 bring-up(s) in 2 s`** — milestone: the radio is ready. Per the
    [release steps](../../release/v0.3.1/README.md), if you started without `--channel`, this is the moment to switch
    the camera and video transmitter on (the scan needs their signal). Normal.
18. `scan 1: 68 channels; strongest: R1 5658 MHz -38 dBm; ...` — the channel scan ran and found your transmitter.
    Normal. (If nothing is found you would get a `NO TRANSMITTER` line here.)
19. `arm check after_scan: GOOD ...` — the capture is still in its good state after the scan. Normal.
20. `  tune R1 5658 MHz: 18802 video lines in 3 s` — the script tuned to the strongest channel and found real video
    on it. Normal.
21. `RX gain: index 0 (r25 0) set, read-back CH0 0 CH1 0 OK | ...` — the receiver gain was set and checked. The
    [release steps](../../release/v0.3.1/README.md) say this line must read `read-back CH0 0 CH1 0 OK`. Normal.
22. **`== LIVE on R1 5658 MHz, RX gain 0, ring c, writer fsync: the picture is in the RIGHT eyepiece (display VOP
    0). Ctrl-C stops and restores.`** — milestone: the live picture is up. Put the goggles on and look through the
    **right** eyepiece. Normal.
23. `  live span 1: one daemon + writer run of 1800 s, no restart inside it; a stats line every 120 live s` — the
    live run has started. One run lasts up to 30 minutes (`--minutes N` shortens it). Normal.
24. `06:21:34 live R1 5658 MHz | std NTSC | lines/s 14079 | rows 97.9 % | listen 100.0 % | coverage 100.0 % |
    foreign 0.0 % | antenna A` — one status line per second while the picture is up. **`foreign` must stay `0.0 %`.**
    Normal. If `foreign` goes above 0 you get a `!!!` line (see the problem section).
25. `  piece 1: 18 live s, std NTSC, lines/s mean 13319 min 12034, rows mean 92.6 %, ...` — a one-line summary every
    two minutes of picture. Normal.
26. `  writer: mode shm+fsync | panel: vop 0 active mode 100.079187 Hz | ...` and
    `  writer fsync[final]: fields 893, pushed at row >= 109: 891, ...` — the picture writer's own statistics.
    Normal.
27. `== restoring (exit rc=130 at: ...), about a minute: do not unplug, do not press Ctrl-C again` — you pressed
    Ctrl-C (or `--minutes` ran out). The goggles are being put back the way DJI shipped them. Normal. **Wait about a
    minute. Do not unplug the cable. Do not press Ctrl-C again.**
28. `RX gain exit (our mode): stock restored, read-back CH0 22 CH1 22` — the receiver gain is back to DJI's stock
    value. Normal.
29. `bring-up 3 (exit, plain, s2_ap_hook_g3_r9.bin, CLI s2_usb3_ctl_b9) rc=0 | ...` — a plain radio wake-up (no
    mute-lock) as part of the restore. Normal.
30. `restore exit (try 1): RESTORE_DIGITAL status=0x00000000 ...` — the radio is back in DJI's digital mode. Normal.
31. `  fast 0 OK` — Normal.
32. `words exit: STOCK` — the mute-lock settings are back to stock. Normal.
33. `plane 4:  blending : pos: 0-0, order: 0, alpha: 0, alg: 0 -> off` — the analog picture overlay is switched off,
    so the goggles' own video shows again. Normal.
34. `restore: words STOCK | plane 4 off | RX gain stock (...) | dji_glasses 977 (same) | crash dumps 5 (none new)` —
    the full restore summary: everything is back, DJI's own video service is unchanged, no new crash dumps. Normal.
35. **`RESTORED: DJI digital mode back; service mode and SELinux stay until you power the goggles off`** — milestone:
    the goggles are back to DJI's normal state. **Switch the goggles off and on before you use them with a DJI
    drone** (the [release steps](../../release/v0.3.1/README.md) ask for this). Normal.
36. `end: 2026-12-13 06:21:37, exit rc=130 at: RX gain check` — the run ended. `rc=130` means you pressed Ctrl-C.
    Normal.
37. `Summary: <path>  (attach it with the status lines to an issue: see README.md, 'Report your result')` — where
    `summary.txt` was saved. Attach it, with about ten of the `live` status lines, to a
    [tester report](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/57). Normal.

That is a good run. Everything below is a message that means something went wrong, or that looks wrong but is not.

## When it refuses or stops

The messages are grouped by when they appear. A `REFUSED` line means the script stopped before doing anything to the
goggles; the `STOP` lines mean it stopped after it had already started and has put the goggles back.

### Before the radio starts (the checks at the beginning)

These all appear in the first seconds, before any radio wake-up. The script has not touched the goggles yet.

- **`REFUSED: adb not found: install Android platform-tools or set ANALOG_ADB to adb.exe`**
  The PC can't find `adb`, the tool that talks to the goggles. *Problem.* Install
  [Android platform-tools](https://developer.android.com/tools/releases/platform-tools), or set `ANALOG_ADB` to the
  full path of `adb.exe`. The [release requirements](../../release/v0.3.1/README.md) list both.
- **`REFUSED: another session holds <folder> (...); if none runs, delete that folder`**
  Another run is already using the goggles, so this one will not start a second time. *Problem.* Close the other run.
  If nothing is running, delete the lock folder the message names, then start again.
- **`REFUSED: less than 100 MB free on the PC for <folder>`**
  The PC's disk is nearly full; the run needs at least 100 MB for its output folder. *Problem.* Free up space on the
  PC, then start again.
- **`REFUSED: Shramko Goggles Link 1.6.6 not found at <path> (set ANALOG_GGL_SETUP)`**
  The program that turns the goggles' service mode on is missing. *Problem.* Install
  [Shramko Goggles Link 1.6.6](https://github.com/AndriiShramko/shramko-goggles-link) (the release expects it in your
  Downloads folder), or set `ANALOG_GGL_SETUP` to where it is.
- **`REFUSED: the goggles report firmware <X>; this release works on 01.00.1400 only`**
  The goggles are on a different firmware than 01.00.1400. *Problem.* This release works on 01.00.1400 only. The
  [release requirements](../../release/v0.3.1/README.md) say: do not update to a newer firmware if you want to try
  this.
- **`REFUSED: no adb device 3 min after Goggles Link`**
  Goggles Link ran, but the goggles still did not appear over USB within three minutes. *Problem.*
  Not documented yet, please report it.
- **`REFUSED: more than one adb device: leave only the DJI Goggles 3 connected`**
  More than one device is connected over USB, so the script can't tell which is the goggles. *Problem.* Unplug
  everything except the DJI Goggles 3, then start again.
- **`REFUSED: the adb device is not a DJI Goggles 3 (e3t_zv902)`**
  The device that answered is not a Goggles 3. *Problem.* This project works with the DJI Goggles 3 only
  ([FAQ question 5](FAQ.md)). Connect the Goggles 3, then start again.
- **`REFUSED: dji_glasses not running 3 min after adb came up: wait for the DJI screen, then start again`**
  DJI's own video service is not running yet. *Problem, but usually just timing.* Wait until the goggles show DJI's
  screen (about a minute after switching them on), then start again. The
  [release README](../../release/v0.3.1/README.md) has this under "If it refuses to start".
- **`REFUSED: the SELinux report does not show exactly one address 0x17B6648: nothing written`**
  The script's security check could not find the one place it needs to change, so it wrote nothing. *Problem.*
  Not documented yet, please report it.
- **`REFUSED: the 4 bytes at 0x17B6648 read <X>, not 0x01000100 (enforcing): nothing written`**
  The security setting is not in the state the script expected, so it wrote nothing. *Problem.*
  Not documented yet, please report it.
- **`REFUSED: the SELinux byte reads <X> after the write, not 0x00: power the goggles off and on`**
  The one-byte security change did not take. *Problem.* Switch the goggles off and on, then start again.
- **`REFUSED: the kernel still says enforcing 60 s after the write: run the start again in a minute`**
  The security setting is still locked after a minute. *Problem.* Wait a minute, then run the start again.
- **`REFUSED: the Sparrow2 radio images differ from 01.00.1400: this release works on firmware 01.00.1400 only`**
  The goggles' radio firmware is not the 01.00.1400 one. *Problem.* This release works on 01.00.1400 only; do not
  update the firmware if you want to try it.
- **`REFUSED: less than 50 MB free on the goggles' /data`**
  The goggles' own storage is nearly full; the run needs at least 50 MB free there. *Problem.* Free up space on the
  goggles. How to do that is not documented yet, please report it if you are stuck.
- **`REFUSED: goggles copy of <file> has sha <X>, need <Y>`**
  A program already on the goggles does not match the one in this release. The script pushes the correct one again by
  itself; this line means that did not fix it. *Problem.* Download the release zip again and unzip it over the old
  folder, then start again.
- **`REFUSED: SHA256SUMS.txt lists fewer than the 13 files to check (download the release zip again)`**
  The release folder is incomplete. *Problem.* Download the release zip again.
- **`REFUSED: release files differ from SHA256SUMS.txt (download the release zip again)`**
  A file in the release folder does not match its fingerprint — it is damaged or was changed. *Problem.* Download the
  release zip again.
- **`REFUSED: ring C: the bring-up log has no 's2_ap_hook_g3.bin: 24380 B' line (not the r13 hook?); RING_C flags on
  an older hook read the old ring without a word: no picture`**
  The radio wake-up did not load the hook this release needs. *Problem.* The release's hook file is probably wrong —
  download the release zip again, and report it if it keeps happening.

### While it starts (radio bring-up, scan, tune)

- **`NO PONG after <label>`**
  The radio did not answer a "are you there" check. The script tries up to three times over about eight seconds.
  *Usually normal* — it is retrying. If it never answers you get the `STOP` line below.
- **`STOP: no PONG after <label> (the exit trap restores)`**
  The radio never answered. The script puts the goggles back and stops. *Problem.* Wait for the restore to finish (it
  does this automatically), then start again. If it keeps happening, report it with your `summary.txt`.
- **`arm BAD on bring-up N of max 6 (...): the capture is in its bad state at random (the arm lottery); one more
  bring-up, about 45 s`**
  A wake-up came up in the bad state. *Normal* — this is the arm lottery, and the script retries on its own. The
  [release README](../../release/v0.3.1/README.md) explains it under "Known issues".
- **`bring-up N of max 6 not ready (no PONG or fast failed; ...)`**
  A wake-up attempt did not succeed. *Usually normal* — the script retries, up to six times. If all six fail you get a
  `STOP` line below.
- **`fast <N> FAILED: ...`**
  A radio setting command did not take. *Usually normal* — it happens inside a bring-up attempt, which the script
  retries. If it keeps happening and the run stops, report it.
- **`STOP: no working bring-up in N tries (...); stop and start again`**
  All six wake-up attempts failed. *Problem.* Start again. If it keeps happening, report it with your `summary.txt`.
- **`STOP: the capture does not start (arm NOSTART after N bring-ups, ...); stop and start again`**
  The capture never started, even once. *Problem.* Start again. If it keeps happening, report it.
- **`STOP: arm BAD after all N bring-ups (...): the picture would lose many lines. Stop and start again for a new try
  (power the goggles off and on if it repeats)`**
  Every wake-up came up in the bad state, so the picture would be full of missing lines. *Problem.* Start again for a
  fresh try; if it repeats, switch the goggles off and on first.
- **`no channel above -55 dBm yet: is the video transmitter on? scanning again`**
  The scan has not found a transmitter yet. *Normal while it retries.* Check that the camera and video transmitter
  are switched on. The [release steps](../../release/v0.3.1/README.md) say to power them when the script says
  `radio ready`.
- **`NO TRANSMITTER: no channel above -55 dBm in 90 s`**
  No transmitter was found in ninety seconds. *Problem.* Check that the camera and video transmitter are on, set to
  one of the 68 channels the script scans, at their lowest power. The script stops; start again once they are on.
- **`NO VIDEO on the strongest channels (lines <= 2000 in 3 s): is the camera an analog PAL/NTSC one?`**
  The script tuned to the strongest channels but found no real video on any of them. *Problem.* Check that the camera
  is an ordinary analog camera and set it to NTSC — the current build shows NTSC only, in black and white
  ([FAQ question 6](FAQ.md)).
- **`!!! no video on <F> yet: check the transmitter channel; the live run starts anyway`**
  You started with `--channel` or `--freq`, and that channel has no video on it yet. *Check it.* Look at the
  transmitter's channel; the run starts anyway, so you can also just wait for the signal.
- **`no mute-lock (words <X>): this session runs without it, plain bring-up`**
  The mute-lock settings could not be confirmed, so this session runs without them. *Normal* — it is a fallback, the
  session continues. Nothing to do.
- **`REFUSED: RX gain index <N> not proven: read-back '<X>' (want CH0 <Y> CH1 <Y>), ... (rc <N>): no picture; the
  stock gain is restored now`** — the receiver gain step, the last one before the picture goes live.
  The receiver gain was set, but reading it back did not give the expected value, so the picture would not be clean.
  The script has put DJI's stock gain back and stopped. *Problem.* The goggles are safe (the stock gain is back).
  Start again; if it keeps happening, report it with your `summary.txt`.

### While the picture runs

- **`!!! ring C reads foreign records (...): the old ring is read (hook not r13?), expect the rolling wave`**
  During the live picture, samples from outside this project's path appeared. *Problem.* The
  [release steps](../../release/v0.3.1/README.md) say: `foreign` must stay `0.0 %`; if it goes above 0, stop and
  report it. Press Ctrl-C, wait for `RESTORED`, and report it with your `summary.txt` and status lines.
- **`!!! writer <rc>: NO PICTURE (...)`**
  The program that draws the picture onto the screen stopped unexpectedly, so there is no picture. *Problem.* The
  script puts the goggles back and stops. Wait for the restore, then start again and report it with your
  `summary.txt`.

### At the end (the restore)

The restore runs after Ctrl-C, after `--minutes` runs out, and after any error. These lines appear during it.

- **`== restoring (exit rc=<N> at: <stage>), about a minute: do not unplug, do not press Ctrl-C again`**
  The restore has begun. *Normal.* Wait about a minute. Do not unplug the cable. Do not press Ctrl-C again.
- **`!!! RX gain <label> (our mode): restore read-back '<X>' (...)`**
  The receiver gain did not read back as DJI's stock value during the restore. *Check the last line.* The restore
  carries on; the final line will say either `RESTORED` or `!!! NOT FULLY RESTORED`. If it says the latter, follow
  that line.
- **`!!! NOT FULLY RESTORED: power the goggles off and on (everything we change is undone by a reboot)`**
  The restore could not confirm that everything is back. *Problem.* Switch the goggles off and on — that undoes
  everything this project changes. Then report it with your `summary.txt`.

If you had to stop the run by closing the window, or the PC slept, or the cable was pulled, the restore may not have
happened. Reconnect and run `bash analog_stop.sh`, or switch the goggles off and on
([release README](../../release/v0.3.1/README.md), "Stop and restore by hand"). Two lines you may see from it are
normal:

- **`SELinux is enforcing: none of our programs can be running; nothing to restore`** — there is nothing of ours to
  put back. Normal. Done.
- **`no adb: the goggles are not in service mode, so nothing of ours runs (a power cycle returns stock)`** — the
  goggles are not in the mode this project uses, so nothing of ours is running. Normal. A power cycle returns them to
  stock.

## If you mistyped the command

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

## If you run it without `--accept-risk`

Running `bash analog_start.sh` on its own (without `--accept-risk`, and without `--dry` or `--help`) prints the
**RISK NOTICE** and stops. This is normal: the project will not touch the goggles until you accept the risk. Read
[SAFETY.md](../../release/v0.3.1/SAFETY.md) and
[DISCLAIMER.md](../../release/v0.3.1/DISCLAIMER.md), then start with `bash analog_start.sh --accept-risk`.

---

*Every message above is quoted from the scripts and the release README. If you see a message that is not here, or one
whose "what to do" turned out to be wrong, please report it on the
[issue tracker](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues) with your `summary.txt` — that is how
this page stays honest.*