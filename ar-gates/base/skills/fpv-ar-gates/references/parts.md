# How the parts work together

29 December 2026. Three programs, two devices. The live video never leaves the goggles.

```
drone ))) analog video ))) DJI Goggles 3                                         PC (Windows, WSL2, NVIDIA)

  receiver  ->  tap  ->  LAYER  -- small grey picture, USB, TCP on 127.0.0.1 -->  bridge -> PLACE PROGRAM
     |                     |    <- place of the camera and the points it stands on --        |
     v                     v                                                              map of the room
  live video   +   gate drawn over it  =  what the pilot sees
```

| Part | Runs on | What it does | Where |
|---|---|---|---|
| Receiver | goggles | makes pictures from the analog signal and shows them. A program of its own, Shramko Analog FPV Link | the repository around `ar-gates/` |
| Tap | goggles | memory that the receiver fills and others may only read. The receiver never waits for a reader | `goggles/layer/tap.h` says the format, `tap.c` reads |
| Layer | goggles | shrinks each picture, sends it, follows points, moves the gate, draws, decides when no gate may be seen | `goggles/layer/` |
| Bridge | PC | hands the bytes from Windows to WSL, listens on nothing that others can reach | `bridge/` |
| Place program | PC, on the card | finds the camera in the map, asks itself whether it is sure, answers | `tracker/`, built on ghostline |
| Map | PC | a scan of the room as Gaussian splats and points made from it | made by `tracker/ghostline/rt_map.py` |

## One picture, from the air to the gate

1. The receiver has a field: half a picture, 240 lines, 59.94 a second with an NTSC camera.
2. The layer makes a grey picture of 180 x 120 of it and sends it. The number of the field goes with it.
3. The place program finds the camera: first by a look through the whole room, then around the last place. About 37 to 44 ms, most of it on the card.
4. `tracker/sure.py` decides whether the goggles may believe it. Not sure goes out as "no place", never as a guess.
5. The answer: the place of the camera at that field, and up to 60 points of the room with where they were in the picture.
6. By then two or three newer fields have come. The layer has followed the points through them and works out the present place (`goggles/layer/pose.c`). Without this the gate would be some 8 points off for half of the time (`gates.followed_between_answers`).
7. It holds the answer against its own picture. One that does not fit is refused.
8. It draws the gate as a thin line with the lens of the drone, leaves the middle of the picture and the flight text free, and shows it.

## When there is no gate

The gates go when: no answer came for 50 ms; no new picture for 60 ms; the last answered field is over 100 ms old; fewer than 12 points agree; the pilot pressed the button; the drawing gave no sign of life for 85 ms, then the watching program ends it. All limits stand in `goggles/layer/far.h`, with a line that says why. Rules: `goggles.gates_go_in_95_ms`, `goggles.watcher_beside_the_drawing`, `gates.back_after_a_second_of_agreement`.

## The two messages

Both are in `goggles/layer/far.h` (C) and `tracker/tell.py`, `tracker/far_line.py` (Python). Little endian, protocol 2. One TCP connection to a port of the goggles, brought to the PC by `adb forward`, only on 127.0.0.1. The layer believes nothing of what comes in: size, count and range are looked at first (`goggles/layer/wire.c`). A change of a message needs both sides in one pull request, and the number of the protocol grows.
