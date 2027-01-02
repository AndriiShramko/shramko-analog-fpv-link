# Map of the code

1 January 2027. Names of folders from `ar-gates/`. Each source file says in its first lines what it is for and how it is called.

| Folder | What is in it | Language |
|---|---|---|
| `ar.py`, `ar.json` | the one command for the PC: `setup`, `fly`, `here`, `stop`, `state`, `tracks`. It calls the programs below. `cleared` in `ar.json` says which builds may go to goggles: only the maintainers add to it | Python |
| `ar_mcp.py` | the same commands for an AI agent, `test_ar_mcp.py` talks to it | Python |
| `home/` | the window of `ar.py open`: `serve.py` answers on 127.0.0.1 only, `home.js` and `words.js` (Russian, English) are the page; `test_serve.py` | Python, JS |
| `live3d/web/` | the room in 3D: the editor is `live3d/web/gates.js`, the size by two points `live3d/web/measure.js`, the page of a flight `live3d/web/flight.js`; `serve.py` its doors `/gates`, `/size`, `/work`, `/tracks` | JS, Python |
| `gates/room_course.py` | the gates of a room: read, put, take a track, keep as a track; `gates/tracks.py` the ready tracks | Python |
| `tools/work.py`, `tools/get.py` | the map that is made in the background: state, pause, go on, stop; what comes out of our release, by its SHA-256 | Python |
| `live3d/` | the 3D page beside the flight, `ar.py fly --view`: the gates and a drone at the places of the real one. `feed/feed.py` takes a copy of each place from `bridge/bridge.py`, `web/serve.py` hands out the page, to this PC only | Python, JavaScript |
| `app/` | the flight without a map: `engine.py`, `around.py`; `app/goggles.py` holds every word that is said to goggles; `window.py` a window | Python |
| `slam/` | live SLAM on stella_vslam (`live_stella.cc`), the map of a pass (`walk_map.py`, `build_map.py`), what builds it in WSL (`setup_wsl.sh`) | C++, Python, shell |
| `scan/`, `video/`, `metres/` | `my_room.py` from a recording to a room with gates; `scan/place.cc` the place in such a map, on the processor; true size | C++, Python |
| `gates/` | `tracks.py` reads a track file, `around.py` gates round the start | Python |
| `record/` | records the small pictures of the goggles (`take.py`), plays a recording as if it were the goggles (`play.py`) | Python |
| `screen/` | a film of what the goggles would show | Python |
| `goggles/reader/` | the small program that only reads the pictures, for a recording | C |
| `goggles/layer/` | the layer: the program on the goggles, and its tests in `test/` | C, shell, Python |
| `goggles/bench/` | how long a round of drawing takes on the goggles, without showing anything | C |
| `goggles/c2d/` | a small program that measures the 2D engine of the goggles; its first run there is open | C, Python |
| `tracker/` | the place program and everything that judges it. `tracker/ghostline/` is another project's code with our changes marked `AR:` | Python |
| `bridge/` | from the port on Windows into WSL, start and end of the place program | Python |
| `chain/` | the whole chain on one PC: drawn room, analog signal, real receiver, judge, film | C, Python |
| `sim/` | flights with a known place at each moment, made-up analog faults | Python |
| `noise/`, `rooms/` | how the place program bears bad pictures and other rooms | Python |
| `stand/` | a real camera before a monitor that shows a scan, a test without a flight; what its first pictures taught: `STATUS.md` | Python |
| `rich/` | more than gates: other things in the room, first drafts | Python |
| `checks/` | the list of all checks with their limits, and what runs them | JSON lines, Python |
| `tools/` | licence notes, search for private things, pinned downloads, the check of this base | Python |
| `base/` | this knowledge: rules, answers, the skill | YAML, Markdown |

## The layer, file by file

| File | Its one job |
|---|---|
| `far.h` | all limits, all structures, the messages. Begin here |
| `layer.c` | which answer counts, how old it may be, when gates fade. Opens nothing, knows no clock, so each rule can be tested |
| `picture.c` | the small picture, following points, finding the flight text |
| `pose.c` | the camera's place from points |
| `goggles/layer/gates.c`, `tube.c` | the gate as lines, the packed picture |
| `plane.c`, `show_goggles.c` | the screen of the goggles; `show_image.c` is the same for a PC |
| `guard.c` | the watcher, DJI's AR service, memory that is held |
| `tap.c`, `flight.c` | pictures from the live receiver, or from a stored flight |
| `link.c`, `wire.c` | the line to the PC, and distrust of what comes in |
| `main.c` | options, order of the start, exit codes (all of them in its head) |

## The place program

`tracker/ghostline/rt_track.py` (finds and follows), `rt_map.py` (map from the scan), `rt_render.py` (draws the scan from any place), `tracker/small.py` (the small pictures), `tracker/sure.py` (may a gate stand on this answer?), `tracker/tell.py` and `far_line.py` (what goes to the goggles), `tracker/carry.py` and `score.py` (judge finished runs).

## Where one change needs two places

- A message: `goggles/layer/far.h`, `wire.c` and `tracker/tell.py`, `far_line.py`. The number of the protocol grows.
- The shrinking of the picture: `goggles/layer/picture.c` and `tracker/small.py`. `tracker/test_small.py` compares them when it is given the layer's folder.
- The pictures that the analog program hands over: `goggles/layer/tap.h` is the same file as `addon/src/far_tap.h` at the root of the repository. Only both together, after a word with the maintainer; `python -X utf8 tools/tap_same.py` compares them.
- The gates of a room have one file, `course.txt`. Write it with `gates/room_course.py` (whole and at once), for a running flight reads it twice a second and sends it to the goggles.
- A new command: `ar.py`, `ar_mcp.py` with what it may be given, `test_ar_mcp.py` with its refusals.
- The lens: `sim/flight.py`, `chain/fly.c` (fixed there) and the lens file that the layer is given.
- Which half of the picture a field is: taken from the receiver (`lower`), never from the number of the field.
- A limit in `far.h` that is also in a check: `checks/list.jsonl`, with the reason.
- A new source file: the licence note in its first lines, `python -X utf8 tools/licence_note.py --write`.
