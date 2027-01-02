# The bridge: from the goggles' port on Windows to the place program in WSL

`bridge/bridge.py`, on Windows. It starts and ends the place program and carries the bytes. It uses no `adb`: who calls it does `adb forward tcp:42431 tcp:42431` himself, before or after `start`.

`python -X utf8 bridge/bridge.py ...` prints one line, `BRIDGE <phase> ...`, and returns.

| Command | What it does | Returns |
|---|---|---|
| `start [--room FOLDER] [--course FILE] [--port 42431] [--gone 20] [--first 600] [--within 180] [--keep] [NAME=value ...]` | starts the relay and the place program together, waits until the place program is warm | 0 ready; 1 the place program died, the line has its last words; 2 a file or argument is wrong, nothing started; 3 one runs already; 4 not warm within `--within` seconds |
| `state` | the line as it is now | 0 runs; 7 none runs |
| `stop` | ends both | 0 ended, or none ran; 5 ended by force; 6 something is left, the line has its pid |

- `--room`: a folder in WSL or on Windows with `map.npz`, `cam.json`, `room.ply`, `course.txt` and `osd.png`. `--course`: other gates than the room's.
- `--gone`: the layer has gone or been silent for so many seconds: both end. `--first`: nobody came at all for so long: the same.
- `--keep`: number and time of each field and answer are kept, for tests. `NAME=value`: settings of `rt_track.py`.
- Phases: `starting`, `waits` (ready, no layer), `live` (fields come), `ended` (with `code=` and `why=`).

## How it works

`bridge.py` connects to `127.0.0.1:PORT` and hands the bytes to `inner.py` in WSL over the input and output of one `wsl.exe`. `inner.py` runs in a network of its own, listens there on `127.0.0.1` and starts `rt_track.py`. **Nothing listens on Windows, and no network setting is changed.** When one end dies the other sees it at once; one that hangs is given up after 10 s. A lock on a file says whether one runs.

**On Linux, without WSL,** the same `bridge.py` starts `inner.py` directly, as the person who calls it. There is no network of its own then, that would need root: `inner.py` listens on a free port of `127.0.0.1`, which `bridge.py` picks for it. The programs and the runs lie in `data/linux` in place of `/root` (`tools/inside.py`).

## Good to know

- `adb forward` takes every caller, also when no layer is there, and hangs up again. So an open line does not mean that a layer is there.
- When the analog receiver is started again it counts its fields anew; gates come back after 0.7 s (one try).
- On a PC that others use to 95 % a start can take over a minute without any fault. Warm it up before the goggles are on.

Tests, no goggles and no card: `python -X utf8 bridge/test_bridge.py` on Windows, `python -X utf8 bridge/test_linux.py` on Linux, where nothing has to be built for it. What the way costs in time: [how-it-was-measured.md](how-it-was-measured.md), section 3.
