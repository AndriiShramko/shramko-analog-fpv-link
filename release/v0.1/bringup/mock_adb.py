#!/usr/bin/env python3
"""mock_adb.py — a fake `adb` for the host, so the v0.1 bring-up can be recorded and
diffed without goggles (spec docs/tasks/goggles-controller-spec.md §12, step 1).

It logs every argv and every LK console stdin line to the file in $MOCK_ADB_TRACE, and
answers each command from replies recorded in the repository. Nothing is invented:

  * the `s2_usb3_ctl ping` answer is the recorded final line of
    release/v0.1/dry/bringup_plain.txt (tick=6871) or bringup_mutelock.txt (tick=6877),
    picked by $ODJI_MUTELOCK, with the bring-up's prefix stripped;
  * the LK `dw` words come from release/v0.1/dry/words_stock.txt (the recorded mute-lock
    words) plus the two words recorded in s2_ap_bringup.py itself: expected_omc 0000a625
    at omc_slot 0x898 and the l1c band-4 pre-patch check word 0a8009eb at 0x71047084;
  * the die_probe answers carry only the success tokens recorded in
    source/die_probe/die_probe.c ("brload OK", "fb< OKAY"); the bring-up checks exactly
    these tokens, and the full die_probe transcript is device-side, not part of the trace;
  * the `dw` answer format is the recorded `0x<8 hex>: w0 w1 ...` line of words_stock.txt,
    which is also the _DW_LINE contract of s2_ap_bringup.py.

Documented infrastructure placeholders (not device data; they only have to be stable so
the trace is reproducible): the serial and transport_id in `adb devices -l`, the two
/dev/bus/usb devnodes, the sysfs idProduct hit and the link speed.

Usage: the test harness (tests/test_mock_adb.py) redirects the bring-up's `adb` argv[0]
to this script; $MOCK_ADB_TRACE names the trace file, $ODJI_MUTELOCK picks the ping reply.
"""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DRY = os.path.join(HERE, "..", "dry")

# Recorded infrastructure placeholders (see the module docstring).
DEVNODES = {
    ("2ca3", "0040"): "/dev/bus/usb/001/002",  # BootROM, before brload
    ("18d1", "d00d"): "/dev/bus/usb/001/003",  # Sparrow2 LK fastboot, after brload
}
USB_PID_HIT = "/sys/bus/usb/devices/1-1/idProduct"  # grep -l 1020 .../idProduct
LINK_SPEED = "5000"  # cat <devdir>/speed

_PING_PREFIX = "[+++] POST-SDRS_AGENT USB 3.0 PING OK: "


def _trace(line):
    path = os.environ.get("MOCK_ADB_TRACE")
    if not path:
        return
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(line + "\n")


def _trace_argv(argv):
    a = list(argv)
    if "push" in a:  # the local path is machine-dependent; the trace keeps the basename
        i = a.index("push")
        if i + 1 < len(a):
            a[i + 1] = os.path.basename(a[i + 1])
    _trace("adb " + " ".join(a))


def _load_lk_mem():
    """The LK words the mock knows: the recorded mute-lock words plus the two words
    recorded in s2_ap_bringup.py. Everything else reads back as 0."""
    mem = {}
    path = os.path.join(DRY, "words_stock.txt")
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            m = re.match(r"0x([0-9a-fA-F]+):((?:[ \t]+[0-9a-fA-F]{8})+)", line)
            if m:
                base = int(m.group(1), 16)
                for i, w in enumerate(m.group(2).split()):
                    mem[base + 4 * i] = int(w, 16)
    mem[0x898] = 0x0000A625       # PROFILES["e3t_zv902"]["expected_omc"] at omc_slot
    mem[0x71047084] = 0x0A8009EB  # l1c band-4 pre-patch check word ("0a8009eb" in s2_ap_bringup.py)
    return mem


LK_MEM = _load_lk_mem()


def _lk_reply(cmd):
    """Answer one LK console command line; every answer ends with the ']' prompt followed by a
    newline, so the controller's POSIX-sh line reader sees the prompt as a complete line. The real
    LK prompt has no trailing newline (on the device s2_lkcon owns the framing); the mock only has
    to be line-readable for the host dry run, and the trace records the stdin commands, not these
    answers, so the newline does not touch any reference trace."""
    parts = cmd.split()
    if parts and parts[0] == "dw" and len(parts) >= 2:
        addr = int(parts[1], 16)
        n = int(parts[2]) if len(parts) > 2 else 1
        words = " ".join("%08x" % LK_MEM.get(addr + 4 * i, 0) for i in range(n))
        return "0x%08x: %s\n] \n" % (addr, words)
    if parts and parts[0] == "mw" and len(parts) >= 3:
        LK_MEM[int(parts[1], 16)] = int(parts[2], 16)
    return "] \n"  # mb, mc, the empty sync line and anything else: prompt only


def _lk_console():
    """Emulate the LK console bridge: read command lines from stdin, answer on stdout."""
    while True:
        line = sys.stdin.readline()
        if not line:
            break
        cmd = line.strip()
        _trace("lk> " + cmd)
        sys.stdout.write(_lk_reply(cmd))
        sys.stdout.flush()
    return 0


def _die_probe(cmd):
    parts = cmd.split()
    # the bring-up invokes it by full path (/data/local/tmp/die_probe)
    i = next((j for j, p in enumerate(parts)
              if p == "die_probe" or p.endswith("/die_probe")), None)
    if i is None:
        return 0
    sub = parts[i + 2] if i + 2 < len(parts) else ""
    if sub == "brload":
        sys.stdout.write("brload OK\n")
    elif sub == "fbflash":
        part = parts[i + 3] if i + 3 < len(parts) else ""
        sys.stdout.write("fb> flash:%s\nfb< OKAY\n" % part)
    elif sub == "fbdownload":
        sys.stdout.write("fb< OKAY\n")
    else:
        sys.stdout.write("fb< OKAY\n")
    return 0


def _ping():
    ml = (os.environ.get("ODJI_MUTELOCK") or "").strip().lower()
    name = "bringup_mutelock.txt" if ml == "1" else "bringup_plain.txt"
    with open(os.path.join(DRY, name), encoding="utf-8") as fh:
        text = fh.read()
    for line in text.splitlines():
        if line.startswith(_PING_PREFIX):
            sys.stdout.write(line[len(_PING_PREFIX):] + "\n")
            return 0
    line = next((ln for ln in text.splitlines() if ln.strip()), "")
    sys.stdout.write(line.strip() + "\n")
    return 0


def _find_usb_devnode(cmd):
    m = re.search(r'= "([0-9a-fA-F]{4})" \] && \[ "\$p" = "([0-9a-fA-F]{4})" \]', cmd)
    key = (m.group(1).lower(), m.group(2).lower()) if m else ("", "")
    sys.stdout.write(DEVNODES.get(key, "/dev/bus/usb/001/009") + "\n")
    return 0


def _shell(cmd):
    if "ttyS1" in cmd:
        return _lk_console()
    if "idVendor" in cmd:
        return _find_usb_devnode(cmd)
    if cmd.startswith("grep -l"):
        sys.stdout.write(USB_PID_HIT + "\n")
        return 0
    if "/speed" in cmd:
        sys.stdout.write(LINK_SPEED + "\n")
        return 0
    if "die_probe" in cmd:
        return _die_probe(cmd)
    if "s2_usb3_ctl ping" in cmd:
        return _ping()
    # setprop, chmod, the gpio0 pulse and anything else: silent success, like the real adb.
    return 0


def main():
    try:  # keep the answers byte-identical on Windows and POSIX
        sys.stdout.reconfigure(newline="\n")
    except AttributeError:
        pass
    argv = sys.argv[1:]
    _trace_argv(argv)
    if not argv:
        return 0
    if argv[0] == "devices":
        sys.stdout.write("List of devices attached\n")
        sys.stdout.write(
            "MOCK0001\tdevice product:e3t_zv902 model:e3t_zv902 "
            "device:e3t_zv902 transport_id:1\n")
        return 0
    if "shell" in argv:
        i = argv.index("shell")
        cmd = argv[i + 1] if i + 1 < len(argv) else ""
        return _shell(cmd)
    return 0  # push and the rest: the trace is the record, the exit code is success


if __name__ == "__main__":
    sys.exit(main())