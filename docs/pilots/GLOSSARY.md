# The words on these pages, explained to a pilot

The main notes (`docs/KNOWLEDGE.md`, the release README) are written for radio engineers. Here
are the words a pilot would not already know, in plain language, the way you'd explain them at
the field. Project words like *ring C*, *arm lottery* and *mute-lock* mean here exactly what the
project's own documents mean by them. Where a word is used but never explained in those
documents, it says "not explained in the docs".

---

- **A55** — the everyday Linux processor inside the goggles (as opposed to the radio core). Our
  decoder and the on-screen writer run here.

- **ADB** — the way a PC talks to the goggles over USB. The start script needs it up before it can
  do anything; "no adb device" means the goggles are not in service mode yet.

- **AnalG3N / free-visor / OpenDJI** — other open analog-on-DJI projects. A few building blocks
  here (the mute-lock words, part of the radio path) are credited to them.

- **Analog FPV** — the plain 5.8 GHz video that cheap whoops and freestyle quads send. This
  project takes that signal and shows it inside DJI Goggles 3.

- **Antenna A / antenna B** — the goggles have two antennas. The daemon picks whichever is
  stronger each moment (it *selects* the better one; it does not blend them). The live status
  line shows which one is in use.

- **Arm lottery** — after a bring-up the capture comes up good, bad, or not at all, seemingly at
  random. The start script just tries again (up to six times) until it gets a good one. A line
  like "arm BAD on bring-up 1 of max 6" is this, and it is normal.

- **Bench / bench-only** — tested on a table, drone a few metres away, never in flight. This whole
  release is bench-only.

- **Bring-up** — one attempt to load the project's code onto the goggles' radio core and wake it.
  Several bring-ups in a row are normal (see *arm lottery*).

- **Coverage** — how much of the air-time actually reaches the Linux side. Higher is a fuller
  picture; low coverage shows up as a picture missing rows.

- **Cortex-M7 (the radio core)** — the small, fast processor that runs the goggles' radio. This
  project hooks it to receive analog video.

- **Daemon** — the background program that tunes the radio, scans for channels, and streams the
  picture rows into shared memory.

- **dBm** — a way to measure signal strength (more negative = weaker). In a scan a channel only
  counts as a real transmitter above a set level (e.g. stronger than -55 dBm).

- **Decoder filters (`fmask`, `hlp`, `vlp`, `dec7`)** — switches that clean up the picture:
  `fmask` skips the part of the buffer the radio's own hardware scribbles in, `hlp`/`vlp` are
  light noise filters, `dec7` re-finds a line after a gap. You don't set these by hand.

- **Eyepiece (right) / VOP 0** — the decoded picture appears in the **right** eyepiece as you wear
  the goggles. "VOP 0" is the display engine that drives it.

- **Field** — analog video sends half a picture (every other line) at a time; two fields make a
  full frame. NTSC sends a field every 16.7 ms.

- **Firmware 01.00.1400** — the one goggles firmware version this release is built and tested for.
  On any other version it refuses to run; do not change your firmware for it.

- **FM demodulation** — the drone sends the picture as tiny changes in radio frequency;
  demodulation turns those changes back into the video signal.

- **Glass-to-glass latency** — the time from the drone's lens to your eye. The project's goal is
  20 ms or less; today it is not yet proven (see *latency*).

- **Herringbone** — a fine diagonal weave over the picture. It comes from an **overloaded**
  antenna (too much signal), not from interference; turning the receiver gain down is the cure.

- **Hook** — the small piece of code the project loads onto the radio core to make it receive
  analog. Different "hook" builds (r9, r13) are used for different steps.

- **I/Q (raw I/Q)** — the raw radio samples, before they become a picture. The project's trick is
  to grab these from the goggles' own radio and decode them in software.

- **Latency** — the delay between something happening and you seeing it. The project measures it
  carefully and refuses to report a number it cannot prove.

- **Line / lines per second** — the picture is built one horizontal row at a time. NTSC has about
  15,734 lines per second; "lines/s" on the status line near that number means a healthy feed.

- **Mute-lock** — a trick that makes the radio *listen all the time* instead of its stock
  half-second idle scan. With it, almost every moment of air-time is used; without it a lot is
  wasted. Shown as "mute-lock ON".

- **NTSC / PAL** — the two analog video standards. NTSC is ~30 pictures a second (525 lines);
  PAL is 25 (625 lines). **This project decodes NTSC.** A PAL camera shown as NTSC gives a wrong,
  broken picture — set the camera to NTSC.

- **Overload (receiver overload)** — too strong a signal when the drone is close, so the
  receiver can't cope. On screen: sparkle and torn lines. Lower the RX gain (index 0) to fix it.

- **Ping / PONG** — the start script "pings" the radio core; "PONG" is the core answering that it
  is alive. "NO PONG" means the link went quiet.

- **Ring C (the ring)** — the patch of memory the radio writes its samples into. "Ring C" is the
  clean one introduced in v0.3 (it leaves out a region the hardware scribbles in), which is why
  the picture no longer rolls the way it did before.

- **Rolling wave** — a wave or bands that lag and climb when the camera moves, an older-version
  fault. Fixed in v0.3 with ring C and the whole-field writer.

- **RX gain** — how hard the receiver amplifies the signal. DJI's own value overloads close up;
  index **0** gives the clean picture for bench tests. "`--gain N`" sets it.

- **Scan / channel / band / frequency** — the goggles sweep the 68 analog channels to find which
  one the drone is transmitting on (e.g. R1 = 5658 MHz), then tune to it. "NO TRANSMITTER" means
  the scan found nothing — switch the drone's video on.

- **SELinux (permissive / enforcing / service mode)** — a security setting inside the goggles.
  The start script needs the goggles in "service mode" and SELinux set to "permissive"
  (temporary, undone by a power-cycle) before it can work.

- **Sparrow2** — the name of the radio chip inside Goggles 3 that this project uses to receive the
  analog signal.

- **Sync (line / field sync)** — the timing pulses hidden in the video that tell the decoder where
  each line and each picture begins. Lose sync and the picture tears or rolls.

- **Tear / tearing** — a split across the picture, caused by drawing a new picture into a buffer
  while it is being shown. The v0.3 writer avoids it.

- **VTX** — the video transmitter on the drone. For bench tests, keep it at its lowest power and a
  few metres away.

- **Writer (the VIDEO0 plane)** — the part of the project that paints the decoded rows onto the
  goggles' screen. "writer ... NO PICTURE" means it could not draw.

---

*Built for issue #49, from `docs/KNOWLEDGE.md` and `release/v0.3.1/README.md`. Where one of these
documents is silent on a word, this page says so rather than guessing.*
