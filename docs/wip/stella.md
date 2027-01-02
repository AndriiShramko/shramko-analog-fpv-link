# stella: live_stella.exe for Windows

Branch `ar-stella`, folder `ar-gates/`. Goal: `ar.py fly --no-map` on a PC without WSL. Made by `slam/build_win.py`, goes into the package as `ar-gates/slam/live_stella.exe` and `ar-gates/slam/orb_vocab.fbow`.

## Status

- [x] `slam/build_win.py`, the Windows part of `slam/CMakeLists.txt`, mends in `slam/live_stella.cc`: 6.8 MB, one file (0ad3444)
- [x] `install/build_package.py --slam FOLDER`; no sample room in the package any more; `install/test_package.py` to match (c3d71e1, merged into ar-gates-next with 7aeb555)
- [x] the same recordings through the exe and through the program in WSL: numbers below. Ended early by the lead: of home-2 one run each, not two
- [x] copied into `out/onebutton/slam/`: exe 6799360 bytes, SHA-256 10e0c4124d3957e0eed0ead7c8f27684b6809038fb8137e4500f4df994f28497
- [-] a clean build out of nothing: not done, the lead's decision. The exe came out of a kept work folder, which is deleted now
- [-] a package with it, and `test_package.py --package` over it: the lead does it. The new checks there never ran against a package, and have no negative control

## The exe against WSL

Each recording at its true pace, one field at a time, a field that comes while the program is busy is left out. Times are the program's own, in ms.

| recording, run | fields asked | place, of all | place, of asked | first place | half | 95 % | exit |
|---|---|---|---|---|---|---|---|
| home-1 exe 1 | 4457 of 4929 | 0.298 | 0.330 | 0.38 s | 14.8 | 17.8 | 0 |
| home-1 exe 2 | 3603 | 0.254 | 0.347 | 0.02 s | 15.8 | 23.0 | 0 |
| home-1 WSL 1 | 4178 | 0.289 | 0.341 | 0.28 s | 14.0 | 20.6 | 0 |
| home-1 WSL 2 | 4166 | 0.248 | 0.294 | 0.18 s | 14.3 | 21.7 | 0 |
| home-2 exe 1 | 12306 of 16950 | 0.267 | 0.367 | 0.92 s | 15.4 | 26.1 | 0 |
| home-2 WSL 1 | 12716 | 0.226 | 0.302 | 2.75 s | 14.8 | 24.2 | 0 |

- The exe has a place as often as WSL, within the spread of two WSL runs on home-1. For home-2 the spread is not known. Half of the fields take the exe 0.5 to 1.8 ms longer.
- The ways on home-1, laid on each other, are apart by 12 to 21 % of their extent (half of the fields) between exe and WSL, 20 % between the two WSL runs, 22 % between the two exe runs. So this says that the exe is no worse, not that a place is right: no run was held against a true way.
- PC was not idle: other lanes worked beside it.

## Left for others

- `home/serve.py`: a first start that fetches no sample room. Until then `test_package.py --package` says BAD at "a fresh package shows no room and fetches none".
- `ar.py`, `ar.json`, `app/`: the native route of `fly --no-map` (branch `ar-free`). Until then `test_package.py --package` says BAD at "a flight without a scan, out of a recording and without WSL".
- `CREDITS.md`, rows of stella_vslam, g2o, OpenCV: built for Windows too now, `slam/build_win.py`, out of their own sources; there CXSparse out of SuiteSparse 7.6.1 (LGPL-2.1-or-later), yaml-cpp 0.8.0 (MIT), SQLite 3.45.1 (public domain).
- `docs/for-developers.md`: `python -X utf8 slam/build_win.py`, once, as `scan/build_win.py` stands there. `tools/folders.py`, a comment: INSIDE has no sample room any more.

- `debug.txt`: when a sum inside g2o fails ("Cholesky failure"), g2o writes the file debug.txt (about 100 KB, numbers only) into the folder the program was started in. Seen 6 times in the home-2 run of the exe, not in the one WSL run. Who starts live_stella.exe should give it a folder of its own as cwd; or switch it off in `slam/build_win.py` and build again.
- `out/onebutton/slam/LICENSE-OpenCV.txt` and `SOURCE-LGPL.zip` are of 0ad3444. c3d71e1 adds to the first the licences of single files of OpenCV (FAST, FLANN, softfloat, ...), which a package for people has to carry. Made with c3d71e1 and ready: `out/onebutton/slam-notes/licences-c3d71e1/`, to be copied over them. The exe is not touched by it.

## Cost notes

- Most turns went into waiting: the link with /LTCG takes three minutes each time, OpenCV four. Cheaper: the first try of a new build without /GL, and `ninja -k 0` from the start, so that all errors come at once.
