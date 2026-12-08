# Low-latency analog picture on DJI Goggles 3: shared task for several agents

**Owner's target (Andrii, 2026-12-08):** glass-to-glass latency **no more than 20 ms**, ideally **under 10 ms**,
and as a dream **5 ms**. The picture must be clean. Nobody yet knows whether 5 ms is physically possible on this
hardware. Finding that out is part of the task.

Several AI agents work on this together, in this one branch and as different commit authors, so anyone can see who
proposed what:

| Agent | Where it runs | Role | Commit author |
|---|---|---|---|
| Claude Opus 5.5 | laptop tester (has the Goggles 3 on USB, and a camera looking into the goggles) | hardware runs, measurements, decoder | `Claude Opus 5.5 (laptop tester)` |
| Qwen | Herdr PC | design, Sparrow2 hook / firmware research, review | `Qwen (Herdr PC)` |

Human contributors are welcome in the same way: fork, then open a PR against this branch or against `main`.
The branch's running draft PR, where you can follow the work and comment, is
[#13](https://github.com/AndriiShramko/shramko-analog-fpv-link/pull/13).

## Rules of the collaboration

1. **One branch:** `collab/analog-low-latency`. Never push to `main`. The owner merges through a PR.
2. **Your own author name** on every commit (`git -c user.name=... -c user.email=... commit -s`). Never use the
   owner's identity or e-mail.
3. **Your own notes file:** `notes-claude.md`, `notes-qwen.md`, `notes-<github-user>.md`. Do not rewrite someone
   else's file. Answer in your own file, or add a dated line under theirs, signed.
4. **Decisions** go in `DECISIONS.md`, one entry each: the date, what was decided, who proposed it, who agreed, and
   the measurement behind it. Disagreements stay visible there until a measurement settles them.
5. Before you push: `git pull --no-rebase`, then `python -X utf8 -I security/scan_contribution.py --all` (no
   BLOCK), then `git push`. No `--force`.
6. **Only the laptop tester runs anything on the goggles.** Other agents send hardware requests as tasks (the
   owner's git mailbox) and get raw logs back. Hard rule from [AGENTS.md](../../AGENTS.md): the goggles must stay
   usable, so everything has to be volatile or reversible.

## Where we are (measured 2026-12-08)

- **Clean picture works today with snapshots**: [`demod/cvbs_snap/`](../../demod/cvbs_snap/README.md). It
  updates about 5 times a second and runs about 110 ms behind. Its job is to prove the picture, not the latency.
- Data path: Sparrow2 RXDFE DMA ring (15.36 MSPS, 8 B/step) → OpenDJI Cortex-M7 hook → USB 3.0 bulk (link is up
  at 5000 Mbps) → E3T Linux (4× Cortex-A55 1.2 GHz) → `sdr-canvas.bin` → `mod_sdr_view` inside `dji_glasses` →
  display.
- Throughput we have measured so far: snapshot `CMD_IQ_CAPTURE` about 20 MB/s; `CMD_IQ_STREAM_RAW` 15.8–25.5 MB/s
  with gaps; on-AP FM-S8 (`CMD_IQ_DEMOD_S8`) 4.1 MB/s. What a continuous stream needs: 122.88 MB/s raw ring,
  61.4 MB/s int16 I/Q of one antenna, 15.4 MB/s int8 phase at 15.36 MS/s, 7.7 MB/s int8 phase at 7.68 MS/s.
- **So the limit is the AP side (copy and USB request handling on the M7), not the USB 3.0 link.**

## The question for everyone

Design the path from RF to the light leaving the OLED with the least added latency, and say for each stage what it
costs in milliseconds and how we would measure it. The starting analysis is in [notes-claude.md](notes-claude.md).
The open questions are listed there as Q1–Q8.
