# Design: Pilot-Triggered Analog Mode from the Goggles Menu and After Reboot, with Crash Guard and Rollback

**Status:** Design only (no code changes, no device installation, nothing run on goggles).  
**Target branch:** `task/menu-integration` (design for issues [#38](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/38) and [#76](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/76)).  
**Target hardware & firmware:** DJI Goggles 3 (`e3t_zv902`), firmware `01.00.1400` (build `32055`) only.  
**AI model used for this design:** Gemini.

> **12 December rule update (Issues #38 and #76):**
> 1. **Nothing may start analog automatically at boot.** Any boot-time hook (`odji_ctl boot`) only checks state, updates the crash-loop guard, and starts an idle supervisor in DJI stock digital mode (`DIGITAL_STOCK`). Analog radio mode starts **only** on a deliberate pilot action (menu press or PC command).
> 2. **Persistent writes (`/vendor` included) are allowed only after a complete rollback plan is written first:** dual SHA-256 backups (PC and goggles), a tested restore command with readback verification, a firmware reinstall recovery path (DJI Assistant 2), and explicit informed owner consent (`"yes"`, default off).
> 3. **Strictly off-limits forever:** `/system`, the bootloader (`mmcblk0boot0`/`mmcblk0boot1`, `bootarea.img`, `lk.img`, `env` / `UNR0`), OTP (`burn_otp`, `pro_sparrow2`), Iris display processor registers/timing, and `/vendor/modem_firmware`.

---

## Sources Read & Commit Inventory

This design relies strictly on inspected local checkouts and recorded output:

| Source | Exact Commit / Ref Checked | Relevant Files & Notes |
|---|---|---|
| `AndriiShramko/shramko-analog-fpv-link` (`task/menu-integration`) | `fd9940faf038736c5478f36ba85c4bf5b61ac9ca` | [`docs/tasks/menu-integration.md`](../tasks/menu-integration.md), [`docs/KNOWLEDGE.md`](../KNOWLEDGE.md), [`docs/PLAN.md`](../PLAN.md), [`docs/contribute/README.md`](../contribute/README.md), [`SECURITY.md`](../../SECURITY.md), [`THIRD_PARTY.md`](../../THIRD_PARTY.md), [`release/v0.1/README.md`](../../release/v0.1/README.md), [`release/v0.1/analog_common.sh`](../../release/v0.1/analog_common.sh), [`release/v0.1/source/writer/stream/plane/sdr_plane_out.c`](../../release/v0.1/source/writer/stream/plane/sdr_plane_out.c) |
| `AndriiShramko/shramko-analog-fpv-link` (`task/goggles-controller`) | `29c3c84ff038736c5478f36ba85c4bf5b61ac9ca` | [`goggles-controller.md`](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/29c3c84ff038736c5478f36ba85c4bf5b61ac9ca/docs/tasks/goggles-controller.md), [`goggles-controller-spec.md`](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/29c3c84ff038736c5478f36ba85c4bf5b61ac9ca/docs/tasks/goggles-controller-spec.md) |
| `AndriiShramko/shramko-analog-fpv-link` (`main` & issues `#38`, `#76`, `#83`) | `28816b8c0eb7251872111438b56515dcb2fd7081` | [`SAFETY.md`](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/28816b8c0eb7251872111438b56515dcb2fd7081/SAFETY.md), [`DISCLAIMER.md`](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/28816b8c0eb7251872111438b56515dcb2fd7081/DISCLAIMER.md), [Issue #38](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/38), [Issue #76](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/76), [PR #83](https://github.com/AndriiShramko/shramko-analog-fpv-link/pull/83) |
| `grom-labs/natartos` (pinned commit) | `f51ba1de3c288e4bd931928750f281b464577c9e` | **Discrepancy note:** The commit pinned in [`THIRD_PARTY.md`](../../THIRD_PARTY.md) contains `mods/eyepiece/bridge`, not `mods/menu/`, `src/natartos_loader.c`, or `deploy/`. |
| `grom-labs/natartos` (`HEAD` inspected) | `82f1a7da1748f690eb1031bb391666ec09508278` | [`include/natartos_common.h`](https://github.com/grom-labs/natartos/blob/82f1a7da1748f690eb1031bb391666ec09508278/include/natartos_common.h), [`mods/menu/mod.c`](https://github.com/grom-labs/natartos/blob/82f1a7da1748f690eb1031bb391666ec09508278/mods/menu/mod.c), [`mods/menu/RE_MENU.md`](https://github.com/grom-labs/natartos/blob/82f1a7da1748f690eb1031bb391666ec09508278/mods/menu/RE_MENU.md), [`MOD_SPEC.md`](https://github.com/grom-labs/natartos/blob/82f1a7da1748f690eb1031bb391666ec09508278/MOD_SPEC.md), [`src/natartos_loader.c`](https://github.com/grom-labs/natartos/blob/82f1a7da1748f690eb1031bb391666ec09508278/src/natartos_loader.c), [`deploy/inject.sh`](https://github.com/grom-labs/natartos/blob/82f1a7da1748f690eb1031bb391666ec09508278/deploy/inject.sh), [`deploy/README.md`](https://github.com/grom-labs/natartos/blob/82f1a7da1748f690eb1031bb391666ec09508278/deploy/README.md), [`mods/doom/mod_menu.c`](https://github.com/grom-labs/natartos/blob/82f1a7da1748f690eb1031bb391666ec09508278/mods/doom/mod_menu.c) |
| `0x796935/AnalG3N` (`HEAD` inspected) | `7122be1c1148c580fd0dd0109c82c0522c9f799c` | [`findings/root-and-security/selinux-and-injection.md`](https://github.com/0x796935/AnalG3N/blob/7122be1c1148c580fd0dd0109c82c0522c9f799c/findings/root-and-security/selinux-and-injection.md), [`g3-root-and-comparison.md`](https://github.com/0x796935/AnalG3N/blob/7122be1c1148c580fd0dd0109c82c0522c9f799c/findings/root-and-security/g3-root-and-comparison.md), [`bootchain-ab-and-recovery.md`](https://github.com/0x796935/AnalG3N/blob/7122be1c1148c580fd0dd0109c82c0522c9f799c/findings/root-and-security/bootchain-ab-and-recovery.md), [`n3-root-and-persistence.md`](https://github.com/0x796935/AnalG3N/blob/7122be1c1148c580fd0dd0109c82c0522c9f799c/findings/root-and-security/n3-root-and-persistence.md), [`sdr/odji_boot.c`](https://github.com/0x796935/AnalG3N/blob/7122be1c1148c580fd0dd0109c82c0522c9f799c/sdr/odji_boot.c), [`sdr/odji_boot.sh`](https://github.com/0x796935/AnalG3N/blob/7122be1c1148c580fd0dd0109c82c0522c9f799c/sdr/odji_boot.sh), [`sdr/odji_uninstall.sh`](https://github.com/0x796935/AnalG3N/blob/7122be1c1148c580fd0dd0109c82c0522c9f799c/sdr/odji_uninstall.sh), [`mods/loader/loader.c`](https://github.com/0x796935/AnalG3N/blob/7122be1c1148c580fd0dd0109c82c0522c9f799c/mods/loader/loader.c), [`mods/mods/switch-aircraft/switch_aircraft.c`](https://github.com/0x796935/AnalG3N/blob/7122be1c1148c580fd0dd0109c82c0522c9f799c/mods/mods/switch-aircraft/switch_aircraft.c), [`mods/mods/analog-menu/analog_menu.c`](https://github.com/0x796935/AnalG3N/blob/7122be1c1148c580fd0dd0109c82c0522c9f799c/mods/mods/analog-menu/analog_menu.c), [`installer/installer.py`](https://github.com/0x796935/AnalG3N/blob/7122be1c1148c580fd0dd0109c82c0522c9f799c/installer/installer.py), [`installer/README.txt`](https://github.com/0x796935/AnalG3N/blob/7122be1c1148c580fd0dd0109c82c0522c9f799c/installer/README.txt) |

### Architectural Reality Check: R1 Under Cold Boot

Before choosing any boot mechanism, one constraint governs everything on DJI Goggles 3 `01.00.1400`:

1. **Both SELinux Permissive and root ADB reset on power-off.** In `goggles-controller-spec.md` (`§6.1`, `§10`, `§14`, commit `29c3c84`), `"/data/local/tmp/odji survives a power cycle; the radio RAM, the hook and the SELinux byte do not."` Service mode (root `adbd`) and the SELinux byte (`SEL=0x17B6648`) come from the PC via Shramko Goggles Link on each session.
2. **Consequence for boot vs. analog start:** Even when a persistent `/vendor` hook survives reboot and runs `odji_ctl boot` inside `u:r:dji_services:s0` (keeping the goggles 100% in `DIGITAL_STOCK` and injecting the menu item), starting analog radio (`PREFLIGHT` step 4 -> `STARTING` -> Sparrow2 LK/USB3 + `/dev/mem` + `setprop dji.sdrs_agent_service 0`) **still requires SELinux Permissive / root capabilities (`R1`)**. Under stock SELinux Enforcing with no PC session, `odji_ctl` preflight step 4 fails closed (`ERROR: SELINUX`) before touching Sparrow2 (`goggles-controller-spec.md §5.1, §8.3, §10`).
3. **Design split:** Sections 1–2 evaluate where a boot-surviving supervisor (`odji_ctl boot`) can live and how it rolls back cleanly; Sections 3–6 specify the controller-backed menu item, crash guard, and every failure sequence so that both today's PC-session flow and a future R1-solved flow call the exact same `odji_ctl` interface without rewrites.

---

## 1. Candidate Locations for a Post-Reboot Entry (`odji_ctl boot`) on G3 `01.00.1400`

None of the paths below modify `/system`, OTP, bootloader partitions (`mmcblk0boot0`/`boot1`, `env`), Iris timing/registers, or `/vendor/modem_firmware`.

### Comparison Matrix

| Option | Target Path(s) | Survives Power Cycle? | Starts Analog at Boot? | Works Without PC (`boot` + Menu)? | One-Command Removal | Failure Blast Radius | Status / Recommendation |
|---|---|---|---|---|---|---|---|
| **0 (Current Baseline)** | `/data/local/tmp/odji/` | Files yes; active hooks **no** | No | No (needs PC `toolya`/`Goggles Link` each session) | Yes (`rm -rf /data/local/tmp/odji ...`) | Zero (power cycle = 100% stock) | **Active default today** |
| **1 (AnalG3N Pattern)** | `/vendor/lib64/gps.default.so` (18 B `DT_NEEDED`) + `/vendor/lib64/libodji_boot.so` + `/vendor/odji/` (`chmod 755` / `vendor_file`) + `/data/local/tmp/odji/ctl/` | Yes | **No** (`boot` only starts idle `_supervisor` + `dji_glasses` mods) | UI menu works in digital; analog `PREFLIGHT` still blocked without R1 | Yes (restore backed-up `gps.default.so` + `rm -rf /vendor/odji` + `sha256` readback) | **High** (`dji_sys` loads `gps.default.so`; bad `.so` drops USB `2ca3:0020`, needs reboot or A/B / firmware flash) | **Candidate 1B** (needs G3 `01.00.1400` `dlopen` + hardware rollback test) |
| **2 (Vendor Init Service)** | `/vendor/etc/init/odji.rc` + `/vendor/natartos/apps/analog/` + `/data/local/tmp/odji/ctl/` | Yes | **No** (`odji_ctl boot` only) | UI menu / `_supervisor` starts if existing domain permits | Yes (`rm` `.rc` + `/vendor/natartos/apps/analog` + readback) | **Medium–High** (boot-phase init service; requires valid SELinux domain without policy edit) | **Candidate 1A** (`goggles-controller-spec.md §8.3`, unverified SELinux domain on `01.00.1400`) |
| **3 (`/blackbox` or `/data/dji`)** | `/blackbox/system/sys_perf/{0..3}` (`tar`) or `/data/dji/boot-adb.sh` | Partial / No | No | Unreliable / fails SELinux map | Yes | Low (cleared or stock-checked) | **Rejected** (`n3-root-and-persistence.md:19-30`, `odji_agent.sh:295-400`) |
| **4 (Rejected Vectors)** | `dji_blackbox` 19/31, `dji_config_store`, `wrap.*`, `mount --bind`, `/data` `LD_PRELOAD` | N/A | N/A | Blocked on G3 `01.00.1400` Enforcing | N/A | N/A | **Rejected** |

### Option 0: Session-Only `/data/local/tmp/odji/` (Current Baseline)
- **What & where it writes:** Binaries, tables, `odji_ctl`, and `ctl/` state live under `/data/local/tmp/odji/`; `natartos` mods today are pushed to `/vendor/natartos/` by Shramko Goggles Link and started manually from PC (`natartos` `deploy/README.md:3-23`, `82f1a7da`). Note that `dji_services` cannot execute or `mmap`/`LD_PRELOAD` binaries directly from `/data/local/tmp/*` under SELinux Enforcing (`selinux-and-injection.md:11-12`, `7122be1c`).
- **Power-cycle survival:** `/data/local/tmp/odji/` files survive reboot, **but** no hook runs at boot. Radio hook, SELinux permissive byte, and running `natartos` menu overlay disappear (`deploy/README.md:5, 18-23`; `goggles-controller-spec.md §9`).
- **Removal:** Single PC command deletes `/data/local/tmp/odji` (`SAFETY.md`, `28816b8c`). Zero `/vendor` mutation.
- **How it fails:** If the PC disconnects, `_watchdog` restores stock digital (`DIGITAL_HOOKED`). After any power cycle, goggles boot 100% stock digital, which is why this remains the safest baseline when R1 is unsolved.

### Option 1: `/vendor/lib64/gps.default.so` `DT_NEEDED` Constructor + `/vendor/odji/` (AnalG3N Architecture)
- **What & where it writes:**
  1. Adds an 18-byte string replacement inside the `.dynstr` section of `/vendor/lib64/gps.default.so`: replaces unused `libandroid_net.so\0` with `libodji_boot.so\0` (`NEW_NEEDED` / `OLD_NEEDED`, identical file size, leaving ELF layout intact; `installer/installer.py:1273-1383`, `7122be1c`).
  2. Places `/vendor/lib64/libodji_boot.so`, `/vendor/odji/odji_boot.sh`, `/vendor/natartos/...` (`chmod 755`, `u:object_r:vendor_file:s0`), and controller runtime binaries/tables under `/vendor/natartos/apps/analog/` (controller `ctl/` state stays in `/data/local/tmp/odji/ctl/`).
- **How it runs without auto-starting analog:** When Android boots, `dji_sys` (in `u:r:dji_services:s0`) loads `gps.default.so`. `odji_boot.c` constructor checks `/proc/self/comm` to ensure it only triggers inside `dji_sys` (`sdr/odji_boot.c:96-112`, `7122be1c`), checks `DISABLED` and once-per-boot `/proc/sys/kernel/random/boot_id`, double-forks + `setsid` (`sdr/odji_boot.c:114-156`), and invokes `/vendor/odji/odji_ctl boot` (strictly digital idle mode + optional `natartos` `dji_glasses` restart in `u:r:dji_services:s0` after checking `bootmode != 1`). **Zero Sparrow2 commands are executed at boot** (`sdr/odji_boot.sh:121-125`, `goggles-controller-spec.md §8.3`).
- **Why `/vendor` needs special care to write & remove:** Under SELinux Enforcing on Android 9, `u:r:su:s0` can `mount -o remount,rw /vendor`, **but `neverallow` forbids `su` from writing `vendor_file`**, whereas `u:r:dji_services:s0` can overwrite flat files inside existing `/vendor/*` directories (`selinux-and-injection.md:14-15, 23-29`; `installer/README.txt:23-30`, `7122be1c`). Thus either SELinux is temporarily Permissive during install/uninstall (guarded PC session step), or writes use AnalG3N's two-domain dance (`su` remounts `rw` -> `dji_services` writes `.tmp` + `rename` -> `su` hashes + remounts `ro`).
- **Failure modes & R1 blocker:**
  - Stopping or crashing `dji_sys` breaks the USB gadget (`2ca3:0020` drops off host USB until physical power cycle; `selinux-and-injection.md:37`). A corrupt `gps.default.so` or broken `libodji_boot.so` symbol resolution can prevent `dji_sys` from coming up, requiring `installer --restore-backup` (if ADB/DUML still responds) or DJI Assistant 2 firmware reinstall.
  - Because `dji_glasses` launched via `setprop dji.glasses_service 0` and re-launched from `/vendor/` inherits `u:r:dji_services:s0`, UI networking/DCS remains intact (`selinux-and-injection.md:18`) and `natartos` menu appears in digital mode. However, tapping `ANALOG` without a PC session still hits SELinux Enforcing (`R1`).

### Option 2: `/vendor/etc/init/*.rc` Service (`goggles-controller-spec.md §8.3` Candidate A)
- **What & where it writes:** Adds a new `/vendor/etc/init/odji_boot.rc` script (plus `/vendor/natartos/apps/analog/` binaries/controller) and reads/writes `/data/local/tmp/odji/ctl/`. Unlike Option 1, it **does not patch any stock ELF binary** (`gps.default.so` stays stock).
- **Power-cycle survival & operation:** Android `init` parses `/vendor/etc/init/*.rc` on boot and starts a `oneshot` or `disabled`-guarded service running `/system/bin/sh /vendor/natartos/apps/analog/odji_ctl boot` after `/data` is mounted (`boot_completed` is empty on `01.00.1400`, so readiness waits for `dji_glasses` PID; `docs/KNOWLEDGE.md:113`, `28816b8c`).
- **How it fails & open risk:** Under Android 9 SELinux Enforcing (`init` domain transitions), `init` refuses to execute a service whose binary lacks an allowed `seclabel` or domain transition rule (`goggles-controller-spec.md §8.3`, Option A). Adding a new SELinux domain requires editing `vendor_sepolicy.cil` / `precompiled_sepolicy` — which is boot-critical. Unless hardware inspection of `01.00.1400`'s `precompiled_sepolicy` proves an existing benign domain permits `sh /vendor/natartos/apps/analog/odji_ctl boot` (file accounting + `_supervisor` spawn in `ctl/`), `.rc` fails silently with `avc: denied` or stalls init if mis-configured as `critical`. Also, killing `dji_glasses` from `init` must avoid triggering `inject.sh` `MAX_CRASHES=5` (`deploy/inject.sh:4-83`, `82f1a7da`).

### Option 3 & Option 4: `/blackbox`, `/data/dji/boot-adb.sh`, and Rejected Vectors
- **`sys_perf_monitor` (`tar` sink) & `/blackbox/system/sys_perf/{0..3}`:** Stale payloads fail across cold reboots because `sys_perf_monitor` rotates `mod 4` slots and clears the active folder on reboot (`n3-root-and-persistence.md:19-30`, `7122be1c`). Also untested live on G3 `01.00.1400` (`g3-root-and-comparison.md:20`).
- **`/data/dji/boot-adb.sh`:** Requires `boot-adb.sh` to already exist and execute; absent on stock G3 `01.00.1400` (`odji_agent.sh:295-400`), and `boot-adb.sh` cannot `LD_PRELOAD` or `mmap` `.so` files from `/data` (`selinux-and-injection.md:36`).
- **Strictly rejected:** `dji_blackbox` command `19/31` RCE is patched/sanitized on G3 `01.00.1400` (`g3-root-and-comparison.md:19`); `/system/bin/dji_config_store` lacks `_exec` SELinux context (`selinux-and-injection.md:39`); `ptrace`, `wrap.*`, and `mount --bind` are blocked under retail Enforcing (`selinux-and-injection.md:40`); `/system` is `dm-verity` mode 2 (`restart_on_corruption`, `n3-root-and-persistence.md:3-7`).

### Design Selection
- **Keep Option 0 (`/data/local/tmp/odji/` volatile session)** as the shipped default until R1 (PC-less SELinux permissive) or an explicit hardware-proven Option 1 / Option 2 prototype is verified on G3 `01.00.1400`.
- All boot-hook state (`odji_ctl boot`, `enable`, `.boot_id`, `boot_count`, `DISABLED`) lives in `odji_ctl` now at zero cost (`goggles-controller-spec.md §8.3`) so either Option 1 or Option 2 calls the exact same entry point later without rewriting the menu or controller.

---

## 2. Persistent Write Rollback, One-Command Removal & Brick Recovery Plan (12 Dec Rule 5)

Per **Issue #76 Rule 5 (12 Dec)**, **no code may write to `/vendor` until this rollback specification is reviewed and accepted**:

### 2.1 Absolute Off-Limits Boundary (Zero Exceptions)
| Target | Reason | Policy |
|---|---|---|
| `/system` (`system` / `system_2`) | `dm-verity` mode 2 (`restart_on_corruption`) causes instant reboot loop | **Never mount rw; never touch** |
| `mmcblk0boot0`, `mmcblk0boot1`, `bootarea.img`, `lk.img` | AP has **no BootROM USB recovery**; corrupting both kills AP permanently (`bootchain-ab-and-recovery.md:11-12`) | **Never touch** |
| `mmcblk0p2` (`env` / `UNR0`) & `mmcblk0rpmb` | Holds A/B slot state and write-once hardware RPMB | **Never touch** |
| OTP (`burn_otp`, `pro_sparrow2`), `/cali`, `/vendor/modem_firmware` | Permanent calibration / OTP fuse / radio stock images | **Read-only SHA-256 verification only** |
| Iris display processor registers / timing | Stock panel timing (`59.912` / `100.079 Hz`) | **Read-only** (`/proc/display/timing`) |

### 2.2 File-by-File Manifest & Reverse-Restore Plan

Before any persistent `/vendor` installer stage runs:

1. **Owner Consent Gate (Rule 1 & Rule 5):** Default is **OFF** (session-only Option 0). Installing to `/vendor` requires an explicit opt-in flag plus interactive confirmation (`"Type YES to modify /vendor for post-reboot menu support"`), plainly stating:
   - What files will be added or modified on `/vendor` and `/data/local/tmp/odji/`,
   - That modifying `/vendor` risks a soft-brick (requiring PC restore or DJI Assistant 2 firmware reinstall) and may void warranty,
   - That without a PC session (`R1`), analog radio start remains locked in `DIGITAL_STOCK` under SELinux Enforcing.
2. **Pre-Install Dual SHA-256 Backup:**
   - **PC backup:** `backups/<device_serial>_<timestamp>/manifest.sha256` storing SHA-256 + `chmod` mode + SELinux label (`u:object_r:vendor_file:s0`) of every stock file touched (e.g., `/vendor/lib64/gps.default.so`), plus a copy of `gps.default.so.stock`.
   - **On-goggles backup:** `/data/local/tmp/odji_backup/gps.default.so.stock` + `manifest.sha256` (so recovery works even from another PC).
   - **Added-files manifest:** `/vendor/natartos/manifest.sha256` (mode 644) and PC copy listing every added file path, expected SHA-256, and mode (`644` for `.so`/`.rc`/data, `755` for scripts/executables).
3. **File-by-File Reversal Table (for any persistent install):**

| Path Touched | Install Action | Exact Removal / Restore Action | Readback Verification |
|---|---|---|---|
| `/vendor/lib64/gps.default.so` (if Option 1) | 18-byte `.dynstr` patch (`libandroid_net.so` -> `libodji_boot.so`), atomic `.tmp` + `sync` + `mv -f` | Copy verified `gps.default.so.stock` to `.restore`, `chmod 644`, `chcon u:object_r:vendor_file:s0`, `sync`, run `test_dlopen_gps`, then atomic `mv -f` (`installer.py:1526-1535`, `1602-1650`) | Compute SHA-256 of live `/vendor/lib64/gps.default.so`; must equal recorded `gps.default.so.stock` digest |
| `/vendor/lib64/libodji_boot.so` (if Option 1) | Added ELF constructor `.so` | `rm -f /vendor/lib64/libodji_boot.so` | Verify `[ ! -e /vendor/lib64/libodji_boot.so ]` |
| `/vendor/etc/init/odji_boot.rc` (if Option 2) | Added `oneshot` init unit | `rm -f /vendor/etc/init/odji_boot.rc` | Verify `[ ! -e /vendor/etc/init/odji_boot.rc ]` |
| `/vendor/natartos/` & `/vendor/odji/` | Added mods, loader, controller mirror, tables | `rm -rf /vendor/natartos /vendor/odji` | Verify both directories absent (`[ ! -e ... ]`) |
| `/data/local/tmp/odji/`, `/data/.natartos_*` | Added state, logs, `.boot_id`, `boot_count`, `DISABLED` | `rm -rf /data/local/tmp/odji /data/.natartos_bootcount /data/.natartos_disabled /data/.natartos_status /data/local/tmp/natartos*` | Verify all paths absent; `/vendor` mount confirmed `ro` via `mount` |

### 2.3 One-Command Removal & Broken-Install Recovery (Rule 4)
- **PC one-command uninstall** (`odji_install --uninstall`):
  1. If `ANALOG` is active, send `odji_ctl stop` and confirm `RESTORED` (`DIGITAL_HOOKED`).
  2. Restore stock UI (`touch ctl/DISABLED`, `setprop dji.glasses_service 1`, ensure stock `dji_glasses` is alive).
  3. Remount `/vendor` `rw` (gated by pre-checked `01.00.1400` + SELinux step, `mount -o remount,ro /vendor` inside `finally`/trap).
  4. Resolve stock `gps.default.so` through 4 independent fallback tiers so a broken `/vendor/odji/uninstall.sh` never strands the device (`installer/README.txt:109-115`): (1) PC backup, (2) `/data/local/tmp/odji_backup/`, (3) `/vendor/odji/gps.default.so.stock`, (4) deterministic 18-byte inverse of live `.dynstr` verified by live `dlopen`.
  5. Remove every added path, `sync`, remount `/vendor` `ro`, and **read back** every manifest path (SHA-256 match on restored files + non-existence check on removed paths + `mount` showing `ro`).
- **No-PC In-Goggles Soft Rollback (Rule 4 plus):** Because Android SELinux denies `mount -o remount,rw /vendor` from `u:r:dji_services:s0` (`selinux-and-injection.md:15`), a pilot without a PC cannot delete `/vendor` files directly. Instead, selecting **`Disable / Safe Stock`** in the menu (or triggering 3 failed boots) writes `ctl/DISABLED` (on `/data/local/tmp/odji/`, writable in runtime state) and restores stock `dji_glasses` via `setprop dji.glasses_service 1`. Every subsequent boot skips all hooks and runs 100% stock DJI UI and radio until an intentional `odji_ctl enable`.

### 2.4 Brick Recovery Path (Unbootable Goggles)
If a persistent `/vendor` edit ever causes UI/boot failure and ADB is unreachable:
1. **Before flashing — try power cycle & crash guard:** Wait through 3 failed start attempts (~2 minutes total) or connect USB power; on the 4th boot `DISABLED` skips hooks.
2. **Official Firmware Reinstall via DJI Assistant 2 (Consumer Drones Series). Untested by us, and only for goggles that still start:** Assistant talks to DJI's own programs on the running goggles. If the goggles still start, DJI Assistant 2 can write their firmware again. If they do not start any more, nobody has shown a way to repair Goggles 3. They keep a second copy of the firmware and may change to it by themselves after a few failed starts; that was seen once on Goggles 2, not on Goggles 3.
   - **Download source:** Official DJI download center — [DJI Assistant 2 (Consumer Drones Series)](https://www.dji.com/downloads/softwares/dji-assistant-2-consumer-drones-series) (Windows / macOS).
   - **The steps as we expect them (nobody of us has done them on Goggles 3):**
     1. Power off the goggles completely and close any background ADB or USB tools.
     2. Connect goggles USB-C directly to the PC, launch **DJI Assistant 2 (Consumer Drones Series)**, log in with a DJI account, and power on the goggles.
     3. Select **DJI Goggles 3** when it appears in the device list, open **Firmware Update**, and choose **Refresh** on the current version (or reinstall/upgrade firmware) to rewrite clean stock `/vendor` and `/system` partitions.
     4. Wait until Assistant 2 reports **Update Complete** (`100%`) before unplugging USB or powering off.
   - **Firmware warning:** Refreshing via DJI Assistant 2 may force an upgrade above `01.00.1400` if DJI has pulled `01.00.1400` from their servers; if so, the goggles return safely to stock DJI digital operation, and the `01.00.1400` gate refuses analog until supported (`docs/KNOWLEDGE.md`, `release/v0.1/README.md`).

---

## 3. Natartos Menu Item Design (`DIGITAL / ANALOG`)

### 3.1 Verified `natartos` Menu Behavior (`grom-labs/natartos`)

All claims below come from `grom-labs/natartos` commit `82f1a7da1748f690eb1031bb391666ec09508278` (noting again that pinned commit `f51ba1de` in `THIRD_PARTY.md` does not include `mods/menu/`):

1. **Item declaration & 8-item cap:**
   - Struct `natartos_menu_entry` defines `id`, `name`, `subtitle`, `icon_path`, `command`, `on_action`, and `priority` (`include/natartos_common.h:253-265`).
   - `NATARTOS_MAX_MENU_ITEMS` is `8`, backed by fixed static array `g_slots[8]` with `MAX_STR 64`, `MAX_ICON 128`, `MAX_CMD 512` (`include/natartos_common.h:263`; `mods/menu/mod.c:55-77`).
   - Calling `natartos_menu_register()` returns `-2` once 8 slots are occupied; calling it with an existing `id` updates the slot in place and re-sorts by `priority` (`mods/menu/mod.c:120-160`).
2. **How the item runs & why direct execution is unsafe:**
   - Tapping the item invokes `menu_action_handler()`, which calls `g_system(s->command)` resolved via `dlsym(RTLD_DEFAULT, "system")` inside the `dji_glasses` process (`mods/menu/mod.c:266-272, 381`). `on_action` is stored on registration (`mod.c:134, 150`) **but never called**.
   - Running `odji_ctl start` synchronously inside `system()` would freeze the DJI Embedded Wizard UI thread for up to 2–20 minutes, get killed if `dji_glasses` restarts (because `system()` inherits `dji_glasses`'s service cgroup even after `setsid`), and risk tripping `natartos_loader.c`'s `SAFE_THRESHOLD = 5` crash counter (`src/natartos_loader.c:25, 411-468`) or `deploy/inject.sh` (`MAX_CRASHES=5` in `120 s` giving up and leaving no UI; `deploy/inject.sh:4-83`).
   - Other `natartos` mods avoid UI freezes by running commands in the background (`nohup sh -c '...' >/dev/null 2>&1 &`; `mods/doom/mod_menu.c:48-54`, `mods/mute/mod.c:104-113`), and our writer `sdr_plane_out.c` coordinates overlay hiding via flock without restarting `dji_glasses` (`goggles-controller-spec.md §8.2`).
3. **Menu rendering & text refresh:**
   - `mods/menu/mod.c:347-365` interposes `MxBindableAbstractMenu_Reload` via PLT, filters for `*(void ***)self == __vmt_DuThemedControlsMoreMenu`, calls `inject_items()` which clones the template row (`tp[4]`), calls `EwNewStringAnsi()` for title/subtitle, calls `CoreVerticalList_OnSetNoOfItems(self, 0)` and `vmt[58](self)` (`mods/menu/mod.c:276-344`).
   - **Critical safety notes:** Do **not** export `EwSignal` (causes `SIGSEGV` after 30–40 s; `mods/menu/RE_MENU.md:58-61`), and do **not** hook Settings root `DefineMenu` slot 11 (`RE_MENU.md`). Furthermore, `AnalG3N` documented that repeated `EwNewStringAnsi()` allocations inside `dji_glasses` can be freed by `EwDisposeStrings()` GC and trigger `VerifyString()->EwPanic()` on repeated menu opens, solving it with static immutable `0x4557` UTF-16LE `XString` buffers (`mods/mods/switch-aircraft/switch_aircraft.c:107-118`, `7122be1c`). Whether `natartos`'s `Reload` cycle hits the same GC bug is listed in Open Questions (§7).

### 3.2 Thin Trigger + Long-Lived Supervisor Interface

Per `goggles-controller-spec.md §8.2`, the menu item is strictly a **thin trigger with acknowledgment**, sharing our single controller state machine:

- **Shared supervisor (`_supervisor`):** Started outside `dji_glasses`'s process tree (either by a PC session today or by `odji_ctl boot` later) as an idle `odji_ctl` loop watching `ctl/cmd`. At startup it records the current EOF byte offset of `ctl/cmd` so stale taps from before reboot or restart are never replayed.
- **Menu command (`< 100 ms`, bounded `512`-byte `s->command`):**
  - Reads current status from `ctl/state` + `analog.status` (`odji_ctl status` fast-path) under a short timeout (`<= 1 s`).
  - Checks `armed` state (**fail closed**: if `armed != 0`, including unknown `?`, refuses analog start cleanly).
  - Determines desired verb from controller state (not from a local toggle boolean!):
    - `DIGITAL_STOCK` / `DIGITAL_HOOKED` -> `verb=analog`
    - `ANALOG` -> `verb=digital`
    - `BUSY` (`PREFLIGHT` / `STARTING` / `STOPPING`) -> no second `start`; either no-op notice or cancel (`stop.req` only if pilot chooses cancel)
    - `ERROR` / `NEEDS_POWER_CYCLE` -> show status; `digital` triggers `restore_all` once if in `NEEDS_POWER_CYCLE`
    - `DISABLED` -> show `"DISABLED (re-enable via PC)"` or dedicated `"Enable"` sub-action
  - Atomically appends one single-line request (`seq=<epoch_ms_pid>` `verb=<analog|digital>` `freq=<F|auto>` `armed=<0|1|?>`) to `ctl/cmd` and polls `analog.status` for `ack_seq=<seq>` up to **2 s**.
  - If `ack_seq` does not arrive within 2 s, the menu writes nothing to Sparrow2 and displays **`ERROR: Controller not running`**.

### 3.3 Labels, Pilot Feedback & Guardrails
- **Menu title / subtitle read strictly from `odji_ctl status` / `analog.status`:**
  - `DIGITAL (Stock)` — radio untouched (`DIGITAL_STOCK`), press to switch to analog.
  - `DIGITAL (Hooked)` — restored digital (`DIGITAL_HOOKED`), press to restart analog or power-cycle for pure stock.
  - `BUSY (<phase>)` — e.g. `BUSY (PREFLIGHT)` / `BUSY (STARTING 2/3)` / `BUSY (STOPPING)`.
  - `ANALOG (<ch/freq>)` — live analog on `VIDEO0`, press to return to digital (`odji_ctl stop`).
  - `ERROR (<reason>)` — e.g. `NO CONTROLLER`, `SELINUX`, `FW GATE`, `ARMED`, `ARM STUCK BAD`, `NEEDS POWER CYCLE`.
  - `DISABLED` — loop guard tripped (`boot_count >= 3`); hooks skipped.
- **What the pilot sees while starting (no UI freeze):**
  - Immediately upon tap (< 2 s), subtitle changes to `BUSY (PREFLIGHT)` (non-blocking).
  - As `_supervisor` advances `PREFLIGHT -> STARTING -> ANALOG`, `analog.status` updates `phase=` (`FW CHECK`, `BRINGUP 1/3`, `ARM CHECK`, `SCAN`, `TUNE`), which the `natartos` mod reflects on `MoreMenu` `Reload` (via `natartos_menu_register` update-by-`id`, `mods/menu/mod.c:128-140`) or an optional lightweight overlay bar without blocking `dji_glasses`'s event loop.
  - Once `ANALOG` is reached, `sdr_plane_out` takes `VIDEO0` cleanly via its existing flock handshake while `dji_glasses` remains alive underneath. Pressing Back/menu to tap `ANALOG` -> sends `verb=digital`, `sdr_plane_out` drops `VIDEO0`, `_supervisor` runs `restore_all`, and DJI digital video returns.
- **Limits respected:** Uses **1** slot out of `NATARTOS_MAX_MENU_ITEMS = 8` (never registers multiple top-level items unless an optional emergency `Disable` slot fits within the 8-item budget); never spawns long-running children inside `dji_glasses`; respects the `01.00.1400` SHA-256 firmware gate (`PREFLIGHT` step 5) before touching Sparrow2; and in PC-session mode disappears safely after a power cycle (`menu-integration.md`, Rule 6).

---

## 4. Crash-Loop Guard & All Failure Cases

### 4.1 Boot Counter & Kill Switch (`odji_ctl boot` / `odji_ctl enable`)
Combining `goggles-controller-spec.md §8.3`, `natartos_loader.c:25-32, 242-260`, and `AnalG3N` `mods/loader/loader.c:46-49, 103-260`:
1. **Charger-mode skip:** If `ro.bootmode` indicates charger boot (`== 1`), exit immediately with zero actions (`sdr/odji_boot.sh:46-50`).
2. **Once-per-boot gate:** Read `/proc/sys/kernel/random/boot_id`. If it equals `ctl/.boot_id`, exit immediately (prevents multiple services or respawns from double-counting one power-on). Write `boot_id` to `ctl/.boot_id`.
3. **Kill switch first:** If `ctl/DISABLED` exists, log `"DISABLED: staying stock"`, skip mods/supervisor, and exit.
4. **Counter before any work (no time window):** Increment `ctl/boot_count` (`0 -> 1 -> 2 -> 3`). **At `boot_count >= 3`**, write `ctl/DISABLED`, restore stock `dji_glasses` (`setprop dji.glasses_service 1`), and exit. One crash per power cycle still trips the guard after 3 consecutive unclean boots.
5. **Clear stale runtime records of prior boots:** Any `ctl/state`, `ctl/touched`, `ctl/lock/owner`, or `ctl/stop.req` carrying an old `boot_id` is archived/deleted with **zero radio commands**, resetting state to `DIGITAL_STOCK`.
6. **Clean mark only after health delay:** `_supervisor` clears `ctl/boot_count = 0` **only after** both `_supervisor` and `dji_glasses` remain healthy for **`30 s`** (`SURVIVE_S = 30`, matching `natartos_loader.c:26` and `AnalG3N loader.c:48`). Process-tree worker forks/re-execs inside `dji_glasses` are excluded via an `flock` on `ctl/ui_main.lock` (`AnalG3N loader.c:106-140`) so worker spawns never falsely increment `boot_count`.
7. **Intentional re-enable:** Only `odji_ctl enable` (or an explicit `Enable Analog Menu` action if unbricked via PC) removes `ctl/DISABLED` and resets `ctl/boot_count = 0`.

### 4.2 Failure Sequences (Every Case Ends in Stock Digital Video)

| # | Scenario | Detection Mechanism | Exact Controller / Guard Action | Final State |
|---|---|---|---|---|
| **1** | **Normal toggle (`Start` -> `ANALOG` -> `Stop`)** | Menu writes `verb=analog` (`armed=0`), supervisor runs `PREFLIGHT -> STARTING -> ANALOG`; second tap writes `verb=digital` | Release `VIDEO0` plane -> `restore_all` (plain bring-up, `restore` x3, `fast 0`, `WORDS STOCK` readback, `plane 4 off`, `PONG` x3) -> `RESTORED` | `DIGITAL_HOOKED` (power cycle -> `DIGITAL_STOCK`) |
| **2** | **Controller hangs** (`PREFLIGHT`, `STARTING`, or `STOPPING`) | `_watchdog` (separate `setsid` PID polling every 2 s) sees state age > budget (`PREFLIGHT` 240 s, `STARTING` 1200 s, `STOPPING` 420 s; `goggles-controller-spec.md §4.3`) | Writes `stop.req`, sends `SIGTERM`; if still hung after `STOPPING` 420 s budget, `SIGKILL`s owner process group, unconditionally runs `setprop dji.sdrs_agent_service 1`, releases `VIDEO0`, runs `restore_all` once | `DIGITAL_HOOKED` (verified `RESTORED`) or `NEEDS_POWER_CYCLE` -> power cycle gives `DIGITAL_STOCK` |
| **3** | **Radio arm stays BAD** (`coverage < 75%`) | Probe after bring-up reports `< 75%` ring coverage (`dry/arm_bad.txt`, `KNOWLEDGE.md`, `goggles-controller-spec.md §5.2`) | Retries plain/hook bring-up at most **3 attempts**; on 3rd bad capture refuses tuning, logs `ARM STUCK BAD`, transitions directly to `STOPPING` -> `restore_all` | `DIGITAL_HOOKED` (`RESTORED`) |
| **4** | **`dji_glasses` restarts mid-session** | Writer overlay loses `flock`; init/`inject.sh` respawns `dji_glasses` | `_supervisor` lives outside `dji_glasses`'s tree so it is **not killed**; it finishes or holds safely, re-syncs status on `MoreMenu` `Reload`; if `dji_glasses` hits `natartos` `SAFE_THRESHOLD = 5`, loader drops mods and leaves **stock** `dji_glasses` | `ANALOG` continues safely OR clean stop -> `DIGITAL_HOOKED`; if 5 UI crashes -> stock `dji_glasses` |
| **5** | **Menu framework or `_supervisor` not running** | Case A: `natartos` off -> stock menu has no analog item. Case B: menu sends `ctl/cmd`, `_supervisor` dead -> no `ack_seq` within **2 s** | Menu never spawns radio binaries itself; prints `ERROR: Controller not running` and exits (< 2 s). Zero Sparrow2 writes | `DIGITAL_STOCK` (or existing `DIGITAL_HOOKED`) |
| **6** | **Two presses in a row (double-tap)** | Menu checks `ctl/state` + debounce window (`< 2 s`) + monotonic `seq` in `ctl/cmd` | **Press 1** takes `ctl/lock/` and sets `PREFLIGHT`. **Press 2** sees `BUSY (PREFLIGHT/STARTING)` or duplicate window and either drops/returns `BUSY` immediately without starting a second bring-up or writes `stop.req` cleanly only once in `ANALOG` | Single clean session -> `ANALOG` -> `DIGITAL_HOOKED` (no double-bring-up lock race) |
| **7** | **Battery runs out / power pulled mid-start** | Hardware power-off clears Sparrow2 RAM hook, Band-4 edits, `VIDEO0` plane, and SELinux permissive byte; next boot generates new `/proc/sys/kernel/random/boot_id` | On next power-on, Sparrow2 boots stock automatically. First verb / `odji_ctl boot` detects mismatched `boot_id`, treats stale `touched`/`lock` as `DIGITAL_STOCK` with **zero radio writes**; if persistent guard active, `boot_count` increments (`+1`, trips `DISABLED` at 3) | `DIGITAL_STOCK` immediately on hardware power-on |
| **8** | **Wrong firmware / SELinux Enforcing (`R1`) / `armed=1|?`** | `PREFLIGHT` checks: `armed=0`, `01.00.1400` SHA-256 + `ro.build.fingerprint`, `/proc/version`, permissive SELinux (`R1`) | Fails closed **before first radio write** (`touched` stays unset); prints explicit error (`FW GATE`, `SELINUX`, `ARMED`) | Exact prior state (`DIGITAL_STOCK` or `DIGITAL_HOOKED`) |
| **9** | **`restore_all` fails or times out** | `WORDS` readback != `STOCK`, `plane 4` still active, `PONG` failed, or `STOPPING` 420 s expired | Sets `dji.sdrs_agent_service 1`, writes `NEEDS_POWER_CYCLE` + loud `NOT FULLY RESTORED: power off/on` banner; refuses any future `start` on this `boot_id` | `NEEDS_POWER_CYCLE`; physical power cycle returns `DIGITAL_STOCK` |

---

## 5. Complete State Table

| State | Radio Hardware | Menu Label | Allowed Menu / Pilot Actions | Automatic Transitions & Timeouts | Return Path to Stock Digital |
|---|---|---|---|---|---|
| **`DIGITAL_STOCK`** | Stock DJI digital (no hook, no Band-4 edits) | `DIGITAL (Stock)` | Tap -> `verb=analog` (if `armed=0`); `status`; `disable` | Power-on / stale `boot_id` always lands here | Already stock digital |
| **`DIGITAL_HOOKED`** | DJI digital restored (`WORDS STOCK`, plane off), r9 hook + Band-4 table still in RAM (`goggles-controller-spec.md §4.1`) | `DIGITAL (Hooked)` | Tap -> `verb=analog` (if `armed=0`); `status`; power-cycle notice before flight | Cleared to `DIGITAL_STOCK` on power cycle (or future verified `stop --stock`) | Radio already running DJI digital; power cycle for 100% pure RAM |
| **`PREFLIGHT`** | Untouched this session (`touched` unset until first radio write) | `BUSY (PREFLIGHT)` | Wait; double-tap ignored (`BUSY`) | Gates pass -> `STARTING`; any gate fail or **240 s** timeout -> prior `DIGITAL_*` state | Zero radio change -> already stock digital |
| **`STARTING`** | LK session / bring-up / arm probe / scan / tune active (`touched=1`) | `BUSY (STARTING)` | Wait (or cancel -> writes `stop.req`, acted on at next step boundary outside LK) | `GOOD + tune` -> `ANALOG`; 3x BADARM / error / `stop.req` / **1200 s** timeout -> `STOPPING` | Never exits except via `STOPPING` (`restore_all`) |
| **`ANALOG`** | Receiving 5.8 GHz analog FM onto `VIDEO0` (`RX-only`) | `ANALOG (<ch>)` | Tap -> `verb=digital` (`stop.req`) | `stop.req` / PC heartbeat loss (45 s) -> `STOPPING` | `STOPPING` -> `restore_all` -> `DIGITAL_HOOKED` |
| **`STOPPING`** | Running `restore_all` (plain bring-up + `restore` x3 + `fast 0` + plane off + `PONG` x3) | `BUSY (STOPPING)` | Wait (double-tap blocked) | Verified `RESTORED` -> `DIGITAL_HOOKED`; unverified or **420 s** timeout -> `NEEDS_POWER_CYCLE` | `DIGITAL_HOOKED` or `NEEDS_POWER_CYCLE` -> power cycle |
| **`NEEDS_POWER_CYCLE`** | Unverified or `dji.sdrs_agent_service` recovery needed | `ERROR: POWER CYCLE` | `verb=digital` may retry `restore_all` once; **`start` refused** | Cleared only by verified `restore_all` or new `boot_id` (reboot) | Physical power cycle resets radio RAM -> `DIGITAL_STOCK` |
| **`DISABLED`** | Stock DJI digital (`boot` skipped hooks after 3 unclean boots or manual kill switch) | `DISABLED` (or hidden when `natartos` skipped) | `odji_ctl enable` (deliberate re-enable) | Stays `DISABLED` across unlimited reboots until `enable` | Already running stock digital |

---

## 6. Sequence Diagrams

### 6.1 Normal Start, Stop & Re-Sync Path

```text
Pilot        natartos (dji_glasses)        ctl/cmd + analog.status      _supervisor (outside UI)       _watchdog / Sparrow2
  |                   |                              |                            |                              |
  |-- Tap "DIGITAL" ->|                              |                            |                              |
  |                   |-- check armed==0 ----------->|                            |                              |
  |                   |-- append seq=101 verb=analog>|                            |                              |
  |                   |                              |--- read new offset ------->|                              |
  |                   |<-- poll ack_seq=101 (<=2s) --|<-- write ack + PREFLIGHT --|                              |
  |<-- "BUSY (CHECK)"-|                              |                            |-- run gates (01.00.1400, R1)->|
  |                   |                              |                            |-- set touched=1, STARTING --->|
  |                   |                              |<-- status: BRINGUP 1/3 ----|-- s2_lkcon + arm probe ----->|
  |                   |                              |<-- status: ANALOG R1 ------|-- daemon + sdr_plane_out --->|
  |<== Analog Video ==|                              |                            |   (dji_glasses keeps PID)    |
  |                   |                              |                            |                              |
  |-- Tap "ANALOG" -->|                              |                            |                              |
  |                   |-- append seq=102 verb=digital|                            |                              |
  |                   |<-- poll ack_seq=102 (<=2s) --|<-- write stop.req + ack ---|-- state=STOPPING ----------->|
  |                   |                              |                            |-- plane off + restore_all -->|
  |                   |                              |<-- RESTORED / HOOKED ------|<-- WORDS STOCK + PONG x3 ----|
  |<== DJI Digital ===|<-- Reload reads status ------|                            |                              |
```

### 6.2 Failure Takeover (Controller Hang, BADARM, No Controller, Double-Tap, Battery Pull)

```text
Case A: Controller hangs inside STARTING (>1200s) or STOPPING (>420s)
  _watchdog ---[age > budget]---> write stop.req + SIGTERM(owner)
      |--[owner exits & restores cleanly]--> DIGITAL_HOOKED (RESTORED)
      '--[budget expired / still hung]-----> SIGKILL(-pgid)
                                             -> setprop dji.sdrs_agent_service 1
                                             -> release VIDEO0 + restore_all once
                                                |--[WORDS STOCK + PONG OK]--> DIGITAL_HOOKED
                                                '--[unverified]-------------> NEEDS_POWER_CYCLE (power cycle -> STOCK)

Case B: Double-tap in menu ("start" twice within 2s)
  Tap 1 -> ctl/cmd seq=201 -> _supervisor takes lock, state=PREFLIGHT, ack_seq=201
  Tap 2 -> reads state=PREFLIGHT (or debounce <2s) -> ignored / "BUSY" shown, zero second bring-up

Case C: Menu tapped when _supervisor is dead (no ack within 2s)
  Tap   -> append ctl/cmd seq=301 -> poll analog.status 2.0s -> TIMEOUT
        -> menu displays "ERROR: Controller not running", zero Sparrow2 writes -> stays DIGITAL_*

Case D: Battery pulled mid-STARTING -> Next Power-On
  Hardware power loss resets Sparrow2 RAM hook & SELinux byte immediately -> radio boots stock.
  Next boot (Option 0): no boot hook runs -> 100% stock digital; next PC verb sees new boot_id -> clears stale files.
  Next boot (Option 1/2): `odji_ctl boot` checks charger -> new .boot_id -> boot_count += 1 (at 3 -> DISABLED)
                          -> clears stale records (0 radio cmds) -> starts idle _supervisor in DIGITAL_STOCK.
```

---

## 7. Open Questions & What Could Not Be Verified Without Real Goggles

Because this is a **design-only** task and nothing was installed or executed on hardware, the following items remain **unverified** and must be proven by maintainer testing on `01.00.1400` before any code is shipped:

1. **Unresolved R1 (PC-less root / SELinux Permissive after reboot):** No mechanism is known today on stock `01.00.1400` to switch SELinux (`0x17B6648`) back to Permissive after a cold reboot without an external host (`PR #83`, `goggles-controller-spec.md §10`). Until R1 is solved, a `/vendor` hook can keep `odji_ctl boot` and the menu item alive in `DIGITAL_STOCK`, but tapping `ANALOG` without a PC session will still fail closed at `PREFLIGHT` step 4 (`ERROR: SELINUX`).
2. **Telemetry source for `armed` on G3 `01.00.1400`:** The menu fail-closed interlock requires knowing `armed == 0`; how DJI's UI or O4 telemetry exposes aircraft arming state on `01.00.1400` is unverified (`goggles-controller-spec.md §8.2, §14`).
3. **`EwNewStringAnsi()` GC safety in `natartos` `mods/menu/mod.c`:** `mods/menu/mod.c:317-318` allocates strings via `EwNewStringAnsi()` on every `MoreMenu` `Reload`, whereas `AnalG3N` `switch_aircraft.c:107-118` reports heap GC crashes (`VerifyString()->EwPanic()`) across repeated menu opens unless static `0x4557` UTF-16LE `XString` buffers are used. Must be stress-tested on `01.00.1400` `dji_glasses` (50+ repeated menu opens) before use.
4. **SELinux domain rights for Option 2 (`/vendor/etc/init/*.rc`) vs Option 1 (`gps.default.so`) on `01.00.1400`:** Exact `precompiled_sepolicy` permissions of `dji_services` vs any init domain for executing `/vendor/natartos/apps/analog/odji_ctl boot`, reading/writing `/data/local/tmp/odji/ctl/`, and running two-domain `/vendor` restore + readback have not been verified live on G3 `01.00.1400`.
5. **`init` cgroup / `adbd` survival & `setsid` behavior (`R10`):** Whether a detached `_supervisor` started from `adb shell` (Option 0) survives `adbd` restart on `01.00.1400`, and whether Android 9 `init` stops children across `setsid` when `dji.glasses_service` changes, is unverified (`goggles-controller-spec.md §8.2, §10, §14`).
6. **`stop --stock` without power cycle:** Whether resetting `gpio0` + toggling `dji.sdrs_agent_service 0 -> 1` restores stock DJI digital without a plain bring-up (`DIGITAL_HOOKED` -> `DIGITAL_STOCK`) has not been tested on hardware (`goggles-controller-spec.md §6, §14`).
7. **Timeout budgets & DJI Assistant 2 `01.00.1400` availability:** All state timeouts (`240 s`, `1200 s`, `420 s`, `30 s` boot clean window, `2 s` menu ack) are unverified initial values; whether DJI Assistant 2 (Consumer Drones Series) currently serves `01.00.1400` for refresh or forces a newer version has not been tested on a bricked test unit.
8. **`natartos` commit pin update needed:** [`THIRD_PARTY.md`](../../THIRD_PARTY.md) pins `f51ba1de`, which predates `mods/menu/`, `src/natartos_loader.c`, and `deploy/`. Before building menu code, maintainers should review and pin `82f1a7da` (or a newer reviewed commit) in `THIRD_PARTY.md`.
