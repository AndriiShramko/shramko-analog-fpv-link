# What comes next, and what was tried and given up

State: 30 December 2026. No dates here on purpose. The code is open although the runs on goggles below are not done: **they are the condition for a package that people can install, not for reading the code and working on it.** What is proven stands in [how-it-was-measured.md](how-it-was-measured.md).

## Next, in this order

1. **On the table, once more:** the kill of the drawing process beside live analog video, with the finer reading. Until this is clean nobody wears the goggles with our program running.
2. **The layer of 29 December on goggles.** `far-layer-9` takes 3.6 instead of 11.3 MB of memory (counted on a PC) and was made because an earlier one ended by itself. It has not run there.
3. **The gate on live analog video:** goggles on the table, a drone in the hand, the place from the real program. Not a flight.
4. **The whole chain over the bridge,** judged on a quiet PC.
5. **Several gates at once,** each in its place, and no holes over bright edges.
6. **A program somebody else can start:** one window that looks whether everything is there, warms the PC part up and says plainly why no gate is shown. Meant to become a part of Shramko Goggles Link.
7. Only then the question of a flight, with an observer beside the pilot.

## Open, and good for others to take

- The PC part on a card smaller than an RTX 4090: how long does an answer take?
- Wrong gates near bare walls; a surer start.
- A map from an ordinary phone or 360 film. A map made from the drone's own video was built once, and not judged.
- The lens found from the flight itself: `noise/calib.py` gives the direction, `noise/loop.py` was never run.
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
