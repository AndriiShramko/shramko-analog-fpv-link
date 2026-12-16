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
import time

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

# --- step 4 preflight-gate replies (spec 5.1) -------------------------------------------------
# The gates query the goggles with adb shell; the mock answers from the recorded 01.00.1400 values
# and from the release tables, so the happy path passes every gate. Each answer can be broken by an
# ODJI_* env var, which is how tests/test_odji_ctl_gates.py injects the spec 13.1 failures. The
# defaults are the healthy values read on the maintainer's goggles on 10 December (spec 5.1 4a).
_BUILD_1400 = os.path.join(HERE, "..", "tables", "build_1400.txt")
_FW_1400 = os.path.join(HERE, "..", "fw", "sparrow2_01.00.1400.sha256")
_MANIFEST = os.path.join(HERE, "..", "manifest.sha256")

_DEF_FINGERPRINT = "e3t/e3t_zv902/e3t_zv902:9/PD1A.180720.031/32055:userdebug/test-keys"
_DEF_PROC_VERSION_SHA = "3954e2bf0a784143f7e1a0ea57dfe3783412340953c3550398ab53546c90d47c"
_SEL_VALUE = "0x01000100"          # the 4 bytes at SEL=0x17B6648 on 01.00.1400 (spec 5.1 4c)
_SEL_BYTE = "0x00"                 # the one-byte SELinux write at 0x17B6649 reads back 0x00 (4d)
_DJI_PID = "977"                   # pidof dji_glasses (the dry_reply value)
_COREDUMPS = "5"                   # ls /blackbox/system/coredump/ | wc -l (the dry_reply value)
_DF_DATA = "/dev/block/mmcblk0p22    499656 267464    232192  54% /data"  # df /data (232192 KB free)
_PLANE_OFF = "\t\tblending : pos: 0-0, order: 0, alpha: 0, alg: 0"  # plane 4 released


def _env(name, default):
    """An ODJI_* injection knob; unset means the healthy default."""
    val = os.environ.get(name)
    return default if val is None else val


def _build_table():
    """Read tables/build_1400.txt; returns (fingerprint, proc_version_sha256), '' when absent."""
    fp = sha = ""
    try:
        with open(_BUILD_1400, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line.startswith("fingerprint="):
                    fp = line.split("=", 1)[1]
                elif line.startswith("proc_version_sha256="):
                    sha = line.split("=", 1)[1]
    except OSError:
        pass
    return fp, sha


def _manifest_shas():
    """manifest.sha256 -> {path: sha256}, the installed files the files gate hashes (spec 5.1 6)."""
    shas = {}
    try:
        with open(_MANIFEST, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                parts = line.split()
                if len(parts) >= 3:
                    shas[parts[2]] = parts[0]
    except OSError:
        pass
    return shas


def _fw_lines():
    """fw/sparrow2_01.00.1400.sha256 verbatim; the firmware gate's expected sha256sum output."""
    try:
        with open(_FW_1400, encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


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


def _fast_57000():
    # spec 5.2 step 3 (migration step 5): fast 57000; the recorded reply carries status=0x00000000.
    with open(os.path.join(DRY, "fast_57000.txt"), encoding="utf-8") as fh:
        _out(fh.read().rstrip("\n"))


def _arm_stream():
    # spec 5.2 step 4 (migration step 5): the 15 s phstream health capture. ODJI_ARM picks the
    # recorded reply: "good" (the default) -> arm_good.txt (GOOD), "bad" -> arm_bad.txt (BADARM),
    # "nostart" -> empty output, so the capture never starts and the arm is NOSTART. Per spec 13.1
    # a failure is injected as empty output; nothing is invented.
    mode = _env("ODJI_ARM", "good").strip().lower()
    if mode == "nostart":
        return 0
    name = "arm_bad.txt" if mode == "bad" else "arm_good.txt"
    with open(os.path.join(DRY, name), encoding="utf-8") as fh:
        _out(fh.read().rstrip("\n"))


def _live_sleep(cmd):
    # spec 5.3 (migration step 6): the daemon and the writer are long-running children. The mock
    # stands in for them by sleeping the command's --seconds, capped by ODJI_MOCK_SLEEP so a host
    # test stays fast. The controller kills the child on stop; the cap bounds the sleep even if
    # the kill does not land (MSYS kill of a native python).
    cap = os.environ.get("ODJI_MOCK_SLEEP")
    m = re.search(r'--seconds\s+(\d+)', cmd)
    secs = int(m.group(1)) if m else 0
    if cap is not None:
        try:
            secs = min(secs, int(cap))
        except ValueError:
            pass
    if secs > 0:
        time.sleep(secs)


def _live_daemon(cmd):
    # spec 5.3 (migration step 6): the receiver daemon's live stream. The recorded reply is
    # dry/daemon_live.txt, which ends with its own rc=0 line (spec 13.1: nothing is invented).
    # The 3 s tune probe of the scan+tune step is answered from dry/daemon_tune.txt.
    _live_sleep(cmd)
    name = "daemon_tune.txt" if "--seconds 3;" in cmd else "daemon_live.txt"
    with open(os.path.join(DRY, name), encoding="utf-8") as fh:
        _out(fh.read().rstrip("\n"))


def _live_scan():
    # spec 5.3 scan (migration step 6 scan+tune): the channel scan. The recorded reply is
    # dry/scan.txt, the scan-results.txt the daemon writes (spec 13.1: nothing is invented).
    with open(os.path.join(DRY, "scan.txt"), encoding="utf-8") as fh:
        _out(fh.read().rstrip("\n"))


def _live_writer(cmd):
    # spec 5.3 (migration step 6): the plane writer. The recorded reply is dry/writer.txt; the
    # ODJI_WRITER_RC knob rewrites its final rc= line so a host test can inject a failed writer
    # (spec 13.1: the failure is injected, nothing is invented).
    _live_sleep(cmd)
    with open(os.path.join(DRY, "writer.txt"), encoding="utf-8") as fh:
        text = fh.read().rstrip("\n")
    lines = text.splitlines()
    if lines and re.match(r"^rc=", lines[-1]):
        lines[-1] = "rc=%s" % _env("ODJI_WRITER_RC", "0").strip()
        text = "\n".join(lines)
    _out(text)


def _find_usb_devnode(cmd):
    m = re.search(r'= "([0-9a-fA-F]{4})" \] && \[ "\$p" = "([0-9a-fA-F]{4})" \]', cmd)
    key = (m.group(1).lower(), m.group(2).lower()) if m else ("", "")
    sys.stdout.write(DEVNODES.get(key, "/dev/bus/usb/001/009") + "\n")
    return 0


def _out(text):
    sys.stdout.write(text + "\n")
    return 0


def _gate_device():
    # spec 5.1 step 2: getprop ro.product.device must contain zv902.
    _out(_env("ODJI_DEVICE", "e3t_zv902"))


def _gate_build_fingerprint():
    # spec 5.1 4a: the build fingerprint the build gate compares against tables/build_1400.txt.
    _out(_env("ODJI_BUILD_FP", _DEF_FINGERPRINT))


def _gate_proc_version():
    # spec 5.1 4a: sha256sum /proc/version, in the sha256sum "<sha>  <path>" format.
    sha = _env("ODJI_BUILD_SHA", _DEF_PROC_VERSION_SHA)
    _out("%s  /proc/version" % sha)


def _gate_getenforce():
    # spec 5.1 step 3 (perm_ok) and the 4d poll. ODJI_SELINUX breaks it: "Enforcing" or "" reads as
    # not permissive (fail closed, spec 13.1); the default "Permissive" skips the SELinux step.
    _out(_env("ODJI_SELINUX", "Permissive"))


def _gate_devmem(cmd):
    # spec 5.1 4c/4d: busybox devmem. The read of SEL answers the recorded value; the one-byte write
    # is silent; the read-back of the written byte answers 0x00.
    if "0x17B6648 32" in cmd:
        _out(_env("ODJI_SEL_VALUE", _SEL_VALUE))
    elif "0x17B6649 8 0x00" in cmd:
        pass  # the write itself: silent, like the real busybox devmem
    elif "0x17B6649 8" in cmd:
        _out(_env("ODJI_SEL_BYTE", _SEL_BYTE))


def _gate_firmware():
    # spec 5.1 step 5: sha256sum of the Sparrow2 images; the mock answers with the recorded
    # fw/sparrow2_01.00.1400.sha256. ODJI_FW_OK=0 answers a wrong hash so the gate refuses.
    if _env("ODJI_FW_OK", "1") != "1":
        _out("0" * 64 + "  cp.img")
        return
    _out(_fw_lines().rstrip("\n"))


def _gate_files_sha(cmd):
    # spec 5.1 step 6: sha256sum of one installed file. The mock answers from manifest.sha256;
    # ODJI_FILES_OK=0 answers a wrong hash so the gate refuses.
    parts = cmd.split()
    path = ""
    for i, p in enumerate(parts):
        if p == "sha256sum" and i + 1 < len(parts):
            path = parts[i + 1]
            break
    sha = _manifest_shas().get(path, "0" * 64)
    if _env("ODJI_FILES_OK", "1") != "1":
        sha = "0" * 64
    _out("%s  %s" % (sha, path))


def _gate_files_exec():
    # spec 5.1 step 6: the exec bit. ODJI_EXEC_OK=0 answers nothing so a 644 file is refused.
    if _env("ODJI_EXEC_OK", "1") == "1":
        _out("EXEC_OK")


def _gate_df():
    # spec 5.1 step 7: df /data; ODJI_SPACE_OK=0 answers a nearly-full /data so the gate refuses.
    if _env("ODJI_SPACE_OK", "1") != "1":
        _out("/dev/block/mmcblk0p22    499656 480000     1024  99% /data")
        return
    _out(_DF_DATA)


def _gate_pidof():
    # spec 5.1 step 7: the dji_glasses pid. ODJI_DJI="" (or "missing") answers nothing so the wait
    # runs out and the gate refuses (spec 13.1 "dji_glasses missing").
    pid = _env("ODJI_DJI", _DJI_PID)
    if pid.lower() == "missing":
        pid = ""
    _out(pid)


def _gate_coredump():
    _out(_env("ODJI_COREDUMPS", _COREDUMPS))


def _gate_words():
    # spec 6.2 verdict: the 5 mute-lock words read back after the restore. The default is the
    # recorded STOCK words; ODJI_WORDS=patched answers dry/words_patched.txt so the verdict is
    # NOT FULLY RESTORED (spec 13.1 "Restore not verified").
    name = "words_patched.txt" if _env("ODJI_WORDS", "stock").lower() == "patched" else "words_stock.txt"
    try:
        with open(os.path.join(DRY, name), encoding="utf-8") as fh:
            _out(fh.read().rstrip("\n"))
    except OSError:
        pass


def _gate_plane():
    # spec 6.2 verdict: plane 4 must be back to order 0, alpha 0. ODJI_PLANE=on answers a held plane.
    if _env("ODJI_PLANE", "off").lower() == "on":
        _out("\t\tblending : pos: 0-640, order: 1, alpha: 255, alg: 0")
        return
    _out(_PLANE_OFF)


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
    # --- step 4 preflight gates (spec 5.1); the specific sha256sum targets come first so the
    #     generic installed-file handler below never sees them.
    if "sha256sum /proc/version" in cmd:
        return _gate_proc_version()
    if "modem_firmware/sparrow2" in cmd and "sha256sum" in cmd:
        return _gate_firmware()
    if "sha256sum" in cmd:
        return _gate_files_sha(cmd)
    if "[ -x " in cmd:
        return _gate_files_exec()
    if "die_probe" in cmd:
        return _die_probe(cmd)
    if "s2_usb3_ctl ping" in cmd:
        return _ping()
    # --- migration step 5 (spec 5.2 steps 3-4): fast mode and the arm health capture.
    if "phstream" in cmd:
        return _arm_stream()
    if " fast 57000" in cmd:
        return _fast_57000()
    # --- migration step 6 (spec 5.3): the live supervisor's children. The daemon streams and
    #     the writer draws; both stand in for long-running children (the mock sleeps their
    #     --seconds, capped by ODJI_MOCK_SLEEP). The pkill, the sha256sum and the exec-bit lines
    #     never reach here (they are answered above).
    if "--scan-once" in cmd:
        return _live_scan()
    if "--stream" in cmd:
        return _live_daemon(cmd)
    if "sdr_plane_out --shm" in cmd:
        return _live_writer(cmd)
    if "r32" in cmd:
        return _gate_words()
    if "plane 4 - video" in cmd or "/proc/display/plane" in cmd:
        return _gate_plane()
    if "getprop ro.product.device" in cmd:
        return _gate_device()
    if "getprop ro.build.fingerprint" in cmd:
        return _gate_build_fingerprint()
    if "getenforce" in cmd:
        return _gate_getenforce()
    if "busybox devmem" in cmd:
        return _gate_devmem(cmd)
    if "df /data" in cmd:
        return _gate_df()
    if "pidof dji_glasses" in cmd:
        return _gate_pidof()
    if "coredump" in cmd:
        return _gate_coredump()
    # setprop, chmod, the gpio0 pulse, pkill and anything else: silent success, like the real adb.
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
        if "-l" in argv:
            sys.stdout.write(
                "MOCK0001\tdevice product:e3t_zv902 model:e3t_zv902 "
                "device:e3t_zv902 transport_id:1\n")
        else:
            # analog_common.sh service_mode() counts the connected goggles from the plain
            # `adb devices` output, where each line is just "<serial>\tdevice" (migration step 7).
            sys.stdout.write("MOCK0001\tdevice\n")
        return 0
    if argv[0] == "get-state":
        # service_mode() reads `adb get-state` to decide whether Goggles Link must run first; the
        # mock always answers a connected goggles already in service mode (migration step 7).
        sys.stdout.write("device\n")
        return 0
    if "shell" in argv:
        i = argv.index("shell")
        # Join every argument after "shell": the gates and the restore issue some commands quoted
        # ("getprop ro.product.device" is one argv element) and some bare (pidof dji_glasses is two),
        # exactly like analog_common.sh, whose dry_reply matches the whole command string.
        cmd = " ".join(argv[i + 1:])
        return _shell(cmd)
    return 0  # push and the rest: the trace is the record, the exit code is success


if __name__ == "__main__":
    sys.exit(main())