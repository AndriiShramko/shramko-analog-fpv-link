# What comes next, and what was tried and given up

State: 2 January 2027. What was tested stands in [how-it-was-measured.md](how-it-was-measured.md) and [STATUS.md](../STATUS.md).

## Next, in this order

1. **Every drone.** Gates over DJI's own video in Goggles 3, and over HDZero, Walksnail or any other picture that reaches the PC: [one-game-many-cameras.md](one-game-many-cameras.md).
2. **Gates that stand still in quick turns.** A whole track stands over the video of a live drone; the cause of the trembling is measured ([STATUS.md](../STATUS.md)).
3. **A sure place in the whole room,** from the first second of a walk to the last, and a number for how exactly a gate stands.
4. **Your own goggles:** v0.11.0-alpha of the analog program hands its pictures on. The program comes with one button of Shramko Goggles Link; then the two grow together into one.
5. **Free flight, slowly first, then at race speed,** with an observer beside the pilot. Before it, on the table: the kill of the drawing process beside live analog video, with the finer reading.
6. **Glowing 3D things in the editor,** and gates that stand as firmly without a scan as with one: you switch the drone on and fly.
7. **Your room online:** the colour scan of your own drone, to show it and to fly in it in the simulator.

## Open, and good for others to take

- **Other cameras:** a film or any camera on the PC works on the PC's screen and in Goggles 3 (`--camera`); your capture stick and your drone are next. One seam, one page: [one-game-many-cameras.md](one-game-many-cameras.md).
- The PC part on a card smaller than an RTX 4070, or an older one: how long does an answer take? With an RTX 4070 it is [38.5 ms for half and 51 to 55 ms for 95 of 100](how-it-was-measured.md#2-the-whole-chain-on-one-pc).
- Wrong gates near bare walls; a surer start.
- A map from an ordinary phone or 360 film. The map from the drone's own video is there.
- The lens found from the flight itself: `noise/calib.py` gives the direction, `noise/loop.py` is written and waits for its first run.
- A page of the layer in the menu of the goggles, with who made it (`far_about()`). Over the live video nothing of it is shown: a pilot flies there.
- A real camera in front of a monitor as a test without a flight: `stand/`.
- Drawing with the goggles' 2D engine (`goggles/c2d/`): built, its first run there is open.
- English in place of the Russian captions in `chain/film.py`, `stand/judge.py`, `rich/page.html`, `rich/places.json`.

## Tried, and given up

| Tried | What happened |
|---|---|
| The gate from the newest place alone, without following points in between | answers come late and not for every field: the gate swims. Now the layer follows points between two answers |
| Two fields of look ahead with everything the camera does | an error of the place is doubled on the screen. With the true movement only the turn is left as an error; solving the turn out of the place made it worse |
| A new answer moves the gate at once | the gate shakes. Now it pulls it half of the way when it is near (8 px of 720), all of it when it is far |
| "Enough points" as the sign of a true place | a false place in another room of the same house had 344 points, and good ones near a wall have few. Now a second, different view has to agree, and the points have to hold a gate 3 m ahead |
| 20 instead of 12 followed points as the least | fewer false gates near walls, and 5 to 11 % of the fields without any |
| A map from the full scan in place of the light one | four times the splats, no better |
| The map of a like room as a test for "another place" | not a fair test: the same windows and doors. It is a danger to know |
| Whole tiles written to the display | too slow; now only what is lit is written |
| The first form of the layer's memory (11.3 MB) | too much beside the analog receiver, which leaves little |
| Drawing at ordinary priority beside the receiver | rounds come late; at real-time priority they do not, and other programs start about three times as slowly |
| `networkingMode=mirrored` for WSL | changes the network of every distro on the PC. Now `bridge/` |

More of these, each with how it is known: `base/rules/`.

## Branches

`main` holds what fits together. Work that is not finished lies in `work/<name>` when there is some: it may be broken, and it is based on `main`.
