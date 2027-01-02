# stella: live_stella.exe for Windows

Branch `ar-stella`, folder `ar-gates/`. Goal: `ar.py fly --no-map` on a PC without WSL. Made by `slam/build_win.py`, goes into the package as `ar-gates/slam/live_stella.exe` and `ar-gates/slam/orb_vocab.fbow`.

## Status

- [x] `slam/build_win.py`, the Windows part of `slam/CMakeLists.txt`, mends in `slam/live_stella.cc`: 6.8 MB, one file (0ad3444)
- [x] `install/build_package.py --slam FOLDER`; no sample room in the package any more; `install/test_package.py` to match (this commit)
- [~] the same recordings through the exe and through the program in WSL
- [ ] a clean build out of nothing, delivered into `out/onebutton/slam/`
- [ ] a package with it, and `test_package.py --package` over it

## Left for others

- `home/serve.py`: a first start that fetches no sample room. Until then `test_package.py --package` says BAD at "a fresh package shows no room and fetches none".
- `ar.py`, `ar.json`, `app/`: the native route of `fly --no-map` (branch `ar-free`). Until then `test_package.py --package` says BAD at "a flight without a scan, out of a recording and without WSL".
- `CREDITS.md`, rows of stella_vslam, g2o, OpenCV: built for Windows too now, `slam/build_win.py`, out of their own sources; there CXSparse out of SuiteSparse 7.6.1 (LGPL-2.1-or-later), yaml-cpp 0.8.0 (MIT), SQLite 3.45.1 (public domain).
- `docs/for-developers.md`: `python -X utf8 slam/build_win.py`, once, as `scan/build_win.py` stands there. `tools/folders.py`, a comment: INSIDE has no sample room any more.

## Cost notes

- Most turns went into waiting: the link with /LTCG takes three minutes each time, OpenCV four. Cheaper: the first try of a new build without /GL, and `ninja -k 0` from the start, so that all errors come at once.
