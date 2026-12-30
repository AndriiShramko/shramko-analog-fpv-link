# Map of the code

29 December 2026. Names of folders from `ar-gates/`. Each source file says in its first lines what it is for and how it is called.

| Folder | What is in it | Language |
|---|---|---|
| `goggles/layer/` | the layer: the program on the goggles, and its tests in `test/` | C, shell, Python |
| `goggles/bench/` | how long a round of drawing takes on the goggles, without showing anything | C |
| `goggles/c2d/` | a small program that measures the 2D engine of the goggles. Never run on them | C, Python |
| `tracker/` | the place program and everything that judges it. `tracker/ghostline/` is another project's code with our changes marked `AR:` | Python |
| `bridge/` | from the port on Windows into WSL, start and end of the place program | Python |
| `chain/` | the whole chain on one PC: drawn room, analog signal, real receiver, judge, film | C, Python |
| `sim/` | flights with a known place at each moment, made-up analog faults | Python |
| `noise/`, `rooms/` | how the place program bears bad pictures and other rooms | Python |
| `stand/` | a real camera before a monitor that shows a scan: made, rehearsed, no visit yet | Python |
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
- The lens: `sim/flight.py`, `chain/fly.c` (fixed there) and the lens file that the layer is given.
- Which half of the picture a field is: taken from the receiver (`lower`), never from the number of the field.
- A limit in `far.h` that is also in a check: `checks/list.jsonl`, with the reason.
- A new source file: the licence note in its first lines, `python -X utf8 tools/licence_note.py --write`.
