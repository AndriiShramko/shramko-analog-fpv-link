# Synthetic fixture for `tools/recon/n3_inventory.py` (issue #73, medium)

**Everything here is made up.** No value was read from a real device: strings, serials and hashes are
placeholders marked `SYNTHETIC` / `SYNTH`, chosen to exercise the parser, the serial masking and the
identity gate. The N3's real USB strings, firmware build and Sparrow2 radio hashes are **unknown** until
a bench read on a real unit (deferred to a tester who owns an N3; see the PR for #73). The model code
`zv300` and the Sparrow2 image names/sizes are the real ones this repo already documents
(release/next/bringup/sparrow2_lk_dump.py, docs/recon/opendji-internal-sdr.md); the hashes are fake.

| Path | Mimics |
|---|---|
| `linux-sysfs.json` | `/sys/bus/usb/devices`, as `{entry: {attribute: value}}` (entry names hold `:`, which Windows forbids in file names) (one DJI device `1-2`, one non-DJI keyboard `1-3`, a root hub) |
| `windows-pnp.json` | output of the tool's fixed `Get-PnpDevice` query |
| `macos-spusb.json` | `system_profiler SPUSBDataType -json` |
| `adb-devices.txt` | `adb devices -l` with only a non-DJI phone listed |
| `on-device/<key>.txt` | Part B outputs, one file per `ON_DEVICE_PLAN` key; never produced by this tool |