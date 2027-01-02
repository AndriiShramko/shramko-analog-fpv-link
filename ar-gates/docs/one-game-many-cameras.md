# One game, many cameras: analog, DJI, any other

State: 2 January 2027. This is one program with one seam for the picture, not one program for each kind of video. Gates, tracks, map, scan, the 3D page and the door for AI agents do not know where a picture came from. **Whoever adds a camera adds one source and a lens, and touches nothing else.** Whoever makes a better gate makes it for everybody.

| Video | How far it is |
|---|---|
| Analog 5.8 GHz, received by DJI Goggles 3 through Shramko Analog FPV Link | works in tests with a live drone; not released for flying ([STATUS.md](../STATUS.md)) |
| DJI's own video (O4 and others) in Goggles 3 | written and built, `ar.py scan` and `fly --map` with `--video screen` (below). Tested on a PC with made-up pictures only: **nobody has run it on goggles yet** |
| The same in Goggles N3 | the layer starts on Goggles 3 only so far; its source is the same |
| Any camera on the PC: HDZero, Walksnail or analog through a receiver and a USB capture stick, a phone, a webcam, a film | `ar.py fly --map ROOM --camera X`: the gates stand in a full-screen window of the PC. Tried with films and a network stream; a real capture stick and a real drone have not been tried yet |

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

1. **On the goggles:** `far_source` in [`goggles/layer/far.h`](../goggles/layer/far.h), three functions: `begin`, `next`, `close`. `next` hands over a `far_field`: a number, the time its last line came, grey pixels, 240 or 288 lines of 640. Three sources are there to copy from: `tap.c` (the live analog receiver), `screen.c` (whatever the goggles show) and `flight.c` (a stored flight). Pictures that do not come 59.94 times a second say so in `every_ns`. A receiver of analog video that is not ours needs no source at all: it fills the shared memory that [`tap.h`](../goggles/layer/tap.h) describes.
2. **On the PC:** the line on `127.0.0.1:42431`, described in `far.h` and [bridge.md](bridge.md). Whoever speaks it is a camera for the scan, the map and the 3D page. `record/play.py` is the smallest speaker: it plays a recording as if it were goggles. `record/camera.py` is the one for live pictures: whatever OpenCV opens, and it draws the gates into the camera's whole picture itself.

## Any drone: a capture stick on the PC, and the PC's screen in goggles

1. Your receiver or goggles with an HDMI or AV output -> a USB capture stick -> the PC. An analog receiver with USB needs no stick. A phone or a webcam will do for a try.
2. `python -X utf8 ar.py cameras` says the number and the name of each camera. Or choose it in the window of `ar.py open`, "Picture from".
3. `python -X utf8 ar.py scan living-room --stature 1.75 --camera "USB Video"`: a window shows the picture. Enter, a slow walk through the room, propellers off, Enter. Then 5 to 20 minutes of work for the PC.
4. A lens much wider or narrower than usual: say so with `--angle 150`, the degrees on its box. The map finds the exact lens by itself and keeps it for this camera. A stick that pulls a 4:3 picture to 16:9 (people look fat): `--shape 4:3`; this the map cannot find, it tears.
5. `python -X utf8 ar.py look living-room`: put up the gates.
6. `python -X utf8 ar.py fly --map living-room --camera "USB Video"`: the picture with the gates fills the screen, the next gate shines, Esc ends it. `--screen 1` takes the second monitor.
7. Into the goggles: start [Shramko Goggles Link](https://github.com/AndriiShramko/shramko-goggles-link), it shows the main monitor in them. Nothing of it was changed for this, and the two together have not been tried yet.
8. **Which goggles:** Goggles Link shows the PC's screen in DJI Goggles 3 and Integra; in Goggles 2 and N3 it is a beta, at your own risk. What works today is in its README. Without goggles you fly by the monitor.
9. **The delay:** from the picture's arrival on the PC to the window 22 ms in the middle and up to 53 ms in 95 of 100 pictures, measured with a film of 1280 x 720 at 60 a second on one laptop, 58 of them shown. Your receiver, the stick and Goggles Link come on top, and nobody has measured the sum. So: slow flight, a drone in the hand, propellers off. It is no way to race yet.
10. **A DJI drone's own video does not come out of the goggles this way:** they have no output for it. For O3 and O4 see "DJI's video" below.

Scan and fly with the same camera in the same setting (`--camera-size 1280x720` asks for another): a picture of another shape has another lens, and `ar.py` says so. When the place is lost the gates go after 200 ms, after 60 ms while the camera turns, as in the goggles. `--camera` needs a map; `fly --no-map` takes the goggles only.

## What a new source must deliver

- **Each picture once, the newest first choice.** A late picture is worse than a missing one: leave it out, and let the number jump.
- **The true time of the picture,** from one clock that never goes back. The gates are drawn ahead by it. A guessed time makes them swim.
- **Whole pictures or halves, said honestly:** `lower` tells which half of the lines it is. A source of whole pictures says 0 always.
- **`clear` = 0 when the picture is broken.** Then it is not followed.
- **No change to the program it takes the picture from.** Read, never write; when our part dies, the pilot's video goes on.

## Each camera needs its own lens

Places come out wrong with the lens of another camera, and nothing warns you. `scan/own_lens.py` finds it out of a walk with that camera; the file looks like [`scan/lens-example.json`](../scan/lens-example.json). Name it with `ar.py setup --lens FILE`. A picture with the whole menu of a flight controller over it still works; a picture that the camera has already straightened or stabilised needs its own file for each setting.

## DJI's video: whatever the goggles show

In Goggles 3 DJI's program puts the camera's picture on display plane 4, and [WhoopGates](https://github.com/Quintin-Online/tinkerglass-mod-whoopgates) by Quintin-Online draws its gates over it with an O4 drone, on Goggles 3 and N3. It reads the picture out of memory and touches nothing of DJI's.

[`goggles/layer/screen.c`](../goggles/layer/screen.c) does the same, for reading only, through WhoopGates' own files for it (AGPL like this folder, its author is named in [`CREDITS.md`](../CREDITS.md)). **It has not run on goggles yet.**

- The display's registers name the picture that is shown. A new address there is a new picture; its time is between the last look at the old one and the first at the new, at most 3 to 4 ms apart.
- Whole pictures, so `lower` is always 0; 30 to 100 a second. From 16:9 the middle 4:3 is taken, and gates are drawn there only.
- No video, or a picture that stands: no new pictures, and the gates go.
- A film from the goggles' album comes up on the same plane and looks like a camera to this source. The place program does not find your room in it, so no gates come; do not play films while you fly.

First look, draws nothing and stops nothing: `far-layer --screen --look 300 --folder .` in the folder of the layer on the goggles. It prints size, rate, the time of each step, and keeps one small picture, `look.pgm`. Then:

```
python -X utf8 ar.py setup --layer FILE --lens scan/lens-dji-o4-guess.json
python -X utf8 ar.py scan ROOM --stature 1.75 --video screen
python -X utf8 ar.py fly --map ROOM --video screen
```

The analog receiver is neither asked nor needed. That lens is a first guess for an O4 and measured by nobody here; the scan finds your own. `fly --no-map` works with the analog receiver only so far.

- Without root nothing can be drawn in the goggles. Goggles 2 and Integra: at most the PC's screen for now.

The goggles of other people are not for experiments. Write it against a stored flight first; **we try it on ours.** What may never be done to goggles stands in [CONTRIBUTING.md](../CONTRIBUTING.md#what-we-do-not-take).

## Test it without goggles and without a drone

A film is a camera too: `ar.py scan NAME --stature 1.75 --camera FILM.mp4`, then `ar.py fly --map NAME --camera FILM.mp4`. `python -X utf8 record/test_camera.py` tries the source, the line and the gates in ten seconds. By hand, through a recording:

1. Turn any film into grey pictures, `numpy` `uint8 [N, 120, 180]`, 59.94 a second, saved as `FIELDS.npy`.
2. `python -X utf8 record/rec.py from FIELDS.npy OUT.far` makes a recording of it.
3. `python -X utf8 ar.py scan NAME --recording OUT.far --stature 1.75 --view` makes the map out of it, as after a real walk; with an NVIDIA card with 8 GB and `ar.py setup --grow` you see the room growing.
4. `python -X utf8 ar.py fly --map NAME --recording OUT.far --view` flies it: the drone moves through the room on the 3D page.

The layer itself runs on a PC too: [try-without-goggles.md](try-without-goggles.md).

## Open, take one

- **`fly --no-map` with `--video screen`:** `app/engine.py` still calls the analog receiver before each flight.
- **Your receiver and your capture stick** with `--camera`: does it open, what size and rate does it give, how late is it? Write us the numbers and its name. The smallest task here, no goggles needed.
- **`fly --no-map` with a camera** of the PC.
- **Lenses of common cameras:** run `scan/own_lens.py` with yours and send the file, with the name of the camera and its setting.
- **Colour and full size for the scan.** The layer sends a small grey picture, which is enough for gates; the growing room would look better with more.

Say in an [issue](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/new?title=ar-gates%3A%20) which one you are at, so that two people do not write the same.
