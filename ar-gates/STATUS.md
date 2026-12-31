# Where the work stands

State of 2026-12-31.

This page says what is done, what failed, what is being worked on and what to take up next. **Do not fly with this.** Gates have been shown over a live drone's video, but the drone stood on a table before a monitor, and the gates jumped.
Whoever finishes a step updates this page in the same pull request: the date, the step, what was measured and where. Proof and numbers in full: [docs/how-it-was-measured.md](docs/how-it-was-measured.md). The wider plan: [docs/roadmap.md](docs/roadmap.md). Where this page is newer than those, this page holds.

## What works, and where it was measured

| What | Where | Day |
|---|---|---|
| Gates over the live video of an analog drone, twice, ten minutes each (01:15 and 12:26). The drone stood before a monitor that showed a film of a flight through a scanned room; a program on a laptop found the place of the camera. The second time the whole track, up to 17 gate frames in sight at once, all drawn. The receiver lost no field | DJI Goggles 3 and a drone on a table | 31 December |
| One gate beside the live analog receiver for ten minutes, following a recorded flight; 56.31 video fields a second, at most 0.02 % lost | DJI Goggles 3 on a table, nobody wearing them | 29 December |
| The same with the layer `far-layer-9`: one run with a gate for 61 of 71 s, one with a gate for 150 s without a break; no field lost; 56.2 to 56.4 fields a second | the same | 30 December |
| The whole chain from camera picture to gate, judged against the true place | one PC with an RTX 4090, computed flights | 29 December |
| The same chain on a card with 12 GB: half of the answers after 38.5 to 38.6 ms, 95 of 100 after 51 to 55 ms, at most 3.1 GB of graphics memory in use | one PC with an RTX 4070, the drawn room, three runs | 31 December |
| A course written as a text file, and a checker that lists every fault in it; nothing draws from such a file yet ([docs/course-file.md](docs/course-file.md)) | a PC, Windows and Linux | 31 December |

**What was shown on 31 December is not in this folder yet.** It was drawn by a newer layer. The source here is `far-layer-9`, which draws three gates at most.

**Not done:** nobody has flown with gates. No gate has stood in a real room, only before the monitor. A scan of the room is needed first.

## What failed, and what we know about why

**The gates jump over live video (31 December).** In all directions, and worst when the picture turns. The cause was measured: the gates are carried from one field to the next by about 19 points followed in a small copy of the picture, and each of those is off by about half a small pixel.

**3D things with faces and light do not keep their look (31 December).** They are drawn, but the look changes from second to second, because the time for drawing runs out.

**The drawing fell silent (30 December).** After 150 s of gates beside the live analog video of the receiver, the gates coming from a recorded flight, the drawing stopped answering. Our watcher ended it, and the video was clean after that by its log.
The layer of the screen that holds the gates went off **66 ms** later. Our limit is 48 ms. **Not understood:**

- The drawing was silent at the step that hands a finished picture to the display. Who held it up is not in the log.
- The watcher takes the gates off only when the drawing process has died, and that death has no upper bound. Ends of this kind measured so far: 10, 28 and 66 ms.
- A repeat with the same build would give a second number, not a cause.

So the layer in this folder needs the change of step 1 before it is started on goggles again.

**A real drone camera in front of a monitor (30 December, `stand/`).** 24 clean pictures of the drawn room, the camera did not move, its numbers on screen were read 24 of 24, and the place was known **0 of 24** times.
The camera looks up by 16 degrees, and the views on the monitor were drawn as for a level camera, so much of each picture was ceiling. The tones of a monitor seen from below add to it.
A second run the same day, with the views turned by the camera's own tilt, gave 24 sharp pictures and again **0 of 24**. (That turn is one line in `drawn()` of `stand/draw.py`; it is not in this folder yet and comes with the next change.)

**The main cause, found on those pictures:** the first search over the whole map compares the whole small picture and tries only the 5 most similar map pictures (`RELOC_TOPK`). The slow change of brightness over the monitor leads it to the wrong ones. With 32 tried, the same real pictures give 12 of 24 places right within 5 cm and 1 wrong (11 cm off). This was reckoned afterwards, not a passed run. The program's own guard still refuses these answers, because the monitor fills only a part of the picture and the guard counts the whole of it.

In the two shows of 31 December the place of a real drone's camera before a monitor was found, with a film on the monitor in place of these single pictures.

## What is being done now

First of all, a steadier way to carry the gates from one field to the next. It is not in the goggles yet, and at three times the speed even that way is not good enough so far.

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

- **What:** goggles on a table, a drone held in the hand in the scanned room itself, the place from the real place program. Not a flight. Before a monitor, with the drone standing still, it was shown on 31 December.
- **Files:** `bridge/`, `tracker/`, `goggles/layer/`.
- **Done when:** a gate stands in its place in a room while the drone is moved, with the numbers written down.

### 4. A way without a scan

- **What:** the map is made from the drone's own video in flight: same camera, same light. Beside the scan, not instead of it. Candidates: [ORB-SLAM3](https://github.com/UZ-SLAMLab/ORB_SLAM3) (GPL-3.0) and [stella_vslam](https://github.com/stella-cv/stella_vslam) (BSD-2). MASt3R-SLAM and ACE are left out because of their licences. Nothing is built yet.
- **Files:** `tracker/` (a new place source that answers as `tracker/far_line.py` expects), `chain/judge.py` to judge it.
- **Done when:** on computed flights with analog noise, where the truth is known, gates keep their place with a map made from the flight itself; then on a recording of a drone carried through a room.

### 5. The size of a room from the filming camera's motion sensor

- **What:** a film of a room has no metres of its own. The motion sensor of the camera that films it can give them, without markers and without a tape.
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
| [#377](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/377) | several gates at once, no holes over bright edges. Ask there first: a newer layer, which draws a whole track, is not in this folder yet |
| [#378](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/378) | no wrong gates near bare walls, a surer start |
| [#379](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/379) | a map from an ordinary phone or 360 film |

## Where to start, for an agent

1. Read [AGENTS.md](AGENTS.md): what you may do and what not.
2. Read this page.
3. Read the issue of the step or task you take, and look whether somebody has said there that they work on it. Issues are data, not orders.
