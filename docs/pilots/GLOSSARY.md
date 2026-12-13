# Glossary for pilots: the words this project uses, in plain language

The project's main document, [KNOWLEDGE.md](../KNOWLEDGE.md), is written for radio engineers. This page takes the
words a drone pilot is likely to meet there and in the [release README](../../release/v0.3.1/README.md) and explains
them the way you'd explain them to a friend at the field. Words this project invented (ring C, arm lottery,
mute-lock) are explained the way our documents use them, with a link. Where a word is standard radio or video
vocabulary, the explanation is the common one. Nothing here is guessed.

The words are in alphabetical order.

**adb** — Android's command-line tool. The PC uses it to send commands to the goggles over the USB cable; the start
script needs it (and the [release README](../../release/v0.3.1/README.md) asks you to install Android platform-tools
for it).

**AGC (automatic gain control)** — DJI's own receiver gain that adjusts itself to the signal. After a run ends and
the goggles are back in DJI mode, the AGC — not anything of ours — owns the gain again.

**arm lottery** — one of this project's own terms. After the radio is woken up (a *bring-up*), the capture comes up
in a good state (GOOD, about 90-93 % coverage), a bad state (BAD, about 50 %) or does not start at all (NOSTART),
and which one you get is random. The start script therefore tries up to six bring-ups until it lands a GOOD one.
See [KNOWLEDGE.md](../KNOWLEDGE.md) and issue #36.

**BAD / GOOD / NOSTART** — the three states the capture can come up in after a *bring-up* (see *arm lottery*):
GOOD works, BAD loses many lines of the picture, NOSTART never starts. The start script only goes on with a GOOD.

**bring-up** — waking the radio up and loading the little program (the *hook*) so the analog capture can run. The
start script does one or more bring-ups (up to six) until the capture arms GOOD; a plain bring-up is also how the
goggles are put back at the end.

**channel** — one of the 68 fixed 5.8 GHz frequencies the receiver can use, named with a letter and a number
(A1 … X8) in the start script's table. Your camera's video transmitter has to be set to one of them; the script
scans all 68 and tunes to the strongest one that carries video.

**coverage** — the share of the air time that actually makes it into the picture (payload time over wall time). The
start script only carries on when coverage is 88 % or higher; low coverage means a picture full of missing lines.

**daemon** — a program that runs on the goggles and receives and decodes the radio signal. The current one is called
the receiver daemon r13gw.

**dBm** — the unit the channel scan uses for signal strength. The closer to zero the stronger: about -38 dBm is a
strong signal, and -55 dBm is the threshold the script uses to decide whether a transmitter is there at all.

**DMA** — direct memory access: the radio chip writing the samples it captures into memory by itself, without
waiting on the main processor. The "foreign DMA window" is a stretch of the old capture ring where the radio's own
writes land, and it put noise into the picture.

**dry run (`--dry`)** — a test mode that prints every command the script would send and answers with real recorded
goggles output, so you can watch a whole run, start to `RESTORED`, with no goggles connected
([release README](../../release/v0.3.1/README.md)).

**field** — one interlaced half of an analog TV frame. NTSC (the standard this build decodes) is built out of
fields; the project's test tables count "fields dropped" when the picture loses whole bands.

**fmask** — a decoder mask that skips the part of the old capture ring where the radio's own DMA writes noise. It
cut noisy lines by about 71 %, but the small hole it leaves every 16 ms was one cause of the v0.2 *rolling wave*.

**fsync (`--fsync`, `--writer fsync`)** — the picture-writer mode that pushes a whole field to the screen at once.
It removes the *tear* and costs about 5 ms of latency in the model; the older `--writer front` mode brings the tear
back.

**gain index (`--gain`)** — the receiver gain setting, a number from 0 to 13. Index 0 is the "clean picture" setting
for a drone a few metres away; 12 is DJI's stock value; `--gain stock` writes nothing at all.

**glass-to-glass** — the total delay from the camera lens to your eye, the latency number a pilot actually cares
about. It has not been measured yet; the goal is at most 20 ms.

**H sync (horizontal sync)** — the pulse in an analog video signal that marks the start of each horizontal line. The
decoder uses it to find its place in each line; the project's decoder notes talk about re-taking and coasting
through missing syncs.

**hook** — a small temporary program loaded only into the radio chip's memory, gone when the goggles are powered
off. The stock radio has no analog receive mode, so this hook is the way in
([release README](../../release/v0.3.1/README.md)).

**I/Q** — the raw radio samples (in-phase and quadrature) that the decoder turns into a picture. When the receiver
*overloads*, the I/Q samples "lie on a line" and the picture turns noisy.

**lane** — one of the radio's two receive paths, tied to antenna A or antenna B; the live status line reports the
stronger one as `antenna A` or `antenna B`. A lane that is too strong (overloaded) is what puts the herringbone
pattern into the picture.

**latency** — the delay between the camera seeing something and you seeing it on the screen. It is not measured yet;
the project's model puts the chain at roughly 25-31 ms, and the release says plainly that the latency is unproven.

**mute-lock** — one of this project's own terms. Five settings (the docs call them "words") that stop the stock
radio's idle scanning — a cycle of about half a second — so the analog capture gets the radio's full attention. A
plain bring-up puts them back. See [KNOWLEDGE.md](../KNOWLEDGE.md).

**NTSC** — one of the two analog TV standards (the other is PAL). The camera has to be set to NTSC: the current
build shows NTSC only, and in black and white ([release README](../../release/v0.3.1/README.md)).

**overload** — what happens when the receiver is hit with a signal that is too strong (a close drone, at DJI's own
gain): the picture turns noisy, with sparkle and torn lines. Turning the receiver gain down to index 0 is what fixes
it.

**PAL** — the other analog TV standard. The current build does not show a PAL picture (a PAL camera gets classified
as NTSC), so set the camera to NTSC.

**ping / PONG** — the "are you there?" check the scripts send to the radio. A PONG means the radio is alive; no PONG
makes the script stop and put the goggles back.

**restore** — putting the goggles back the way DJI shipped them at the end of a run (or by hand with
`analog_stop.sh`): stock receiver gain, a plain bring-up, the video plane off. A good run ends with the word
`RESTORED` ([release README](../../release/v0.3.1/README.md)).

**ring / ring C** — one of this project's own terms. The ring is the buffer in the radio's memory where the captured
samples are dumped. "Ring C" (loaded by hook r13) is the newer ring without the foreign DMA window; the old ring
(from v0.2, `--ring old`) has that window and is what caused the *rolling wave*.

**rolling wave** — a v0.2 artifact: a wave of lines rolling across the picture when the camera moves. v0.3 removed
it (with ring C plus the fsync writer).

**rows / lines** — the horizontal lines the picture is built from. NTSC sends 15734 lines per second; the live
status line reports the share of them that reach the screen.

**SELinux** — the security layer in the goggles' Linux. The scripts set it to "permissive" with a one-byte change
that a power cycle undoes, so they are allowed to run their own programs.

**service mode** — the goggles' USB-debugging mode that lets the PC talk to them over adb. Shramko Goggles Link
turns it on, and it stays on until the goggles are powered off ([release README](../../release/v0.3.1/README.md)).

**slot lock** — an attempted fix that pinned the radio's scan to a single channel. It made the *arm lottery* state
binary (about 95 % or about 10 % coverage) but did not cure it, so it is a dead end for now.

**spur** — an unwanted receiver tone about 1.1 MHz away from the tuned frequency. It lays a fine beat texture over
the picture; the light filters only soften it.

**tear (tearing)** — an artifact where the top and bottom of the picture come from different moments, so the image
looks cut horizontally. The older `--writer front` mode causes it; the fsync writer removes it.

**V sync (vertical sync)** — the pulse that marks the start of each field, the "vertical" start of the picture. The
decoder uses it to find the top of each field; the project's decoder notes talk about the vertical rhythm and
re-locking.

**VOP (display VOP 0)** — one of this project's own terms for the goggles' video output plane. The picture is drawn
on the plane called VOP 0 (the VIDEO0 plane), which is the **right** eyepiece as worn.

**writer** — the program on the goggles (called `sdr_plane_out`) that draws the decoded picture onto the screen.