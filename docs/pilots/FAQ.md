# FAQ for pilots: analog FPV on DJI Goggles 3

**Something does not work, or your question is not here?** [Connect your own AI agent](../../README.md#with-your-ai-agent): it sees your log and your message, so it is usually quicker than a report.

Plain answers for people who fly FPV but do not write software. Every answer links to the page it comes from. This
page follows the README, the release pages and the signed list of versions as they stand on 26 December 2026. When
something is true for one version only, the answer says which version and which goggles firmware. Nothing here is a
promise about future versions.

**1. What does this project do?**

It shows the picture of an ordinary analog 5.8 GHz FPV camera inside DJI Goggles 3, received by the goggles' own
radio. No receiver module is added and nothing is soldered. There are two modes. In the permanent mode (firmware
01.00.1600 only), ANALOG becomes one more aircraft in the goggles' own *Select Aircraft* list and stays there after
you switch them off. In the temporary mode, everything is wiped when you switch the goggles off (nothing of it runs
after a power-off; a few files or empty folders can stay until you remove them, see question 13). ([README: Two
modes](../../README.md#two-modes), [README: Where it is now](../../README.md#where-it-is-now), [v0.4.1 release
instructions](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md))

**2. Why would I want to use it?**

One pair of goggles can show both analog and DJI digital, with no separate analog receiver module. On firmware
01.00.1600 (v0.6.0-alpha) you switch between ANALOG and your O4 in the goggles themselves, in *Status > Switch*. On
firmware 01.00.1400 you start analog from a Windows PC, and you switch the goggles off and on before you use them with
a DJI drone again. On DJI Goggles 3 it works today (see question 7). ([README: Two modes](../../README.md#two-modes),
[v0.6.0 release instructions](../../release/v0.6.0/README.md), [v0.4.1 release
instructions](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md))

**3. How is it different from a conventional analog receiver?**

There is no receiver module. The 5.8 GHz radio already inside the Goggles 3 receives the analog signal, and software
on the goggles turns it into a picture. The stock radio has no analog receive mode, so a volatile hook on the radio
core is the way in. Which software makes the picture depends on the version. v0.3.1 uses the project's own
black-and-white decoder. v0.4.1 uses the engine of tinkerglass by Zuim (radio hook, colour decoder, display writer).
v0.6.0 installs tinkerglass by Zuim with its analog mod by MacieGx, the same as v0.5.4 did. ([README: The short,
honest version](../../README.md#the-short-honest-version), [README: Where it is now](../../README.md#where-it-is-now),
[v0.4.1 release
instructions](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md),
[README: Two modes](../../README.md#two-modes))

**4. What equipment do I need?**

DJI Goggles 3 and an analog 5.8 GHz camera with its video transmitter (for v0.6.0: "an analog 5.8 GHz camera or drone
to look at"). The rest depends on your firmware and version:

- **Firmware 01.00.1600, v0.6.0-alpha:** Windows 10 or 11. Its script downloads adb and Python itself, once, and
  checks each one. Or any computer with Python 3.9 or newer and adb. You also need the Shramko Goggles Link installer
  (versions 1.6.6 to 1.7.0) in your Downloads folder: after a power-on the goggles have no adb, so the script runs it
  to turn on service mode. That is for the command line; with Shramko Goggles Link 1.7.1 or newer you type no commands
  (see question 14). While the Permanent mode runs, adb is there by itself.
- **Firmware 01.00.1400, v0.4.1-alpha (colour):** a USB data cable, a Windows PC with Git Bash and adb, the Shramko
  Goggles Link installer (1.6.6 to 1.7.0; tested with 1.6.6) in your Downloads folder, and your transmitter's
  frequency in MHz.
- **Firmware 01.00.1400, v0.4.2-alpha one-click (colour, test build for testers):** a USB-C cable to a port on the PC
  itself, the drone and its video transmitter on before the start, the camera set to NTSC, and the Shramko Goggles
  Link installer (1.6.6 to 1.7.0) in Downloads. Windows only.
- **Firmware 01.00.1400, v0.3.1 one-click (black-and-white):** a USB-C data cable and a Windows PC. The package
  downloads adb, Python and Git Bash itself, and asks for the Shramko Goggles Link installer (v0.3.1 asks for 1.6.6;
  newer versions were not verified). Set the camera to NTSC and the transmitter to its lowest power.

Close DJI Assistant 2 first. ([README: Download](../../README.md#download), [v0.6.0 release
instructions](../../release/v0.6.0/README.md), [v0.4.1 release
instructions](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md),
[one-click package v0.4.2](../../release/oneclick-v0.4/README.md), [one-click
package](../../release/oneclick/README.md), [v0.3.1 release instructions](../../release/v0.3.1/README.md))

**5. Which goggles, computers and firmware are supported?**

DJI Goggles 3. For DJI Goggles N3 and DJI Goggles 2 there are experimental packages that the project has not run on
such goggles (see question 17); the v0.4 release page lists Integra as not supported. Firmware 01.00.1400 has v0.3.1
and v0.4.1, both temporary and started from a Windows PC, and v0.4.2 as a test build not yet run on goggles. Firmware
01.00.1600 has v0.6.0, with both modes. On any other Goggles 3 firmware v0.6.0 refuses `try` and `install` and changes
nothing, and Shramko Goggles Link's signed list offers no analog version. Do not update your firmware for this, and
going back to an older firmware is not needed and not advised. On a Mac: for v0.3.1 the dry run works, but a live run
isn't supported yet; the v0.4 page lists Mac as not supported; v0.6.0 can run from any computer with Python 3.9 or
newer and adb, but whether it was tried on a Mac is not said in the docs yet. The checks named on the release pages
were made on the project's own goggles. (See also question 16.) ([README: Two modes](../../README.md#two-modes),
[README: Download](../../README.md#download), [v0.4.1 release
instructions](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md),
[v0.4.2 release instructions](../../release/v0.4/README.md), [v0.6.0 release
instructions](../../release/v0.6.0/README.md), [Goggles Link contract](../goggles-link-contract.md))

**6. Can I keep using my existing analog cameras and transmitters?**

A list of cameras and transmitters that work is not said in the docs yet; testers are asked to report theirs. How you
choose the channel depends on the version. On 01.00.1600 (v0.6.0) you pick your camera's band and channel in the
goggles. On 01.00.1400, v0.4.1 needs your frequency in MHz, for example R1 5658. The channel search in v0.4.2 (bands A
B E F R) has not yet run on real goggles. v0.3.1 scans 68 channels and wants the transmitter at its lowest power. On
01.00.1400 set the camera to NTSC (v0.3.1, v0.4.2); a PAL camera was not tried with a drone on v0.4. For v0.6.0, NTSC
or PAL is not said in the docs yet. ([v0.6.0 release instructions](../../release/v0.6.0/README.md), [v0.4.1 release
instructions](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md),
[v0.4.2 release instructions](../../release/v0.4/README.md), [v0.3.1 release
instructions](../../release/v0.3.1/README.md))

**7. Can I fly with it?**

Yes. On firmware 01.00.1600 ANALOG sits in the goggles' own menu and shows your analog drone in colour; fly it as you
fly any analog FPV setup, under the rules where you live. Tell us what you saw, good or bad. ([v0.6.0 release
instructions](../../release/v0.6.0/README.md))

**8. What works today?**

- **Firmware 01.00.1400, v0.4.1-alpha (temporary, from a PC):** a colour picture. On 13 December, with one drone with
  an NTSC camera on R1 (5658 MHz), the picture was clean: sync 100 %, noise 0 %. After each run DJI's radio and stock
  screen came back. That is one drone, one channel, one pair of goggles, on a table. v0.4.1 is a pre-release; the
  [status log](../STATUS.md) notes that its changed launcher has not yet been run on goggles.
- **Firmware 01.00.1600, v0.6.0-alpha (both modes):** ANALOG is in the goggles' own *Select Aircraft* menu: an analog
  drone in colour, received by the goggles' own radio. On Goggles 3 it is the same as v0.5.4. On 18 December it was
  run with a drone: after a fresh power-on the Permanent mode came up by itself, ANALOG on R1 (5658 MHz) showed a
  colour picture with the drone's on-screen readouts, a 29 s recording was saved, `pause` and `resume` worked, and so
  did the switch back to O4. The Temporary mode was checked with v0.5.0 and v0.5.1: after a `try` and a power-off,
  nothing of it ran. `pause` gives you DJI's own screen and O4 back within about 30 seconds (if not, it asks you to
  switch the goggles off and on), and `resume` brings ANALOG back. The goggles' analog channel list can be moved
  through while a search runs, and after the search the selection stays on the same channel when the new list has it
  (otherwise it goes to the All channels row).
- **Firmware 01.00.1400, v0.3.1 (also inside the one-click package):** a black-and-white picture from the project's
  own decoder, in one eyepiece, the right one as worn. Live with the drone, 82.2 % of the picture rows were refreshed
  on average (75-88 %), about 11800 lines per second. That was v0.3.1 itself; the one-click package was not run with a
  drone.

([README: Where it is now](../../README.md#where-it-is-now), [README: Two modes](../../README.md#two-modes), [README:
Download](../../README.md#download), [v0.4.1 release
instructions](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md),
[v0.6.0 release instructions](../../release/v0.6.0/README.md), [v0.3.1 release
instructions](../../release/v0.3.1/README.md), [one-click package](../../release/oneclick/README.md), [v0.6.0 release
notes](../../release/RELEASE_NOTES-v0.6.0-alpha.md))

**9. What is still experimental or not working?**

- **v0.4.1 (01.00.1400):** a pre-release; the [status log](../STATUS.md) notes that its changed launcher has not yet
  been run on goggles.
- **v0.4.2 (01.00.1400):** the one-click colour package and the automatic channel search have not yet been run on
  goggles, only on a PC with a stand-in for them. Testers are wanted.
- **v0.3.1 (01.00.1400):** black and white only, and the gain is tuned for a drone close by (tested up to 5 m). Fast
  pans split the screen into horizontal bands that lag (#58). After a radio bring-up the capture starts in a good or a
  bad state at random, so the script tries up to 6 bring-ups.
- **v0.6.0 (01.00.1600):** the BACK-tap escape at power-on is in tinkerglass' code but was not tried on goggles. After
  you use Shramko Goggles Link 1.7.0's PC screen mode with the Permanent mode installed, switch the goggles off and
  on.
- **v0.6.1 (01.00.1600):** adds Screen Cast (the goggles' screen on a PC), but it is held back for a check. After a
  Screen Cast session the goggles did not answer on service USB at the next normal power-on, until they were switched
  off and on again. The signed list says to use v0.6.0 until this is cleared.
- **DJI Goggles N3 and DJI Goggles 2:** experimental, not run on such goggles by the project (see question 17).
- **Mac:** v0.3.1 and v0.4: a live run on a Mac isn't supported yet. v0.6.0: its page says `analog_menu.sh` runs on a
  Mac; whether it was tried on one is not said in the docs yet.
- **Across versions:** the latency has not been proven yet on any of them. On v0.4 a PAL camera was not tried with a
  drone. The checks named on the release pages were made on the project's own goggles.

([README: Two modes](../../README.md#two-modes), [README: Where it is now](../../README.md#where-it-is-now), [README:
Download](../../README.md#download), [v0.4.2 release instructions](../../release/v0.4/README.md), [v0.3.1 release
instructions](../../release/v0.3.1/README.md), [v0.6.0 release instructions](../../release/v0.6.0/README.md), [v0.4.1
release
instructions](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md),
[signed list of versions](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/channel/analog-channel.json))

**10. What latency has actually been measured, and what is only a model?**

Glass-to-glass latency — the time from the camera lens to your eye — has not been proven yet on any version, v0.4.1
and v0.6.0 included. In a flash test in the night to 11 December with the project's own black-and-white decoder
(before v0.3.0; not v0.4.1 or v0.6.0), a response showed 35-55 ms after a flash (median about 48 ms), but only on 19 %
of the flashes; the test needs 25 %. The project's model, an estimate rather than a result, puts the v0.1 build at
about 25-31 ms on average (about 45-70 ms in the worst 1 of 20 cases). On v0.3.1, the whole-field writer costs about
+5 ms by the model, not proven yet; `--writer front` removes it and brings the tear back. ([README: Where it is
now](../../README.md#where-it-is-now), [status log](../STATUS.md), [what works and what does not](../KNOWLEDGE.md),
[v0.3.1 release instructions](../../release/v0.3.1/README.md))

**11. What is the latency target?**

The stated goal is at most 20 ms glass-to-glass, ideally under 10 ms, with 5 ms as the dream. As of 11 December, the
stated priority was a clean, flyable picture first, even at 30-50 ms, but the goal of at most 20 ms stays. That is a
target the project is working toward, not a measured result, and the next question explains why "under 10 ms" can only
mean part of the chain. ([status log](../STATUS.md), [what works and what does not](../KNOWLEDGE.md))

**12. Why can't the average latency be under 10 ms?**

An analog camera samples each point of the scene once per field. That costs 8.3 ms on average for NTSC and 10.0 ms for
PAL, and the camera adds about 2 ms more. So even with an ideal receiver the NTSC floor is about 10.3 ms, whatever is
built. What can go under 10 ms is the project's own part (the receiver plus the display): 7.1 ms on average in the 9
December model of the project's own receiver and display. For v0.4.1 (tinkerglass' colour decoder and display writer)
and v0.6.0 (tinkerglass with its analog mod), this is not said in the docs yet. ([display route study, section
3](../latency/DISPLAY-ROUTE.md#3-why-under-10-ms-mean-glass-to-glass-is-impossible-with-an-analog-camera), [v0.4.1
release
instructions](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md))

**13. Is it safe for my goggles, and what about my warranty?**

The project's one hard line is that the goggles must stay working: every change it makes is volatile or has a tested
undo. What stays depends on the mode:

- **Temporary, 01.00.1400, v0.4.1:** nothing it changes survives a power-off. It uses the Shramko Goggles Link
  installer only to switch on service mode.
- **Temporary, 01.00.1400, v0.3.1:** while it runs it changes the memory of your goggles and their radio. It turns on
  service mode (USB debugging) and sets SELinux (a security setting) to permissive until power-off. A power cycle
  returns the goggles to stock; its program files stay in a folder on the goggles until you delete them.
- On 01.00.1400, switch the goggles off and on after a session, before you use them with a DJI drone.
- **Temporary, 01.00.1600 (v0.6.0 `try`):** tinkerglass runs from a RAM disk; its settings and log go to
  `/data/tinkerglass`. After a power-off nothing of it runs or starts; two empty folders stay until you run `end` or
  `remove`.
- **Permanent, 01.00.1600 (v0.6.0 `install`):** it writes tinkerglass and its settings to the goggles, plus two small
  start files that are backed up first, on the goggles and on your PC. `remove` takes it off, and `boot-off` keeps it
  but does not start it at power-on. If a start is not healthy, the stock DJI menu comes back by itself. `install`
  leaves tinkerglass' USB mode off. If you turn it on (`usb-on`), any program on the PC can write or delete files on
  the goggles (all but `/system` and `/vendor`), with no pairing.
- **Both v0.6.0 modes** set SELinux to permissive until power-off; the Permanent mode sets it again at every power-on
  until `boot-off` or `remove`. Nothing is written to `/system`, the bootloader, the boot slot, raw partitions or the
  radio firmware. These goggles have no recovery partition and no known way to reflash them.

It is an independent, unofficial project, not made or supported by DJI. Any goggles modification can affect your DJI
warranty or account; the risk is yours. ([README: The short, honest
version](../../README.md#the-short-honest-version), [README: Safety and your
goggles](../../README.md#safety-and-your-goggles), [v0.3.1 release instructions](../../release/v0.3.1/README.md),
[v0.3.1 safety notes](../../release/v0.3.1/SAFETY.md), [v0.4.1 release
instructions](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md),
[v0.6.0 release instructions](../../release/v0.6.0/README.md), [security policy](../../SECURITY.md))

**14. Is there a one-click installer, and where are the instructions?**

- **Firmware 01.00.1400, black-and-white (v0.3.1):** yes. Unzip, double-click `START-HERE-WINDOWS.cmd` and answer its
  plain-words questions. A live run needs the goggles on USB; the dry run needs none. ([README:
  Download](../../README.md#download), [one-click package](../../release/oneclick/README.md))
- **Firmware 01.00.1400, colour (v0.4.2):** a one-click package is out as a test build. It has not yet been run on
  goggles: [how to test it](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/134). ([one-click package
  v0.4.2](../../release/oneclick-v0.4/README.md))
- **Firmware 01.00.1400, colour (v0.4.1):** not one-click. You type a few commands in Git Bash and give your camera's
  frequency. The [status log](../STATUS.md) notes that its changed launcher has not yet been run on goggles. ([README:
  Two modes](../../README.md#two-modes), [README: Download](../../README.md#download), [v0.4.1 release
  instructions](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md))
- **Firmware 01.00.1600 (v0.6.0):** no Git Bash needed: you type one PowerShell command per step. Its `install` is the
  permanent install, and `remove` takes it all off. ([v0.6.0 release instructions](../../release/v0.6.0/README.md))
- **Without a script:** yes, on firmware 01.00.1600. Shramko Goggles Link 1.7.1 or newer installs analog from its
  Analog panel: it picks the right version for your firmware from a signed list and offers *Try it: gone after
  power-off* (Start analog) and *Keep it: stays after power-off* (Install); Stop analog or Remove, in the same window,
  takes it off. On firmware 01.00.1400 it offers the one-click packages, v0.4.2 (colour) first. ([README:
  Download](../../README.md#download), [signed list of
  versions](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/channel/analog-channel.json), [Goggles Link
  contract](../goggles-link-contract.md))

The README lists the SHA-256 (a unique fingerprint) of the v0.3.1 and v0.4.1 downloads, and the release notes that of
v0.6.0; check it before you unzip. Run only the official release zips; never run goggles programs somebody sends you.
Close DJI Assistant 2 first, and never start analog while the goggles are updating firmware. ([README:
Download](../../README.md#download), [v0.6.0 release notes](../../release/RELEASE_NOTES-v0.6.0-alpha.md), [README: How
you can help](../../README.md#how-you-can-help))

**15. How can I follow the project, and how can I help without writing code?**

Read the [status log](../STATUS.md) for the running record of what was done and what is next. Report v0.3.1 and v0.6.0
results in [issue #57](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/57); for v0.4.1, open an
[issue](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues) as its page says. Testers with firmware
01.00.1400 are wanted for v0.4.2 in [issue #134](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/134),
and Mac owners can help in [issue #29](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/29). Without
writing code you can also take a light task, or help with research, translations and docs — see the [contributor
guide](../contribute/README.md) and [CONTRIBUTING](../../CONTRIBUTING.md). ([README:
Download](../../README.md#download), [v0.6.0 release instructions](../../release/v0.6.0/README.md), [v0.3.1 release
instructions](../../release/v0.3.1/README.md), [v0.4.1 release
instructions](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md),
[v0.4.2 release instructions](../../release/v0.4/README.md))

**16. Which version should I use?**

It depends on your goggles' firmware. Do not update your firmware for this.

- **01.00.1600:** v0.6.0-alpha, the version the signed list recommends, from Shramko Goggles Link 1.7.1 or newer, or
  from the command line: `try` for the temporary mode or `install` for the permanent one. A permanent install made by
  v0.5.4 can stay as it is. Coming from v0.5.3 or older: `remove` (or `end`) first, then `install` (or `try`). The
  same if you have v0.6.1: `remove` (or `end`) first. v0.6.1 is newer but held back for a check (see question 9).
  v0.7.0 is for DJI Goggles N3: on Goggles 3 its package installs the same tinkerglass as the held-back v0.6.1, so
  stay on v0.6.0.
- **01.00.1400:** v0.4.1-alpha for colour, started from Git Bash. Or the v0.3.1 one-click package for black-and-white
  with a double-click. Or, as a tester, the v0.4.2 one-click colour package, which has not yet been run on goggles.
- **Any other Goggles 3 firmware:** there is no analog version for it.

([README: Download](../../README.md#download), [README: Two modes](../../README.md#two-modes), [README: Where it is
now](../../README.md#where-it-is-now), [signed list of
versions](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/channel/analog-channel.json), [v0.6.0 release
notes](../../release/RELEASE_NOTES-v0.6.0-alpha.md), [v0.7.0 release
page](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.7.0-alpha), [Goggles Link
contract](../goggles-link-contract.md))

**17. I have DJI Goggles N3 or DJI Goggles 2. Is there something for me?**

Yes, both are on their way. Each has the Temporary mode: a power-off ends it.

- **DJI Goggles N3, firmware 01.00.0900:** the fix is written and checked on a PC. It comes with v0.11.0 and the next Shramko Goggles Link, so
  wait for these two. If you tried v0.7.0-alpha of 23 December: `end` removes its files, they are in one folder on the
  goggles.
- **DJI Goggles 2:** `try` and `end`, for people who like to tinker. The receiver comes from
  [OpenDJI](https://github.com/LAP87/OpenDJI) and showed live colour on its maintainer's own Goggles 2 in December 2026.
  You bring your own root access, and after every power-on you run a step of OpenDJI that loads a program into the radio
  chip from a PC. OpenDJI says that a power-off undoes it; I own no Goggles 2 to check that.

Here both packages are checked on a PC; the first reports from real goggles are yours to write. Keep the firmware you
have. Reports: [issue
#73](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/73) for N3, [issue
#75](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/75) for Goggles 2. ([v0.7.0 release
page](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.7.0-alpha), [signed list of
versions](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/channel/analog-channel.json), [v0.6.0 module
for N3](../../release/v0.6.0/models/n3/README.md), [v0.6.0 module for Goggles
2](../../release/v0.6.0/models/g2/README.md))
