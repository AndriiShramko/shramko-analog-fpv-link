# Spec: the goggles controller `odji_ctl` (design, reviewed, not built yet)

This is the reviewed design behind [the controller task](goggles-controller.md). It says what the controller must do,
which states it has, which checks run in which order, and how to test it without goggles. Nothing in it is built yet.
The design passed one adversarial review (nine major findings, all folded in).

How to read it:

- **(not verified)** marks an inference or an initial value that still needs a check, on the host or on hardware.
- Behaviour of today's release is cited by public file and function, for example `analog_common.sh` `restore_all()`.
  All of them are in [`release/v0.1/`](../../release/v0.1/README.md): [`analog_common.sh`](../../release/v0.1/analog_common.sh),
  [`analog_start.sh`](../../release/v0.1/analog_start.sh), [`analog_stop.sh`](../../release/v0.1/analog_stop.sh),
  [`bringup/s2_ap_bringup.py`](../../release/v0.1/bringup/s2_ap_bringup.py) (the radio bring-up),
  [`bringup/sparrow2_lk_dump.py`](../../release/v0.1/bringup/sparrow2_lk_dump.py) (the LK console) and the writer
  source [`source/writer/stream/plane/sdr_plane_out.c`](../../release/v0.1/source/writer/stream/plane/sdr_plane_out.c).
- Facts from other projects are credited by name (AnalG3N, natartos, Goggles Link). Their code is not copied and not
  run; only patterns are reused.

## 0. The frame

The owner decided on 10 December: build it with protection and rollback from the start; **start the analog mode from
the PC only for now**; shape the code so that a later menu item and a later power-on start call the same controller
with no workarounds. So the controller and its verb contract are built now, including what the menu and power-on will
need (boot_id records, the detached session, the stop takeover, the exit-policy parameter, the `boot` verb). The PC is
the only caller wired up now. The menu and power-on are designed, not installed.

## 1. Form

`odji_ctl` is **one POSIX sh script** that owns the whole analog lifecycle, plus one small new native helper.

- Everything today's PC chain does on the goggles is already a native aarch64 binary (`s2_usb3_ctl_b9`,
  `daemon_s2_sdr_daemon_r11`, `sdr_plane_out`, `die_probe`) or a plain `adb shell` one-liner. The PC-side Python
  (the bring-up and the LK console) only sends `adb shell` commands, parses strings, rounds a size up and classifies
  5 words. All of that fits in sh plus the existing binaries. **No Python on the goggles.**
- **`s2_lkcon`** (new): a static aarch64 helper for the Sparrow2 LK fastboot console on `/dev/ttyS1` at 921600 baud,
  raw. Three operations: `sync` (drain, send empty, wait for `]`, up to 5 tries), `cmd <string>` (send, wait, print the
  reply) and `drain <seconds>`. It holds the port open for a session so command framing is reliable. Today's console is
  a shell loop inside `adb shell` (`sparrow2_lk_dump.py`); the helper is chosen for framing. Rejected: an `lk`
  subcommand in `die_probe`, because `die_probe` is pinned by its sha.
- Footprint on the goggles: `odji_ctl`, `s2_lkcon`, the four existing binaries, `die_probe`, data tables and the hook
  `.bin` files.
- It is always run as `sh /data/local/tmp/odji/odji_ctl ...`, so the preflight part works under enforcing SELinux with
  only `sh` and `busybox`, as today's adb one-liners do (not verified for the new script).

## 2. Shell constraints (read on firmware 01.00.1400, 10 December)

| Item | Fact on 01.00.1400 | Rule for the code |
|---|---|---|
| Shell | `/system/bin/sh` is a real **mksh** binary (335744 bytes, not a link), not ash | Plain POSIX sh, no bashisms. The host dry run runs the script under a POSIX-strict shell (`busybox ash` or `dash`) **and** under bash |
| awk | Not in `PATH`. Only `busybox awk` (`/sbin/busybox` v1.26.2, which also has `devmem` and `ash`) | Every awk call is written `busybox awk` |
| toybox applets | `sort stat seq timeout setsid nohup flock mkfifo` (all `/system/bin` links to toybox) | The lock may use `flock`; the detached launch uses `setsid` + `nohup` |
| toybox `timeout` | Returns 127 + signal number: **136** = the `-s KILL` timer, **142** = the child died of SIGTERM (the default TERM timer, or our own `pkill`). Not 124/137 as in GNU coreutils | Every wrapper uses `timeout -s KILL`: 136 = timer expired, turned into a state transition; 142 = the child stopped on a SIGTERM (expected on stop, an error otherwise) |
| `/dev/ttyS1` | Exists: `crw------- root root 4,65` | That it is the LK console in every case is still from the bring-up source only (not verified) |

Measured on 10 December (01.00.1400): 142 = the child died of SIGTERM while under `timeout` (the TERM timer, or our
own `pkill` of the child), 136 = the `-s KILL` timer fired, 143 = SIGTERM to a process not run under `timeout` (shell
128 + 15). With `timeout -s KILL`, 136 is the only "timer expired" code; 142 means the child stopped on a SIGTERM.

## 3. Verbs: the one contract every caller uses

| Verb | What it does |
|---|---|
| `start [freq\|band+ch] [opts]` | Starts a **detached** session (section 7) and returns as soon as that session owns the lock. The session runs gates, recovery, bring-up, arm, scan or tune, live. With no frequency it scans and tunes to the strongest channel (as `analog_start.sh` `scan()` does); with a frequency it skips the scan |
| `stop` | Ends any session and brings the radio back to digital (sections 6, 7). A no-op on a radio that this boot never touched |
| `stop --stock` | **Designed, disabled until proven on hardware** (section 6) |
| `status` | Prints the state record, the daemon's `analog.status` and the last verdict. Never changes state |
| `scan` | A detached session that scans once, prints candidates and ends through `STOPPING` |
| `selftest` | The gates plus a dry self-check, no radio bring-up |
| `boot` | The power-on entry **only**: boot counter, kill switch, charger skip, clears records of other boots. **Never touches the radio**, never enters analog (section 8.3) |
| `alive` | The PC heartbeat for the dead-man watchdog: touches `ctl/alive` |
| `enable` | Removes `DISABLED` and resets `boot_count` (the inverse of the kill switch) |

Internal entry points, started only by the controller itself: `_session`, `_watchdog`, and later `_supervisor`
(section 8.2).

`start` options, all parsed now so later callers need no new code:

- `--caller pc|menu|boot`, recorded in the state. On hardware only `pc` is accepted until the owner enables the menu.
- `--on-fail digital|hold`, the ANALOG exit policy (section 5.3). On hardware only `digital` is accepted now.
- `--sel-verified <SEL>@<boot_id>`, the result of the PC's Goggles Link report for this power-on (section 5.1).
- `--pieces <s>` (PC option): run live in pieces of `s` seconds as today. The default is a continuous run.

The 68-channel table of `analog_start.sh` moves to `tables/channels.tbl`. The PC, the menu and the power-on hook call
**only these verbs**; there is no second copy of the bring-up anywhere.

Open point for the implementer: the task file says `selftest` changes nothing, while the gates include the one-byte
SELinux write (section 5.1, step 4d). A `selftest` that keeps that promise stops before step 4d and reports.

## 4. State machine

### 4.1 States

- `DIGITAL_STOCK`: the radio as the goggles booted it; no hook, no band-4 edits. Every power cycle lands here.
- `DIGITAL_HOOKED`: after a **verified** `restore_all`. DJI digital mode is back (`restore` x3, `fast 0`, words STOCK,
  plane 4 off), but the radio still runs our r9 hook in the AP ITCM with `omc_init` redirected (unconditional in the
  bring-up) and the L1C band-4 calibration words expanded (applied whenever the check word is present). Only the
  mute-lock is optional and restored. **This is not stock.**
- `PREFLIGHT`, `STARTING`, `ANALOG`, `STOPPING`: the session states.
- `NEEDS_POWER_CYCLE`: terminal for this boot. Written when a restore cannot be verified or a restore was killed.

```
 power-on, or any record from another boot_id
        |
        v
  DIGITAL_STOCK --start--> PREFLIGHT --gates OK--> STARTING --arm GOOD + tune--> ANALOG
  DIGITAL_HOOKED --start-->   |                       |                            |
        ^                     | refused (nothing      | error / timeout /          | stop / --minutes / watchdog /
        |                     | touched yet)          | stop request               | failure with --on-fail digital
        |                     v                       v                            v
        |          (back to the state it found)    STOPPING <----------------------+
        |                                             |
        |            verified: words STOCK,           |   not verified / restore killed /
        +------------ plane 4 off, PONG --------------+-- budget over --> NEEDS_POWER_CYCLE
                                                                           (until a new boot_id, or a verified
                                                                            restore from a later `stop`)
```

### 4.2 Rules

- **Every record carries the `boot_id`** (`/proc/sys/kernel/random/boot_id`). A record from another boot is stale:
  the power cycle already reset the radio, so it is read as `DIGITAL_STOCK` and cleared by the next verb with **no
  radio action**. The files themselves survive a power cycle (release README: "These files stay there after a power
  cycle").
- The resting states are `DIGITAL_STOCK` and `DIGITAL_HOOKED`. `status` and the later menu always say which one. A
  stock radio is reached only by a power cycle (or, later and only after a hardware proof, `stop --stock`).
- A refusal before the first radio write returns to the state the session found (nothing to undo). From the first
  radio write on (`touched` set), every exit goes through `STOPPING`.
- `STOPPING` ends in `DIGITAL_HOOKED` only on a verified restore (words STOCK and plane 4 off, the `RESTORED` verdict
  of `analog_common.sh` `restore_all()`), otherwise in `NEEDS_POWER_CYCLE` with the loud verdict
  (`NOT FULLY RESTORED`). The state never says DIGITAL for an unverified radio.
- `NEEDS_POWER_CYCLE` is honoured by every caller: `start` refuses; `stop` may run `restore_all` once more and leaves
  the state only on a verified restore; a new boot_id clears it.
- The timeouts below are enforced by the **watchdog process** (section 7.4), so they hold when the session owner is
  dead or hung, not only while it lives.

### 4.3 Timeouts per state

Initial values, overridable by environment variables, to be tuned on hardware (not verified):

| State | Timeout | On timeout |
|---|---|---|
| `PREFLIGHT` | 180 s (today's device and service waits) + 60 s SELinux poll | Refuse, back to the state it found |
| `STARTING` | **1200 s** | Stop request, then `STOPPING` |
| `ANALOG` | With `--on-fail digital` and caller `pc`: dead-man heartbeat 45 s, 90 s grace at start. With `--on-fail hold`: none | Stop request, then `STOPPING` |
| `STOPPING` | **420 s** | Kill the stopper's process group, `setprop dji.sdrs_agent_service 1`, `NEEDS_POWER_CYCLE` |

Why these budgets:

- **STARTING 1200 s.** The arm check allows up to 3 bring-ups until GOOD, and each bring-up runs under a 300 s timeout
  today (`analog_common.sh` `bringup()`): 900 s, plus fast mode, the 15 s arm captures, the scan (up to 90 s) and the
  tune. 1200 s covers that with margin (initial value, not verified).
- **STOPPING 420 s.** The budget must be at least the sum of its steps, because `restore_all` runs a full plain
  bring-up: 300 s, plus `restore` x3 with 4 s gaps, `fast 0`, the words read, plane 4 off and 3 pings, each under its
  own 10 s timeout (300 + 30 + 8 + 10 + 10 + 10 + 30 = 398 s). The first draft had 120 s, which is shorter than one
  bring-up: a stop would have been killed in the middle of its own restore.

**Every kill path sets the agent back.** The LK session sets `dji.sdrs_agent_service` to 0
(`sparrow2_lk_dump.py` `boot_sparrow2_to_lk()`); the bring-up sets it back to 1 only on its success path and its
Python error path. A force kill inside the LK session leaves it at 0, and DJI digital stays dead until a power cycle.
A killed process runs no handler, so **every kill path runs `setprop dji.sdrs_agent_service 1` itself**, then writes
`NEEDS_POWER_CYCLE` unless a following `restore_all` verifies.

## 5. The lifecycle phases

### 5.1 Preflight gates, in order (`PREFLIGHT`)

All gates are functions. Each refuses **before any radio write**. The order keeps today's order in `analog_start.sh`:
permission and SELinux first, the firmware gate after them.

1. **Records.** Clear records of other boots (section 6.1). Refuse on `DISABLED` (later power-on case) and on
   `NEEDS_POWER_CYCLE` of this boot.
2. **Device.** `getprop ro.product.device` contains `zv902` (as `analog_common.sh` `service_mode()`).
3. **Permission.** `perm_ok` (as `analog_common.sh` `perm_ok()`). If SELinux is already permissive, go to step 5.
4. **SELinux step under enforcing.** All four checks pass before the one-byte write, or nothing is written:
   - **4a. Build gate (new).** `getprop ro.build.fingerprint` and the sha256 of `/proc/version` must equal the
      01.00.1400 values in `tables/build_1400.txt`. Reason: `SEL=0x17B6648` is the kernel's `selinux_state` address
      for 01.00.1400, but the radio firmware gate pins the Sparrow2 images, not the kernel, so after an update with an
      unchanged radio and a new kernel the old gates would pass (not verified on a real update). The values for
      01.00.1400, read on the maintainer's goggles on 10 December:
      - fingerprint `e3t/e3t_zv902/e3t_zv902:9/PD1A.180720.031/32055:userdebug/test-keys` (Android 9, sdk 28,
        `ro.build.version.incremental=32055`, `ro.product.name=e3t_zv902`)
      - `/proc/version` sha256 `3954e2bf0a784143f7e1a0ea57dfe3783412340953c3550398ab53546c90d47c` (kernel
        5.4.123-rt59)

      The gate refuses on an empty table or any other value. `getprop` works under enforcing (today it runs before the
      SELinux step).
   - **4b. Report gate.** `--sel-verified 0x17B6648@<boot_id>` must be given and its boot_id must equal the current one.
      The PC passes it only when its Goggles Link report shows `matches=1, candidates=$SEL` and the firmware handshake
      is 01.00.1400 or absent (as `analog_common.sh` `run_gl()` and `selinux_step()` check today). Without a PC there
      is no report; that case is not enabled now (section 10, R1).
   - **4c. Value check.** The 4 bytes at `SEL` read `0x01000100`.
   - **4d. Write.** One byte at `0x17B6649`, read back `0x00`, poll `getenforce` up to 60 s.

   Only `sh` and `busybox` run in this step, as today; our binaries do not run under enforcing (`analog_stop.sh`
   exits 0 under enforcing for this reason).
5. **Firmware gate.** `sha256sum` the Sparrow2 images in `/vendor/modem_firmware/sparrow2` against
   `tables/fw_1400.sha256` (as `analog_common.sh` `fw_gate()`), after permissive, as today.
6. **Files gate.** `sha256sum` every installed file against `manifest.sha256` **and** check the exec bit
   (`[ -x ]`), as `analog_common.sh` `gate_dev()`. A 644 file once passed a hash-only gate.
7. **Free space.** `/data` >= 50 MB; snapshot the dji_glasses pid and the coredump count. Wait for the
   `dji_glasses` process; `sys.boot_completed` is empty on 01.00.1400.
8. **Recovery-on-start** (section 6.3).

### 5.2 Start (`STARTING`)

1. **Radio bring-up with the hook** (today `s2_ap_bringup.py` `main()` plus `sparrow2_lk_dump.py`):
   `setprop dji.sdrs_agent_service 0`, gpio0 reset pulse, BootROM `2ca3:0040` -> `die_probe brload`, LK `18d1:d00d`,
   then through `s2_lkcon`: guard byte `mb 0x6110bcc9 0x57`, stage the 12 images, the omc pre-check, `fbdownload` the
   hook, `mc` into ITCM, omc slot `mw 0x898 0x00051001`, the L1C band-4 expansion with its `0a8009eb` check word, the
   optional mute-lock, the tbb redirect and the AP boot through `fbflash modem-sparrow-dsp`, wait for `2ca3:1020`,
   `setprop dji.sdrs_agent_service 1`, ping x5. The stages, band-4 and mute-lock tables and the hook sha become data
   files. **`touched` is written before the `setprop ... 0`.** Every bring-up exit, errors included, ends with
   `setprop dji.sdrs_agent_service 1`.
2. **Mute-lock.** Write only on a 5/5 STOCK match, read back, abort before the AP boot on any mismatch
   (`s2_ap_bringup.py` `l1c2_mutelock()`). While patched, the DJI digital link is dead until a plain bring-up restores
   the words. `cycle()` in `analog_common.sh` falls back to a plain bring-up when the words did not apply.
3. **Fast mode.** `fast 57000`, success = `status=0x00000000`.
4. **Arm check with retry and a coverage label.** `phstream 0 0x0c 0x140b4000 - secs=15`, classified as in
   `analog_common.sh` `arm_check()`; up to 3 bring-ups until GOOD.
   - **GOOD** = `covered_pct >= 88` **and** `trk_rejects < 100`.
   - **NOSTART** = `records == 0`.
   - **BADARM** = `records > 0` **and** `covered_pct < 75`: reported as **"bad arm state"**, never as "no
     transmitter". Today every non-GOOD arm already retries; BADARM changes the report, not the retry. 75 % is a
     starting value to confirm on hardware (R3, not verified). After the last retry: stop with "ARM STUCK BAD".

### 5.3 Run (`ANALOG`)

One supervisor, two shapes, one exit-policy parameter.

- **Continuous (default).** Daemon `--stream ... freq=F` and writer `sdr_plane_out --shm --front --ruler`, started
  once. The writer's `--seconds` is its own watchdog (1..3600 s) and it always exits and releases the plane; the
  supervisor starts it with the maximum and respawns it in place at expiry. Health check every 1 s: both pids alive,
  `analog.status` updated in the last 3 s, `live` lines growing (not verified). A dead child is respawned in place on
  the same frequency, with no bring-up and no ping gap. Whether the daemon accepts an unbounded `--seconds` is not
  verified; the 3600 s writer cap is from the source only.
- **Pieces (`--pieces 120`, PC option).** Today's loop (`analog_start.sh` `live_chunk()`): daemon and writer per
  piece, a `must` ping after each piece. Kept for the step-by-step migration (section 12) and as a fallback. The pieces
  exist only because the PC drives each piece through `adb shell` with a timeout; each piece boundary is a picture gap.
- `ulimit -c 0` before every launch.
- **Exit policy `--on-fail`** (the caller decides; both are built now):
  - `digital` (bench and PC; the only value accepted on hardware now): writer `rc != 0` -> NO PICTURE -> `STOPPING`;
    lost PONG -> `STOPPING` with the r8b recovery hook; 3 child failures within 60 s -> `STOPPING` (not verified);
    dead-man heartbeat lost -> `STOPPING`.
  - `hold` (menu and flight; designed and dry-tested, **refused on hardware** until the menu stage): ANALOG is left
    only on an explicit `stop`. A dead child is respawned in place with backoff (1, 2, 4 ... 30 s), keeping the tune; a
    lost PONG leads to a new bring-up on the same tune, staying in ANALOG; every event writes an alert into
    `analog.status` for the menu. The controller never switches to digital by itself here, because digital cannot show
    an analog transmitter. The release itself is "never in flight"; `hold` exists so the menu stage needs no rewrite.

### 5.4 Stop and status

- `stop` (`STOPPING`): `restore_all` (section 6.2), through the takeover of section 7.3.
- `status`: the state record + `analog.status` + `verdict`.

## 6. Records, `restore_all` and recovery

### 6.1 Records keyed by boot_id

`/data/local/tmp/odji` survives a power cycle; the radio RAM, the hook and the SELinux byte do not. AnalG3N keeps
its `.boot_id` and `DISABLED` files in a persistent folder for the same reason. So every record carries the `boot_id`
of the boot that wrote it.

State directory `/data/local/tmp/odji/ctl/`:

| File | Content |
|---|---|
| `state` | One line, written atomically (tmp + `mv`): `<STATE> boot_id=<id> t=<epoch> owner=<pid> start=<starttime> caller=<pc\|menu\|boot> policy=<digital\|hold> freq=<F> reason=<text>` |
| `lock/` + `lock/owner` | Directory lock (`mkdir` is atomic, as `analog_common.sh` `take_lock()` on the PC today). `owner` = `pid starttime boot_id verb caller` |
| `touched` | `boot_id t freq`. Written before the first radio write, removed only after a verified restore. A `touched` from another boot is removed with no radio action |
| `stop.req` | `boot_id t requester_pid`, written by `stop` |
| `alive` | The PC heartbeat (mtime only) |
| `watchdog` | `pid starttime boot_id` of the watchdog process |
| `.boot_id`, `boot_count`, `DISABLED` | The power-on case (section 8.3). Read and honoured from the first migration step on, though nothing writes `DISABLED` until a power-on hook exists |
| `session.log` | All output of the session and the watchdog. Rotated on each `start`: keep 5 (`session.log.1..4`), each capped at 2 MB by cutting the head, so `/data` never fills (not verified) |
| `verdict` | The last restore verdict (`RESTORED` / `NOT FULLY RESTORED`) with its boot_id |
| `cmd` | Later: the menu's command queue (section 8.2) |

**Liveness = pid + starttime + boot_id.** `starttime` is field 22 of `/proc/<pid>/stat`, parsed after the last `)`,
because field 2 (the name) may contain spaces. The owner is **live** only if all three match: same boot_id,
`/proc/<pid>` exists, same starttime. Otherwise the lock is stale: a pid from another boot can be reused by an
unrelated process, so `kill -0` alone is not enough. Reclaim: `mv lock lock.stale.$$` (an atomic rename, so only one
reclaimer wins), then `mkdir lock` (not verified on the device).

### 6.2 `restore_all`: the one undo every path calls

Called only by the current lock owner (the session itself, or a stopper that took over the lock):

1. `pkill daemon_s2_sdr_d; pkill sdr_plane_out`; delete half-written `.ph` files.
2. **The "touched in this boot" rule.** If `touched` is absent or from another boot: **no radio action** (the pkill
   above is harmless). The state stays `DIGITAL_STOCK` (another boot, or never touched) or `DIGITAL_HOOKED` (already
   restored in this boot). This is what makes `stop` on untouched goggles a no-op; today's `analog_stop.sh` runs the
   restore whenever SELinux is permissive.
3. Otherwise the existing sequence of `analog_common.sh` `restore_all()`: plain bring-up (r9, or r8b after a lost
   PONG), ping, `restore` x3, `fast 0`, read the 5 words, plane 4 off, ping, verdict. Verified (words STOCK and plane
   off) -> remove `touched`, `DIGITAL_HOOKED`. Not verified -> keep `touched`, `NEEDS_POWER_CYCLE`.
4. Each call on the goggles gets its own `timeout` (today `restore3()`, `fast()` and `words()` have none), so the whole
   function fits the 420 s `STOPPING` budget.

`restore_all` always ends in `DIGITAL_HOOKED`, because the plain bring-up loads the hook and the band-4 edits.

**`stop --stock` (designed, disabled until proven).** A hook-less return to stock: gpio0 pulse + `setprop
dji.sdrs_agent_service 0` then `1`, with no LK writes. Our LK dumper already ends that way and says the radio "returns
to stock 2ca3:1020" (`sparrow2_lk_dump.py` `restore_stock()`); AnalG3N's stop fallback works the same way. It is
offered only after a hardware test shows `2ca3:1020` again **and** a working DJI digital link. Until then the only way
to `DIGITAL_STOCK` is a power cycle, and `status` says so.

### 6.3 Recovery-on-start

Runs inside the session **after** the permission, SELinux, firmware and files gates (preflight step 8), because
`restore_all` needs our programs, which do not run under enforcing:

1. Records of other boots were already cleared in preflight step 1 (no radio action).
2. If `touched` is from this boot and the lock was reclaimed from a dead owner: run `restore_all` first. Verified ->
   continue the start. Not verified -> `NEEDS_POWER_CYCLE`, refuse the start.

This is the rollback for a dead PC or a crashed session. Today's exit traps (`analog_start.sh` and `analog_stop.sh`
`on_exit()`) cannot do it, because a trap dies with its process. In this design the watchdog normally restores before
the next verb ever sees the leftover.

## 7. Detached session, stop takeover and the dead-man watchdog

### 7.1 One launch shape for every caller

`odji_ctl start` validates the arguments, then starts the session detached and returns:

```
setsid nohup sh /data/local/tmp/odji/odji_ctl _session <args> </dev/null >>ctl/session.log 2>&1 &
```

`_session` ignores HUP and PIPE (`trap '' HUP PIPE`), writes all output to `session.log` (never to a caller's
terminal), takes the lock, writes `owner`, starts `_watchdog` the same detached way, and only then begins preflight.
`start` returns when `owner` shows the new pid (poll up to 5 s) and prints `session=<boot_id>/<pid>`. A pulled cable, a
sleeping PC or a closed menu therefore cannot hang up the session or kill a half-done restore by a write to a dead
stdout. `setsid` makes the owner a group leader, so a stopper can kill its whole group (owner + daemon, writer,
`s2_lkcon`) (not verified).

### 7.2 Owner duties

The owner checks `stop.req` at every step boundary and every second in the live loop; a TERM trap only sets a flag.
It never acts on a stop **inside the LK session** (the bring-up runs to its end or its 300 s timeout), then goes to
`STOPPING`. It rewrites `state` on every transition and re-checks the watchdog every 10 s (respawn once if dead).

### 7.3 `stop`: the takeover

1. No owner, or a stale owner (section 6.1): reclaim the lock; if `touched` is from this boot, run `restore_all`
   itself; otherwise print the state (no-op).
2. Live owner: write `stop.req`, send TERM to the verified owner pid, and wait until the state leaves `STARTING`,
   `ANALOG` and `STOPPING`. Wait budget = the rest of a bring-up in progress (up to 300 s) + the `STOPPING` budget
   (420 s). The owner restores by itself and releases the lock.
3. Budget over: KILL the owner's process group, run `setprop dji.sdrs_agent_service 1`, reclaim the lock, run
   `restore_all` once. Verified -> `DIGITAL_HOOKED`; otherwise `NEEDS_POWER_CYCLE`.

This covers Ctrl-C on the PC (`odji_ctl stop`), the PC exit trap, and later the menu's DIGITAL entry.

### 7.4 `_watchdog`: the dead-man

A separate detached loop (every 2 s) that enforces the timeouts of section 4.3:

- Owner dead (the pid + starttime + boot_id check fails) while the state is `PREFLIGHT`, `STARTING`, `ANALOG` or
  `STOPPING`: act as the stopper (takeover step 1 or 3).
- State older than its timeout: act as the stopper (takeover step 2, then 3).
- Caller `pc` with `--on-fail digital`: `ctl/alive` older than 45 s (90 s grace after start) -> stop request. The PC
  runs `odji_ctl alive` every 2 s (the pattern of the Goggles Link keep-alive watchdog).
- It exits when the state is `DIGITAL_*` or `NEEDS_POWER_CYCLE`.

Owner and watchdog watch each other. If both die at once (for example both are killed with their parent's process
tree, R10), only the next verb's recovery (section 6.3) is left, and a power cycle still resets the radio.

## 8. Entry points: all call the same verbs

### 8.1 Now: the PC (the only wired-up caller)

**Stays on the PC:** Goggles Link service mode + root adbd + the SELinux report and the firmware handshake (nothing on
the goggles replaces it, R1); `adb push` + the host sha check of the release (`analog_common.sh` `host_gate()` and
`gate_dev()`); log pull and the summary.

**Moves into the controller:** the device, permission, build, SELinux value and write, firmware, files and free-space
gates; the whole bring-up, the arm retries, scan, tune, the live supervisor, `restore_all`, the watchdog.

**How the PC calls it:**

1. Goggles Link -> host gate -> push + verify (as today).
2. Read the goggles' boot_id. If the report shows `matches=1, candidates=$SEL` and the handshake is 01.00.1400 or
   absent, pass `--sel-verified $SEL@<boot_id>`.
3. `adb shell sh /data/local/tmp/odji/odji_ctl start --caller pc --on-fail digital [--pieces 120] [freq]`. It returns
   at once.
4. Every 2 s: `odji_ctl alive` + read the new lines of `session.log` + `status`, until the state is terminal.
5. Ctrl-C or the exit trap: `adb shell sh .../odji_ctl stop`, then keep reading until `DIGITAL_*` or
   `NEEDS_POWER_CYCLE`. If adb is gone, print: "the goggles restore by themselves within about a minute (watchdog); to
   be sure, power them off and on".
6. Pull `session.log`, `state`, `verdict` and the summary.

Speed: the same binaries with the same flags as today (`DF` in `analog_common.sh`); decisions run on the goggles. The
new cost is one short `adb shell` every 2 s for heartbeat and log; the old chain already kept two long `adb shell` per
piece. The wall clock is compared in migration step 7.

### 8.2 Later: a menu item as a thin trigger with ack (designed, not built)

natartos' menu runs `system(command)` on a tap, and `system()` forks a child **inside dji_glasses**. Running the
controller from there is rejected:

- The controller does not restart dji_glasses. The writer hides the GUI through a flock handshake with the natartos
  overlay inside the running dji_glasses (`sdr_plane_out.c`), and the release counts a changed dji_glasses pid as an
  anomaly (`analog_common.sh` `restore_all()`).
- A `system()` child stays in dji_glasses' service cgroup. `setsid` changes the session, not the cgroup, so an init
  stop or reap of the UI service would kill the controller, daemon and writer with no restore (not verified: based on
  how AOSP init stops a service; the init version on 01.00.1400 is not checked).
- natartos' loader counts every start and enters safe mode at 5, and the counter resets only after 30 s of life; its
  inject script gives up after 5 exits in 120 s and leaves no UI. Deliberate dji_glasses restarts would walk that
  counter toward safe mode.

**Decision: the menu is a thin trigger.** Each menu entry's `command` only appends one line to `ctl/cmd` and exits at
once: `seq=<n> verb=<analog|digital> freq=<F> armed=<0|1|?>`. The consumer is a long-lived `_supervisor` (the
`_session` + `_watchdog` pair in idle mode) started **outside the UI process tree**: by a PC session today, by the
power-on hook later. It reads `ctl/cmd` by offset, snapshots the end of the file at its own start so old lines never
replay, and **acks each `seq`** in `analog.status`. No ack within 2 s -> the menu shows "controller not running".

- **Armed interlock:** the supervisor refuses `analog` unless `armed=0` (fail closed). Only the UI knows the armed
  state, so the menu mod writes it into the command line. The data source for "armed" on 01.00.1400 is not known;
  until it is found, the menu's analog entry is refused.
- Do not restart dji_glasses. If a later step ever needs it: wait out the 30 s health window or reset
  `/data/.natartos_bootcount` after it, and start stock dji_glasses if the inject script gives up.
- The menu exists only in a natartos session; the PC verb path stays the fallback. The menu mod changes only its menu
  entries (no log deletion, no wallpaper or theme changes). The menu shows `DIGITAL_STOCK` vs `DIGITAL_HOOKED`.

### 8.3 Later: the `boot` verb, crash counter and kill switch (designed, **not installed**)

**The `boot` verb** is built in migration step 0 and is the only thing any power-on hook may call. In this order, and
it never touches the radio:

1. Read `/proc/sys/kernel/random/boot_id`; if it equals `ctl/.boot_id`, exit (once per boot). Write `.boot_id`.
2. **Counter first:** `boot_count += 1` (consecutive unclean boots). At 3, write `DISABLED` and exit. No time window:
   one crash per boot would defeat it.
3. Exit if `DISABLED` exists (the **kill switch**), or in charger boot mode.
4. Clear records of other boots (`state` -> `DIGITAL_STOCK`, stale `touched`, `lock`, `stop.req`).
5. Start the idle `_supervisor` for the menu, in digital, never analog.
6. The supervisor marks the boot clean (`boot_count = 0`) after it and the UI have run healthy for N s, render-aware
   if a frame signal exists.

`enable` is the inverse of the kill switch. The boot counter, the once-per-boot `.boot_id` and the `DISABLED` file
follow AnalG3N's approach.

**Hook options, ranked by risk to a single headset** (none is chosen; the owner has deferred the hook):

| Option | What it is | Risk | Verdict |
|---|---|---|---|
| A. init `.rc` service | A `/vendor/etc/init` entry running `sh odji_ctl boot` | **High until proven otherwise.** Needs `/vendor` rw at install and a SELinux domain for the service; a new domain needs vendor policy edits, which are boot-critical; the rights of an existing domain for our files are not verified | The only remaining candidate. Built only after a hardware proof that it needs no policy edit and that `boot` runs in that domain under enforcing, doing file operations only |
| B. `gps.default.so` DT_NEEDED patch | An 18-byte `.dynstr` patch so `dji_sys` loads an extra library | **High.** `dji_sys` owns the USB gadget; a bad library needs a physical power cycle | Rejected |
| C. `/data` boot script | An opt-in block in a DJI boot script | Unproven: the `/data` mapping path failed in AnalG3N's tests | Research item only |

**R1 applies at power-on too:** our programs do not run under enforcing, and nothing provides permissive at boot. That
is why `boot` only does file operations and starts an idle supervisor; analog from the menu after a boot without a PC
stays blocked until R1 is solved.

**Physical override:** today a power cycle gives stock, because nothing starts at power-on. Once any hook is
installed, that is no longer guaranteed for the UI side. What remains: the radio always boots stock because `boot`
never touches it; 3 unclean boots set `DISABLED`; a charger-mode boot skips the hook. There is no verified button
combination for an override; do not claim one.

**Full rollback (uninstall to byte-identical stock):** write `DISABLED`, `stop` (`restore_all`), restore the stock UI;
then remount `/vendor` rw, remove every path of the install manifest, restore any modified stock file from a bit-exact
backup, `sync`, remount ro, and **verify**: re-`sha256sum` every manifest path and compare with the recorded stock
sha, or confirm absence for added files. Also remove the `/data` state (`.natartos_bootcount`, `.natartos_status` and
our `ctl/` folder). Soft rollback without touching `/vendor`: `DISABLED` makes the next boot skip the hook.

## 9. File layout and versioned install

**Now (PC start):** everything under `/data/local/tmp/odji`. The files **persist across a power cycle** and do nothing
on their own; every change to the radio, the display and SELinux is in RAM and is undone by a power cycle. That is why
the records carry the boot_id.

```
/data/local/tmp/odji/
  odji_ctl                     the controller script
  s2_lkcon                     the LK UART helper (new)
  daemon_s2_sdr_daemon_r11     \
  s2_usb3_ctl_b9                > existing binaries (sha-pinned)
  die_probe                    /   (today at /data/local/tmp/die_probe)
  plane4/sdr_plane_out         the writer (today under $T/plane4)
  hooks/s2_ap_hook_g3_r9.bin   sha de231250..., every bring-up
  hooks/s2_ap_hook_g3_r8b.bin  sha a7bf7ef1..., recovery after a lost PONG
  tables/channels.tbl, stages.tbl, band4.tbl, mutelock.tbl, fw_1400.sha256, build_1400.txt
  manifest.sha256              sha256 + mode of every file above
  ctl/                         state, lock/, touched, stop.req, alive, watchdog, cmd, .boot_id, boot_count,
                               DISABLED, session.log[.1..4], verdict
  analog.status, scan-results.txt   (written by the daemon)
```

**Later (persistent install):** `/vendor/natartos/apps/analog/`. `/system` is never touched. The `/vendor` write is a
separate one-off stage approved by the owner, with its own backup. The layout mirrors `/data`; the controller differs
only by a `$ROOT` variable, and `ctl/` stays on `/data` (not verified).

**Versioned install with a sha256 manifest:** each install is a version folder; `manifest.sha256` lists every file
with its sha256 and mode; atomic per-file write (skip if equal, push to `.tmp`, check the sha, `mv -f`). For a
`/vendor` install only: gate before the remount (not dm-verity, product `e3t_zv902`, free space) and remount ro in a
`finally`, verified with `mount`. Rollback is verified the same way: every manifest path is re-hashed against the
recorded stock sha, or confirmed absent (section 8.3).

## 10. Open problem R1 and other risks

**R1: root and SELinux permissive without a PC.** Today Goggles Link, run from the PC, gives root adbd and the SELinux
report at each power-on. Nothing in our code does that on the goggles, and our programs do not run under enforcing.
**Decision:** out of scope now (owner: PC only). The controller refuses cleanly without permission. **Analog from the
menu or at power-on without a PC is blocked until R1 is solved.**

Other risks and the decision on each:

- **R2, LK console:** the `s2_lkcon` helper (section 1).
- **R3, BADARM threshold 75 %:** confirm on hardware against captures like `dry/arm_bad.txt` vs no transmitter
  (not verified).
- **R4, applets:** checked on 01.00.1400 (section 2).
- **R5, menu in the UI process tree:** thin trigger + supervisor outside the UI tree (section 8.2).
- **R6, stale records after a power loss:** boot_id in every record, pid + starttime liveness, recovery after the
  gates (sections 6.1, 6.3).
- **R7, mute-lock leaves digital dead if not restored:** write only on 5/5 STOCK, a plain bring-up restores, words
  verified before `RESTORED`.
- **R8, a single headset:** reject hook options B and C and any other SELinux poke; A only after the proof in 8.3.
- **R9, licence of a natartos menu mod:** the mod is AGPL-3.0; the controller is a separate program; the release is
  already AGPL-3.0-or-later.
- **R10, the detached session still has a parent tree:** started from `adb shell` it lives under adbd; if adbd is
  restarted (for example `adb root` or `unroot` mid-session), init may kill its tree, watchdog included (not
  verified). The PC never restarts adbd during a session; the next verb's recovery and a power cycle cover the rest.
- **R11, DIGITAL after a session is not stock:** two DIGITAL states shown to every caller; `stop --stock` only after a
  hardware proof. Whether the band-4 edits change DJI digital behaviour in flight is unknown.
- **R12, a firmware update (for example 01.00.1600) with an unchanged radio:** the build gate refuses any `devmem` on
  another kernel; the values for a new firmware are captured on hardware first.

## 11. What must not change

- **Latency path:** the picture is written by our `sdr_plane_out` on the VIDEO0 plane (VOP 0) from the daemon's
  shared rows. dji_glasses is not in the picture path. The controller only orchestrates; the daemon keeps SCHED_FIFO on
  CPUs 2-3 with `mlockall`.
- **Safety:** never write `/system`; no `/vendor` writes now. All radio changes are volatile. No SELinux change beyond
  the one checked byte, now with the build gate added.
- **Gate order:** permission and SELinux before the firmware gate, as today.
- **Mute-lock discipline:** write only on 5/5 STOCK, restore through a plain bring-up, so the DJI digital link is
  never left half-patched.

## 12. Migration order (each step small and testable without a drone)

The release keeps working at every step: the bash scripts stay the shipped path until step 7, and the PC switches to
a controller function only after that function exists and has passed its tests.

**Reference trace first.** The Python bring-up has no dry mode, and the recorded dry bring-up is one output line
(`dry/bringup_plain.txt`). So before porting, record a reference command trace on the PC: run the bring-up (plain and
mute-lock) with a mock `adb` first on `PATH` (the release already puts the adb folder first on `PATH` for the
bring-up). The mock logs every argv and stdin line and answers from recorded replies, including the LK console, which
is itself an `adb shell` loop that reads command lines from stdin and expects `]` prompts. `restore3`, `fast`, `words`
and `plane_off` already print their commands in `--dry`. Each ported function is diffed against this trace.

| Step | What | Dry (host) | Hardware (maintainer) |
|---|---|---|---|
| 0 | Scaffold: all verbs incl. `boot`, `alive`, `enable`; state record with boot_id; lock with pid + starttime + boot_id and stale reclaim; `touched`; `stop.req`; detached `_session`; `_watchdog` skeleton; `DISABLED` and `boot_count` honoured; log rotation; no radio code | Records from another boot -> `DIGITAL_STOCK` with no radio action; a reused pid with another starttime -> stale lock reclaimed | `stop` and `boot` on untouched goggles are no-ops (state `DIGITAL_STOCK`) |
| 1 | Reference trace, committed with the mock | - | - |
| 2 | `s2_lkcon` + bring-up port | The controller trace equals the reference trace | One plain bring-up to a PONG, then the **bash** `analog_stop.sh` restores -> `RESTORED` |
| 3 | `restore_all` port; only now the PC stop and exit trap call `odji_ctl stop` | Trace equals `analog_stop.sh --dry`; kill tests: owner killed in LK -> stopper runs `setprop dji.sdrs_agent_service 1` + `restore_all`; budget over -> `NEEDS_POWER_CYCLE` | Words STOCK, plane 4 off, `RESTORED`, state `DIGITAL_HOOKED`; a stop takeover against a live idle session; **no kill inside the LK session on hardware** |
| 4 | Gates in today's order (device, permission, build, `--sel-verified`, value, write, firmware, files, free space) | Each refusal fires on a broken reply | Build values captured (done for 01.00.1400, section 5.1); all gates pass on healthy goggles; a wrong firmware list or build value refuses with nothing written |
| 5 | Arm retries + BADARM | `dry/arm_bad.txt` -> BADARM retry; `dry/arm_good.txt` -> GOOD | GOOD within 3 bring-ups; no transmitter -> NOSTART |
| 6 | Scan, tune, live supervisor, watchdog + heartbeat | Continuous and `--pieces`; heartbeat loss -> stop; `hold` respawns in place | Bench analog transmitter, no drone: live picture, then `stop`; unplug the cable for 60 s and see the watchdog restore by itself |
| 7 | Shrink the PC scripts to Goggles Link -> push + verify -> `odji_ctl` -> heartbeat and log -> pull; delete the bash bring-up copy | Full PC flow | Full PC flow; wall clock no slower than before the migration |
| 8 | Menu mod, the thin trigger of 8.2 (build only on the owner's word) | - | - |
| 9 | Power-on hook: design only; no hook code (the `boot` verb, the counter and `DISABLED` exist from step 0) | - | - |

Pass criteria for every hardware step: the goggles end in `DIGITAL_HOOKED` or `DIGITAL_STOCK` (never an unverified
DIGITAL), verdict `RESTORED` where a restore ran, no new coredumps, dji_glasses pid unchanged, and no power cycle
needed.

## 13. Tests

### 13.1 What a helper can test without goggles

Everything below runs on a PC (Linux, macOS or Git Bash) and touches no device.

**Setup.**

- A **fake `adb`** first on `PATH` that logs every argv and stdin line and answers each command from the recorded
  replies in [`release/v0.1/dry/`](../../release/v0.1/dry/) (bring-up plain and with mute-lock, arm good and bad,
  fast, restore, scan, words stock and patched, writer, daemon, Goggles Link report). **No invented replies:** a
  failure is injected only as an exit code, empty output or a missing file.
- For the controller itself, the same idea with `$ROOT` pointing to a temporary folder, so `ctl/` and the installed
  files live on the host (a suggestion for the test harness, not part of the design text).
- Run the controller under `busybox ash` or `dash` **and** bash, to catch bashisms that mksh on the goggles would
  reject. Use `busybox awk` only.

**Checks for every verb:** the expected final state, the exact commands sent, and that `restore_all` ran on every
path that touched the radio (and did **not** run a radio action on paths that did not).

**Failure injection** (expected result in the right column):

| Injected failure | How to inject | Expected |
|---|---|---|
| SELinux enforcing, no `--sel-verified` | The permission probe returns empty output or a non-zero code | Read as not permissive (fail closed); refused at preflight step 4 with nothing written; back to the state it found; no binary started |
| `--sel-verified` with another boot_id | Test argument | Refused at step 4b, nothing written |
| Wrong build value or empty `build_1400.txt` | Missing or empty table file | Refused at step 4a, nothing written |
| Wrong file hash | Change a file in the temporary `$ROOT` | Refused at the files gate, no radio write |
| Non-executable file | `chmod 644` one binary in the temporary `$ROOT` | Refused at the files gate even though the sha matches |
| Timeout of a remote call | The fake returns exit code **136** (the `-s KILL` timer) | Classified as a timeout; a state transition, never a hang; after a radio write it goes through `STOPPING` |
| SIGTERM of a remote call outside a stop | The fake returns exit code **142** | Classified as an error, not a timeout; after a radio write it goes through `STOPPING` |
| `dji_glasses` missing | The pid query returns empty output | Preflight waits within its budget, then refuses with nothing written |
| Stale records from another boot_id | `state`, `touched`, `lock/owner` and `stop.req` written with a different test boot_id | Read as `DIGITAL_STOCK`, cleared by the next verb, **no radio command sent** |
| Reused pid with another starttime | `lock/owner` with a live pid and a wrong starttime | Lock treated as stale and reclaimed |
| Controller killed mid-start | Kill the `_session` process group while the fake bring-up is running | Watchdog or the next `stop` takes over: `setprop dji.sdrs_agent_service 1` is sent, `restore_all` runs; the end state is `DIGITAL_HOOKED` on a verified restore, otherwise `NEEDS_POWER_CYCLE` |
| `STOPPING` budget over | The fake bring-up never returns within the budget | Process group killed, `setprop dji.sdrs_agent_service 1`, `NEEDS_POWER_CYCLE`; `start` then refuses |
| Restore not verified | `dry/words_patched.txt` after the restore | `NEEDS_POWER_CYCLE`, `touched` kept, verdict `NOT FULLY RESTORED` |
| Arm BAD then GOOD | `dry/arm_bad.txt`, then `dry/arm_good.txt` | Reported as "bad arm state", one more bring-up, then `ANALOG` |
| Arm stuck BAD | `dry/arm_bad.txt` for all 3 bring-ups | "ARM STUCK BAD", through `STOPPING` |
| Heartbeat lost (caller `pc`, `--on-fail digital`) | Stop calling `alive` | Stop request after 45 s (90 s grace at start), then `STOPPING` |
| `stop` and `boot` on untouched goggles | No `touched` file | No radio command sent; state `DIGITAL_STOCK` |
| Crash-loop guard | Call `boot` with a new test boot_id 3 times without a clean mark | `DISABLED` written; `boot` exits; `enable` resets it |
| `--on-fail hold` or `--caller menu` with the hardware flag | Test argument | Refused on hardware; accepted only in the dry run |

**Negative control:** a controller without the `restore_all` trap must fail at least one test.

### 13.2 What only the maintainer runs on hardware

Helpers do not run the controller on real goggles for this task and install nothing that starts at power-on. The
hardware column of section 12 is the maintainer's: the no-op `stop` and `boot`, the first plain bring-up with the bash
restore, `restore_all` to `DIGITAL_HOOKED`, the stop takeover against a live idle session, the gates on healthy and on
wrong values, the arm retries, the live run with a bench transmitter and the cable-pull watchdog test, and the full PC
flow with its wall clock. Also only on hardware: the `stop --stock` proof, the BADARM threshold (R3), the adbd restart
case (R10), the daemon with an unbounded `--seconds`, and the data source for "armed". Kills inside the LK session are
tested in the dry run only, never on hardware.

## 14. Not verified

- Who provides root + permissive without a PC (R1).
- Whether a detached process started from `adb shell` survives an adbd restart (R10), and the Android init behaviour.
- Whether the daemon accepts an unbounded `--seconds` (continuous run); the writer cap of 3600 s is from the source
  only.
- Whether `stop --stock` (gpio0 + agent 0/1, no LK writes) gives a working DJI digital link.
- The data source for "aircraft armed" on 01.00.1400.
- The 75 % BADARM threshold against real captures (R3).
- That `/dev/ttyS1` (it exists on 01.00.1400) is the LK console in every case.
- All timeouts, the log cap and the health-check intervals are initial values.
- Checked on 01.00.1400 on 10 December: the build fingerprint and the `/proc/version` sha, the shell (mksh), the
  applets and the toybox `timeout` exit codes.
