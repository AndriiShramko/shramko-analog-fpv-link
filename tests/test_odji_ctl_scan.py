# -*- coding: utf-8 -*-
"""Host tests for odji_ctl migration step 6 scan+tune (spec §12 step 6, §5.3): the channel scan
and the tune, driven against the mock adb.

`odji_ctl start --caller pc ...` with NO frequency runs the spec 7.1 session, which after the arm
check scans the channels (daemon --scan-once all -> the recorded dry/scan.txt) and tunes to the
strongest candidate (a 3 s daemon --stream probe -> dry/daemon_tune.txt, lines=18802 > 2000), then
the live run starts on the tuned frequency. With no channel above the estimate the session stops
with NO TRANSMITTER and never starts the live run. The ODJI_DBM / ODJI_SCAN_RETRIES seams keep the
no-transmitter path fast. The harness is the step 6 one (tests/test_odji_ctl_live.py)."""

import os
import shutil
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ODJI_CTL = os.path.join(REPO, "release", "v0.1", "odji_ctl")
BRINGUP = os.path.join(REPO, "release", "v0.1", "bringup")
MOCK = os.path.join(BRINGUP, "mock_adb.py")
HOOK_SRC = os.path.join(BRINGUP, "hooks", "s2_ap_hook_g3_r9.bin")
USB3_CTL = os.path.join(BRINGUP, "s2_usb3_ctl")

# The boot_id of the fake proc.
BOOT_ID = "ODJI-SCAN-BOOT"


def _to_msys(path):
    """E:\\foo\\bar -> /e/foo/bar so an MSYS shell understands a Windows path. Identity on POSIX."""
    if os.name != "nt":
        return path
    path = path.replace("\\", "/")
    if len(path) >= 2 and path[1] == ":":
        return "/" + path[0].lower() + path[2:]
    return path


def _find_shell():
    """A POSIX shell to run odji_ctl under. Prefers Git Bash on Windows over the WSL launcher."""
    candidates = []
    if os.name == "nt":
        git = shutil.which("git")
        if git:
            root = os.path.dirname(os.path.dirname(os.path.abspath(git)))
            candidates += [
                os.path.join(root, "bin", "bash.exe"),
                os.path.join(root, "usr", "bin", "bash.exe"),
                os.path.join(root, "bin", "sh.exe"),
            ]
        candidates += [
            r"C:\Program Files\Git\bin\bash.exe",
            r"C:\Program Files (x86)\Git\bin\bash.exe",
        ]
    for name in ("bash", "sh", "dash"):
        found = shutil.which(name)
        if found:
            candidates.append(found)
    for cand in candidates:
        if not cand or not os.path.exists(cand):
            continue
        norm = cand.replace("\\", "/").lower()
        if os.name == "nt" and "/system32/" in norm:
            continue  # the WSL launcher, not a real MSYS shell
        return [cand]
    raise RuntimeError("odji_ctl tests need a POSIX shell (bash/sh/dash); none found")


SHELL = _find_shell()

# The adb shim: for the LK console bridge (any command mentioning ttyS1) it bridges the two
# FIFOs the controller opened to the mock through a bash coproc, because MSYS python will not
# read a FIFO as stdin. Same shim as tests/test_odji_ctl_gates.py.
_ADB_SHIM = """#!/bin/bash
PY="{py}"
MOCK="{mock}"
case "$*" in
  *ttyS1*)
    coproc LKMOCK {{ "$PY" "$MOCK" "$@"; }}
    exec 6>&"${{LKMOCK[1]}}"
    exec 7<&"${{LKMOCK[0]}}"
    cat <&0 >&6 &
    cat <&7 >&1 &
    trap 'exec 6>&- 7>&- 2>/dev/null; kill $(jobs -p) 2>/dev/null; wait 2>/dev/null; exit 0' TERM INT
    wait
    ;;
  *)
    exec "$PY" "$MOCK" "$@"
    ;;
esac
"""


def _read(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


def _setup():
    """The step 6 harness (tests/test_odji_ctl_live.py): a scratch $ROOT with the ctl/ records,
    the hook and the USB3 control, and the adb shim first on PATH. The session runs inline
    (ODJI_FOREGROUND=1) and the mock's children exit fast (ODJI_MOCK_SLEEP)."""
    tmp = tempfile.mkdtemp(prefix="odji-ctl-scan-")
    adb_dir = os.path.join(tmp, "adbshim")
    files_dir = os.path.join(tmp, "files")
    proc = os.path.join(tmp, "proc")
    root = os.path.join(tmp, "root")
    for d in (adb_dir, files_dir, proc, root):
        os.makedirs(d)
    os.makedirs(os.path.join(proc, "sys", "kernel", "random"))
    with open(os.path.join(proc, "sys", "kernel", "random", "boot_id"), "w") as fh:
        fh.write(BOOT_ID + "\n")

    shutil.copy2(HOOK_SRC, os.path.join(files_dir, "s2_ap_hook_g3.bin"))
    shutil.copy2(USB3_CTL, os.path.join(files_dir, "s2_usb3_ctl"))

    shim = os.path.join(adb_dir, "adb")
    with open(shim, "w", newline="\n") as fh:
        fh.write(_ADB_SHIM.format(py=sys.executable.replace("\\", "/"),
                                  mock=MOCK.replace("\\", "/")))
    try:
        os.chmod(shim, 0o755)
    except OSError:
        pass

    trace = os.path.join(tmp, "trace.txt")
    with open(trace, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# odji mock-adb scan trace: start --caller pc\n")

    env = dict(os.environ)
    # The shim execs a native Windows python, and MSYS would otherwise rewrite the leading-slash
    # device paths (/data/local/tmp/...) before the mock sees them.
    env["MSYS2_ARG_CONV_EXCL"] = "*"
    env["MSYS_NO_PATHCONV"] = "1"
    env["ODJI_ADB_DIR"] = _to_msys(adb_dir)
    env["ODJI_CTL"] = _to_msys(ODJI_CTL)
    env["ODJI_ROOT"] = _to_msys(root)
    env["ODJI_PROC"] = _to_msys(proc)
    env["ODJI_FILES"] = _to_msys(files_dir)
    env["MOCK_ADB_TRACE"] = trace
    env["ODJI_PRODUCT"] = "e3t_zv902"
    env["ODJI_FOREGROUND"] = "1"
    env["ODJI_MOCK"] = "1"
    env["ODJI_MOCK_SLEEP"] = "2"
    env.pop("ODJI_MUTELOCK", None)
    env.pop("ODJI_ARM", None)
    env.pop("ODJI_DBM", None)
    env.pop("ODJI_SCAN_RETRIES", None)
    return tmp, root, trace, env


def _run(start_args, env_extra=None, timeout=300):
    """Run `odji_ctl start <start_args>` to completion (the session ends by itself) and return
    (proc, trace, ctl_state); the scratch folder is removed before returning."""
    tmp, root, trace, env = _setup()
    if env_extra:
        env.update(env_extra)
    args = [SHELL[0], "-c",
            'export PATH="$ODJI_ADB_DIR:$PATH"; exec sh "$ODJI_CTL" "$@"',
            "odji_ctl"] + start_args
    try:
        proc = subprocess.run(args, env=env, capture_output=True, text=True, timeout=timeout)
        ctl = os.path.join(root, "ctl")
        ctl_state = {
            "state": _read(os.path.join(ctl, "state")),
            "verdict": _read(os.path.join(ctl, "verdict")),
        }
        return proc, _read(trace), ctl_state
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_scan_tunes_to_the_strongest_and_lives_on_it():
    # spec 5.3 scan+tune (§12 step 6): with no frequency the session scans the recorded
    # dry/scan.txt, tunes to the strongest candidate (R 1, 5658 MHz, lines=18802 > 2000) and the
    # live piece runs on the tuned frequency before the restore verifies.
    proc, trace, ctl = _run(["start", "--caller", "pc", "--on-fail", "digital", "--pieces", "1"])
    assert proc.returncode == 0, "the session failed (rc=%s):\n%s%s" % (
        proc.returncode, proc.stdout[-2000:], proc.stderr[-2000:])
    assert "scan:" in proc.stdout, "the scan report is missing:\n%s" % proc.stdout[-2000:]
    assert "tune R1 5658 MHz: 18802 video lines in 3 s" in proc.stdout, \
        "the tune to the strongest candidate is missing:\n%s" % proc.stdout[-2000:]
    assert "tuned to 5658 MHz (channel R1)" in proc.stdout, \
        "the tuned frequency is missing:\n%s" % proc.stdout[-2000:]
    assert "live: piece 1 on 5658 MHz" in proc.stdout, \
        "the live piece never ran on the tuned frequency:\n%s" % proc.stdout[-2000:]
    assert "1 pieces done" in proc.stdout, "the pieces budget is missing:\n%s" % proc.stdout[-2000:]
    assert "--scan-once" in trace, "the scan never ran:\n%s" % trace[-2000:]
    assert "freq=5658 --seconds 3;" in trace, \
        "the tune probe never ran on the strongest candidate:\n%s" % trace[-2000:]
    assert ctl["state"].startswith("DIGITAL_HOOKED"), "state is not DIGITAL_HOOKED: %r" % ctl["state"]
    assert "RESTORED" in ctl["verdict"], "the restore verdict is not RESTORED: %r" % ctl["verdict"]


def test_no_transmitter_stops_cleanly_without_a_live_run():
    # spec 5.3 scan: with no channel above the estimate (ODJI_DBM=-20 is above every recorded
    # channel) the session stops with NO TRANSMITTER and never starts the live run; the radio was
    # touched by the bring-up, so the restore verifies. ODJI_SCAN_RETRIES=1 keeps it fast.
    proc, trace, ctl = _run(["start", "--caller", "pc", "--on-fail", "digital", "--pieces", "1"],
                            env_extra={"ODJI_DBM": "-20", "ODJI_SCAN_RETRIES": "1"})
    assert proc.returncode != 0, "a NO TRANSMITTER scan must fail the start, rc=%s:\n%s" % (
        proc.returncode, proc.stdout[-2000:])
    assert "NO TRANSMITTER" in proc.stdout, \
        "the NO TRANSMITTER report is missing:\n%s" % proc.stdout[-2000:]
    assert "live: piece" not in proc.stdout, \
        "the live run must not start without a transmitter:\n%s" % proc.stdout[-2000:]
    assert "--scan-once" in trace, "the scan never ran:\n%s" % trace[-2000:]
    assert "--stream" not in trace, \
        "the live run must not start without a transmitter:\n%s" % trace[-2000:]
    assert ctl["state"].startswith("DIGITAL_HOOKED"), "state is not DIGITAL_HOOKED: %r" % ctl["state"]


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted((k, v) for k, v in globals().items()
                           if k.startswith("test_") and callable(v)):
        try:
            fn()
            print("PASS", name)
        except AssertionError as exc:
            fails += 1
            print("FAIL", name, "->", exc)
        except Exception as exc:  # noqa: BLE001
            fails += 1
            print("ERROR", name, "->", repr(exc))
    print("\n%d test(s), %d failure(s)" % (len([1 for k in globals() if k.startswith("test_")]), fails))
    sys.exit(1 if fails else 0)