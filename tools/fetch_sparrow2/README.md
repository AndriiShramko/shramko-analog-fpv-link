# fetch_sparrow2

Copies the Sparrow2 modem firmware images off DJI Goggles 3 to a PC and verifies the
copies byte-for-byte.

The modem firmware under `/vendor/modem_firmware/sparrow2/` is mode `-rw-r--r-- root root`,
so every image is readable without any change to the device. All of the analog-receive
logic we are looking for lives inside these images, so pulling them is the cheapest way to
start reversing the command contract: the analysis happens on the PC, the goggles are only
read from.

**Device-side effect: none.** The tool runs `getprop`, `sha256sum` and `adb pull`. It never
writes, remounts, flashes or reboots the device.

## Prerequisites

- Goggles 3 attached over USB with adb available (the GGL temp-root path works, plain adb is
  enough for these files).
- Python 3.10+ on the PC, `adb` on `PATH` (or pass `--adb`).
- For TCP adb (the goggles drop the RNDIS interface when the DUML bulk pipes are active, so
  TCP is usually the only way to keep both): `adb connect 192.168.2.1:5555` first, then pass
  the resulting `192.168.2.1:5555` as `--serial`.

## Usage

```
python -X utf8 -I tools/fetch_sparrow2/fetch_sparrow2.py --dry-run
python -X utf8 -I tools/fetch_sparrow2/fetch_sparrow2.py --serial <ADB_SERIAL> --out ../sparrow2-out
```

Targets (default set, `--targets` to narrow it):

| file | what it is |
| --- | --- |
| `cp.img` | Sparrow2 CP firmware — tune / RX path lives here |
| `l1c.img` | Layer-1 controller image |
| `dsp.img` | DSP image |
| `ipc.bin` | host<->modem IPC table |
| `bootarea.img` | modem boot area (`TKRN`, encrypted payload) |
| `ap.img` | modem AP-side image |
| `rf_nvram.bin` | RF calibration NVRAM (read only, never written by this tool) |

The tool refuses to run against a device whose `ro.product.device` is not `e3t_zv902`
unless `--force-model` is given.

## Output

In `--out`:

- the pulled images,
- `sha256sums.txt` — one `<sha>  <name>` line per copied file (one that failed is only in `manifest.json`),
- `manifest.json` — per file: device path, size, on-device SHA-256, local SHA-256,
  `match`, `pull_ok`.

Exit code is `0` only when every file's local SHA-256 equals the SHA-256 computed on the
device.

## What to hand back

`sha256sums.txt`, `manifest.json` and the pulled images. Serial numbers and host paths are
not needed; if any file shows `"match": false`, report that file name.
