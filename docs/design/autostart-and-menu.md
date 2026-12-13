# Design: start at power-on and the menu item (issue #38)

**Status: design only.** Nothing is installed, no code runs on the goggles, and this document adds no hook.
It is the deliverable for [issue #38](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/38); it
extends the [menu-integration task](../tasks/menu-integration.md) on this branch and the reviewed
[controller spec](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/task/goggles-controller/docs/tasks/goggles-controller-spec.md)
(branch `task/goggles-controller`). Written with Qwen Code driving a local Qwen 4 model on the maintainer's PC.
Every claim about natartos, AnalG3N or DJI's start-up cites its source; `(not verified)` marks an inference.

## 0. The rules this design must keep

From [SAFETY.md](../../SAFETY.md) and the issue: never write `/system`; never touch OTP, the bootloader, the radio's
modem firmware or the display controller's registers; no power cycle as part of a script; the firmware stays at
01.00.1400; anything that starts at power-on must be removable without a PC. The owner decided on 10 December
([PLAN](../PLAN.md)): start from the PC only for now, and design the code so a menu item and a power-on start can
call the same controller later without rewrites.

## 1. What already exists (cited)

### 1.1 The natartos menu framework

Read at commit `f51ba1de3c288e4bd931928750f281b464577c9e` (the pin the [menu-integration task](../tasks/menu-integration.md)
names), [github.com/grom-labs/natartos](https://github.com/grom-labs/natartos):

- The framework is a **preload** library (`mods/menu/mod.json`: `"type": "preload"`, `hook_menu.so`): it is injected
  into the running `dji_glasses` UI process.
- App mods register entries with `natartos_menu_register()`
  ([mod.c:120](https://github.com/grom-labs/natartos/blob/f51ba1de3c288e4bd931928750f281b464577c9e/mods/menu/mod.c#L120));
  an entry is `{id, name, subtitle, icon_path, command}`
  ([mod.c:60-64](https://github.com/grom-labs/natartos/blob/f51ba1de3c288e4bd931928750f281b464577c9e/mods/menu/mod.c#L60)),
  the command up to 512 bytes ([mod.c:56](https://github.com/grom-labs/natartos/blob/f51ba1de3c288e4bd931928750f281b464577c9e/mods/menu/mod.c#L56)).
- **The menu holds at most 8 items:** `NATARTOS_MAX_MENU_ITEMS 8`
  ([natartos_common.h:263](https://github.com/grom-labs/natartos/blob/f51ba1de3c288e4bd931928750f281b464577c9e/include/natartos_common.h#L263));
  registration is refused when the slots are full
  ([mod.c:76](https://github.com/grom-labs/natartos/blob/f51ba1de3c288e4bd931928750f281b464577c9e/mods/menu/mod.c#L76),
  [mod.c:122](https://github.com/grom-labs/natartos/blob/f51ba1de3c288e4bd931928750f281b464577c9e/mods/menu/mod.c#L122)).
- **A tap runs the entry's `command` through libc `system()`:** the action handler calls `g_system(s->command)`
  ([mod.c:266-273](https://github.com/grom-labs/natartos/blob/f51ba1de3c288e4bd931928750f281b464577c9e/mods/menu/mod.c#L266));
  `g_system` is resolved with `dlsym(RTLD_DEFAULT, "system")`
  ([mod.c:381](https://github.com/grom-labs/natartos/blob/f51ba1de3c288e4bd931928750f281b464577c9e/mods/menu/mod.c#L381)).
  `system()` blocks the calling thread and its child runs **inside `dji_glasses`**.
- **Item labels are static between menu reloads:** the title/subtitle strings are recreated every `Reload` because
  the EW GC frees them ([mod.c:316-321](https://github.com/grom-labs/natartos/blob/f51ba1de3c288e4bd931928750f281b464577c9e/mods/menu/mod.c#L316));
  the framework has no push-based label update. Items are re-injected on every `More`-menu `Reload`
  ([mod.c:347-364](https://github.com/grom-labs/natartos/blob/f51ba1de3c288e4bd931928750f281b464577c9e/mods/menu/mod.c#L347)).
- **The loader has its own crash guard:** it counts starts in `/data/.natartos_bootcount`
  ([natartos_loader.c:28](https://github.com/grom-labs/natartos/blob/f51ba1de3c288e4bd931928750f281b464577c9e/src/natartos_loader.c#L28)),
  enters safe mode (mods skipped) at 5 or with the kill-switch `toolya natartos safe on`
  ([natartos_loader.c:411-431](https://github.com/grom-labs/natartos/blob/f51ba1de3c288e4bd931928750f281b464577c9e/src/natartos_loader.c#L411),
  [README.md:22-24](https://github.com/grom-labs/natartos/blob/f51ba1de3c288e4bd931928750f281b464577c9e/README.md#L22));
  the counter resets only after the process survives 30 s
  ([natartos_loader.c:248-256](https://github.com/grom-labs/natartos/blob/f51ba1de3c288e4bd931928750f281b464577c9e/src/natartos_loader.c#L248)).
  The inject script gives up after 5 exits in 120 s ([deploy/inject.sh:5](https://github.com/grom-labs/natartos/blob/f51ba1de3c288e4bd931928750f281b464577c9e/deploy/inject.sh#L5)).
- natartos is installed by Shramko Goggles Link and **started from the PC, with no boot hook**
  ([menu-integration task](../tasks/menu-integration.md)). After a power cycle the menu — and any item we inject —
  is gone. That is the safe default.

### 1.2 The controller `odji_ctl` (reviewed spec, not built yet)

The [controller spec](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/task/goggles-controller/docs/tasks/goggles-controller-spec.md)
defines everything this design reuses; this document does not restate it. What it fixes for us:

- The verbs `start / stop / status / scan / selftest / boot / alive / enable` and one `restore_all` on every exit
  path (spec §3, §6.2).
- The state machine `DIGITAL_STOCK / DIGITAL_HOOKED / PREFLIGHT / STARTING / ANALOG / STOPPING /
  NEEDS_POWER_CYCLE` (spec §4), records keyed by `boot_id` (spec §6.1), the detached session, the dead-man watchdog
  and the stop takeover (spec §7).
- §8.2 already decides the menu shape: **a thin trigger** — each menu entry's `command` only appends one line to
  `ctl/cmd` and exits at once; a long-lived `_supervisor` (the `_session` + `_watchdog` pair in idle mode) started
  **outside the UI process tree** consumes it and acks each `seq` in `analog.status`; no ack within 2 s and the menu
  shows "controller not running".
- §8.3 already decides the power-on shape: the `boot` verb (boot counter, `DISABLED` kill switch, charger skip,
  **never touches the radio**) is the only thing a power-on hook may call; hook options A/B/C are ranked, none is
  chosen, the owner deferred the hook.

### 1.3 How AnalG3N does it (read-only reference)

Read at clone commit `995f23b` (codeberg.org/yi5/AnalG3N, main):

- Their mod injects a native **"ODJI"** row into DJI's main menu and writes `analog` / `close` to the command file
  `/data/local/tmp/odji/menu.cmd` that their daemon watches
  ([display-compositor-and-ui.md §2](https://codeberg.org/yi5/AnalG3N/src/branch/main/findings/mods-and-ui/display-compositor-and-ui.md)).
  The same shape as our thin trigger: the menu writes a file, a daemon outside the UI does the work.
- Their "One-Click Permanent Install" (README, Option A) patches `/vendor/lib64/gps.default.so` and installs to
  `/vendor/odji/`, so a stock **Analog FPV** entry appears in DJI's own Status → Switch Aircraft menu after every
  reboot, no PC. That is exactly the write our rule 5 forbids; their Option B writes nothing outside
  `/data/local/tmp/odji/` and needs the PC each session (as cited by the [#76 write-up](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/docs/power-on-start-finding/docs/design/power-on-start-findings.md)).
- Their `.boot_id` and `DISABLED` files live in a persistent folder for the same reason ours do (spec §6.1).

### 1.4 The power-on question was already answered once: issue #76

The [#76 write-up](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/docs/power-on-start-finding/docs/design/power-on-start-findings.md)
(branch `docs/power-on-start-finding`, commit `d6fbda4`) concludes: **we do not know a way today to reach root on a
stock, enforcing Goggles 3 (firmware 01.00.1400) that keeps rule 5 and needs nothing outside the goggles for that
boot.** Every known route either needs an external sender each boot (the PC's service mode, the `dji_blackbox` RCE
from a host, toolya's one-DUML-frame root) or writes `/vendor` persistently (AnalG3N Option A). The DJI stock menu
has no analog entry of its own to repurpose; it only appears once a vendor patch adds it. The SELinux permissive
byte, the radio RAM and the hook do not survive a power cycle; `/data/local/tmp/odji` does (spec §6.1).

## 2. Where a start at power-on could live (the option list #38 asks for)

Each option: what it writes and where, how it survives a power cycle, how a pilot removes it without a PC, how it
fails. All must keep the §0 rules.

| Option | What it writes, where | Survives a power cycle | Removed without a PC | How it fails | Verdict |
|---|---|---|---|---|---|
| **A. init `.rc` service** — a `/vendor/etc/init` entry running `sh /data/local/tmp/odji/odji_ctl boot` | one `.rc` file in `/vendor/etc/init`; a SELinux-domain decision | Yes — init runs it every boot | The `.rc` file can be deleted over adb; but the `/vendor` write itself needs a PC to undo if the file is corrupt | A new domain needs vendor-policy edits (boot-critical); the rights of an existing domain for our files are not verified; a hanging service blocks init — so `boot` must do file operations only and exit | **The only remaining candidate** (spec §8.3). Built only after a hardware proof that it needs nopolicy edit, that `boot` runs in that domain under enforcing, and that it does file operations only |
| **B. `gps.default.so` DT_NEEDED patch** — an 18-byte `.dynstr` patch so `dji_sys` loads an extra library | `/vendor/lib64/gps.default.so` (18 bytes) + the library under `/vendor/odji/` | Yes | Only by restoring the original `.so` from a bit-exact backup (a PC) | `dji_sys` owns the USB gadget; a bad library needs a physical power cycle; a wrong patch can brick USB | **Rejected** (spec §8.3). This is what AnalG3N Option A does: it works for them and breaks our rule 5 |
| **C. `/data` boot script** — an opt-in block in a DJI boot script | under `/data` (no `/vendor` write) | Unproven | Yes — remove the block | The `/data` mapping path failed in AnalG3N's tests; who runs it and when is unknown | **Research item only** (spec §8.3) |
| **D. Nothing (today's default)** | nothing | n/a | n/a | nothing to fail; the menu item is gone after a power cycle (natartos is started from the PC) | **The current state.** #76: no safe entry point exists without a PC |

**Conclusion (unchanged from #76):** no option satisfies rule 5, proven-today and removable-without-a-PC at the same
time. This design therefore installs **nothing**: the `boot` verb, the counter and `DISABLED` exist from controller
migration step 0 (spec §8.3, §12), and a hook — option A, if ever proven — may call only `odji_ctl boot`. **R1
applies at power-on too** (spec §10): our programs do not run under enforcing and nothing provides permissive at
boot, so analog from the menu after a boot without a PC stays blocked until R1 is solved.

## 3. The menu item (thin trigger, per spec §8.2)

### 3.1 Why the menu must never do the work itself

- A tap runs `system(command)` **inside `dji_glasses`** and blocks (§1.1). A long `odji_ctl start` would freeze the
  UI for the whole start (up to the 1200 s `STARTING` budget, spec §4.3).
- The `system()` child stays in dji_glasses' service cgroup; `setsid` changes the session, not the cgroup, so an init
  stop or reap of the UI service would kill the controller, daemon and writer with no restore (spec §8.2; based on
  how AOSP init stops a service, **not verified** on the 01.00.1400 init version).
- Deliberate `dji_glasses` restarts would walk the loader's safe-mode counter (§1.1) toward safe mode.

### 3.2 The item

One registered entry — 1 of the 8 slots (§1.1):

| Field | Value |
|---|---|
| `id` | `odji-analog` |
| `name` | `ANALOG FPV` / `DIGITAL FPV` — the label follows the session state, read at every menu reload (§3.4) |
| `subtitle` | the state line (§3.4) |
| `command` | appends one line `seq=<n> verb=<analog\|digital> freq=<F> armed=<0\|1\|?>` to `/data/local/tmp/odji/ctl/cmd` and exits at once (spec §8.2). The exact shell one-liner and where `seq` comes from are implementation details of the menu mod (migration step 8, spec §12) |

### 3.3 What each press does

- **Press on `ANALOG` (`verb=analog`):** the supervisor — idle `_session` + `_watchdog`, started outside the UI
  process tree, by a PC session today and by the power-on hook later — picks the line up and runs
  `start --caller menu --on-fail hold` (the `hold` exitpolicy is accepted from the menu stage, spec §5.3). The UI
  does not wait: the pilot sees the goggles' own screen until the picture arrives.
- **Press on `DIGITAL` (`verb=digital`):** the supervisor runs `stop` through the takeover (spec §7.3):
  `restore_all` → `DIGITAL_HOOKED`. DJI digital video is back; the radio still runs our r9 hook in the AP ITCM with
  the band-4 words expanded, so this is **not stock** — only a power cycle returns `DIGITAL_STOCK` (spec §4.1).
- **Armed interlock, fail closed:** the supervisor refuses `verb=analog` unless `armed=0`. Only the UI knows the
  armed state, so the menu mod writes it into the command line. **The data source for "armed" on 01.00.1400 is
  unknown** (spec §14); until it is found, the menu's analog entry is refused.
- **No ack within 2 s** (the supervisor is not running): the menu shows "controller not running"; the PC verb path
  stays the fallback (spec §8.2).

### 3.4 What the pilot sees (the state shown)

The framework's labels are static between reloads (§1.1), so the item's `name`/`subtitle` are rebuilt from
`odji_ctl status` and `analog.status` on every menu reload — **the state shown always comes from the controller,
never from the last press** ([menu-integration task](../tasks/menu-integration.md)):

| Controller state | Menu label | Subtitle |
|---|---|---|
| `DIGITAL_STOCK` | `DIGITAL FPV` | `stock` |
| `DIGITAL_HOOKED` | `DIGITAL FPV` | `restored (hook in RAM)` |
| `PREFLIGHT` / `STARTING` | `ANALOG FPV` | `starting...` (BUSY) |
| `ANALOG` | `ANALOG FPV` | `freq=<F>`, or the alert `analog.status` carries in `hold` mode |
| `STOPPING` | `DIGITAL FPV` | `restoring...` (BUSY) |
| `NEEDS_POWER_CYCLE` | `DIGITAL FPV` | `power cycle needed` (ERROR) |
| supervisor not running | `ANALOG FPV` | `controller not running` (ERROR) |

While the menu stays open the labels do not update live (no push mechanism, §1.1); they refresh the next time the
menu is opened. The pilot watching the picture sees the video appear or not — that is the feedback during a start.

## 4. The guard, and every failure ending in stock digital video

### 4.1 Boot counter and kill switch (the power-on case, spec §8.3)

The `boot` verb, in order, and it never touches the radio: once per boot (`.boot_id`); **counter first** —
`boot_count += 1` consecutive unclean boots, at 3 write `DISABLED` and exit; then the `DISABLED` kill switch; then
the charger-mode skip; then clear the records of other boots; then start the idle supervisor for the menu, in
digital, never analog. `enable` is the inverse of the kill switch. natartos' own loader guard (§1.1) keeps running
underneath; this design never restarts `dji_glasses`, so it never walks that counter deliberately.

### 4.2 Failure cases

"Stock digital video" below means either `DIGITAL_HOOKED` (a verified `restore_all`: DJI digital works, the radio
still carries our hook in RAM until a power cycle) or `DIGITAL_STOCK` (a power cycle). The state never claims
DIGITAL for an unverified radio (spec §4.2).

| # | Case | What happens | Ends in |
|---|---|---|---|
| 1 | **The controller hangs mid-start** | The watchdog (spec §7.4) sees the state past its timeout (`STARTING` 1200 s) or the owner dead; it acts as the stopper: `setprop dji.sdrs_agent_service 1`, reclaim the lock, `restore_all` | `DIGITAL_HOOKED`, or `NEEDS_POWER_CYCLE` → a power cycle → `DIGITAL_STOCK` |
| 2 | **The radio arm stays bad** | Up to 3 bring-ups until GOOD; coverage under 75 % is reported as "bad arm state", never as "no transmitter"; after the last retry: `ARM STUCK BAD` → `STOPPING` → `restore_all` (spec §5.2) | as #1 |
| 3 | **`dji_glasses` restarts** (crash or UI reload) | The menu item disappears with it (natartos is started from the PC / re-injected on reload, §1.1); the supervisor is outside the UI tree, so an analog session survives; the controller never restarts `dji_glasses` itself — if a later step ever needs it: wait out the 30 s health window or reset `/data/.natartos_bootcount`, and start stock dji_glasses if the inject script gives up (spec §8.2) | digital session: stock UI is stock digital video; analog session: the picture continues, and the next `stop` (or the gone menu) leaves `restore_all` to bring digital back |
| 4 | **The menu framework is not running** (natartos not started, or loader safe mode) | The item simply does not exist; nothing is queued; the PC path stays the fallback (spec §8.2) | nothing to restore; `status` tells the pilot what state the last verb left |
| 5 | **Two presses in a row** | The directory lock (`mkdir`, atomic, spec §6.1) serialises them: the second press writes `stop.req` (takeover, spec §7.3) or is refused by the state machine (an invalid transition); no second session starts | the first session's exit path runs `restore_all` |
| 6 | **Battery pull mid-start** | The power cycle resets the radio RAM, the hook and the SELinux byte; the `/data/local/tmp/odji` files survive but their records carry the old `boot_id`, so they read as `DIGITAL_STOCK` and are cleared by the next verb with **no radio action** (spec §6.1, §6.2 rule 2) | `DIGITAL_STOCK` — true stock, the strongest form |
| 7 | **The battery runs out mid-`ANALOG`** | Same as #6: the next boot is `DIGITAL_STOCK`; a stale `touched` from another boot is removed with no radio action | `DIGITAL_STOCK` |
| 8 | **The `STOPPING` budget (420 s) is over** | Kill the stopper's process group, `setprop dji.sdrs_agent_service 1`, `NEEDS_POWER_CYCLE` (spec §4.3, §7.3) | a power cycle → `DIGITAL_STOCK` |
| 9 | **A restore is not verified** (words not STOCK, or plane 4 on) | Keep `touched`, write `NEEDS_POWER_CYCLE`, the loud verdict `NOT FULLY RESTORED` (spec §4.2, §6.2) | a power cycle → `DIGITAL_STOCK` |
| 10 | **A crash loop at power-on** (only if a hook ever exists) | 3 unclean boots write `DISABLED`; the hook skips; a charger-mode boot skips (spec §8.3) | the stock DJI boot, none of our code runs |

**Every row ends in stock digital video.** The design never claims DIGITAL for an unverified radio, and the only way
back to `DIGITAL_STOCK` is a power cycle until `stop --stock` is proven on hardware (spec §6.2).

## 5. State table (controller state → what the menu shows → who may enter it)

| State | Menu shows | Entered by | Left by |
|---|---|---|---|
| `DIGITAL_STOCK` | `DIGITAL FPV` / `stock` | power cycle; a verified `stop --stock` (after its hardware proof) | `start` (any caller) |
| `DIGITAL_HOOKED` | `DIGITAL FPV` / `restored (hook in RAM)` | a verified `restore_all` | `start`; power cycle |
| `PREFLIGHT` | `ANALOG FPV` / `starting...` | `start` accepted | gates OK → `STARTING`; refusal → the state it found |
| `STARTING` | `ANALOG FPV` / `starting...` | gates OK | arm GOOD + tune → `ANALOG`; error/timeout/stop → `STOPPING` |
| `ANALOG` | `ANALOG FPV` / `freq=<F>` | tune locked | `stop` / watchdog / `--on-fail digital` failure → `STOPPING`; in `hold` only an explicit `stop` leaves |
| `STOPPING` | `DIGITAL FPV` / `restoring...` | any exit after `touched` | verified restore → `DIGITAL_HOOKED`; else `NEEDS_POWER_CYCLE` |
| `NEEDS_POWER_CYCLE` | `DIGITAL FPV` / `power cycle needed` | unverified restore, or a killed restore | a new `boot_id` clears it; a later verified `stop` may leave it |
| `DISABLED` (file, not a state) | menu item refuses to start analog | 3 unclean boots via `boot` | `enable` |

## 6. Open questions

1. **R1** (spec §10): root + SELinux permissive without a PC. Until it is solved, analog from the menu or at
   power-on after a boot without a PC is blocked; the menu stage works only inside a PC session (the supervisor is
   started by the PC).
2. **The "armed" data source** on 01.00.1400 is unknown (spec §14) — the menu's analog entry is refused until it is
   found.
3. **Hook option A proof**: no SELinux-policy edit, `boot` runs in the init domain under enforcing, file operations
   only (spec §8.3).
4. **The owner's decision on a `/vendor` write** (the AnalG3N Option A style): the only proven PC-free route; it is
   a call for the owner, not something to default into (#76).
5. **Live label updates while the menu is open**: the framework rebuilds labels only on `Reload` (§1.1, §3.4);
   whether a reload can be triggered from the supervisor side is not verified.
6. **The cgroup behaviour of a `system()` child** (spec §8.2, not verified): the init version on 01.00.1400 is not
   checked.
7. **R10** (spec §10): whether a detached session survives an adbd restart.
8. The exact `ctl/cmd` line format and the source of `seq` are implementation details of the menu mod (migration
   step 8, spec §12).

## 7. What this design does not do

- It installs nothing and adds no hook code (migration step 9 is design-only, spec §12).
- It never restarts `dji_glasses`, never writes `/system`, and makes no `/vendor` write without a separate,
  owner-approved stage with its own backup (spec §9, §11).
- It claims no physical override button combination — none is verified (spec §8.3).

## Sources

- natartos, commit `f51ba1de3c288e4bd931928750f281b464577c9e`: `mods/menu/mod.c`, `mods/menu/mod.json`,
  `include/natartos_common.h`, `src/natartos_loader.c`, `deploy/inject.sh`, `README.md` — file:line inline above.
- Controller spec and task: `docs/tasks/goggles-controller-spec.md` and `docs/tasks/goggles-controller.md`, branch
  `task/goggles-controller` (links above); the spec's §4 state machine, §6 records, §7 session/watchdog, §8.2 menu,
  §8.3 boot verb, §10 risks R1-R12, §12 migration steps 8-9.
- Menu-integration task: [docs/tasks/menu-integration.md](../tasks/menu-integration.md) (this branch).
- Power-on findings (#76): `docs/design/power-on-start-findings.md`, branch `docs/power-on-start-finding`, commit
  `d6fbda4` (link above).
- AnalG3N (read-only), clone commit `995f23b`: `findings/mods-and-ui/display-compositor-and-ui.md` §2 and the
  README "One-Click Permanent Install" (as cited by the #76 write-up).
- DJI start-up facts on firmware 01.00.1400, measured on the maintainer's goggles on 10 December: `sys.boot_completed`
  is empty (wait for the `dji_glasses` process); SELinux was Enforcing again after a PC move; the shell is mksh and
  the toybox `timeout` codes are 136/142/143 — all via the
  [controller task](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/task/goggles-controller/docs/tasks/goggles-controller.md)
  and [KNOWLEDGE.md](../KNOWLEDGE.md).