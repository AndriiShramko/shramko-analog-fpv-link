# Our add-on to the TinkerGlass analog receiver

The receiver is the work of the TinkerGlass people:
[tinkerglass-mod-analog](https://github.com/tinkerglass-org/tinkerglass-mod-analog) (AGPL-3.0-or-later). We do not keep a
changed copy of it. This folder holds only what is ours, and one command puts it on top of their files. So a new version
of theirs, or a good change from somebody else's copy, can be taken in without redoing our work.

```bash
python addon/port.py --out DIR              # their pinned version with our add-on: a complete mod tree
python addon/port.py --out DIR --pristine   # the same version, untouched
```

`DIR` can stand in place of the original mod in a TinkerGlass build. Python 3.9+ and git are all it needs; the files are
fetched once and kept in `~/.cache/shramko-addon`.

## How it is built

| Part | What it is |
|---|---|
| `upstream.json` | The version we build on: repository, tag, commit and the git tree hash. The same for the platform's headers. |
| `borrowed/*.patch` | Changes from other copies of the receiver that TinkerGlass does not have yet. One file per change, with its author, source, commit and licence. None at present: v0.11.0 has all seven that we carried. |
| `seams.json` | Every place where we touch their code: an anchor and one line of ours after or before it, with the reason. And, as `capability`, what a feature opens to other programs: with `tap` one line about it goes into the list in their `mod.json`. |
| `src/` | Our code, in files of its own. |
| `port.py` | Puts the four together, in this order, and checks. |
| `build.py` | Compiles the result for the goggles without the TinkerGlass platform. |

The rules it keeps:

- **Nothing is guessed.** An anchor has to be there exactly once, as whole lines. If it is gone or there twice, the port
  stops, names the place and writes nothing.
- **Off means original.** Every line we put into their code is a macro or includes one of our headers. Without our features the macros are empty, and the
  programs are byte for byte the same as from untouched files. The test builds both and compares, with the borrowed changes on
  both sides and without them. `--features none --no-borrowed` gives the original.
- **Their files are checked.** The tree hash of what was downloaded has to be the pinned one.
- **One line per place.** If a change needs more than a line in their file, the code goes into `src/` and the line calls it.

Features (`--features tap,menu`, `all` or `none`; without the option those marked `default` in `seams.json`):

| Feature | What it does |
|---|---|
| `menu` | The channel menu stays usable during the ~13 s of a search. Upstream takes only BACK in that time. |
| `record` | When analog is left and DJI's recorder refuses to stop our recording, it is asked again for 5 s, or until somebody presses. Upstream asks once there, and the recording runs on into O4 (since v0.10.0 it tries a refused stop again, but only while analog is on and only one that another mod, two pushes of Back or its automatic recording asked for). |
| `tap` | Another program on the goggles can read each decoded field from shared memory. `src/far_tap.h` is the whole contract. It is a copy: the reader (Shramko FPV AR) owns the format, and the port stops when our copy differs from the noted hash. |
| `standalone` | `analog_view` without TinkerGlass on the goggles, as in release v0.4. Not for the mod. |

## Take a new TinkerGlass version

```bash
python addon/port.py --check --ref v0.12.0      # does it fit? prints what they changed around our lines
python addon/port.py --pin v0.12.0              # the same, and writes it into upstream.json when it fits
python -m pytest -q tests/test_addon.py         # compiles it, and compares "off" with the original
```

1. Read their changes first (`git diff` of the two versions). It is other people's code.
2. A tag or a branch goes by name, a commit by its full 40 characters.
3. `STOP: seam ...: its anchor is there no more` means they rewrote that place. Open their new file, find where the line
   belongs now, and change `anchor` in `seams.json`. If their code does what ours did, remove the seam and our file.
4. Read every "upstream changed the code around it", even when the port says OK. The line can stand in the right place and
   mean something else.
5. `borrowed/...: this version has it already`: its lines are in their files, delete ours. `STOP: ... taken back there` means the
   commit is in their history, but its lines are not in the files as they were. The port does not guess whether the fix is
   gone or only rewritten: read what they did after it. Then delete the file, or keep it, adapted when it no longer fits, with a
   line `Shramko-Again: <why>` in its head.
6. `WARNING: its mod.json asks for SDK ...`: newer headers are pinned by hand, under `sdk` in `upstream.json`. This prints the
   commit and the tree hash of a tag, a branch or a commit of the platform, and then its SDK version:

   ```bash
   git clone --filter=tree:0 --no-checkout https://github.com/tinkerglass-org/tinkerglass platform
   git -C platform log -1 --format="commit %H%ntree   %T" <tag, origin/branch or commit>
   git -C platform grep -h "define TG_SDK_VERSION" <the same> -- device/sdk/tg_contract.h
   ```

## Take a change from another copy

```bash
python addon/port.py --take <full commit> --repo https://github.com/<who>/<copy> --licence AGPL-3.0-or-later
python addon/port.py --check
```

This writes `borrowed/NNNN-<subject>.patch`. Read it, check that the licence is really the one in that repository, and add
the author to `CREDITS.md`. If the receiver lies in a subfolder there, add `--subdir mods/analog`. Licences that cannot be
combined with ours (GPL-2.0-only, none at all) are refused. A patch has to fit exactly. If it does not, look first whether it
builds on an earlier commit there, and take that one too: patches go in by their number. Only then adapt it: change the context,
keep the author, and say what you changed in a line `Shramko-Adapted: ...` in the head of the file.

A whole other copy can be tried too: `python addon/port.py --check --repo URL --ref BRANCH`. Before you compile one, read its
`mod.json`: the `cflags` in it go to your compiler as they are.

`--force` writes over an earlier result. It replaces only a folder with our `shramko-addon.json` in it, and all of that folder:
what you changed in it is lost.

## Add a change of our own

1. Code goes into a new file in `src/`, with the licence line, and into `files` in `seams.json`.
2. Each place in their files: one entry in `seams`, one line that ends with `/* shramko-addon: <id> */`, and `why`.
   Take an anchor that says what the place is, not one that merely happens to be unique today.
3. The line is a macro from one of our headers, empty when the feature is off.
4. Run the tests. `port.py` stops when a file in `src/` is not named, when no program builds it, or when nothing includes it.

## What to check afterwards

- `python -m pytest -q tests/test_addon.py tests/test_addon_tap.py`. The first compiles for the goggles (Android NDK r27d);
  the second runs the receiver on a made recording and needs Linux with gcc. What cannot run says so.
- `python -X utf8 -I tests/test_addon_lock.py`: which lanes of the receiver lock on the same signal, for the pinned version and, with
  `ADDON_OTHER_REF`, for a second one. CI runs it for the pin.
- On the goggles: a picture, a search, a recording, and stop. No test here touches a radio or a panel.

**Goggles N3.** v0.11.0 is for N3 firmware 01.00.1500 only, and the platform in `upstream.json` knows the N3 only as 01.00.0900. So
`--platform zv300` builds, but the result fits no N3 until TinkerGlass has released a platform with that firmware and we have moved
to it.
