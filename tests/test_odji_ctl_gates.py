# -*- coding: utf-8 -*-
"""Host tests for odji_ctl migration step 4 (spec §12): the preflight gates (spec §5.1) and the
gate-verified stop verdict (spec §6.2), driven by the spec §13.1 failure injection.

`odji_ctl start` is run under a POSIX shell against the same mock adb the reference traces were
recorded through, with each gate's reply broken by an ODJI_* env var (the mock answers from the
recorded 01.00.1400 values by default, so a gate only refuses when its reply is injected broken).
Every gate must REFUSE before any radio write: the run ends non-zero with a REFUSED line, no LK
console line and no bring-up command reaches the trace, and no touched record is written - the
session returns to the state it found (spec 4.2). The stop-verdict test injects the recorded
dry/words_patched.txt and checks the restore is reported NOT FULLY RESTORED with the touched record
kept and the state NEEDS_POWER_CYCLE; the verified control checks the opposite.

Regenerate nothing here; the references live in tests/test_odji_ctl_trace.py.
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

# The boot_id of the fake proc. The --sel-verified wrong-boot test passes a different one.
BOOT_ID = "ODJI-GATES-BOOT"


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
# read a FIFO as stdin. Same shim as tests/test_odji_ctl_trace.py.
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


def _run(verb, env_extra=None, extra_args=None, touched=False):
    """Run `odji_ctl <verb>` once against the mock; return (proc, trace, ctl_state).

    env_extra breaks the individual gate replies (spec 13.1); extra_args are extra CLI arguments
    (e.g. --sel-verified); touched=True writes the touched record the stop verb needs. The ctl/
    records are captured before the scratch folder is removed, so a test can assert what was (or
    was not) written.
    """
    tmp = tempfile.mkdtemp(prefix="odji-ctl-gates-")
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

    if touched:
        os.makedirs(os.path.join(root, "ctl"))
        with open(os.path.join(root, "ctl", "touched"), "w", newline="\n") as fh:
            fh.write("%s 1 0\n" % BOOT_ID)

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
        fh.write("# odji mock-adb gate trace: %s\n" % verb)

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
    if env_extra:
        env.update(env_extra)

    args = [SHELL[0], "-c",
            'export PATH="$ODJI_ADB_DIR:$PATH"; exec sh "$ODJI_CTL" "$@"',
            "odji_ctl", verb]
    args += list(extra_args or [])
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


def _assert_refused(proc, trace, ctl_state, fragment):
    """The common shape of every gate refusal: non-zero exit, a REFUSED line naming the gate,
    no radio write (no LK console line) and no touched record."""
    assert proc.returncode != 0, "the gate must have refused but odji_ctl exited 0:\n%s" % proc.stdout[-2000:]
    assert "REFUSED" in proc.stdout, "no REFUSED line:\n%s" % proc.stdout[-2000:]
    assert fragment in proc.stdout, "the refusal does not name the failing gate (%r):\n%s" % (
        fragment, proc.stdout[-2000:])
    assert "lk>" not in trace, "a gate refused but the LK console ran (a radio write happened):\n%s" % trace
    assert not ctl_state["touched"], "a gate refused but the touched record was written"


def test_selinux_enforcing_without_sel_verified_refuses():
    # spec 13.1: the permission probe reads as not permissive (fail closed); refused at preflight
    # step 4 with nothing written. The empty reply is the spec's injection for an unreadable probe.
    proc, trace, ctl = _run("start", env_extra={"ODJI_SELINUX": ""})
    _assert_refused(proc, trace, ctl, "--sel-verified")


def test_sel_verified_with_another_boot_id_refuses():
    # spec 13.1: --sel-verified with another boot_id is refused at step 4b, nothing written.
    proc, trace, ctl = _run("start", env_extra={"ODJI_SELINUX": "Enforcing"},
                            extra_args=["--sel-verified", "0x17B6648@some-other-boot"])
    _assert_refused(proc, trace, ctl, "another boot_id")


def test_wrong_build_value_refuses():
    # spec 13.1: a wrong build value is refused at step 4a, nothing written. The build gate only
    # runs under enforcing, so the permission probe is broken too.
    proc, trace, ctl = _run("start",
                            env_extra={"ODJI_SELINUX": "Enforcing",
                                       "ODJI_BUILD_FP": "e3t/e3t_zv902/e3t_zv902:9/WRONG/1234:userdebug/test-keys"})
    _assert_refused(proc, trace, ctl, "build fingerprint")


def test_empty_build_table_refuses():
    # spec 13.1: an empty build_1400.txt is refused at step 4a, nothing written.
    tmp = tempfile.mkdtemp(prefix="odji-ctl-gates-table-")
    empty = os.path.join(tmp, "build_1400.txt")
    with open(empty, "w", encoding="utf-8") as fh:
        fh.write("")
    try:
        proc, trace, ctl = _run("start",
                                env_extra={"ODJI_SELINUX": "Enforcing",
                                           "ODJI_BUILD_TABLE": _to_msys(empty)})
        _assert_refused(proc, trace, ctl, "build table")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_wrong_file_hash_refuses():
    # spec 13.1: a wrong file hash is refused at the files gate, no radio write.
    proc, trace, ctl = _run("start", env_extra={"ODJI_FILES_OK": "0"})
    _assert_refused(proc, trace, ctl, "does not match manifest.sha256")


def test_non_executable_file_refuses():
    # spec 13.1: a 644 file is refused at the files gate even though its sha matches.
    proc, trace, ctl = _run("start", env_extra={"ODJI_EXEC_OK": "0"})
    _assert_refused(proc, trace, ctl, "not executable")


def test_unverified_restore_is_needs_power_cycle():
    # spec 13.1: the restore is not verified (the words read back PATCHED), so the stop keeps the
    # touched record, ends in NEEDS_POWER_CYCLE and reports NOT FULLY RESTORED.
    proc, trace, ctl = _run("stop", env_extra={"ODJI_WORDS": "patched"}, touched=True)
    assert proc.returncode == 0, "odji_ctl stop failed:\n%s%s" % (proc.stdout[-2000:], proc.stderr[-2000:])
    assert ctl["touched"], "an unverified restore must keep the touched record"
    assert ctl["verdict"].startswith("NOT FULLY RESTORED"), "verdict is not NOT FULLY RESTORED: %r" % ctl["verdict"]
    assert ctl["state"].startswith("NEEDS_POWER_CYCLE"), "state is not NEEDS_POWER_CYCLE: %r" % ctl["state"]


def test_verified_restore_is_restored():
    # The negative control: with the recorded STOCK words and plane 4 off the same stop verifies,
    # removes the touched record and ends in DIGITAL_HOOKED with the RESTORED verdict.
    proc, trace, ctl = _run("stop", touched=True)
    assert proc.returncode == 0, "odji_ctl stop failed:\n%s%s" % (proc.stdout[-2000:], proc.stderr[-2000:])
    assert not ctl["touched"], "a verified restore must remove the touched record"
    assert ctl["verdict"].startswith("RESTORED"), "verdict is not RESTORED: %r" % ctl["verdict"]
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
