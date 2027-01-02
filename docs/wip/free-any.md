# free-any: fly without a scan, with any picture, without WSL

Branch `ar-free`, folder `ar-gates/`. Goal: `ar.py fly --no-map [--track NAME]` works from the package for Windows, without WSL, over the analog receiver, over whatever the goggles show (`--video screen`) and over a camera of the PC (`--camera N`). It becomes the first thing a person is offered, so it has to work on the first press.

## Status

- [x] It runs today through WSL: `--recording home-2` for 105 s, the place program warm after 2 s, one map, a place for 1577 of 5145 pictures (the walk of a scan, quicker than this mode likes; the SLAM lost it after 43 s).
- [ ] The native route: `slam/live_stella.exe` and `slam/orb_vocab.fbow` there, this is Windows: no WSL is asked for or started.
- [ ] `--no-map --camera`, `--no-map --video screen`, and recordings of both.
- [ ] The steps a person reads do not jump to and fro while the metres are worked out.
- [ ] Tests, each red on the old code.
- [ ] The real exe, with the recordings; the package's own Python.

## Cost notes
