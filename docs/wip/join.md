# wip: one program out of five lanes

Branch `ar-gates-next`. What was asked: `out/onebutton/CONTRACT.md`, `HANDOVER.md`, `texts-in-code.md`, `grow-button.md` (on the PC of the lead, not in the repository).

- [x] merged once: ar-native c1ac538, ar-package 2193814, ar-walk 053e96d
- [x] an open window of Goggles Link is asked for the goggles: `ar.py` `ask_goggles_link()`, `Goggles.have()`; test `test_ar_link.py`
- [x] a second start brings the first window to the front and ends with 0: `live3d/open_page.py` `front()`
- [x] the new wording; `docs/for-developers.md` without WSL for Replay
- [x] the two places in `home/serve.py` for the growing room: lane walk had done both
- [x] merged again: ar-native 5b25eea, ar-package 2193814 (its last), ar-walk efe49d1
- [x] the checks of the PC part, all green; the bridge without WSL 53 of 53 on the code before 5b25eea
- [ ] `bridge/test_bridge.py` (the way through WSL): the first case stops at "No module named numpy" in the distro of this PC; and both ways once more on 5b25eea. They want `BRIDGE_ROOT` with `line_small.npy` and `line_fields.npy`
- [ ] not run, they want photos, a card or Linux: `tracker/test_carry.py`, `tracker/test_tell.py`, `goggles/reader/test_reader.py`
- [ ] the door of Goggles Link with the real window and real goggles

## What to know
- The order of a flight: `fly.lock` -> the question to Goggles Link -> `ours.json` -> the first word to the goggles. Goggles Link reads both names and places: keep them. `{"flight": true}` alone in `ours.json` means: nothing of ours is on the goggles yet
- `FPVAR_DOOR=no` (or a folder) in every test that may come to `Goggles.begin()`: without it the test asks the real window of the person at this PC
- With the goggles lent the receiver gets `--no-service-mode`: it can start no second Goggles Link, so its exit 3 cannot come
- The page of `ar.py open` said "not connected" as long as adb saw nothing, and let nobody start: after a power-on that is always so. Now it looks into Windows' own list (`goggles.on_cable()`), `closed` = on the cable, the flight opens them

## Cost notes
- The most turns: reading the two sides of the goggles' door. A list of every place that touches the goggles first would have been cheaper
