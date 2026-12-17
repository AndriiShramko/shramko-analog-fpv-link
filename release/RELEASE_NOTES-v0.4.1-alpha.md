**Temporary mode: a colour analog picture inside DJI Goggles 3, started from a Windows PC.** Alpha, bench only, never
to fly. Firmware **01.00.1400** only.

`analog-v0.4.1-alpha.zip` — sha256 `551fe24c387e4173ad63f3de1268389d364f8834438354276bab4873e75d59b2`

### Two modes
- **Permanent mode, the main way: in progress.** It lives in the goggles after you switch them off, and you switch
  between analog and DJI digital in the goggles' own menu. On firmware 01.00.1600 it is based on
  [tinkerglass](https://github.com/tinkerglass-org/tinkerglass)'s install, which already does this.
- **Temporary mode, this release.** For anyone who is afraid for their goggles: a PC starts it, everything is wiped
  when you switch them off, and nothing stays in them.

### Works
- Colour picture in the goggles from an analog 5.8 GHz camera. Drone test on 13 December (R1, NTSC): sync 100 %,
  noise 0 %, 60 fields per second.

### Not yet
- No channel scan: you give the frequency. Latency not measured. PAL not tried with a drone. One pair of goggles.
- The one-click package is still v0.3.1 (black-and-white).

### Changed since v0.4.0
- The script exits with 0 after `RESTORED` (also after Ctrl+C) and with 5 when the restore failed.
- The whole run is read before it starts, so replacing the files during a run cannot break it.
- The goggles programs are the same files as in v0.4.0, which the drone test used.

### Run it
Unzip, open Git Bash in `analog-v0.4.1-alpha/v0.4`, read
[README](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/v0.4.1-alpha/release/v0.4/README.md), then:

```bash
bash analog_v04.sh start --accept-risk --freq 5658 --seconds 600
```

The radio hook, the colour decoder and the display writer are [tinkerglass](https://github.com/tinkerglass-org/tinkerglass)
by Zuim (AGPL-3.0). Full source of every program here is in the zip.
