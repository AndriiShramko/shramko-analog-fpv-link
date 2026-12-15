# -*- coding: utf-8 -*-
"""Host tests for odji_ctl, the goggles controller (migration step 0).

No goggles and no real adb. Two seams make the controller deterministic on a PC:

  * a fake ``adb`` first on PATH (a sentinel that logs every argv) proves the boot verb and the
    untouched ``stop`` send no radio command at all;
  * ``ODJI_PROC`` points at a fake proc tree, so the boot_id and each pid's starttime are fixed
    values off a real Linux /proc, which Windows and macOS do not have.

The controller itself is run under a POSIX shell (bash/sh/dash/busybox ash), per the spec's
requirement to catch bashisms. Runs on Linux, macOS or Git Bash. See
docs/tasks/goggles-controller-spec.md section 13.
"""

import os
import shutil
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ODJI_CTL = os.path.join(REPO, "release", "v0.1", "odji_ctl")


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


class Goggles:
    """A temporary pair of goggles: an ODJI_ROOT state folder, a fake ODJI_PROC tree and a fake adb."""

    def __init__(self, boot_id):
        self._tmp = tempfile.mkdtemp(prefix="odji-ctl-test-")
        self.root = os.path.join(self._tmp, "root")
        self.proc = os.path.join(self._tmp, "proc")
        self.adb_dir = os.path.join(self._tmp, "adbshim")
        self.adb_log = os.path.join(self._tmp, "adb.log")
        for d in (self.root, self.proc, self.adb_dir):
            os.makedirs(d)
        os.makedirs(os.path.join(self.proc, "sys", "kernel", "random"))
        self.set_boot_id(boot_id)
        self._write_fake_adb()

    def set_boot_id(self, boot_id):
        with open(os.path.join(self.proc, "sys", "kernel", "random", "boot_id"), "w") as fh:
            fh.write(boot_id + "\n")

    def _write_fake_adb(self):
        adb = os.path.join(self.adb_dir, "adb")
        with open(adb, "w", newline="\n") as fh:
            fh.write("#!/bin/sh\n")
            fh.write('printf \'%s\\n\' "$*" >> "$FAKE_ADB_LOG"\n')
            fh.write("exit 0\n")
        try:
            os.chmod(adb, 0o755)
        except OSError:
            pass

    def run(self, *verbs, boot_id=None):
        if boot_id is not None:
            self.set_boot_id(boot_id)
        env = dict(os.environ)
        env["ODJI_ROOT"] = _to_msys(self.root)
        env["ODJI_PROC"] = _to_msys(self.proc)
        env["FAKE_ADB_LOG"] = _to_msys(self.adb_log)
        env["ODJI_ADB_DIR"] = _to_msys(self.adb_dir)
        env["ODJI_CTL"] = _to_msys(ODJI_CTL)
        wrapper = 'export PATH="$ODJI_ADB_DIR:$PATH"; exec sh "$ODJI_CTL" "$@"'
        return subprocess.run(
            [SHELL[0], "-c", wrapper, "odji_ctl"] + list(verbs),
            env=env, capture_output=True, text=True,
        )

    def radio_commands(self):
        if not os.path.exists(self.adb_log):
            return []
        with open(self.adb_log) as fh:
            return [ln for ln in fh.read().splitlines() if ln.strip()]

    def _ctl(self, *rel):
        return os.path.join(self.root, "ctl", *rel)

    def exists(self, *rel):
        return os.path.exists(self._ctl(*rel))

    def read(self, *rel):
        with open(self._ctl(*rel)) as fh:
            return fh.read()

    def cleanup(self):
        shutil.rmtree(self._tmp, ignore_errors=True)


def _fake_live_pid(g, pid, starttime):
    """Create a fake <proc>/<pid>/stat whose field 22 (starttime) is the given value.

    The stat line is "<pid> (fakeproc) S <f0> <f1> ...", so the whole-stat field 22 (starttime)
    is the 19th token after the "S", i.e. fields[18] here. starttime_of reads everything after
    the last ')' and takes its 20th token, which is exactly this field.
    """
    pdir = os.path.join(g.proc, str(pid))
    os.makedirs(pdir, exist_ok=True)
    fields = ["0"] * 22
    fields[18] = str(starttime)  # whole-stat field 22 = starttime
    stat = "%d (fakeproc) S %s\n" % (pid, " ".join(fields))
    with open(os.path.join(pdir, "stat"), "w") as fh:
        fh.write(stat)


def test_boot_writes_digital_stock_state_and_touches_no_radio():
    g = Goggles("BOOT-A")
    try:
        r = g.run("boot")
        assert r.returncode == 0, r.stderr
        assert g.exists("state"), "boot must leave a state record"
        state = g.read("state")
        assert state.startswith("DIGITAL_STOCK "), state
        assert "boot_id=BOOT-A" in state, state
        assert g.read("boot_count").strip() == "1"
        assert g.radio_commands() == [], "boot must never touch the radio"
    finally:
        g.cleanup()


def test_boot_is_once_per_power_on():
    # Negative control: a controller without the once-per-boot guard would count the second call
    # too and leave boot_count at 2.
    g = Goggles("BOOT-SAME")
    try:
        assert g.run("boot").returncode == 0
        assert g.run("boot").returncode == 0
        assert g.read("boot_count").strip() == "1", "the same boot_id must only count once"
        assert g.radio_commands() == []
    finally:
        g.cleanup()


def test_crash_loop_guard_disables_after_three_unclean_boots():
    g = Goggles("BOOT-1")
    try:
        for bid in ("BOOT-1", "BOOT-2", "BOOT-3"):
            assert g.run("boot", boot_id=bid).returncode == 0
        assert g.exists("DISABLED"), "three unclean power-ons must set DISABLED"
        assert g.read("boot_count").strip() == "3"
        status = g.run("status").stdout
        assert "disabled=yes" in status, status
        assert g.radio_commands() == [], "the crash-loop guard must not touch the radio"
    finally:
        g.cleanup()


def test_enable_resets_the_kill_switch():
    g = Goggles("BOOT-1")
    try:
        for bid in ("BOOT-1", "BOOT-2", "BOOT-3"):
            g.run("boot", boot_id=bid)
        assert g.exists("DISABLED")
        assert g.run("enable").returncode == 0
        assert not g.exists("DISABLED"), "enable must remove DISABLED"
        assert not g.exists("boot_count"), "enable must reset the boot counter"
        # and the feature works again: one boot does not immediately re-disable
        g.run("boot", boot_id="BOOT-4")
        assert not g.exists("DISABLED")
    finally:
        g.cleanup()


def test_stop_and_boot_on_untouched_goggles_are_noops():
    g = Goggles("BOOT-UNTUCHED")
    try:
        assert g.run("stop").returncode == 0
        assert g.run("boot").returncode == 0
        status = g.run("status").stdout
        assert "state=DIGITAL_STOCK" in status, status
        assert g.radio_commands() == [], "stop and boot on untouched goggles send no radio command"
    finally:
        g.cleanup()


def test_stale_records_from_another_boot_are_cleared():
    g = Goggles("BOOT-NEW")
    try:
        os.makedirs(g._ctl("lock"), exist_ok=True)
        with open(g._ctl("state"), "w") as fh:
            fh.write("ANALOG boot_id=BOOT-OLD t=1 owner=1 start=1 caller=pc\n")
        with open(g._ctl("touched"), "w") as fh:
            fh.write("BOOT-OLD 1 5700\n")
        with open(g._ctl("stop.req"), "w") as fh:
            fh.write("BOOT-OLD 1 99\n")
        with open(g._ctl("lock", "owner"), "w") as fh:
            fh.write("1 1 BOOT-OLD start pc\n")
        assert g.run("boot").returncode == 0
        assert not g.exists("touched"), "a touched record from another boot must be cleared"
        assert not g.exists("stop.req"), "a stop.req from another boot must be cleared"
        assert not g.exists("lock"), "a lock from another boot must be reclaimed"
        state = g.read("state")
        assert state.startswith("DIGITAL_STOCK "), state
        assert "boot_id=BOOT-NEW" in state, state
        assert g.radio_commands() == [], "clearing stale records is pure file work, no radio"
    finally:
        g.cleanup()


def test_reused_pid_with_another_starttime_reclaims_the_lock():
    g = Goggles("BOOT-REUSE")
    try:
        _fake_live_pid(g, 4242, 12345)
        os.makedirs(g._ctl("lock"), exist_ok=True)
        # the pid is live, but the recorded starttime is not the real one: the lock is stale
        with open(g._ctl("lock", "owner"), "w") as fh:
            fh.write("4242 99999 BOOT-REUSE start pc\n")
        assert g.run("boot").returncode == 0
        assert not g.exists("lock"), "a reused pid with another starttime must reclaim the lock"
        assert g.radio_commands() == []
    finally:
        g.cleanup()


def test_live_lock_with_matching_starttime_is_kept():
    g = Goggles("BOOT-LIVE")
    try:
        _fake_live_pid(g, 4242, 12345)
        os.makedirs(g._ctl("lock"), exist_ok=True)
        with open(g._ctl("lock", "owner"), "w") as fh:
            fh.write("4242 12345 BOOT-LIVE start pc\n")
        assert g.run("boot").returncode == 0
        assert g.exists("lock"), "a live owner (same boot_id, pid and starttime) keeps its lock"
        assert g.radio_commands() == []
    finally:
        g.cleanup()


_TEST_FUNCS = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]


if __name__ == "__main__":
    failures = 0
    for fn in _TEST_FUNCS:
        try:
            fn()
            print("PASS", fn.__name__)
        except AssertionError as exc:
            failures += 1
            print("FAIL", fn.__name__, "->", exc)
        except Exception as exc:  # noqa: BLE001 - surface any harness error too
            failures += 1
            print("ERROR", fn.__name__, "->", repr(exc))
    print("\n%d/%d passed" % (len(_TEST_FUNCS) - failures, len(_TEST_FUNCS)))
    sys.exit(1 if failures else 0)