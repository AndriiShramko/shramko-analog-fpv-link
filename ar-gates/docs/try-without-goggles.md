# Try it without goggles

From easy to large. State: 2 January 2027. Stop wherever you like; everything lands in `data/` in this folder (or where your `folders.env` says), so to undo it, delete that folder.

`python3 tools/folders.py` says at any time what is there and what is missing for which part.

## 0. A real room in your browser: Windows, Python, five minutes

```bash
git clone https://github.com/AndriiShramko/shramko-analog-fpv-link
cd shramko-analog-fpv-link/ar-gates
python -m pip install numpy scipy opencv-python psutil
python -X utf8 ar.py get sample      # 107 MB out of our release, checked by its SHA-256
python -X utf8 ar.py open            # the window: look at the room, move the gates with the mouse, take a ready track
```

With WSL set up (`ar.py setup` says what is missing and how to get it, `ar.py setup --build` builds the Linux part) a flight over it, the place found from the pictures alone:

```bash
python -X utf8 ar.py fly --map sample --recording data/ar/recordings/sample.far --view
```

On Ubuntu 24.04 the same goes without WSL: README.md, "A room to begin with", has the lines for it.

You see the room, a drone that moves through it, the gates, and what its camera sees. The pictures are made up from a 3D scan of a real bedroom, with the noise of analog video; the program that finds the place is the real one. Your agent can do all of it for you through `ar_mcp.py`.

*Tried on a clean copy with an empty Python on 2.1.2027: 3670 fields, 3663 answers, a gate in 3586 of them.*

## 1. Gates over a made-up flight: five minutes, nothing special

Linux, or WSL2 on Windows. Ubuntu 24.04 is what we used. No root (but for the first line), no graphics card, no scan.

```bash
sudo apt-get install -y git python3 gcc libc6-dev
git clone https://github.com/AndriiShramko/shramko-analog-fpv-link
cd shramko-analog-fpv-link/ar-gates
bash tools/first_look.sh
```

You get `data/first-look/field-*.png`: a grey drawn room, the text of a flight controller, and gates over it. At the end stand two numbers: how many fields the layer drew, and in how many of them there was no gate.

*Tried on a clean copy on 29.12.2026: 34 s, 9 pictures, 592 fields, 0.7 % of them without a gate; as a user without root 522 fields and 0.8 %. In both, WhoopGates came from a copy on our disk; its download, 2.4 s, was tried apart.*

**What is real in it:** the layer is the source that is built for the goggles, with another display behind it. It shrinks the fields, sends them over a port, follows points, takes in answers and draws. **What is not:** the places come from a stand-in that knows the flight (`goggles/layer/sender/far_sender.py`), not from the video, and there is no radio and no goggles.

Change something and look again: the gates stand in `data/first-look/flight/course.txt`, one a line: kind (0 is a square), colour as a number, turn x y z in radians, place x y z in metres (y points down), width, height in metres. Start the script again: it keeps your file and draws your gates (tried: other colours, half the size).

## 2. The tests of the layer: root, ten minutes

Needs root, because the tests make a network of their own, and they write to `/root/gog`. Use a WSL distro or a machine that is for this.

```bash
bash goggles/layer/build.sh host             # the layer, its unit tests, with and without the address sanitizer
bash goggles/layer/test/run.sh flights       # the made-up flights in /root/gog/fly
bash goggles/layer/test/line.sh picture      # the layer over a real port: NUMBER line_picture_failed 0
bash goggles/layer/build.sh stand            # the layer with its goggles' display part against false goggles
python3 goggles/layer/test/stand.py crash    # kill the drawing: how long until the gates are gone
```

*Tried on a clean copy on 29. and 30.12.2026, every one with exit 0: the first three took 263 s together on a PC that others used to 59 %, the last two half a minute; the gates were gone 17.8 ms after the drawing was killed.*

`checks/list.jsonl` holds some 260 checks, most of them quick ones for a PC. One of them: `python3 -X utf8 checks/run.py --only layer_crash_ms`. On Windows they go to a WSL distro called `fpv-ar` by themselves.

## 3. Tests in Python: no root, no card

They need `numpy`, `scipy`, `opencv-python` and `psutil`.

```bash
python -X utf8 tracker/test_sure.py          # may a gate stand on this answer?
python -X utf8 tracker/test_score.py         # does the score see an error that was put in?
python -X utf8 noise/test_tally.py           # counting over damaged flights
```

*Tried on Windows with Python 3.11: all three pass, 20 to 30 s each on a busy PC.*

## 4. The whole chain on one PC: an NVIDIA card and some patience

The real place program, a drawn room, analog noise, the layer, and a judge. Needs the environment of [environment.md](environment.md) (about 15 GB) and the analog program: the repository around this folder is taken, unless `FPVAR_ANALOG` in `folders.env` names another checkout. In the distro `fpv-ar`:

```bash
bash chain/do.sh build
bash chain/do.sh room                        # draws the room and a flight through it
bash chain/do.sh sig a                       # analog noise on it
bash chain/do.sh map                         # the map of the room, on the card
bash chain/do.sh run first a                 # place program and layer together
bash chain/do.sh judge first                 # how far off each gate stands
```

*This is how it runs on our PC with an RTX 4090. On 31 December 2026 it also ran on a second PC, from a clean copy, with an RTX 4070 ([the times](how-it-was-measured.md#2-the-whole-chain-on-one-pc)). If you try it on another card, please write down how it goes, also when it fails: that is one of the open tasks.*

## 5. Your own room

A 3D scan of it, a map, a course of gates: [environment.md](environment.md#a-rooms-map-from-a-scan).
