# -*- coding: utf-8 -*-
"""Tests for tools/docs/check_links.py."""

import importlib.util
from pathlib import Path
import subprocess
import sys

REPO = Path(__file__).resolve().parent.parent
CHECK_LINKS_PY = REPO / "tools" / "docs" / "check_links.py"

spec = importlib.util.spec_from_file_location("check_links", CHECK_LINKS_PY)
check_links = importlib.util.module_from_spec(spec)
sys.modules["check_links"] = check_links
spec.loader.exec_module(check_links)


def _write_files(root: Path, files: dict[str, str]) -> Path:
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return root


def test_good_links_and_external_count(tmp_path: Path):
    _write_files(
        tmp_path,
        {
            "README.md": (
                "# Home\n\n"
                "See [Guide](docs/guide.md#getting-started).\n"
                "See [Same file](#home).\n"
                "See [Blob main](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/docs/guide.md#getting-started).\n"
                "External: [Example](https://example.invalid/never-opened).\n"
            ),
            "docs/guide.md": (
                "# Guide\n\n"
                "## Getting Started\n\n"
                "Back to [root](../README.md#home).\n"
            ),
        },
    )

    res = check_links.check_repo(tmp_path)
    assert res.files_checked == 2
    assert res.internal_links == 4
    assert res.external_links == 1
    assert res.broken == []


def test_pages_with_utf8_bom_are_accepted(tmp_path: Path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "README.md").write_bytes(
        b"\xef\xbb\xbf"
        + (
            "# Home\n\n"
            "See [Guide](docs/guide.md#getting-started).\n"
            "See [Guide top](docs/guide.md#guide).\n"
            "See [Same file](#home).\n"
        ).encode("utf-8")
    )
    (tmp_path / "docs" / "guide.md").write_bytes(
        b"\xef\xbb\xbf"
        + (
            "# Guide\n\n"
            "## Getting Started\n\n"
            "Back to [root](../README.md#home).\n"
        ).encode("utf-8")
    )

    res = check_links.check_repo(tmp_path)
    assert res.files_checked == 2
    assert res.internal_links == 4
    assert res.broken == []


def test_dead_file_and_dead_blob_main(tmp_path: Path):
    _write_files(
        tmp_path,
        {
            "README.md": (
                "# Home\n"
                "[Missing](docs/does_not_exist.md)\n"
                "[Missing main](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/missing.md)\n"
            ),
        },
    )

    res = check_links.check_repo(tmp_path)
    assert len(res.broken) == 2
    assert (res.broken[0].source, res.broken[0].line, res.broken[0].link) == (
        "README.md",
        2,
        "docs/does_not_exist.md",
    )
    assert (res.broken[1].source, res.broken[1].line) == ("README.md", 3)


def test_dead_section(tmp_path: Path):
    _write_files(
        tmp_path,
        {
            "README.md": "# Top\nSee [Broken section](sub.md#non-existent).\n",
            "sub.md": "# Sub\n\n## Real Heading\n",
        },
    )

    res = check_links.check_repo(tmp_path)
    assert len(res.broken) == 1
    assert res.broken[0].source == "README.md"
    assert res.broken[0].line == 2
    assert res.broken[0].link == "sub.md#non-existent"


def test_wrong_letter_case_is_reported(tmp_path: Path):
    _write_files(
        tmp_path,
        {
            "README.md": (
                "# Home\n\n"
                "Wrong file case: [Guide](docs/Guide.md).\n"
                "Wrong folder case: [Guide](Docs/guide.md).\n"
                "Wrong self case: [self](Readme.md#home).\n"
                "Good: [Guide](docs/guide.md#getting-started).\n"
            ),
            "docs/guide.md": (
                "# Guide\n\n"
                "## Getting Started\n\n"
                "Good with parent: [root](../README.md#home).\n"
            ),
        },
    )

    res = check_links.check_repo(tmp_path)
    reasons = {item.link: item.reason for item in res.broken}
    assert len(res.broken) == 3
    assert reasons["docs/Guide.md"] == (
        "upper or lower case differs, the file is docs/guide.md"
    )
    assert reasons["Docs/guide.md"] == (
        "upper or lower case differs, the file is docs/guide.md"
    )
    assert reasons["Readme.md#home"] == (
        "upper or lower case differs, the file is README.md"
    )


def _on_disk_case(path: Path) -> Path:
    """Rewrite `path` to the letter case the names have on disk.

    This is what ``Path.resolve()`` effectively returns on Windows (ntpath
    realpath walks the names through GetFinalPathNameByHandle / FindFirstFile,
    both of which report the on-disk case), so simulating it lets the Windows
    failure be reproduced on any computer.
    """
    current = Path(path.anchor)
    for part in path.parts[1:]:
        try:
            names = {p.name for p in current.iterdir()}
        except OSError:
            names = set()
        match = next((name for name in names if name.casefold() == part.casefold()), part)
        current = current / match
    return current


def test_wrong_letter_case_is_reported_when_resolve_returns_on_disk_case(
    tmp_path: Path, monkeypatch
):
    """Same case faults as above, but with a resolve() that returns the on-disk
    letter case (Windows behaviour): the case check must still see the names as
    written in the link."""
    _write_files(
        tmp_path,
        {
            "README.md": (
                "# Home\n\n"
                "Wrong file case: [Guide](docs/Guide.md).\n"
                "Wrong folder case: [Guide](Docs/guide.md).\n"
                "Wrong self case: [self](Readme.md#home).\n"
                "Good: [Guide](docs/guide.md#getting-started).\n"
            ),
            "docs/guide.md": (
                "# Guide\n\n"
                "## Getting Started\n\n"
                "Good with parent: [root](../README.md#home).\n"
            ),
        },
    )

    real_resolve = Path.resolve

    def windows_like_resolve(self, strict=False, **kwargs):
        return _on_disk_case(real_resolve(self, strict=strict, **kwargs))

    monkeypatch.setattr(check_links.Path, "resolve", windows_like_resolve)

    res = check_links.check_repo(tmp_path)
    reasons = {item.link: item.reason for item in res.broken}
    assert len(res.broken) == 3
    assert reasons["docs/Guide.md"] == (
        "upper or lower case differs, the file is docs/guide.md"
    )
    assert reasons["Docs/guide.md"] == (
        "upper or lower case differs, the file is docs/guide.md"
    )
    assert reasons["Readme.md#home"] == (
        "upper or lower case differs, the file is README.md"
    )


def test_ignores_code_blocks_and_inline_code(tmp_path: Path):
    _write_files(
        tmp_path,
        {
            "README.md": (
                "# Code Block Test\n\n"
                "Inline `[dead](missing_inline.md)` and ``[dead2](missing2.md)`` should pass.\n\n"
                "```markdown\n"
                "# Fake Heading\n"
                "[dead in fence](missing_fence.md)\n"
                "```\n\n"
                "~~~\n"
                "[dead in tilde](missing_tilde.md#nope)\n"
                "~~~\n\n"
                "Real [dead link to fake heading](#fake-heading).\n"
            ),
        },
    )

    res = check_links.check_repo(tmp_path)
    assert len(res.broken) == 1
    assert res.broken[0].line == 14
    assert res.broken[0].link == "#fake-heading"


def test_heading_with_punctuation(tmp_path: Path):
    _write_files(
        tmp_path,
        {
            "README.md": (
                "## 4. Latency budget (RF → photon, same screen row)\n"
                "## 3. Verdict on 20 / 10 / 5 ms\n"
                "## Safety & `snake_case` [notes](README.md)\n\n"
                "- [A](#4-latency-budget-rf--photon-same-screen-row)\n"
                "- [B](#3-verdict-on-20--10--5-ms)\n"
                "- [C](#safety--snake_case-notes)\n"
            ),
        },
    )

    res = check_links.check_repo(tmp_path)
    assert res.broken == []


def test_duplicate_headings(tmp_path: Path):
    _write_files(
        tmp_path,
        {
            "README.md": (
                "## Setup\n\n"
                "## Setup\n\n"
                "## Setup\n\n"
                "- [First](#setup)\n"
                "- [Second](#setup-1)\n"
                "- [Third](#setup-2)\n"
                "- [Fourth missing](#setup-3)\n"
            ),
        },
    )

    res = check_links.check_repo(tmp_path)
    assert len(res.broken) == 1
    assert res.broken[0].link == "#setup-3"


def test_cli_exit_codes(tmp_path: Path):
    good_dir = tmp_path / "good"
    _write_files(good_dir, {"README.md": "# Title\n[Self](#title)\n"})
    ok = subprocess.run(
        [sys.executable, "-X", "utf8", str(CHECK_LINKS_PY), "--root", str(good_dir)],
        capture_output=True,
        text=True,
    )
    assert ok.returncode == 0
    assert "0 dead link(s)" in ok.stdout

    bad_dir = tmp_path / "bad"
    _write_files(bad_dir, {"README.md": "# Title\n[Oops](missing.md)\n"})
    bad = subprocess.run(
        [sys.executable, "-X", "utf8", str(CHECK_LINKS_PY), "--root", str(bad_dir)],
        capture_output=True,
        text=True,
    )
    assert bad.returncode == 1
    assert "README.md:2: missing.md" in bad.stdout
    assert "1 dead link(s)" in bad.stdout
