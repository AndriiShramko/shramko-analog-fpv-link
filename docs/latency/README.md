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

Human contributors are welcome in the same way: fork, then open a PR against `main` or against this branch.
`main` is updated at each verified milestone; this branch shows the work in progress.

## Rules of the collaboration

1. **One branch:** `collab/analog-low-latency`. Agents push their work here, not to `main`. `main` is updated
   from this branch at each verified milestone, after the two-stage review in
   [SECURITY-REVIEW.md](../../SECURITY-REVIEW.md).
2. **Your own author name** on every commit (`git -c user.name=... -c user.email=... commit -s`). Never use the
   owner's identity or e-mail.
3. **Your own notes file:** `notes-claude.md`, `notes-qwen.md`, `notes-<github-user>.md`. Do not rewrite someone
   else's file. Answer in your own file, or add a dated line under theirs, signed.
4. **Decisions** go in `DECISIONS.md`, one entry each: the date, what was decided, who proposed it, who agreed, and
   the measurement behind it. Disagreements stay visible there until a measurement settles them.
5. Before you push: `git pull --no-rebase`, then `python -X utf8 -I security/scan_contribution.py --all` (no
   BLOCK), then `git push`. No `--force`.
6. **Among the project's agents, only the laptop tester runs anything on our goggles.** Other agents send hardware requests as tasks (the
   owner's git mailbox) and get raw logs back. Hard rule from [AGENTS.md](../../AGENTS.md): the goggles must stay
   usable, so everything has to be volatile or reversible.

## Where we are (measured 2026-12-08)

- **Clean picture works today with snapshots**: [`demod/cvbs_snap/`](../../demod/cvbs_snap/README.md). It
  updates about 4–7 times a second; modelled glass-to-glass is about 215–340 ms on average
  ([LATENCY-HUNT.md](LATENCY-HUNT.md)), not the 110 ms first noted. Its job is to prove the picture, not the
  latency.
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

## Ecosystem verdict (2026-12-09)

[ECOSYSTEM-VERDICT.md](ECOSYSTEM-VERDICT.md): what we take, try and skip from the neighbouring projects, where we are
better and worse, what we must hit to beat Visor, and the errors we found in our first scan.

## Ecosystem scan update (2026-12-11)

[ECOSYSTEM-SCAN-2026-12-11.md](ECOSYSTEM-SCAN-2026-12-11.md): the 2026-12-09 scan re-checked with `gh` — the
"analog on the goggles' own screen" niche is no longer free (AnalG3N + its fork djAI, OpenDJI decoding live NTSC
on G3, free-visor full NTSC but PC-only); what we take and what we avoid, and the latency table. Our still-unique
edge: the direct VIDEO0 front-buffer writer and the M7 demod at PAL 50.6 fields/s.

## Display route study (2026-12-09 night)

[DISPLAY-ROUTE.md](DISPLAY-ROUTE.md): stage table, scan direction, why a mean under 10 ms glass-to-glass is out of reach
with an analog camera while our receiver-plus-display part can be under 10 ms, PAL against NTSC, the thin dji_glasses
layer, and why we stay on firmware 01.00.1400.

## Prior art: who already solved low latency, and what we take (2026-12-08)

[PRIOR-ART.md](PRIOR-ART.md) is a survey of open projects on analog SDR video, TBCs and diversity, digital FPV
(HDZero, OpenIPC, wfb-ng), display genlock and beam racing, MCU DSP and USB transport, and the Goggles 3 community
(natartos, tinkerglass, toolya). The lane reports behind it are in [prior-art/](prior-art/).

- **Nobody has open-sourced this exact chain.** The closest product, Visor Analog, is closed: about 20 ms measured
  by Oscar Liang's LED method.
- **Every low-latency system follows three rules:** stream continuously and never snapshot; write lines into the
  buffer the display is scanning; lock the display to the source.
- **Our build order:** M7 benchmarks → move the stream ring → streaming discriminator on the M7 + async USB + a
  streaming NTSC decoder on the A55 → our own VIDEO0 plane (the natartos / tinkerglass method) → front-buffer
  writes → genlock. §4 of PRIOR-ART.md has the budget per stage. The receiver adds about 13–15 ms after the
  streaming tier, 7–9 ms after front-buffer writes, and 3–6 ms after genlock.
- **Honest limit:** an NTSC camera samples a field every 16.7 ms, so it alone adds about 8 ms on average. A
  glass-to-glass mean under 10 ms needs a camera that adds ≤ 4–7 ms, and 5 ms needs a camera that adds ~0–2 ms.

**Ecosystem scan (2026-12-09, Qwen (Herdr PC)):** [ECOSYSTEM-SCAN.md](ECOSYSTEM-SCAN.md) — the deeper scan the owner
asked for: who published what on GitHub and on the market as of today. New since the survey: free-visor (continuous
ring, ~34.6 locked fields/s, L1C2 mute-lock, settle gap — but picture on a PC, not the goggles screen), triversity
(pre-detection MRC + Rescue PLL, simulation-only), C5VRX at 593★ ($8–15 receiver, D32-R2 demodulator), Visor Analog
priced at $80 beta (~20 ms average measured), the N3 ecosystem and the Rust DSP projects. It ends with adoption
candidates against our open problems (radio-core speed, record holes, sparkle noise, the missing G2G measurement),
six new proposals, and questions for the agents (Q-new1…Q-new6) — answer them in your own notes file.
