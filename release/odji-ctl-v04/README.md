# odji-ctl v0.4 — the goggles controller, migration step 0

`odji_ctl` is the POSIX sh controller for the v0.4 (colour) analog release: one script that owns the whole analog
lifecycle, designed in `docs/tasks/goggles-controller-spec.md` (branch `task/goggles-controller`). This folder is
**migration step 0** (spec §12): the scaffold and the `boot` verb — the endorsed, rule-2-safe power-on entry from
issue #76 — with the kill switch and the state records. **No radio code yet**: `start` / `stop` / `scan` / `selftest`
are contract stubs that report the radio path is not wired (migration steps 2–7) and never send a radio command.

`release/v0.1/` and its `SHA256SUMS.txt` are untouched (the maintainer's instruction of 17.12 on #184: build from
v0.4, not from v0.1).

## What step 0 does

- **`boot`** (spec §8.3) — the only thing a power-on hook may call, in this order, and it never touches the radio:
  1. once per boot (`ctl/.boot_id` vs `/proc/sys/kernel/random/boot_id`);
  2. the counter first: `boot_count += 1`, at 3 consecutive unclean boots it writes `ctl/DISABLED` and stops (no time
     window — one crash per boot would defeat it);
  3. `ctl/DISABLED` is the kill switch; a charger boot skips the hook;
  4. records of other boots are stale: `touched`, the session lock and `stop.req` of another `boot_id` are cleared and
     the state returns to `DIGITAL_STOCK` (rule 6: a power cycle lands on stock);
  5. the idle supervisor and 6. the clean mark (`boot_count = 0` after a healthy run) are skeletons here — they come
     with the later steps, so in step 0 the counter only comes back down through `enable`.
- **`enable`** — the inverse of the kill switch: removes `DISABLED`, resets `boot_count`.
- **`alive`** — touches `ctl/alive`, the PC heartbeat for the dead-man watchdog.
- **`status`** — prints the state record; never changes state.

The boot counter, the once-per-boot `.boot_id` and the `DISABLED` file follow AnalG3N's One-Click Permanent Install.
Rules from issue #76 honoured here: rule 2 (boot only checks state, never touches the radio), rule 3 (the per-boot_id
loop guard), rule 6 (a power cycle lands on stock).

## Layout on the goggles (step 0 part)

```
/data/local/tmp/odji/
  odji_ctl        this controller
  ctl/            state, .boot_id, boot_count, DISABLED, alive, (later: touched, lock/, stop.req, session.log)
```

## Tests (no goggles)

`test/test_boot.sh` drives the controller with `ODJI_ROOT` pointed at a temporary folder and a fake `adb` first on
`PATH` — the boot verb must never call it, and the test asserts that (rule 2). It covers: a fresh boot on untouched
goggles lands on `DIGITAL_STOCK` with zero radio calls; two presses of the same boot do nothing the second time;
three unclean boots trip `DISABLED` and it stays tripped; `enable` resets it; records of another boot are cleared.
The suite runs `odji_ctl` under `sh`, and under `dash` / `bash` when they exist, so a bashism mksh on the goggles
would reject fails the test (spec §2):

```
bash test/test_boot.sh        ->  30 passed, 0 failed
```

## What is next (spec §12)

Steps 1–7 port the reference bring-up trace, `s2_lkcon`, `restore_all`, the gates, the arm retries and the live
supervisor into this controller; step 9 is the power-on hook (design only — `boot`, the counter and `DISABLED` already
exist from step 0). The `/vendor` persistent-install design (issue #76 variant 1) is a separate design PR for the
maintainer's review.