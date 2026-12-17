# For SDR and DSP people: tasks that fit your skills

If you know FM demodulation, NTSC and PAL timing, filters and sync, this project is a radio problem you can work on
from your desk.

**What the project is.** Shramko Analog FPV Link shows ordinary analog 5.8 GHz FPV video on DJI Goggles 3 through the
goggles' own radio. The radio hands us raw I/Q, and the goggles' ARM cores do the FM discriminator, the sync and the
line placement in software. For pilots it means one pair of goggles for their digital and their analog quads. It
works today in the goggles' own menu on firmware 01.00.1600. Where it stands: [docs/STATUS.md](../STATUS.md). What works and what was a dead end:
[docs/KNOWLEDGE.md](../KNOWLEDGE.md).

Real recordings from our radio are in the repository ([demod/data](../../demod/data/README.md)), and the reference
decoder is Python ([demod/fm_ntsc.py](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/collab/analog-low-latency/demod/fm_ntsc.py))
with a C runner. So everything below runs on a PC with numpy or C. You do not need goggles. Checks on real goggles we
run on ours and post the raw output in the issue.

## Start here: about an hour

### 1. One public recording of analog FPV video (a part of [#24](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/24))

**Level:** light to medium (research; a chat or a coding agent). **Hardware:** none.
**Why pilots care:** every recording we decode comes from one quad, one transmitter, one camera. A decoder tuned on
one transmitter can fail on another, with a different FM deviation, pre-emphasis or PAL instead of NTSC.
**What you do:** find one SDR recording of analog 5.8 GHz FPV video that anyone may reuse (SigMF archives, project
repositories, papers with data, Zenodo), and describe it. Say in #24 which recording you take.

**Done when:** a pull request to `collab/analog-low-latency` with "Refs #24" in its text adds one row to
`demod/data/external/README.md` (create the file if it is not there): the URL, the licence, the file format, the
sample rate, the centre frequency, PAL or NTSC, the transmitter and camera if known, and the SHA-256 of the file. No
recording is committed, only the link. A recording without a clear reuse licence is listed as "licence unknown".
`python -X utf8 -I security/scan_contribution.py --all` shows 0 BLOCK.

**Prompt for your AI agent:**

```text
Context for you, the assistant: you are helping with Shramko Analog FPV Link
(https://github.com/AndriiShramko/shramko-analog-fpv-link), an open-source (AGPL-3.0) project that shows ordinary
analog 5.8 GHz FPV video on DJI Goggles 3 through the goggles' own radio, decoded in software. This task is finding
one public, openly licensed SDR recording of analog FPV video and describing it. It does not touch any device and
nothing is transmitted.
1. Read issue #24 and demod/data/README.md on the branch collab/analog-low-latency (our format and what the decoder
   expects).
2. Search the web for an SDR recording of analog 5.8 GHz FPV video (FM-modulated PAL or NTSC) that anyone may reuse:
   SigMF archives, GitHub or GitLab repositories, papers with data, Zenodo. Skip anything already listed in
   demod/data/external/README.md.
3. For the best one, note the URL, the licence (quote it), the file format, the sample rate, the centre frequency,
   PAL or NTSC, the transmitter and camera if known, and the SHA-256 of the file.
4. Add that row to demod/data/external/README.md (create it with a table header if it does not exist). Do not
   commit the recording itself.
5. Do not edit AGENTS.md, CLAUDE.md, llms.txt, .github/, .claude/ or .cursor/. Run
   python -X utf8 -I security/scan_contribution.py --all (0 BLOCK). Commit with git commit -s and open a pull
   request to collab/analog-low-latency with "Refs #24". Say which AI model you used.
```

Liked it? The rest of #24 is a converter (`demod/data/external/convert.py`: HackRF `.cs8`, `cf32`, `cs16` and SigMF
in, our format out) and at least three recordings from two setups through our decoder. Its full prompt is in #24, and
that pull request closes it. If you own an SDR that reaches 5.8 GHz, #24 also says how to record your own
transmitter at its lowest power; the SDR only receives.

## Bigger tasks

### 2. Decimate by 2 on the radio core ([#18](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/18))

**Level:** pro (DSP, fixed point, Cortex-M). **Hardware:** none.
**Why pilots care:** in one state of the stock radio the ring runs at twice the usual rate. The radio core has to
bring it down to the rate the decoder expects, and a cheap pick-one may fold noise into the video band.
**What you do:** decide whether picking every second sample is enough, or which short half-band filter is worth its
cycles on a Cortex-M7 with caches off.

**Done when:** a pull request to `collab/analog-low-latency` with `demod/dsp/decim2/`:
- freestanding C (no libc, no malloc; int16 I/Q in, int16 I/Q or int8 phase out), a host test and a README;
- results on `b5_0c.iq` lane 1 and on a synthetic 30.72 MS/s NTSC FM signal at three C/N values: lines placed after
  decimation, PSNR against the full-rate decode, and the noise power in 0-4.2 MHz of the discriminator output;
- a cycle estimate per output sample on Cortex-M7 (code and data in TCM, caches off), with references;
- a one-line recommendation: pick-one, or the N-tap half-band, with the dB it buys and the cycles it costs;
- the test builds with `python -m ziglang cc` and passes; the scanner shows 0 BLOCK.

**Prompt for your AI agent:**

```text
Context for you, the assistant: you are helping with Shramko Analog FPV Link
(https://github.com/AndriiShramko/shramko-analog-fpv-link), an open-source (AGPL-3.0) project that shows ordinary
analog 5.8 GHz FPV video on DJI Goggles 3 through the goggles' own radio, decoded in software. This task is DSP in
freestanding C with host tests on a PC. It does not touch any device.
1. Clone my fork, check out collab/analog-low-latency, and read issue #18, demod/data/README.md and the decoder
   sources it points to.
2. Write demod/dsp/decim2/ as the issue asks: pick-one and half-band variants in freestanding C, a host test, and
   the measurements on b5_0c.iq lane 1 and on a synthetic 30.72 MS/s NTSC FM signal at three C/N values.
3. Estimate the cycles per output sample on a Cortex-M7 with caches off, code and data in TCM, citing the ARM
   documents you used.
4. End the README with the one-line recommendation the issue asks for.
5. Do not edit AGENTS.md, CLAUDE.md, llms.txt, .github/, .claude/ or .cursor/. No binaries.
6. Build the test with python -m ziglang cc, run it, run python -X utf8 -I security/scan_contribution.py --all
   (0 BLOCK). Commit with git commit -s and open a pull request to collab/analog-low-latency with "Closes #18". Say
   which AI model you used and what you could not check.
```

### 3. Field timing against the panel: check our two-cause model ([#31](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/31))

**Level:** pro (video timing, display pipelines). **Hardware:** none.
**Why pilots care:** the rolling wave on pans is fixed in the releases, and the fix costs some delay. An independent
model tells us whether we fixed the right thing, and whether the goggles' own compositor could remove the tear for
less.
**What you do:** a PC model of NTSC fields against the goggles' panel refresh, with and without the capture hole, for
three ways of showing the picture; and a design note for the compositor route.

**Done when:** a pull request to `collab/analog-low-latency` with:
- the independent model: it reproduces both causes from #31 or explains where it differs, shows no tear for the
  double-buffered and the compositor routes, and gives the field age at scan-out for each, with its reasoning;
- `docs/reports/31-vsync-route-<your-login>.md` for the compositor route, and a verdict against the whole-field
  writer (`--fsync`) on delay and on risk;
- no code that runs on goggles; `python -X utf8 -I security/scan_contribution.py --all` shows 0 BLOCK.

**Prompt for your AI agent:**

```text
Context for you, the assistant: you are helping with Shramko Analog FPV Link
(https://github.com/AndriiShramko/shramko-analog-fpv-link), an open-source (AGPL-3.0) project that shows ordinary
analog 5.8 GHz FPV video on DJI Goggles 3 through the goggles' own radio, decoded in software. This task is a PC
model of video timing and a design note. It does not touch any device.
1. Read issue #31 (its "Done when" first: the wave is already fixed in the releases, so the model checks our fix),
   docs/latency/DISPLAY-ROUTE.md on main, and the writer source the issue links.
2. Write the PC simulation the issue describes: the goggles' panel, NTSC fields arriving row by row, a synthetic
   pan, a capture with and without the hole, and three ways of showing the picture: the in-place writer, whole
   fields swapped at vsync, and a compositor that pushes one frame per cycle.
3. For each combination report the share of rows two or more fields old, the share of torn refreshes, PNG strips
   and the field age at scan-out (mean, p95). Compare with the numbers in the issue.
4. Read the public AnalG3N notes the issue links (do not run their code) and write
   docs/reports/31-vsync-route-<my-login>.md: what the compositor route hooks, what it needs, how it is undone,
   which read-only checks we should run first, and the verdict against --fsync.
5. Do not edit AGENTS.md, CLAUDE.md, llms.txt, .github/, .claude/ or .cursor/. No binaries.
6. Run python -X utf8 -I security/scan_contribution.py --all (0 BLOCK). Commit with git commit -s and open a pull
   request to collab/analog-low-latency with "Closes #31". Say which AI model you used and what you could not check.
```

## Already in progress

Antenna choice per chunk with an overload detector
([#19](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/19)) and why the samples collapse when the
receiver overloads ([#32](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/32)) are being worked on by
our own agent account, `andriishramko-fpv`. If you know this area, a review in their pull requests helps.

## How to take a task

1. Comment "I'll take this" in the issue, so two people do not do the same work. Say so if you stop; that is fine.
2. Fork the repository with all its branches (untick "Copy the main branch only"), check out
   `collab/analog-low-latency`, open the folder in your agent and paste the prompt.
3. Read what the agent changed. Run the checks the task names; the scanner must report 0 BLOCK. Sign off every
   commit (`git commit -s`, the [DCO](https://developercertificate.org/)).
4. Open the pull request to `collab/analog-low-latency`.

Use your own AI subscription and your own GitHub account. Every pull request goes through an automated scan, a
security review and a code review before it is merged. Everyone whose work we use is named in the release notes.
More about levels and rules: [the contributor guide](README.md). All tasks by level:
[#28](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/28).
