# Power-on hook: design (odji_ctl spec §12 step 9 — design only, not installed)

**Status.** Step 9 of the odji_ctl migration ([goggles-controller-spec.md](goggles-controller-spec.md) §12). Design
only — no hook code, nothing installed. The task file is explicit: *"Power-on (later, designed, not installed): a
start at power-on with a crash-loop guard, a persistent 'touched' flag, recovery on start and a full rollback. It is
**not installed**, and this task does not install it."* The `boot` verb, the crash counter and the `DISABLED` kill
switch exist since step 0; this note completes the power-on hook design that spec §8.3 sketches, for the owner's
decision — §8.3 defers it (*"none is chosen; the owner has deferred the hook"*).

**Sources.** Spec §8.3 (the `boot` verb, the hook options, R1 at power-on, the physical override, the full rollback),
§9 (file layout, versioned install) and §10 (R1, R8, R9). Prior art: tinkerglass
(github.com/tinkerglass-org/tinkerglass, AGPL-3.0, the Goggles 3 mod platform), read from its public docs and commits
on 2026-12-16. Every claim about tinkerglass is its author's claim; nothing here was run on goggles by us.

## 1. What the hook must do

One thing only: at power-on, run `sh <root>/odji_ctl boot` exactly once. The `boot` verb (spec §8.3, step 0) is the
only thing any power-on hook may call, and it never touches the radio: a once-per-boot `.boot_id` guard; the counter
first (`boot_count += 1` per boot, and at 3 consecutive unclean boots write `DISABLED` and exit); exit if `DISABLED`
exists or on a charger-mode boot; clear the records of earlier boots; start the idle `_supervisor` in digital, never
analog; the supervisor marks the boot clean after a healthy run. The hook adds nothing of its own — no radio, no
SELinux, no files beyond what `boot` writes. `enable` is the inverse of the kill switch.

## 2. Mechanism: an init `.rc` service (option A, the only remaining candidate)

Spec §8.3 ranks the hook options by risk to a single headset: **A** — an init `.rc` service, a `/vendor/etc/init`
entry running `sh odji_ctl boot` — is the only remaining candidate; **B** (a `gps.default.so` DT_NEEDED patch) is
rejected, because `dji_sys` owns the USB gadget and a bad library needs a physical power cycle; **C** (a `/data` boot
script) is a research item only, the `/data` mapping path having failed in AnalG3N's tests. R8 rejects B, C and any
other SELinux poke.

The design for A, under the spec §9 install rules:

- The `.rc` entry is part of the versioned install: listed in `manifest.sha256` (sha256 + mode) and written atomically
  per file (skip if equal, push to `.tmp`, check the sha, `mv -f`). The `/vendor` write is the separate one-off,
  owner-approved stage with its own backup, gated before the remount (not dm-verity, product `e3t_zv902`, free space)
  and remounted ro in a `finally`, verified with `mount`.
- The entry runs the boot verb from the persistent install path (`/vendor/natartos/apps/analog/odji_ctl`, spec §9
  "Later") or from `/data/local/tmp/odji/odji_ctl` (today), with `$ROOT` set accordingly — the controller differs only
  by `$ROOT` (§9).
- The service does file operations only, the boot verb's contract, and must run under enforcing with no
  vendor-policy edit — that is §4's proof, and the condition §8.3 puts on building A at all.

## 3. Prior art: tinkerglass' boot start, validated on hardware

tinkerglass runs its boot start through `boot.rc` actions on init and validated it on hardware: *"USB mode at boot
start (control 0/1, video; ADB without DUML), BACK bypass leaves stock USB, `tg stop`/install keep USB, `tg-usbd`
restart — validated on hardware under enforcing (fw 01.00.1600, Windows 11 host)"* (docs/safety.md, 2026-12-16). What
transfers to us:

- **The boot gates run in order before anything else.** Their `tgd boot` passes a kill switch, a boot mode, a
  firmware-build-unchanged-since-install check, a BACK bypass and an attempt ladder before the one kernel-memory write
  per boot (I8: the SELinux enforce byte through `/dev/mem`, only at a firmware-matrix address whose word has the
  expected signature; a failed switch starts no session, keeps the stock UI and counts as a failed start, so the
  attempt ladder pauses boot start after repeated failures). The same gates-first shape as our `boot` verb —
  independent confirmation on Goggles 3 that the design holds.
- **The rollback disarms the trigger.** *"A commit of a version without an rc disarms the trigger, a rollback to one
  did not, so the trigger stayed armed for an rc that is gone. A failed disarm is reported like the rc errors: rolled
  back, but not clean"* (tgd commit `e86f22badb`, 2026-12-16). Our §6 uninstall must remove or disarm the `.rc` and
  report a failed disarm, never stay silent.
- **Init keeps the rc it parsed until a restart.** After an update across a layout change their `tgd` refuses the
  switch and asks for a restart; after a revert the older `tgd` power-cycles once. A versioned `.rc` with a recorded
  identity is the pattern; our `manifest.sha256` already pins every file.
- **A pitfall to avoid.** *"A first try from a detached child of the ADB shell hung the goggles (init's `stop adbd`
  kills adbd's whole cgroup … USB unbound, screen dark until a power-cycle, the unsynced boot trigger lost)"*
  (docs/safety.md). The boot service must be init's own, never a detached child of an adb shell session.

What does **not** transfer: their firmware is 01.00.1600, ours is 01.00.1400 (the build gate refuses a `devmem` on
another kernel — R12); their `tgd` is a daemon with a contract tree, ours is one POSIX sh script; and their I8 SELinux
switch is their answer to R1, which we defer (§5). What it proves for us: **the init `.rc` boot mechanism runs on
Goggles 3 under enforcing** — the hardware proof §8.3's option-A condition asks for, for the mechanism itself. Our own
proof is still needed, for our files and our domain (§4).

## 4. The hardware proof option A still needs

§8.3: option A is *"Built only after a hardware proof that it needs no-policy-edit and that `boot` runs in that domain
under enforcing, doing file operations only."* On a single headset (R8), on 01.00.1400, before any hook code is
written:

1. An init `.rc` service runs `sh odji_ctl boot` in a domain that permits the boot verb's file operations under
   enforcing, with **no vendor-policy edit**.
2. The boot verb's records (`.boot_id`, `boot_count`, `DISABLED`, `ctl/`) are created and updated in that domain under
   enforcing.
3. A power cycle with the hook installed reaches `boot` exactly once (the `.boot_id` guard), and the radio stays stock
   (`boot` never touches it).
4. The kill switch (`DISABLED`) and a charger-mode boot both skip the hook.

If any of these fails, option A is not built and the hook stays deferred — there is no B/C fallback (R8).

## 5. R1 at power-on stays deferred

Our programs do not run under enforcing, and nothing provides permissive at boot, so the boot verb does file
operations only and starts the idle supervisor in digital; **analog from the menu or at power-on without a PC stays
blocked until R1 is solved** (spec §10 R1; the owner's decision for now: PC only). Tinkerglass' I8 is the recorded
prior art for lifting that deferral later — one kernel-memory write per boot after every boot gate, through `/dev/mem`
at a firmware-matrix address with the expected signature, with an attempt ladder that pauses after repeated failures —
but until the owner lifts it, the hook does not touch SELinux and the boot verb writes nothing to `/dev/mem`.

## 6. Physical override and rollback

Today a power cycle gives stock because nothing starts at power-on; once a hook is installed that is no longer
guaranteed for the UI side. What remains (spec §8.3): the radio always boots stock (`boot` never touches it); 3
unclean boots set `DISABLED`; a charger-mode boot skips the hook. There is no verified button combination for an
override — do not claim one.

Rollback is the spec §8.3 full rollback under §9's versioned install (write `DISABLED`, `stop`/`restore_all`, restore
the stock UI, remove every manifest path from `/vendor`, restore any modified stock file from a bit-exact backup,
`sync`, remount ro, verify by re-hashing every manifest path or confirming absence, and remove the `/data` state),
plus the §3 disarm lesson: removing the `.rc` must disarm the trigger, and a failed disarm is reported, not silent.
Soft rollback without touching `/vendor`: `DISABLED` makes the next boot skip the hook.

## 7. Decision requested

Build option A after the §4 hardware proof passes on 01.00.1400, or keep the hook deferred. This PR carries the design
only: no hook code, nothing installed, and no change to the controller, the start/stop scripts, the traces or the
radio path.