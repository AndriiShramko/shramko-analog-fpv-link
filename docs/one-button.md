# One button on Goggles 3, N3 and Goggles 2: what works and what does not

Shramko Goggles Link runs analog on a **Goggles 3** from one button: the program finds the goggles, turns on
service mode itself, installs the package and starts the picture, with no steps left to the pilot. This page says
why the **N3** and the **Goggles 2** cannot do the same today, names the exact step that blocks each, the rule that
keeps us from doing it for the pilot, and the nearest path inside those rules. It also says what the analog package
*does* do by itself once that step is past, and how Goggles Link reads the state so it can offer one guided flow.

Nothing here asks a pilot to run commands, change firmware, or roll a firmware back.

## What "one button" needs

Three things must happen before an analog picture appears, in order:

1. **Root ADB** is open on the goggles (a root shell over USB).
2. For the Goggles 2 only, the **Pigeon analog die is brought up** for analog (the radio is put into the mode that
   produces an I/Q stream).
3. The package **pushes its receive/display payload, starts it, and shows the picture** - then `end` puts the
   goggles back to stock.

On the Goggles 3, step 1 is a DJI **service-mode** command that the program sends itself. It is temporary and a
reboot undoes it, with a known way back, so Goggles Link can do it for the pilot. Steps 2 and 3 are automatic. That
is the whole one button.

The N3 and the Goggles 2 differ only at **step 1** (and the Goggles 2 also at step 2). The package already does
everything from the point root ADB is open; the block is getting there.

## Goggles 3 (zv902) - one button

The service-mode command opens root ADB on the Goggles 3, it is reversible by a reboot, and the program drives it.
Everything after is automatic. This is the model the other two are measured against.

## N3 (zv300) - not one button today; blocker: root ADB

- **Exact step that blocks it:** opening root ADB. The Goggles 3 service-mode command does **not** open ADB on the
  N3 - a community N3 report on firmware 01.00.0900 shows the identity handshake working but no ADB from that
  command (Shramko Goggles Link issue #7). The N3 gates ADB behind a secure-debug authorization the goggles' TEE
  must verify; that authorization token is not something this package can produce, and no reversible,
  recoverable temporary-root procedure has been established for it (firmware study in the Goggles Link project,
  `docs/research/n3/`). The N3 owners who run the community analog projects open root ADB with their own method,
  which is not part of this package.
- **Rule that stops us doing it for the pilot:** this package ships **no root exploit**, and a change to someone's
  goggles must be reversible with a tested way back and a recovery path if the goggles will not boot
  (`.claude/rules/public-surface-security.md`, items 1 and 9). An unproven, non-removable root path fails both.
- **What the package does by itself once root ADB is open:** it checks the model (`zv300`) and firmware
  (`01.00.0900`), pushes the RAM-only payload under `/data/local/tmp/odji`, starts the daemon and the overlay.
  `end` removes all of it; a power-off ends it, and its files stay on `/data` until `end`. No `/vendor` or `/system` write, no
  reboot. This is the N3 module's Try mode. **Nobody has seen a picture on an N3 from our package yet**, and we have no N3. The
  picture on 0900 that is reported comes from other projects, for example OpenN3Display. Up to v0.7.0 the firmware check of the module refused
  every real N3 (issue #73); v0.11.0 takes what an owner's goggles say. Permanent (reboot-surviving) N3 is tracked for owners in issue #73 and is not shipped (the public boot path is reported
  failing on 0900).
- **Nearest path inside the rules:** Goggles Link offers a guided hand-off - it detects the N3, explains the one
  root step, and points to the **author's own official installer** (the analog-n3 WebUSB installer) for it; the
  pilot consents there, and the package continues by itself the moment root ADB is up. Goggles Link never ships or
  performs the exploit; it hands off and resumes.

## Goggles 2 (zv900) - not one button; two blockers

- **Blocker 1 - there is no working analog for the Goggles 2's own radio anywhere yet.** Across the public
  projects, the only things that show an analog picture on a Goggles 2 are an **external** receiver or SDR dongle
  with a phone (windowed, not the goggles' radio, no install) and a **PC-screen-in** tool over DJI Virtual Flight -
  neither is analog on the goggles' own radio. Internal-radio analog is "in progress, nothing to use yet" upstream
  (OpenG2). So even with root there is nothing proven to start. This package ships the OpenDJI **receive/display**
  half only, as source and an experimental Try, not verified live on a Goggles 2 (issue #75).
- **Blocker 2 - the only root path is an exploit plus a firmware change.** Root on the Goggles 2 is the OpenG2 /
  GxVRX method on firmware V01.05, carried to V01.14 by a DJI update. That is a root exploit and a firmware step.
  **Rule:** no root exploit in our package, and we never ask a pilot to change or roll back firmware, nor write
  unverified persistent code to the goggles (`.claude/rules/public-surface-security.md`, items 1 and 9).
- **Step 2 is also manual:** bringing the Pigeon analog die up is OpenDJI's bench procedure, PC-driven with the die
  probed. This package does not flash the die.
- **What the package does by itself once root ADB and the die bring-up are present:** it pushes the receive/display
  payload with `g2_pipeline.sh` (no flash), starts it, and `end` (or a power-off) returns the
  goggles to stock. Nobody has reported a picture from our package on a Goggles 2 yet, and we have none. That is the Goggles 2 module's Try mode.
- **Nearest path inside the rules:** Goggles Link offers the same guided hand-off - it detects the Goggles 2, and
  for root points to OpenG2's own official tool, and for the die bring-up to OpenDJI's own procedure; the package
  continues after. Until internal-radio analog exists for the Goggles 2, the one-button win on this model is the
  PC-screen-in path (Shramko Goggles Link's own job), not analog.

## How Goggles Link reads the state (one flow across models)

Each module's result JSON carries a per-model readiness object - `n3` for the N3, `g2` for the Goggles 2 - so the
program drives one guided flow instead of parsing prose:

| field | meaning |
|---|---|
| `model` / `product` | the module's model name and the goggles' `ro.product.device` (`zv300`, `zv900`) |
| `firmware` (top level) | the goggles' `ro.build.version.incremental` |
| `ready` | true only when our analog is running |
| `reason` | a shared word: `ok`, `stock`, `needs_root_adb`, `needs_die_bringup`, `payload_not_built`, `needs_bash`, `perm_not_shipped`, `verb_not_in_*`, `wrong_device`, `wrong_firmware`, `bad_arguments`, `timed_out` |
| `needs` | when a blocker step is the owner's: `{what, automatable_by_us, official_tool, official_tool_url}`. `automatable_by_us` is always false for `root_adb` and `die_bringup` - that is the flag that tells Goggles Link to show the guided hand-off to the author's official tool rather than try it itself |

**Model detection:** `ro.product.device` is `zv300` (N3), `zv900` (Goggles 2) or `zv902` (Goggles 3); the
dispatcher also routes by `ro.build.product` (`e3t_zv300`, `e3t_zv900`). **Firmware:** `ro.build.version.incremental`.

## Summary

| Model | One button? | Blocked at | In-rules nearest path |
|---|---|---|---|
| Goggles 3 (zv902) | Yes | - | - |
| N3 (zv300) | No | root ADB (no reversible, recoverable path; no exploit in our package) | GL hands off to analog-n3's official installer for root, then the package continues (Try on fw 0900; no picture from it reported yet) |
| Goggles 2 (zv900) | No | (1) no internal-radio analog exists yet, (2) root is an exploit + firmware step | GL hands off to OpenG2 (root) and OpenDJI (die bring-up); internal-radio analog is not available yet |

Sources: the public round-2 scan of N3/Goggles 2 analog code, the Goggles Link N3 firmware study
(`docs/research/n3/` in that project), and the upstream projects OpenDJI, analog-n3, OpenG2 and GxVRX.
