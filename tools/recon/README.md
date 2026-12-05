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
