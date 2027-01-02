# How each number was measured, and what we learned

State: 29 December 2026, real goggles on a table and two PCs. Each number says what it covers; the way from the drone's camera to the pilot's eye is measured here in its parts, and the whole of it as one number is next.
What came after that day stands in [STATUS.md](../STATUS.md): gates over the video of a live drone on 31 December, seven gates in a real flat on 1 January, any camera of a PC in the goggles on 2 January.

Words used below. *Field*: one half picture of analog video, 59.94 a second. *Half / 95 / 99*: half of the cases, 95 and 99 of 100 stay under the number. *px*: pixels of the goggles' picture, 1440 wide, unless said otherwise. *Made-up flight*: a computed one; its true places are known, so an error can be measured.

## 1. On real goggles, on a table

One pair of DJI Goggles 3, firmware 01.00.1600, nobody wearing them. The gate followed a stored flight; the places came from a stand-in on the PC with the flight's true places. The analog receiver of Shramko Analog FPV Link ran beside it.

| What | Result | How |
|---|---|---|
| Time to work out and draw one round beside the receiver, one thin gate | work 3.61 / 3.87 / 4.02 ms (half / 95 / longest); by the clock 5.30 / 6.79 / 8.37 ms | `goggles/bench/`, real-time priority |
| The same, two thin gates | work 5.07 / 5.39 / 5.66 ms; by the clock 7.49 / 9.06 / 10.35 ms | the same |
| Ten minutes, one gate, beside the receiver | gate drawn in every second looked at, longest round 5.9 ms; the receiver took in 56.31 fields/s (56.2 to 56.4) and lost at most 0.02 % of them, no pause | the receiver's own lines; before and without us: 56.30 to 56.34 fields/s, at most 0.02 % |
| The PC went silent and came back, three times | the gate went and came three times, the receiver's numbers stayed the same | the same |
| Ten orders to stop | clean picture after 80 to 100 ms, gates back after 2.15 to 2.22 s | layer `far-layer-4`, without the live receiver |
| The drawing process killed beside the receiver | gate gone, the display's switch put back, no process left, receiver lost at most 0.02 %. The live video's own counter stood behind by 1.07 s in one reading, the limit is 0.5: **to be repeated with a finer reading** | see below |

**What that day taught us.**

- *Three gates at once* (`far-layer-4`): the worst captures were 13.5 and 14.8 px off, the limit is 12. Cause: when a round came late, the layer added a field to the look ahead (`when_seen()` in `layer.c`), although the background came from storage and was not late. It happens only with a stored background, not with live video. Mended; the same reading on goggles is next.
- *The kill.* The readings of that day came every 1.4 to 2.9 s and were themselves off by up to 0.4 s, so the records cannot say whether the video stood still at the kill or the reading was late. The records show that the receiver lost nothing. A standstill of the whole display, of at most 0.8 s, stays possible until the test is repeated; the finer reading for it is made.
- *One gate over a stored flight* kept its limits, but the judge measures to the nearest drawn line. A gate that is shifted along itself would pass. So this proves its place across the line; a judge for the other direction is next.
- *A later layer ended by itself* 1 s after it had started, late that evening; clean video 28 ms after. Likely a part of its memory was in the swap. The repair is `far-layer-9`: memory touched beforehand, 3 572 instead of 11 264 kB, counted on a PC. What it did on goggles the day after stands in [STATUS.md](../STATUS.md).
- While the layer draws at real-time priority, ordinary programs on the goggles start about three times as slowly. To look at next: DJI's own programs in that time.

## 2. The whole chain on one PC

`chain/`: a made-up flight, analog noise on it, the layer for a PC, the real place program on the graphics card, and the gate over the picture. The judge (`chain/judge.py`) compares each drawn gate with where it should stand. No radio, no goggles, no cable. PC: Windows 10, WSL2, RTX 4090, others at work on it too.

| | drawn room | scan of a real room, flight 1 | the same, flight 2 |
|---|---|---|---|
| from the last line of a field to its answer, ms, half / 95 / 99 | 44.3 / 59.6 / 68.8 | 39.1 / 51.5 / 68.9 | 38.8 / 47.5 / 51.6 |
| how far off the gate stands, px, half / 95 / 99 / most | 3.6 / 11.0 / 20.0 / 34.9 | 3.0 / 10.4 / 16.3 / 25.9 | 2.8 / 9.5 / 15.8 / 24.0 |
| fields without a gate, all / after the first gate | 10.4 % / 0.4 % | 11.1 % / 0.0 % | 11.0 % / 0.0 % |
| first gate after | 2.67 s | 1.85 s | 1.84 s |
| wrong gates | 0 | 0 | 0 |

The time in the first row is a part of the way only: camera, radio, cable and display are not in it. The drawn room is kinder than life: its map has no error of a scan and nothing in it was moved. Each number comes from one run.

- *On a PC that others use to 95 %* the place program answers too late (half after 116 ms in one run) and there would be next to no gate. The layer keeps a gate for 100 ms without an answer.
- *A start failed* twice in an early series. One was a `KeyError`, mended; the log of the other is lost, so its cause is not known. Through the bridge 10 of 11 starts came up; the eleventh was a broken edit of ours.

**On a smaller card: RTX 4070, 12 GB.** The drawn room, three runs in a row on 31 December 2026, commit 97829ad, with `chain/do.sh run` and `judge`. PC: Windows 11 (build 26300), WSL 3.0.5, driver 621.47, Ryzen 9 5900X, 32 GB of memory, nothing else open.

| | run 1 | run 2 | run 3 |
|---|---|---|---|
| from the last line of a field to its answer, ms, half / 95 / 99 | 38.46 / 51.24 / 55.50 | 38.46 / 51.37 / 59.00 | 38.63 / 55.13 / 63.23 |
| of these, in the place program, ms, half / 95 | 38.20 / 52.06 | 38.65 / 52.20 | 39.26 / 53.23 |
| answers with a place, of 1914 fields | 1290 | 1291 | 1262 |
| fields without a gate, all / after the first gate | 9.8 % / 0.0 % | 9.9 % / 0.0 % | 10.0 % / 0.1 % |
| first gate after | 2.60 s | 2.62 s | 2.60 s |

At most 3.1 GB of graphics memory was in use, about 0.7 GB of it before the runs. The RTX 4090 had other work beside it, so the two tables do not say which card is faster. How far off the gate stood is left out here: the signal of these runs was made with `--from 10.9 --long 51.1 --row 20`, which is not where the receiver takes its picture from, and the gate stood about 22 px off for that reason ([#376](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/376)).

## 3. The bridge from Windows to WSL

`bridge/stand.py` in place of the goggles, 59.94 fields a second of 180 x 120, the real place program: the way there and back adds 1.1 to 1.2 ms for half of the answers and 2.4 to 3.2 ms for 95 of 100, 4.8 ms on a very busy PC. The cable's own time comes on top. The whole chain with the bridge in it has run; judging it is next.

## 4. The place program alone

`tracker/`. A made-up flight through a scan of a real flat, analog noise from a recording of a real receiver, pictures of 180 x 120. The map comes from other photos of the flat than the flight, so the map does not know the answer.

- Time for a place on an RTX 4090: 37.3 ms half, 45.6 ms for 95 of 100. Inside the whole chain an RTX 4070 has run too (section 2).
- The layer follows 40 to 60 points between two answers and takes no answer that is older than 100 ms.
- **No gate until a second, different view agrees** (`tracker/sure.py`). Before that rule a map of another room of the same house gave false places again and again: both rooms had the same windows and doors. Asking for more points did not end it: a false answer had 344 of them.
- Control: with the truth shifted by one second the error grows from under 1 px to 124 px (half). So the score does see an error.

## 5. Noise, bare walls, other faults

`noise/` and `rooms/`, made-up flights in scans of real rooms, judged as the goggles would draw.

- Small noise costs nothing. Blur over 4 px takes the gate away in 23 % of the fields, over 7 px in 66 %, over 12 px in all.
- **Bare walls are the weak place.** With 0.4 to 0.8 m of free room ahead there is no place in 11 to 29 % of the fields, and single wrong gates of up to 0.03 s. With over 2 m free, 95 of 100 fields are within 2 px (of 720).
- A second transmitter on the same channel can put a wrong gate up for as long as 0.8 s.
- A lens that is not the one in the file: the direction of the error can be found from the flight, one round finds about a third of it. The program that repeats the rounds, `noise/loop.py`, waits for its first run.
- A map made from the drone's own video instead of a scan: built once by then. On 1 January such a map held seven gates in a real flat ([STATUS.md](../STATUS.md)).

## 6. Tested on a PC, goggles next

- `goggles/c2d/`, drawing with the 2D engine of the goggles: built and tested on a PC; its first run on goggles is open.
- `rich/`, solid things that a wall may hide: walls may cut them when they are up to 1 m before a thing 3 m away. How fast the goggles draw faces is to be measured.
- `stand/`, a real camera in front of a monitor: rehearsed with a computed camera, 37 of 48 pictures answered, 2.0 / 3.0 / 4.5 px. A crooked camera with a desk in the picture: 17 of 48. What the first real camera there taught us stands in [STATUS.md](../STATUS.md).

## Check them yourself

`checks/list.jsonl` names for each check the command, the limit, and the control that has to break it; `python -X utf8 checks/run.py --only NAME` runs one. What runs without goggles and without a graphics card: [try-without-goggles.md](try-without-goggles.md). The recordings of the goggles, the scans and the films are not in the repository, so sections 1, 4 and 5 can be read and repeated with a room of your own, not recalculated from here.
