# stella: live_stella.exe for Windows

Branch `ar-stella`, folder `ar-gates/`. Goal: `ar.py fly --no-map` on a PC without WSL. Made by `slam/build_win.py`, goes into the package as `ar-gates/slam/live_stella.exe` and `ar-gates/slam/orb_vocab.fbow`.

## Status

- [x] `slam/build_win.py`, the Windows part of `slam/CMakeLists.txt`, mends in `slam/live_stella.cc`: 6.8 MB, one file (this commit)
- [~] the same recording through the exe and through the program in WSL
- [ ] `install/build_package.py --slam FOLDER`, `install/test_package.py`
- [ ] delivered into `out/onebutton/slam/`

## Left for others

## Cost notes
