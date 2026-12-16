# -*- coding: utf-8 -*-
"""Host test for the odji_ctl migration step 7 follow-up: the thin manual stop (analog_stop.sh).

analog_stop.sh is now a thin PC script, the stop-side mirror of step 7's analog_start.sh: the host sha
gate and the adb check, service_mode stop, a cheap push that guarantees the controller is on the
goggles, then `odji_ctl stop` -- the takeover of a live session, the "nothing was touched this power-on"
no-op or the full restore (plain bring-up, restore x3, fast 0, the mute-lock words, plane 4 off) all run
inside odji_ctl. The PC waits for the terminal state and pulls session.log, state and verdict for the
report. The bash restore copy left the stop path; analog_common.sh keeps restore_all for the manual path.

The ODJI_CTL_HOST seam runs the very same odji_ctl on the host (the records land in ODJI_ROOT/ctl), so
this test drives the whole manual-stop flow against the mock adb: one run on untouched goggles must end
in the DIGITAL_STOCK no-op, and one run with the touched record seeded for this boot must drive the full
restore to the RESTORED verdict and pull the records into the output folder. The harness is the step 7
one (tests/test_pc_flow.py) plus the step 3 stop setup (tests/test_odji_ctl_stop_trace.py)."""

import os
import shutil
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ODJI_CTL = os.path.join(REPO, "release", "v0.1", "odji_ctl")
ANALOG_STOP = os.path.join(REPO, "release", "v0.1", "analog_stop.sh")
BRINGUP = os.path.join(REPO, "release", "v0.1", "bringup")
MOCK = os.path.join(BRINGUP, "mock_adb.py")
HOOK_SRC = os.path.join(BRINGUP, "hooks", "s2_ap_hook_g3_r9.bin")
USB3_CTL = os.path.join(BRINGUP, "s2_usb3_ctl")

# The boot_id of the fake proc; the touched record the seeded test writes must carry it, or the
# stop verb takes its no-op path and records no radio commands.
BOOT_ID = "ODJI-PCSTOP-BOOT"


def _to_msys(path):
    """E:\\foo\\bar -> /e/foo/bar so an MSYS shell understands a Windows path. Identity on POSIX."""
    if os.name != "nt":
        return path
    path = path.replace("\\", "/")
    if len(path) >= 2 and path[1] == ":":
        return "/" + path[0].lower() + path[2:]
    return path


def _find_shell():
    """A POSIX shell to run analog_stop.sh under. Prefers Git Bash on Windows over the WSL launcher."""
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
    raise RuntimeError("the PC stop flow test needs a POSIX shell (bash/sh/dash); none found")


SHELL = _find_shell()

# The adb shim: for the LK console bridge (any command mentioning ttyS1) it bridges the two FIFOs the
# controller opened to the mock through a bash coproc, because MSYS python will not read a FIFO as
# stdin. Same shim as tests/test_pc_flow.py.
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
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def _setup(seed_touched):
    """The step 7 harness pointed at the manual stop: ODJI_CTL_HOST runs the controller on the host,
    ANALOG_OUT is the output folder and the adb shim is first on PATH. seed_touched writes the touched
    record for this boot, so the stop verb takes its restore path (spec 6.2 step 2)."""
    tmp = tempfile.mkdtemp(prefix="odji-pc-stop-flow-")
    adb_dir = os.path.join(tmp, "adbshim")
    files_dir = os.path.join(tmp, "files")
    proc = os.path.join(tmp, "proc")
    root = os.path.join(tmp, "root")
    out = os.path.join(tmp, "out")
    for d in (adb_dir, files_dir, proc, root):
        os.makedirs(d)
    os.makedirs(out)
    os.makedirs(os.path.join(proc, "sys", "kernel", "random"))
    with open(os.path.join(proc, "sys", "kernel", "random", "boot_id"), "w") as fh:
        fh.write(BOOT_ID + "\n")
    if seed_touched:
        os.makedirs(os.path.join(root, "ctl"))
        with open(os.path.join(root, "ctl", "touched"), "w", newline="\n") as fh:
            fh.write("%s 1 0\n" % BOOT_ID)

    # The scratch files the bring-up pushes: the r9 hook (pinned by spec, so copy_sz is reproducible)
    # and the USB3 control. Both stay outside the repo.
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
        fh.write("# odji mock-adb PC flow trace: analog_stop.sh -> odji_ctl stop\n")

    env = dict(os.environ)
    # The shim execs a native Windows python, and MSYS would otherwise rewrite the leading-slash
    # device paths (/data/local/tmp/...) before the mock sees them.
    env["MSYS2_ARG_CONV_EXCL"] = "*"
    env["MSYS_NO_PATHCONV"] = "1"
    env["ODJI_ADB_DIR"] = _to_msys(adb_dir)
    env["ODJI_CTL_HOST"] = _to_msys(ODJI_CTL)
    env["ODJI_ROOT"] = _to_msys(root)
    env["ODJI_PROC"] = _to_msys(proc)
    env["ODJI_FILES"] = _to_msys(files_dir)
    env["ANALOG_OUT"] = _to_msys(out)
    env["MOCK_ADB_TRACE"] = trace
    env["ODJI_PRODUCT"] = "e3t_zv902"
    env["ODJI_MOCK"] = "1"
    env.pop("ODJI_MUTELOCK", None)  # the stop restore is always a plain bring-up
    env.pop("ODJI_ARM", None)
    env.pop("ODJI_WRITER_RC", None)
    env.pop("ODJI_FOREGROUND", None)
    return tmp, root, out, trace, env


def _run_stop(seed_touched, timeout=420):
    """Run analog_stop.sh once against the mock; return (CompletedProcess, records)."""
    tmp, root, out, trace, env = _setup(seed_touched)
    cmd = [SHELL[0], "-c",
           'export PATH="$ODJI_ADB_DIR:$PATH"; exec bash "$0" "$@"',
           _to_msys(ANALOG_STOP)]
    try:
        proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=timeout)
        ctl = os.path.join(root, "ctl")
        return proc, {
            "state": _read(os.path.join(ctl, "state")),
            "verdict": _read(os.path.join(ctl, "verdict")),
            "out_verdict": _read(os.path.join(out, "verdict")),
            "out_state": _read(os.path.join(out, "state")),
        }
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_pc_stop_flow_is_a_noop_on_untouched_goggles():
    # The touched-in-this-boot rule (spec 6.2 step 2) through the thin PC flow: a fresh ODJI_ROOT has
    # no touched record, so odji_ctl stop takes its no-op path and the script ends in DIGITAL_STOCK
    # without writing a state record and without any radio action.
    proc, ctl = _run_stop(seed_touched=False)
    assert proc.returncode == 0, "analog_stop.sh failed (rc=%s):\n%s%s" % (
        proc.returncode, proc.stdout[-3000:], proc.stderr[-2000:])
    out = proc.stdout
    assert "nothing was touched" in out, \
        "the stop verb did not take its no-op path:\n%s" % out[-3000:]
    assert "final state: DIGITAL_STOCK" in out, \
        "the thin stop flow did not end in DIGITAL_STOCK:\n%s" % out[-3000:]
    assert ctl["state"] == "", "the no-op must not write a state record: %r" % ctl["state"]


def test_pc_stop_flow_restores_a_touched_radio():
    # The touched record seeded for this boot: odji_ctl stop drives the full restore against the mock
    # (plain bring-up, restore x3, fast 0, the words, plane 4 off), ends in the RESTORED verdict and
    # DIGITAL_HOOKED, and the thin PC flow pulls the records into the output folder for the report.
    proc, ctl = _run_stop(seed_touched=True)
    assert proc.returncode == 0, "analog_stop.sh failed (rc=%s):\n%s%s" % (
        proc.returncode, proc.stdout[-3000:], proc.stderr[-2000:])
    out = proc.stdout
    assert ctl["state"].startswith("DIGITAL_HOOKED"), \
        "the final state is not DIGITAL_HOOKED: %r" % ctl["state"]
    assert "RESTORED" in ctl["verdict"], "the restore verdict is not RESTORED: %r" % ctl["verdict"]
    assert "final state: DIGITAL_HOOKED" in out, \
        "the thin stop flow did not report the terminal state:\n%s" % out[-3000:]
    assert "RESTORED" in ctl["out_verdict"], \
        "the verdict was not pulled into the output folder: %r" % ctl["out_verdict"]
    assert ctl["out_state"].startswith("DIGITAL_HOOKED"), \
        "the state was not pulled into the output folder: %r" % ctl["out_state"]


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