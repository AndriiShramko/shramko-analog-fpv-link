# One game, many cameras: analog, DJI, any other

State: 1 January 2027. This is one program with one seam for the picture, not one program for each kind of video. Gates, tracks, map, scan, the 3D page and the door for AI agents do not know where a picture came from. **Whoever adds a camera adds one source and a lens, and touches nothing else.** Whoever makes a better gate makes it for everybody.

| Video | How far it is |
|---|---|
| Analog 5.8 GHz, received by DJI Goggles 3 through Shramko Analog FPV Link | works in tests with a live drone; not released for flying ([STATUS.md](../STATUS.md)) |
| DJI's own video (O4 and others) in Goggles 3, N3 | planned, the way is chosen (below). No line of it has run with our layer |
| Any film or camera on the PC: a UVC stick, a phone, a stored flight | a stored flight works; a live camera needs somebody to write the small program below |

## The parts, and where the seam is

```
 a camera's picture
   |  SOURCE: this is the only part that is different
   v
 layer on the goggles (goggles/layer)  --small grey pictures-->  PC: place program + map
   draws the gates over the live video <--where the camera is--  (bridge/, tracker/, slam/)
                                                                    |-> 3D page (live3d/)
                                                                    |-> growing room (grow/)
```

There are two places to come in. Take the one that fits:

1. **On the goggles:** `far_source` in [`goggles/layer/far.h`](../goggles/layer/far.h), three functions: `begin`, `next`, `close`. `next` hands over a `far_field`: a number, the time its last line came, grey pixels, 240 or 288 lines of 640. Two sources are there to copy from: `tap.c` (the live analog receiver) and `flight.c` (a stored flight). A receiver of analog video that is not ours needs no source at all: it fills the shared memory that [`tap.h`](../goggles/layer/tap.h) describes.
2. **On the PC:** the line on `127.0.0.1:42431`, described in `far.h` and [bridge.md](bridge.md). Whoever speaks it is a camera for the scan, the map and the 3D page. `record/play.py` is the smallest speaker: it plays a recording as if it were goggles. Nothing is drawn in goggles this way; you see the drone in its room on the screen.

## What a new source must deliver

- **Each picture once, the newest first choice.** A late picture is worse than a missing one: leave it out, and let the number jump.
- **The true time of the picture,** from one clock that never goes back. The gates are drawn ahead by it. A guessed time makes them swim.
- **Whole pictures or halves, said honestly:** `lower` tells which half of the lines it is. A source of whole pictures says 0 always.
- **`clear` = 0 when the picture is broken.** Then it is not followed.
- **No change to the program it takes the picture from.** Read, never write; when our part dies, the pilot's video goes on.

## Each camera needs its own lens

Places come out wrong with the lens of another camera, and nothing warns you. `scan/own_lens.py` finds it out of a walk with that camera; the file looks like [`scan/lens-example.json`](../scan/lens-example.json). Name it with `ar.py setup --lens FILE`. A picture with the whole menu of a flight controller over it still works; a picture that the camera has already straightened or stabilised needs its own file for each setting.

## DJI's video: what we would do first

Read, not run by us: in Goggles 3 DJI's program puts the camera's picture on display plane 4, and [WhoopGates](https://github.com/Quintin-Online/tinkerglass-mod-whoopgates) by Quintin-Online draws its gates over it with an O4 drone, on Goggles 3 and N3. It reads the picture out of memory and touches nothing of DJI's.

- A third source beside `tap.c` and `flight.c`, for reading only. WhoopGates is AGPL like this folder, so its way may be used with its author named in [`CREDITS.md`](../CREDITS.md).
- DJI flips whole pictures, so `lower` is always 0; the rate is 30 to 100 a second, not 59.94.
- A film from the goggles' album comes up on the same plane: in that case no gates.
- Without root nothing can be drawn in the goggles. Goggles 2 and Integra: at most the PC's screen for now.

The goggles of other people are not for experiments. Write it against a stored flight first; **we try it on ours.** What may never be done to goggles stands in [CONTRIBUTING.md](../CONTRIBUTING.md#what-we-do-not-take).

## Test it without goggles and without a drone

1. Turn any film into grey pictures, `numpy` `uint8 [N, 120, 180]`, 59.94 a second, saved as `FIELDS.npy`.
2. `python -X utf8 record/rec.py from FIELDS.npy OUT.far` makes a recording of it.
3. `python -X utf8 ar.py scan NAME --recording OUT.far --stature 1.75 --view` makes the map out of it, as after a real walk; with an NVIDIA card with 8 GB and `ar.py setup --grow` you see the room growing.
4. `python -X utf8 ar.py fly --map NAME --recording OUT.far --view` flies it: the drone moves through the room on the 3D page.

The layer itself runs on a PC too: [try-without-goggles.md](try-without-goggles.md).

## Open, take one

- **A film or a UVC camera as a speaker of the line** (way 2): any video in, 180 x 120 grey out, with true times. The smallest task here, no goggles needed.
- **A source for DJI's video** (way 1): a new file beside `goggles/layer/tap.c`, against a stored flight.
- **Lenses of common cameras:** run `scan/own_lens.py` with yours and send the file, with the name of the camera and its setting.
- **Colour and full size for the scan.** The layer sends a small grey picture, which is enough for gates; the growing room would look better with more.

Say in an [issue](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/new?title=ar-gates%3A%20) which one you are at, so that two people do not write the same.
