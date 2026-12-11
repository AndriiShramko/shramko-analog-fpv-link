# Let your AI agent install and test it

You do not have to be a programmer. Copy the whole block below into your own coding agent (Claude Code, Codex, Qwen
Code or another one that can run commands on your Windows PC) and answer its questions.

Read this first: it is an unofficial experiment, at your own risk, without any warranty. See
[SAFETY.md](../SAFETY.md) and [DISCLAIMER.md](../DISCLAIMER.md). Bench only, never in flight.

```text
Help me install and test Shramko Analog FPV Link v0.3.1-alpha: it shows an analog 5.8 GHz FPV picture on DJI Goggles 3.
Talk to me in my language. Go one step at a time and tell me what you see.

Sources (read them before you do anything):
- https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.3.1-alpha
- SAFETY.md, DISCLAIMER.md and README.md inside the release zip

Hard rules:
- Do only what the package README and SAFETY.md describe. Never flash, update or downgrade any firmware, never write to
  /system, /vendor or the radio, never reboot the goggles by command, never edit the release files.
- Never run analog_start.sh with --accept-risk, and never set ANALOG_ACCEPT_RISK, until you have shown me the full risk
  notice and I have said yes in my own words.
- Ask me before you install or download anything.
- Never kill a running analog script or close its window. If it was interrupted anyway, run "bash analog_stop.sh".
- If anything is unclear or looks wrong, stop, let the script restore, and ask me to switch the goggles off and on.

Steps:
1. Ask me to read the model and the firmware version in the goggles' menu. Continue only for DJI Goggles 3 with
   firmware 01.00.1400. Anything else: stop, and tell me it is not supported.
2. Check the PC (Windows 10 or 11): Git for Windows (Git Bash), Python 3.8 or newer, Android platform-tools (adb),
   Shramko Goggles Link 1.6.6 for Windows, a USB-C data cable. Help me get what is missing from the official sources
   named in the package README.
3. Download analog-v0.3.1-alpha.zip from the release page and check its SHA-256. It must be
   ZIP_SHA
   If it differs, stop. Unzip it into a new empty folder.
4. In that folder, in Git Bash, run "bash analog_start.sh --dry". It talks to no goggles and must end with RESTORED.
5. Show me the risk notice ("bash analog_start.sh" without --accept-risk prints it and does nothing). Tell me in plain
   words what changes on the goggles, using SAFETY.md. Wait for my yes.
6. Ask me about my camera and video transmitter: they must be analog 5.8 GHz, set to NTSC, lowest power, antenna on,
   propellers OFF, still switched off. Ask which channel they use (for example R1).
7. Ask me to switch the goggles on, wait a minute until DJI's screen is up, and connect them by USB.
8. Run "bash analog_start.sh --accept-risk --channel <my channel> --minutes 5". It stops and restores by itself. The
   whole run can take about 15 minutes, so run it where it cannot be cut off by a time limit, and keep reading its
   output. Windows or Shramko Goggles Link may ask me to confirm something: tell me when.
9. When it prints "== LIVE", tell me to power the drone's camera and transmitter and to look with my RIGHT eye. Ask me
   to keep a fan on the transmitter so it does not overheat.
10. If it refuses with "dji_glasses not running", the goggles are switched off (USB power keeps only adb alive): ask me to
    press the power button, wait for the DJI screen, and start again.
11. After the run, check that the summary says RESTORED. If it says NOT FULLY RESTORED, ask me to switch the goggles off
    and on. In any case, remind me to switch them off and on before I use them with a DJI drone, and to unpower the drone.
12. Ask what I saw: picture or not, bars, bands on fast turns, black gaps, delay as it felt. Then write a short report:
    firmware, channel, camera and transmitter, summary.txt, about 10 status lines, my words. Remove serial numbers,
    user names and folder paths, and anything personal. Show me the exact text. Only after my yes, post it as a comment
    on https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/TESTER_ISSUE (if you cannot post, give me the
    text to paste).
```

If you find and fix something, I am glad to take a pull request:
[how to contribute](contribute/README.md), [tasks by level](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/28).
