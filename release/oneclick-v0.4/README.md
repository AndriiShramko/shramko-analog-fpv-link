# One-click package of v0.4.2-alpha (Windows)

A zip a beginner can run: it shows the **colour** picture of an analog 5.8 GHz FPV camera in DJI Goggles 3, using
[release/v0.4](../v0.4/README.md). Temporary mode: nothing stays in the goggles after you switch them off. **Bench only.**

**Windows only.** There are no Mac files in this package (the v0.3.1 package in [release/oneclick](../oneclick/README.md)
had a dry run for macOS; v0.4 has no dry mode).

**Close DJI Assistant 2 first.** Shramko Goggles Link closes it by force, and that once cut off a firmware update. The
launcher and the start script refuse while DJI Assistant 2 runs (processes `DJI Assistant 2`, `DJIService`,
`DJIBrowser`) and never close it. If it is updating your goggles, let the update finish; do not start this during a
firmware update.

## You need

- DJI Goggles 3 with firmware 01.00.1400 only, a USB-C cable to a port on the PC itself.
- The drone and its video transmitter ON before the start, camera set to NTSC.
- The Shramko Goggles Link installer (1.6.6 to 1.7.0) in Downloads. It is run only when its SHA-256 is in
  [`tools.json`](src/_oneclick/tools.json).

## Package layout

```
START-HERE-WINDOWS.cmd  READ-ME-FIRST.txt  SAFETY.md  DISCLAIMER.md
_oneclick/     launcher.ps1  oneclick_run.sh  collect_report.py  tools.json  PACKAGE-SHA256SUMS.txt
_app/v0.3.1/   start-up and restore code that v0.4 uses
_app/v0.4/     analog_v04.sh, the programs for the goggles, their source
```

## For a program that starts it (Shramko Goggles Link's button)

`_oneclick\launcher.ps1` accepts `-AcceptRisk -NoPause -ToolsDir -RunsDir -GogglesLinkSetup -StopOnly`, and also
`-Channel R1` and `-Minutes N`. With `-NoPause` it never asks anything (without `-AcceptRisk` it stops). Without
`-Channel` it searches for the transmitter; without `-Minutes` a run lasts 3600 s.

| File | Meaning |
|---|---|
| `<RunsDir>/last_run.state` | `started <run folder>` while a run is on, then `finished <code> <run folder>` |
| `<run folder>/.child.pid` | stop the run with `kill -TERM <pid>` in Git Bash |
| `<run folder>/summary.txt` | `RESTORED` or `NOT FULLY RESTORED` |
| `<run folder>/RESULT.txt` | the ending in plain words |
| `<RunsDir>/analog-report-*.zip` | the logs, with personal details masked |

A start that is refused before anything is touched leaves a `REFUSED:` line in `summary.txt` and no `RESTORED` line.
Exit codes of the run: 0 after `RESTORED`, 2 no video, 3 refused, 5 the restore failed.

## Build and test

```bash
python -X utf8 -I release/oneclick-v0.4/build_zip.py <output folder>   # from the files committed at HEAD
bash release/oneclick-v0.4/test.sh                                     # no goggles: a stub adb
```

The test runs the start script, the supervisor and the launcher against [`test/stub_adb.sh`](test/stub_adb.sh), which
answers like the goggles' run logs. It does not show that the channel search or the picture work on real goggles.
