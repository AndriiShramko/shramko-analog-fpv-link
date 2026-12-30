# DJI Goggles Integra: firmware and USB layout from a real unit (#74)

Date: 2026-12-27. Read-only, host side only. No command was run on the goggles and nothing was written to them.

## Result
- Model (read by the owner as their own unit): DJI Goggles Integra
- Firmware (read by the owner from the goggles' menu): **01.08.00.00**
- Host: Windows PC, with DJI Assistant 2 (Consumer Drones Series) being set up
- USB ID: `2ca3:0020`, product name `e3t-<unit id masked>`. The name does not contain `zv901`.

| Interface | Class/sub/protocol | Kind | Windows driver |
|---|---|---|---|
| 00 | e0/01/03 | RNDIS | usbrndis6 |
| 02 | 08/06/50 | mass storage | USBSTOR |
| 03-07 | ff/43/01 | vendor bulk (5 interfaces) | libusb0 |

No ADB interface (ff/42/01) was listed. `adb devices` itself was not run (adb not found).
This matches the layout already described in `docs/recon/integra-recon.md` (branch `collab/analog-low-latency`).

A first attempt saw no DJI device at all; the cause was a bad cable.

## Method
`tools/recon/integra_recon.py` 0.1.0 from `main`, with `--menu-model "DJI Goggles Integra"`.

SHA-256:
- tool: `f927a636be3537038e2f15ec371c9dd3824f67af9c2c7b59ccc4eb0a421dbcc6`
- JSON report: `f54274f0f65b913de95c3a0fda31abc85dfad8b2b9e16c4850e4a161edf7d1c8`

Prepared with Claude (Claude Sonnet 5.6); hardware checks by the owner.
