# DJI Goggles 2 — radio recon

Read-only identification of the Goggles 2 downlink (receive-path) hardware, to
answer the open question in #75: is the Goggles 2 radio the same generation as
Goggles 3?

It is not. Goggles 2 is the earlier **zv900 / Pigeon** generation with an
**RTA7** front-end, distinct from Goggles 3 (Sparrow2 / ZV902). So the
receive-path bring-up is Goggles 2 specific; the decode side is the part that
could carry over.

No DJI firmware is redistributed here — only names, paths and USB ids, each with
the read-only command used to read it.

## Summary

| Component                | Value                                   |
| ------------------------ | --------------------------------------- |
| Product                  | DJI Goggles 2 (model `e3t_zv900`), FW V01.14 |
| USB id (downlink modem)  | `2ca3:5002`                             |
| Baseband                 | Pigeon, `zv900` generation              |
| RF front-end             | RTA7                                    |
| Platform / board         | DJI E3T ZV900 V6                         |

For comparison: Goggles 3 enumerates as `2ca3:1020` (Sparrow2 / ZV902); N3 uses
ZV300.

## How each value was read (read-only)

### USB id — `2ca3:5002`

Enumerated vid/pid of the internal downlink modem, cross-checked against the
on-device wireless-link and bulk-transfer config:

```bash
# host, USB enumeration
lsusb | grep -i 2ca3

# on device, config naming the same vid/pid
adb shell grep -i '"vid": "2ca3"' /system/etc/wlm_cfg.json
adb shell grep -in '2CA3' /system/etc/dji.json
```

The modem appears on interfaces 3, 5 and 7 (`bulkmt_v2` endpoints).

### Baseband — Pigeon, `zv900`

Per-airframe modem builds carry a plain-text pointer file naming the baseband
generation and the "glass_for_*" variant:

```bash
adb shell ls /vendor/modem_firmware/
adb shell cat /vendor/modem_firmware/pigeon*/cp_info.txt   # names zv900 + glass_for_<model>
```

(The pointer line also contains an internal build-server URL — not reproduced.)

### RF front-end — RTA7

Each Pigeon build ships an RF NVRAM blob whose name identifies the front-end.
Filename only; contents are not reproduced:

```bash
adb shell ls /vendor/modem_firmware/pigeon*/ | grep -i rta7
# -> rta7_nvram_r2.bin
```

### Platform / board — DJI E3T ZV900 V6

Platform string in the device-tree blob:

```bash
strings system/bin/e3t-zv900-k2.dtb | grep -i 'ZV900'
# -> DJI E3T ZV900 V6 platform
```

The same DTB confirms the boot posture: `androidboot.selinux=enforcing`,
`androidboot.veritymode=enforcing`, `androidboot.hardware=e3t`,
`splashboot=zv900`.

## Scope

- Owner's own hardware; strictly read-only.
- No DJI firmware, `.bin`, NVRAM dumps or images are included — references by
  name and path only.

Refs #75
