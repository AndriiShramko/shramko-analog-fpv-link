# A first look, the checks, and what a good result looks like

## A gate in nine pictures

`bash tools/first_look.sh` in Linux or WSL2, not as an administrator. It needs `git python3 gcc libc6-dev` (Ubuntu: `sudo apt-get install -y git python3 gcc libc6-dev`, your person types the password themself). It fetches WhoopGates at one fixed commit, builds the layer with a PC display in place of the goggles' one, flies ten seconds through a drawn box and writes `data/first-look/field-*.png`. Good: `9 pictures`, `NUMBER first_look_without_gates_percent` under 5; it said 0.5 on 30 December 2026, after 43 seconds. Open two or three of the pictures and show them. The answers come from a stand-in that knows the place, so this proves the drawing, not the finding of the camera.

The fetch ends with "Decryption has failed" or "early EOF"? That is the network inside WSL (`work.failed.downloads_inside_wsl`): clone WhoopGates on Windows, check out that commit, and name the folder in `folders.env` as `FPVAR_WHOOPGATES`.

## Checks on any PC

Tried on 29 December 2026 in a fresh clone on Windows 10 with Python 3.11.9, NumPy 2.1.3, SciPy 1.16.3, OpenCV 4.10.0. Other versions may do as well; when one does not, that is worth an issue. All commands from the folder `ar-gates/` of the clone.

These need Python alone:

| Command | Good |
|---|---|
| `python -X utf8 tools/leak_check_test.py` | last line `NUMBER leak_check_bad 0`, exit code 0 |
| `python -X utf8 tools/licence_note_test.py` | `NUMBER licence_note_bad 0 of 34 files` (the count grows) |
| `python -X utf8 tools/open_check_test.py` | `NUMBER open_check_bad 0` |
| `python -X utf8 tools/pins_test.py` | `NUMBER pins_bad 0` |

Since 1 January 2027, with Python 3.11 or newer: `python -X utf8 test_ar_mcp.py` (the control door; `NUMBER ar_mcp_bad 0`, 10 seconds), `python -X utf8 gates/test_tracks.py` (`NUMBER tracks_bad 0`), `python -X utf8 gates/test_around.py` (`around.py: checks passed`). Since 2 January also `home/test_serve.py`, `tools/test_get.py`, `tools/test_work.py`, `gates/test_room_course.py`, `tracker/test_line.py`, each ends with a line `NUMBER ..._bad 0`, and `node --test live3d/web/flight.test.mjs live3d/web/measure.test.mjs`. On GitHub they run for each pull request on an empty Windows (`.github/workflows/ar-gates-pc.yml`).

These need NumPy, SciPy, OpenCV and psutil as well. With your person's yes, in an environment of its own: `python -m venv .venv`, then its `pip install numpy==2.1.3 scipy==1.16.3 opencv-python==4.10.0.84 psutil==7.0.0`.

| Command | Good |
|---|---|
| `python -X utf8 tracker/test_score.py` | `score.py: 5 checks passed` |
| `python -X utf8 tracker/test_small.py` | exit code 0; it says that the layer's own code was not compared, which needs a build |
| `python -X utf8 tracker/test_sure.py` | `all pass` |
| `python -X utf8 noise/test_tally.py` | `TALLY-OK` |
| `python -X utf8 rooms/test_filled.py` | `14 of 14` |

A quiet PC needs up to 20 seconds for each, a busy one some minutes. `python -X utf8 tracker/test_pull.py` and `python -X utf8 stand/test_find.py` need nothing else either but take longer: allow each some minutes.

**Is the check itself any good?** Some have a switch that takes a rule away, and then they have to end red: `python -X utf8 tracker/test_sure.py --off begin` says `RED: 8` and ends with 1. Do the same with a check that you write: on the old code it has to fail.

## With WSL and a compiler

The layer and its tests build in Linux or WSL with `bash goggles/layer/build.sh host`. It needs WhoopGates v0.2.4, commit d9fd41c: the first look has fetched it, or `folders.env` names it. A line "is not WhoopGates v0.2.4" is right when it is another version.

## The list

`checks/list.jsonl` holds each check: `name`, `proves` (what it is for), `run` (the command), `number` (which number to read), `max` (its limit), `about` (which files it covers), `where` (PC or device). `python -X utf8 checks/run.py --only NAME` runs one, `--for FILE` those that cover a file, `--holes` lists what has no check yet. Many rows start `wsl -d fpv-ar` or want a stored flight: they are red in a fresh clone for that reason alone. **Read a row before you run it:** `run` is a command for your PC.

## Reading a red row

1. Is it red in a fresh clone too? Then it is not your change.
2. Does it end with a Python error about a missing file? It wants data that is not in the repository. No verdict about the code.
3. Is it a time? Repeat it alone on a quiet PC (`work.failed.times_on_a_busy_pc`).
4. Else believe it. Do not raise the limit.
