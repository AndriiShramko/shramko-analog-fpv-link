# SPDX-License-Identifier: AGPL-3.0-or-later
"""Usage and input errors of docs/latency/tools/elftool.py main() (issue #392)."""

from pathlib import Path
import subprocess
import sys

import pytest

from test_elftool import _build_tiny_elf


REPO = Path(__file__).resolve().parents[1]
ELFTOOL = REPO / "docs" / "latency" / "tools" / "elftool.py"


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-I", str(ELFTOOL), *args],
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture(scope="module")
def tiny_lib(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _build_tiny_elf(tmp_path_factory.mktemp("elftool_usage") / "libtiny.so")


def _assert_usage_error(res: subprocess.CompletedProcess[str]) -> None:
    assert res.returncode == 2, (res.returncode, res.stderr)
    assert res.stdout == ""
    assert "Usage:" in res.stderr
    assert "Traceback" not in res.stderr


def test_no_command_is_usage_error() -> None:
    _assert_usage_error(_run())


def test_unknown_command_is_usage_error(tiny_lib: Path) -> None:
    # The mistyped command from the issue: `exports` instead of `info`.
    res = _run("exports", str(tiny_lib))
    _assert_usage_error(res)
    assert "exports" in res.stderr


@pytest.mark.parametrize("cmd", ["calls", "xref", "func"])
def test_missing_word_is_usage_error(tiny_lib: Path, cmd: str) -> None:
    _assert_usage_error(_run(cmd, str(tiny_lib)))


def test_missing_library_argument_is_usage_error() -> None:
    _assert_usage_error(_run("info"))


def test_unreadable_file_is_one_line_exit_1(tmp_path: Path) -> None:
    missing = tmp_path / "no_such_lib.so"
    res = _run("info", str(missing))
    assert res.returncode == 1, res.stderr
    assert res.stdout == ""
    assert len(res.stderr.strip().splitlines()) == 1
    assert "no_such_lib.so" in res.stderr
    assert "Traceback" not in res.stderr


def test_non_elf_file_is_one_line_exit_1(tmp_path: Path) -> None:
    text = tmp_path / "notes.so"
    text.write_text("this is not a library\n", encoding="ascii")
    res = _run("info", str(text))
    assert res.returncode == 1, res.stderr
    assert res.stdout == ""
    assert len(res.stderr.strip().splitlines()) == 1
    assert "notes.so" in res.stderr
    assert "Traceback" not in res.stderr


def test_info_on_good_library_still_works(tiny_lib: Path) -> None:
    res = _run("info", str(tiny_lib))
    assert res.returncode == 0, res.stderr
    assert res.stderr == ""
    assert res.stdout.splitlines()[0].startswith("NEEDED:")
    assert "EXPORTS (" in res.stdout
    assert any(line.endswith(" add") for line in res.stdout.splitlines())
