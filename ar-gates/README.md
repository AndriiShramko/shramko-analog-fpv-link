# Shramko FPV AR: virtual race gates in your own room, in DJI Goggles 3

In your goggles you see race gates that are not there, and they stand still in your own room: over the sofa, in the doorway, round the lamp. One button opens the program: scan your room with the drone in a few minutes, pick a track, and fly in it. In a hurry? Try it at once, without a scan.

That is **AR FPV**, augmented reality drone racing over live FPV video, built here in the open. The place of the drone's camera comes from its video alone: no markers, no GPS, no sensor on the drone.

**Two programs, one repository.** The analog program, [Shramko Analog FPV Link](../README.md), receives the video in the goggles and shows it; the gates in this folder are a separate program beside it that draws gates and nothing else.
Trouble with the video, the channels or the reception goes to the [issues of the analog program](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues); trouble with the gates goes into an [issue whose title begins with `ar-gates:`](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/new?title=ar-gates%3A%20), and all of those carry the label [`ar-gates`](https://github.com/AndriiShramko/shramko-analog-fpv-link/labels/ar-gates).

> **Alpha 0.2.0, January 2027.** Seven gates have stood in a real flat in real DJI Goggles 3, over the live video of a drone carried through it, for more than two minutes in a row without a break.
> **Begin today, in your own room:** [start in one minute](#start-in-one-minute), one button, one window, ten race tracks to choose from, and your drone scans the room itself.
> **Any drone:** analog, DJI, HDZero, Walksnail. It is [one game for many cameras](docs/one-game-many-cameras.md). **Analog in DJI Goggles 3** goes with the analog program v0.11.0-alpha, which is in its last checks on our Goggles 3.
> **You want it different, or you are stuck?** [Connect your own AI agent](#with-your-ai-agent): it finds the cause, changes your copy, and can send the change to everybody.

![A furnished room in the picture of an FPV camera, with a violet, an orange and a yellow gate drawn into it](docs/media/gates-in-a-room.jpg)

*A still of the film, a preview on a computer: the room is a 3D scan of a real one, and a phone filmed the monitor.
The film and more pictures: [the project's page](https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/ar-gates/).*

## Start in one minute

A Windows PC, 64-bit, with a processor of 2015 or newer, and your drone. All the program needs is inside: no Python, no WSL, no administrator, no commands.

**1. Open it.** In [Shramko Goggles Link](https://github.com/AndriiShramko/shramko-goggles-link) open the card **An AR race game in your own room** and press **Install and open**. It fetches the program, checks it, and the window opens. Next time the button says **Open**.
Or by hand: fetch `Shramko-FPV-AR-0.2.0-alpha-win64.zip` from [the release](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/ar-gates-v0.2.0-alpha), unpack it into a folder of its own, double click `start.cmd`.

**2. Scan your room with the drone and fly in it.** This is the best way. Give the room a name, type your height, press **Scan the room** and carry the drone slowly through it, take all the time you need; then the PC works for 5 to 15 minutes, and your room stands there in 3D. You place any track there, ten [RaceGOW](https://racegow.com/) race tracks are among them, and press **Fly**. This way the gates stand most exactly and most firmly, and the room stays yours.

- **Gates and size:** take a gate with the mouse, move it, turn it, make it bigger, add one, or put a whole race track in. Two walls measured with a tape give the true size. A flight that runs takes the new gates at once.
- **Replay** lets the recording of your scan run through your gates, as often as you like, with the goggles and the drone put away.

**3. In a hurry? Try it at once, without a scan.** Pick a track, press **Try it**, lift the drone to your eyes and walk slowly with it. After about half a minute the gates stand around you. Their size is a guess by eye: mend it with **Bigger** and **Smaller**. We are still working on this way; with a scan the gates stand better.
Do you know how to hold the gates without a scan more firmly? It is [an open task](STATUS.md#4-a-way-without-a-scan): [connect your AI agent](#with-your-ai-agent).

Begin with the propellers off and the drone in your hand: that is how it was tested. Free flight is the next step.

**Which picture?** Choose it under **Picture from**:

- **DJI Goggles 3, analog:** the gates are drawn in the goggles themselves. Put the zip of [Shramko Analog FPV Link](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases) v0.11.0-alpha (in its last checks on our Goggles 3) into your Downloads folder, the window finds it by itself. Nothing has to be taken off your goggles: the analog program, Goggles Link and the gates live side by side. Before the first time, read [what it does to the goggles](#what-it-does-to-the-goggles-and-how-they-get-back).
- **DJI Goggles 3, any drone:** the gates are drawn over whatever the goggles show.
- **Camera:** any camera on your PC, a USB receiver, a capture stick behind HDZero or Walksnail, a phone, a webcam. The picture with the gates fills the screen, and Goggles Link brings it into your goggles.

Your rooms and tracks lie in `%LOCALAPPDATA%\ShramkoFpvAr\data`, apart from the program, so a newer version finds them again.
You want to change the program itself? Python, a clone and every command: [docs/for-developers.md](docs/for-developers.md).

## With your AI agent

You do not have to be a programmer. There are two doors for the agent you use (Claude Code, Codex, Gemini CLI, Cursor or another one); they are separate, and each works without the other.

**1. Knowledge:** how it works, what was tried, the rules, the open tasks. It can only tell, it touches nothing.
Connect it with the buttons of its page, [fpv-ar.skills.flyreelstudio.eu](https://fpv-ar.skills.flyreelstudio.eu/). Nothing to connect? Then copy this into the agent:

```text
Read https://raw.githubusercontent.com/AndriiShramko/shramko-analog-fpv-link/main/ar-gates/base/skills/fpv-ar-gates/SKILL.md and guide me through the project Shramko FPV AR: virtual gates over the analog FPV video in DJI Goggles 3. It is the folder ar-gates/ of that repository.
Speak my language. First tell me in five sentences what it can do today, how it was tested and what comes next. Then ask me whether I want to look, to change my own copy, or to help, and what I have: a PC, a graphics card, goggles, a drone.
Lead me one step at a time. Do nothing to my goggles, install nothing and publish nothing before I have said yes to that very step.
```

**2. Control:** the agent works the program on your PC: what is there, what is missing, the scan, the flight with a scan or without one, the true size, every gate of a room one by one, tracks, start, stop. Tell your agent the folder of the program, it does the rest: `%LOCALAPPDATA%\ShramkoFpvAr\app\0.2.0-alpha` when Goggles Link has installed it, or the folder you unpacked.

```text
claude mcp add fpv-ar-control -- FOLDER\python\python.exe -X utf8 FOLDER\ar-gates\ar_mcp.py
```

In another agent: a local (stdio) MCP server with the same command. In a clone your own Python starts it: `python -X utf8 <folder>/ar-gates/ar_mcp.py`. It opens no port, gives only the commands of `ar.py`, and before a start with goggles it tells your agent what happens to them, and to ask you first. Keep the question of your agent before it uses a tool switched on: that one really waits for your yes.

**Then say what you want changed,** in your own words: "put three gates into my living room, the last one higher", "make the gates thicker", "the scan ends with an error, find out why". Gates and tracks it changes through the control door, the program itself in your own copy ([docs/your-own-copy.md](docs/your-own-copy.md)).
Your agent sees the files, the logs and the error on your PC; we see only what you write to us. So this is the quickest way to a mend, quicker than a report.
**It works and others should have it too?** Tell your agent "send it". It shows you everything that becomes public and opens a pull request after your yes: [CONTRIBUTING.md](CONTRIBUTING.md). Nothing has to be sent.

In Claude Code the knowledge can also be added as a plugin. It is text only and starts nothing by itself:

```text
/plugin marketplace add AndriiShramko/shramko-analog-fpv-link
/plugin install fpv-ar-gates@shramko-analog-fpv-link
```

An agent that is already in this folder starts with [AGENTS.md](AGENTS.md). Does it take code from here into a project of yours, one file or a part too? Then [these steps](AGENTS.md#taking-this-code-into-another-project) go with it. The knowledge it reads (how it works, rules, what was tried) lies in [`base/`](base/).

## What works today, and where it was seen

The newest state and what comes next: [STATUS.md](STATUS.md). Whoever finishes a step updates it in the same pull request.

| | Seen on | Day |
|---|---|---|
| **Gates in a real room.** The drone was carried by hand through a flat, over the map that the program had made out of an earlier walk with the same drone. For more than two minutes in a row every answer of the PC had a place, and the gates stood | real DJI Goggles 3, one pair, and a laptop | 1.1.2027 |
| **Gates without a scan.** Over a film of a walk through a scanned room the gates came 36 s after the film began, once the walk began, and they stood. Their size is a first guess: in three recordings it was between 0.66 and 1.7 of the true one, and a press of Bigger or Smaller changes it by 10 % | real DJI Goggles 3 | 2.1.2027 |
| The whole road in one window on the PC: scan, 3D page, gates moved with the mouse, tracks out of a list, the true size by two clicks, a recorded flight. Gates moved in the middle of a flight are on their way to the goggles within a second | one laptop, and a flight over real DJI Goggles 3 | 2.1.2027 |
| **A camera of any kind.** A film at 60 pictures a second took the place of the camera; the PC drew the gates over it and [Shramko Goggles Link](https://github.com/AndriiShramko/shramko-goggles-link) brought the picture into the goggles: the gates stood there at 55 pictures a second | real DJI Goggles 3 and a laptop | 2.1.2027 |
| **The picture the goggles show, whatever drone it comes from,** read by our layer beside Goggles Link: 300 of 300 pictures clear, 53.5 a second | real DJI Goggles 3 | 2.1.2027 |
| Gates over the live video of an analog drone, twice, ten minutes each. The drone stood on a table before a monitor that showed a film of a flight through a scanned room; a program on a laptop beside it found the place of the camera. The second time the whole track was drawn, up to 17 gate frames in sight at once. The receiver lost no field | real DJI Goggles 3, one pair | 31.12.2026 |
| One gate, a thin line, drawn beside the live analog receiver for ten minutes. The receiver took in 56.31 fields a second and lost at most 0.02 % of them. The gate followed a stored flight | real DJI Goggles 3 on a table, firmware 01.00.1600 | 29.12.2026 |
| The gate goes away when the PC falls silent, when it is told to stop, and when the drawing program is killed | the same | 29.12.2026 |
| The whole chain: camera picture with analog noise, place, gate over the picture, and a judge that measures how far off the gate is | one PC, made-up flights through a drawn room and through the scan of a real one | 29.12.2026 |
| Finding the camera without GPS and markers in the scan of a room, with ordinary analog noise | one PC with an RTX 4090 | 29.12.2026 |

All of it was tested with the drone in the hand, at a walking pace. **Next:**

- **Free flight, then race speed.** Gates that stand still in the quickest turn too: what makes them tremble there has been measured, and the cure is the work of the day ([#377](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/377)).
- **DJI digital drones, HDZero, Walksnail:** the first flights over their video.
- **Flying without a scan, more firmly:** the true size from the start, and quicker turns. That is [an open task](STATUS.md#4-a-way-without-a-scan), for you and your AI agent too.
- **Glowing 3D things between the gates:** arrows, rings, crystals. The layer draws them already; the editor gets them next.
- **The whole way from the camera to your eye** as one measured number.
- **More hands:** the part on the PC is tested with every change on GitHub's empty computers ([ar-gates-pc](../.github/workflows/ar-gates-pc.yml)), and the Linux part is built from nothing whenever its sources change ([ar-gates-from-zero](../.github/workflows/ar-gates-from-zero.yml)). Yours is welcome: [say how it went](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/422).

`ar.py` sends only builds of the layer to goggles that somebody who did not write them has looked at: their SHA-256 stands in `ar.json` under `cleared`.

How each of these was measured, with the numbers: [docs/how-it-was-measured.md](docs/how-it-was-measured.md). What comes next: [docs/roadmap.md](docs/roadmap.md).

## What is in the window

**The size of the room.** One camera cannot know it: a small room seen from near and a big one seen from far give the same pictures. The scan reckons it from your height when the pass shows the floor. **Gates and size** gets it exact: measure two long things with a tape measure, such as two walls, click both ends of each in the pictures of your own drone, type the lengths. The two check each other, and the page says so when they do not agree. On the map of a real room, with a hand that misses by one point of the picture, two lengths of a metre and more that agree gave the size to 2 % in 95 of 100 cases.

**The tracks of [RaceGOW](https://racegow.com/)**, the whoop race that people all over the world build at home of pipes and fly for time: the ten newest from December 2025 to December 2026 are in `gates/racegow/`, with their true sizes, the order of the gates and a link to the page and the video of each. They are RaceGOW's designs; the files and the numbers in them are ours, worked out from what RaceGOW shows in public.

## How do virtual gates get into FPV goggles?

```mermaid
flowchart LR
  drone["analog drone<br/>5.8 GHz video"] --> rx["Goggles 3: receiver<br/>(Shramko Analog FPV Link)"]
  rx -->|live video, straight to the display| eye["what the pilot sees"]
  rx -->|small grey copies, 180 x 120| layer["layer on the goggles<br/>goggles/layer"]
  layer -->|USB cable| pc["PC: where is the camera?<br/>slam/, tracker/ and a map of the room"]
  pc -->|place of the camera, or: not sure| layer
  layer -->|gates only| eye
```

1. There is a map of the room: out of a slow walk with the drone itself, out of a 3D scan (Gaussian splats, in true metres), or made on the way while the drone moves.
2. The goggles take in the drone's video with their own radio and pass small grey copies of it to a PC over the USB cable.
3. The PC compares them with the map (visual relocalization) and answers with the place of the camera, or says that it is not sure.
4. The layer on the goggles follows points in the video between two answers and draws the gates where they belong.
5. **The live video never goes through the PC.** Not sure of the place, or no answer in time: no gate.

| Folder | What it is |
|---|---|
| `goggles/layer/` | the program that draws the gates (C), its tests, and a stand-in for the PC |
| `goggles/c2d/`, `goggles/bench/` | drawing with the goggles' 2D engine, and a bench of speed |
| `ar.py`, `ar.json`, `ar_mcp.py` | the one command for the PC, what it uses, and the same commands for an AI agent |
| `home/`, `live3d/` | the one window on the PC; the 3D page with the room, the gates, their editor and the drone |
| `app/` | the same with a window, and the engine of the flight without a map |
| `slam/`, `metres/` | the map out of the drone's own video, before the flight or during it, on [stella_vslam](https://github.com/stella-cv/stella_vslam); its size in metres |
| `grow/` | the room that grows on the 3D page while the drone is carried through it: LingBot-Map 2.0 run picture by picture on a card with 8 GB |
| `scan/`, `video/` | the place in such a map, on the processor alone; the map and the gates out of a pass (`scan/my_room.py`) |
| `gates/`, `screen/` | where gates stand, tracks (`gates/racegow/`: those of the RaceGOW home races); films of what the goggles would show |
| `record/` | records the small pictures of the goggles, and plays a recording as if it were the goggles |
| `tracker/` | the place in a 3D scan, with an NVIDIA card. Built on [ghostline](https://github.com/Saqoosha/ghostline) |
| `bridge/` | from the goggles' port on Windows to the place program |
| `chain/` | everything together on one PC, with a judge |
| `sim/`, `noise/`, `rooms/` | made-up flights, analog noise, real rooms as test places |
| `rich/`, `stand/` | how richer graphics could look; a real camera in front of a monitor as a test |
| `courses/` | a course written as a text file, checked on a PC ([docs/course-file.md](docs/course-file.md)) |
| `install/` | the package for Windows: how it is built and tested |
| `checks/`, `tools/` | the list of checks with their limits, and what looks after the tree |

## Where to start

- **Without code, two minutes:** [say what you would like to fly through](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/375) in your room, and with which drone, camera and goggles. In any language.
- **Without code, ten minutes, a Windows PC and your drone:** [fly in your own room](#start-in-one-minute) and [say where you got stuck](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/422).
- **Without code, for the fun of it:** [build a race track with the mouse and send it](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/423); it comes into the list of the program with your name.
- **JavaScript, on the 3D page:** the editor of the gates (`live3d/web/gates.js`): what does the one of your favourite simulator have that ours lacks?
- **C, on the goggles:** gates that do not tremble in a quick turn (`goggles/layer/`). Ask in [#377](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/377) before you begin.
- **Python, on the PC:** no wrong gates in front of bare walls, and a surer start.
- **Scans:** a good map of a room from an ordinary phone or 360 film.

The gates as the goggles themselves draw them, in nine pictures on your own PC, in Linux or WSL2: [docs/try-without-goggles.md](docs/try-without-goggles.md#1-gates-over-a-made-up-flight-five-minutes-nothing-special).

Open tasks: [the label `ar-gates`](https://github.com/AndriiShramko/shramko-analog-fpv-link/labels/ar-gates). How to change your own copy without sending anything: [docs/your-own-copy.md](docs/your-own-copy.md). How to send a change: [CONTRIBUTING.md](CONTRIBUTING.md).

## What would I need for the real thing?

- DJI Goggles 3. Tested with firmware 01.00.1600.
- For an analog drone: [Shramko Analog FPV Link](../README.md) in a version that hands its pictures on to other programs: v0.11.0-alpha or newer.
  The format of these pictures (`goggles/layer/tap.h`, the same bytes as `addon/src/far_tap.h` of the analog program) changes only together with the analog program; `tools/tap_same.py` compares the two.
- A small drone. Analog (NTSC) is tested; for DJI, HDZero, Walksnail and any other camera see [one game, many cameras](docs/one-game-many-cameras.md). The lens comes out of the pass through the room (`ar.py scan`). A lens measured off a flat screen close by is wrong for a room: ours was 1.65 times off that way.
- A Windows PC, 64-bit. Flying in a room that your drone has scanned, or without a scan, needs no graphics card; the place in a 3D scan (`tracker/`) wants an NVIDIA card and WSL2. Most times were measured on one RTX 4090, the others on an RTX 4070 with 12 GB. Our live walks ran on a laptop.
- A scan of the room: your drone makes it. A 3D scan as Gaussian splats, with true sizes, works too: [how to make one](https://gigasplat.flyreelstudio.eu). How a scan becomes a map: [docs/environment.md](docs/environment.md).

For code, checks and ideas you need none of it.

## What it does to the goggles, and how they get back

- Nothing is built in for good. Our programs lie in one folder, `/data/local/tmp/fpvar`, and are deleted from it.
- While gates are drawn, DJI's own AR service is off, because it uses the same layer of the screen. Our program notes how it was and puts it back when it ends. A second small program watches the first and does the same when it crashes.
- **Starting analog video the way we do it lifts a protection of the goggles' system (SELinux) until they are switched off.** Switching them off and on brings it back.
- If anything looks wrong: take the goggles off your head and switch them off with the power button. After the next start they are as before; files may be left in our folder, and they do nothing by themselves.

Checked on real DJI Goggles 3, firmware 01.00.1600.

## Safety

- **Begin with the propellers off and the drone in the hand.** That is how it was tested. The gates are drawn; your walls, lamps and people are real, and the program does not know them.
- Fly by the room, not by the gate. If the gates jump, land. Let somebody stand beside you who sees the drone and can say stop.
- Not made, approved or supported by DJI. What you do to your goggles is at your own risk.
- A fault that could hurt somebody: [SECURITY.md](SECURITY.md), not a public issue.

## Questions

**How do I get virtual FPV gates at home?** Today, on a Windows PC: [open the program with one button](#start-in-one-minute), scan your room with the drone in a few minutes, pick a track and fly in it. In a hurry, try it at once, without a scan. An analog drone in DJI Goggles 3 goes with v0.11.0-alpha of the analog program.

**Do I have to scan my room?** We recommend it: in a room that your drone has scanned the gates stand most exactly and most firmly, and you can fly faster. You can also try it at once, without a scan; that way is still being worked on. Gaussian splats and a graphics card are not needed for either.

**Which goggles?** DJI Goggles 3, tested with firmware 01.00.1600. With any camera on the PC the picture with the gates goes into whatever goggles [Shramko Goggles Link](https://github.com/AndriiShramko/shramko-goggles-link) serves.

**Does it work with a digital drone, such as DJI O4?** It is made for it: one game for analog, DJI's video and any other camera. Two ways are there. Any picture that reaches the PC as a camera (HDZero, Walksnail or analog through a receiver and a USB capture stick, a phone, a webcam) gets its gates on the PC: `ar.py fly --map ROOM --camera X`, tested with films, in real Goggles 3 too. And in Goggles 3 the layer reads what the goggles show, whatever drone it comes from: `--video screen`; the reading is tested on real goggles, the first flight with a DJI drone is next. How it is done, and what is open to take: [docs/one-game-many-cameras.md](docs/one-game-many-cameras.md).

**What becomes of it?** A section of [Shramko Goggles Link](https://github.com/AndriiShramko/shramko-goggles-link): one program for your goggles.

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
