# Tasks: what to do, what you can do, how you can help

## Open problems, 11 December 2026: pick one

v0.2 gives a clean picture in the goggles. It is black-and-white, it shows a wave of rows when the drone pans, and
the latency is not proven yet ([journal](../journal/2026-12-11-goggles3-clean-picture.md)). Below are the problems
between that and a picture you would fly with. Each has one GitHub issue with:
- the numbers we measured;
- the files and data to start from;
- what "done" means;
- a ready prompt for your AI agent.

**Good for an AI agent** means everything in your part runs on a PC. Anything that has to run on real goggles, we
run on ours, and we post the output in the issue.

### Start here (good for an AI agent, a PC is enough)

1. **[#32](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/32) Why the samples collapse when the
   receiver overloads.** Raw dumps from our radio are in the repository. The work is numpy analysis, and the answer
   tells us how the automatic gain must work.
2. **[#20](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/20) Colour.** The public recordings seem
   to carry an NTSC colour burst. Add chroma to the Python reference decoder and show a colour frame.
3. **[#33](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/33) Automatic gain for range.** Build a
   controller and a simulator from the gain table we measured, and show it does not hunt.

### All open problems

| # | Problem | Issue | Level | Your part runs on | Needs our goggles for the proof |
|---|---|---|---|---|---|
| 1 | Rolling wave on pans: check our two-cause model; the compositor route against the tear | [#31](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/31) | pro | PC: a model and a design | yes, a GoPro at the eyepiece |
| 2 | Colour (NTSC chroma) | [#20](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/20) | pro | PC, recordings in `demod/data` (**good for an AI agent**) | later, live |
| 3 | Automatic receiver gain for range | [#33](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/33) | heavy | PC: a controller and a simulator (**good for an AI agent**) | yes, a gain sweep |
| 4 | Both antennas combined in the live stream (MRC) | [#34](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/34) | pro | PC: a C kernel and host tests (**good for an AI agent**) | yes, a live run |
| 5 | Get back the quarter of the signal lost to the radio's own DMA window (the main cause of the wave) | [#35](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/35) | pro | PC: a ring simulator | yes, a drone run |
| 6 | The bring-up lottery: why the radio sometimes dumps at 2x rate | [#36](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/36) | pro | PC: analysis and read-only checks | yes, we run your checks |
| 7 | Why the samples collapse onto one line when the receiver overloads | [#32](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/32) | heavy | PC, raw dumps in `demod/data/raw-2026-12-11` (**good for an AI agent**) | no |
| 8 | An independent glass-to-glass latency measurement with a 240 fps camera | [#37](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/37) | heavy | PC: method and tool on synthetic videos (**good for an AI agent**) | yes, we film the stand |
| 9 | Start from the goggles menu and at power-on: design only | [#38](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/38) | heavy | PC: reading sources, writing a design (**good for an AI agent**) | nothing is installed |

### What we know about each, in short

**1. Rolling wave ([#31](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/31)).**
- **Known:** two causes, found in a PC model and then on the goggles with a replayed pan; **fixed in v0.3 and confirmed live with a drone**. What is left here: check the model, and the compositor route ([journal](../journal/2026-12-11-goggles3-clean-picture.md#the-rolling-wave-two-causes-found-the-same-night)).
  - **The wave:** the 4 ms hole every 16 ms in the capture ring (problem 5) climbs about 10.7 lines per field. 23 % of the rows on screen are 2 or more fields old.
  - **A tear on top:** the writer draws into the buffer the panel is scanning out (100.079 Hz against 59.94 Hz fields): 29.7 % of refreshes.
  - **The fix:** a ring without the hole plus field-by-field display (`--fsync`), shipped in v0.3. In the model: 0.3 % old rows, no tear, +4.8 ms. On the goggles, with the replayed pan, the bar stays straight.
- **Your part:** an independent model that checks ours, and the route [AnalG3N](https://github.com/0x796935/AnalG3N) uses against the tear: whole frames pushed through DJI's compositor, with its latency compared with `--fsync`.
- **Start from:** `sdr_plane_out.c` and `plane_core.h` in the [v0.1 release source](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/release/v0.1-alpha/release/v0.1/source/README.md), and [DISPLAY-ROUTE.md](../latency/DISPLAY-ROUTE.md).
- **Done:** the model reproduces both causes (or explains where it differs), shows no tear for the vsync routes, and gives the latency of each.

**2. Colour ([#20](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/20)).**
- **Known:** in `s8_1` and `s8_6` the burst window shows a tone at 3.58 MHz, +10 to +12 dB over its neighbours (a quick check, to confirm). The stream is an int8 discriminator output at 15.36 MS/s, so 3.58 MHz fits; v0.2's smoothing along the line may cut it.
- **Start from:** [`demod/fm_ntsc.py`](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/collab/analog-low-latency/demod/fm_ntsc.py) and [demod/data](../../demod/data/README.md).
- **Done:** colour PNGs, the effect of int8 and of the smoothing on chroma, and the cost per field.

**3. Automatic gain ([#33](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/33)).**
- **Known:** stock gain at 30-50 cm gives 26.5 % noisy lines; gain index 0 gives 0.8 %. At 3-5 m: 16.7 % at stock, 0.4 % at index 0. Index 9 changed the register but not the level. A gain change is about 210-225 register writes.
- **Start from:** the table in the issue and the overload measure in [`demod/dsp/antsel`](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/collab/analog-low-latency/demod/dsp/antsel/README.md).
- **Done:** a controller that does not hunt, on a simulator with several unknown gain maps, plus the hardware sweep we should run.

**4. Two antennas combined ([#34](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/34)).**
- **Known:** on `t_a0c` the snapshot decoder gives 0 / 102 lines from each antenna alone and 142 combined. On `b5_0c` plain combining loses (23 lines against 63). The live stream chooses one antenna per 1 ms. The kernel runs at 31.9 of 40.6 cycles per sample. Read the patent note in [THIRD_PARTY.md](../../THIRD_PARTY.md).
- **Start from:** `ap_ph_kernel.h` in the v0.1 release source, `demod/dsp/antsel`, and the bench of #17.
- **Done:** an integer kernel with a cycle estimate, and host tests against selection.

**5. Lost DMA window ([#35](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/35)).**
- **Known:** a foreign writer owns 25 % of the 245760-step capture ring, which flags 31 % of 1 ms records. The hole this leaves is the main cause of the rolling wave (problem 1). A smaller ring inside the clean part gave 0 foreign records of 14200 on our goggles, at +0.75 ms median lag. It has not run with the drone yet, and at 2x rate it can lose a lap.
- **Start from:** `s2_ap_hook.c` and `ap_ph_kernel.h` in the v0.1 release source.
- **Done:** a ring simulator that reproduces 25 % / 31 %, and a reader rule with its lap-loss rate and lag cost.

**6. Bring-up lottery ([#36](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/36)).**
- **Known:** the outcome is good (93-95 %), mixed (about 50 %) or 2x (about 10 %). A slot lock makes it binary but still good only 4 times in 6, so the rate seems latched at bring-up. One register word differs: `0x00040a00` against `0x00050856`.
- **Start from:** the branch `task/arm-state` (below).
- **Done:** hypotheses, each with a read-only check that can kill it.

**7. Samples collapse on overload ([#32](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/32)).**
- **Known:** at stock gain with the drone close, the post-tap circularity is 0.78-0.80 (drone off: 0.02-0.24). At the adc tap with the drone at 3-5 m, every sample has I or Q at ±2047, yet circularity is 0.03. Five discriminators fail the same way on these samples.
- **Data:** [`demod/data/raw-2026-12-11`](../../demod/data/raw-2026-12-11/README.md), 8 dumps, 2.9 MB.
- **Done:** the adc tap's layout settled, the stage that collapses the signal found or bounded, and a cheap overload flag.

**8. Independent latency ([#37](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/37)).**
- **Known:** our in-chain probe sees a response 35-55 ms after a flash (median about 48 ms) on 19 % of flashes; the test requires 25 %, so it is not a measurement yet.
- **Start from:** the branch `task/latency-g2g` (below).
- **Done:** a tool that recovers known delays within one camera frame on synthetic videos, and says `NO RESPONSE` when there is none.

**9. Menu and power-on start, design only ([#38](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/38)).**
- **Known:** the controller's verbs and the guard are on `task/goggles-controller`, the menu item on `task/menu-integration`. Nothing goes on goggles without my word.
- **Done:** where a power-on start could live without breaking our safety rules, and every failure ending in stock digital video, with sources cited.

## Task branches

Each task below has its own branch. On that branch, the file `docs/tasks/<name>.md` describes the task in full: the
goal, why it matters now, what already exists, the steps, what "done" means, how to test it without goggles, the
level and time, a ready prompt for your AI agent, and spec notes if you are a programmer. Updated
**10 December 2026, evening**; since then [v0.2](../../release/v0.2/README.md) cured most of the noise (the receiver
was overloaded: [journal](../journal/2026-12-11-goggles3-clean-picture.md)), so the picture tasks now aim at lost lines,
the receiver spur and long range. Why these tasks and in what order: [PLAN.md](../PLAN.md). What is proven and what is
a dead end: [KNOWLEDGE.md](../KNOWLEDGE.md).

| Branch | What | Level | Needs goggles / drone | Related issue | Status |
|---|---|---|---|---|---|
| [`task/replay-bench`](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/task/replay-bench/docs/tasks/replay-bench.md) | A PC bench that runs recorded drone captures through the decoder and scores the picture (clean rows, synthetic truth), not the line count | medium | no / no | [#23](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/23), [#22](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/22), [#24](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/24) | open |
| [`task/clean-picture`](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/task/clean-picture/docs/tasks/clean-picture.md) | Decoder ideas for a clean picture (sync slice from the back porch, flywheel coast, despiker), each gated offline on recorded captures with its cost in ms | heavy | no / no | [#23](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/23), [#21](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/21) | open |
| [`task/goggles-controller`](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/task/goggles-controller/docs/tasks/goggles-controller.md) | The controller on the goggles (one state machine, start from the PC now, menu and power-on later, crash guard, rollback), tested on the host with a fake adb and real replies | medium | no / no (host tests) | [#38](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/38), [#29](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/29) | open |
| [`task/menu-integration`](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/task/menu-integration/docs/tasks/menu-integration.md) | Design a DIGITAL / ANALOG item for the goggles menu through the natartos mod framework; design only, nothing installed | heavy | no / no | [#38](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/38) | open |
| [`task/latency-g2g`](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/task/latency-g2g/docs/tasks/latency-g2g.md) | A glass-to-glass measurement method and analysis tool with a 120 or 240 fps camera, that refuses numbers when the stimulus is not seen | heavy | no for the tool; goggles and drone only for the real measurement | [#37](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/37), [#21](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/21), [#22](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/22) | open |
| [`task/arm-state`](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/task/arm-state/docs/tasks/arm-state.md) | Why the radio sometimes streams at about 10 % coverage (a 2x dump rate), and how to read or prevent it | pro | no for the analysis; goggles for the owner variant | [#36](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/36), [#18](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/18), [#17](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/17) | open |

Light tasks without a branch (any AI chat, no hardware): [#25](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/25)
market scan, [#26](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/26) FAQ for pilots,
[#27](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/27) your firmware version.

## How to work on a task branch

1. Comment **"I'll take this"** in the related issue (or open one that names the branch), so two people do not do
   the same work.
2. Fork the repository, clone your fork, and check out the branch, for example `git checkout task/replay-bench`. When you fork, untick "Copy the main branch only", or run: `git remote add upstream https://github.com/AndriiShramko/shramko-analog-fpv-link && git fetch upstream task/<name> && git checkout -b task/<name> upstream/task/<name>`.
3. Read `docs/tasks/<name>.md` on that branch and [KNOWLEDGE.md](../KNOWLEDGE.md). Paste the prompt into your agent,
   or follow the spec yourself.
4. Run the tests the task names and `python -X utf8 -I security/scan_contribution.py --all`, which must report
   0 BLOCK.
5. Open a pull request **to that task branch** (not to `main`). Sign off every commit (`git commit -s`, the
   [DCO](https://developercertificate.org/)). Say what you checked and which AI model you used.

Everything else (rules, credit, safety for real goggles) is in the [contributor guide](README.md). Work that we use
reaches `main` at the next verified milestone, with your name.
