# SPDX-License-Identifier: AGPL-3.0-or-later
"""asmloops.py must end a block at a jump even when no label follows (issue #316)."""
import os
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(REPO, "docs", "latency", "tools", "asmloops.py")

LOOP_WITH_LABEL_AFTER = """\
f:
.LBB0_1:
\tldr\tw9, [x0], #4
\tsubs\tx1, x1, #1
\tadd\tw8, w9, w8
\tb.ne\t.LBB0_1
.LBB0_2:
\tret
"""

LOOP_WITHOUT_LABEL_AFTER = """\
f:
.LBB0_1:
\tldr\tw9, [x0], #4
\tsubs\tx1, x1, #1
\tadd\tw8, w9, w8
\tb.ne\t.LBB0_1
// %bb.2:
\tret
"""

BOTH_LOOPS = """\
with_label:
.LBB0_1:
\tldr\tw9, [x0], #4
\tsubs\tx1, x1, #1
\tadd\tw8, w9, w8
\tb.ne\t.LBB0_1
.LBB0_2:
\tret

without_label:
.LBB1_1:
\tldr\tw9, [x0], #4
\tsubs\tx1, x1, #1
\tb.ne\t.LBB1_1
// %bb.2:
\tret
"""

LOOP_WITH_EXIT_IN_THE_MIDDLE = """\
f:
.LBB0_1:
\tldr\tw9, [x0], #4
\tcbz\tw9, .LBB0_3
// %bb.2:
\tsubs\tx1, x1, #1
\tb.ne\t.LBB0_1
.LBB0_3:
\tret
"""

FORWARD_JUMP_ONLY = """\
f:
\tcbz\tx0, .LBB0_2
\tadd\tw8, w8, #1
.LBB0_2:
\tret
"""


def _run(*args):
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-I", TOOL, *map(str, args)],
        capture_output=True, text=True, encoding="utf-8", timeout=30,
    )


def test_loop_with_label_after(tmp_path):
    s = tmp_path / "loop_labeled.s"
    s.write_text(LOOP_WITH_LABEL_AFTER, encoding="utf-8")
    r = _run(s)
    assert r.returncode == 0
    lines = r.stdout.splitlines()
    assert len(lines) == 1
    assert "f" in lines[0]
    assert ".LBB0_1...LBB0_1" in lines[0]
    assert "insns=   4" in lines[0]
    assert "vec_insns=   0" in lines[0]


def test_loop_without_label_after(tmp_path):
    s = tmp_path / "loop_unlabeled.s"
    s.write_text(LOOP_WITHOUT_LABEL_AFTER, encoding="utf-8")
    r = _run(s)
    assert r.returncode == 0
    lines = r.stdout.splitlines()
    assert len(lines) == 1
    assert "f" in lines[0]
    assert ".LBB0_1...LBB0_1" in lines[0]
    assert "insns=   4" in lines[0]
    assert "vec_insns=   0" in lines[0]


def test_both_loops_in_one_file(tmp_path):
    s = tmp_path / "both.s"
    s.write_text(BOTH_LOOPS, encoding="utf-8")
    r = _run(s)
    assert r.returncode == 0
    lines = r.stdout.splitlines()
    assert len(lines) == 2
    assert lines[0].startswith("with_label ")
    assert ".LBB0_1...LBB0_1" in lines[0]
    assert "insns=   4" in lines[0]
    assert lines[1].startswith("without_label ")
    assert ".LBB1_1...LBB1_1" in lines[1]
    assert "insns=   3" in lines[1]


def test_loop_with_exit_in_the_middle(tmp_path):
    s = tmp_path / "early_exit.s"
    s.write_text(LOOP_WITH_EXIT_IN_THE_MIDDLE, encoding="utf-8")
    r = _run(s)
    assert r.returncode == 0
    lines = r.stdout.splitlines()
    assert len(lines) == 1
    assert ".LBB0_1...LBB0_1" in lines[0]
    assert "insns=   4" in lines[0]


def test_two_joined_files_with_the_same_function(tmp_path):
    # The labels repeat, so a jump must not lead into the first copy; the longer loop is the second one.
    s = tmp_path / "joined.s"
    s.write_text(LOOP_WITHOUT_LABEL_AFTER.replace("\tadd\tw8, w9, w8\n", "") + LOOP_WITHOUT_LABEL_AFTER, encoding="utf-8")
    r = _run(s)
    assert r.returncode == 0
    lines = r.stdout.splitlines()
    assert len(lines) == 1
    assert "insns=   4" in lines[0]


def test_forward_jump_is_not_a_loop(tmp_path):
    s = tmp_path / "forward.s"
    s.write_text(FORWARD_JUMP_ONLY, encoding="utf-8")
    r = _run(s)
    assert r.returncode == 0
    assert "no loops found" in r.stdout.lower()


def test_missing_file(tmp_path):
    missing = tmp_path / "does_not_exist.s"
    r = _run(missing)
    assert r.returncode != 0
    assert "Traceback" not in r.stderr
    assert len(r.stderr.splitlines()) == 1


def test_no_file_argument():
    r = _run()
    assert r.returncode != 0
    assert "Traceback" not in r.stderr
    assert len(r.stderr.splitlines()) == 1
