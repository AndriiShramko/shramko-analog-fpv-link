# N3 one-button, from evidence: what already works and what the single manual step really is

Date: 2026-12-18. Scope: DJI Goggles N3 (model `e3t_zv300`). This note collects the
primary evidence that a **one-button, automatic** analog/display path on the N3 is real and
has been run by users, corrects an earlier internal "it can't be automated" conclusion, and
specifies the exact one-button flow and the one step that is genuinely manual.

Everything below is cited to code, commits, issues or user reports. "Observed/tested" and
"claimed/unverified" are kept apart on purpose. GitHub handles are written as plain names with
profile links, without `@`, so nobody is pinged.

## Verdict

One-button automatic N3 is **not blocked by any tested impossibility.** The root step is
already automated in software, the automation has been run by N3 owners, and the only step that
is genuinely a user action is a **firmware requirement** (the exploit works on `01.00.0900`;
DJI patched it in `1000+`, so a newer unit needs a one-time DJI Assistant 2 downgrade). The
rooting itself is not the blocker.

The earlier conclusion "the root-ADB step cannot be automated in-rules / N3 adb = TEE auth, no
reversible temp-root" was a desk conclusion: it was never run against an N3 (we own none). This
is the `absence-is-not-proof` case: absence of a found method was read as impossibility.

Where it came from, fairly: the conclusion rests on the Goggles Link study
`docs/research/n3/N3_0600_TEMPORARY_ACCESS.md`, which is **static decompilation only** ("No
device or Windows runtime test is claimed"), on firmware **0600**, of just two candidates, and
which itself states it is "a decision about the inspected candidates, **not proof that temporary
access is impossible**." The determination turned that narrow, hedged static finding into a
device fact. What is genuinely open is narrower still: a *Goggles-3-identical single-command*
root uses a TEE one-time-auth credential that is unrecovered on 0600. One-button N3 does **not**
need that — it needs the already-working RCE root chained to `try`, which 0900 supports.

## What already works (observed, with sources)

### 1. The root step is automated — no user types adb or root

- Our **Shramko Goggles Link** ships the automated path today as `--experimental-n3-adb`
  (`orchestrator/n3_adb.py`). Over USB (any driver) it opens the N3 DUML log-export port,
  injects a command listener on `192.168.60.2:4444`, pushes three readable `.sh` files and runs
  one: it sets `service.adb.root 1` ("this is what gives us the su domain") and switches the USB
  gadget to a composition that carries adb. The user types nothing. It is adapted from the
  E420Z exploit (credited below).
- Everything it changes is **temporary**: a `stock_usb.sh` restores the stock composition, and a
  reboot/power-cycle does the same by itself (the boot script writes the stock composition at
  start). Nothing is written outside `/data`.
- Upstream methods that automate the same root: **LAP87/OpenDJI** (MIT) — the source of the N3
  `dji_blackbox` RCE and the Sparrow2 SDR stack; **E420Z/DJI-GOGGLE-N3-ADB-ROOT-SHELL-APP**
  (AGPL-3.0) — a GUI that gets a root shell over the same RCE; **nitinbngowda/OpenN3Display**
  (GPL-3.0) — a one-button Windows GUI whose "Connect" fires the RCE and chains
  enable-adb → install → analog → menu.

### 2. Users have run the automated root on real N3s

- `01.00.0600`: user `1z2z7` (github.com/1z2z7), issue
  [#73](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/73) — "adb comes up as
  root (u:r:su:s0)".
- `01.00.0900`: N3 owners ran the adb step on their own goggles (our Goggles Link
  `warnings.md`); live video confirmed by three testers in Goggles Link #113.
- `01.00.1300`: E420Z PR #4 (contributor `savas8008`, a real fw-1300 device) ended with a
  working root shell (`uid 0`, `dji_services`) — the same success signature as 0900 — after
  three app-side fixes and running as Administrator.
- `01.00.0900`, **reversible**: user `koderkolyok` (Goggles Link issue #7) opened a temporary
  root adb himself, then power-cycled the goggles back into stock mode. This is the direct
  counter-evidence to "no reversible temp-root exists": a user did exactly that on the target
  firmware and reverted cleanly.

### 3. A decoded analog picture has been seen by users

- A separate Goggles Link test build (`v1.6.6-n3-test-7`) showed an N3 owner a picture; one owner
  had to switch the goggles off and on (our `warnings.md`).
- OpenN3Display issue #6, user `devil120442` (2026-12-14): "Streaming and tethered analog (GUI
  Start) work fine."
- Caveat (honest): the picture is the least stable part. Independent users report black-screen
  / arm failures on the analog path (OpenN3Display #4, #7, #14, #15, #16). PC-screen streaming
  is the reliable half. Our own internal-radio module's picture is **not yet confirmed on an N3**
  (issue #73).

### 4. Our analog side is already one-command after root

`release/<ver>/models/n3/analog_cli_n3.py` ships `status / try / end / pause / resume` as real
verbs. `try` runs end-to-end automatically (adb-push payload → start daemon → `LD_PRELOAD`
overlay) behind a careful preflight: exactly one device → it is an N3 (`ro.build.product` /
`ro.product.device`) → firmware is `01.00.0900` → the adb shell is `uid 0`. It deliberately
ships **no exploit** and refuses until a root adb is open — because the root belongs in Goggles
Link (`n3_adb.py`), not duplicated here. So the analog half needs no new work to be one-button:
it is already a single command once root is open.

## The one-button flow (how the pieces join)

```
Goggles Link N3 button
  1. close DJI Assistant 2  (window + tray + background service — it can hold USB interface 4)
  2. n3_adb activation       (--experimental-n3-adb path): DUML RCE -> root adb, USB gadget +adb
  3. analog_cli try --model n3 --accept-risk   (already automatic: push -> daemon -> overlay)
  4. picture; End/Stop restores stock; reboot/power-cycle also restores stock
```

- Step 2 and 3 already exist. The remaining work is wiring them behind **one** button instead of
  two experimental launcher flags, with a firmware preflight.
- A firmware preflight gates the button to `01.00.0900` and, on a newer unit, shows the one-time
  DJI Assistant 2 downgrade guidance rather than failing silently. This mirrors what
  OpenN3Display already does (preflight `fw==0900`, battery ≥ 40%, auto-revert).

## The single manual step (named, as asked)

**Firmware.** The `dji_blackbox` RCE that gives automated root exists on `01.00.0900` and was
patched by DJI in `1000+`. A unit on `1000+/1100/1300/1400` needs a one-time user downgrade to
`0900` via DJI Assistant 2. We never automate this: touching bootloader / OTP / radio or DJI
firmware is out of frame (no guaranteed rollback). Everything after a `0900` unit is in the user's
hands is automated.

On `1100/1300` units a `body=d6` wall has been seen, but it is **not** a categorical refusal: a
fw-1300 success exists, and the `d6` runs are explained by not running as Administrator, by DJI
Assistant 2 holding USB interface 4, and by the exporter's idle/dedup state. The Goggles Link N3
lanes now close DJI Assistant 2 before activation (the same `assistant_gate` the Goggles 3 lane
uses; added 2026-12-14), so that cause is already handled — the earlier `N3_D6_FW11_WALL.md` note
that the N3 lane does not close Assistant is from 2026-12-10 and predates the fix. What is left to
close the wall is the Administrator / static-subnet handling and the exporter dedup: the payload
and cmd-id sweeps for that (E420Z `probe_payload_sweep.py`, `probe_cmdid_sweep.py`) are written
but have not been run on a device.

## Safety frames (public-surface #1 and #9)

- **Volatile by default:** the proven path writes only under `/data`; a reboot/power-cycle returns
  the goggles to stock. That is the built-in rollback and recovery path.
- **Stable-first (owner priority):** a reboot-surviving install is possible without the risky
  `/vendor` writes — OpenN3Display keeps a persistent root in `/cache/upgrade_test` (an upgrade-hook
  directory), **zero `/vendor` writes**. If we adopt it, each changed file gets a SHA-256 copy on
  the PC and on the goggles, a tested revert, a recovery path (DJI firmware reinstall), and explicit
  consent — same rule we already follow for the Goggles 3 `/vendor` install. The analog radio itself
  stays volatile (RAM; TX hard-blocked).
- A firmware preflight and auto-revert gate every run; TX stays blocked; nothing writes to
  `/system`, `/vendor`, bootloader, OTP or radio firmware on the volatile path.

## Licenses (all compatible with our AGPL-3.0)

- nitinbngowda/OpenN3Display — **GPL-3.0-or-later** (one-button analog + root).
- E420Z/DJI-GOGGLE-N3-ADB-ROOT-SHELL-APP — **AGPL-3.0** (exact match; cleanest root reference).
- LAP87/OpenDJI — **MIT** (RCE + SDR source).
- TamairNV/analog-n3 — **GPL-3.0** (but "you root it yourself" — not automated).
- Do **not** use: repos with no licence (e.g. the `vincenttod-prog` N3 flasher repos) or PolyForm.

## Credit

- E420Z (github.com/E420Z) wrote the N3 root app our automated path is built on
  (`DJI-GOGGLE-N3-ADB-ROOT-SHELL-APP`); already credited in Goggles Link `CONTRIBUTORS.md`.
- LAP87/OpenDJI is credited in our `README.md` third-party section.
- nitinbngowda/OpenN3Display — GPL-3.0; cite and credit if any code or approach is reused.

## Remaining work

- **Goggles Link (owner of that code):** the N3 machinery is already in place — root activation
  (`--experimental-n3-adb`), the DJI Assistant 2 close (added 2026-12-14), the PC-screen chain
  (`--experimental-n3-stream`, verified on a real N3 by koderkolyok), the readiness check and the
  `d6` sweep. What remains is to expose it as one button (chain root → `analog_cli try --model n3`
  behind a single entry instead of the experimental flags), add a `0900` firmware preflight +
  downgrade guidance, move `zv300` from `refused` to an experimental/supported profile once an
  fw-0900 owner confirms the analog picture, and run the written sweeps to close the fw-11/13 wall.
  This is GUI and hardware-verification work in the Goggles Link code and on a real N3.
- **Analog (this repo):** ready. The N3 module is already one-command after root.
- **Verification:** needs an N3 owner on `01.00.0900` — we own no N3. Call for confirmation runs in
  issue [#73](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/73).
