#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
integra_bringup.py: issue #74, heavy level. A --dry-first bring-up scaffold for DJI Goggles Integra.

It ports the Goggles 3 bring-up arc - the sequence release/v0.4/analog_v04.sh runs - into a form that can be
tested with --dry before it touches anything, the way issue #74's level table asks of the heavy level:
"Port the Goggles 3 bring-up to a form you can test with --dry before it touches anything."

The Integra's radio chip and service-mode path are NOT known yet (docs/recon/integra-recon.md), so the
radio-specific steps are clearly-marked discoverable placeholders, not guesses. The read-only steps are
real. The tool is model-gated to ZV901 (the verified Integra code) with the same identity gate as
integra_recon.py, so it can never be pointed at the wrong unit.

DRY FIRST, BY DESIGN:
  * With no flag, or with --dry-run, it prints the whole bring-up plan and validates every read-only
    command against the on-device guard, and runs NOTHING - not on the PC, not on the goggles.
  * Only --force touches the device, and even then it runs only the read-only discovery steps and stops
    at the first placeholder, telling the operator which steps a bench run must discover.
  * The read-only steps use only the fixed read-only verbs in ON_DEVICE_ALLOWED (getprop / cat / ls /
    sha256sum); on_device_guard() refuses anything else and refuses shell metacharacters, so there is no
    code path that writes to the device, reboots it, or chains a command.

The bring-up arc (what the G3 does, and what the Integra scaffold marks):
  1. model_gate      read-only   getprop ro.product.device must carry zv901 (the G3 gates on zv902).
  2. firmware        read-only   getprop ro.build.display.id (the G3 gates on 01.00.1400).
  3. service_mode    PLACEHOLDER the G3 enters service mode through Shramko Goggles Link's in-memory DUML
                        root plus a SELinux step. No Integra service-mode path is known yet.
  4. radio_inventory read-only   ls the modem-firmware directory (the G3 reads /vendor/modem_firmware/
                        sparrow2). The Integra's radio chip is unknown, so this probes and reports.
  5. radio_reload    PLACEHOLDER the G3 reloads the radio with its stock images (analog_view load). The
                        Integra's radio image path is unknown until radio_inventory runs on a real unit.
  6. radio_hook      PLACEHOLDER the G3 loads radio_hook.bin into the radio's RAM (Sparrow2). The Integra
                        needs its own hook once its radio is known.
  7. sample_read     PLACEHOLDER the G3 reads raw I/Q samples, searches the bands and shows the picture
                        (analog_view). The Integra's receive path is unknown.
  8. restore         PLACEHOLDER the G3 puts DJI's radio firmware and panel back (analog_view stock, panel
                        check, stock UI) and removes its files. The Integra's restore depends on the steps
                        above, so it is marked too.

Usage:
  python -X utf8 -I tools/recon/integra_bringup.py --dry-run
  python -X utf8 -I tools/recon/integra_bringup.py                 # same: the safe default touches nothing
  python -X utf8 -I tools/recon/integra_bringup.py --force --serial <ADB_SERIAL>   # read-only discovery only
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys

TOOL_VERSION = "0.1.0"
ISSUE = "https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/74"

# The verified Integra model code (Shramko Goggles Link orchestrator/feedback.py IDENTITY_MODELS; its author
# ran the bridge live on a real Integra). See docs/recon/integra-recon.md. The G3 bring-up gates on zv902.
INTEGRA_CODE = "zv901"
# Model codes that are NOT an Integra (the same identity gate integra_recon.py uses).
NON_INTEGRA_CODES = {"zv900": "DJI Goggles 2", "zv902": "DJI Goggles 3", "zv300": "DJI Goggles N3"}

# The read-only verbs a bring-up step may use, and the shell characters a step command may not contain.
# Identical to integra_recon.py so the two tools never disagree about what is read-only.
ON_DEVICE_ALLOWED = {"getprop", "cat", "ls", "sha256sum"}
SHELL_METACHARS = set(";|&<>`$\\\n")

# The bring-up arc. Each step: name, what the Goggles 3 bring-up does here, the Integra state, whether the
# step is a real read-only probe ("readonly") or a discoverable placeholder ("placeholder"), and - for a
# readonly step - the exact read-only command it runs. A placeholder has cmd=None and a "discover" note.
BRINGUP_STEPS = [
    {
        "name": "model_gate",
        "kind": "readonly",
        "cmd": "getprop ro.product.device",
        "g3": "the G3 bring-up refuses any adb device that is not e3t_zv902 (analog_v04.sh stop_mode).",
        "integra": "refuse unless the device reports zv901, the verified Integra code; a stock Integra shows "
                   "on USB as the generic e3t-<serial>, so read the model from the goggles' menu too.",
    },
    {
        "name": "firmware",
        "kind": "readonly",
        "cmd": "getprop ro.build.display.id",
        "g3": "the G3 bring-up gates on firmware 01.00.1400 (fw_gate).",
        "integra": "record the exact firmware; the Integra build list is in docs/recon/integra-recon.md.",
    },
    {
        "name": "service_mode",
        "kind": "placeholder",
        "g3": "enter service mode through Shramko Goggles Link's in-memory DUML root, then a SELinux step.",
        "integra": "no public Integra service-mode / adb path is known yet (docs/recon/integra-recon.md). "
                   "DISCOVER ON BENCH: does the Integra offer a service mode, and how is it entered?",
    },
    {
        "name": "radio_inventory",
        "kind": "readonly",
        "cmd": "ls -la /vendor/modem_firmware",
        "g3": "the G3 reads its radio image set from /vendor/modem_firmware/sparrow2 (radio_set).",
        "integra": "the Integra's radio chip is unknown, so list the modem-firmware directory and report what "
                   "is there; a deeper inventory (hashes) is integra_recon.py Part B.",
    },
    {
        "name": "radio_reload",
        "kind": "placeholder",
        "g3": "reload the radio with its stock images (analog_view load, the load.c STAGE[] set).",
        "integra": "DISCOVER ON BENCH: once radio_inventory names the Integra's radio image path, the reload "
                   "step targets it. Until then this is a marked placeholder, not a guess.",
    },
    {
        "name": "radio_hook",
        "kind": "placeholder",
        "g3": "load radio_hook.bin into the radio's RAM so it reports raw samples (Sparrow2 hook).",
        "integra": "DISCOVER ON BENCH: the Integra needs its own radio hook once its radio chip is known.",
    },
    {
        "name": "sample_read",
        "kind": "placeholder",
        "g3": "read raw I/Q samples, search the bands and show the picture (analog_view scan / live).",
        "integra": "DISCOVER ON BENCH: the Integra's receive path (which radio, which bands) is unknown.",
    },
    {
        "name": "restore",
        "kind": "placeholder",
        "g3": "put DJI's radio firmware and panel back (analog_view stock, panel check, stock UI) and remove "
              "the run folder; a power cycle always returns to stock.",
        "integra": "the Integra's restore depends on the radio steps above, so it is marked too. Whatever it "
                   "ends up doing must be undone by a power cycle (issue #74 hard rule).",
    },
]

# The read-only steps --force is allowed to run, in order. The first placeholder after them is where it stops.
READONLY_STEPS = [s["name"] for s in BRINGUP_STEPS if s["kind"] == "readonly"]
PLACEHOLDER_STEPS = [s["name"] for s in BRINGUP_STEPS if s["kind"] == "placeholder"]


# --------------------------------------------------------------------------------------------- guards
def on_device_guard(cmd: str) -> None:
    """A bring-up step command: one read-only verb, no shell metacharacters (no redirect, pipe, chaining).
    Identical in behaviour to integra_recon.py's guard so the two tools never disagree."""
    if any(c in SHELL_METACHARS for c in cmd):
        raise SystemExit(f"refusing bring-up command with shell metacharacters: {cmd!r}")
    if cmd.split()[0] not in ON_DEVICE_ALLOWED:
        raise SystemExit(f"refusing non-read-only bring-up command: {cmd!r}")


def validate_plan() -> None:
    """Every readonly step's command must pass the guard; a placeholder must not carry a command."""
    for step in BRINGUP_STEPS:
        if step["kind"] == "readonly":
            on_device_guard(step["cmd"])
        else:
            assert step["kind"] == "placeholder" and step.get("cmd") is None, \
                f"step {step['name']!r} is neither a readonly step with a command nor a bare placeholder"


def identify(device_string: str) -> dict:
    """The same identity gate integra_recon.py uses: never 'integra' from a shared platform name alone;
    refuses what names another model or BootROM mode. device_string is the model text read off the device."""
    blob = (device_string or "").lower()
    if "bootrom" in blob or "0040" in blob:
        return {"verdict": "bootrom-mode", "evidence": "BootROM / recovery mode",
                "notes": ["Do not use the unit in this mode. Switch it off and on by hand; this tool does not."]}
    for code, name in NON_INTEGRA_CODES.items():
        if code in blob:
            return {"verdict": "not-integra", "model_hint": name, "evidence": f"'{code}' in the device string"}
    if INTEGRA_CODE in blob:
        return {"verdict": "integra", "evidence": f"verified code '{INTEGRA_CODE}' in the device string"}
    return {"verdict": "unverified",
            "notes": ["the device string does not carry zv901; read the model from the goggles' menu and "
                      "confirm it is a DJI Goggles Integra before --force"]}


# --------------------------------------------------------------------------------------------- plan print
def print_plan() -> None:
    print(f"integra_bringup.py {TOOL_VERSION} - the Goggles 3 bring-up arc, adapted to the Integra (#74, heavy).")
    print(f"model gate: {INTEGRA_CODE} (DJI Goggles Integra). DRY FIRST: nothing is run without --force.")
    print()
    for i, step in enumerate(BRINGUP_STEPS, 1):
        mark = "read-only " if step["kind"] == "readonly" else "PLACEHOLDER"
        print(f"  {i}. [{mark}] {step['name']}")
        print(f"       G3 does:      {step['g3']}")
        print(f"       Integra:      {step['integra']}")
        if step["kind"] == "readonly":
            print(f"       runs:         $ {step['cmd']}")
        print()
    print(f"read-only steps --force may run: {', '.join(READONLY_STEPS)}")
    print(f"placeholders a bench run must discover: {', '.join(PLACEHOLDER_STEPS)}")
    print()
    print("The radio chip and service-mode path of the Integra are unknown (docs/recon/integra-recon.md),")
    print("so the radio steps are marked placeholders, not guesses. Run --force on a real Integra to confirm")
    print("the unit and probe its radio path; the placeholders are filled once that is known.")


# --------------------------------------------------------------------------------------------- --force run
def _adb_shell(serial: str, cmd: str, adb: str = "adb", timeout: int = 30) -> str:
    """Run one read-only on-device command. The command has already passed on_device_guard()."""
    on_device_guard(cmd)
    res = subprocess.run([adb, "-s", serial, "shell", cmd], capture_output=True, text=True, timeout=timeout)
    return (res.stdout or "") + (res.stderr or "")


def run_readonly(serial: str, adb: str = "adb") -> int:
    """--force: run the read-only discovery steps, then stop at the first placeholder. Returns an exit code.
    It never runs a placeholder step, so it never writes to the device or reboots it."""
    validate_plan()
    if not shutil.which(adb):
        print(f"refusing: adb not found (set --adb or install platform-tools)")
        return 3
    model_out = _adb_shell(serial, "getprop ro.product.device", adb).strip()
    ident = identify(model_out)
    print(f"model_gate: device reports {model_out!r} -> {ident['verdict']}")
    if ident["verdict"] == "bootrom-mode":
        print("refusing: BootROM / recovery mode. Switch the goggles off and on by hand.")
        return 2
    if ident["verdict"] == "not-integra":
        print(f"refusing: this is a {ident.get('model_hint', 'different model')} ({ident['evidence']}), "
              f"not a DJI Goggles Integra ({INTEGRA_CODE}).")
        return 2
    if ident["verdict"] == "unverified":
        print("refusing: the device string does not carry zv901. Confirm from the goggles' menu that this is "
              "a DJI Goggles Integra, then re-run --force.")
        return 2
    for name in READONLY_STEPS[1:]:                       # model_gate already ran above
        step = next(s for s in BRINGUP_STEPS if s["name"] == name)
        out = _adb_shell(serial, step["cmd"], adb).strip()
        print(f"{name}: $ {step['cmd']}\n" + "\n".join("    " + ln for ln in out.splitlines() if ln.strip()))
    print()
    print("read-only discovery done. The tool stops here - it ran no placeholder step and wrote nothing.")
    print("A bench run on this Integra must discover, then fill in:")
    for name in PLACEHOLDER_STEPS:
        print(f"  - {name}")
    print("Then the same --dry harness tests the real sequence before it touches the goggles again.")
    return 0


# --------------------------------------------------------------------------------------------- main
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="DJI Goggles Integra bring-up scaffold (issue #74, heavy): dry-first, model-gated to zv901.")
    ap.add_argument("--dry-run", action="store_true",
                    help="print and validate the bring-up plan; run nothing (this is also the default).")
    ap.add_argument("--force", action="store_true",
                    help="run the read-only discovery steps on the real Integra, then stop at the first "
                         "placeholder. Without this flag the tool never touches the device.")
    ap.add_argument("--serial", help="the adb serial of the Integra (required with --force).")
    ap.add_argument("--adb", default="adb", help="path to adb, used only with --force.")
    args = ap.parse_args(argv)

    validate_plan()
    if args.force:
        if not args.serial:
            print("refusing: --force needs --serial <ADB_SERIAL> (the tool will not pick a device for you).")
            return 64
        return run_readonly(args.serial, args.adb)
    # No flag, or --dry-run: the safe default. Print and validate the plan; run nothing.
    print_plan()
    print("--dry-run: plan validated as read-only; nothing was read or run." if args.dry_run
          else "(safe default: nothing was read or run; pass --force --serial <ADB_SERIAL> for read-only discovery)")
    return 0


if __name__ == "__main__":
    sys.exit(main())