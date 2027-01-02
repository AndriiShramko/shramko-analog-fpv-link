# What comes next, and what was tried and given up

State: 2 January 2027. No dates for what comes here, on purpose. The code is open although the runs on goggles below are not done: **they are the condition for a package that people can install, not for reading the code and working on it.** What is proven stands in [how-it-was-measured.md](how-it-was-measured.md).

## Next, in this order

1. **Gates that do not tremble.** A whole track was drawn over the video of a live drone; the gates jumped on 31 December and still tremble in quick turns ([STATUS.md](../STATUS.md)).
2. **On the table, once more:** the kill of the drawing process beside live analog video, with the finer reading. Until this is clean nobody flies with it.
3. **A surer place in a real room.** On 1 January seven gates stood in a real flat over the video of a drone in the hand, with gaps at the beginning and the end of the walk ([STATUS.md](../STATUS.md)). No gaps, and a number for how far off a gate stands.
4. **A fast flight,** first as a recording: every walk so far was slow.
5. **The whole chain over the bridge,** judged on a quiet PC.
6. **A program somebody else can start:** `ar.py` is the first form of it. One window is there since 2 January (`ar.py open`). Missing: the release of the analog program that hands its pictures on (v0.11.0-alpha), gates that hold without a map, an installer. Meant to become a part of Shramko Goggles Link.
7. Only then the question of a flight, with an observer beside the pilot.

## Open, and good for others to take

- **Other cameras:** a film or any camera on the PC works on the PC's screen (`--camera`); a real capture stick and DJI's own video are to come. One seam, one page: [one-game-many-cameras.md](one-game-many-cameras.md).
- The PC part on a card smaller than an RTX 4070, or an older one: how long does an answer take? With an RTX 4070 it is [38.5 ms for half and 51 to 55 ms for 95 of 100](how-it-was-measured.md#2-the-whole-chain-on-one-pc).
- Wrong gates near bare walls; a surer start.
- A map from an ordinary phone or 360 film. A map made from the drone's own video was built once, and not judged.
- The lens found from the flight itself: `noise/calib.py` gives the direction, `noise/loop.py` was never run.
- A page of the layer in the menu of the goggles, with who made it (`far_about()`). There is no menu yet. Over the live video nothing of it is shown: a pilot flies there.
- A real camera in front of a monitor as a test without a flight: `stand/`.
- Drawing with the goggles' 2D engine (`goggles/c2d/`): built, never run there.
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
