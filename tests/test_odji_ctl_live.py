# -*- coding: utf-8 -*-
"""Host tests for odji_ctl migration step 6 (spec §12, §5.3, §7): the detached session, the live
supervisor with its continuous and pieces shapes, the --on-fail exit policies, the dead-man
watchdog and the PC heartbeat, all driven against the mock adb.

`odji_ctl start --caller pc ...` runs the spec 7.1 session; the ODJI_FOREGROUND=1 seam runs it
inline so a test sees its output and exit code. The mock's ODJI_MOCK_SLEEP cap makes the daemon
and writer children exit quickly, so the supervisor's respawn paths are exercised in seconds.
The harness is the step 5 one (tests/test_odji_ctl_arm.py)."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ODJI_CTL = os.path.join(REPO, "release", "v0.1", "odji_ctl")
BRINGUP = os.path.join(REPO, "release", "v0.1", "bringup")
MOCK = os.path.join(BRINGUP, "mock_adb.py")
HOOK_SRC = os.path.join(BRINGUP, "hooks", "s2_ap_hook_g3_r9.bin")
USB3_CTL = os.path.join(BRINGUP, "s2_usb3_ctl")

# The boot_id of the fake proc.
BOOT_ID = "ODJI-LIVE-BOOT"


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
    """The step 5 harness (tests/test_odji_ctl_arm.py) plus the step 6 seams: a scratch $ROOT
    with the ctl/ records, the hook and the USB3 control copied out of the repo, and the adb shim
    first on PATH. The session runs inline (ODJI_FOREGROUND=1), hold is accepted on the bench
    (ODJI_MOCK=1), the mock's children exit fast (ODJI_MOCK_SLEEP) and the dead-man heartbeat is
    short enough for a test (ODJI_ALIVE_STALE, ODJI_START_GRACE, ODJI_WD_INTERVAL)."""
    tmp = tempfile.mkdtemp(prefix="odji-ctl-live-")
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
        fh.write("# odji mock-adb live trace: start --caller pc\n")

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
    env["ODJI_CHUNK"] = "3"
    env["ODJI_START_GRACE"] = "0"
    env["ODJI_ALIVE_STALE"] = "5"
    env["ODJI_WD_INTERVAL"] = "1"
    env.pop("ODJI_MUTELOCK", None)
    env.pop("ODJI_ARM", None)
    env.pop("ODJI_WRITER_RC", None)
    return tmp, root, trace, env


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


def _cmd(start_args):
    return [SHELL[0], "-c",
            'export PATH="$ODJI_ADB_DIR:$PATH"; exec sh "$ODJI_CTL" "$@"',
            "odji_ctl"] + start_args


def _run(start_args, env_extra=None, timeout=300):
    """Run `odji_ctl start <start_args>` to completion (the session ends by itself) and return
    (proc, trace, ctl_state); the scratch folder is removed before returning."""
    tmp, root, trace, env = _setup()
    if env_extra:
        env.update(env_extra)
    try:
        proc = subprocess.run(_cmd(start_args), env=env, capture_output=True,
                              text=True, timeout=timeout)
        ctl = os.path.join(root, "ctl")
        ctl_state = {
            "state": _read(os.path.join(ctl, "state")),
            "verdict": _read(os.path.join(ctl, "verdict")),
        }
        return proc, _read(trace), ctl_state
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _popen(start_args, env_extra=None):
    """Start `odji_ctl start <start_args>` in the background (the session runs inline in it) and
    return (proc, tmp, root, trace); the caller polls the records and removes the scratch folder."""
    tmp, root, trace, env = _setup()
    if env_extra:
        env.update(env_extra)
    proc = subprocess.Popen(_cmd(start_args), env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    return proc, tmp, root, trace


def _request_stop(root):
    """Write the stop request the PC's stop or the watchdog writes (spec 6.1, 7.3)."""
    with open(os.path.join(root, "ctl", "stop.req"), "w", newline="\n") as fh:
        fh.write("%s %s %s\n" % (BOOT_ID, int(time.time()), os.getpid()))


def _assert_session_alive(proc):
    """Fail fast with the session's output when it exited during its first seconds, so a startup
    bug does not burn the whole ANALOG wait."""
    time.sleep(3)
    rc = proc.poll()
    if rc is not None:
        out = proc.communicate(timeout=30)[0]
        raise AssertionError("the session exited early (rc=%s):\n%s" % (rc, out[-2000:]))


def test_continuous_streams_and_stops_on_request():
    # spec 5.3 continuous: the daemon and the writer are started once on the requested frequency
    # and the live loop reports them; a stop request ends the run and the restore verifies.
    proc, tmp, root, trace = _popen(["start", "--caller", "pc", "--on-fail", "digital", "5865"])
    try:
        _assert_session_alive(proc)
        assert _wait(lambda: _state(root) == "ANALOG", 240), \
            "the session never reached ANALOG (state=%r)" % _state(root)
        assert _wait(lambda: "--stream" in _read(trace), 30), \
            "the daemon never streamed:\n%s" % _read(trace)[-2000:]
        assert _wait(lambda: "sdr_plane_out --shm" in _read(trace), 30), \
            "the writer never started:\n%s" % _read(trace)[-2000:]
        time.sleep(2)
        _request_stop(root)
        out = proc.communicate(timeout=240)[0]
        assert proc.returncode == 0, "the session failed (rc=%s):\n%s" % (proc.returncode, out[-2000:])
        assert "live: continuous on 5865 MHz" in out, \
            "the live report is missing:\n%s" % out[-2000:]
        assert "freq=5865" in _read(trace), "the daemon never tuned to the requested frequency"
        assert _state(root) == "DIGITAL_HOOKED", "state is not DIGITAL_HOOKED: %r" % _state(root)
        assert "RESTORED" in _read(os.path.join(root, "ctl", "verdict")), \
            "the restore verdict is not RESTORED: %r" % _read(os.path.join(root, "ctl", "verdict"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_pieces_runs_each_piece_and_restores():
    # spec 5.3 pieces: the analog_start.sh live_chunk() loop — daemon and writer per piece, a
    # must ping after each piece; after the last piece the session ends and restores.
    proc, trace, ctl = _run(["start", "--caller", "pc", "--on-fail", "digital",
                             "--pieces", "2", "5865"])
    assert proc.returncode == 0, "the session failed (rc=%s):\n%s%s" % (
        proc.returncode, proc.stdout[-2000:], proc.stderr[-2000:])
    assert "live: piece 1 on 5865 MHz" in proc.stdout, \
        "piece 1 is missing:\n%s" % proc.stdout[-2000:]
    assert "live: piece 2 on 5865 MHz" in proc.stdout, \
        "piece 2 is missing:\n%s" % proc.stdout[-2000:]
    assert "2 pieces done" in proc.stdout, \
        "the pieces budget is missing:\n%s" % proc.stdout[-2000:]
    assert trace.count("--stream") == 2, \
        "each piece must run the daemon once, got %d:\n%s" % (trace.count("--stream"), trace)
    assert trace.count("sdr_plane_out --shm") == 2, \
        "each piece must run the writer once, got %d:\n%s" % (trace.count("sdr_plane_out --shm"), trace)
    assert trace.count("cd /data/local/tmp/odji && /data/local/tmp/s2_usb3_ctl ping") == 2, \
        "a must ping must follow each piece:\n%s" % trace
    assert "freq=5865" in trace, "the daemon never tuned to the requested frequency"
    assert ctl["state"].startswith("DIGITAL_HOOKED"), "state is not DIGITAL_HOOKED: %r" % ctl["state"]
    assert "RESTORED" in ctl["verdict"], "the restore verdict is not RESTORED: %r" % ctl["verdict"]


def test_heartbeat_loss_stops_the_run():
    # spec 7.4 + 4.3: the PC caller with --on-fail digital has the dead-man heartbeat; the alive
    # file goes stale, the watchdog requests the stop, the session restores and ends.
    proc, tmp, root, trace = _popen(["start", "--caller", "pc", "--on-fail", "digital", "5865"])
    try:
        # The PC heartbeat: touched once, then left to go stale (ODJI_ALIVE_STALE=5).
        os.makedirs(os.path.join(root, "ctl"), exist_ok=True)
        with open(os.path.join(root, "ctl", "alive"), "w", newline="\n") as fh:
            fh.write("")
        out = proc.communicate(timeout=360)[0]
        assert proc.returncode == 0, "the session failed (rc=%s):\n%s" % (proc.returncode, out[-2000:])
        assert "stopping: stop requested" in out, \
            "the session did not stop on the heartbeat loss:\n%s" % out[-2000:]
        log = _read(os.path.join(root, "ctl", "session.log"))
        assert "heartbeat is stale" in log, \
            "the watchdog did not report the stale heartbeat:\n%s" % log[-2000:]
        assert "--stream" in _read(trace), \
            "the stream never started before the stop:\n%s" % _read(trace)[-2000:]
        assert _state(root) == "DIGITAL_HOOKED", "state is not DIGITAL_HOOKED: %r" % _state(root)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_hold_respawns_a_dead_child_in_place():
    # spec 5.3 hold: ANALOG is left only on an explicit stop; a dead child is respawned in place
    # with backoff, keeping the tune (the same frequency on every respawn, no bring-up between).
    proc, tmp, root, trace = _popen(["start", "--caller", "pc", "--on-fail", "hold", "5865"])
    try:
        _assert_session_alive(proc)
        assert _wait(lambda: _state(root) == "ANALOG", 240), \
            "the session never reached ANALOG (state=%r)" % _state(root)
        # The mock's children exit after ODJI_MOCK_SLEEP=2 s; the supervisor must respawn them.
        assert _wait(lambda: _read(trace).count("--stream") >= 2, 180), \
            "hold must respawn the daemon in place (%d launches):\n%s" % (
                _read(trace).count("--stream"), _read(trace)[-2000:])
        assert _wait(lambda: _read(trace).count("sdr_plane_out --shm") >= 2, 60), \
            "hold must respawn the writer in place:\n%s" % _read(trace)[-2000:]
        # Keeping the tune: every daemon launch carries the same frequency.
        freqs = set(re.findall(r"freq=(\d+)", _read(trace)))
        assert freqs == {"5865"}, "the respawn must keep the tune, got: %r" % freqs
        assert _state(root) == "ANALOG", \
            "hold must stay in ANALOG until an explicit stop (state=%r)" % _state(root)
        _request_stop(root)
        out = proc.communicate(timeout=240)[0]
        assert proc.returncode == 0, "the session failed (rc=%s):\n%s" % (proc.returncode, out[-2000:])
        assert "respawning it in place" in out, \
            "the respawn report is missing:\n%s" % out[-2000:]
        assert _state(root) == "DIGITAL_HOOKED", "state is not DIGITAL_HOOKED: %r" % _state(root)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_writer_failure_stops_digital_with_no_picture():
    # spec 5.3 digital: a writer rc != 0 is NO PICTURE -> STOPPING; the restore verifies.
    proc, trace, ctl = _run(["start", "--caller", "pc", "--on-fail", "digital", "5865"],
                            env_extra={"ODJI_WRITER_RC": "1"})
    assert proc.returncode == 0, "the session failed (rc=%s):\n%s%s" % (
        proc.returncode, proc.stdout[-2000:], proc.stderr[-2000:])
    assert "NO PICTURE" in proc.stdout, \
        "the NO PICTURE report is missing:\n%s" % proc.stdout[-2000:]
    assert ctl["state"].startswith("DIGITAL_HOOKED"), "state is not DIGITAL_HOOKED: %r" % ctl["state"]
    assert "RESTORED" in ctl["verdict"], "the restore verdict is not RESTORED: %r" % ctl["verdict"]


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