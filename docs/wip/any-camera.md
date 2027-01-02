# any-camera: any camera on the PC in place of the goggles

Branch `ar-gates-camera`, folder `ar-gates/`. Goal: camera -> PC -> the same map, place, gates -> a full-screen window with the gates, which a program that shows the PC's screen brings into goggles.

- [x] `record/camera.py`: source (camera, film, stream), the line, the window with gates; `list`, `show`, `record`
- [x] `ar.py fly --map ROOM --camera X`, `ar.py cameras`: the sample room flies out of a film
- [x] negative control: a wrong lens
- [x] numbers on a sharp film at 60 pictures a second, nothing else running
- [x] `ar.py scan ROOM --camera X`, tried with a film of 30 a second
- [x] home window and MCP: choice of the picture
- [x] tests `record/test_camera.py`
- [x] docs: one-game-many-cameras.md, README table

Tests use `FPVAR_LINE=42631 BRIDGE_TAP=0` and never open a real camera; `FPVAR_CAMERA_WORDS="--log FILE --keep 300,900"` writes down each picture shown.

## Numbers, 2 January 2027

One laptop, RTX 3070, 16 threads. The sample room with its three gates. Its stored flight was drawn again from the same path as a sharp film of 45 s, 60 a second, and given as `--camera FILM`. Truth: the path the film was drawn from; the room's map is laid onto it once by its own way (9 mm off in the middle, 45 mm at most), not by the answers of the flight.

| Run | Shown a second | Gate in sight is drawn | Beside its true place: half, 95 of 100, half of the worst 5 % | Camera to window: half, 95 of 100 |
|---|---|---|---|---|
| 1280 x 720, full screen (drawn at 1920 x 1080) | 58.0 | 98.2 % | 4.2, 12.3, 18.6 px | 22.2, 52.8 ms |
| 960 x 720, no window | 60.0 | 97.6 % | 3.5, 11.0, 15.4 px | 12.1, 18.5 ms |
| the lens of the room made 8 % or 25 % longer | 60 | 0 % | no place is found at all | |
| the gates drawn with a lens 5 % longer, the place found with the right one | | | 17.5, 30.7, 32.3 px | |

Against the room a gate moves by 0.07 px from picture to picture (half), 1.5 px (95 of 100). Every gate was drawn with the place of that very picture; none had to be carried on.

The live way: a stream `udp://` out of ffmpeg, 1280 x 720 at 59.94: 609 pictures in 10 s, steps of 16.0 ms (half), 10.4 to 28.5 ms (90 of 100). An idle virtual camera (DirectShow) opens and its silence is noticed after 5 s.

A scan out of a film of 30 a second, `ar.py scan film-room --stature 1.75 --camera FILM --shape 4:3`: the first guess of the lens was 10 % off, the map found it to 0.3 % (107.12 and 95.22, true 107.38 and 95.45) and kept it for this camera; 97 % of the pictures are in the map. It was a flight, no walk, so the size of the room is a guess, and the program says so. Then `ar.py fly --map film-room` with the same film: 30.0 a second, a gate in sight is drawn in 93.1 %, beside its true place by 2.4 px (half), 22.1 (95 of 100), 29.6 (half of the worst 5 %); camera to window 14.0 and 18.9 ms, no window.

The same film without `--shape`: it is a 4:3 picture pulled to 16:9, the map cannot find that and tears. 720 x 576, 720 x 480 and 640 x 480 are taken as 4:3 by themselves.

## Seen in goggles, 2 January 2027

This window with the sharp film as the camera, Shramko Goggles Link 1.10.4 beside it, real DJI Goggles 3: the gates stood there at 55.1 pictures a second; camera to window 27.5 ms (half), 57.2 ms (95 of 100).

## Next

- A real capture stick, webcam or phone, and a real drone.
- A person clicks the buttons of the home window with a camera; its server is tested.
- The next gate after a real pass through one; the made-up test has it.

## Cost notes

Most turns went into reading ar.py and the home window. Drawing the sharp film took 17 minutes: it is worth keeping where the next one finds it.
