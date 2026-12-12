# Finding for issue #76: no safe start point without a PC today

Issue [#76](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/76) asks for a way to start analog
**on the goggles themselves, without a PC**, after a reboot, while keeping its eight hard rules — in particular
rule 5: nothing in `/system`, and none of the other places [SAFETY.md](../../SAFETY.md) forbids (`/vendor`,
calibration, bootloader, radio firmware files, one-time memory).

**Verdict: we do not know a way to do this today that keeps rule 5.** This document is the write-up the issue
asks for when that is the result, not a design to build from. It stops short of code or an install step.

## Why

The chain the pilot would need, each boot, with no PC:

1. Reach a root shell on the goggles (today's `pc` entry calls `adb shell`, already root because Shramko Goggles
   Link's installer puts the USB link into service mode from the PC first).
2. Make SELinux permissive (the controller spec's own words:
   [`goggles-controller-spec.md`](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/task/goggles-controller/docs/tasks/goggles-controller-spec.md),
   section 6.1: *"`/data/local/tmp/odji` survives a power cycle; the radio RAM, the hook and the SELinux byte do
   not."* The permissive byte is written by a `devmem` poke to a physical address read back from a fresh kdump
   each boot; see [`docs/recon/duml-radio-probe.md`](../recon/duml-radio-probe.md), GGL-P14).
3. From there, call `odji_ctl start`.

Step 1 is the blocker. Every way we have found to get root on a stock, enforcing Goggles 3/N3 needs something
**outside** the goggles for that boot, or a persistent file in `/vendor` or `/system`:

- **Our own path (today):** the PC's Shramko Goggles Link installer puts the goggles into service mode over USB,
  each session. That is the PC connection #76 asks to remove.
- **`dji_blackbox` RCE** (N3 `01.00.0900`, documented in the public AnalG3N research,
  [`findings/root-and-security/n3-root-and-persistence.md`](https://codeberg.org/yi5/AnalG3N/src/branch/main/findings/root-and-security/n3-root-and-persistence.md)):
  a DUML frame sent over the USB bulk pipe from a **host** reaches a `system()` call in `dji_blackbox`. That host
  is doing the PC's job under another name; the same file notes cold reboots still need "a host-side trigger."
- **toolya's temporary root** (cited in our own
  [`docs/sources/2026-12-06-gemini-research-digest.md`](../sources/2026-12-06-gemini-research-digest.md)): "one
  DUML frame on the USB bulk pipe," explicitly "nothing written to flash" — so it, too, needs a sender every boot.
- **A persistent `/vendor` patch**, the one method we found that genuinely removes the PC after the first install:
  AnalG3N's own "One-Click Permanent Install"
  ([README, "Option A"](https://codeberg.org/yi5/AnalG3N/src/branch/main/README.md)) patches
  `/vendor/lib64/gps.default.so` and installs to `/vendor/odji/` so a stock "Analog FPV" entry appears in DJI's own
  **Status → Switch Aircraft** menu after every reboot, no PC. That is exactly the write rule 5 forbids, and the
  reason it exists at all is that the authors found no other way either: their own "Option B", the one that writes
  nothing outside `/data/local/tmp/odji/`, is the PC-each-session kind we already have.

We also checked whether a natartos menu item, once loaded for a session, could keep working after a reboot without
a fresh PC session. Our own [menu-integration task](../tasks/menu-integration.md) already answered this: *"natartos
is started from the PC today, so after a power cycle the item is gone; that is the safe default."* The DJI stock
menu has no "Analog FPV" entry of its own to repurpose; it only appears once a vendor patch adds it.

So: no stock, unprivileged action on the goggles reaches root or an equivalent, and every known way to make root
survive a reboot without a fresh external sender writes to `/vendor`. Rule 5 is the one rule none of the known
methods can satisfy.

## What does not change

- The `boot` verb in the controller spec (counter, kill switch, never touches the radio) is still worth building
  when `odji_ctl` is written: it protects any future start path the same way, and costs nothing today since it
  never runs unless something calls it.
- Nothing here changes today's PC-based start, which stays exactly as released in v0.3.1 and the one-click package.

## What would change the answer

- A reviewed source showing a stock, unprivileged interaction (no vendor/system write, no external sender) that
  reaches root or service mode on firmware 01.00.1400 — we did not find one, and SELinux enforcing plus the
  `dji_services` domain's own restrictions (no `execute` on `/data/local/tmp`, no `mmap`/`LD_PRELOAD` from `/data`;
  see the AnalG3N
  [`findings/root-and-security/selinux-and-injection.md`](https://codeberg.org/yi5/AnalG3N/src/branch/main/findings/root-and-security/selinux-and-injection.md))
  make one unlikely.
- A decision by the project owner to accept a documented, reviewed `/vendor` write under its own explicit consent
  and removal story. That is a call for the owner, not something to default into here.

## Recommendation

Leave #76 open with this finding. Do not build an install step for a power-on start until one of the two items
above changes. Build `odji_ctl`'s `boot` verb as part of `task/goggles-controller` regardless, since it is safe and
already specified.
