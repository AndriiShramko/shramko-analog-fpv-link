# Your own copy: change it for yourself

For the AI agent of a person who wants to look, try, or change something **on their own PC**. Nothing has to be sent to anybody. No fork, no account. All paths count from the folder `ar-gates/`.

Tell the person first: this is in development and not for flight; a change is a try and may not work; the original stays as it is and one command brings it back.

## Take it

```bash
git clone https://github.com/AndriiShramko/shramko-analog-fpv-link
cd shramko-analog-fpv-link/ar-gates
git switch -c my-copy
bash tools/first_look.sh          # Linux or WSL2: works before you change anything?
```

What is needed for more than that: [try-without-goggles.md](try-without-goggles.md).

## Change it

1. **Say in one sentence what should be different**, and how one will see it: a picture of `first_look.sh`, or a number of a check.
2. Find the place: [the map of the code](../base/skills/fpv-ar-gates/references/code-map.md).
3. Change as little as possible.
4. Look again. Pictures: `bash tools/first_look.sh`. The layer: the checks that name your file, `python -X utf8 checks/run.py --for goggles/layer/tube.c --kind edit` (root, in WSL).
5. `git commit -am "what is different"`. So every step can be taken back.

Easy to begin with:

| Wish | Where |
|---|---|
| gates of another size, place or colour | `data/first-look/flight/course.txt`: one line a gate, see [try-without-goggles.md](try-without-goggles.md) |
| a thicker or thinner line, more or less glow | `goggles/layer/tube.c`, and `--glow` of the layer |
| another shape of gate | `goggles/layer/gates.c` |
| stricter or softer about "not sure of the place" | `tracker/sure.py`, the numbers at its top; `tracker/test_sure.py` |

**Leave these as they are,** also in your own copy, if goggles are ever to see it: the watcher and the clean end (`guard.c`, `main.c`), the limit after which gates vanish without an answer (`FAR_HOLD_MS`), and the rule that no gate is drawn from an unsure place. They are what keeps a wrong picture away from a pilot's eyes.

## Back to the original, or to a newer one

```bash
git switch main && git pull                       # the original as it is today
git switch my-copy && git merge main              # your changes on top of the newest one
```

## Share it, only if the person wants to

[CONTRIBUTING.md](../CONTRIBUTING.md). Under the AGPL a changed copy that is given to others, or offered over a network, has to come with its source.
