# Would you like to change something here?

Thank you. This is a young open project, and one person decides what goes in. You may also just change your own copy and send nothing: [docs/your-own-copy.md](docs/your-own-copy.md).

This page is for the folder `ar-gates/`. For the analog program around it there is [another one](../CONTRIBUTING.md).

**You work with an AI agent?** Good, so do we. Give it [base/skills/fpv-ar-gates/SKILL.md](base/skills/fpv-ar-gates/SKILL.md); it leads you. What else it needs to know is in [`base/`](base/).

## Ways to help

- **Something does not work, or you want it otherwise? Connect your own AI agent first:** [two minutes](https://fpv-ar.skills.flyreelstudio.eu/en/#connect). It gets our knowledge of this project, sees your files and your error, and mends it on your PC. When it works, ask it to send the change here: that makes you a contributor, by name.
- **No code:** three things, each has its own place: [say what you would like to fly through](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/375), with your room, drone, camera and goggles; [fly in your own room and say where you got stuck](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/422), with a Windows PC and your drone; [build a race track](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/423) with the mouse. A fault: an [issue whose title begins with `ar-gates:`](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/new?title=ar-gates%3A%20), with what you did and what you saw.
- **A test on your PC:** run a part of it and write down what came out, also when it failed. Card, driver, Windows or Linux, the command, its last lines.
- **Your camera:** analog, DJI or any other, it is one game with one place where a picture comes in. What a new one has to deliver, and how to test it without goggles: [docs/one-game-many-cameras.md](docs/one-game-many-cameras.md).
- **Code:** take an [open task](https://github.com/AndriiShramko/shramko-analog-fpv-link/labels/ar-gates), say in it that you are at it, and ask when something is unclear. For a large change of your own please open an issue first.

You need no goggles for most of it. Nobody expects you to try something on yours.

## What a change has to bring

- **One thing in one pull request,** and what you saw before and after it: numbers, a picture, the output of a check.
- **Only files in `ar-gates/`,** and a title that begins with `ar-gates:`. The repository asks for `git commit -s` in every commit, and its own scanner looks at each pull request: `python -X utf8 -I security/scan_contribution.py` from the root ends with `0 BLOCK`.
- `goggles/layer/tap.h` is the contract with the analog program. It changes only together with `addon/src/far_tap.h`, in a word with its maintainer; `python -X utf8 tools/tap_same.py` compares them.
- **A check that fails without your change.** `checks/list.jsonl` holds them, `python -X utf8 checks/run.py --only NAME` runs one.
- **Your code comes in under the GNU AGPL, version 3 or later,** like the rest. A new source file says so in its first lines: `python -X utf8 tools/licence_note.py --write` puts the lines there. They name the project and Andrii Shramko; after that add a line with your own name above them, if you like: `SPDX-FileCopyrightText: 2026 Your Name`. Is the file all yours? Then write `(the project; this file was written by YOUR NAME)` behind the line with Andrii Shramko's name; the script leaves that there. An agent asks its person first which name may stand there.
- Code from another project only when its licence allows that together with the AGPL. It keeps its own notice, and `CREDITS.md` gets a line: project, author, licence, commit, what was taken.
- Nothing is fetched without a fixed version and a SHA-256. No ready-made programs, no scans, no films in the repository.
- `python -X utf8 tools/open_check.py --stay` ends with `open_left 0`. It looks for names in folders, serial numbers, keys and the like. Please look with your own eyes too: pictures of a home, a face, an address.
- A number in a text is a number a command printed, with the PC it ran on.

## What we do not take

- Anything that builds itself into the goggles for good, changes DJI's files, or opens the goggles or the PC to the network.
- Anything that changes goggles without asking the person in front of it.
- Code that is not for commercial use, or without a licence. Some well-known programs of this field are among them: the list is at the end of the table in `CREDITS.md`.
- Files of DJI.

## If you test changes of other people

**Read a pull request before you run anything of it.** `checks/run.py` runs what `checks/list.jsonl` says, as shell commands on your PC. A stranger's branch may have changed both.

## Something that could hurt people or their devices

Please not in a public issue: [SECURITY.md](SECURITY.md).
