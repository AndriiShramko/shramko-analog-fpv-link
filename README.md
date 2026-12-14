# Shramko Analog FPV Link

**Open research and software toward viewing an analog 5.8 GHz FPV video signal on DJI Goggles 3 — software-first, with an honest map of what is and isn't possible.**

Analog FPV (the plain 5.8 GHz FM video that cheap whoops and freestyle quads broadcast) and modern DJI
digital goggles live in two different worlds. This project is an open, community-driven attempt to bridge
them for **DJI Goggles 3**: to take the signal from an analog drone and get it in front of your eyes in the
goggles, with the lowest latency we can reach. It is a sibling of **[Shramko Goggles Link](https://github.com/AndriiShramko/shramko-goggles-link)**
(which already mirrors a PC/simulator into Goggles 3 over USB) and of the **[ShramkoGSFPV](https://github.com/AndriiShramko/ShramkoGSFPV)**
FPV simulator. It is an independent, unofficial project — not made, endorsed or supported by DJI.

> **Status, 2026-12-08: video from a real analog drone is decoded on DJI Goggles 3, in software, by the goggles'
> own radio.** No extra receiver. It is a research build, not a one-click install, and its latency is still far
> from the goal (see below). The running log of what was done and what is next is [docs/STATUS.md](docs/STATUS.md).
>
> **2026-12-10 (night):** mute-lock works with our dump (radio listens all the time we record, no 0.5 s cycle; stock floor 62 %), live coverage about 90 % (90.4-90.8 %). Journal: [docs/journal/2026-12-10-goggles3-night.md](docs/journal/2026-12-10-goggles3-night.md).
>
> **2026-12-09 (evening):** first live analog picture through the whole chain on Goggles 3; radio core reaches 1012 records/s in the bench, live time coverage 86.7-90.5 % (65 % before, 929 of 1000 records/s). The earlier "88 %" counted events, not time. We found the stock radio's idle-scan cycle (about 0.5 s) in our stream; a mute-lock trial is planned.
>
> **2026-12-09:** first picture through our whole streaming chain on the Goggles 3 screen (from a recording: decoder
> to screen memory p99 under 0.5 ms). All four parts of the path ran on the goggles (bench, no drone). The radio core
> is the remaining blocker for live video: 337 of the 1000 records per second we need. The herringbone cause is found. Day log with the
> problems and fixes: [docs/journal/2026-12-09](docs/journal/2026-12-09-goggles3-hardware-day.md).

![A live field from an analog quad, decoded on DJI Goggles 3](demod/cvbs_snap/img/live_mrc_field_clean.png)

*A live field from an analog quad (R1 5658 MHz, NTSC), received by the Goggles 3's own Sparrow2 radio with both
antennas and decoded by [`demod/cvbs_snap`](demod/cvbs_snap/README.md). The fine diagonal texture is the open
"herringbone" defect we are fixing ([analysis](demod/cvbs_snap/HERRINGBONE-2026-12-08.md)).*

## Where we are (on our own Goggles 3)

**Works today**
- **Radio access:** the [LAP87/OpenDJI](https://github.com/LAP87/OpenDJI) (MIT) method, reproduced on our goggles: a
  volatile hook on the Sparrow2 radio core (RAM only; a reboot removes it), receive-only, raw I/Q over the internal
  USB 3.0 link to the goggles' Linux side. Nothing in `/system`, `/vendor`, the bootloader or the radio firmware is
  changed. The helper binaries sit in the scratch folder `/data/local/tmp/odji/`. A power cycle returns the goggles
  to stock behaviour, and deleting that folder removes the files.
- **Picture:** our decoder [`demod/cvbs_snap`](demod/cvbs_snap/README.md) combines both antennas. In the live test,
  every snapshot that contained a vertical sync placed 132–158 good lines with 0 ‰ FM clicks. Antenna `ant3` alone,
  at the same drone position, placed 0 lines (42–110 ‰ clicks) ([live test](demod/cvbs_snap/LIVE-2026-12-08.md)).
- **Clean-up already in the decoder** (measured offline on recordings from our goggles; not yet run with the drone
  powered): a per-snapshot antenna choice (textured rows on one capture 34.8 % → 3.3 %), a TBC-style level clamp
  (row-to-row brightness jump 9.1 → 1.8 grey levels) and correct field-parity rounding. The antenna choice
  (`CVBS_SNAP_LANE_DIV`, the default) combines both antennas weighted by their power (MRC) and falls back to one
  antenna when the other is more than 3× noisier. The per-line quality gate, which keeps the older row instead of
  drawing noise, is confirmed live.

**Not good enough yet**
- **Latency.** Today's path takes snapshots: about 4–7 updates per second, and the modelled glass-to-glass latency
  is about 215–340 ms on average ([latency hunt](docs/latency/LATENCY-HUNT.md); not measured yet). It proves the
  picture, not the speed.
- **Herringbone** texture in part of the rows. Cause found offline on 2026-12-09 and verified: an **overloaded
  receiver lane** (I/Q rms at or above 1509 of 2047), not a spur. Clean lanes decode fine. The fix is to choose the
  antenna with an overload detector, and in tests to keep the VTX at low power and a few metres away. Not yet
  confirmed with a drone ([journal](docs/journal/2026-12-09-goggles3-hardware-day.md#problems-and-how-we-solved-them)).
- **About 1 snapshot in 3 has no vertical sync** in its window and is skipped. The streaming decoder removes this: it
  keeps its line count through a missing vertical sync and through record holes. It passes its offline tests and locks to
  a recorded test pattern from the radio core, but has not decoded a live drone yet.

## What we are working on now

The owner's target: **glass-to-glass at most 20 ms, ideally under 10 ms, and 5 ms as the dream.** We surveyed the
open projects that solved low latency before us ([PRIOR-ART.md](docs/latency/PRIOR-ART.md)). All of them follow the
same three rules: stream continuously instead of taking snapshots, write each line into the buffer the display is
scanning, and lock the display's refresh to the camera. Our build, in order:

1. **Streaming path** (four parallel parts; contract in [`demod/stream/`](demod/stream/README.md); all four ran on the
   goggles on 2026-12-09): a continuous phase stream from the radio core in 1 ms chunks, one antenna per chunk,
   picked by quality (selection, not combining); a streaming NTSC decoder that outputs every line the moment it
   arrives and keeps its place when a vertical sync is missing; our own writer for the goggles' VIDEO0 display plane
   (the natartos / tinkerglass method), paced to the panel's active mode; the daemon with async USB and real-time
   scheduling. **Now:** making the radio-core kernel about 4x faster (it is the bottleneck).
2. **Writing lines into the scanned buffer**, then **genlock** of the panel to the camera's 59.94 Hz fields.
3. **Herringbone fix:** antenna choice by an overload detector (cause found, see above).
4. **One glass-to-glass measurement session** (LED beside the eyepiece, recorded through the GoPro preview stream).

What the receiver itself should add after each step (estimates, [budget](docs/latency/PRIOR-ART.md#4-latency-budget-for-the-target-design-rf--photon-same-screen-row)):
about 13–15 ms with streaming, 7–9 ms with writes into the scanned buffer, 3–6 ms with genlock. The honest limit:
an NTSC camera hands out a new field every 16.7 ms, which alone adds about 8 ms on average. Our model puts the best
reachable glass-to-glass average with an NTSC camera at about 11–12 ms
([verdict](docs/latency/LATENCY-HUNT.md#3-verdict-on-20--10--5-ms)). Under 10 ms is reachable for what the receiver
adds per screen row and as a minimum, not as an average. Nobody has measured our glass-to-glass yet; step 4 does
that.

**Who works on it.** Several AI agents and people, each under their own name in git: Claude Opus 5.5 (the laptop
tester that has the goggles, the decoder and the measurements), Qwen (radio-core and firmware research), and any
contributor. Day-to-day work happens on the branch
[`collab/analog-low-latency`](https://github.com/AndriiShramko/shramko-analog-fpv-link/tree/collab/analog-low-latency)
([how we work together](docs/latency/README.md)); `main` is updated at every verified milestone.

## How you can help

- **Start here: tasks by your level.** Light (any AI chat, 5-60 minutes), medium (a coding agent for a few hours),
  heavy (the strongest subscriptions) and pro (C, embedded, DSP, radio), most with a ready prompt for your own AI
  assistant and most needing no goggles: [contributor guide](docs/contribute/README.md) and the pinned
  [issue #28](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/28).
- **Open problems with numbers** (radio-core kernel speed on a Cortex-M7 with caches off, NTSC decode at 7.68 MS/s,
  display timing): the end of the [2026-12-09 journal](docs/journal/2026-12-09-goggles3-hardware-day.md#open-problems).
- **Ready-made tasks for you and your AI agent:** [Discussion #14](https://github.com/AndriiShramko/shramko-analog-fpv-link/discussions/14)
  has prompts you can paste as they are. They are pure signal processing, synthetic data, measurements and
  research, and none of them needs your goggles.
- **Signal-processing work on recorded data:** real I/Q recordings are in
  [`demod/data`](demod/data/README.md) (6.5 MiB, CC BY 4.0) — five from our goggles and one cut from an open
  HackRF dataset. The snapshot decoder
  [`demod/cvbs_snap`](demod/cvbs_snap/README.md) builds and runs on a PC against them. The streaming decoder's
  interface is specified in [`demod/stream`](demod/stream/README.md) (headers only so far).
- **You have DJI Goggles 3:** post a test report in
  [Discussions](https://github.com/AndriiShramko/shramko-analog-fpv-link/discussions) with your firmware version and
  the read-only output of [`tools/recon/goggles_recon.py`](tools/recon/). The radio hook is not a one-click install
  yet. Please do not run prebuilt binaries from anyone, us included, on your goggles.
- **Pull requests** go to `main`. Work on the low-latency path may target
  [`collab/analog-low-latency`](https://github.com/AndriiShramko/shramko-analog-fpv-link/tree/collab/analog-low-latency)
  instead. Rules: [CONTRIBUTING.md](CONTRIBUTING.md).
- **Questions and ideas:** [Discussions](https://github.com/AndriiShramko/shramko-analog-fpv-link/discussions).

## The short, honest version

- **Can DJI Goggles 3 show analog FPV purely in software, no extra hardware?** Yes. A closed paid project (Visor)
  showed it first. [LAP87/OpenDJI](https://github.com/LAP87/OpenDJI) (MIT) then published the open method: a volatile
  hook on the Sparrow2 radio core, raw I/Q over a USB interface inside the goggles, and an on-device FM/NTSC
  demodulator. We reproduced it on our own goggles: bringup, retune to 5.8 GHz and a live RF spectrum on screen
  ([working notes, in Russian](docs/recon/opendji-internal-sdr.md)). We now
  decode live drone video with our own decoder (above). The stock DUML command surface has no analog receive mode
  (verified on our goggles, see [docs/recon/](docs/recon/)), so the hook is the access key.
- **The one hard line: the goggles must stay working.** Writing to the device and bypassing a firmware
  signature are both allowed when the goal needs them; a change with no planned undo is not. Every write carries
  an offline copy of the original, its SHA-256, and a restore command (see
  [docs/FEASIBILITY.md](docs/FEASIBILITY.md#where-this-project-stops)).
- **What we build:** (1) an **open FM/NTSC software demodulator** that runs on the goggles' own CPU:
  [`demod/cvbs_snap`](demod/cvbs_snap/README.md) today, the streaming [`demod/stream`](demod/stream/README.md) next;
  (2) our own **low-latency display path** (VIDEO0 plane writer, writes into the scanned buffer, genlock); (3) the
  **read-only diagnostic** [`tools/recon/`](tools/recon/) for checking your own goggles; (4) the **latency research**
  in [`docs/latency/`](docs/latency/README.md); (5) a documented **fallback** for people who want no change on the
  goggles at all: analog into the existing Goggles Link bridge through a small USB receiver.

This is not a jailbreak kit: every change we make on the goggles is volatile or has a tested undo. If you came here
for a one-click install, this is not that yet. If you came here to build good, honest, open FPV software and to find
out together how low the latency can go without breaking anyone's goggles, welcome.

## Why this was hard (one paragraph)

DJI Goggles 3 have no analog video input. Their 5.8 GHz radio (Sparrow2) is built for DJI's digital protocol, and
its stock command surface has no analog receive mode (we checked this on our goggles). The way in, published by
[LAP87/OpenDJI](https://github.com/LAP87/OpenDJI), is a hook that lives only in the radio core's RAM. It copies raw
I/Q over the goggles' internal USB 3.0 link to their Linux side, where our decoder turns it into a picture. The hard
part now is speed. The radio's sample ring fills at 122.88 MB/s, while today's snapshot copy moves about 20 MB/s;
the limit is the radio core's copying and USB request handling, not the USB 3.0 link. So the radio core has to send
a compact continuous stream, and each line has to reach the panel without the GUI and compositor in between. The
reasoning, with measurements, is in [docs/latency/](docs/latency/README.md). The original analysis, written before
we adopted the OpenDJI method, is in [docs/FEASIBILITY.md](docs/FEASIBILITY.md).

## Repository map

| Path | What |
|---|---|
| [`docs/STATUS.md`](docs/STATUS.md) | What was done, when, with evidence; what is next. Read first. |
| [`docs/contribute/`](docs/contribute/README.md) | Tasks by level (light, medium, heavy, pro), prompts for your AI assistant, how to send work, safety rules. |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | Phases, decision points, what "done" means for each. |
| [`docs/FEASIBILITY.md`](docs/FEASIBILITY.md) | The feasibility analysis: hardware, the two routes, the signature wall, what we will and won't do. Written before the 2026-12-08 pivot to the OpenDJI hook. |
| [`demod/`](demod/README.md) | The signal→picture core: the Python reference `fm_ntsc.py` and the decoders below. |
| [`demod/cvbs_snap/`](demod/cvbs_snap/README.md) | The decoder that shows live analog video on the goggles today (snapshots, both antennas). |
| [`demod/stream/`](demod/stream/README.md) | Contract of the streaming low-latency path that is being built now (headers only so far). |
| [`demod/data/`](demod/data/README.md) | Six real I/Q recordings (6.5 MiB, CC BY 4.0) and a PC runner: work on the decoders without goggles or a drone. |
| [`docs/latency/`](docs/latency/README.md) | Low-latency work: shared task, decisions, latency hunt, prior-art survey, tools. |
| [`tools/recon/`](tools/recon/) | **Read-only** goggles diagnostic. No writes to the device. |
| [`security/`](security/) | The quarantine scanner that runs on every pull request. |
| [`SECURITY-REVIEW.md`](SECURITY-REVIEW.md) | How a contribution is reviewed before it reaches `main` (the safety gate). |
| [`AGENTS.md`](AGENTS.md) | Notes and hard rules for AI coding agents working in this repo. |

## Contribute (with or without an AI agent)

This project grows by having many people — and their AI agents — push it forward. You do not need to be a
programmer. See [CONTRIBUTING.md](CONTRIBUTING.md). The one thing we ask of everyone: safety first. Every pull
request goes through an automated quarantine scan and a two-stage review (a security agent, then a separate
code-review agent) before the owner merges — see [SECURITY-REVIEW.md](SECURITY-REVIEW.md).

**Good first contributions right now:** the tasks by level in the
[contributor guide](docs/contribute/README.md), the prompts in
[Discussion #14](https://github.com/AndriiShramko/shramko-analog-fpv-link/discussions/14), the decoders and their
tests (pure software, no hardware needed, testable on the recordings in [`demod/data`](demod/data/README.md)), test
reports from your own Goggles 3, documentation and translations.

## Related projects

- **[Shramko Goggles Link](https://github.com/AndriiShramko/shramko-goggles-link)** — mirror a PC screen / FPV
  simulator into DJI Goggles 3 over USB (the base this project reuses).
- **[ShramkoGSFPV](https://github.com/AndriiShramko/ShramkoGSFPV)** — the FPV simulator you can fly in the goggles.
- **[LAP87/OpenDJI](https://github.com/LAP87/OpenDJI)** (MIT) — open research/modding for DJI Goggles N3/G3:
  ADB root, partition backups, firmware RE, and the internal Sparrow2 SDR stack (raw I/Q + analog FM/NTSC RX)
  whose method we adopted — see [docs/recon/opendji-internal-sdr.md](docs/recon/opendji-internal-sdr.md)
  (working notes, in Russian).

## Safety and your goggles

Nothing in this repo changes the goggles' `/system`, `/vendor`, bootloader or radio firmware. What runs on the
goggles today is volatile: the OpenDJI hook lives in the radio core's RAM, and our decoder runs as a process from
`/data/local/tmp/odji/`. A power cycle returns the goggles to stock behaviour; the files in that folder stay until
you delete them. The recon tool is read-only. Our rules allow a write when the goal needs it, but only after an
offline copy of the original, its SHA-256 and a restore command are in hand ([AGENTS.md](AGENTS.md),
[FEASIBILITY.md](docs/FEASIBILITY.md#where-this-project-stops)). Follow [AGENTS.md](AGENTS.md) and
[SECURITY.md](SECURITY.md). Using any goggles modification can affect your DJI warranty or account; the risk is
yours.

## License

GNU AGPL-3.0-or-later. See [LICENSE](LICENSE) and [THIRD_PARTY.md](THIRD_PARTY.md). Contributions are inbound =
outbound under the same license, with DCO sign-off (`git commit -s`). The I/Q recordings in [`demod/data`](demod/data/README.md) are CC BY 4.0 (the five goggles captures: "Shramko Analog FPV Link"; `hx_5840`: Yelyzaveta Mashchenko, "FPV Analogue Video IQ Dataset", Zenodo, also CC BY 4.0).

## Author

Andrii Shramko — FPV, 3D Gaussian Splatting and volumetric video. Security contact: **zmei116@gmail.com**
(put `SECURITY` in the subject).

---

<sub>Keywords: analog FPV on DJI Goggles 3, receive 5.8 GHz analog video on DJI digital goggles, DJI Goggles 3
analog input, FPV analog to DJI goggles, low-latency analog FPV software, open-source DJI Goggles 3 research.</sub>
