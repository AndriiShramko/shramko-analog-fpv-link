# -*- coding: utf-8 -*-
"""Host test for odji_ctl migration step 7 (spec §8.1, §12): the thin PC flow.

analog_start.sh is now a thin PC script: Goggles Link service mode + the host sha gate + the push/verify of
the release + the boot_id/--sel-verified read, then it hands the run to the controller on the goggles
(`odji_ctl start --caller pc --on-fail digital`), beats the dead-man heartbeat every 2 s (`odji_ctl alive`)
while it tails session.log and reads the state until it is terminal, and on the exit trap calls
`odji_ctl stop`, reads until DIGITAL_* / NEEDS_POWER_CYCLE and pulls session.log/state/verdict. The bring-up,
the scan, the tune, the live supervisor, the restore and the watchdog all run on the goggles inside odji_ctl.

The ODJI_CTL_HOST seam runs the very same odji_ctl on the host (the records land in ODJI_ROOT/ctl), so this
test drives the whole PC flow against the mock adb: the session is launched detached exactly as on the real
goggles (setsid/nohup), the PC beat and the state polling run for real, and the pieces shape ends the run by
itself so the test sees the full start -> heartbeat -> terminal -> pull path in seconds. The harness is the
step 6 one (tests/test_odji_ctl_live.py)."""

import os
import shutil
import subprocess
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ODJI_CTL = os.path.join(REPO, "release", "v0.1", "odji_ctl")
ANALOG_START = os.path.join(REPO, "release", "v0.1", "analog_start.sh")
BRINGUP = os.path.join(REPO, "release", "v0.1", "bringup")
MOCK = os.path.join(BRINGUP, "mock_adb.py")
HOOK_SRC = os.path.join(BRINGUP, "hooks", "s2_ap_hook_g3_r9.bin")
USB3_CTL = os.path.join(BRINGUP, "s2_usb3_ctl")

# The boot_id of the fake proc.
BOOT_ID = "ODJI-PCFLOW-BOOT"


def _to_msys(path):
    """E:\\foo\\bar -> /e/foo/bar so an MSYS shell understands a Windows path. Identity on POSIX."""
    if os.name != "nt":
        return path
    path = path.replace("\\", "/")
    if len(path) >= 2 and path[1] == ":":
        return "/" + path[0].lower() + path[2:]
    return path


def _find_shell():
    """A POSIX shell to run analog_start.sh under. Prefers Git Bash on Windows over the WSL launcher."""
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
    raise RuntimeError("the PC flow test needs a POSIX shell (bash/sh/dash); none found")


SHELL = _find_shell()

# The adb shim: for the LK console bridge (any command mentioning ttyS1) it bridges the two FIFOs the
# controller opened to the mock through a bash coproc, because MSYS python will not read a FIFO as stdin.
# Same shim as tests/test_odji_ctl_live.py.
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
    trap 'exec 6>&- 7<&- 2>/dev/null; kill $(jobs -p) 2>/dev/null; wait 2>/dev/null; exit 0' TERM INT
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


def _setup():
    """The step 6 harness (tests/test_odji_ctl_live.py) plus the step 7 seams: ODJI_CTL_HOST runs the
    controller on the host through the very same script analog_start.sh would run on the goggles, and the
    PC-side env (ANALOG_OUT, the adb shim first on PATH) so analog_start.sh's own adb calls hit the mock too."""
    tmp = tempfile.mkdtemp(prefix="odji-pc-flow-")
    adb_dir = os.path.join(tmp, "adbshim")
    files_dir = os.path.join(tmp, "files")
    proc = os.path.join(tmp, "proc")
    root = os.path.join(tmp, "root")
    out = os.path.join(tmp, "out")
    for d in (adb_dir, files_dir, proc, root, out):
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
        fh.write("# odji mock-adb PC flow trace: analog_start.sh -> odji_ctl start --caller pc\n")

    env = dict(os.environ)
    # The shim execs a native Windows python, and MSYS would otherwise rewrite the leading-slash device
    # paths (/data/local/tmp/...) before the mock sees them.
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
    env["ODJI_MOCK_SLEEP"] = "2"
    env["ODJI_CHUNK"] = "3"
    env["ODJI_START_GRACE"] = "0"
    env["ODJI_ALIVE_STALE"] = "5"
    env["ODJI_WD_INTERVAL"] = "1"
    env.pop("ODJI_MUTELOCK", None)
    env.pop("ODJI_ARM", None)
    env.pop("ODJI_WRITER_RC", None)
    env.pop("ODJI_FOREGROUND", None)  # the PC flow launches the session detached, as on the goggles
    return tmp, root, out, trace, env


def _state(root):
    line = _read(os.path.join(root, "ctl", "state"))
    return line.split()[0] if line.split() else ""


def _wait(predicate, timeout):
    """Poll predicate() until it is truthy or the timeout passes; returns the last value."""
    deadline = time.time() + timeout
    val = predicate()
    while not val and time.time() < deadline:
        time.sleep(0.5)
        val = predicate()
    return val


def _run(start_args, env_extra=None, timeout=420):
    """Run analog_start.sh <start_args> to completion and return (proc, trace, ctl); the scratch folder is
    removed before returning."""
    tmp, root, out, trace, env = _setup()
    if env_extra:
        env.update(env_extra)
    cmd = [SHELL[0], "-c",
           'export PATH="$ODJI_ADB_DIR:$PATH"; exec bash "$0" "$@"',
           _to_msys(ANALOG_START)] + start_args
    try:
        proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=timeout)
        # The session is detached; give its cleanup (watchdog kill, lock release) a moment to land.
        _wait(lambda: not os.path.exists(os.path.join(root, "ctl", "lock")), 30)
        ctl = os.path.join(root, "ctl")
        return proc, _read(trace), {
            "state": _read(os.path.join(ctl, "state")),
            "verdict": _read(os.path.join(ctl, "verdict")),
            "session_log": _read(os.path.join(ctl, "session.log")),
        }
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_pc_flow_starts_the_controller_and_ends_restored():
    # spec 8.1: the thin PC flow hands the run to `odji_ctl start --caller pc --on-fail digital`, the pieces
    # shape ends by itself, the PC beat and the state polling run until the terminal state, and the restore
    # verifies. The whole path runs against the mock adb with the controller launched detached.
    proc, trace, ctl = _run(["--pieces", "1", "--freq", "5865"])
    assert proc.returncode == 0, "analog_start.sh failed (rc=%s):\n%s%s" % (
        proc.returncode, proc.stdout[-3000:], proc.stderr[-2000:])
    out = proc.stdout
    assert "starting the controller on the goggles: odji_ctl start --caller pc --on-fail digital" in out, \
        "the PC did not hand the run to the controller:\n%s" % out[-3000:]
    assert "--pieces 1" in out and " 5865" in out, \
        "the start arguments (pieces + frequency) are missing:\n%s" % out[-3000:]
    assert ctl["state"].startswith("DIGITAL_HOOKED"), "the final state is not DIGITAL_HOOKED: %r" % ctl["state"]
    assert "RESTORED" in ctl["verdict"], "the restore verdict is not RESTORED: %r" % ctl["verdict"]
    assert "live: piece 1 on 5865 MHz" in ctl["session_log"], \
        "the live piece never ran on the requested frequency:\n%s" % ctl["session_log"][-2000:]
    assert "--stream" in trace, "the daemon never streamed:\n%s" % trace[-2000:]
    assert "freq=5865" in trace, "the daemon never tuned to the requested frequency"
    assert "sdr_plane_out --shm" in trace, "the writer never started:\n%s" % trace[-2000:]


def test_pc_flow_beats_the_heartbeat_so_the_watchdog_stays_quiet():
    # spec 7.4 + 8.1 step 4: the PC beats `odji_ctl alive` every 2 s while it polls, so the dead-man
    # watchdog never sees a stale heartbeat during a normal run; the session ends by its pieces budget.
    tmp, root, out, trace, env = _setup()
    try:
        cmd = [SHELL[0], "-c",
               'export PATH="$ODJI_ADB_DIR:$PATH"; exec bash "$0" "$@"',
               _to_msys(ANALOG_START), "--pieces", "1", "--freq", "5865"]
        proc = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        # The heartbeat file must appear (the PC beat ran) and stay fresh while the session works.
        assert _wait(lambda: os.path.exists(os.path.join(root, "ctl", "alive")), 120), \
            "the PC never beat the heartbeat (ctl/alive is missing)"
        out = proc.communicate(timeout=420)[0]
        assert proc.returncode == 0, "analog_start.sh failed (rc=%s):\n%s" % (proc.returncode, out[-3000:])
        log = _read(os.path.join(root, "ctl", "session.log"))
        assert "heartbeat is stale" not in log, \
            "the watchdog saw a stale heartbeat during a normal run:\n%s" % log[-2000:]
        assert _state(root) == "DIGITAL_HOOKED", "the final state is not DIGITAL_HOOKED: %r" % _state(root)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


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