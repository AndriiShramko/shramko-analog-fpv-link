# -*- coding: utf-8 -*-
"""Host tests for odji_ctl migration step 2 (spec §12): the controller's radio bring-up.

`odji_ctl start` is run under a POSIX shell against the same mock adb the reference traces
were recorded through. The mock's LK console is an `adb shell` loop, so on the host the
controller drives it over the shell bridge: a pair of FIFOs plus an `adb` shim that bridges
them to the mock with a bash coproc (MSYS python will not take a FIFO as stdin). The shim is
written into a scratch folder that goes first on PATH, exactly like the step 0 harness.

The generated trace must be byte-identical to the committed reference in
release/v0.1/bringup/traces/ for both the plain and the mute-lock bring-up. The hook and the
USB3 control are copied into a scratch folder too (ODJI_FILES), so no gitignored build
artifact is ever created inside the repo and the contribution scanner stays clean.

Migration step 4 (spec §12) put the preflight gates (spec §5.1) in front of the bring-up in the
start path, so the start reference now begins with the gate commands and only then carries the
radio bring-up, which stays byte-identical. This test owns those references now (tests/
test_mock_adb.py used to record them from s2_ap_bringup.py, whose trace has no gates); after an
intentional start-path change, regenerate them with:
    ODJI_RECORD_TRACE=1 python -m pytest tests/test_odji_ctl_trace.py -v
"""

import difflib
import os
import shutil
import subprocess
import sys
import tempfile

RECORD = os.environ.get("ODJI_RECORD_TRACE") == "1"

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ODJI_CTL = os.path.join(REPO, "release", "v0.1", "odji_ctl")
BRINGUP = os.path.join(REPO, "release", "v0.1", "bringup")
MOCK = os.path.join(BRINGUP, "mock_adb.py")
TRACES = os.path.join(BRINGUP, "traces")
HOOK_SRC = os.path.join(BRINGUP, "hooks", "s2_ap_hook_g3_r9.bin")
USB3_CTL = os.path.join(BRINGUP, "s2_usb3_ctl")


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
# read a FIFO as stdin. The trap reaps the coproc and the two cat bridges on SIGTERM so the
# whole process tree is gone when the controller is done (a stray child would hang the test).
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


def _run_ctl(mode):
    """Run `odji_ctl start` once against the mock; return (CompletedProcess, generated trace)."""
    tmp = tempfile.mkdtemp(prefix="odji-ctl-trace-")
    adb_dir = os.path.join(tmp, "adbshim")
    files_dir = os.path.join(tmp, "files")
    proc = os.path.join(tmp, "proc")
    root = os.path.join(tmp, "root")
    for d in (adb_dir, files_dir, proc, root):
        os.makedirs(d)
    os.makedirs(os.path.join(proc, "sys", "kernel", "random"))
    with open(os.path.join(proc, "sys", "kernel", "random", "boot_id"), "w") as fh:
        fh.write("ODJI-TRACE-BOOT\n")

    # The scratch files the controller pushes: the r9 hook (pinned by spec §9, so copy_sz is
    # reproducible) and the USB3 control. Both stay outside the repo.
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
        fh.write("# odji mock-adb reference trace: %s bring-up\n"
                 % ("mute-lock" if mode == "mutelock" else "plain"))
        fh.write("# tool: mock_adb.py + s2_ap_bringup.py (ODJI_PRODUCT=e3t_zv902)\n")

    env = dict(os.environ)
    # The shim execs a native Windows python, and MSYS would otherwise rewrite the leading-slash
    # device paths (/data/local/tmp/...) into C:/Program Files/Git/... before the mock sees them.
    # Excluding argument conversion keeps the traced argv byte-identical to the reference.
    env["MSYS2_ARG_CONV_EXCL"] = "*"
    env["MSYS_NO_PATHCONV"] = "1"
    env["ODJI_ADB_DIR"] = _to_msys(adb_dir)
    env["ODJI_CTL"] = _to_msys(ODJI_CTL)
    env["ODJI_ROOT"] = _to_msys(root)
    env["ODJI_PROC"] = _to_msys(proc)
    env["ODJI_FILES"] = _to_msys(files_dir)
    # The mock is a Windows/POSIX python process, so it gets the native path, not the MSYS one.
    env["MOCK_ADB_TRACE"] = trace
    env["ODJI_PRODUCT"] = "e3t_zv902"
    if mode == "mutelock":
        env["ODJI_MUTELOCK"] = "1"
    else:
        env.pop("ODJI_MUTELOCK", None)
    wrapper = 'export PATH="$ODJI_ADB_DIR:$PATH"; exec sh "$ODJI_CTL" "$@"'
    try:
        proc_run = subprocess.run([SHELL[0], "-c", wrapper, "odji_ctl", "start"],
                                  env=env, capture_output=True, text=True, timeout=180)
        with open(trace, encoding="utf-8") as fh:
            generated = fh.read()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return proc_run, generated


def _check_trace(mode, generated):
    ref = os.path.join(TRACES, "bringup_%s.trace" % ("mutelock" if mode == "mutelock" else "plain"))
    if RECORD:
        os.makedirs(TRACES, exist_ok=True)
        with open(ref, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(generated)
        return
    with open(ref, encoding="utf-8") as fh:
        want = fh.read()
    if generated != want:
        diff = "\n".join(difflib.unified_diff(want.splitlines(), generated.splitlines(),
                                              "committed", "generated", lineterm=""))
        raise AssertionError("odji_ctl start trace differs from the committed reference:\n" + diff)


def test_odji_ctl_start_plain_trace_matches_the_reference():
    r, generated = _run_ctl("plain")
    assert r.returncode == 0, "odji_ctl start failed (rc=%s):\n%s%s" % (
        r.returncode, r.stdout[-2000:], r.stderr[-2000:])
    _check_trace("plain", generated)


def test_odji_ctl_start_mutelock_trace_matches_the_reference():
    r, generated = _run_ctl("mutelock")
    assert r.returncode == 0, "odji_ctl start failed (rc=%s):\n%s%s" % (
        r.returncode, r.stdout[-2000:], r.stderr[-2000:])
    _check_trace("mutelock", generated)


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