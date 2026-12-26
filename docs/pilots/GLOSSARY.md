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

- **Bench** — a test on a table with the drone a few metres away, as opposed to a test in flight.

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

- **`install`** — the Permanent mode of v0.6.0: ANALOG is in *Select Aircraft* after every power-on, with no PC needed after the install, and the two start files it changes are backed up first. It only runs on clean goggles, so it refuses if a `try` or an earlier install is still there ([v0.6.0 README, Two modes](../../release/v0.6.0/README.md#two-modes)).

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

- **one-click package** — a zip for people who do not program: unzip it, double-click `START-HERE-WINDOWS.cmd` and answer its plain-words questions; it fetches the helper programs once and checks each one, restores the goggles at the end and makes a report zip ([one-click package](../../release/oneclick/README.md)). The released one runs the black-and-white v0.3.1 in Temporary mode on firmware 01.00.1400; a colour v0.4.2-alpha one is a test build not yet run on goggles ([README](../../README.md#download)).

- **Overload (receiver overload)** — too strong a signal when the drone is close, so the
  receiver can't cope. On screen: sparkle and torn lines. Lower the RX gain (index 0) to fix it.

- **`pause`** — stops a Permanent install's analog session so DJI's own screen and your O4 come back within about 30 seconds, without uninstalling anything: the ANALOG choice and the start at power-on stay. `resume` or the next power-on brings analog back ([v0.6.0 README, Pause and resume](../../release/v0.6.0/README.md#pause-and-resume-permanent)).

- **Permanent mode** — on firmware 01.00.1600 only, `install` makes ANALOG one more aircraft in the goggles' own Select Aircraft list that comes back by itself after every power-on, with no PC needed after the install ([README](../../README.md#two-modes)). It backs up the two start files first and `remove` takes it all off; `pause` gives you DJI's own screen and O4 back without uninstalling, and `resume` brings ANALOG back ([v0.6.0 README](../../release/v0.6.0/README.md#two-modes)).

- **Ping / PONG** — the start script "pings" the radio core; "PONG" is the core answering that it
  is alive. "NO PONG" means the link went quiet.

- **pinned bundle** — the one fixed copy of *tinkerglass* that the firmware 01.00.1600 package installs: unmodified (version `0.3.0-dev-f5042f0`) up to v0.5.3, and in v0.5.4 and v0.6.0 the same commit with the project's change to the analog mod's channel list ([v0.5 README](../../release/v0.5/README.md), [v0.6.0 README](../../release/v0.6.0/README.md), [contract](../goggles-link-contract.md)). A tinkerglass this package did not install counts as "not ours", and `install`, `try` and `resume` refuse it before changing anything ([v0.6.0 README](../../release/v0.6.0/README.md)).

- **`remove`** — undoes a Permanent `install`: it takes the start at power-on off and leaves the two start files as they were in the backup taken at install, and the goggles' screen is black for 3 to 10 seconds before the stock home comes back. If analog ran on that boot, its copy stays in the goggles until the next power-off, and a `remove` after that power-on clears it ([v0.6.0 README](../../release/v0.6.0/README.md#checked-on-real-goggles)).

- **`resume`** — starts a paused Permanent install's analog again from the PC, so you can pick ANALOG in *Select Aircraft* again. That session ends if adb restarts on the goggles or their USB layout changes, and it refuses while an O4 aircraft was last seen armed: disarm, then switch the goggles off and on ([v0.6.0 README, Pause and resume](../../release/v0.6.0/README.md#pause-and-resume-permanent)).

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

- **Select Aircraft** — the goggles' own list of aircraft, under *Status > Switch*, where your DJI air units are; on firmware 01.00.1600 this project adds **ANALOG** to it, so you pick ANALOG or your O4 right in the goggles ([v0.6.0 README](../../release/v0.6.0/README.md)).

- **SELinux (permissive / enforcing / service mode)** — a security setting inside the goggles.
  The start script needs the goggles in "service mode" and SELinux set to "permissive"
  (temporary, undone by a power-cycle) before it can work.

- **signed list of versions** — a small signed file (`analog-channel.json`) on this project's `channel` branch that tells Shramko Goggles Link which analog versions exist for which goggles firmware ([README](../../README.md), [contract](../goggles-link-contract.md)). A new analog version reaches the app through a new signed list, with no new app release. The version marked *recommended* is the one the big button runs, *test* and *old* ones are listed under "Other versions", and a version marked *withdrawn* is never shown or run. The highest number is not always the recommended one: on 24 December 2026 the list recommends v0.6.0 for firmware 01.00.1600 and keeps v0.6.1 as *test* ([the list](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/channel/analog-channel.json)).

- **Sparrow2** — the name of the radio chip inside Goggles 3 that this project uses to receive the
  analog signal.

- **Sync (line / field sync)** — the timing pulses hidden in the video that tell the decoder where
  each line and each picture begins. Lose sync and the picture tears or rolls.

- **Tear / tearing** — a split across the picture, caused by drawing a new picture into a buffer
  while it is being shown. The v0.3 writer avoids it.

- **Temporary mode** — the mode for anyone afraid for their goggles: analog runs only until you switch the goggles off, and after a power-off nothing of it runs or starts ([README](../../README.md#two-modes)). On firmware 01.00.1600 it is `try` (ended with `end`), which puts ANALOG in Select Aircraft until power-off; on 01.00.1400 it is started from a Windows PC ([v0.6.0 README](../../release/v0.6.0/README.md#two-modes)).

- **tinkerglass** — the mod platform for DJI Goggles 3 by Zuim (AGPL-3.0); with MacieGx's analog mod it adds ANALOG as one more aircraft in the goggles' own *Select Aircraft* list ([README](../../README.md)). Both modes on firmware 01.00.1600 run on it: `try` runs it from a RAM disk until you switch the goggles off, `install` keeps it in the goggles ([v0.5 README](../../release/v0.5/README.md)).

- **`try`** — the Temporary mode of v0.6.0: it puts ANALOG in the goggles' *Select Aircraft* list until you switch the goggles off, and after a power-off nothing of it runs or starts. It refuses over a Permanent install, and you can end it at once with `end` ([v0.6.0 README, Two modes](../../release/v0.6.0/README.md#two-modes)).

- **VTX** — the video transmitter on the drone. For bench tests, keep it at its lowest power and a
  few metres away.

- **Writer (the VIDEO0 plane)** — the part of the project that paints the decoded rows onto the
  goggles' screen. "writer ... NO PICTURE" means it could not draw.


---

*Built for issue #49, from `docs/KNOWLEDGE.md` and `release/v0.3.1/README.md`. Where one of these
documents is silent on a word, this page says so rather than guessing.*

## More words

From a second draft of this page (#121), the words the list above does not have yet.

- **AGC (automatic gain control)** — DJI's own receiver gain that adjusts itself to the signal. After a run ends and the goggles are back in DJI mode, the AGC — not anything of ours — owns the gain again.

- **DMA** — direct memory access: the radio chip writing the samples it captures into memory by itself, without waiting on the main processor. The "foreign DMA window" is a stretch of the old capture ring where the radio's own writes land, and it put noise into the picture.

- **dry run (`--dry`)** — a test mode that prints every command the script would send and answers with real recorded goggles output, so you can watch a whole run, start to `RESTORED`, with no goggles connected ([release README](../../release/v0.3.1/README.md)).

- **fsync (`--fsync`, `--writer fsync`)** — the picture-writer mode that pushes a whole field to the screen at once. It removes the *tear* and costs about 5 ms of latency in the model; the older `--writer front` mode brings the tear back.

- **gain index (`--gain`)** — the receiver gain setting, a number from 0 to 13. Index 0 is the "clean picture" setting for a drone a few metres away; 12 is DJI's stock value; `--gain stock` writes nothing at all.

- **H sync (horizontal sync)** — the pulse in an analog video signal that marks the start of each horizontal line. The decoder uses it to find its place in each line; the project's decoder notes talk about re-taking and coasting through missing syncs.

- **restore** — putting the goggles back the way DJI shipped them at the end of a run (or by hand with `analog_stop.sh`): stock receiver gain, a plain bring-up, the video plane off. A good run ends with the word `RESTORED` ([release README](../../release/v0.3.1/README.md)).

- **slot lock** — an attempted fix that pinned the radio's scan to a single channel. It made the *arm lottery* state binary (about 95 % or about 10 % coverage) but did not cure it, so it is a dead end for now.

- **spur** — an unwanted receiver tone about 1.1 MHz away from the tuned frequency. It lays a fine beat texture over the picture; the light filters only soften it.

- **V sync (vertical sync)** — the pulse that marks the start of each field, the "vertical" start of the picture. The decoder uses it to find the top of each field; the project's decoder notes talk about the vertical rhythm and re-locking.
