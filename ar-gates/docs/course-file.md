# The course file

A course is a text file in [TOML](https://toml.io) that says which gates there are, where they stand and in which order they are flown. An example with a cube: [courses/example.toml](../courses/example.toml).

**What it can do today:** it can be written, read, passed on and checked. No program here turns it into gates yet. The layer draws the three nearest gates at most, on goggles only one has been drawn in its place so far ([#377](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/377)), and nothing draws a cube. So a file may say more than can be shown. Not for flight.

```bash
python -X utf8 tools/course_check.py courses/example.toml
```

It lists every fault in one run: which gate, which field, what stands there, what is allowed. Exit 0: good, 1: faults, 2: it cannot be read. It needs Python 3.11 or newer and nothing else.

## Where is up, where is left

Lengths are metres, angles are degrees. **The floor is at y = 0 and y points up**, as in the map of a scanned room ([environment.md](environment.md)). The made-up rooms, and the list of gates in [try-without-goggles.md](try-without-goggles.md), have y pointing down: do not copy numbers from one into the other.

`turn` is the way the pilot looks when he flies in: 0 along z, 90 along x. **Seen by a pilot who looks along z, x is on his left.** So a larger turn is a turn to the left. From above:

```text
              z (turn 0)
              ^
              |
x (turn 90) <-+-> turn 270
```

## The file

| Field | What |
|---|---|
| `version` | `1` |
| `name` | the name of the course |
| `[[gate]]` | one block for each gate, 1 to 64 of them |
| `[lap]` | the way through them |

## A gate

| Field | What |
|---|---|
| `number` | a whole number from 1; each only once |
| `name` | a name, if it has one |
| `shape` | `square`, `ring`, `arch`, `pole` or `cube` |
| `place` | `[x, y, z]` of its middle, each from -100 to 100. So y is half the height for a gate that stands on the floor |
| `turn` | from -360 to 360 |
| `size` | `[width, height]` of the opening, for a cube `[width, height, depth]`; each from 0.05 to 20 |

No gate may reach below the floor. In a home with several storeys, 0 is the lowest floor of the course. A pole has only a height; its width has to be there and is not drawn.

## The sides of a cube

`front`, `back`, `left`, `right`, `top`, `bottom`. **The front is the side a pilot meets who flies the way `turn` says**; the others are as he sees them. They turn with the cube. A pilot who comes in at the front of a cube with `turn = 30` flies on in this direction:

| `out` | Direction |
|---|---|
| `back` | 30, straight on |
| `left` | 120 |
| `right` | -60, the same as 300 |

## The order

```toml
[lap]
order = [
  { gate = 1 },
  { gate = 2, in = "front", out = "right" },
  { gate = 3 },
]
```

A gate may come more than once. For a cube each step says `in` and `out`, two different sides; for the other shapes neither. A gate that is not in the order is allowed.

A field with a name that is not on this page is a fault, so that a slip like `shpae` is not passed over.
