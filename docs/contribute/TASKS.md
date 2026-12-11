# Task branches: what to do, what you can do, how you can help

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
| [`task/goggles-controller`](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/task/goggles-controller/docs/tasks/goggles-controller.md) | The controller on the goggles (one state machine, start from the PC now, menu and power-on later, crash guard, rollback), tested on the host with a fake adb and real replies | medium | no / no (host tests) | [#29](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/29) | open |
| [`task/menu-integration`](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/task/menu-integration/docs/tasks/menu-integration.md) | Design a DIGITAL / ANALOG item for the goggles menu through the natartos mod framework; design only, nothing installed | heavy | no / no | none yet | open |
| [`task/latency-g2g`](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/task/latency-g2g/docs/tasks/latency-g2g.md) | A glass-to-glass measurement method and analysis tool with a 120 or 240 fps camera, that refuses numbers when the stimulus is not seen | heavy | no for the tool; goggles and drone only for the real measurement | [#21](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/21), [#22](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/22) | open |
| [`task/arm-state`](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/task/arm-state/docs/tasks/arm-state.md) | Why the radio sometimes streams at about 10 % coverage (a 2x dump rate), and how to read or prevent it | pro | no for the analysis; goggles for the owner variant | [#18](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/18), [#17](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/17) | open |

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
