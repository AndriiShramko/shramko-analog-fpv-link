# Shramko Analog FPV Link — DJI Goggles 2 (experimental Try)

Show an analog 5.8 GHz FPV camera on a **DJI Goggles 2** (`e3t_zv900`), on the goggles' own OLEDs, through the
goggles' own **Pigeon** radio die — no external receiver. Part of the v0.11.0 package.

> **We have no Goggles 2 and have not run it.** The receiver showed live colour NTSC on the OpenDJI maintainer's own
> Goggles 2 in December 2026 (see `NOTICE.md`). We build that source and wrap the **no-flash** half in Try verbs. **Try only:**
> nothing of it starts at power-on. **Owners verify it** — join
> [issue #75](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/75). Treat it as a bench experiment
> on your own hardware. Reports (good and bad) go in #75.

## What this module is — and what it is not

Getting analog onto a Goggles 2 has two parts:

1. **The radio-die bring-up** — a *volatile* flash of the Pigeon die's `modem-*` staging partitions (via `fastboot`)
   that loads the analog firmware image into the die's RAM. **This project does not ship or automate that step.** It
   writes to the radio die, and we have not verified its reversibility on a Goggles 2 ourselves. Do it yourself with
   [OpenDJI's own bench procedure](https://github.com/LAP87/OpenDJI) on your own goggles — it is receive-only, omits
   the radio public key, touches no bootloader/OTP/efuse, and a power-cycle (or its `--restore`) returns the die to
   stock.
2. **The receive + display** — decode the die's IQ stream and paint it on the OLEDs. **That is what this module
   ships and runs**, with our own build of OpenDJI's decoder, on-die streamer and display mod, and a stock restore.

So: you bring the die up (OpenDJI), then this module's `try` deploys and runs the picture; `end` takes it back down.

**Why this is not one button like the Goggles 3**, and the nearest path inside the project's rules, is in
[`docs/one-button.md`](../../../../docs/one-button.md). In short: the Goggles 3 service-mode command does not open
root ADB on a Goggles 2, the only root path is an exploit plus a firmware step (both outside our rules), and no
internal-radio analog exists for the Goggles 2 yet. The result JSON carries a `g2` object (`ready`, `reason`,
`needs`) so Goggles Link can drive one guided flow across models.

## Try only (permanent mode is the goal, not available yet)

The aim for Goggles 2 is a **permanent** mode — analog that starts at every power-on and survives a reboot, with
`install` / `remove` / `boot-off` / `boot-on`, like Goggles 3. That is **not available yet**, and this package does not
ship it: the way analog reaches the Goggles 2 radio die is OpenDJI's **volatile, PC-driven** bring-up (it needs a
host PC over USB and a power-cycle returns the die to stock), and there is **no power-on-start mechanism** for
Goggles 2 analog in the MIT code we build on (OpenG2's analog is "in progress"). A persistent install would mean
either a radio-firmware flash or a `/system` boot hook — writes we will not ship unverified, with no Goggles 2 here
to confirm the rollback. So `install` / `remove` / `boot-off` / `boot-on` are **refused** (nothing changed), and
this package has only the volatile **Try** mode. Progress toward permanent is tracked in
[issue #75](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/75).

`usb-*`, `pause` and `resume` are also refused.

**What Try writes, and what `end` removes.** Try does not flash anything, but it does copy files onto the goggles'
`/data/local/tmp` storage (not RAM) while it runs: `pigeon_adb` and `pigeon_sdr_daemon` under `/data/local/tmp/`,
and under `/data/local/tmp/odji/` the loader, the display mod (`mod_display_hook.so` plus `mod_sdr_view.so` or
`mod_g2_video0.so`), `g2-fullscreen`, and the running files `analog.cmd`, `analog.status`, `sdr-canvas.shm` (~0.9 MB,
rewritten every frame), `pigeon-daemon.log`, `glasses.log`, `display-hook.{state,log}`, `sdr-view.log`,
`g2-video0.log`; plus `tx.b64`, `pigeon_iq_tx`, `iq_tx.log` in the die's `/tmp`. **These stay until you run `end`**,
which stops everything and deletes every one of them (and restarts stock `dji_glasses`). They do nothing after a
reboot even if left, because nothing starts them; a power-off and on also returns the die to stock.

| Verb | What it does |
|---|---|
| `status` | Read-only. Is a Goggles 2 connected with root ADB, is the analog die up, is anything of ours running. |
| `try` | Deploy + run our decoder, on-die streamer and display mod on an **already brought-up** die. Lasts until power-off. |
| `end` | Stop all of that and bring stock dji_glasses back. A power-off and on returns the volatile die to stock. |

## What you need

1. **A Goggles 2 you own, with your own root ADB.** This module does **not** root the goggles and does **not**
   downgrade firmware. Set up root yourself with [OpenG2](https://github.com/unRealityWorks/OpenG2). Without root
   ADB this module writes nothing and tells you so.
2. **The analog die already brought up** for analog with OpenDJI (part 1 above). If it is not, `try` stops and
   points you there.
3. **bash** (Git for Windows or WSL) — the deploy runs `g2_pipeline.sh`.
4. **The built binaries** in `bin/` — see *Build* below. `status` and `end` do not need all of them.

## Use

```sh
python -X utf8 -I analog_cli_g2.py status --json --adb <adb>
python -X utf8 -I analog_cli_g2.py try   --accept-risk --adb <adb> --channel R5 --std ntsc
python -X utf8 -I analog_cli_g2.py end   --accept-risk --adb <adb>
```

- `--channel` is an FPV Raceband channel `R1..R8` (default `R5` = 5806 MHz). **The channel is chosen when you bring
  the die up** (the die caches it after boot); `--channel` here only sets the decoder's frequency hint to match.
  Changing the channel means a new bring-up and about **30 s** of radio reload.
- The 5.8 GHz search tables are only partly mapped upstream; some channels may not lock. This is a known limit.
- Every verb except `status` needs `--accept-risk` (the program passes it after you agree in its window).
- `--no-service-mode` is accepted and ignored: Goggles 2 has no service-mode installer (root ADB is the way in).

The last line of standard output is one JSON object (Shramko Goggles Link contract, protocol `menu-cli/1`); the log
is on standard error.

## Build (maintainer / owner)

`build.sh` reproduces the receive/display binaries from the vendored MIT source in `source/opendji/` (commit pinned
in `source/opendji/UPSTREAM-MANIFEST.txt`) into `bin/`, and writes `bin/SHA256SUMS.txt`:

```sh
bash build.sh            # needs Android NDK r26d (aarch64 + bionic) and arm-none-eabi-gcc (the Cortex-A7 streamer)
bash build.sh --check    # just report which toolchains are present
```

The flags match OpenDJI's own `sdr/build.sh` and `mods/Makefile` at the pinned commit, and the build is
byte-deterministic (run it twice; the SHA-256 values are the same). `analog_cli_g2.py try` refuses to run unless
every binary is present and matches `bin/SHA256SUMS.txt`. The die bring-up's own binaries (the RTA7 hook) are not
built here — they are part of OpenDJI's bench step.

## Safety and rollback

- **This module never flashes the die.** It only pushes our built binaries to `/data/local/tmp`, starts a decoder
  and a streamer, and restarts `dji_glasses` with a display mod. It never writes `/system`, `/vendor`, the
  bootloader, OTP, efuse or the radio public key.
- **Rollback:** `end` stops our decoder/streamer/display mod, removes every file it wrote (see above), and brings
  stock `dji_glasses` back; switching the goggles off and on also returns the volatile die to stock.
- **If the goggles will not boot:** re-install DJI firmware through DJI Assistant 2 (the normal recovery path).
- **Receive-only.** Nothing here enables transmit, the PA or TX DFE.
- This modifies your own hardware; it is not supported by DJI and may affect your warranty.

See `NOTICE.md` for licences and credit (OpenDJI / LAP87 / Corradon), and the repository's `SAFETY.md`.
