# free-any: fly without a scan, with any picture, without WSL

Branch `ar-free`, folder `ar-gates/`. Goal: `ar.py fly --no-map [--track NAME]` works from the package for Windows, without WSL, over the analog receiver, over whatever the goggles show (`--video screen`) and over a camera of the PC (`--camera N`). It becomes the first thing a person is offered, so it has to work on the first press.

## Status

- [x] It ran through WSL before: `--recording home-2`, 105 s, a place for 1577 of 5145 pictures, no gates (in that part of the walk the drone was never put down). Its weak place: a folder on a drive that WSL does not see.
- [x] The native route (a90ac47): `slam/live_stella.exe` and `slam/orb_vocab.fbow` there and this is Windows, then no WSL is asked for or started (`ar.free_program`). Else WSL as before, tried again after the change with `home-1`.
- [x] `--no-map --camera` and `--no-map --video screen`, and recordings of both (a90ac47). `app/camera_free.py` is the camera's window: what to do next stands in the picture.
- [x] The steps do not jump to and fro while the metres are worked out (a90ac47, `app/middle.py`, WORKS_S).
- [x] Tests (53a679e, 6647585, 3bfa4dc), each red on ddddb72: `app/test_free.py` (whole flights, only the SLAM is a stand-in), `test_ar_place.py`, `test_ar_video.py`.
- [x] The package's own Python, in a folder with a space and Cyrillic letters: `app/test_free.py` 0 bad. `app/stand_in/recording.py` needs no Pillow any more, the package has none.
- [x] The real exe (a build of `stella` of 2 January 2027, 16:24, before its delivery) in the unpacked package: table below.
- [x] The same over `visit0-2003` (a calm walk) and `home-2`. Both showed that a live flight would have ended by itself after a minute without gates, while the line said to press "Start here".
- [x] So a flight without gates goes on, this commit: `ar.py` begins the next try by itself; a SLAM that has lost its place for 10 s in a map without metres starts once more and makes a new map (`FRESH_S`, `fresh()` in `app/around.py`); the camera's window closed before there were gates ends the flight. Each has its case in `app/test_free.py`.
- [ ] That last change with the real exe: tried with the stand-in only. `home-2` and `visit0-2003` are the recordings for it.
- [ ] Real goggles, a real camera: nobody has tried either with `--no-map`.

## Which lens

A scan finds the lens, a flight without one cannot, and the SLAM needs one before its first picture. So: the lens that an earlier scan has found with this very picture, else a first guess for its kind, and a line says which it is and what makes it better (`ar.LENS_FOUND`, `ar.LENS_GUESS`).

| picture | found by a scan | else |
|---|---|---|
| analog receiver | `own-lens.json` (`pc.json`, `lens`) | `scan/lens-example.json`, our drone |
| `--video screen` | `own-lens-screen.json` | `scan/lens-dji-o4-guess.json` |
| `--camera` | `lens-NAME-WxH.json` | 106 degrees for 4:3, 95 for 16:9 |

What a wrong guess costs, one run, drawn room, guess 20 % off the true lens, real SLAM: the gates stood all the same, the camera's place was off by 0.13 m (half) and 0.52 m (95 of 100), and distances came out at 0.74 of the true ones.

## Numbers of the SLAM for Windows, this PC, other heavy work beside it, one run each

| recording | pictures looked at | with a place | gates stand |
|---|---|---|---|
| drawn room, true lens, as a recording | 815 of 2213 | 785 | 24 s after the first picture, 7 s after the drone was put down; 4.00 m round it, 95 of 100 within 0.08 m |
| drawn room, guessed lens, as a camera | 1129 of 2213 | 1079 | 16 s after the first picture, to the end |
| `home-1`, whole | 4304 of 4929 | 1206, lost after about 29 s | never: the drone hardly moved before it was lost |
| `home-1`, whole, through WSL | 4721 of 4929 | 1481, lost after about 30 s | never, the same |
| `visit0-2003`, 75 s of it, before the last change | 3853 | 3287 | never: a walk, "the drone has hardly moved"; given up after 60 s |
| `home-2`, 69 s of it, before the last change | 3883 | 315, lost after 9 s and never found again | never; given up after 60 s |
| `sample`, whole | 2665 of 3670 | 394 | never: a flight, the drone is not lifted to the eyes in it |

A recording that ends before its gates stood ends with exit code 1, as before.

## Left for others

- The real exe over `home-2` and `visit0-2003` with the last change: how soon a place is there again after a loss, and that the flight goes on to the end of the recording.
- `ar_mcp.py`, `gates_fly`: it still refuses a camera with `no_map`.

## Cost notes

- Most turns went into reading `around.py`, `camera.py` and `ar.py` a second time after the context was cut. A map of the chain (source, middle, bridge, place, SLAM) in `app/AROUND.md` with the function names would have saved half of them.
