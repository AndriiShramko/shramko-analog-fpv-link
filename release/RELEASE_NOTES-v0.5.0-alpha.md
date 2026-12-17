**Analog in DJI Goggles 3's own menu: ANALOG next to your O4 in *Select Aircraft*.** Firmware **01.00.1600** only.
Alpha, bench only, never to fly.

`analog-v0.5.0-alpha.zip` — sha256 `06f313e24e2e4e1b84d768f5bd36ff1cc0d2a91a281eb067406d7d1056c11c9d`

### Two modes
- **Temporary (`try`, then `end`): gone after power-off.** tinkerglass is loaded into a RAM disk only. ANALOG shows in
  *Select Aircraft* until you switch the goggles off; after that nothing of it runs or starts again.
- **Permanent (`install`, then `remove`): stays in the goggles.** ANALOG is in *Select Aircraft* after every power-on,
  and you need no PC after the install. Pick ANALOG or your O4 in *Status > Switch*.

On firmware 01.00.1400, use [v0.4.1](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.4.1-alpha)
from a PC; this release does not ask you to update.

### Checked on real goggles
DJI Goggles 3, firmware 01.00.1600, 13 December. The proof is frames read from the goggles' display and adb reads,
not camera shots.
- **Permanent across a power-off and on:** Permanent installed with this package, then a real power-off and on: it started by itself (status `on_at_power_on`, start file present, SELinux permissive, adb there without service mode). `remove` on that boot deleted the start file and `/data/tinkerglass`; the start files were stock again. The version that was running stays in `/vendor/tinkerglass` with no start file until the next power-off (it never starts again), and until then `try` and `install` refuse, as they should.
- **Drone test, Permanent:** *Status > Switch > ANALOG* found the drone on R1 5658 MHz and showed its picture.
  Picking O4 Air Unit Pro brought the digital link back.
- **Temporary across a power-off:** nothing of it ran or started, and the start files were stock.
- **Refusals:** each of these was refused and changed nothing:
  - install over a running `try`;
  - `try`, `end` and install over Permanent.
- **After `remove`:** the start files were byte-equal to stock, nothing was mounted, and no tinkerglass folders were
  left.

### Safety
- Nothing is written to `/system`, the bootloader or the radio firmware, and nothing reboots the goggles.
- Every write on the goggles is done by tinkerglass' own `tgd`, from the pinned, unmodified bundle (commit `f5042f0`).
  Any other file is refused.
- `install` runs only on clean goggles. It first takes a SHA-256 copy of the two start files, on the goggles and on
  the PC.
- `remove`, `end` and `boot-off` work on any firmware, and the removal checks the start files every time.
- SELinux is set to permissive until power-off. With Permanent, tinkerglass sets it again at every power-on it starts
  at, until `boot-off` or `remove`.
- Tapping BACK during power-on to skip tinkerglass is in tinkerglass' code, but it was not tried here.

### Not yet
- Latency is not measured.
- One pair of goggles.
- The in-app panel is in Shramko Goggles Link
  [PR #344](https://github.com/AndriiShramko/shramko-goggles-link/pull/344) (not released yet); this zip runs the
  same code from Git Bash.

### Run it
Unzip, open Git Bash in `analog-v0.5.0-alpha/v0.5`, read
[README](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.5.0-alpha/release/v0.5/README.md), then:

```bash
bash analog_menu.sh status
bash analog_menu.sh install --accept-risk     # or: try --accept-risk
```

tinkerglass is by Zuim with its analog mod by MacieGx (AGPL-3.0-or-later), based on toolya (https://toolya.dev) and
natartos by grom-labs. The zip carries the bundle, its licence and notice, and the full source of the code that runs
it.
