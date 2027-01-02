# The commands of Shramko FPV AR

One program, four commands. Our own window (`window.py`) calls the same ones, and so can Shramko Goggles Link. State: closed alpha, played against false goggles only; nothing of `app/` has met real ones.
The mode without a scan has more of them (`here`, `set`, `tracks`, `place`, `move`): `AROUND.md`.

```
python -X utf8 app/fpv_ar.py state [--follow --with PID]
python -X utf8 app/fpv_ar.py start --accept-risk [--with PID]
python -X utf8 app/fpv_ar.py stop [--landed | --gate-only]
python -X utf8 app/fpv_ar.py about
```

With each of them: `--json` (lines for a program; without it plain sentences), `--lang ru|en` (for the sentences), `--from-goggles-link` (below, "The lock"), `--folder` (our own notes, `%LOCALAPPDATA%/Shramko FPV AR`), `--parts` (`parts.json`).

| Command | What it does | When it returns |
|---|---|---|
| `state` | looks what is there and what goes on. Changes nothing, on the PC or on the goggles | at once, up to some seconds |
| `state --follow --with PID` | goes on telling every change, for a window. PID: the window's process | when that process has ended, or our engine has |
| `start --accept-risk` | checks, analog, layer, place program, first gate; on any failure the pilot is left with clean video, or everything is put back when there was none yet | when the gate stands, or when it is clear that it will not. About a minute and a half on the goggles, most of it analog (49 to 54 s in the eight visits of 29.12) |
| `stop` | the gate and the layer go at once. Analog goes too, unless a drone's picture still comes in: a pilot who flies sees by it. Then the answer is 7, and analog goes by itself when that picture ends | up to a minute |
| `stop --landed` | everything back, also while a drone's picture comes in. Only after a person has said that the drone is on the ground | up to a minute |
| `stop --gate-only` | the gate and the layer go, analog stays, `start` is possible again | some seconds |
| `about` | one JSON object: who made it, version, layer and its SHA-256, the analog package it needs, models, lock, folders | at once |

`--accept-risk` means: a person has read the sentence about the risk (`risk` in `words.py`) and agreed. It is handed on to the analog package.
`--with PID` at `start`: when that process ends, however it ends, the flight is over: the same as `stop`. Goggles Link gives its own number. Without it the flight goes on until `stop`.

## Exit codes (fixed)

| Code | `start` | `stop` | `state` |
|---|---|---|---|
| 0 | the gate stands | all is back, or nothing was on | nothing goes on, all is there, it can be started |
| 1 | it did not come up. The last lines say why. Clean video, or all is back | | |
| 2 | a word that does not go, or `--accept-risk` is missing. Nothing was done | the same | the same |
| 3 | something is missing (no goggles, another model, no map of the room, ...). Nothing reached the goggles | | something is missing |
| 4 | somebody else has the goggles, or a start already goes on | | somebody else has the goggles |
| 5 | STOP was pressed before the gate stood | | |
| 6 | it did not come up, and something is left on the goggles: the last line names it. Goggles off and on | the same | an earlier run broke off, something of ours is left: `stop` |
| 7 | | the gate is gone, analog stays because a drone's picture comes in | |
| 8 | the cable is out | the same: the gate goes by itself, the rest when the cable is back | the same |
| 9 | a fault of the program; it takes back what is its own | the same | |
| 10, 11, 12, 13 | | | 10 it starts, 11 it flies, 12 clean video, analog on, no gate, 13 it puts back |

## Lines for a window (`--json`)

One JSON object a line, UTF-8. Whatever is not known may be passed over.

| Line | What it says |
|---|---|
| `{"row": R, "is": I, "say": KEY, "with": {...}}` | one row. R: `goggles`, `analog`, `layer_file`, `card`, `room` (what is there), `checks`, `receiver`, `layer`, `place`, `gate` (the five steps). I: `ok`, `warn`, `bad`, `go` (at it), `hand` (the person has to do something), `off` |
| `{"state": S, "say": KEY, "with": {...}}` | S: `idle`, `starting`, `flying`, `clean`, `stopping`, `cable` |
| `{"ready": true}` | all rows of "what is there" are good |
| `{"live": true}` | a drone's picture comes in: ask "is the drone on the ground?" before `stop --landed` |
| `{"done": CODE, "for": ...}` | the last line of `start` and `stop`: the exit code |

KEY is a sentence in `words.py`, Russian and English, with places for what is in `with`. Two lines need the person: `receiver` with `receiver_pick` (pick ANALOG in the goggles) and `gate` with `gate_looking` (move the drone to the side).

## What it writes on the goggles and how that goes

| What | Where | How it goes |
|---|---|---|
| the layer, the lens, its logs, its stop file, its note about DJI's service | `/data/local/tmp/fpvar/`, eight names (`OURS` in `goggles.py`), about 140 kB | deleted by `stop`; before the next `start` nothing of it may be there |
| the property `dji.arhome_service`, 1 to 0 while a gate may be drawn | memory of the goggles | by the layer itself at its end, or by its own `--put-back`; at the latest when they are switched off. We never set it |
| a forward `tcp:42431` | adb on the PC, 127.0.0.1 only | taken off by `stop` |
| analog | whatever its own package writes for "try once" | only by the package's own `try` and `end` |

Nothing stays after power-off, nothing goes into the firmware, no reboot, no process of the goggles is ended by us. All that was said to the goggles, with time and answer: `runs/goggles-DATE.log` in our folder.
**When analog refuses its own end** (some versions do when the battery is low), `stop` answers 6 with its words: analog is then the only thing left, and it goes when the goggles are switched off.
**A crash or a pulled cable:** the gate goes in 0.15 s by the layer itself, the layer ends itself after 5 minutes without us. What is ours stands in `ours.json` before it is done; the next command of any kind but `state` reads it and puts it back.

## What it needs

- **Analog:** package `v0.11.0-alpha` or later, the first for everybody with the way out for the layer (`shramko-fpv-ar-tap`). With an earlier one `start` answers 3.
- **Model:** only DJI Goggles 3, `product:e3t_zv902`, asked of adb before anything else; the layer looks at the firmware itself (01.00.1600). Goggles 2, Integra and N3 get the answer 3 and are not touched. Two devices on USB: 3 as well.
- **PC:** Windows 10, an NVIDIA card with 4 GB free (the place program took 2.6), the distro `fpv-ar` of WSL with the place program, a map of the room. How a PC gets them: [docs/environment.md](../docs/environment.md). People who want to play take the package for Windows ([README](../README.md#start-in-one-minute)).

## The lock: never beside another picture

`goggles_lock` in `parts.json`. A folder: whoever makes it has the goggles (making a folder either works or not, two cannot both). In it a file `owner`, one line, who and since when. We make it at the beginning of `start`, before the first word to the goggles, and take it away when all is back; ours begins with `fpv-ar-app` and names the process (`pid N`). A lock of somebody else is never taken away, also not when its process is gone: who made it clears it. The analog package has a lock of its own in `%TEMP%` (`shramko-analog-goggles.lock`, by its `--lock`), it does not get in the way of this one.

What Goggles Link has to do for us:
1. hold the same lock while it shows a picture or installs something, and let go of it before it calls `start`;
2. call with `--from-goggles-link`. Without that word we do not start while a process `ShramkoGoggles...` runs at all, since versions without the lock cannot say whether they use the goggles;
3. not start its picture while the lock is there: code 10 to 13 of `state` says that it is us.

**Open, for the lead of Goggles Link:** where the lock lies on other people's PCs. Proposed: `%LOCALAPPDATA%/Shramko/goggles-lock`, the same for all three programs; it is one line in `parts.json`.
