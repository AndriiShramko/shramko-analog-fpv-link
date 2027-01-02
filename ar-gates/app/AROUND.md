# The mode without a scan: gates round the place where the drone stands

One command shows the whole of it on this PC, without goggles, drone, card or WSL:

```
python -X utf8 app/window.py --mode around --go
```

`--go` presses START itself. Everything in that run is an imitation but the gates (`gates/around.py`), the window and the engine; the window says so. The same without a window:

```
python -X utf8 app/fpv_ar.py start --mode around [--from 3 --to 5 --number 8 --size 1.5]
python -X utf8 app/fpv_ar.py here  --mode around          "start here" again, round the present place
python -X utf8 app/fpv_ar.py set   --mode around --number 4 --size 1.2     other numbers while it runs
python -X utf8 app/fpv_ar.py state | stop --mode around
```

Exit codes: those of `COMMANDS.md`; `set`: 2 the numbers are impossible and the old ones stay, `here`: 4 nothing runs. `bigger`, `smaller`: 10 % each press, about the middle of the track.

The same command with another source:

```
python -X utf8 app/window.py --mode around --go --recording FLIGHT.far     a recording of record/rec.py goes out at its true pace, the gates are drawn into its picture
python -X utf8 app/window.py --mode around --source live                   the goggles; shut until approved_layers has the SHA-256 of the layer
```

What a source needs besides is in `parts.json` "around" "with": all of them take `bridge/bridge.py` and the program `slam` (live SLAM and `metres/give.py`). `ar.py` puts the bridge in by what is there: `native` with the SLAM for Windows, no WSL, else `wsl`.

## A track out of the list

A folder of track files (`parts.json` "around" `tracks`; ten of the RaceGOW home races are in `gates/racegow`, two made-up ones in `gates/made_up`) is the list in the window, with "Around the start point" as its first line and the file of `tracks_first` as the second. `tracks` may name several folders, the same tracks in another size: a button each over the list, the first one is shown until another is pressed. A track that is chosen then changes to the one of that set and has to be placed again. `gates/tracks.py` reads them: `read(path)`, `parse(data, file)`, `Placed(track, ahead, side, turned, camera_m)`; its head says what a file may hold.

1. Choose a track. If you type in the free space, a track that needs more gets a warning; it can be placed all the same.
2. START finds the place, as without a track: lift the drone to your eyes, turn round once, put it down. No gate stands yet.
3. "Place the track": it stands in front of the drone, where it is at that moment. The next three openings are shown, the next one in another colour; fly through it and the next ones come.
4. Nearer, further, left, right, turn: the track moves from where it was put, the lap goes on. "Place again" puts it before the drone anew.

"Place the track" is open only while the place program holds the place; else the window says what is missing. After a new map the track is gone and waits for the button; lost and found in the same map it stands where it stood. The choice is kept in `choice.json` of the program's folder.

```
python -X utf8 app/fpv_ar.py tracks --mode around                                   the list; a file that is refused has its reason
python -X utf8 app/fpv_ar.py start  --mode around --track NAME [--ahead 1.5 --side 0 --turned 0 --room 3 4 2.5]
python -X utf8 app/fpv_ar.py place  --mode around                                   "Place the track", "Place again"
python -X utf8 app/fpv_ar.py move   --mode around --by nearer|further|left|right|turn-left|turn-right      25 cm or 15 degrees
python -X utf8 app/fpv_ar.py set    --mode around --track NAME|around                another one while it runs
python -X utf8 app/fpv_ar.py set    --mode around --set gates-0.70|official          the other size; also with start and tracks
python -X utf8 gates/tracks.py list FOLDER | place FILE                             the same reader without the program; list: exit 1 when a file cannot be placed
```

The sizes in the window are those of the whole construction, poles and pipes too (`[build] frame` of the file). "The first opening off the straight line is on the left" is said by the places of the openings: which way the pilot goes round to it is not in a place, and in two of the ten RaceGOW tracks he goes round the other side.

Exit codes: 2 this track, this place for it or this step cannot be, and all stays as it was; 4 `place` without a place, a track or a START. `drone` in `parts.json`: how high the camera is when the drone stands on the floor, and how far it looks up. Both are written there by hand and not measured.

How much error a track bears: `gates/track_error.py`.

## Which parts, `parts.json`, "around"

| Key | Now | Later |
|---|---|---|
| `source` | `imitation` (`stand_in/goggles.py`) | `recording`, a program with `--port --folder` that plays a field stream; `camera`, a camera of this PC: `camera_free.py` shows its window and runs already, `line` is its port; `live`, with `layer.reads` `tap` (the analog receiver) or `screen` (what the goggles show) |
| `bridge` | `stand-in` (Windows only) | `native`: `bridge/bridge.py --native`, the place program on Windows; `wsl`: the same bridge, Python of `wsl_python` |
| `program` | `stand-in` (`stand_in/place.py`) | `adapter`: `place_slam.py`, which runs `video/place.py` as it is |
| `settings.adapter` | `PLAY=made`, `METRES=known`: made records and known metres | |
| `settings.slam` | `SLAM=<program, lens file, words>`, each of them quoted as for a shell, for Windows or in WSL as `bridge` says, `METRES=<.../metres/give.py>` | |
| `lens` | empty: `live` is refused without it | the lens as the layer has it |
| `approved_layers` | empty: the goggles are shut | the exact SHA-256 of a layer both safety reviewers have cleared for this mode |

With `source` `live` nothing is said to adb, and the lock on the goggles is not taken, until the file of the layer has an approved SHA-256; it is looked at once more right before the layer is started. Stand-ins of the bridge, the place program, the SLAM or the metres are refused with `live`.

## The states

The table is `PHASES` in `around.py`, the choice between them `phase_of()`, the sentences `words.py`. "Press": the start is given up and "Start here" begins anew.

| State | Gates | At most | Then |
|---|---|---|---|
| place program loads; loads again after a fall | none | 90 s | all ends, with the reason |
| waiting for the picture | none | 120 s | all ends |
| move the drone slowly sideways, 3 seconds | none | 60 s | press |
| place found, metres are worked out | none | 25 s | press |
| metres not good, and why | none | 30 s | press |
| the place is being set (start here once more) | none | 25 s, usually 1.3 s | press |
| the place is there, a track is chosen and not placed | none | | "Place the track" |
| gates stand | stand | | |
| place lost, and why | none | 20 s | another sentence; found again in the same map they stand where they stood |
| the picture stopped; the PC is too slow (over 100 ms) | none | | back by itself |
| the map began anew; the place program fell over and is back | none | | press |
| not found; metres refused | none | | press |

With `metres/give.py` the person does something else, and the sentences are others (`*_lift` in `words.py`): lift the drone right up to the EYES, not the chest, turn round once on the spot, put it down on the floor. The metres are good in the hands already, but zero is where the drone is at the start, so `place_slam.py` takes a start only when the drone stands: under 0.3 m above the floor that was found, and moved less than 8 cm in 0.7 s. Until then: "put the drone on the floor". No good metres, no line in ANCHORS or a new map: no gates, and what to do.

A start as a whole is tried for 150 s. The place program is started again by itself once; the second fall without gates in between ends all.

## Between the PC and the place program

Protocol 2 of `goggles/layer/far.h`, and two kinds that the layer never sees:

- **100 ASK**, PC to place program: `{"do": "start", "id": N}`, `{"do": "press", "times": 1.1 or 1 / 1.1, "about": [x, y, z]}`;
- **101 SAYS**, back, before the answers it speaks of, at each change and twice a second: `{"map": any name of the map, "state": "begins" | "place" | "lost", "start": the id the answers are for or 0, "good": null | true | false, "why": text}`.

`middle.py` stands between the goggles' port and the bridge. It owns the course, so other numbers need no restart. It hands on an answer with a place only when `good` is true, `start` is the last id asked for, and the answer is at most 100 ms old; else the same field gets "no place" and the layer takes the gates away in 75 ms.

## Tests

`app/test/play_around.py all`: the cases in the real window on a hidden desktop, judged by where the gates stood in the imitated world; then the controls, the same with one line of the program put wrong. `--wsl`: over `bridge/bridge.py` and WSL.

`app/test/play_tracks.py all`: the same for a chosen track: choose, place, move, fly through, lose the place, refusals; `broken`: its controls. `app/test/test_tracks_engine.py` drives the engine alone, in half a second, `--red` with its faults; `gates/test_tracks.py` the reader and the lap.

The `live` cases talk to doubles (`test/false_live.py`) of adb, the analog program, USB and the scheduled tasks. They prove what the PC does and in which order, and that all is given back; not what the shell lines do inside goggles. `test/false_slam.py` stands for the SLAM there: made-up records of a drone that is lifted, turned and put down.
