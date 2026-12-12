# FAQ for pilots: analog FPV on DJI Goggles 3

Plain answers for people who fly FPV but do not write software. Every answer links to the page it comes from.
This page describes the project as it stands in the repository's current status log; nothing here is a promise
about future versions.

**1. What does this project do?**

It aims to show ordinary analog 5.8 GHz FPV video inside DJI Goggles 3, using the goggles' own radio and software
only — no extra receiver box. ([README](../../README.md))

**2. Why would I want to use it?**

If you fly both analog and DJI digital, the idea is that one pair of goggles shows both, with no separate analog
receiver module. Today it is a bench-only research build (see question 7). ([README](../../README.md))

**3. How is it different from a conventional analog receiver?**

Normally you plug a small analog receiver module into your goggles, or fly with a separate box and headset. This
project reuses the 5.8 GHz radio already inside the Goggles 3 and turns its signal into a picture in software; the
stock radio has no analog receive mode, so a temporary hook that lives only in the radio chip's memory is the way
in. ([README: why this was hard](../../README.md#why-this-was-hard-one-paragraph))

**4. What equipment do I need?**

DJI Goggles 3 on firmware 01.00.1400, a Windows PC with Git Bash, Python 3.8 or newer and `adb` (Android's
command-line device tool), a USB-C data cable, Shramko Goggles Link 1.6.6 (a separate Windows program that turns on
the goggles' service mode), and an analog 5.8 GHz camera and transmitter set to its lowest power. No extra receiver
hardware is used. ([release instructions](../../release/v0.3.1/README.md))

**5. Which goggles, computers and firmware are supported?**

DJI Goggles 3 only — other DJI goggle models are out of scope, and the work is verified on firmware 01.00.1400
only; do not change your goggles' firmware to try it. The computer side is a Windows PC started from Git Bash, and
testing so far covers one goggles unit on that one firmware. ([release instructions](../../release/v0.3.1/README.md),
[contributor guide](../contribute/README.md))

**6. Can I keep using my existing analog cameras and transmitters?**

Probably, if the transmitter is on one of the 68 channels the start script scans and is set to its lowest power, but
the project has not published a list of cameras and transmitters that work, and it asks testers to report theirs.
Set the camera to NTSC for now — NTSC and PAL are the two analog
video standards, and the current build does not show a PAL picture. ([release instructions](../../release/v0.3.1/README.md))

**7. Is it ready for everyday flying?**

No. It is a research build for the bench only, and the current prerelease says plainly: never fly with it. The
latency is not measured and the picture can drop without warning. ([release instructions](../../release/v0.3.1/README.md))

**8. What works today?**

A live picture from a drone camera appears in one eyepiece (the right one as worn), received by the goggles' own
radio. It is clean because v0.2 turned the receiver gain down: DJI's own setting overloads the receiver when the
drone is close. In the project's measured runs with the drone 3-5 m away, 0.4 % of the picture lines were noisy
against 16.7 % at DJI's gain. v0.3 keeps that gain; in its first live run about 8970 of NTSC's 15734 lines per
second reached the screen, and the picture is black-and-white. ([v0.2 release notes: before and after the gain
change](../../release/RELEASE_NOTES-v0.2.0-alpha.md), [v0.3 release notes](../../release/RELEASE_NOTES-v0.3.0-alpha.md),
[status log](../STATUS.md), [what works and what does not](../KNOWLEDGE.md))

**9. What is still experimental or not working?**

The rolling wave is fixed. In v0.2, when the camera moved, a wave of lines rolled across the picture; the two
causes were found the same night and v0.3 removes them. It was tested live with a drone on 11 December and reported
flyable by eye on the stand — a bench observation, not a flight test — though bars of interference still flashed now
and then; v0.3.1 makes them much smaller ([journal](../journal/2026-12-11-goggles3-clean-picture.md#the-rolling-wave-two-causes-found-the-same-night),
[v0.3 release notes](../../release/RELEASE_NOTES-v0.3.0-alpha.md), [v0.3.1 release notes](../../release/RELEASE_NOTES-v0.3.1-alpha.md)). What is still open: colour is not decoded yet,
the receiver gain is tuned for a drone within a few metres, on fast pans the picture splits into horizontal bands
that lag (#58),
starting sometimes needs a few radio bring-ups before the picture arms, and only the right eyepiece, NTSC video,
one goggles unit and one firmware have been tested. Latency has not been proven either.
([what works and what does not](../KNOWLEDGE.md), [status log](../STATUS.md))

**10. What latency has actually been measured, and what is only a model?**

Glass-to-glass latency — the time from the camera lens to your eye — has not been proven yet. One test saw a
response 35-55 ms after a screen flash, but it caught too few flashes to count as a measurement; the project's
model, which is an estimate rather than a result, puts the chain at roughly 25-31 ms on average, and the v0.3
release notes say its new display writer costs about 5 ms more in the model. Neither figure has been measured, and
the latency of v0.3 itself is unproven.
([status log](../STATUS.md), [what works and what does not](../KNOWLEDGE.md))

**11. What is the latency target?**

The stated goal is at most 20 ms glass-to-glass, ideally under 10 ms, with 5 ms as the dream. The near-term
priority is a clean, flyable picture first, even at 30-50 ms, but the goal of at most 20 ms stays. That is a target
the project is working toward, not a measured result, and the next question explains why "under 10 ms" can only mean part of the chain. ([status log](../STATUS.md), [README](../../README.md))

**12. Why can't the average latency be under 10 ms?**

An analog camera reads each point of the scene only once per video field, which happens every 16.7 ms in NTSC and
alone adds about 8 ms on average — no receiver can remove that. In the project's model, what can go under 10 ms is its own part
(the receiver plus the display), not the end-to-end average. ([display route study, section 3](../latency/DISPLAY-ROUTE.md))

**13. Is it safe for my goggles, and what about my warranty?**

What it changes on the running goggles lives in memory, including a relaxed security setting (SELinux) and USB
debugging, and a power cycle returns them to stock; nothing is written to the system, the bootloader or the radio's
calibration, but its program files stay in a folder on the goggles until you delete them. It is an independent, unofficial
project not made or supported by DJI, and any goggles modification can affect your warranty — the risk is yours.
([README: safety](../../README.md#safety-and-your-goggles),
[security policy](../../SECURITY.md))

**14. Is there a one-click installer, and where are the instructions?**

There is no permanent install: the published version is a bench prerelease that you start and stop from a PC, and
the [release instructions](../../release/v0.3.1/README.md) have the full steps, options and safety rules. Never run
prebuilt binaries somebody sends you — the official release zip lists a SHA-256 hash (a unique fingerprint) for
every file and ships the
full source so you can rebuild them. Technical background lives in the [docs folder](../); tasks for
contributors are in the [contributor guide](../contribute/README.md).

**15. How can I follow the project, and how can I help without writing code?**

Watch or star the repository, and read the [status log](../STATUS.md) for the running record of what was done and
what is next. Without writing code you can take a light task from the [issue list](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues),
send a test result if you try the prerelease, or help with documentation and translations — see the
[contributor guide](../contribute/README.md) and [CONTRIBUTING](../../CONTRIBUTING.md).
