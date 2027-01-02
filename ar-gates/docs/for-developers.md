# For developers: from a clone, with Python and commands

You only want to play? Take [the short way](../README.md#start-in-one-minute): one button, or one zip. This page is for whoever wants to change the program, or likes commands better than buttons. All paths count from the folder `ar-gates/`.

## Get it, and open the window

Windows, Python 3.13 (64-bit: the map of a room is made with a library that is pinned for it), in a place without spaces in its path. Python comes from [python.org](https://www.python.org/downloads/windows/); in its installer tick "Add python.exe to PATH".

```bash
git clone https://github.com/AndriiShramko/shramko-analog-fpv-link
cd shramko-analog-fpv-link/ar-gates
python -m pip install numpy scipy opencv-python psutil
python -X utf8 ar.py open
```

`open` shows everything in one window: fly in your room now, or scan it with the drone and fly in it. Next time a double click on `Shramko FPV AR.cmd` does the same.

Two programs find the place of the camera, each one file for Windows, no WSL: `slam/live_stella.exe` with its words `slam/orb_vocab.fbow` for the flight without a scan, and the one in `place/` for a room that is scanned. Take both out of the [zip of the release](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases), folder `ShramkoFpvAr/ar-gates/`. Or build them yourself, each in some minutes, with the C++ tools of Visual Studio 2019 or newer:

```bash
python -X utf8 slam/build_win.py                            # the flight without a scan
python -X utf8 scan/build_win.py                            # the flight in a scanned room
```

Everything in the window also goes by words, or through your AI agent: `claude mcp add fpv-ar-control -- python -X utf8 "$PWD/ar_mcp.py"`.

## One command for the PC

```bash
python -m pip install numpy scipy opencv-python psutil
python -X utf8 ar.py open                                   # everything below in one window
python -X utf8 ar.py setup                                  # what is there, what is missing, what to do about it
python -X utf8 slam/build_win.py                            # once: the program for a flight without a scan
python -X utf8 scan/build_win.py                            # once: the place program for every flight and replay in a scanned room
python -X utf8 ar.py setup --grow                           # once, if you like: the room grows on your screen while you walk. NVIDIA card with 8 GB, about 8 GB to fetch
python -X utf8 ar.py scan ROOM --stature 1.75               # the map of your room: a walk with the drone in your hand, as long as you like, then 5 to 15 minutes of work for the PC
python -X utf8 ar.py look ROOM                              # that room in 3D: gates with the mouse, tracks, the true size by two clicks
python -X utf8 ar.py size ROOM                              # the same size in the drone's own pictures, with a tape measure
python -X utf8 ar.py fly --map ROOM                         # fly in it: the gates stand most exactly here
python -X utf8 ar.py tracks                                 # the tracks: ten of the RaceGOW home races, two made-up ones, and yours
python -X utf8 ar.py fly --no-map --recording FILE.far      # a recording in place of the goggles
python -X utf8 ar.py fly --map ROOM --recording FILE.far    # the same in a scanned room
python -X utf8 ar.py fly --map ROOM --recording FILE.far --view     # a 3D page beside it: the gates, and a drone at the places of the real one
python -X utf8 ar.py fly --no-map --track NAME              # a quick try without a scan: walk slowly, the map is made on the way, the gates stand around you; with a scan they stand better
```

Without `slam/live_stella.exe` and its words the flight without a scan takes WSL2. For that, once:

```bash
wsl --install Ubuntu-24.04 --name fpv-ar
python -X utf8 ar.py setup --build                          # every source by its fixed commit
```

**The room that grows on the screen** (`grow/`) shows what the drone has seen of the room and what not yet, while it is carried through it. It is for the eyes only: the gates stand on the map that is made after the walk. The network behind it is [LingBot-Map 2.0](https://github.com/Robbyant/lingbot-map-v2), not ours and **not for commercial use** (CC BY-NC 4.0); `setup --grow` says so, asks, and fetches it from its authors. Without it the scan works the same, only unseen.

Without `--recording` it is for goggles: it starts the analog program by its own command, puts the layer beside it, starts the place program on the PC, and Ctrl+C takes all of it back, the gates first. `ar.py stop` does the same from another window, and after a crash.
**It opens with the next version of the analog program:** [Shramko Analog FPV Link](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases) v0.11.0-alpha is the first that hands its pictures on. Its zip goes in with `ar.py setup --analog FILE.zip`. The layer comes with `ar.py get layer`, or you build it: both are the cleared one, byte for byte.
Nothing has to be taken off for it: the analog program, Goggles Link and the gates live side by side. Only one of them uses the goggles at a time, `ar.py` looks whether they are free and says so when they are not, and afterwards they are as before. After the goggles have been switched on, the PC reaches them only once a [Shramko Goggles Link](https://github.com/AndriiShramko/shramko-goggles-link) that the analog program knows has opened the door. Its window may stay open: from 1.10.5 on `ar.py` asks it, and it opens the goggles and keeps its hands off until the flight is over. Without an open window leave its installer in your Downloads folder, the rest goes by itself. The lens of your own camera needs no measuring: `ar.py scan` finds it in your pass through the room and keeps it. Until then `scan/lens-example.json` stands in, the lens of our drone.

`--view` opens <http://127.0.0.1:42483/>, for this PC only, in a window of its own that takes the strong graphics card of a laptop. In a browser you opened yourself the room may come in a lighter form; the page says so. The first time it fetches the viewer of PlayCanvas (MIT), each file checked by its SHA-256. Without a map the page shows the drone and its way, not the gates.

## For an AI agent: the test room

To check a change without goggles, a drone or a person there is a scanned room with its gates and a recorded flight: what it is, how to fetch it and what to check with it stands in [AGENTS.md](../AGENTS.md#the-test-room).

## More

- The gates as the goggles draw them, in pictures, and the tests without goggles: [try-without-goggles.md](try-without-goggles.md)
- The part with an NVIDIA card, the layer to the same SHA-256, a map from a 3D scan: [environment.md](environment.md)
- Your own copy, kept beside ours: [your-own-copy.md](your-own-copy.md). Sending a change: [CONTRIBUTING.md](../CONTRIBUTING.md)
