# Shramko Analog FPV Link v0.11.0 - DJI Goggles N3 module

Analog 5.8 GHz FPV in the **DJI Goggles N3** (`ro.build.product` = `e3t_zv300`), on firmware **01.00.0900**,
received by the goggles' own Sparrow2 radio - no external receiver. This module is the N3 part of the v0.11.0
package. What runs on the goggles has not changed since v0.7.0. New is the firmware check on the PC: up to v0.7.0 it refused on a
real N3, and now it takes what an owner's goggles really say (firmware `01.00.09.00`, build `29024`, issue #73).
`try` and `resume` start only on that build; `status`, `pause` and `end` work on any build of the firmware. The maintainer's dispatcher (`release/v0.11.0/analog_cli.py`) routes each goggles model to its module by
`ro.build.product` and runs this entry for the N3.

> **No owner has reported a picture from our build yet.** We have no DJI Goggles N3 and have not run it. A version for the N3
> made from TinkerGlass' own code follows when TinkerGlass releases its platform for the N3. The on-goggles
> binaries are built from the sources in [`source/`](source/) and are **not** committed to the repository. The
> whole N3 path is experimental and is verified by N3 owners - please help in
> [issue #73](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/73).

## What this module does

- **Try - nothing persistent, no `/vendor` or `/system` write.** `try` stages the payload under
  `/data/local/tmp/odji/` and writes **no** `/vendor` or `/system`. The files sit on the goggles' `/data` flash and
  **stay there across a power-cycle** - `/data/local/tmp` is not a RAM disk - but nothing launches them at boot, so
  they are inert until the next `try`/`resume`. **Switching the goggles off and on always comes up as 100% stock DJI
  O4** - that is the rollback (it clears the *running* Analog, not the files). `end` stops Analog now, reverts the
  radio to stock, and **deletes the whole payload** from `/data/local/tmp`.
- **`pause` / `resume`.** `pause` stops a running Analog now - the radio and screen go back to stock DJI O4, so the
  Shramko Goggles Link PC-screen path can use the goggles - while leaving the staged payload in place; it changes no
  boot setting and no install. `resume` starts Analog again from the staged payload.
- The volatile launcher mirrors the AnalG3N / analog-n3 standalone path: it loads the Sparrow2 AP (RX-only) hook,
  starts a standalone PAL/NTSC FM-CVBS daemon, and reloads `dji_glasses` with an overlay so **Switch Aircraft ->
  Analog FPV** appears natively.

### What it does NOT do: Permanent (reboot-surviving) Analog

`install`, `remove`, `boot-off` and `boot-on` **refuse** and change nothing. Permanent Analog on the N3 would mean
a boot-time change to the goggles' own `/vendor/lib64/gps.default.so`, and **we do not write an unverified boot
change to other people's goggles.** The upstream mechanism exists (analog-n3, GPL-3.0-or-later), but:

- **No independent N3 owner has confirmed it works on firmware 01.00.0900.** The one project that ships a permanent
  N3 install has no independent user reports of the boot path working; the broader public reports on 0900 show the
  permanent/boot path *failing* - e.g. OpenN3Display
  [#6](https://github.com/nitinbngowda/OpenN3Display/issues/6) ("persist.sh runs at boot but … menu gone after
  reboot"), [#9](https://github.com/nitinbngowda/OpenN3Display/issues/9) ("Failed to flash permanent root"),
  [#7](https://github.com/nitinbngowda/OpenN3Display/issues/7) ("analog never arms … until a full power cycle").
- A bad edit to `gps.default.so` can stop the goggles booting, and DJI removes old firmware from its downgrade list,
  so recovery is not guaranteed.

Permanent N3 is therefore a task for owners in **[issue #73](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/73)**.
To enable it in a later release it must have: (1) independent confirmation from N3 owners that the boot install works
and reverts on 01.00.0900, and (2) the same discipline as the Goggles 3 permanent path - a copy of every changed
file with its SHA-256 on the PC and the goggles, a `remove` that restores the exact bytes (SHA-256 verified), and a
documented recovery (reflash with DJI Assistant 2). The mechanism to study is upstream at
[TamairNV/analog-n3](https://github.com/TamairNV/analog-n3) (`n3boot/`).

## Entry onto the goggles: a root adb you already have

The N3's adb is **not** root by default, and **v0.6.0 ships no new exploit** and carries none. It uses a root adb
already open on firmware 01.00.0900 - for example the one the owner opens with Shramko Goggles Link's experimental
N3 path, or their own method. When adb does not see a **rooted** N3 on **01.00.0900**, every verb refuses and writes
nothing.

## The CLI (menu-cli/1)

`analog_cli_n3.py` speaks the same protocol and prints the same JSON object as the Goggles 3 entry
(`docs/goggles-link-contract.md`) - it also carries `message` (a copy of `text`) and `model` for the dispatcher, and
an extra read-only `n3` field (`{model, ready, reason, firmware_want, …}`). Unknown options are accepted and ignored
(contract forward-compatibility); an **unknown verb or bad arguments print a JSON `refused` object** and change
nothing. When the dispatcher already holds the goggles lock it sets `ANALOG_LOCK_HELD=1` and this module does not
take its own lock.

```
python -X utf8 -I analog_cli_n3.py status                    read-only: what is on the N3, and if it is ready
python -X utf8 -I analog_cli_n3.py try    --accept-risk       Temporary: ANALOG runs until power-off (files on /data)
python -X utf8 -I analog_cli_n3.py end    --accept-risk       stop, revert the radio, delete the staged payload
python -X utf8 -I analog_cli_n3.py pause  --accept-risk       stop now, radio+screen back to DJI/PC, keep the payload
python -X utf8 -I analog_cli_n3.py resume --accept-risk       start Analog again from the staged payload
```

Every verb but `status` needs `--accept-risk`. `install`/`remove`/`boot-off`/`boot-on` refuse (`reason`
`perm_not_shipped`); `usb-off`/`usb-on` refuse (`reason` `verb_not_in_n3_v0_6_0`). `n3.reason` values: `ok`,
`no_device`, `more_than_one_device`, `not_n3`, `wrong_firmware`, `needs_root_adb`, `payload_not_built`,
`perm_not_shipped`, `verb_not_in_n3_v0_6_0`, `bad_arguments`.

### What is on the goggles, and until when

A `try`/`resume` session stages the daemon and mods under `/data/local/tmp/odji/` (the three binaries, `/data/local/tmp/odji/`
and `/data/local/tmp/odji/o/`). `/data/local/tmp` lives on the goggles' `/data` flash, **not** a RAM disk, so the files
**survive a power-cycle**; they stay until `end` deletes them. A power-cycle clears only the *running* state - the
daemon, the radio switch and the reloaded UI stop, the goggles boot 100% stock DJI O4, and nothing re-arms Analog
until the next `try`/`resume`. `pause` deliberately leaves the payload staged so `resume` is quick. Nothing is ever
written to `/vendor` or `/system`.

If you record to the goggles' DVR while Analog is up, the clips are written to the SD card under
`/sdcard/DCIM/AnalG3N/` (the daemon targets `/mnt/media_rw/sdcard0/DCIM/AnalG3N` or
`/mnt/media_rw/emulated/DCIM/AnalG3N` where that is the SD mount). They are your footage, so **`end` does not delete
them** - remove them yourself if you want the card clean.

## Building the payload from source

The release ships `bin/` built this way (Android NDK r26d and Arm GNU Toolchain 15.2.rel1, built twice with the same
bytes) and pins every file in `SHA256SUMS.txt`; `try` refuses a `bin/` file that differs. To rebuild it yourself:

```
bash source/build.sh          # writes bin/ and bin/mods/ ; see source/build.sh for the toolchains
```

The radio hooks need the GNU Arm bare-metal toolchain (`arm-none-eabi-gcc`): clang/zig code is larger and overflows
the Cortex-M7 ITCM hole, so they cannot build the hooks. The Linux-side daemon/control/probe and the bionic mod `.so`
set build with an aarch64 compiler (NDK clang is the reference). `build.sh` asserts each M7 hook's entry symbol and
size cap and stops rather than ship a hook that does not fit. When `bin/` is absent, `try`/`resume` refuse with
`payload_not_built` and change nothing.

## Sources and licences

`source/` holds the C we build, ported from:
- **TamairNV/analog-n3** - GPL-3.0-or-later - the N3 port of AnalG3N (the live analog daemon, CVBS decoder, AP hook,
  UI mods, launcher). Base.
- **LAP87/OpenDJI** - MIT - Sparrow2 SDR groundwork (the N3 shares the Sparrow2 radio with the Goggles 3); the odji
  mod loader framework (`source/mods/loader/`, `api.h`) is MIT too.
- **tchomes/HaloG3N** (codeberg.org) - GPL-3.0 - an AnalG3N fork; the version header and parts of the display-hook
  timing and the sdr-view black-band detector are adapted from it (pinned in [`NOTICE.md`](NOTICE.md)).
- **nitinbngowda/OpenN3Display** - GPL-3.0-or-later - N3 analog display/radio research, studied for the picture path
  (pinned in [`NOTICE.md`](NOTICE.md)); no code or binary of it is shipped here.

See [`NOTICE.md`](NOTICE.md). The module is distributed under GPL-3.0-or-later (compatible with the repository's
AGPL-3.0 for conveying). We do **not** ship any third-party prebuilt binary and we do **not** ship DJI's binaries;
`build.sh` makes the binaries from these sources.

## Security

- The payload is non-persistent **in effect**, not in storage: it sits on `/data` flash, but nothing launches it at
  boot, so a power-cycle brings the goggles up 100% stock with no file to restore. `end` deletes the payload outright.
- **No persistent and no radio-firmware writes.** Nothing is written to `/vendor`, `/system`, the radio partitions,
  OTP or any bootloader; the radio switch stages the Sparrow2's own stock images into the radio's **volatile RAM**
  (the way DJI loads it every boot) and a power-cycle re-stages DJI stock.
- **Permanent boot change is not shipped** (see above): we do not write an unverified `/vendor` change to users'
  goggles.
- No remote control over the air: the SDR daemon opens no network port and executes nothing that arrives from the
  radio; parameters from the radio are treated as data. The one listener in the payload is the **opt-in** Live Screen
  Mirror in the display-hook mod, bound to **loopback only** (`127.0.0.1:5900`): it is reachable solely from the
  goggles themselves or through a deliberate `adb forward tcp:5900 tcp:5900`, is never exposed off-device, carries
  **no authentication**, and serves only the screen image - so treat that `adb forward` as handing whoever holds the
  USB/adb link the current screen. It stays idle unless a mirror client connects.
- Binaries are built from the committed sources by `build.sh`, with the radio-hook ITCM/entry assertions; no
  third-party prebuilt binaries and no DJI binaries are shipped.
- Every device path this module touches is a constant in the code, never read from the environment; the only
  environment value used is `$ANALOG_ADB`, the path of the `adb` program. It never calls host `bash`; on-device it
  runs `/system/bin/sh` by absolute path.
- No serials, e-mails, tokens or Windows user paths are written to logs or results.
- Device change needs the user's consent (`--accept-risk`) and a designed rollback (power-off = stock; `end` = stock
  and payload deleted).
