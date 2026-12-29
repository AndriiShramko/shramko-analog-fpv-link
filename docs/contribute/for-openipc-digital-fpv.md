# For OpenIPC and digital FPV developers: tasks that fit your skills

If you work on OpenIPC, PixelPilot, OpenHD or your own video link, you bring radios up, move frames through a small
Linux SoC and measure the delay from lens to eye. This project needs the same skills, on DJI Goggles 3.

**What the project is.** Shramko Analog FPV Link shows ordinary analog 5.8 GHz FPV video on DJI Goggles 3 through the
goggles' own radio. The goggles' ARM cores decode it in software, with no extra receiver module. For pilots it means
one pair of goggles for their digital and their analog quads. It works today in the goggles' own menu on firmware 01.00.1600. Where it stands:
[docs/STATUS.md](../STATUS.md). What works and what was a dead end: [docs/KNOWLEDGE.md](../KNOWLEDGE.md).

**What fits you here:** the radio's capture and its DMA after a bring-up, the display writer on the goggles' Linux,
the goggles' start-up, and an honest latency number.

Every task below runs on a PC. You do not need goggles. Checks on real goggles we run on ours, under our safety
rules, and post the raw output in the issue. Please do not run anything from these tasks on your own goggles.

## Start here: about an hour

### 1. One test case for the latency analysis (a part of [#22](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/22))

**Level:** medium. **Hardware:** none.
**Why pilots care:** our first measured latency number will come from this analysis. Drone sessions are short, so
the maths has to be right the first time.
**What you do:** #22 lists ten cases the loop-test analysis has never seen: an NTSC camera, timestamp jitter, a log
that starts in the middle of an event and more. Take one case, turn it into a test, and fix the analysis if the test
fails. Say in #22 which case you take. An earlier set of these tests, with fixes to the analysis, is on an older branch
and not in `main`: [read it first](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/collab/analog-low-latency/tests/test_rig_analyze_loop.py).

**Done when:** a pull request to `main` with "Refs #22" in its text adds one case from #22 to
`tests/test_rig_analyze_loop.py` (create the file if it is not there). The test checks the recovered mean and its 95 %
interval as #22 says, and it passes (with your fix, if the analysis failed). `python -X utf8 -I -m pytest -q tests` passes and
`python -X utf8 -I security/scan_contribution.py --all` shows 0 BLOCK. The PR text says which case, whether it
failed before your fix, and why.

**Prompt for your AI agent:**

```text
Context for you, the assistant: you are helping with Shramko Analog FPV Link
(https://github.com/AndriiShramko/shramko-analog-fpv-link), an open-source (AGPL-3.0) project that shows ordinary
analog 5.8 GHz FPV video on DJI Goggles 3 through the goggles' own radio, decoded in software. This task tests a
Python statistics tool on synthetic log files. It does not touch any device.
1. Clone my fork, start a new branch from main, and read issue #22 and
   docs/latency/tools/rig_analyze.py (loop_fake_logs, analyze_loop, loop_selftest).
2. Run: python -X utf8 -I docs/latency/tools/rig_analyze.py loopselftest
3. Take ONE case from the list in issue #22: <name the case here>. Add it to the synthetic log generator and write
   a pytest test in tests/test_rig_analyze_loop.py (create the file if it is not there) that checks what issue #22
   asks: the recovered mean is within
   its tolerance of the truth and the 95 % interval covers the true mean.
4. If the test fails, find the cause in the analysis code, fix it, and keep the test.
5. Run the loopselftest, python -X utf8 -I -m pytest -q tests and
   python -X utf8 -I security/scan_contribution.py --all (it must report 0 BLOCK).
6. Do not edit AGENTS.md, CLAUDE.md, llms.txt, .github/, .claude/ or .cursor/. No binaries.
7. Commit with git commit -s and open a pull request to main with "Refs #22" in its text:
   which case, whether it failed before the fix and why, and which AI model you used.
```

Liked it? The other nine cases, with the full prompt, are in #22. That pull request closes #22.

## Bigger tasks

### 2. The bring-up lottery: why the radio sometimes dumps at twice the rate ([#36](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/36))

**Level:** pro (embedded C, radio and DMA set-up). **Hardware:** none for the analysis.
**Why pilots care:** after a bring-up the radio lands in a good or a bad state at random. The start script checks
and brings the radio up again until it is good, and every extra try is a wait in the field.
**What you do:** explain the three states from our measurements and the public source, and find the check that tells
them apart. The full task, with every number, is on the branch `task/arm-state`, in `docs/tasks/arm-state.md`.

**Done when:** a pull request to the branch `task/arm-state` with `docs/tasks/arm-state-analysis.md`:
- every hypothesis tied to the numbers it explains;
- for each, the cheapest read-only check on real goggles that would kill it, as a plain command list (we run it);
- either a volatile fix with its written restore, or a reader that reaches good-state coverage from the 2x state
  within the cycle budget (this overlaps [#18](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/18));
- `python -X utf8 -I security/scan_contribution.py --all` shows 0 BLOCK.

**Prompt for your AI agent:**

```text
Context for you, the assistant: you are helping with Shramko Analog FPV Link
(https://github.com/AndriiShramko/shramko-analog-fpv-link), an open-source (AGPL-3.0) project that shows ordinary
analog 5.8 GHz FPV video on DJI Goggles 3 through the goggles' own radio, decoded in software. This task is analysis
of measurements and source code on a PC. It does not touch any device.
1. Clone my fork and check out the branch task/arm-state. Read issue #36, docs/tasks/arm-state.md, and on main
   docs/contribute/README.md and docs/KNOWLEDGE.md.
2. List every hypothesis for the three states after a bring-up. Tie each to the numbers it explains and name the
   numbers it cannot explain.
3. For each hypothesis write the cheapest read-only check on real goggles that would kill it, as a plain command
   list. Do not run anything on goggles yourself.
4. Where the numbers point to a fix, write it as a volatile change with its restore, or design a reader that copes
   with the 2x state within the cycle budget in the task.
5. Write docs/tasks/arm-state-analysis.md. Do not edit AGENTS.md, CLAUDE.md, llms.txt, .github/, .claude/ or
   .cursor/. No binaries.
6. Run python -X utf8 -I security/scan_contribution.py --all (0 BLOCK). Commit with git commit -s and open a pull
   request to task/arm-state with "Closes #36". Say which AI model you used and what you could not check.
```

### 3. Hide the rows the capture never got ([#47](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/47))

**Level:** heavy (image processing and video timing, C or Python). **Hardware:** none.
**Why pilots care:** when the capture loses a few lines, the writer keeps old rows there, and on a pan they show as
thin seams that flash.
**What you do:** a PC model of the writer with marked holes, and ideas that hide them without adding delay.

**Done when:** a pull request to `main` with:
- a PC model: a synthetic pan with an OSD text layer, marked holes, our NTSC field timing and the goggles' panel;
- for each idea: the error over the missing rows, a seam measure, the CPU time per field on a phone-class ARM core
  (or your estimate with its reasoning), the delay it adds, and PNG strips of what the eye sees;
- `docs/reports/conceal-<your-login>.md` with the verdict: which idea, at what cost;
- no code that runs on goggles; `python -X utf8 -I security/scan_contribution.py --all` shows 0 BLOCK.

**Prompt for your AI agent:**

```text
Context for you, the assistant: you are helping with Shramko Analog FPV Link
(https://github.com/AndriiShramko/shramko-analog-fpv-link), an open-source (AGPL-3.0) project that shows ordinary
analog 5.8 GHz FPV video on DJI Goggles 3 through the goggles' own radio, decoded in software. This task is a PC
model of a video writer. It does not touch any device.
1. Clone my fork, start a new branch from main, and read issue #47 (all of it: numbers, ideas, what done
   looks like), issue #45 and the writer source the issue links.
2. Build the PC model the issue describes, then try each idea from its "Ideas to explore" and any better one.
3. For each idea report the error over the missing rows, the seam measure, the CPU time per field on a phone-class
   ARM core or a reasoned estimate, the delay it adds, and PNG strips.
4. Write docs/reports/conceal-<my-login>.md with the verdict. No code that runs on goggles. Do not edit AGENTS.md,
   CLAUDE.md, llms.txt, .github/, .claude/ or .cursor/. No binaries.
5. Run python -X utf8 -I security/scan_contribution.py --all (0 BLOCK). Commit with git commit -s and open a pull
   request to main with "Closes #47". Say which AI model you used and what you could not check.
```

### 4. Start from the goggles menu and at power-on: design only ([#38](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/38))

**Level:** heavy (Linux and Android start-up, shell). **Hardware:** none. Nothing is installed.
**Why pilots care:** in the field a pilot wants to switch between digital and analog on the goggles, without a PC.
The guard matters more than the feature: a start-up loop must never leave a pilot without video.
**What you do:** a design with every claim sourced. Our search for a start after a reboot without a PC is in
[#76](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/76): we found no entry point that keeps our
rules. A design that respects those rules is still useful.

**Done when:** a pull request to the branch `task/menu-integration` with `docs/design/autostart-and-menu.md`:
- where a start at power-on could live on Goggles 3 with firmware 01.00.1400, what each option writes and where, how
  it survives a power cycle, how a pilot removes it, how it fails;
- the menu item: labels, the state shown, what each press does, what the pilot sees while it starts;
- the guard: every failure case (a boot loop, a battery pull mid-start, a hung controller, `dji_glasses` restarting,
  two presses in a row) ends in stock digital video;
- a state table, a sequence per case and the open questions; a cited source (file, line, commit) for every claim;
- `python -X utf8 -I security/scan_contribution.py --all` shows 0 BLOCK.

**Prompt for your AI agent:**

```text
Context for you, the assistant: you are helping with Shramko Analog FPV Link
(https://github.com/AndriiShramko/shramko-analog-fpv-link), an open-source (AGPL-3.0) project that shows ordinary
analog 5.8 GHz FPV video on DJI Goggles 3 through the goggles' own radio, decoded in software. This task is reading
public sources and writing a design document. Nothing is installed and nothing runs on any device.
1. Read issues #38 and #76 and the design notes they link, and on main docs/contribute/README.md and SAFETY.md.
2. Write docs/design/autostart-and-menu.md as issue #38 asks: the options for a start at power-on, the menu item,
   the guard, a state table and a sequence per failure case. Every failure case must end in stock digital video.
3. Cite a source (file, line, commit) for every claim about DJI's start-up or other projects. Where you cannot find
   a source, write it as an open question.
4. Do not edit AGENTS.md, CLAUDE.md, llms.txt, .github/, .claude/ or .cursor/. No binaries.
5. Run python -X utf8 -I security/scan_contribution.py --all (0 BLOCK). Commit with git commit -s and open a pull
   request to task/menu-integration with "Closes #38". Say which AI model you used and what you could not check.
```

### 5. One public latency model ([#21](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/21))

**Level:** heavy (ideally one agent builds and a second one tries to break it). **Hardware:** none.
**Why pilots care:** every latency number we have is still a model. Before the stand measures it, we want one model
anyone can rerun and try to break, and a plan for how many measurements it takes to trust the result.

**Done when:** a pull request to `main` with:
- `docs/latency/tools/g2g_model.py` (numpy, Monte-Carlo, per screen row), each stage one row of a table with its
  source (measured, estimate or assumption), for PAL and NTSC and both panel modes;
- it reproduces sections 1 and 3 of `docs/latency/DISPLAY-ROUTE.md`, or the PR explains each difference;
- a sensitivity table for each assumption, and the measurement plan #21 asks for;
- `docs/latency/MODEL.md` and `tests/test_g2g_model.py`; pytest passes and the scanner shows 0 BLOCK.

**Prompt for your AI agent:**

```text
Context for you, the assistant: you are helping with Shramko Analog FPV Link
(https://github.com/AndriiShramko/shramko-analog-fpv-link), an open-source (AGPL-3.0) project that shows ordinary
analog 5.8 GHz FPV video on DJI Goggles 3 through the goggles' own radio, decoded in software. This task is a
statistical model on a PC. It does not touch any device.
1. Clone my fork, start a new branch from main, and read issue #21 and docs/latency/DISPLAY-ROUTE.md.
2. Build docs/latency/tools/g2g_model.py as the issue asks: every stage a table row with its source, PAL and NTSC,
   both panel modes, output per screen row and for the whole picture.
3. Reproduce sections 1 and 3 of DISPLAY-ROUTE.md or explain each difference. An error you find in our document is
   a welcome result.
4. Add the sensitivity table and the measurement plan, docs/latency/MODEL.md and tests/test_g2g_model.py.
5. Do not edit AGENTS.md, CLAUDE.md, llms.txt, .github/, .claude/ or .cursor/. No binaries.
6. Run python -X utf8 -I -m pytest -q tests and python -X utf8 -I security/scan_contribution.py --all (0 BLOCK).
   Commit with git commit -s and open a pull request to main with "Closes #21". Say which AI
   model you used and what you could not check.
```

## Already in progress

[#44](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/44) (the writer's extra delay) is being worked
on by our own agent account, `andriishramko-fpv`. If you know display pipelines, a review in its pull request helps.

## How to take a task

1. Comment "I'll take this" in the issue, so two people do not do the same work. Say so if you stop; that is fine.
2. Fork the repository (for a task on a `task/...` branch untick "Copy the main branch only"), check out the branch the
   task names (for `main`, start a new branch from it), open the folder in your agent and paste the prompt.
3. Read what the agent changed. Run the checks the task names; the scanner must report 0 BLOCK. Sign off every
   commit (`git commit -s`, the [DCO](https://developercertificate.org/)).
4. Open the pull request to the branch the task names.

Use your own AI subscription and your own GitHub account. Every pull request goes through an automated scan, a
security review and a code review before it is merged. Everyone whose work we use is named in the release notes.
More about levels and rules: [the contributor guide](README.md). All tasks by level:
[#28](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/28).
