# One-click package (Windows and macOS)

A zip for people who do not program: unzip, double-click one file, follow the plain-words screen. Inside is the
**unchanged** [v0.3.1-alpha](../v0.3.1/README.md) (`_app/` is `release/v0.3.1` byte for byte; the build checks this).
The launcher only takes care of what a non-programmer cannot: the helper programs, the risk consent, the order of
steps, the restore at the end, and a report zip they can attach to [issue #57](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/57).

Bench use only, like v0.3.1. Read [SAFETY.md](../../SAFETY.md) and [DISCLAIMER.md](../../DISCLAIMER.md) first.

## What the user sees

| | Windows | macOS |
|---|---|---|
| Start | double-click `START-HERE-WINDOWS.cmd` | double-click `START-HERE-MAC.command` |
| Without goggles | `START-HERE-WINDOWS.cmd -Dry` | the default (see below) |
| Stop | press Enter in the status window (or Ctrl-C) | same |
| Restore by hand | `START-HERE-WINDOWS.cmd -StopOnly` | `bash _app/analog_stop.sh` (only after an `ANALOG_MAC_LIVE=1` run) |

The Windows launcher (`_oneclick/launcher.ps1`, plain readable PowerShell, ASCII only) does, in order:

1. Shows the risk notice; the user types `YES` (or passes `-AcceptRisk`). `R` opens SAFETY.md and DISCLAIMER.md.
2. Finds or downloads the helper programs **once**, each with a pinned SHA-256 from [`_oneclick/tools.json`](src/_oneclick/tools.json),
   from the official source only: Android platform-tools from `dl.google.com`, embeddable Python from `python.org`,
   Git for Windows (PortableGit) from its GitHub release. A mismatch deletes the file and stops. Nothing needs
   administrator rights. They go to `%LOCALAPPDATA%\ShramkoAnalogFPV\tools` (or `ANALOG_HOME`).
3. Asks for the Shramko Goggles Link installer (the start script uses its quiet `--cli --scan-report` mode to turn on
   service mode). It looks in Downloads and opens the download page if it is missing. The installer is never
   installed.
4. Checks that DJI goggles are on USB, prints the checklist ("goggles on and connected", "drone off for now", "right
   eyepiece", "press Enter to stop"), starts `analog_start.sh` in a second window under a supervisor.
5. After it ends: plain-words result, `RESTORED` check, a safety net (if the run did not end cleanly the supervisor
   runs `analog_stop.sh` itself; if the window was closed hard, the next launch offers the restore), and a masked
   report zip.

The supervisor (`_oneclick/oneclick_run.sh`) runs the start script in the foreground so that Ctrl-C and the Enter
key reach it, keeps `adb` away from the keyboard (stdin of the start script is `/dev/null`), and refuses a live start
without the consent flag.

## Not signed, and how to say so honestly

The Windows package can be started two ways: `START-HERE-WINDOWS.cmd` (a readable script), or the single
`Shramko-Analog-FPV-Link-oneclick-v0.3.1-alpha.exe` ([issue #98](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/98)) -
the same `launcher.ps1` inside one double-clickable file. The .exe is built from this repo's source only
(`build_oneclick_exe.py`, PyInstaller onefile): it unpacks the same readable scripts (`_oneclick/`, `_app/`) into a
temp folder at run time and starts nothing beyond what `launcher.ps1` already does. The .cmd stays readable end to
end for anyone who wants to check before running.
Windows SmartScreen may still say "Windows protected your PC" for the .exe (and can for a downloaded .cmd too):
"More info" > "Run anyway". Neither file is Authenticode-signed. If a signed `.exe` is wanted later, the free path is
[SignPath Foundation](https://signpath.org/) for open-source projects; macOS needs an Apple Developer ID (99 USD a
year), which this project has not bought. Until then `READ-ME-FIRST.txt` explains the warnings in plain words.

## macOS: what is and is not possible

`START-HERE-MAC.command` clears the quarantine flag, downloads the macOS adb (pinned SHA-256), checks `python3`, puts
two small shims on `PATH` (`sha256sum` → `shasum -a 256`, `timeout` → perl) and then does a **dry run**.

A **live** start on a Mac is not possible with the unchanged v0.3.1 logic: it turns on service mode and reads the
firmware through the Windows installer of Goggles Link (`--scan-report`), and the macOS port has no such step. It is
only offered with `ANALOG_MAC_LIVE=1` for goggles that are already in service mode with SELinux permissive. This is
stated in the package. **Nobody has run the Mac files on a Mac.** The dry run is the first thing a Mac owner can test
(see [issue #29](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/29)).

## Build and test

```bash
python -X utf8 -I release/oneclick/build_oneclick_zip.py <out-folder>      # reproducible: same bytes every time
bash release/oneclick/test_oneclick.sh                                      # no goggles, no adb
TEST_DL=<folder> bash release/oneclick/test_launcher_windows.sh             # Windows launcher, no goggles
python -X utf8 -I release/oneclick/build_oneclick_exe.py <out-folder>       # the .exe (Windows, needs PyInstaller)
bash release/oneclick/test_oneclick_exe_windows.sh                          # the .exe: no goggles, no network
```

`TEST_PUBLISHED_ZIP=<analog-v0.3.1-alpha.zip>` makes the first test also compare `_app/` with the published release
zip. `TEST_DL` is a folder with `platform-tools_r37.0.3-win.zip` and `python-3.12.10-embed-amd64.zip`; the tests serve
them from `127.0.0.1` and never reach the internet.

None of the tests ever starts a live run or calls a real `adb` (the launcher has two test hooks,
`ANALOG_TEST_NO_RUN=1` and `ANALOG_TEST_USB=none|present`, and the refusal tests run with an empty `PATH`).

**Verified without goggles:** the build is reproducible; `_app/` equals `release/v0.3.1` and the published zip;
a real `analog_start.sh --dry` through the supervisor ends `RESTORED` with a report; consent guard; refusals (no adb,
no installer); Enter stops and restores (stub start script); the safety net; report masking (user name, serials,
MAC addresses); the Windows launcher: damaged cache, wrong checksum, no network, good download, unpack, dry run,
"no installer", "no goggles on USB", "everything ready", answers other than `YES`; PortableGit download and unpack.

**Hardware check, 12 December 2026 (my Goggles 3, firmware 01.00.1400, no drone, Windows, launcher from the built zip,
all three helper programs downloaded and checked on that run):** service mode came up by itself, the SELinux step ran,
the radio came up good on the second bring-up (arm BAD 52.1 %, then GOOD 92.8 %), the scan covered 68 channels and found
no video (the drone was off, as planned), and the restore ended `RESTORED` (digital words back, plane 4 off,
`dji_glasses` the same, no new crash dumps). The report zip was made. The same run showed that the main window only said
"exit code 2"; it now repeats the plain-words result.

**Not verified:** a double-click from Explorer with SmartScreen; a run with the drone through the launcher (v0.3.1 itself
was checked with the drone); Goggles Link newer than 1.6.6 (the launcher prefers 1.6.6 and says so when it uses
another); anything on a Mac.

## Files

```
START-HERE-WINDOWS.cmd   START-HERE-MAC.command   READ-ME-FIRST.txt   SAFETY.md   DISCLAIMER.md
_oneclick/   launcher.ps1  mac_launcher.sh  oneclick_run.sh  collect_report.py  tools.json  shims/
_app/        release/v0.3.1 unchanged
```

## Release

The zip and its `.sha256` (and the .exe with its `.sha256`, once it is published) are attached to the release. The
release notes say what is not verified (the list above).

After the zip is uploaded, sign it: `python release/sign_manifest.py --zip <zip> --tag <tag> --min-ggl-version
<version> --key <path to the Ed25519 private key seed, kept outside this repo>`. Upload the two files it writes,
`analog-manifest.json` and `analog-manifest.json.sig`, as release assets alongside the zip. Shramko Goggles Link's
in-app Analog receiver button fetches `releases/latest/download/analog-manifest.json` (and its `.sig`) to find and
verify the current release without a program rebuild; a release with no manifest is invisible to that button, so a
release meant to replace the pinned fallback inside Goggles Link needs this step.
