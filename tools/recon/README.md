# tools/recon — read-only Goggles 3 diagnostic (Phase 1)

`goggles_recon.py` answers the make-or-break question for a software-only analog path: does Goggles 3 expose an
authorized way to get the radio's raw I/Q samples to the CPU? (See [../../docs/ROADMAP.md](../../docs/ROADMAP.md).)

**It is read-only.** It runs only a fixed list of read commands (`getprop`, `cat /proc/...`, `dmesg`, `ls`,
`sha256sum` of modem-firmware files for cataloguing). It never writes to the device — no partition writes, no
remount, no firmware change, no `/system`, no bootloader, no modem write — and there is no code path that could.
It does not modify or disassemble firmware, and it does not bypass anything.

## Prerequisites

1. A DJI Goggles 3 connected over USB with temporary root enabled by
   [Shramko Goggles Link](https://github.com/AndriiShramko/shramko-goggles-link) (one in-memory DUML frame; no
   flash write). That root goes away on power-off.
2. `adb` available (e.g. `platform-tools`).

## Run

```bash
# see exactly what it would do, run nothing:
python -X utf8 -I tools/recon/goggles_recon.py --dry-run

# real read-only run (writes results to a folder OUTSIDE git):
python -X utf8 -I tools/recon/goggles_recon.py --serial <ADB_SERIAL> --out /u/DJI-analog/recon-out
```

It refuses to run unless the device reports model `e3t_zv902` (Goggles 3), so you cannot point it at the wrong
device by accident (`--force-model` overrides, for your own other unit).

## What to send

A test report is one of the most useful contributions. Run `--dry-run` to see the commands, run the real scan on
your goggles, **review the output and remove any serial numbers**, and attach `recon-report.json` plus the
relevant `*.txt` to an issue with the `test-on-your-goggles` label. That builds the evidence base across firmware
versions without anyone writing to a device.

---

# `integra_recon.py`: read-only Goggles Integra inventory (issue #74, medium)

Answers issue [#74](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/74) steps 1 and 2 and proof
items 1 to 4 (device identification with serials masked, exact firmware, SHA-256 list, dry-run output).
Standard library only; runs on Linux, Windows and macOS (macOS untested).

- **Part A: host side, runs no command on the goggles.** Lists what the PC sees on USB for DJI's vendor ID
  `2ca3` only: VID:PID, product strings, interface classes (adb / serial / vendor bulk ...), and whether
  `adb devices -l` lists the unit. Linux reads `/sys/bus/usb/devices` (no `lsusb`), Windows asks PowerShell's
  `Get-PnpDevice`, macOS asks `system_profiler`. **Serials and Windows container ids are masked** everywhere.
- **Part B: on-device inventory (model, firmware, radio images, hashes): never run.** It needs a shell on the
  goggles, and no public Integra shell path is known. The tool prints the read-only plan, says why it stops and
  attempts no exploit. It can only parse recorded outputs (`--fixture`).
- **Identity gate.** `e3t` on USB is a platform name shared by several goggles. The verified Integra model
  code is `zv901` (Shramko Goggles Link reads it from the DUML identity answer — see
  [docs/recon/integra-recon.md](../../docs/recon/integra-recon.md)), but a stock Integra shows on USB as the
  generic `e3t-<serial>`, which does not carry the code, so the tool never says "Integra" from USB alone. It
  refuses a device whose strings name Goggles 2 / 3 / N3 (`zv900` / `zv902` / `zv300`), a BootROM-mode device
  (PID `0040`), and a menu model that is not an Integra. With several DJI devices plugged in it lists them and
  needs `--select <location>`.

```bash
# the plan, nothing read or run:
python -X utf8 -I tools/recon/integra_recon.py --dry-run
# offline run on the synthetic fixture (what the tests use):
python -X utf8 -I tools/recon/integra_recon.py --fixture tests/fixtures/integra_recon/synthetic --out recon-out/integra-dry
# real run: goggles on, on USB, in their normal mode. Model and firmware typed from the goggles' own menu:
python -X utf8 -I tools/recon/integra_recon.py --menu-model "DJI Goggles Integra" --menu-firmware "<as shown>"
```

On Windows run it from PowerShell or Git Bash (not WSL, which does not see the USB device). Output goes to
`recon-out/integra/` (git-ignored): `integra-recon-report.json` and `SHA256SUMS.txt` (the tool and the report).
Read the report before you attach it to the issue.

---

# `integra_bringup.py`: the Goggles 3 bring-up arc, adapted to the Integra (issue #74, heavy)

`integra_recon.py` inventories the Integra. `integra_bringup.py` lays out the **bring-up** — the sequence
[release/v0.4/analog_v04.sh](../../release/v0.4/analog_v04.sh) runs on the Goggles 3 — in the `--dry`-first form
issue #74's level table asks of the heavy level: *"Port the Goggles 3 bring-up to a form you can test with `--dry`
before it touches anything."*

The Integra's radio chip and service-mode path are **not known yet**
([docs/recon/integra-recon.md](../../docs/recon/integra-recon.md)), so the radio-specific steps are clearly-marked
**discoverable placeholders**, not guesses. The three read-only discovery steps are real. The tool is model-gated to
`zv901` with the same identity gate as `integra_recon.py`, so it can never be pointed at the wrong unit.

- **Dry first.** With no flag, or with `--dry-run`, it prints the whole bring-up plan and validates every read-only
  command against the on-device guard, and runs **nothing** — not on the PC, not on the goggles.
- **`--force` is opt-in and stops at the first placeholder.** It runs only the read-only discovery steps
  (`model_gate`, `firmware`, `radio_inventory` — `getprop` / `ls`, read-only verbs) on the real Integra, then tells
  you which steps a bench run must discover. It never runs a placeholder, so it never writes to the device.
- **The arc** (what the G3 does → what the Integra scaffold marks): `model_gate` and `firmware` (read-only) →
  `service_mode` (placeholder) → `radio_inventory` (read-only) → `radio_reload`, `radio_hook`, `sample_read`,
  `restore` (placeholders). Once a bench run names the Integra's radio path, the placeholders get filled and the
  same `--dry` harness tests the real sequence before it touches anything.

```bash
# the plan, nothing read or run (the safe default):
python -X utf8 -I tools/recon/integra_bringup.py --dry-run
# read-only discovery on a real Integra, then stop at the first placeholder:
python -X utf8 -I tools/recon/integra_bringup.py --force --serial <ADB_SERIAL>
```

The tests (`tests/test_integra_bringup.py`) run without goggles: the plan, the guards and the identity gate are pure,
and the `--force` path is exercised against a fake adb shell.
