# Shramko FPV AR: virtual race gates in your own room, in DJI Goggles 3

You fly a small analog drone at home. In your goggles you see gates that are not there, and they stand still in the real room.
That is what is being built here, in the open: **AR FPV**, augmented reality drone racing over live analog FPV video. The place of the drone's camera comes from its video alone: no markers, no GPS, no sensor on the drone.

**Two programs, one repository.** The analog program, [Shramko Analog FPV Link](../README.md), receives the video in the goggles and shows it; the gates in this folder are a separate program beside it that draws gates and nothing else.
Trouble with the video, the channels or the reception goes to the [issues of the analog program](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues); trouble with the gates goes into an [issue whose title begins with `ar-gates:`](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/new?title=ar-gates%3A%20), and all of those carry the label [`ar-gates`](https://github.com/AndriiShramko/shramko-analog-fpv-link/labels/ar-gates).

> **In development, 31 December 2026. Not for flight.** Nobody has flown with it, and nobody should yet. There is nothing to install. The parts work and have their tests, but there is no ready package. On 31 December gates were drawn in real goggles over the video of a live drone for the first time: the drone stood on a table, and the gates jumped. You can read it, run parts of it on a PC in a few minutes, change it, and help.

![A furnished room in the picture of an FPV camera, with a violet, an orange and a yellow gate drawn into it](docs/media/gates-in-a-room.jpg)

*A still of the film. It is a preview on a computer: the room is a 3D scan of a real one, flight and camera picture are computed, and a phone filmed the monitor. In the goggles it does not look like this yet: a whole track is drawn there over live video, but the gates jump (31 December 2026).
The film and more pictures: [the project's page](https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/ar-gates/).*

## Work on it with your own AI agent

You do not have to be a programmer. Copy this into the agent you use (Claude Code, Codex, Gemini CLI, Cursor or another one that can open an address):

```text
Read https://raw.githubusercontent.com/AndriiShramko/shramko-analog-fpv-link/main/ar-gates/base/skills/fpv-ar-gates/SKILL.md and guide me through the project Shramko FPV AR: virtual gates over the analog FPV video in DJI Goggles 3. It is the folder ar-gates/ of that repository.
Speak my language. First tell me in five sentences what it can do today and what it cannot. Then ask me whether I want to look, to change my own copy, or to help, and what I have: a PC, a graphics card, goggles, a drone.
Lead me one step at a time. Do nothing to my goggles, install nothing and publish nothing before I have said yes to that very step.
```

In Claude Code the same knowledge can also be added as a plugin. It is text only and starts nothing by itself:

```text
/plugin marketplace add AndriiShramko/shramko-analog-fpv-link
/plugin install fpv-ar-gates@shramko-analog-fpv-link
```

An agent that is already in this folder starts with [AGENTS.md](AGENTS.md). Does it take code from here into a project of yours, one file or a part too? Then [these steps](AGENTS.md#taking-this-code-into-another-project) go with it. The knowledge it reads (how it works, rules, what did not work) lies in [`base/`](base/).

## What works today, and where it was seen

The newest state, what failed and what comes next: [STATUS.md](STATUS.md). Whoever finishes a step updates it in the same pull request.

| | Seen on | Day |
|---|---|---|
| Gates over the live video of an analog drone, twice, ten minutes each. The drone stood on a table before a monitor that showed a film of a flight through a scanned room; a program on a laptop beside it found the place of the camera. The second time the whole track was drawn, up to 17 gate frames in sight at once. The receiver lost no field. **But the gates jump,** see below | real DJI Goggles 3, one pair | 31.12.2026 |
| One gate, a thin line, drawn beside the live analog receiver for ten minutes. The receiver took in 56.31 fields a second and lost at most 0.02 % of them. The gate followed a stored flight, not a live drone | real DJI Goggles 3 on a table, nobody wearing them; one pair, firmware 01.00.1600 | 29.12.2026 |
| The gate goes away when the PC falls silent, when it is told to stop, and when the drawing program is killed | the same | 29.12.2026 |
| The whole chain: camera picture with analog noise, place, gate over the picture, and a judge that measures how far off the gate is | one PC, made-up flights through a drawn room and through the scan of a real one | 29.12.2026 |
| Finding the camera without GPS and markers in the scan of a room, with ordinary analog noise | one PC with an RTX 4090 | 29.12.2026 |

**Not proven, or not there:**

- **Nobody has flown with gates, and no gate has stood in a real room.** So far the drone has only stood before a monitor.
- **The gates jump over live video,** in all directions, worst when the picture turns. They are carried from one field to the next by about 19 points followed in a small copy of the picture, and each of those is off by about half a small pixel. A steadier way is being built and is not in the goggles yet. At three times the speed even that is not good enough so far.
- 3D things with faces and light are drawn too, but their look changes from second to second, because the time for drawing runs out.
- **The program that drew this on 31 December is newer than the code in this folder, and it is not here yet.** The one here (`far-layer-9`) draws three gates at most.
- It needs a scan (a map) of the room beforehand. It does not learn a room by itself, and you have to choose the right map yourself.
- What the live video does when our program breaks off beside it is not tested to the end: in one reading the counter of the video stood behind by up to 1.07 s. That is one reason not to fly.
- With the code in this folder gates can have holes over bright edges, and in the middle of the picture they are left out on purpose.
- Close to a bare wall a wrong gate can flash up for a moment.
- How long the whole way takes, from the drone's camera to your eye, has not been measured. So we give no number.
- One PC, one laptop, one pair of goggles: ours. The part on the PC also ran on the PC of one tester.

How each of these was measured, with the numbers and what failed: [docs/how-it-was-measured.md](docs/how-it-was-measured.md). What comes next: [docs/roadmap.md](docs/roadmap.md).

## See gates on your own PC in five minutes, no goggles and no drone

In Linux, or in WSL2 on Windows (Ubuntu 24.04 is what we used). No graphics card, no scan of a room, no root:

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

1. Before a flight there is a 3D scan of the room (Gaussian splats, in true metres) and a file that says where the gates stand.
2. The goggles take in the drone's video with their own radio and pass small grey copies of it to a PC over the USB cable.
3. The PC compares them with the scan (visual relocalization) and answers with the place of the camera, or says that it is not sure.
4. The layer on the goggles follows points in the video between two answers and draws the gates where they belong.
5. **The live video never goes through the PC.** Not sure of the place, or no answer in time: no gate.

| Folder | What it is |
|---|---|
| `goggles/layer/` | the program that draws the gates (C), its tests, and a stand-in for the PC |
| `goggles/c2d/`, `goggles/bench/` | drawing with the goggles' 2D engine (never run on goggles yet), and a bench of speed |
| `tracker/` | the PC side: where is the camera? Built on [ghostline](https://github.com/Saqoosha/ghostline) |
| `bridge/` | from the goggles' port on Windows to the place program in WSL |
| `chain/` | everything together on one PC, with a judge |
| `sim/`, `noise/`, `rooms/` | made-up flights, analog noise, real rooms as test places |
| `rich/`, `stand/` | how richer graphics could look; a real camera in front of a monitor as a test |
| `courses/` | a course written as a text file, checked on a PC; nothing draws from it yet ([docs/course-file.md](docs/course-file.md)) |
| `checks/`, `tools/` | the list of checks with their limits, and what looks after the tree |

## Where to start

- **Without code:** tell us what you would like to fly through in your room, and which drone, camera and goggles you have.
- **With an NVIDIA card smaller than an RTX 4070, or an older one:** try the PC part and write down how it goes.
- **C, on the goggles:** no holes over bright edges. Ask in [#377](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/377) before you begin: a newer layer, which draws a whole track, is not in this folder yet.
- **Python, on the PC:** no wrong gates in front of bare walls, and a surer start.
- **Scans:** a good map of a room from an ordinary phone or 360 film.

Open tasks: [the label `ar-gates`](https://github.com/AndriiShramko/shramko-analog-fpv-link/labels/ar-gates). How to change your own copy without sending anything: [docs/your-own-copy.md](docs/your-own-copy.md). How to send a change: [CONTRIBUTING.md](CONTRIBUTING.md).

## What would I need for the real thing?

- DJI Goggles 3. Tried only with firmware 01.00.1600.
- [Shramko Analog FPV Link](../README.md) in a version that hands its pictures on to other programs. No such version for the goggles is out yet.
  The format of these pictures (`goggles/layer/tap.h`, the same bytes as `addon/src/far_tap.h` of the analog program) changes only together with the analog program; `tools/tap_same.py` compares the two.
- A small drone with an analog camera (NTSC), whose lens was measured once with a printed board.
- A Windows PC with WSL2 and an NVIDIA graphics card. Most times were measured on one RTX 4090, the others on an RTX 4070 with 12 GB. On 31 December the place program ran on a laptop; there are no times from it here yet.
- A 3D scan of the room as Gaussian splats, with true sizes: [how to make one](https://gigasplat.flyreelstudio.eu). How a scan becomes a map: [docs/environment.md](docs/environment.md).

For code, checks and ideas you need none of it.

## What it does to the goggles, and how they get back

- Nothing is built in for good. Our programs lie in one folder, `/data/local/tmp/fpvar`, and are deleted from it.
- While gates are drawn, DJI's own AR service is off, because it uses the same layer of the screen. Our program notes how it was and puts it back when it ends. A second small program watches the first and does the same when it crashes.
- **Starting analog video the way we do it lifts a protection of the goggles' system (SELinux) until they are switched off.** Switching them off and on brings it back.
- If anything looks wrong: take the goggles off your head and switch them off with the power button. After the next start they are as before; files may be left in our folder, and they do nothing by themselves.

This was checked on one pair of goggles.

## Safety

- **Do not fly with it.** It does not know where your real walls, lamps and people are.
- For the day somebody does: A gate you see may stand wrong. Fly by the room, not by the gate. If the gates jump, land. Somebody stands beside you, sees the drone and can say stop.
- Not made, approved or supported by DJI. What you do to your goggles is at your own risk.
- A fault that could hurt somebody: [SECURITY.md](SECURITY.md), not a public issue.

## Questions

**Can I fly through virtual FPV gates at home today?** Not with this program yet. If you want gates on a screen today, a simulator is the way.

**Which goggles?** Tried on DJI Goggles 3, firmware 01.00.1600, only. Goggles 2, Goggles N3 and Integra: not tried.

**Does it work with a digital drone, such as DJI O4?** No. It works on analog video that the goggles receive through Shramko Analog FPV Link.

**When can I install it?** We name no date. It is meant to become a part of [Shramko Goggles Link](https://github.com/AndriiShramko/shramko-goggles-link).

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
