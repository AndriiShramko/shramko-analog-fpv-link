# A pilot's glossary

Plain words for the terms this project uses. It is for a pilot at the flying field who opens
[KNOWLEDGE.md](../KNOWLEDGE.md) or the [release README](../../release/v0.3.1/README.md) and gets lost in the first
table. Each word is explained the way you'd explain it to a friend, and where it helps, what you see in the goggles
when it goes wrong. The words this project invented (ring C, arm lottery, mute-lock, and the others marked below)
take their meaning from our own documents, with a link; where the documents do not say, the entry says so. In
alphabetical order.

**adb** — the Android tool the PC uses to talk to the goggles (send commands, copy files). The start script runs
almost everything through it. If `adb` is missing or the goggles are not in service mode, the script refuses to
start.

**arm lottery** — our name for a quirk of the radio: after a bring-up, the capture wakes up in a good state (about
90-93 % of the air time reaches the screen), a bad state (about 50 %), or not at all, and which one you get is
random. The start script simply tries up to 6 bring-ups until it gets a good one. You see it as the line
`arm BAD on bring-up N of max 6 ... one more bring-up`; it is normal, the script retries on its own. Defined in
[KNOWLEDGE.md](../KNOWLEDGE.md) ("Arm lottery") and issue
[#36](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/36).

**BAD / GOOD / NOSTART** — the three states the capture can wake up in after a bring-up (see arm lottery). GOOD is
the one you want; BAD loses many lines; NOSTART means the capture never began. The script's `arm check` line tells
you which one you got.

**bring-up** — the sequence that puts the goggles' radio into the mode where it will capture and hand us the signal.
The script runs it (with the mute-lock words) before it can show a picture; the restore at the end runs a plain
bring-up to put the radio back the way DJI shipped it.

**coverage** — how much of the air time actually reaches the screen, as a percentage. The status line's `coverage
93.4 %` means 93.4 % of the time the radio delivered usable samples. It is the single best number for "is the
picture going to be smooth"; when it drops, rows go stale and you see bands lag on fast pans. Defined in
[KNOWLEDGE.md](../KNOWLEDGE.md) ("Coverage").

**daemon** — the receiver program that runs on the goggles themselves (`daemon_s2_sdr_daemon_r13gw`): it tunes the
radio, decodes the stream and puts the picture rows into shared memory for the writer. You do not run it; the start
script starts it for you.

**dry run** — `bash analog_start.sh --dry`: the script prints every command it would send and answers with real
goggles output from earlier sessions, so you can watch a whole run (it ends with `RESTORED`) without any goggles.
A good way to see what the messages mean before you trust them with your hardware.

**field** — half of a TV frame. An analog NTSC picture is built 60 fields a second, each about 16.7 ms; the decoder
places one field after another. When the script says `fields 893`, it counted how many fields the writer pushed.

**fmask** — a decoder setting that skips the part of the old capture ring where the goggles' own firmware writes
(the "foreign window"). On ring C there is no such window, so fmask is off. Defined in
[KNOWLEDGE.md](../KNOWLEDGE.md) and issue [#35](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/35).

**foreign records** — samples that the goggles' own firmware (another program, not ours) writes into the same memory
ring. The status line's `foreign 0.0 %` counts them; it must stay at 0. If it rises, the line `!!! ring C reads
foreign records` appears and the picture may show the old rolling wave — stop and report it (release README, step 7).

**fsync** — our video writer's "whole field" mode (`--writer fsync`, the v0.3.1 default): it waits for a free screen
buffer, draws the entire field into it, and shows it at a fixed row, so the picture never tears. The older `--front`
mode draws straight into the buffer the panel is already showing, which is faster but tears. Defined in
[KNOWLEDGE.md](../KNOWLEDGE.md) ("A rolling wave when the camera moves").

**gain index** — the receiver's volume, 0 to 13. Index 0 is the "clean picture" setting this project uses; index 12
is what DJI's firmware picks by itself. With the drone close, DJI's own gain overloads the receiver and the picture
sparkles; dropping to index 0 fixes it. You set it with `--gain N`. Defined in the release README and
[KNOWLEDGE.md](../KNOWLEDGE.md) ("Noisy live picture").

**glass-to-glass** — the total delay from the light hitting the drone's camera lens to that light reaching your eye
in the goggles. The project's long-term goal is 20 ms or less; it is still not measured on the real hardware.

**herringbone** — a fine zigzag or chevron texture over the picture. It comes from an overloaded receiver lane, not
from a radio spur; turning the gain down (index 0) removes it. Defined in
[KNOWLEDGE.md](../KNOWLEDGE.md) and the herringbone study it links to.

**hook** — a small program we patch into the goggles' radio core to make it capture the signal our way. There are a
few builds (r13 for the start, r9 for the restore); the start script checks the right one is loaded by its size and
hash before it trusts the picture.

**H sync** — the "horizontal sync" pulse: the short pulse at the start of every TV line that tells the decoder a new
line begins. The decoder finds the picture by these pulses; `H=76` in the script's output counts how many it saw.

**I/Q** — the two numbers (in-phase and quadrature) the radio reports for the signal it hears at each instant. Together
they are one point on a circle; a clean receiver draws a circle, an overloaded one collapses the circle onto a line
(see overload). Every picture this project shows is decoded from these I/Q samples.

**lane** — one of the two receive chains (two antennas) the goggles have. Lane 0 is `Ia,Qa`, lane 1 is `Ib,Qb`. The
script can combine them or pick the cleaner one; when one lane is overloaded it can spoil the picture (see herringbone).

**listen** — the share of time the radio spends actually listening to the channel, as opposed to doing its own idle
scan. The mute-lock words raise it to 100 %; without them it is about 33 % on noise. The status line's `listen 100.0 %`
is a good sign. Defined in [KNOWLEDGE.md](../KNOWLEDGE.md) ("Mute-lock").

**mute-lock** — our name for five small settings (words) we write into the radio so its own idle scan (a roughly
0.5 s cycle) stops interrupting the capture. They come from AnalG3N and free-visor; a plain bring-up at the end puts
them back the way DJI shipped them. Defined in [KNOWLEDGE.md](../KNOWLEDGE.md) ("Mute-lock").

**NTSC** — the analog TV standard most 5.8 GHz FPV cameras use (about 60 fields a second). This release shows NTSC
pictures, in black and white. If your camera is set to PAL, the picture will not decode correctly (see PAL).

**overload** — what happens when the signal into the receiver is too strong (the drone close, at DJI's own gain): the
I/Q samples collapse onto a line, the picture sparkles and torn lines appear. The fix is the receiver gain index 0.
Defined in [KNOWLEDGE.md](../KNOWLEDGE.md) ("Noisy live picture").

**PAL** — the other analog TV standard (about 50 fields a second), used by some cameras outside North America. This
release decodes NTSC only, so a PAL camera will not show a correct picture yet. Defined in
[KNOWLEDGE.md](../KNOWLEDGE.md) ("PAL camera shown as NTSC").

**rho** — a single number that says how "clean" a receiver lane is: near 0 for a healthy lane, above about 0.3 for an
overloaded one. The script uses it to tell a clean lane from one that would paint herringbone into the picture.
Defined in [KNOWLEDGE.md](../KNOWLEDGE.md) ("Antenna choice").

**ring C** — our name for the new capture ring (the memory the radio writes samples into) that has no "foreign
window": the older ring had a 4 ms hole every 16 ms where the goggles' own firmware wrote, and that hole was the
rolling wave. Ring C (with hook r13) is the v0.3 default. Defined in [KNOWLEDGE.md](../KNOWLEDGE.md) and issue
[#35](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/35).

**rolling wave** — the wave of rows that ripples up the screen when the camera moves, seen in v0.2. It had two causes
(a hole in the old capture ring, and drawing into the buffer being shown); ring C plus the fsync writer removed it in
v0.3. Defined in [KNOWLEDGE.md](../KNOWLEDGE.md) ("A rolling wave when the camera moves").

**rows** — the share of the picture's rows that are refreshed in a field, as a percentage. The status line's `rows
97.9 %` is high and good; when it drops (about 82 % with the drone on v0.3.1), the un-refreshed rows show an older
field and you see bands lag on fast pans. Defined in the release README ("Known issues").

**SELinux** — the goggles' built-in security. The script switches it to "permissive" for the session (one byte,
undone by a power cycle) so our programs are allowed to run; if it stays "enforcing", nothing of ours can run.

**service mode** — the goggles' developer mode (USB debugging), which lets the PC talk to them over adb. Shramko
Goggles Link 1.6.6 turns it on; it stays on until you power the goggles off.

**slot lock** — a workaround for the arm lottery tried in v0.3 (keep the radio on one channel's scan slot). It made
the bad state more predictable but did not cure it, so it is not on by default. Defined in
[KNOWLEDGE.md](../KNOWLEDGE.md) ("Slot lock as the lottery cure").

**Sparrow2** — the name of the goggles' radio chip (a Cortex-M7 core). The "hook" is patched into it; the radio
firmware check in the start script is about its images.

**tear** — screen tearing: the top and bottom of the picture come from different moments, so a hard horizontal pan
shows a offset. The old `--front` writer tore; the fsync writer does not. Defined in
[KNOWLEDGE.md](../KNOWLEDGE.md) ("A rolling wave when the camera moves").

**trk_rejects** — "tracker rejects": a count from the arm check of how many times the radio's tracker failed to lock.
A good capture has few (under 1000); a bad one has thousands. The script uses it, with coverage, to decide whether a
bring-up is worth keeping. Defined in [KNOWLEDGE.md](../KNOWLEDGE.md) ("Arm states on ring C").

**VOP** — "video output plane": one of the layers the goggles compose onto the screen. Our picture goes on display
VOP 0, which is the right eyepiece as you wear them. The script's restore switches VOP 0 off at the end.

**V sync** — the "vertical sync" pulse: the longer pulse that marks the start of a field (the top of the picture). The
decoder uses it to know where each field begins.

**writer** — the program on the goggles (`sdr_plane_out`) that takes the decoded picture rows and draws them onto the
screen (the VOP 0 plane). The start script runs it next to the daemon; `--writer fsync` is its no-tear mode.