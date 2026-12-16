# -*- coding: utf-8 -*-
"""Host tests for odji_ctl migration step 5 (spec §12): the arm retries + BADARM (spec §5.2
steps 3-4), driven by the mock adb's ODJI_ARM knob.

`odji_ctl start` is run under a POSIX shell against the same mock adb the reference traces were
recorded through. After the bring-up the start runs fast 57000 and a 15 s phstream health
capture, classified GOOD / BADARM / NOSTART exactly as analog_common.sh arm_check() does, and
the cycle repeats up to 3 bring-ups until the arm is GOOD. ODJI_ARM picks the recorded reply:
"good" -> arm_good.txt (GOOD on the first bring-up, no retry), "bad" -> arm_bad.txt (BADARM, the
"bad arm state", retried up to 3 bring-ups then "ARM STUCK BAD"), "nostart" -> empty output (the
capture never starts, NOSTART). The harness is the step 4 one (tests/test_odji_ctl_gates.py).
"""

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
BOOT_ID = "ODJI-ARM-BOOT"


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


def _run_start(env_extra=None):
    """Run `odji_ctl start` once against the mock with the ODJI_ARM knob set; return
    (proc, trace, ctl_state). The harness is the step 4 one (tests/test_odji_ctl_gates.py):
    a scratch $ROOT with the ctl/ records, the hook and the USB3 control copied out of the repo,
    and the adb shim first on PATH. The ctl/ records are captured before the scratch folder is
    removed, so a test can assert the final state."""
    tmp = tempfile.mkdtemp(prefix="odji-ctl-arm-")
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
        fh.write("# odji mock-adb arm trace: start\n")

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
    env.pop("ODJI_MUTELOCK", None)
    env.pop("ODJI_ARM", None)
    if env_extra:
        env.update(env_extra)

    args = [SHELL[0], "-c",
            'export PATH="$ODJI_ADB_DIR:$PATH"; exec sh "$ODJI_CTL" "$@"',
            "odji_ctl", "start"]
    try:
        proc_run = subprocess.run(args, env=env, capture_output=True, text=True, timeout=180)
        with open(trace, encoding="utf-8") as fh:
            generated = fh.read()
        ctl = os.path.join(root, "ctl")
        ctl_state = {
            "touched": os.path.exists(os.path.join(ctl, "touched")),
            "state": _read(os.path.join(ctl, "state")),
            "verdict": _read(os.path.join(ctl, "verdict")),
        }
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return proc_run, generated, ctl_state


def test_arm_good_is_good_and_needs_no_retry():
    # spec 5.2 step 4: the recorded arm_good.txt capture is GOOD (covered_pct >= 88 and
    # trk_rejects < 100), so the first bring-up is enough and the start ends in DIGITAL_HOOKED.
    proc, trace, ctl = _run_start({"ODJI_ARM": "good"})
    assert proc.returncode == 0, "odji_ctl start failed (rc=%s):\n%s%s" % (
        proc.returncode, proc.stdout[-2000:], proc.stderr[-2000:])
    assert "arm GOOD" in proc.stdout, "the arm GOOD report is missing:\n%s" % proc.stdout[-2000:]
    assert ctl["state"].startswith("DIGITAL_HOOKED"), "state is not DIGITAL_HOOKED: %r" % ctl["state"]
    assert trace.count("phstream") == 1, "a GOOD arm must not retry, phstream ran %d times:\n%s" % (
        trace.count("phstream"), trace)


def test_arm_bad_is_bad_arm_state_and_stuck_bad():
    # spec 5.2 step 4: the recorded arm_bad.txt capture is BADARM (covered_pct < 75), reported
    # as "bad arm state" (never "no transmitter") and retried; after 3 non-GOOD bring-ups the
    # start stops with "ARM STUCK BAD".
    proc, trace, ctl = _run_start({"ODJI_ARM": "bad"})
    assert proc.returncode != 0, "a stuck BAD arm must fail the start, rc=%s:\n%s" % (
        proc.returncode, proc.stdout[-2000:])
    assert "bad arm state" in proc.stdout, "the bad arm state report is missing:\n%s" % proc.stdout[-2000:]
    assert "ARM STUCK BAD" in proc.stdout, "ARM STUCK BAD is missing:\n%s" % proc.stdout[-2000:]
    assert trace.count("phstream") == 3, "a BAD arm must retry up to 3 bring-ups, phstream ran %d times:\n%s" % (
        trace.count("phstream"), trace)


def test_arm_nostart_when_the_capture_never_starts():
    # spec 5.2 step 4 + spec 13.1: empty phstream output injects "no records", so the arm is
    # NOSTART and the start reports the capture never starts.
    proc, trace, ctl = _run_start({"ODJI_ARM": "nostart"})
    assert proc.returncode != 0, "a NOSTART arm must fail the start, rc=%s:\n%s" % (
        proc.returncode, proc.stdout[-2000:])
    assert "NOSTART" in proc.stdout, "the NOSTART report is missing:\n%s" % proc.stdout[-2000:]
    assert trace.count("phstream") == 3, "a NOSTART arm must retry up to 3 bring-ups, phstream ran %d times:\n%s" % (
        trace.count("phstream"), trace)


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