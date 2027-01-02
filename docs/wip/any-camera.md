# any-camera: any camera on the PC in place of the goggles

Branch `ar-gates-camera`, folder `ar-gates/`. Goal: camera -> PC -> the same map, place, gates -> a full-screen window with the gates, which a program that shows the PC's screen brings into goggles.

- [x] `record/camera.py`: source (camera, film, stream), the line, the window with gates; `list`, `show`, `record`
- [x] `ar.py fly --map ROOM --camera X`, `ar.py cameras`: the sample room flies out of a film
- [ ] negative control: a wrong lens
- [ ] numbers on a sharp film at 60 pictures a second, nothing else running
- [ ] `ar.py scan ROOM --camera X`, tried with a film of 30 a second
- [x] home window and MCP: choice of the picture
- [x] tests `record/test_camera.py`
- [x] docs (the delay in point 9 is still to be filled in): one-game-many-cameras.md, README table

Tests use `FPVAR_LINE=42631 BRIDGE_TAP=0`; `FPVAR_CAMERA_WORDS="--log FILE --keep 300,900"` writes down each picture shown.

## Numbers

First try, a film of 180 x 120 blown up to 1280 x 720, 59.94 a second, another program drawing on the same graphics chip: 57.0 pictures a second shown, a gate that is in sight is drawn in 98.3 %, beside its true place by 4.2 px (half), 10.8 px (95 of 100), worst 5 % 16.8 px; camera to window 24 ms (half), 55 ms (95 of 100).

## Cost notes
