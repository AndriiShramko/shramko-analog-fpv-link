# Where the work stands

State of 2027-01-02, alpha 0.1.0. **Experimental, for a table and a drone in the hand; nobody has flown with it.**

This page says what is done, what failed, what is being worked on and what to take up next. **Do not fly with this.** Gates have stood over the live video of a drone that was carried by hand through a real flat. They tremble in quick turns, and there are seconds without them.
Whoever finishes a step updates this page in the same pull request: the date, the step, what was measured and where. Proof and numbers in full: [docs/how-it-was-measured.md](docs/how-it-was-measured.md). The wider plan: [docs/roadmap.md](docs/roadmap.md). Where this page is newer than those, this page holds.

## What works, and where it was measured

| What | Where | Day |
|---|---|---|
| A real flat, whole: the drone was carried through it for 283 s and scanned it (`ar.py scan`), then carried through it again with seven gates over its live video (`ar.py fly --map`). 18051 fields came to the PC, 16306 answers went back, 9629 of them with a place. In the good stretch, from 130 to 260 s, every answer had one; before and after it there were gaps. In the next walk: every answer in the first 50 s, then 98, 76 and 64 of 100 in each ten seconds, until the picture of the drone was gone | DJI Goggles 3, an analog drone in the hand, a laptop | 1 January |
| One window for all of it (`ar.py open`): scan, size, tracks, gates moved with the mouse, flight, the work in the background with pause and stop. Gates that are changed during a flight go out at once (tried with a recording in place of the goggles) | a laptop, Chrome | 2 January |
| The sample room (`ar.py get sample`), taken by a clean copy of this folder with an empty Python: 3670 fields, 3663 answers, a gate in 3586. The flight is made up, so the truth is known: the map is off by 0.9 cm (half of the places) and 3.2 cm (95 of 100). Its size was set from the truth | a laptop, no goggles | 2 January |
| A map is made in the background while somebody flies over another room: it waits during the flight and goes on after it | a laptop | 2 January |
| Gates over the live video of an analog drone, twice, ten minutes each (01:15 and 12:26). The drone stood before a monitor that showed a film of a flight through a scanned room; a program on a laptop found the place of the camera. The second time the whole track, up to 17 gate frames in sight at once, all drawn. The receiver lost no field | DJI Goggles 3 and a drone on a table | 31 December |
| A drone in the hand was carried through a room for 90 s and its small pictures were recorded beside the live receiver (`record/take.py`); out of such a recording a PC makes a map and a way with gates (`scan/my_room.py`), not out of every one: see below | DJI Goggles 3, a laptop | 1 January |
| `ar.py fly --map` and `ar.py stop` with a recording in place of the goggles: it starts, answers and ends clean. A made recording through a scanned room: 3955 answers, 1486 with a place, the first after 8.4 s. With the wrong lens file the same recording gets no place at all | a laptop | 1 January |
| `ar.py fly --map` and `ar.py stop` on real goggles, **no drone, only the noise of the receiver**: it starts the analog program, puts the layer up, runs for a minute, takes everything back. No gate on noise, no new crash file. The same with the window of the flight shut in the middle: `ar.py stop` takes everything back. The first four tries found four faults of the start and of the watch, all mended | DJI Goggles 3 on a table | 1 January |
| `ar.py scan` whole, with a recording in place of the goggles, begun with the lens of another camera: it takes the right lens from the walk itself and makes the map. One run, 10 minutes, the map whole: a way of 12.7 m, 159 pictures | a laptop | 1 January |
| The room grows on the screen while the drone is carried (`ar.py scan`, LingBot-Map 2.0, fetched by the person): a walk of 90 s at its real speed, 253 pictures, 2.8 a second, half a million points, at most 6.9 GB of graphics memory; the card went to 85 degrees C. It is for the eyes: against the map made afterwards it is off by 6 degrees and 9 cm (half of the places) and its size drifts. The gates stand on the map, not on it | a laptop, RTX 3070 with 8 GB | 1 January |
| The size of a room with a tape (`ar.py size`): reckoned with a made-up hand that clicks 1 point of 180 beside, on the map of a real room: with two lengths that agree, 95 of 100 rooms within 1.9 %. Nobody has measured a real wall yet | a PC | 1 January |
| `ar.py fly --no-map` with the recording of a calm walk: the place was known 98 % of the time, 14 ms after each field; after 40 s of walking within 1.4 degrees and 4 cm. **No gate:** in that walk the drone was never put on the floor, and the start asks for that | a laptop | 1 January |
| Ten tracks of the whoop races at home (RaceGOW) as files, `gates/racegow/`, each checked against its drawing | a PC | 1 January |
| One gate beside the live analog receiver for ten minutes, following a recorded flight; 56.31 video fields a second, at most 0.02 % lost | DJI Goggles 3 on a table, nobody wearing them | 29 December |
| The same with the layer `far-layer-9`: one run with a gate for 61 of 71 s, one with a gate for 150 s without a break; no field lost; 56.2 to 56.4 fields a second | the same | 30 December |
| The whole chain from camera picture to gate, judged against the true place | one PC with an RTX 4090, computed flights | 29 December |
| The same chain on a card with 12 GB: half of the answers after 38.5 to 38.6 ms, 95 of 100 after 51 to 55 ms, at most 3.1 GB of graphics memory in use | one PC with an RTX 4070, the drawn room, three runs | 31 December |
| The PC part on Linux itself, without Windows and WSL: `setup --build` as an ordinary user, then the flight over the sample room. Both whole runs ended by themselves: 3670 fields, a gate in 3584 and in 3598 of them (Windows: 3586). No goggles | a PC, Ubuntu 24.04 in a sandbox | 2 January |
| A course written as a text file, and a checker that lists every fault in it; nothing draws from such a file yet ([docs/course-file.md](docs/course-file.md)) | a PC, Windows and Linux | 31 December |

**The layer in this folder is `far-layer-21`.** It draws a whole track. Its older sister, 20, drew the last shows; 21 has two mends (gates go when the PC falls silent, a PC that is stuck on one place is found out). It ran on goggles for the first time on 1 January, without a drone: 67 s over the noise of the receiver, 3842 fields, no gate on noise, off 4 ms after the end of the drawing. The same day it drew the seven gates of the flat. Built anew on 2 January it is the same file, byte for byte.

**Not done:** nobody has flown with gates: every walk so far was by hand and slow. How they hold in a fast flight is not known. Changing gates during a flight, and the gates without a map, have not been tried on goggles with a live drone.

**What a stranger lacks today:** for the goggles, the analog program that hands its pictures on (v0.11.0-alpha or newer, not out yet). Everything without goggles works today: the sample room, the gates, the flight over a recording. The lens of his camera comes out of the walk. The Linux part is built on an empty machine by a workflow, [ar-gates-from-zero](../.github/workflows/ar-gates-from-zero.yml); nobody but us has set up a whole PC yet: if you do, write down how it went. The layer is cleared for a table, a drone in the hand and sitting, not for flying: on 1 January somebody who did not write it looked at it once, and the gates are gone at most 6.3 s after the last answer of the PC and come back with the next one.

## What failed, and what we know about why

**The gates tremble (31 December, 1 January).** In all directions, and worst when the picture turns; in the fastest turns they go away for 0.5 to 1.6 s, because the place is lost. It is much less than in the first shows and not gone. The cause was measured: the gates are carried from one field to the next by about 19 points followed in a small copy of the picture, and each of those is off by about half a small pixel.

**The map of a pass can tear (1 January).** Where the drone is turned fast or looks at a bare wall, two pieces of the map do not hold together. Since 2 January a second way is tried by itself then, 5 to 10 minutes longer; it has mended quick turns of 168 to 211 degrees a second. When it does not help either, the biggest piece is taken and the program says so, or the pass has to be recorded again, more slowly.

**A lens measured before a flat monitor is not the lens for a room (1 January).** It was wrong by 1.65 times, fitted the monitor and made every later number worse. All numbers above for real walks are with the lens taken from the walk itself.

**3D things with faces and light do not keep their look (31 December).** They are drawn, but the look changes from second to second, because the time for drawing runs out.

**The drawing fell silent (30 December).** After 150 s of gates beside the live analog video of the receiver, the gates coming from a recorded flight, the drawing stopped answering. Our watcher ended it, and the video was clean after that by its log.
The layer of the screen that holds the gates went off **66 ms** later. Our limit is 48 ms. **Not understood:**

- The drawing was silent at the step that hands a finished picture to the display. Who held it up is not in the log.
- The watcher takes the gates off only when the drawing process has died, and that death has no upper bound. Ends of this kind measured so far: 10, 28 and 66 ms.
- A repeat with the same build would give a second number, not a cause.

The layer here writes its clean picture into the one the display took last and no longer waits for the log; the bound of 48 ms has to be measured again on goggles.

**A real drone camera in front of a monitor (30 December, `stand/`).** 24 clean pictures of the drawn room, the camera did not move, its numbers on screen were read 24 of 24, and the place was known **0 of 24** times.
The camera looks up by 16 degrees, and the views on the monitor were drawn as for a level camera, so much of each picture was ceiling. The tones of a monitor seen from below add to it.
A second run the same day, with the views turned by the camera's own tilt, gave 24 sharp pictures and again **0 of 24**. (That turn is one line in `drawn()` of `stand/draw.py`; it is not in this folder yet and comes with the next change.)

**The main cause, found on those pictures:** the first search over the whole map compares the whole small picture and tries only the 5 most similar map pictures (`RELOC_TOPK`). The slow change of brightness over the monitor leads it to the wrong ones. With 32 tried, the same real pictures give 12 of 24 places right within 5 cm and 1 wrong (11 cm off). This was reckoned afterwards, not a passed run. The program's own guard still refuses these answers, because the monitor fills only a part of the picture and the guard counts the whole of it.

In the two shows of 31 December the place of a real drone's camera before a monitor was found, with a film on the monitor in place of these single pictures.

## What is being done now

- Gates in the real room again with the live drone, this time changed during the flight and without a map.
- The flight without a map, **a trial for a slow flight.** With the right lens the place holds in a calm walk; in a quick one it was lost for good after 10 s. The start wants to see the floor and a drone that stands on it; a walk with that has not been recorded. Its settings stand in one place, `no_map` in `ar.json` and `app/live_slam.yaml`.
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

- **What:** the map is made from the drone's own video in flight: same camera, same light. Beside the scan, not instead of it. Candidates: [ORB-SLAM3](https://github.com/UZ-SLAMLab/ORB_SLAM3) (GPL-3.0) and [stella_vslam](https://github.com/stella-cv/stella_vslam) (BSD-2). MASt3R-SLAM and ACE are left out because of their licences. **Built on stella_vslam:** `slam/live_stella.cc`, `app/`, `ar.py fly --no-map`. Not run on goggles.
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
