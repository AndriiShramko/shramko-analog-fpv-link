# Status log: Shramko Analog FPV Link

What was done, when, and where the evidence is. Newest first. `main` is updated at every verified milestone;
work in progress lives on the branch
[`collab/analog-low-latency`](https://github.com/AndriiShramko/shramko-analog-fpv-link/tree/collab/analog-low-latency).

**Goal.** Live analog 5.8 GHz FPV video in DJI Goggles 3, received by the goggles' own radio, with a clean picture
and a glass-to-glass latency of at most 20 ms (ideally under 10 ms, 5 ms as the dream). The goggles must stay
usable: everything we run on them is volatile or reversible.

## Now (2026-12-08, evening)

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

## Next

1. Run the new radio-core benchmarks on the goggles (no drone needed), then stream noise for 60 s with no gaps.
2. Display plane test with a moving bar, then live rows from a recording, then the front-buffer test.
3. One drone session: streaming path end to end, antenna selection against the old snapshot mode, per-line age.
4. Genlock of the 100 Hz panel to the camera's 59.94 Hz fields.
5. One glass-to-glass measurement: LED in front of the drone camera, GoPro at 240 fps on the eyepiece. We will
   report same-row first light, glass-to-glass min / mean / p95 (50 % definition), the average by Oscar Liang's
   method (for comparison with other goggles), and what the receiver itself adds.

## Done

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
