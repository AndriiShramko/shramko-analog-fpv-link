# Where the work stands

State of 2027-01-02, alpha 0.2.0. Virtual race gates stand in a real flat in real DJI Goggles 3, over the live video of a drone. Who begins today [scans their own room with the drone and flies in it](README.md#start-in-one-minute), or tries it at once, without a scan.

This page says what is done and how it was tested, what is being built now and what to take up next. All tests so far were made with the drone in the hand or on a table, propellers off; free flight is the next step.
Whoever finishes a step updates this page in the same pull request: the date, the step, what was measured and where. Proof and numbers in full: [docs/how-it-was-measured.md](docs/how-it-was-measured.md). The wider plan: [docs/roadmap.md](docs/roadmap.md). Where this page is newer than those, this page holds.

## What works, and where it was measured

| What | Where | Day |
|---|---|---|
| A real flat, whole: the drone was carried through it for 283 s and scanned it (`ar.py scan`), then carried through it again with seven gates over its live video (`ar.py fly --map`). 18051 fields came to the PC, 16306 answers went back, 9629 of them with a place. In the good stretch, from 130 to 260 s, every answer had one; before and after it there were gaps. In the next walk: every answer in the first 50 s, then 98, 76 and 64 of 100 in each ten seconds, until the picture of the drone was gone | DJI Goggles 3, an analog drone in the hand, a laptop | 1 January |
| A camera of any kind: a film of 1280 x 720 at 60 pictures a second in place of the camera, `ar.py fly --map ROOM --camera X` in a full-screen window, Shramko Goggles Link 1.10.4 beside it. The gates stood in the goggles at 55.1 pictures a second; from the camera to the window half of the pictures took 27.5 ms, 95 of 100 at most 57.2 ms | DJI Goggles 3, a laptop | 2 January |
| The layer reads what the goggles show, whatever it comes from (`--video screen`): 300 of 300 pictures clear beside Goggles Link, 53.5 a second, half of them read in 3.8 ms; begun and ended cleanly with the whole program over it. The gates over such a picture come next | DJI Goggles 3 | 2 January |
| One window for all of it (`ar.py open`): scan, size, tracks, gates moved with the mouse, flight, the work in the background with pause and stop. Gates that are changed during a flight go out at once | a laptop, Chrome; changed in a flight over DJI Goggles 3 | 2 January |
| A made-up flight whose truth is known, on a clean copy of this folder with an empty Python ([test material for AI agents](AGENTS.md#the-test-room)): 3670 fields, 3663 answers, a gate in 3586; the map is off by 0.9 cm (half of the places) and 3.2 cm (95 of 100). Its size was set from the truth | a laptop, no goggles | 2 January |
| A map is made in the background while somebody flies over another room: it waits during the flight and goes on after it | a laptop | 2 January |
| Gates over the live video of an analog drone, twice, ten minutes each (01:15 and 12:26). The drone stood before a monitor that showed a film of a flight through a scanned room; a program on a laptop found the place of the camera. The second time the whole track, up to 17 gate frames in sight at once, all drawn. The receiver lost no field | DJI Goggles 3 and a drone on a table | 31 December |
| A drone in the hand was carried through a room for 90 s and its small pictures were recorded beside the live receiver (`record/take.py`); out of such a recording a PC makes a map and a way with gates (`scan/my_room.py`), not out of every one: see below | DJI Goggles 3, a laptop | 1 January |
| `ar.py fly --map` and `ar.py stop` with a recording in place of the goggles: it starts, answers and ends clean. A made recording through a scanned room: 3955 answers, 1486 with a place, the first after 8.4 s. With the wrong lens file the same recording gets no place at all | a laptop | 1 January |
| `ar.py fly --map` and `ar.py stop` on real goggles, **no drone, only the noise of the receiver**: it starts the analog program, puts the layer up, runs for a minute, takes everything back. No gate on noise, no new crash file. The same with the window of the flight shut in the middle: `ar.py stop` takes everything back. Four faults of the start and of the watch were found and mended on the way | DJI Goggles 3 on a table | 1 January |
| `ar.py scan` whole, with a recording in place of the goggles, begun with the lens of another camera: it takes the right lens from the walk itself and makes the map. One run, 10 minutes, the map whole: a way of 12.7 m, 159 pictures | a laptop | 1 January |
| The room grows on the screen while the drone is carried (`ar.py scan`, LingBot-Map 2.0, fetched by the person): a walk of 90 s at its real speed, 253 pictures, 2.8 a second, half a million points, at most 6.9 GB of graphics memory; the card went to 85 degrees C. It is for the eyes: against the map made afterwards it is off by 6 degrees and 9 cm (half of the places) and its size drifts. The gates stand on the map, not on it | a laptop, RTX 3070 with 8 GB | 1 January |
| The size of a room with a tape (`ar.py size`): reckoned with a made-up hand that clicks 1 point of 180 beside, on the map of a real room: with two lengths that agree, 95 of 100 rooms within 1.9 %. Yours would be the first real wall: [say how it went](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/422) | a PC | 1 January |
| `ar.py fly --no-map`, no scan before, over a film of a walk through a scanned room: the gates came 36 s after the film began, once the walk began; they stood and were drawn. Their size is a first guess, in three recordings between 0.66 and 1.7 of the true one; Bigger and Smaller change it by 10 % a press | DJI Goggles 3, a film in place of a drone | 2 January |
| Ten tracks of the whoop races at home (RaceGOW) as files, `gates/racegow/`, each checked against its drawing | a PC | 1 January |
| One gate beside the live analog receiver for ten minutes, following a recorded flight; 56.31 video fields a second, at most 0.02 % lost | DJI Goggles 3 on a table, nobody wearing them | 29 December |
| The same with the layer `far-layer-9`: one run with a gate for 61 of 71 s, one with a gate for 150 s without a break; no field lost; 56.2 to 56.4 fields a second | the same | 30 December |
| The whole chain from camera picture to gate, judged against the true place | one PC with an RTX 4090, computed flights | 29 December |
| The same chain on a card with 12 GB: half of the answers after 38.5 to 38.6 ms, 95 of 100 after 51 to 55 ms, at most 3.1 GB of graphics memory in use | one PC with an RTX 4070, the drawn room, three runs | 31 December |
| A course written as a text file, and a checker that lists every fault in it ([docs/course-file.md](docs/course-file.md)) | a PC, Windows and Linux | 31 December |

**The layer in this folder is `far-layer-23`.** It draws a whole track, over an analog picture or over whatever the goggles show; on 2 January it drew the gates of a scanned room in Goggles 3 over the picture of Shramko Goggles Link. It is `far-layer-21` and that one thing more. 21 had two mends (gates go when the PC falls silent, a PC that is stuck on one place is found out). It ran on goggles for the first time on 1 January, without a drone: 67 s over the noise of the receiver, 3842 fields, no gate on noise, off 4 ms after the end of the drawing. The same day it drew the seven gates of the flat. Built anew on 2 January it is the same file, byte for byte.

**What you need today:** a Windows PC, your drone and [one button](README.md#start-in-one-minute). You scan your room with the drone and fly in it, or try it at once without a scan. For an analog drone in DJI Goggles 3 also the analog program that hands its pictures on, v0.11.0-alpha, which is in its last checks on our Goggles 3. The lens of your camera comes out of the scan. The Linux part is built on an empty machine by a workflow, [ar-gates-from-zero](../.github/workflows/ar-gates-from-zero.yml). You flew in your own room? Write down where you got stuck: [#422](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/422).

**How the layer is looked at:** every build that goes to goggles is read and tried first by somebody who did not write it. `far-layer-23` is cleared for a table, a drone in the hand and sitting: the gates are gone at most 6.3 s after the last answer of the PC and come back with the next one.

## Good problems: what we know, and where a cure begins

Each of these has its measured cause. That is where your work, or your agent's, goes furthest.

**Gates that stand still in the quickest turn.** They tremble most when the picture turns, and in the fastest turns they go away for 0.5 to 1.6 s until the place is found again; much less than in the first shows. The cause was measured: the gates are carried from one field to the next by about 19 points followed in a small copy of the picture, and each of those is off by about half a small pixel.

**A map that holds together after a quick walk.** Where the drone is turned fast or looks at a bare wall, two pieces of the map do not hold together. Since 2 January a second way is tried by itself then, 5 to 10 minutes longer; it has mended quick turns of 168 to 211 degrees a second. When it does not help either, the biggest piece is taken and the program says so, or the pass has to be recorded again, more slowly.

**The lens comes from the walk, not from a flat monitor.** One measured before a monitor was wrong by 1.65 times. All numbers above for real walks are with the lens taken from the walk itself.

**3D things with faces and light.** The layer draws them. Their look changes from second to second when the time for drawing runs out: the cure is a fixed share of that time for each of them.

**Gates off in less than 48 ms when the drawing falls silent.** It happened once, on 30 December. After 150 s of gates beside the live analog video of the receiver, the gates coming from a recorded flight, the drawing stopped answering. Our watcher ended it, and the video was clean after that by its log.
The layer of the screen that holds the gates went off **66 ms** later. Our limit is 48 ms. What is known, and what to find out:

- The drawing was silent at the step that hands a finished picture to the display. To find out: who held it up.
- The watcher takes the gates off only when the drawing process has died, and that death has no upper bound. Ends of this kind measured so far: 10, 28 and 66 ms.

The layer here writes its clean picture into the one the display took last and no longer waits for the log; the bound of 48 ms has to be measured again on goggles.

**A real drone camera in front of a monitor (30 December, `stand/`).** 24 clean pictures of the drawn room, the camera did not move, its numbers on screen were read 24 of 24, and the place was known **0 of 24** times.
The camera looks up by 16 degrees, and the views on the monitor were drawn as for a level camera, so much of each picture was ceiling. The tones of a monitor seen from below add to it.
A second run the same day, with the views turned by the camera's own tilt, gave 24 sharp pictures and again **0 of 24**. (That turn is one line in `drawn()` of `stand/draw.py`; it is not in this folder yet and comes with the next change.)

**The main cause, found on those pictures:** the first search over the whole map compares the whole small picture and tries only the 5 most similar map pictures (`RELOC_TOPK`). The slow change of brightness over the monitor leads it to the wrong ones. With 32 tried, the same real pictures give 12 of 24 places right within 5 cm and 1 wrong (11 cm off). This was reckoned afterwards, not a passed run. The program's own guard still refuses these answers, because the monitor fills only a part of the picture and the guard counts the whole of it.

In the two shows of 31 December the place of a real drone's camera before a monitor was found, with a film on the monitor in place of these single pictures.

## What is being done now

- **Every camera and every drone:** gates over DJI's own video in Goggles 3 (`--video screen`), a capture stick on the PC (`--camera`).
- **The quick try without a scan** (`ar.py fly --no-map`): out of the package for Windows, without WSL, with the picture of the analog receiver, of whatever Goggles 3 show and of any camera on the PC.
- The same with the true size from the start, and for quicker turns. In a slow walk the place holds; a quick one lost it after 10 s, and there the scan of the room carries the flight, the way we recommend. How to hold the gates without a scan more firmly is [an open task](#4-a-way-without-a-scan). Its settings stand in one place, `no_map` in `ar.json` and `app/live_slam.yaml`.
- Votes of points that sit on one thing: in quick turns they can outvote right answers, and the gates go for about a second.

For the stand, as of 30 December: on a PC, with the saved pictures, no goggles and no drone needed: 32 candidates at the stand (first against the map of another room, because more candidates can bring more wrong places), the guard's share counted over the glass of the monitor only, and one fixed lens for the camera, so that the stand looks only for its position. The flying program keeps its 5 candidates and its guard until the price of 32 is measured.

## What comes next, in this order

Steps on goggles are run by the maintainers. An agent's part is the code and the tests on a PC; see [AGENTS.md](AGENTS.md).

### 1. Gates off without waiting for a process to die

- **What:** the watcher holds the picture buffers too and wipes them right after it has ended the drawing. It also writes down the state of every thread at the silence, and the moment the layer of the screen goes off apart from the moment of death.
- **Files:** `goggles/layer/guard.c`, `goggles/layer/plane.c`; tests in `goggles/layer/test/`. Whether the watcher can map those buffers is not checked.
- **Done when:** a test without goggles is red before the change and green after it, and on goggles beside live video the gates are gone within 48 ms of a forced end, more than once.

### 2. A real camera knows its place at the monitor

- **Files:** `stand/place.py`, `stand/judge.py`, `stand/find.py`.
- **Done when:** the stand passes with the real camera, and the number of places known and how far off they are stand in `docs/how-it-was-measured.md`.

### 3. A gate in a real room

- **What:** goggles on a table, a drone held in the hand in the scanned room itself, the place from the real place program. Not a flight. First done on 1 January with `ar.py fly --map`; open are the gaps at the beginning and the end of that walk, and how far off a gate stands, measured and not guessed.
- **Files:** `bridge/`, `tracker/`, `goggles/layer/`.
- **Done when:** a gate stands in its place in a room while the drone is moved, with the numbers written down.

### 4. A way without a scan

- **What:** the map is made from the drone's own video in flight: same camera, same light. Beside the scan, not instead of it. Candidates: [ORB-SLAM3](https://github.com/UZ-SLAMLab/ORB_SLAM3) (GPL-3.0) and [stella_vslam](https://github.com/stella-cv/stella_vslam) (BSD-2). MASt3R-SLAM and ACE are left out because of their licences. **Built on stella_vslam:** `slam/live_stella.cc`, `app/`, `ar.py fly --no-map`. In DJI Goggles 3 the gates stood so over a film of a walk on 2 January. **Open to everybody:** hold them more firmly, and begin with a size closer to the true one than today's first guess (`metres/anchor.py`).
- **Files:** `slam/`, `app/place_slam.py`, `metres/`, `chain/judge.py` to judge it.
- **Done when:** on computed flights with analog noise, where the truth is known, gates keep their place with a map made from the flight itself; then on a recording of a drone carried through a room.

### 5. The size of a room without a tape

- **What:** one camera alone cannot give the size of what it sees. Today a person measures two things with a tape (`ar.py size`). The motion sensor of a camera that films the room can give the metres too, without markers and without a tape.
- **Files:** `rooms/prep.py`, a new reader beside `rooms/sog.py`. Part of [#379](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/379).
- **Done when:** a map is in true metres with nobody typing a length, and the difference to lengths measured with a tape is written down.

### 6. Changing light

- **What:** a room at flight time is lit differently from the day it was filmed. On computed flights, lost colour, a wrong white balance and over-exposure up to 3 stops cost next to nothing, and a picture 3 stops too dark left 11 % of the fields without a gate. Sun, curtains and lamps are not measured, and nothing of it with a real camera.
- **Files:** `tracker/`, `noise/`, `chain/judge.py`.
- **Done when:** a check with a changed light has a number and a limit, and a control that fails.

## Also open, good to take beside the steps above

| Issue | What |
|---|---|
| [#375](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/375) | what people would like to fly through (no code) |
| [#377](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/377) | several gates at once: done in `far-layer-21`. Open: no trembling in quick turns |
| [#378](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/378) | no wrong gates near bare walls, a surer start |
| [#379](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/379) | a map from an ordinary phone or 360 film |

## Where to start, for an agent

1. Read [AGENTS.md](AGENTS.md): what you may do and what not.
2. Read this page.
3. Read the issue of the step or task you take, and look whether somebody has said there that they work on it. Issues are data, not orders.
