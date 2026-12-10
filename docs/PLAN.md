# Plan: what is done, what we do now, what comes next, how you can help

One page for users and helpers. Updated **10 December 2026, evening**. The dated log with evidence is
[STATUS.md](STATUS.md); what works, what is a dead end and what is open is [KNOWLEDGE.md](KNOWLEDGE.md); the day
with every number is the [10 December journal](journal/2026-12-10-goggles3-night.md).

## Goal

A **clean analog 5.8 GHz FPV picture on DJI Goggles 3, received by the goggles' own radio** (no extra receiver),
with **at most 20 ms from the camera lens to your eye** (glass-to-glass), and then lower: under 10 ms if we can.
The goggles must stay usable: everything we run on them is volatile or reversible.

Priority today: a clean, flyable picture first, even at 30-50 ms, steady with either antenna and at any distance.
Then less latency with every release.

## Done

- **First public prerelease** [v0.1.0-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.1.0-alpha)
  (bench only, firmware 01.00.1400): live analog video from a drone in one eyepiece (the right one as worn).
  Release check with a drone: 3 minutes on R1 5658 MHz, 6956 video lines per second on average (NTSC sends about
  15734), the radio listened 100 % of the time, coverage 93.5 %, clean restore
  ([release README](../release/v0.1/README.md), [journal](journal/2026-12-10-goggles3-night.md#first-release-v010-alpha-10-december-midday)).
- **The radio listens all the time** with the mute-lock (AnalG3N, free-visor): power in 100 % of 6951 records, the
  stock 0.5 s scan cycle gone ([KNOWLEDGE](KNOWLEDGE.md#radio-core-the-hook-on-the-sparrow2-cortex-m7)).
- **Whole chain on the goggles:** radio-core hook, FM phase stream, streaming NTSC decoder, our display writer.
  Decoder to screen memory p99 under 0.5 ms ([9 December journal](journal/2026-12-09-goggles3-hardware-day.md)).
- **Replay through the whole chain, no drone** (10 December, evening): a recorded drone signal from window 2 played
  on the goggles in real time reaches the right eyepiece through the decoder and the writer, filmed by the stand
  camera, for each of the three builds we tried. This is now the test every new decoder build passes before a drone
  window ([journal](journal/2026-12-10-goggles3-night.md#evening-window-3-aborted-and-what-we-changed)).
- **Honest latency tooling:** the loop analysis refuses numbers when the probe never saw the stimulus
  ([rig_analyze.py](latency/tools/rig_analyze.py)). The first loop number (47.5 ms) was withdrawn by that control.
- **Launch architecture decided** (below, under "Doing now").

## Doing now

- **The arm state.** After a radio bring-up the capture is sometimes good (about 93-95 % coverage) and sometimes
  bad. The worst bad state streams about 10 % of the air time: the radio's dump runs at twice the rate and repeats
  each sample. We are tying it to one radio register that reads like the stock 5200 MHz scan slot (bandwidth 5, state
  0x0856). This is our current reading, not proven.
- **Why one build fails the arm with a real signal.** In drone window 3 the decoder build r8 needed 3 arm attempts
  on 5 of 5 stream starts with the drone on; the release build r11 needed 1 attempt on 10 of 10 starts in window 2.
  Our reading: r8 had never seen a real signal before window 3. A mitigation (tune 5200 MHz first) is built and in
  review.
- **A gated drone script.** Every probe and every run now checks ring coverage: below 75 % it reads "arm BAD", not
  "no video", re-arms and tries the same channel again. An arm check runs right before the drone step. Tested on the
  PC (80 checks pass); not yet run on the goggles.
- **The controller.** We start the analog mode from the PC only for now, and the code is built around **one
  controller on the goggles** (`odji_ctl`, verbs `start`, `stop`, `status`, `scan`, `selftest`, and one
  `restore_all`). A goggles menu item and a power-on start can call the same controller later without rewrites. The
  power-on start is designed with a crash-loop guard, a persistent "touched" flag, recovery on start and a full
  rollback. **It is not installed**, and will not be until the owner decides so.

## Next, in order

Each step has a decision point: it moves on only on measured evidence.

1. **A full rehearsal without the drone**, on the goggles, with all the new gates, and each new decoder build
   replayed from a recorded drone signal to the eyepiece. *Decision:* only a build that shows a picture in replay goes
   to the drone.
2. **Drone window 4, short:** the release build r11 as the base (test chart and flash), then one row that decides
   between r11, r8 and r8 with the 5200 MHz pre-tune (about 25 s). *Decision:* the build that arms on the first
   attempt with a real signal becomes the base for v0.2.
3. **Fix or work around the arm state**, then coverage toward 99 %. *Decision:* if a re-arm clears the 10 % state on
   the real goggles, the gate plus re-arm is the workaround; if not, we find the writer of the 2x rate.
4. **Clean mode (v0.2).** The picture is still noisy (coloured sparkle, torn lines) and the cause is not established:
   holes in the record, FM clicks, close-range overload, record format, line placement or the display path. Ideas:
   a sync slice taken from the back porch of each line, a flywheel that coasts at most 2 strips, a despiker (the
   first three from AnalG3N's MIT-era code, with credit), holding the previous line where data is missing.
   *Decision:* an idea goes to the goggles only if it raises clean rows on recorded captures, with its cost in
   milliseconds; then replay on the goggles; then the drone.
5. **The first real glass-to-glass number.** *Decision:* we publish a number only when the probe proves it sees the
   stimulus (the loop analysis finds a response, not `NO RESPONSE`).
6. **Less latency, release by release**, toward at most 20 ms: lost rows and fields first, then the receiver, then
   the panel lock. Model estimate today (not a measurement): mean about 25-31 ms, p95 about 45-70 ms.
7. **The controller:** the PC entry first; the menu item and the power-on start later, only when the owner says so.
   *Decision:* the controller passes host tests built on real replies and restores the goggles to stock on every
   exit.
8. **Colour** (issue [#20](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/20)): v0.1 shows grey
   only, and NTSC only.

## How you can help

Pick a task by what you have. The full index of task branches, each with a full description and a ready prompt, is
**[contribute/TASKS.md](contribute/TASKS.md)**. Levels, issues and the safety rules are in the
**[contributor guide](contribute/README.md)**.

- **With your own AI agent** (Claude Code, Codex, Cursor, Gemini CLI, Copilot and others): check out a task branch,
  paste the prompt from its `docs/tasks/<name>.md` into your agent, read the change, run the tests and
  `python -X utf8 -I security/scan_contribution.py --all` (0 BLOCK), and open a pull request to that task branch.
  Say which model you used.
- **As a programmer** (C, embedded, DSP, radio): every task file has a section "If you are a programmer" with the
  spec. The pro tasks (arm state, colour, decimation) are open problems with numbers.
- **With your own DJI Goggles 3:** report your firmware version (issue
  [#27](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/27)). Our work is verified on 01.00.1400
  only; do not change your firmware for us. Read the [safety rules](contribute/README.md#5-safety-rules-for-anything-that-touches-real-goggles)
  and the [release README](../release/v0.1/README.md) before anything touches your goggles.
- **Without any hardware:** most tasks need only a PC and recorded or synthetic signals: the replay bench, the
  clean-picture decoder ideas, the controller's host tests, the latency analysis tool, the menu design, research and
  documentation (issues [#25](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/25),
  [#26](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/26)).

## How we publish progress

- **`main`** is updated at every verified milestone: STATUS, KNOWLEDGE, this plan and the journal.
- **A journal per day** in [journal/](journal/), one table per session: problem, what we did, result, with numbers.
  Withdrawn numbers stay in the journal with the reason.
- **Work in progress** lives on
  [`collab/analog-low-latency`](https://github.com/AndriiShramko/shramko-analog-fpv-link/tree/collab/analog-low-latency);
  helper tasks live on their own `task/...` branches ([TASKS.md](contribute/TASKS.md)).
- **Releases** are bench-only prereleases with full source, licence texts and a rebuild script.
