# Status log: Shramko Analog FPV Link

What was done, when, and where the evidence is. Newest first. `main` is updated at every verified milestone;
work in progress lives on the branch
[`collab/analog-low-latency`](https://github.com/AndriiShramko/shramko-analog-fpv-link/tree/collab/analog-low-latency).

**Goal.** Live analog 5.8 GHz FPV video in DJI Goggles 3, received by the goggles' own radio, with a clean picture
and a glass-to-glass latency of at most 20 ms (ideally under 10 ms, 5 ms as the dream). The goggles must stay
usable: everything we run on them is volatile or reversible.

## Now (2026-12-10, afternoon): where we are

**What works, what does not and what we tried, on one page: [KNOWLEDGE.md](KNOWLEDGE.md).** Read it before you start.
The day with numbers: [journal/2026-12-10](journal/2026-12-10-goggles3-night.md).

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

## Next

1. Find out what damages the picture, with shares: stream holes, FM clicks or overload, record format, line
   placement, display path; and why it is coloured.
2. A clean mode (v0.2): click suppression, hold the previous line where data is missing, flywheel line placement,
   whole-field swaps, antenna choice per record. State what each costs in milliseconds.
3. Run the built radio-core and decoder changes on the goggles.
4. Third drone window: check whether the other eyepiece shows our picture too (the right one as worn does), prove the probe sees the stimulus, then
   measure glass-to-glass.
5. After a clean picture: cut latency release by release (lost rows first, then the receiver, then the panel lock).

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
