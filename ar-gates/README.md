# Shramko FPV AR: virtual race gates in your own room, in DJI Goggles 3

You fly a small analog drone at home. In your goggles you see gates that are not there, and they stand still in the real room.
That is what is being built here, in the open: **AR FPV**, augmented reality drone racing over live analog FPV video. The place of the drone's camera comes from its video alone: no markers, no GPS, no sensor on the drone.

**Two programs, one repository.** The analog program, [Shramko Analog FPV Link](../README.md), receives the video in the goggles and shows it; the gates in this folder are a separate program beside it that draws gates and nothing else.
Trouble with the video, the channels or the reception goes to the [issues of the analog program](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues); trouble with the gates goes into an [issue whose title begins with `ar-gates:`](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/new?title=ar-gates%3A%20), and all of those carry the label [`ar-gates`](https://github.com/AndriiShramko/shramko-analog-fpv-link/labels/ar-gates).

> **Alpha 0.1.0, 2 January 2027: for a table and a drone in the hand. Nobody has flown with it,** and nobody should yet.
> **Without goggles and without a drone you can try it today:** [a room to begin with](#a-room-to-begin-with-no-goggles-no-drone), one window, gates you move with the mouse, and a recorded flight through them.
> **For the goggles** it needs the analog program v0.11.0-alpha, which waits for its last check with a live drone and comes out after it. In quick turns the gates tremble. **Something does not work, or you want it different?** [Connect your own AI agent](#with-your-ai-agent): it finds the fault, mends your copy, and can send the mend to everybody.

![A furnished room in the picture of an FPV camera, with a violet, an orange and a yellow gate drawn into it](docs/media/gates-in-a-room.jpg)

*A still of the film. It is a preview on a computer: the room is a 3D scan of a real one, flight and camera picture are computed, and a phone filmed the monitor. In the goggles it does not look like this yet: a whole track is drawn there over live video, but the gates tremble when the picture turns quickly (1 January 2027).
The film and more pictures: [the project's page](https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/ar-gates/).*

## With your AI agent

You do not have to be a programmer. There are two doors for the agent you use (Claude Code, Codex, Gemini CLI, Cursor or another one); they are separate, and each works without the other.

**1. Knowledge:** how it works, what failed, the rules, the open tasks. It can only tell, it touches nothing.
Connect it with the buttons of its page, [fpv-ar.skills.flyreelstudio.eu](https://fpv-ar.skills.flyreelstudio.eu/). Nothing to connect? Then copy this into the agent:

```text
Read https://raw.githubusercontent.com/AndriiShramko/shramko-analog-fpv-link/main/ar-gates/base/skills/fpv-ar-gates/SKILL.md and guide me through the project Shramko FPV AR: virtual gates over the analog FPV video in DJI Goggles 3. It is the folder ar-gates/ of that repository.
Speak my language. First tell me in five sentences what it can do today and what it cannot. Then ask me whether I want to look, to change my own copy, or to help, and what I have: a PC, a graphics card, goggles, a drone.
Lead me one step at a time. Do nothing to my goggles, install nothing and publish nothing before I have said yes to that very step.
```

**2. Control:** the agent works the program on your PC: what is there, what is missing, the sample room, the scan, the true size, every gate of a room one by one, tracks, start, stop. In the folder `ar-gates/` of your clone:

```bash
claude mcp add fpv-ar-control -- python -X utf8 "$PWD/ar_mcp.py"
```

In another agent: a local (stdio) MCP server with the command `python -X utf8 <folder>/ar-gates/ar_mcp.py`. It opens no port, gives only the commands of `ar.py`, and before a start with goggles it tells your agent what happens to them, and to ask you first. Keep the question of your agent before it uses a tool switched on: that one really waits for your yes.

**Then say what you want changed,** in your own words: "put three gates into my living room, the last one higher", "make the gates thicker", "the scan ends with an error, find out why". Gates and tracks it changes through the control door, the program itself in your own copy ([docs/your-own-copy.md](docs/your-own-copy.md)).
Your agent sees the files, the logs and the error on your PC; we see only what you write to us. So this is the quickest way to a mend, quicker than a report.
**It works and others should have it too?** Tell your agent "send it". It shows you everything that becomes public and opens a pull request after your yes: [CONTRIBUTING.md](CONTRIBUTING.md). Nothing has to be sent.

In Claude Code the knowledge can also be added as a plugin. It is text only and starts nothing by itself:

```text
/plugin marketplace add AndriiShramko/shramko-analog-fpv-link
/plugin install fpv-ar-gates@shramko-analog-fpv-link
```

An agent that is already in this folder starts with [AGENTS.md](AGENTS.md). Does it take code from here into a project of yours, one file or a part too? Then [these steps](AGENTS.md#taking-this-code-into-another-project) go with it. The knowledge it reads (how it works, rules, what did not work) lies in [`base/`](base/).

## What works today, and where it was seen

The newest state, what failed and what comes next: [STATUS.md](STATUS.md). Whoever finishes a step updates it in the same pull request.

| | Seen on | Day |
|---|---|---|
| **Gates in a real room.** The drone was carried by hand through a flat, over the map that the program had made out of an earlier walk with the same drone. 16306 answers, 9629 of them with a place; for more than two minutes in a row every answer had one, and where the drone saw little the place was lost for seconds | real DJI Goggles 3, one pair, and a laptop | 1.1.2027 |
| The whole road in one window on the PC: scan, 3D page, gates moved with the mouse, tracks out of a list, the true size by two clicks, a recorded flight. Gates moved in the middle of a flight reach the goggles' side within a second (with a recording, not yet with goggles) | one laptop | 2.1.2027 |
| Gates over the live video of an analog drone, twice, ten minutes each. The drone stood on a table before a monitor that showed a film of a flight through a scanned room; a program on a laptop beside it found the place of the camera. The second time the whole track was drawn, up to 17 gate frames in sight at once. The receiver lost no field. **The gates jumped,** see below | real DJI Goggles 3, one pair | 31.12.2026 |
| One gate, a thin line, drawn beside the live analog receiver for ten minutes. The receiver took in 56.31 fields a second and lost at most 0.02 % of them. The gate followed a stored flight, not a live drone | real DJI Goggles 3 on a table, nobody wearing them; one pair, firmware 01.00.1600 | 29.12.2026 |
| The gate goes away when the PC falls silent, when it is told to stop, and when the drawing program is killed | the same | 29.12.2026 |
| The whole chain: camera picture with analog noise, place, gate over the picture, and a judge that measures how far off the gate is | one PC, made-up flights through a drawn room and through the scan of a real one | 29.12.2026 |
| Finding the camera without GPS and markers in the scan of a room, with ordinary analog noise | one PC with an RTX 4090 | 29.12.2026 |

**Not proven, or not there:**

- **Nobody has flown with gates.** They were drawn in goggles while the drone stood before a monitor, and while it was carried by hand through a real flat.
- **The gates tremble, worst when the picture turns quickly,** and in a fast turn they can go away for a second. They are carried from one field to the next by points that are followed in a small copy of the picture, and each of those is a little off.
- **The layer in this folder, `far-layer-21`,** is for a table, a drone in the hand and sitting, **not for flying.** `ar.py` sends only builds to goggles whose SHA-256 stands in `ar.json` under `cleared`: today this one.
- 3D things with faces and light are drawn too, but their look changes from second to second when the time for drawing runs out.
- **Without a map (`fly --no-map`) is a trial, for a slow flight only.** The map is made while the drone moves. In a calm walk with our drone the place was known 98 % of the time, after 40 s within 1.4 degrees and 4 cm; in a quick one it was lost for good after 10 s (two recordings, 1 January 2027). With live goggles it was tried for a few minutes only.
- **With a map out of the drone's own pass:** the map may tear where the drone was turned fast; then the program tries a second way by itself, and when that fails too it has to be recorded again. The window on the PC speaks English and Russian, the programs behind it English.
- What the live video does when our program breaks off beside it is not tested to the end: in one reading the counter of the video stood behind by up to 1.07 s. That is one reason not to fly.
- Close to a bare wall a wrong gate can flash up for a moment.
- How long the whole way takes, from the drone's camera to your eye, has not been measured. So we give no number.
- One PC, one laptop, one pair of goggles: ours. The part on the PC also ran on the PC of one tester. On GitHub's empty computers every change is tested on Windows ([ar-gates-pc](../.github/workflows/ar-gates-pc.yml)), and the Linux part is built from nothing whenever its sources change ([ar-gates-from-zero](../.github/workflows/ar-gates-from-zero.yml)).

How each of these was measured, with the numbers and what failed: [docs/how-it-was-measured.md](docs/how-it-was-measured.md). What comes next: [docs/roadmap.md](docs/roadmap.md).

## A room to begin with: no goggles, no drone

A scan of a real room of ours, a made-up flight through it that looks like the picture of an analog drone, and three gates. Windows, Python 3.13 (64-bit), this folder in a place without spaces in its path.

Get the folder first: download [the ZIP of this repository](https://github.com/AndriiShramko/shramko-analog-fpv-link/archive/refs/heads/main.zip) and unpack it, for example into `C:\fpv`. Python comes from [python.org](https://www.python.org/downloads/windows/); in its installer tick "Add python.exe to PATH". Then open the folder `ar-gates` in the Explorer, type `powershell` into its address line, press Enter, and give these lines one by one:

```bash
python -m pip install numpy scipy opencv-python psutil
python -X utf8 ar.py get sample
python -X utf8 ar.py open
```

The second line fetches 107 MB out of our release and checks its SHA-256. The third opens everything in one window; next time a double click on `Shramko FPV AR.cmd` does the same.

In the window: **Gates and size** shows the room in 3D. Take a gate with the mouse, move it, turn it, make it bigger, add one, or take a whole track out of the list. Saved is saved: a flight that runs takes the new gates at once.
To let the recorded flight run through them (**Replay**), the program that finds the place of the camera is needed too, once:

```bash
wsl --install Ubuntu-24.04 --name fpv-ar
python -X utf8 ar.py setup --build
```

The second line builds our programs in WSL2, every source by its fixed commit.

**On Ubuntu 24.04, without Windows and WSL**, the same commands, in this folder:

```bash
sudo apt install python3-venv
python3 -m venv .venv
.venv/bin/pip install numpy scipy opencv-python psutil
.venv/bin/python -X utf8 ar.py get sample
.venv/bin/python -X utf8 ar.py setup --build                # asks for your password once, for Ubuntu's packages; the rest goes to data/linux and needs no root
.venv/bin/python -X utf8 ar.py open
```

`setup`, `get sample`, `open`, `look` and `fly --map sample --recording FILE` are what was tried there. Goggles on the cable, `scan`, `setup --grow` and `fly --no-map` were not. The page opens in Chrome or Chromium; without them, in your usual browser.

Everything there also goes by words: `ar.py look sample`, `ar.py fly --map sample --recording FILE.far --view`, or through [your AI agent](#with-your-ai-agent).

## One command for the PC

Windows, Python 3.13 (64-bit: the map of a room is made with a library that is pinned for it), WSL2, this folder in a place without spaces in its path. In the folder `ar-gates/`:

```bash
wsl --install Ubuntu-24.04 --name fpv-ar
python -m pip install numpy scipy opencv-python psutil
python -X utf8 ar.py open                                   # everything below in one window
python -X utf8 ar.py setup                                  # what is there, what is missing, what to do about it
python -X utf8 ar.py setup --build                          # builds our programs in WSL, every source by its fixed commit
python -X utf8 ar.py setup --grow                           # once, if you like: the room grows on your screen while you walk. NVIDIA card with 8 GB, about 8 GB to fetch
python -X utf8 ar.py scan ROOM --stature 1.75               # the map of your room: a walk with the drone in your hand, as long as you like, then 5 to 15 minutes of work for the PC
python -X utf8 ar.py look ROOM                              # that room in 3D: gates with the mouse, tracks, the true size by two clicks
python -X utf8 ar.py size ROOM                              # the same size in the drone's own pictures, with a tape measure
python -X utf8 ar.py tracks                                 # the tracks: ten of the RaceGOW home races, two made-up ones, and yours
python -X utf8 ar.py fly --no-map --recording FILE.far      # TRIAL, see above. A recording in place of the goggles
python -X utf8 ar.py fly --map ROOM --recording FILE.far    # with a map of the room: the gates hold better
python -X utf8 ar.py fly --map ROOM --recording FILE.far --view     # a 3D page beside it: the gates, and a drone at the places of the real one
```

**The room that grows on the screen** (`grow/`) shows what the drone has seen of the room and what not yet, while it is carried through it. It is for the eyes only: the gates stand on the map that is made after the walk. The network behind it is [LingBot-Map 2.0](https://github.com/Robbyant/lingbot-map-v2), not ours and **not for commercial use** (CC BY-NC 4.0); `setup --grow` says so, asks, and fetches it from its authors. Without it the scan works the same, only unseen.

**The size of the room.** One camera cannot know it: a small room seen from near and a big one seen from far give the same pictures. `ar.py scan` guesses it from your height when the pass shows the floor. `ar.py size ROOM` gets it right: measure two long things with a tape measure, such as two walls, click both ends of each in the pictures of your own drone, type the lengths. The two check each other, and the page says so when they do not agree. In our room, with a hand that misses by one point of the picture, two lengths of a metre and more that agree gave the size to 2 % in 95 of 100 cases.

**The tracks of [RaceGOW](https://racegow.com/)**, the whoop race that people all over the world build at home of pipes and fly for time: the ten newest from December 2025 to December 2026 are in `gates/racegow/`, with their true sizes, the order of the gates and a link to the page and the video of each. They are RaceGOW's designs; the files and the numbers in them are ours, worked out from what RaceGOW shows in public.

Without `--recording` it is for goggles: it starts the analog program by its own command, puts the layer beside it, starts the place program on the PC, and Ctrl+C takes all of it back, the gates first. `ar.py stop` does the same from another window, and after a crash.
**That part opens with the next version of the analog program:** it needs [Shramko Analog FPV Link](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases) v0.11.0-alpha or newer, the first that hands its pictures on. Look whether it is there; its zip goes in with `ar.py setup --analog FILE.zip`. The layer comes with `ar.py get layer`, or you build it: both are the cleared one, byte for byte.
Nothing has to be taken off for it: the analog program, Goggles Link and the gates live side by side. Only one of them uses the goggles at a time, `ar.py` looks whether they are free and says so when they are not, and afterwards they are as before. After the goggles have been switched on, the PC reaches them only once a [Shramko Goggles Link](https://github.com/AndriiShramko/shramko-goggles-link) that the analog program knows has opened the door: leave its installer in your Downloads folder, the rest goes by itself. The lens of your own camera needs no measuring: `ar.py scan` finds it in your pass through the room and keeps it. Until then `scan/lens-example.json` stands in, the lens of our drone.

`--view` opens <http://127.0.0.1:42483/>, for this PC only, in a window of its own that takes the strong graphics card of a laptop. In a browser you opened yourself the room may come in a lighter form; the page says so. The first time it fetches the viewer of PlayCanvas (MIT), each file checked by its SHA-256. Without a map the page shows the drone and its way, not the gates.

## See the drawing of the goggles on your own PC in five minutes

The gates as the goggles themselves draw them, in pictures. In Linux, or in WSL2 on Windows (Ubuntu 24.04 is what we used). No graphics card, no scan of a room. Only the first line, which installs the compiler, asks for the password of your Linux:

```bash
sudo apt-get install -y git python3 gcc libc6-dev
git clone https://github.com/AndriiShramko/shramko-analog-fpv-link
cd shramko-analog-fpv-link/ar-gates
bash tools/first_look.sh
```

It fetches [WhoopGates](https://github.com/Quintin-Online/tinkerglass-mod-whoopgates) at one fixed commit, builds the layer from the source that is also built for the goggles, makes up a flight through a drawn box of a room, and puts pictures into `data/first-look/`.
On a clean copy it took 34 s and drew 9 pictures (29.12.2026); in 0.7 % of the fields there was no gate. The place comes from a stand-in here, not from the video.

![A grey made-up room with a red, a pink and a violet gate over it](docs/media/first-look.jpg)

More to try without goggles, up to the whole chain: [docs/try-without-goggles.md](docs/try-without-goggles.md).

## How do virtual gates get into FPV goggles?

```mermaid
flowchart LR
  drone["analog drone<br/>5.8 GHz video"] --> rx["Goggles 3: receiver<br/>(Shramko Analog FPV Link)"]
  rx -->|live video, straight to the display| eye["what the pilot sees"]
  rx -->|small grey copies, 180 x 120| layer["layer on the goggles<br/>goggles/layer"]
  layer -->|USB cable| pc["PC: where is the camera?<br/>tracker/ and a scan of the room"]
  pc -->|place of the camera, or: not sure| layer
  layer -->|gates only| eye
```

1. There is a map of the room: out of a 3D scan (Gaussian splats, in true metres), out of a slow pass with the drone itself, or made on the way while the drone moves.
2. The goggles take in the drone's video with their own radio and pass small grey copies of it to a PC over the USB cable.
3. The PC compares them with the map (visual relocalization) and answers with the place of the camera, or says that it is not sure.
4. The layer on the goggles follows points in the video between two answers and draws the gates where they belong.
5. **The live video never goes through the PC.** Not sure of the place, or no answer in time: no gate.

| Folder | What it is |
|---|---|
| `goggles/layer/` | the program that draws the gates (C), its tests, and a stand-in for the PC |
| `goggles/c2d/`, `goggles/bench/` | drawing with the goggles' 2D engine (never run on goggles yet), and a bench of speed |
| `ar.py`, `ar.json`, `ar_mcp.py` | the one command for the PC, what it uses, and the same commands for an AI agent |
| `home/`, `live3d/` | the one window on the PC; the 3D page with the room, the gates, their editor and the drone |
| `app/` | the same with a window, and the engine of the flight without a map |
| `slam/`, `metres/` | the map out of the drone's own video, before the flight or during it, on [stella_vslam](https://github.com/stella-cv/stella_vslam); its size in metres |
| `grow/` | the room that grows on the 3D page while the drone is carried through it: LingBot-Map 2.0 run picture by picture on a card with 8 GB |
| `scan/`, `video/` | the place in such a map, on the processor alone; the map and the gates out of a pass (`scan/my_room.py`) |
| `gates/`, `screen/` | where gates stand, tracks (`gates/racegow/`: those of the RaceGOW home races); films of what the goggles would show |
| `record/` | records the small pictures of the goggles, and plays a recording as if it were the goggles |
| `tracker/` | the place in a 3D scan, with an NVIDIA card. Built on [ghostline](https://github.com/Saqoosha/ghostline) |
| `bridge/` | from the goggles' port on Windows to the place program in WSL |
| `chain/` | everything together on one PC, with a judge |
| `sim/`, `noise/`, `rooms/` | made-up flights, analog noise, real rooms as test places |
| `rich/`, `stand/` | how richer graphics could look; a real camera in front of a monitor as a test |
| `courses/` | a course written as a text file, checked on a PC; nothing draws from it yet ([docs/course-file.md](docs/course-file.md)) |
| `checks/`, `tools/` | the list of checks with their limits, and what looks after the tree |

## Where to start

- **Without code, two minutes:** [say what you would like to fly through](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/375) in your room, and with which drone, camera and goggles. In any language.
- **Without code, ten minutes and a Windows PC:** take [the sample room](#a-room-to-begin-with-no-goggles-no-drone), move the gates, and [say where you got stuck](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/422).
- **Without code, for the fun of it:** [build a race track with the mouse and send it](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/423); it comes into the list of the program with your name.
- **JavaScript, on the 3D page:** the editor of the gates (`live3d/web/gates.js`): what does the one of your favourite simulator have that ours lacks?
- **C, on the goggles:** gates that do not tremble in a quick turn (`goggles/layer/`). Ask in [#377](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/377) before you begin.
- **Python, on the PC:** no wrong gates in front of bare walls, and a surer start.
- **Scans:** a good map of a room from an ordinary phone or 360 film.

Open tasks: [the label `ar-gates`](https://github.com/AndriiShramko/shramko-analog-fpv-link/labels/ar-gates). How to change your own copy without sending anything: [docs/your-own-copy.md](docs/your-own-copy.md). How to send a change: [CONTRIBUTING.md](CONTRIBUTING.md).

## What would I need for the real thing?

- DJI Goggles 3. Tried only with firmware 01.00.1600.
- [Shramko Analog FPV Link](../README.md) in a version that hands its pictures on to other programs: v0.11.0-alpha or newer.
  The format of these pictures (`goggles/layer/tap.h`, the same bytes as `addon/src/far_tap.h` of the analog program) changes only together with the analog program; `tools/tap_same.py` compares the two.
- A small drone with an analog camera (NTSC), whose lens comes out of the pass through the room (`ar.py scan`). A lens measured off a flat screen close by is wrong for a room: ours was 1.65 times off that way.
- A Windows PC with WSL2. For the place in a 3D scan (`tracker/`) also an NVIDIA graphics card; `ar.py` does without one. Most times were measured on one RTX 4090, the others on an RTX 4070 with 12 GB. On 31 December the place program ran on a laptop; there are no times from it here yet.
- For a flight with a scan: a 3D scan of the room as Gaussian splats, with true sizes: [how to make one](https://gigasplat.flyreelstudio.eu). How a scan becomes a map: [docs/environment.md](docs/environment.md).

For code, checks, ideas and [the sample room](#a-room-to-begin-with-no-goggles-no-drone) you need none of it.

## What it does to the goggles, and how they get back

- Nothing is built in for good. Our programs lie in one folder, `/data/local/tmp/fpvar`, and are deleted from it.
- While gates are drawn, DJI's own AR service is off, because it uses the same layer of the screen. Our program notes how it was and puts it back when it ends. A second small program watches the first and does the same when it crashes.
- **Starting analog video the way we do it lifts a protection of the goggles' system (SELinux) until they are switched off.** Switching them off and on brings it back.
- If anything looks wrong: take the goggles off your head and switch them off with the power button. After the next start they are as before; files may be left in our folder, and they do nothing by themselves.

This was checked on one pair of goggles.

## Safety

- **Do not fly with it.** Propellers off: it is for a table and a drone in the hand. It does not know where your real walls, lamps and people are.
- For the day somebody does: A gate you see may stand wrong. Fly by the room, not by the gate. If the gates jump, land. Somebody stands beside you, sees the drone and can say stop.
- Not made, approved or supported by DJI. What you do to your goggles is at your own risk.
- A fault that could hurt somebody: [SECURITY.md](SECURITY.md), not a public issue.

## Questions

**Can I fly through virtual FPV gates at home today?** Not with this program yet. If you want gates on a screen today, a simulator is the way.

**Which goggles?** Tried on DJI Goggles 3, firmware 01.00.1600, only. Goggles 2, Goggles N3 and Integra: not tried.

**Does it work with a digital drone, such as DJI O4?** Not yet, and it is meant to: one game for analog, DJI's video and any other camera, not one program for each. Today it runs on analog video that the goggles receive through Shramko Analog FPV Link. Where another camera comes in, and what is open to take: [docs/one-game-many-cameras.md](docs/one-game-many-cameras.md).

**When can I install it?** The part on the PC today, see [the sample room](#a-room-to-begin-with-no-goggles-no-drone). For the part in the goggles we name no date. It is meant to become a part of [Shramko Goggles Link](https://github.com/AndriiShramko/shramko-goggles-link).

## Take this code into your own project

You are welcome to: as a mod, as a part of your own program, one file or a few lines of it, changed or not. You do not have to ask.
**The mark is already in the files and in what the program prints. Leave it, add the line below to your README, put `NOTICE` and `LICENSE` beside the code, say so when you change something, and keep it open.** The whole of it:

1. **Say where it comes from and who made it,** in your README and where your program tells about itself (`--version`, an "about" page or menu). You can copy this line:

   ```
   Based on Shramko FPV AR by Andrii Shramko - https://github.com/AndriiShramko/shramko-analog-fpv-link/tree/main/ar-gates
   ```

   `far_about()` in `goggles/layer/about.h` and `line()` in `about.py` give it to your program.
2. **Keep `NOTICE` and `LICENSE`** with the code, and the lines at the top of the files you take. Only a part of a file, or a port into another language? Then the line above, as a comment at the top of the new file. Something written anew from memory may count too.
3. **Say that you changed it, and when,** if you did: `Your Name, DATE` goes into `CHANGED_BY` in those two files, or into your README. Without a name: `others, DATE`.
4. **Keep it open:** the same licence, and the whole source for everybody who gets your program or uses it over a network.

Does an AI agent do it for you? The same as steps for it: [AGENTS.md](AGENTS.md#taking-this-code-into-another-project). It asks you before it writes your name. And `python -X utf8 tools/licence_note.py --carried YOUR_FOLDER` looks whether all is there and gives the text for what is missing; it only reads.

The attribution in the code and where your program tells about itself, `NOTICE` and `LICENSE`, saying that you changed it and when, and the open source are terms of the licence (`LICENSE`, and `NOTICE` by section 7). The line in your README and your name are what we ask you for. The people whose work we stand on are named in `NOTICE` too, and their names stay as well.

Want to talk about it, or build it together? Open an [issue](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues) whose title begins with `ar-gates:` and tell us about your project.

## Licence

Free and open source. In plain words: use it, change it, pass it on, earn money with it. If you give others a program with this code in it, or let them use it over a network, they must be able to get its whole source under the same licence. That is the GNU AGPL, version 3 or later (`LICENSE`).

It stands on the work of others, above all WhoopGates (Quintin-Online), ghostline (Saqoosha) and tinkerglass. Every one with author, licence and commit: [CREDITS.md](CREDITS.md). NVIDIA's closed libraries are in no package of ours; whoever runs the PC part fetches them from NVIDIA.

Made by [Andrii Shramko](https://github.com/AndriiShramko) together with AI agents.
