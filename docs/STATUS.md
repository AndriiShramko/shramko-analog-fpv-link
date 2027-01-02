# Status log: Shramko Analog FPV Link

What was done, when, and where the evidence is. Newest first. New work goes to `main`, by pull request; what is in
progress is in the [open pull requests](https://github.com/AndriiShramko/shramko-analog-fpv-link/pulls).

**Goal.** Live analog 5.8 GHz FPV video in DJI Goggles 3, received by the goggles' own radio, with a clean picture
and a glass-to-glass latency of at most 20 ms (ideally under 10 ms, 5 ms as the dream). The goggles must stay
usable: everything we run on them is volatile or reversible.

## Now (2027-01-02): v0.6.0-alpha is the version to use on Goggles 3, v0.11.0-alpha is in its last checks

- **Goggles 3, firmware 01.00.1600:** v0.6.0-alpha, in colour, in the goggles' own menu. v0.6.1-alpha (Screen Cast) is
  held for a check, [#443](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/443).
- **v0.11.0-alpha comes next, on the newest TinkerGlass receiver. Measured on our Goggles 3 (01.00.1600):**
  - **Temporary, 31 December:** 13 starts, and every one came up. After each `end` the program found DJI's screen and
    radio running again. On noise: 56.5 fields per second, 0 lost.
  - **With a live drone, 2 January:** 5 minutes at 59.9 fields per second, 0 lost.
  - **Recording works.** Stop it first, then leave analog: a film that is still running at that moment needs a repair
    before it opens (seen on noise on 1 January and with a live drone on 2 January). Closing it by itself is [#441](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/441).
  - **Permanent, 2 January:** installed in 51 s, and after a restart of the goggles analog came up by itself. After
    `remove` and one more restart the files in `/vendor` equal those from before the install, by SHA-256.
- **Next for v0.11.0-alpha:** the release, together with Shramko Goggles Link 1.10.4, which knows this version. Beside it: start and stop of a recording
  with two pushes of Back ([#442](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/442)), and the cause of one crash of DJI's media services during one of the 13 starts; that
  start and its `end` went through ([#440](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/440)).
- **DJI Goggles N3:** the fix is written and checked on a PC. It comes with v0.11.0 and the next
  Shramko Goggles Link, so wait for these two.

## 2026-12-26: v0.6.0-alpha is the version to use on Goggles 3

- **Goggles 3, firmware 01.00.1600:** v0.6.0-alpha is recommended on the signed channel (serial 10) and is Latest.
- **v0.6.1-alpha is held back (`test`).** After a Screen Cast session the goggles did not answer on service USB at the
  next normal power-on, until they were switched off and on again.
- **Run on 25 December with v0.6.1 on 01.00.1600, without Screen Cast:** Temporary with a live drone on R1 (5658 MHz,
  NTSC, -20 to -21 dB): a moving colour picture, the drone's on-screen readouts legible. Permanent installed, removed
  and installed again, the start files equal to their backup after `remove`. After a normal power-on analog came up by
  itself: its start file ran 15 s after power-on, and the goggles answered on service USB. Then it was removed. A
  power-on after a Screen Cast session was not part of this run, so v0.6.1 stays held back.
- **DJI Goggles N3 (01.00.0900):** [v0.7.0-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.7.0-alpha),
  a pre-release, `test` on the channel. Shramko Goggles Link has a start button for it since 1.9.0. Not run on an N3
  by us.

## 2026-12-18: v0.6.1-alpha - Screen Cast on Goggles 3, reproducible #190 bundle

- **Released:** [v0.6.1-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.6.1-alpha)
  (Latest until it was held back; [notes](../release/RELEASE_NOTES-v0.6.1-alpha.md)), on the signed channel at serial 7 (v0.6.0-alpha now
  `old`; DJI Goggles N3 01.00.0900 moved to v0.6.1-alpha `test`).
- **Screen Cast / LiveView (Goggles 3):** the tinkerglass bundle now carries `network` and `screencast` next to
  `analog`, so the goggles' own Screen Cast works. Off until turned on in the goggles' menu; nothing auto-starts, and
  analog alone does not change the USB mode.
- **Built-from-source, reproducible #190 bundle.** `tinkerglass-0.5.0-dev-90f9dfc-shramko1.zip` sha256
  `2835bee65aaefd9d156c448282d31ef7e1736f65df821dd9070e2970eca6e784` (652874 bytes), upstream commit `90f9dfc` (restores
  RNDIS and the SD card, upstream [#190](https://github.com/tinkerglass-org/tinkerglass/pull/190)), built twice with the
  same bytes (NDK r27b, Node 24.24, pnpm 12.23.0, `SOURCE_DATE_EPOCH`). The orchestrator's install plan is byte-equal to
  upstream `makePlan` at 90f9dfc; tinkerglass SDK 1.4.0, USB bcdDevice 0x0541.
- **N3 and Goggles 2:** unchanged from v0.6.0.
- **Package:** `release/build_zip_v0.6.1.py` builds `analog-v0.6.1-alpha.zip` reproducibly (176 files, 1952973 bytes,
  sha256 `f2b990231b06e44fd4bffd544de46b0702dce33cf515e05f6b02d23f41b367fd`, two builds identical; the published asset
  was re-downloaded and its sha matched).
- **Live run (DJI Goggles 3 of this machine, 18 December):** install, rollback and re-install were byte-for-byte; with
  Screen Cast on and a power-on the PC saw the #190 RNDIS adapter (`usb active`) and adb survived the switch; a live
  analog drone on R1 5658 MHz NTSC gave synced 100 %, 59.9-60.0 fields/s, 0.00 % decoder/ring loss, signal -16 to -22
  dB, a clean legible picture with the drone's OSD readable. The owner confirmed the live video by eye - analog and
  DJI digital alike.

## 2026-12-18: v0.6.0-alpha, one package for Goggles 3, N3 and Goggles 2

- **Released:** [v0.6.0-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.6.0-alpha) ([notes](../release/RELEASE_NOTES-v0.6.0-alpha.md); Latest),
  `analog-v0.6.0-alpha.zip` sha256 `150bd6149c9e8837bd8c4bf6edb8fb0a22a814d7dd7feecf3d20058ba6ec9c6a` (2904371 bytes, built
  twice from `main` with the same result). PRs [#209](https://github.com/AndriiShramko/shramko-analog-fpv-link/pull/209),
  [#210](https://github.com/AndriiShramko/shramko-analog-fpv-link/pull/210), [#214](https://github.com/AndriiShramko/shramko-analog-fpv-link/pull/214).
- **Goggles 3:** the same analog as v0.5.4 (Temporary, Permanent, Pause, Resume, Remove). Run on 18.12 with a drone:
  a fresh power-on brought analog up by itself, picture and recording worked, Pause and Resume worked.
- **DJI Goggles N3 (01.00.0900, root adb):** Try, End, Pause, Resume, built from analog-n3 / AnalG3N / OpenDJI. Only
  `/data/local/tmp` is written. No Permanent: nobody has reported a start after power-on working on 01.00.0900.
  **Not run on an N3 by us** - reports in [#73](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/73).
  One-button (Goggles Link root -> this module's `try`) is a chaining task, not a blocked one; the evidence and the
  single manual step (firmware 01.00.0900) are in [docs/research/n3/N3-one-button-evidence-2026-12-18.md](research/n3/N3-one-button-evidence-2026-12-18.md).
- **DJI Goggles 2:** Try and End after the OpenG2 root and the OpenDJI bench bring-up. **Not run on a Goggles 2 by us**
  - reports in [#75](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/75).
- **Goggles programs** for N3 and Goggles 2 are built from the sources in the package (`models/*/source`), pinned by
  SHA-256; the package refuses a changed file.
- **Channel serial 6:** Goggles Link offers v0.6.0-alpha on 01.00.1600 (v0.5.4-alpha old); a new `models` section lists
  N3 01.00.0900 as `test`.

## Now (2026-12-14, evening): v0.5.4-alpha, the channel list works during a search

- **Released:** [v0.5.4-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.5.4-alpha) (Latest; [notes](../release/RELEASE_NOTES-v0.5.4-alpha.md)),
  `analog-v0.5.4-alpha.zip` sha256 `702c6aa5ff2c62fe68883eed7a6f8995dde1024484f4716cfea57c9f4ced18ab` (1731470 bytes, built three times with the
  same result). PR [#161](https://github.com/AndriiShramko/shramko-analog-fpv-link/pull/161).
- **Fixed:** the owner's report: over a live picture the list opened from the quick bar (Search) showed the channels
  and did not move. tinkerglass' `wait_search()` kept the last list on screen for the ~13 s of a search and dropped
  every button but BACK. Now the joystick moves during the search, OK says the search is still running, and the
  selection stays on the same channel (or All channels) after it. One file of the pinned tinkerglass bundle changed
  (`mods/analog/bin/channels`), with the patch and a dated modification notice in the package.
- **Evidence (DJI Goggles 3, 01.00.1600, 14 December, no drone):** quick bar, console and Select Aircraft paths; with
  this exact zip `status` over a v0.5.3 Temporary (`older_ours`), `end`, `try` (healthy). Over a live picture (drone on
  R1) the list was checked before the fix: it moves once the search has ended.
- **Upgrade:** v0.5.4 installs into its own folder, so a v0.5.0–v0.5.3 install shows as `older_ours`; `remove` or
  `end`, then `install` or `try`.
  The way out of an older install works with v0.5.4 itself (Shramko Goggles Link 1.7.1 runs Stop and Remove with the
  recommended version): on the goggles, over a v0.5.3 Permanent, v0.5.4 `status` (`older_ours`), `boot-off`, `remove`
  (back to stock, checked against the backup); over a v0.5.3 Temporary, v0.5.4 `end`. Then `try` on the same boot.
- **Version channel:** serial 4, 01.00.1600: v0.5.4-alpha recommended, v0.5.3, v0.5.2 and v0.5.1 old.

## Earlier: v0.5.2-alpha, Pause and Resume (2026-12-13, night)

- **Released:** [v0.5.2-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.5.2-alpha) ([release README](../release/v0.5.2/README.md)),
  `analog-v0.5.2-alpha.zip` sha256 `c0092093bf6eb26219587752932ff5806052bc071e4eac95c85842bfae9012af` (1738709 bytes, built twice from the
  same commit with the same result). The tinkerglass bundle on the goggles is the same as in v0.5.0 and v0.5.1.
- **New:** `pause` (tinkerglass' `tgd stop`, never `safe on`; it checks that DJI's screen and radio services run again)
  and `resume` (`tgd start --detach` from the PC, then the health check) for the Permanent mode; `status` says whether
  the installed tinkerglass is this package's (`ours`) and how its session runs (`session`); `install`, `try` and
  `resume` refuse a tinkerglass this package did not install. The backup and `remove`'s copy of tgd moved from
  `/data/local/tmp` to `/data/shramko-analog` (root, 0700) ([#140](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/140), L5 and L6).
- **Evidence (DJI Goggles 3, 01.00.1600, 13 December), with this exact zip:** `install`, `status`, `pause` (5 s, both
  DJI services running), `resume` (53 s, healthy), `remove` checked against the new backup (start files back to the
  backup's bytes, the backup on the goggles deleted), `install` again, and a second `install` refused with exit 3. The
  `remove` of the v0.5.1 install before it ran with a build that differs from this zip only in one line of text.
- **Version channel:** serial 2, 01.00.1600: v0.5.2-alpha recommended, v0.5.1-alpha old.
- **Safety:** an independent security review of the branch before the build: no high findings; the low ones were fixed
  in the release, one is left with its reason in #140.

## Earlier the same evening: v0.5.1-alpha, installable from Shramko Goggles Link

- **Released:** [v0.5.1-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.5.1-alpha) ([release README](../release/v0.5.1/README.md)),
  `analog-v0.5.1-alpha.zip` sha256 `570d9d16e2cef25622d6fd1a2daa2a6a9259019d3d74838fecda057f327ce741` (1731189 bytes,
  built twice from the same commit with the same result). No Git Bash: `analog_cli.py` with `--json` gives Shramko Goggles
  Link one result line with machine codes. `install` leaves tinkerglass' own USB mode off.
- **Version channel:** the signed list `analog-channel.json` on the [`channel`](https://github.com/AndriiShramko/shramko-analog-fpv-link/tree/channel) branch, serial 1
  ([contract](goggles-link-contract.md)). 01.00.1600: v0.5.1-alpha recommended; 01.00.1400: v0.4.2-alpha recommended,
  v0.3.1-alpha old. A new analog version reaches Goggles Link without a new Goggles Link. Checked the way the program
  reads it, on both addresses (GitHub raw and jsDelivr), with all three zips downloaded and their sha256 compared.
- **Evidence (DJI Goggles 3, 01.00.1600, 13 December):** with an earlier build, a real power-off and on (Permanent
  started by itself) and a drone: the channel search found it in 12 s on R1 5658 MHz, NTSC. With this exact zip:
  `status` and `usb-off` both `done`, `on_at_power_on`, healthy, USB mode off.
- **Safety:** an independent security review of the branch before the build (2 medium, 10 low findings). Fixed in the
  release; what is left, with reasons: [#140](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/140).
- **Not done:** `install` with this exact zip (its new step `tgd usb off` was run through `usb-off`); latency not
  measured; one pair of goggles.

## Earlier the same day: v0.5.0-alpha, analog in the goggles' own menu on 01.00.1600

- **Released:** [v0.5.0-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.5.0-alpha) ([release README](../release/v0.5/README.md)):
  ANALOG in *Select Aircraft* on firmware 01.00.1600, two modes. Temporary (`try`): tinkerglass in a RAM disk, nothing
  of it starts after a power-off. Permanent (`install`): tinkerglass installed, starts at every power-on, `remove`
  takes it off. tinkerglass by Zuim, analog mod by MacieGx, AGPL-3.0, pinned bundle `f5042f0`. The code that runs it is
  Shramko Goggles Link's analog menu module ([PR #344](https://github.com/AndriiShramko/shramko-goggles-link/pull/344)).
- **Evidence (DJI Goggles 3, 01.00.1600, 13 December, panel snapshots and adb reads):** Permanent installed with this package, then a real power-off and on: it started by itself (status `on_at_power_on`, start file present, SELinux permissive, adb there without service mode). `remove` on that boot deleted the start file and `/data/tinkerglass`; the start files were stock again. The version that was running stays in `/vendor/tinkerglass` with no start file until the next power-off (it never starts again), and until then `try` and `install` refuse, as they should. Same boot before that: try, end, install, the refusals over Permanent, remove: all as expected.
- **Safety:** install only on clean goggles; a SHA-256 copy of the two start files first; `remove`, `end` and
  `boot-off` work on any firmware; the removal checks the start files every time. An independent safety review held
  the first version; all its findings were fixed and the re-check passed.
- **Not done:** the BACK skip at power-on (tinkerglass' code has it) was not tried; latency not measured.

## Earlier the same day: v0.4.1-alpha, a colour picture started from a PC

- **Released:** [v0.4.1-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.4.1-alpha) (alpha, bench) ([release README](../release/v0.4/README.md)):
  tinkerglass's analog engine (AGPL-3.0) on firmware 01.00.1400, inside the v0.3.1 start-up and restore code.
- **Evidence:** drone run on 13 December, R1 5658 MHz, NTSC, from the PC: colour picture, sync 100 %, noise 0 %,
  losses 0 %, 60 fields per second, signal -23 to -35 dB, no shifted rows. Every run restored cleanly.
- **Two modes:** temporary (nothing stays after power-off): v0.4.1 from a PC on 01.00.1400, or a RAM-only session on
  01.00.1600 (coming in Shramko Goggles Link). Permanent (stays in the goggles, chosen in their menu): the menu install
  on 01.00.1600, in progress; tinkerglass already does it.
- **Hardware:** the v0.4.1 launcher change has not yet been run on goggles. v0.3.1 stays the Latest one-click.
- **Not done:** channel scan, latency measurement, PAL with a drone.

## Previous state (2026-12-11, afternoon): v0.3.1-alpha

- **Released:** [v0.3.1-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.3.1-alpha) (alpha, bench) ([release README](../release/v0.3.1/README.md)).
  Risk and safety first: [SAFETY.md](../SAFETY.md), [DISCLAIMER.md](../DISCLAIMER.md). Agent prompt:
  [AGENT_PROMPT.md](AGENT_PROMPT.md).
- **Flashing bars, much smaller** ([#45](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/45)). The radio's capture stalls while the drone transmits and did
  not mark the holes; the decoder spliced across them. Now the hook marks them and the decoder resyncs. Replay on the
  goggles: lost horizontal sync 468 to 0, vertical drops 377 to 0, unplaced lines 58036 to 127. Live: rows refreshed
  82 % on average (about 66 % before), about 11800 lines per second, foreign 0 %.
- **No black gap every two minutes.** Run on the goggles: one unbroken run of 7 minutes with no restart, started right after a power cycle,
  restored cleanly (drone off in that run).
- **Starts right after a power cycle.** v0.2.0 and v0.3.0 refused there (SELinux hid DJI's process from the check).
- **A live start now asks for `--accept-risk`.**
- **Open:** bands that lag on fast turns ([#58](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/58), [#46](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/46), [#47](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/47)); the
  arm lottery ([#36](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/36)); latency not measured ([#37](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/37)); black-and-white
  ([#20](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/20)); +5 ms by model from the whole-field writer ([#44](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/44)).
- **Next:** my own development is paused for a while. The tasks by level are in [#28](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/28).

## Previous state (2026-12-11, midday): v0.3.0-alpha

**What works, what does not and what we tried, on one page: [KNOWLEDGE.md](KNOWLEDGE.md).** Read it before you start.

- **Released:** [v0.3.0-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.3.0-alpha) (alpha, bench) ([release README](../release/v0.3/README.md)).
- **The rolling wave is gone.** Ring C (no foreign window) plus a writer that shows each field whole. Live with the
  drone: 15 minutes, 7.7 minutes of signal at about 8970 lines per second, foreign 0.0 % in every second, `RESTORED`.
  I looked at it twice on my stand and found it flyable ([journal](journal/2026-12-11-goggles3-clean-picture.md#v030-alpha-live-with-the-drone)).
- **Its price:** about +5 ms by model, from the whole-field writer (`--fsync`). `analog_start.sh --writer front`
  removes those ~5 ms and brings the tear back (not the big wave). Getting both is [#44](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/44).
- **Open:** bars that flash now and then (Help wanted: [#28](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/28).); the arm lottery ([#36](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/36)); the latency is
  not measured on v0.3 ([#37](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/37)); black-and-white ([#20](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/20)); a fixed gain
  ([#33](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/33)); about 9000 of 15734 lines per second ([#35](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/35)).
- **Next:** my own development is paused for a while. The open problems are tasks by level in
  [#28](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/28); pull requests are welcome.

## Previous state (2026-12-11, night)

**What works, what does not and what we tried, on one page: [KNOWLEDGE.md](KNOWLEDGE.md).** Read it before you start.
**The plan, and how you can help: [PLAN.md](PLAN.md).** Task branches: [contribute/TASKS.md](contribute/TASKS.md).
The night with numbers: [journal/2026-12-11](journal/2026-12-11-goggles3-clean-picture.md).

- **Released:** [v0.2.0-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.2.0-alpha) (bench only): the first **clean** analog picture on DJI Goggles 3 through
  its own radio, in the right eyepiece as worn ([release README](../release/v0.2/README.md)).
- **The noise was receiver overload.** At DJI's gain the drone's signal collapsed onto one axis. At RX gain index 0:
  0.4 % noisy lines with the drone 3-5 m away (16.7 % before), 0.8 % on the close stand with the test chart found in
  7 of 7 frames (26.5 % and no chart before).
- **Also new:** decoder r12 skips the part of the capture ring the radio's own DMA writes into, and smooths the
  picture lightly.
- **Seen by eye with the drone (11 December, about 01:15):** the picture is clean, but black-and-white, and when the
  drone pans a wave of rows rolls from bottom to top. Not flyable yet. Start, the gain read-back and the picture
  worked; 8700-9400 lines per second reached the screen. The run ended with `RESTORED`: every setting we changed read
  back as DJI's and DJI's app kept running.
- **Latency is not proven.** A response shows 35-55 ms after a flash (median about 48 ms) on 19 % of the flashes; the
  test needs 25 %.
- **Limits:** gain tested up to 5 m, about 9300 of NTSC's 15734 lines per second, NTSC only, one eyepiece, start from
  a PC, firmware 01.00.1400 on one unit.

## Next, as planned that night

1. The wave on movement: the cause is found and the fix is shown on the goggles with a replayed signal. Next: the live
   check with a drone, then a release with the fix ([journal](journal/2026-12-11-goggles3-clean-picture.md)). Then colour.
2. An automatic receiver gain, so the picture holds at any distance.
3. Fewer lost lines; the receiver spur texture; the arm state after a bring-up.
4. The first proven glass-to-glass number (the probe misses about half of the flashes today), then less latency
   release by release toward 20 ms.
5. The controller on the goggles; a menu item and a power-on start only later, when the owner decides.

## Previous state (2026-12-10, evening)

**Priority:** a clean, flyable picture first, even at 30-50 ms of latency, steady with either antenna and at any
distance. Then less latency with every release; the goal of at most 20 ms stays.

- **Released:** [v0.1.0-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.1.0-alpha)
  (bench only): analog video on DJI Goggles 3 with its own radio, in one eyepiece (the right one as worn, per our recordings; if you see nothing, look with the other eye). Release check with the drone: 3 min
  on R1, 6956 lines/s on average (NTSC sends about 15734), listen 100 %, coverage 93.5 %, clean restore
  ([release README](../release/v0.1/README.md), [journal](journal/2026-12-10-goggles3-night.md#first-release-v010-alpha-10-december-midday)).
- **The picture is noisy** (coloured sparkle, torn lines). The cause is not established yet.
- **Radio:** with the mute-lock the radio listens 100 % of the time and about 93 % of the air time arrives. After a
  bring-up the capture is still good or bad by chance: v0.1 checks it with a 15 s row and brings up again; a newer
  probe tells in about 1 s. In the bad state the radio dumps at 30.72 MS/s for part of each scan cycle.
- **Latency is not measured.** The first loop number (47.5 ms median) was withdrawn: shifted schedules gave the same.
  The daemon's "28 ms" was an artefact of its time model. Model estimate: mean about 25-31 ms, p95 about 45-70 ms.
- **Built and tested on the PC, not yet on the goggles:** the two-rate tracker keyed on the radio state, stalls
  counted into the time index, a steadier vertical lock, a loop analysis that refuses numbers without a response.
- **Drone window 3 (19:14-19:17) was aborted at the scan.** Every probe got 0 lines and the script stopped with "NO
  VTX". The cause was not the signal (R1 at -38 dBm, as in window 2): the probes ran in a bad arm state at about 10 %
  ring coverage (10.1 / 8.8 / 9.4 / 8.3 / 11.6 %, then 85.6 % on the sixth probe). The pre-check had read GOOD
  14 minutes earlier (its last capture already read 63.97 %, and nothing gated on it) and nothing checked again before the drone step. Exit and restore were clean. Window 3 ran the
  daemon build r8, which needed 3 arm attempts on 5 of 5 starts with the drone on; the release build r11 needed 1 on
  10 of 10 in window 2. Our reading, not proven: r8 fails the arm with a real signal.
- **Tested without the drone:** 37 of 37 r8 stream starts (probes and arm starts) over noise armed on the first attempt (re-tunes, scans,
  600 s idle, writer pattern: none flipped the state). The arm state is not fixed at bring-up: it changes after scans
  and stream starts. A slot lock from AnalG3N is reversible but no cure (good 4 of 6 with and without). In the
  10 % state the ring repeats every sample; 2x readers reach only about 43 %. One register reads like the stock
  5200 MHz scan slot in that state; being tied down.
- **Replay through the whole chain works without the drone:** the window-2 air capture, played on the goggles in real
  time, reaches the right eyepiece through the decoder and writer for each build tried.
- **Fixes:** a coverage gate on every probe and run (under 75 % = "arm BAD", re-arm and retry, never "no video"),
  an arm check right before the drone step, and every decoder build tested by replay of a recorded drone signal on
  the goggles before any drone window. The gate passes 80 checks on the PC; not yet run on the goggles.
- **Launch architecture decided:** start from the PC only for now, with protection and rollback from the start. The
  code is built around one controller on the goggles (`odji_ctl`: `start`, `stop`, `status`, `scan`, `selftest`, one
  `restore_all`), so a menu item and a power-on start can call it later without rewrites. The power-on start is
  designed (crash-loop guard, persistent "touched" flag, recovery on start, full rollback) and **not installed**.
- Details: [journal, evening](journal/2026-12-10-goggles3-night.md#evening-window-3-aborted-and-what-we-changed).

## Previous state (2026-12-09 and the night to 10 December)

Full day log with numbers, problems and fixes:
[journal/2026-12-09-goggles3-hardware-day.md](journal/2026-12-09-goggles3-hardware-day.md).

- **2026-12-10 night:** mute-lock works with our dump (ARM2): power in 100 % of 6951 records, no 0.5 s cycle (stock: floor 62 %); live coverage about 90 % with pieces (90.4-90.8 %). Open: the arm after bring-up is a lottery (GOOD/BAD/NOSTART). [journal](journal/2026-12-10-goggles3-night.md), [display study](latency/DISPLAY-ROUTE.md).
- **First live analog picture through the whole chain on Goggles 3, 2026-12-09.** Radio core reaches 1012 records/s in the bench, live time coverage 86.7-90.5 % (65 % before the fix; 929 of 1000 records/s). The earlier "88 %" counted record and gap events, not time. We also found the stock radio idle-scan cycle (about 0.5 s, three states) in our stream: about 60 % of records carry no drone until the mute-lock is tried ([verdict](latency/ECOSYSTEM-VERDICT.md)).
- **Radio-core kernel now fits the budget on the goggles** (round 4, evening). We moved the lookup table and the
  working buffers into free ITCM next to the hook, with a write-readback check before use. The kernel costs
  **31.9 cycles per sample (was 105.5; budget 40.6)**. The full record loop now runs at **611 records/s (was 367)**,
  and the daemon on live air at **483 records/s (was 337)**; we need 1000. Guards against out-of-range memory
  accesses passed (a bad request is refused, nothing is written), with no hang or reset in the whole run. What is
  left: the record-loop kernel (48 cycles per sample, record stores into slow hook RAM) and the USB write (27.5 % of
  the loop). Next: 1-byte-per-step records (ABS8), build each record in ITCM and burst-copy it, and find out whether
  the USB write holds the CPU.
- **First picture through our whole chain on the goggles screen** (18:01, from a recording, no radio): daemon replay
  in real time -> streaming decoder -> rows in shared memory -> our front-buffer writer -> VIDEO0, filmed by the GoPro.
  92910 rows in 6.6 s (NTSC rate). Row age from decoder to screen memory: p50 0.033 ms, p99 under 0.5 ms. Flash
  test: all 1080 rows white in 243-289 us, flashes exactly 2.000 s apart. The remaining blocker for live video is
  the radio core (below).
- **All four parts of the streaming path ran on our Goggles 3** (bench, no drone, noise and test vectors), with clean
  stops and DJI's process untouched.
- **Bottleneck: the radio core.** The live stream delivers 337 of the 1000 records per second we need. The kernel
  costs 105.5 cycles per sample against a 40.6 budget, because the M7 runs with caches off and our data sits in slow
  RAM. Next: the "ABS8" kernel (estimated about 26 cycles, not measured) with its table in proven free fast memory.
- **Herringbone root cause found** (offline, verified): overloaded receiver lanes, not a spur. Fix: choose the antenna
  by an overload detector, and keep the VTX at low power and a few metres away in tests.
- **Display writer:** paced to the active panel mode (100.08 or 59.91 Hz, DJI switches it), all exit paths restore
  the plane, no tear on the composed screen.
- **Lesson worth sharing:** "free" memory must be proven by write-readback. A read-only probe took 0x200c0000 (no
  memory there; DTCM is 640 KiB) for free.

## Previous state (2026-12-08, evening)

- **Streaming low-latency path: being built**, in four parts worked on in parallel. The contract (wire format,
  decoder API, shared memory to the display writer) is in [`demod/stream/`](../demod/stream/README.md); so far it is
  headers only:
  - a continuous FM phase stream from the radio core (Cortex-M7) in 1 ms chunks, with micro-benchmarks of that core;
  - a streaming NTSC decoder that outputs each line as soon as it arrives and keeps line numbers through a missing
    vertical sync or a gap;
  - our own writer for the goggles' VIDEO0 display plane (the method of the natartos and tinkerglass projects);
  - the daemon's stream mode: async USB, real-time scheduling, rows to the display writer through shared memory.
- **Herringbone:** next step is per-antenna I/Q and DC correction, tested offline on recordings
  ([plan](latency/PRIOR-ART.md#5-herringbone-and-missing-v-sync)).
- **Prompts for contributors** (pure DSP, synthetic data, measurements, research):
  [Discussion #14](https://github.com/AndriiShramko/shramko-analog-fpv-link/discussions/14).
- **Recorded data for PC work:** five real I/Q recordings from our goggles in
  [`demod/data/`](../demod/data/README.md) (CC BY 4.0).

## Done

### 2026-12-11 (and the night before)

Details and numbers: [journal](journal/2026-12-11-goggles3-clean-picture.md).

| Time | What |
|---|---|
| 10.12, 21:45-22:30 | Window 4 and replay: decoder r12 `fmask` cuts noisy lines by 71 % on the recording |
| 10.12, 23:51 | Window 5: the raw I/Q samples collapse onto a line with the drone on: overload |
| 00:23 | Window 6: **RX gain index 0 gives the first clean picture** (16.7 % -> 0.4 % noisy lines) |
| 00:36 | Window 7: clean on the close stand too, chart 7 of 7; latency response visible, not proven |
| 01:02 | v0.2 package: start and restore pass on the goggles without the drone |

### 2026-12-10

Details and numbers: [journal](journal/2026-12-10-goggles3-night.md).

| Time | What |
|---|---|
| night | Mute-lock works with our capture: power in 100 % of records, the 0.5 s scan cycle gone |
| 03:00-04:00 | Bad arm explained (30.72 MS/s on one radio state); `armdiag` detects it in about 1 s |
| 09:05-09:25 | Two-rate tracker v1 on the goggles: removes rejects, does not restore coverage (dead end) |
| 09:40-09:51 | Drone window 2: listen 100 %, coverage 92.8 %, 9377 lines/s; latency numbers withdrawn by their controls |
| 12:11-12:17 | Release package checked with the drone: picture in the right eyepiece as worn, 6956 lines/s |
| 12:30 | **First public prerelease v0.1.0-alpha** |
| 15:xx | AnalG3N read in full and run on our unit (volatile, no drone): loads on 01.00.1400; our bring-up restores everything after it; not installed persistently |
| 16:4x | Slot lock (AnalG3N): reversible, but no cure for the arm lottery (good 4 of 6 with and without) |
| 19:14-19:17 | Drone window 3 aborted at the scan: probes in a bad arm state at about 10 % coverage, not a signal problem; clean exit |
| 19:2x-19:5x | No-drone tests: 37 of 37 r8 starts over noise armed first time; no trigger found |
| 20:04 | Replay of the window-2 air capture on the goggles through the whole chain to the eyepiece: works for every build tried |
| evening | Coverage gate and arm check before the drone step (PC tests pass); decision: start from the PC only, one controller on the goggles, power-on start designed and not installed |

### 2026-12-09

Bench day on our Goggles 3, no drone. Details and numbers: [journal](journal/2026-12-09-goggles3-hardware-day.md).

| Time | What |
|---|---|
| midday | Radio-core stream hook on hardware: test vectors 0 mismatches, live noise 248 records/s (need 1000); kernel 107.1 cycles per sample against a 40.6 budget |
| 13:07 | Display writer on hardware: clean exit paths; the panel ran at 59.912 Hz, not 100.08 |
| 17:10 | Herringbone traced to overloaded receiver lanes (offline, verified); not a spur |
| 17:14 | Display writer at 100 Hz: frame interval p50 9.99 ms, push to display p50 12.91 ms |
| 17:45 | Correction: 0x200c0000 is not memory (DTCM is 640 KiB); free memory now proven by write-readback |
| 17:54 | Daemon live 337 records/s (was 248); the M7 is the limit, not USB |
| 18:01 | **First picture through our whole chain on the goggles screen** (recording -> decoder -> shared memory -> front buffer -> VIDEO0); decoder to screen memory p99 under 0.5 ms |

### 2026-12-08

Times are CET (UTC+1), taken from the commit dates.

| Time | What | Evidence |
|---|---|---|
| 17:57 | Decoder: field-parity rounding fixed per line (Q1); our own arctangent fit, 2.5× more accurate at the same cost (Q10) | [DECISIONS](latency/DECISIONS.md), `1aa4056` |
| 17:44 | Survey of open low-latency projects (analog SDR video, TBCs, digital FPV, display genlock, MCU DSP, the Goggles 3 community) and what we adopt | [PRIOR-ART.md](latency/PRIOR-ART.md) |
| 17:16 | Latency hunt: per-stage budget of today's path and of three target tiers (a model; glass-to-glass not measured yet); first read-only measurements on the goggles: streaming-decoder speed (81.9 ns per sample, so NEON is needed), CPU clock and load, memory, SELinux, IRQ affinity | [LATENCY-HUNT.md](latency/LATENCY-HUNT.md) |
| 16:55 | Decoder, offline on recordings: per-snapshot antenna choice (MRC by default, one antenna alone when the other is more than 3× noisier; textured rows 34.8 % → 3.3 % on one capture), TBC-style level clamp (row-to-row jump 9.1 → 1.8); herringbone traced to the radio side | [HERRINGBONE](../demod/cvbs_snap/HERRINGBONE-2026-12-08.md) |
| 16:27 | **Live test with a real analog drone**: both antennas 0 ‰ FM clicks and 132–158 lines in every snapshot that had a vertical sync; antenna `ant3` alone 0 lines at the same spot | [LIVE-2026-12-08](../demod/cvbs_snap/LIVE-2026-12-08.md) |
| 15:24 | First read-only look at the display path: main panel output `vop0` at 100 Hz, `vop1` at 59 Hz, GUI and video planes, a Pixelworks Iris processor in front of the panels | [notes-claude.md](latency/notes-claude.md#3a-q5-first-read-only-look-at-the-display-path-2026-12-08-measured-on-the-goggles), `0aac92f` |
| 15:22 | **First clean analog picture** on Goggles 3 from the internal radio (`cvbs_snap`); shared multi-agent latency task opened | [demod/cvbs_snap](../demod/cvbs_snap/README.md), [docs/latency](latency/README.md) |
| 14:13 | OpenDJI bringup reproduced on our goggles: hook installs in RAM, radio retunes to 5.8 GHz, live RF spectrum on screen | [opendji-internal-sdr](recon/opendji-internal-sdr.md) |
| 13:42–13:49 | All 13 delivered OpenDJI artefacts rebuilt byte-identical from source (5 binaries, then 8 UI mods) | same |
| 10:35 | OpenDJI's internal Sparrow2 SDR identified as the access key; strategy pivot | same |

### 2026-12-07

Recon of the radio path, by reads plus volatile changes in RAM only (a SELinux switch and probe commands to the
radio; nothing written to flash): the Sparrow2 radio answers on its own DUML address, the stock command surface has
no analog receive mode, the radio's configuration files hold no analog path, and the community question was
prepared. Details: [docs/recon/](recon/).

### 2026-12-05 to 2026-12-06

Project scaffold, feasibility analysis, research digests, safety rules for agents and contributors
([FEASIBILITY.md](FEASIBILITY.md), [AGENTS.md](../AGENTS.md), [SECURITY-REVIEW.md](../SECURITY-REVIEW.md)).

- 2026-12-08: streaming lanes A-D handoff (laptop tester hit its subscription limit) is on branch wip/stream-lanes-handoff. Start with wip/stream-lanes/HANDOFF.md: lane state, hardware findings (tmpfs rows shm PASS, VIDEO0 plane visible with order 2), open defects C1-C5, next steps, safety rules.
