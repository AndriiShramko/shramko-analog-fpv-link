# Synthetic fixture for `tools/recon/integra_recon.py` (issue #74, medium)

**Everything here is made up.** No value was read from a real device: strings, serials and hashes are
placeholders marked `SYNTHETIC` / `SYNTH`, chosen to exercise the parser, the serial masking and the
identity gate. The Integra's real USB strings, model code and radio files are **unknown** until a bench
read on a real unit.

| Path | Mimics |
|---|---|
| `linux-sysfs.json` | `/sys/bus/usb/devices`, as `{entry: {attribute: value}}` (entry names hold `:`, which Windows forbids in file names) (one DJI device `1-2`, one non-DJI keyboard `1-3`, a root hub) |
| `windows-pnp.json` | output of the tool's fixed `Get-PnpDevice` query |
| `macos-spusb.json` | `system_profiler SPUSBDataType -json` |
| `adb-devices.txt` | `adb devices -l` with only a non-DJI phone listed |
| `on-device/<key>.txt` | Part B outputs, one file per `ON_DEVICE_PLAN` key; never produced by this tool |
