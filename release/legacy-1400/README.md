# legacy-1400: the menu-cli/1 entry for the 01.00.1400 colour one-click

`analog_cli.py` lets a program (Shramko Goggles Link) drive the colour one-click session on DJI Goggles 3 with
firmware 01.00.1400: `status`, `try --accept-risk`, `end --accept-risk`, each with `--json` (contract menu-cli/1,
see `docs/goggles-link-contract.md`). It does not copy the one-click: it starts `analog_v04.sh` of the published
v0.4 package (`release/v0.4/`, unchanged) the same way the one-click supervisor does.

**Not ready for Goggles Link yet.** Before 01.00.1400 goggles get a Start button in Goggles Link, this entry still
needs a run of `status` / `try` / `end` through the Goggles Link panel on 01.00.1400 goggles, and a channel entry
(`python`, `menu-cli/1`) with a new zip and re-signing.

- Where the v0.4 package is: next to `analog_cli.py` when a zip is built with both in one folder, otherwise
  `../v0.4/` (the repository layout). This folder sits beside `release/v0.6.0/`, not inside it: the v0.6.0 builder
  and CLI refuse any file their own `SHA256SUMS.txt` does not list.
- `--no-service-mode`: Goggles Link turns service mode on itself and always passes this. Then:
  - when adb sees no device, `try` answers `needs_service_mode` (exit 3) at once;
  - the published v0.4 session starts a Goggles Link installer for its SELinux step whenever SELinux is not
    permissive yet. So `try` reads SELinux first (read-only) and, when it is not permissive, refuses with code
    `refused` (exit 3) before anything is changed;
  - the session it starts gets no `ANALOG_GGL_SETUP` and an empty `USERPROFILE` folder of the run, so it cannot find
    an installer and never looks in your Downloads; if it ever needed Goggles Link it refuses instead.
- `end` stops the session by the Git Bash pid in the run folder's `.child.pid`; the run folder path (from `--out`)
  is never pasted into a shell command line.
- Needs Git Bash on the PC (`analog_v04.sh` is a bash script); without it `try` is refused (exit 3).
- `SHA256SUMS.txt` here lists this folder's files; the entry refuses (`tampered`) when they or the v0.4 package's
  `SHA256SUMS.txt` files differ, or when code that no list names lies in either folder.

Host tests: `python -X utf8 -m pytest -q release/tests/test_analog_cli_v04.py`.
