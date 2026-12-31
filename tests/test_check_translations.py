# -*- coding: utf-8 -*-
"""Tests for tools/docs/check_translations.py."""

import importlib.util
from pathlib import Path
import subprocess
import sys

REPO = Path(__file__).resolve().parent.parent
CHECK_TRANSLATIONS_PY = REPO / "tools" / "docs" / "check_translations.py"

spec = importlib.util.spec_from_file_location("check_translations", CHECK_TRANSLATIONS_PY)
check_translations = importlib.util.module_from_spec(spec)
sys.modules["check_translations"] = check_translations
spec.loader.exec_module(check_translations)

ENGLISH_PAGE = """# Test page

## Section one

```mermaid
flowchart LR
    A["Node A"] --> B["Node B"]
```

## Section two

Some text.
"""

UNKNOWN_HASH = "0123456789abcdef0123456789abcdef01234567"


def _good_translation(hash_value: str) -> str:
    return f"""Translated from PAGE.md at commit `{hash_value}`

# Тестовая страница

## Раздел один

```mermaid
flowchart LR
    A["Knoten A"] --> B["Knoten B"]
```

## Раздел два

Текст.
"""


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


def _make_repo(tmp_path: Path) -> str:
    """Create docs/pilots/PAGE.md in a fresh git repo and return its commit hash."""
    pilots = tmp_path / "docs" / "pilots"
    pilots.mkdir(parents=True, exist_ok=True)
    (pilots / "PAGE.md").write_text(ENGLISH_PAGE, encoding="utf-8")
    _git(tmp_path, "init")
    _git(tmp_path, "config", "user.email", "test@example.com")
    _git(tmp_path, "config", "user.name", "Test")
    _git(tmp_path, "add", "docs/pilots/PAGE.md")
    _git(tmp_path, "commit", "-m", "initial English page")
    rev = subprocess.run(
        ["git", "-C", str(tmp_path), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    )
    return rev.stdout.strip()


def _write_translation(tmp_path: Path, text: str) -> None:
    i18n = tmp_path / "docs" / "pilots" / "i18n"
    i18n.mkdir(parents=True, exist_ok=True)
    (i18n / "PAGE.de.md").write_text(text, encoding="utf-8")


def _errors(res):
    return [f for f in res.findings if f.severity == "error"]


def _warnings(res):
    return [f for f in res.findings if f.severity == "warning"]


def test_good_translation_has_no_findings(tmp_path: Path):
    hash_value = _make_repo(tmp_path)
    _write_translation(tmp_path, _good_translation(hash_value))
    res = check_translations.check_repo(tmp_path)
    assert res.translations_checked == 1
    assert res.findings == []


def test_translation_with_utf8_bom_has_no_findings(tmp_path: Path):
    hash_value = _make_repo(tmp_path)
    i18n = tmp_path / "docs" / "pilots" / "i18n"
    i18n.mkdir(parents=True, exist_ok=True)
    (i18n / "PAGE.de.md").write_bytes(
        b"\xef\xbb\xbf" + _good_translation(hash_value).encode("utf-8")
    )
    res = check_translations.check_repo(tmp_path)
    assert res.translations_checked == 1
    assert res.findings == []


def test_stale_translation_is_a_warning_and_exit_stays_zero(tmp_path: Path):
    hash_value = _make_repo(tmp_path)
    _write_translation(tmp_path, _good_translation(hash_value))
    page = tmp_path / "docs" / "pilots" / "PAGE.md"
    page.write_text(ENGLISH_PAGE + "\nA later change.\n", encoding="utf-8")
    _git(tmp_path, "add", "docs/pilots/PAGE.md")
    _git(tmp_path, "commit", "-m", "change the English page")
    res = check_translations.check_repo(tmp_path)
    assert res.translations_checked == 1
    assert _errors(res) == []
    warnings = _warnings(res)
    assert len(warnings) == 1
    assert "stale" in warnings[0].message


def test_unknown_hash_is_an_error(tmp_path: Path):
    _make_repo(tmp_path)
    _write_translation(tmp_path, _good_translation(UNKNOWN_HASH))
    res = check_translations.check_repo(tmp_path)
    errors = _errors(res)
    assert len(errors) == 1
    assert "unknown commit hash" in errors[0].message


def test_missing_header_is_an_error(tmp_path: Path):
    _make_repo(tmp_path)
    _write_translation(tmp_path, "# Тестовая страница\n\nТекст.\n")
    res = check_translations.check_repo(tmp_path)
    errors = _errors(res)
    assert len(errors) == 1
    assert "first line" in errors[0].message


def test_changed_mermaid_block_is_an_error(tmp_path: Path):
    hash_value = _make_repo(tmp_path)
    tr = _good_translation(hash_value).replace(
        '    A["Knoten A"] --> B["Knoten B"]',
        '    A["Knoten A"] --> B["Knoten B"] --> C["Knoten C"]',
    )
    _write_translation(tmp_path, tr)
    res = check_translations.check_repo(tmp_path)
    errors = _errors(res)
    assert len(errors) == 1
    assert "mermaid block" in errors[0].message


def test_missing_mermaid_block_is_an_error(tmp_path: Path):
    hash_value = _make_repo(tmp_path)
    tr = _good_translation(hash_value).replace(
        """```mermaid
flowchart LR
    A["Knoten A"] --> B["Knoten B"]
```
""",
        "",
    )
    _write_translation(tmp_path, tr)
    res = check_translations.check_repo(tmp_path)
    errors = _errors(res)
    assert len(errors) == 1
    assert "mermaid blocks" in errors[0].message


def test_different_heading_count_is_an_error(tmp_path: Path):
    hash_value = _make_repo(tmp_path)
    tr = _good_translation(hash_value).replace("## Раздел два\n", "")
    _write_translation(tmp_path, tr)
    res = check_translations.check_repo(tmp_path)
    errors = _errors(res)
    assert len(errors) == 1
    assert "structure" in errors[0].message
    assert "headings" in errors[0].message


ENGLISH_COMMANDS = """
Run `analog.sh --seconds 60`, then read [the notes](../NOTES.md#start), [the FAQ](FAQ.md#sound)
and [the site](https://example.com/en).

```bash
`not a command` [not a link](nowhere.md)
```
"""
GERMAN_COMMANDS = """
Lies [die Notizen](../../NOTES.md#start), [die FAQ](FAQ.de.md#ton) und [die Seite](https://example.com/en),
dann starte `analog.sh --seconds 60`.
"""


def _repo_with_commands(tmp_path: Path, translated: str) -> None:
    """The English page with commands and links, and its translation with `translated` at the end."""
    _make_repo(tmp_path)
    page = tmp_path / "docs" / "pilots" / "PAGE.md"
    page.write_text(ENGLISH_PAGE + ENGLISH_COMMANDS, encoding="utf-8")
    _git(tmp_path, "commit", "-am", "commands and links")
    rev = subprocess.run(
        ["git", "-C", str(tmp_path), "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    )
    _write_translation(tmp_path, _good_translation(rev.stdout.strip()) + translated)


def _messages(tmp_path: Path) -> list:
    res = check_translations.check_repo(tmp_path)
    assert _errors(res) == []
    return [f.message for f in _warnings(res)]


def test_same_commands_and_links_give_no_warning(tmp_path: Path):
    _repo_with_commands(tmp_path, GERMAN_COMMANDS)
    assert _messages(tmp_path) == []


def test_changed_command_is_a_warning(tmp_path: Path):
    _repo_with_commands(tmp_path, GERMAN_COMMANDS.replace("--seconds", "--sekunden"))
    assert _messages(tmp_path) == ["command: `analog.sh --seconds 60` of docs/pilots/PAGE.md is missing"]


def test_changed_link_is_a_warning(tmp_path: Path):
    changed = GERMAN_COMMANDS.replace("example.com/en", "example.com/de").replace("NOTES.md", "NOTIZEN.md")
    _repo_with_commands(tmp_path, changed)
    assert _messages(tmp_path) == [
        "link: docs/NOTES.md#start of docs/pilots/PAGE.md is missing",
        "link: https://example.com/en of docs/pilots/PAGE.md is missing",
    ]


def test_command_only_in_a_newer_english_page_is_just_stale(tmp_path: Path):
    _repo_with_commands(tmp_path, GERMAN_COMMANDS)
    page = tmp_path / "docs" / "pilots" / "PAGE.md"
    page.write_text(page.read_text(encoding="utf-8") + "\nNew: `--later`.\n", encoding="utf-8")
    _git(tmp_path, "commit", "-am", "a new command")
    messages = _messages(tmp_path)
    assert len(messages) == 1
    assert "stale" in messages[0]


def test_cli_exit_codes(tmp_path: Path):
    good_dir = tmp_path / "good"
    good_hash = _make_repo(good_dir)
    _write_translation(good_dir, _good_translation(good_hash))
    ok = subprocess.run(
        [sys.executable, "-X", "utf8", str(CHECK_TRANSLATIONS_PY), "--root", str(good_dir)],
        capture_output=True,
        text=True,
    )
    assert ok.returncode == 0
    assert "0 error(s), 0 warning(s)" in ok.stdout

    bad_dir = tmp_path / "bad"
    _make_repo(bad_dir)
    _write_translation(bad_dir, _good_translation(UNKNOWN_HASH))
    bad = subprocess.run(
        [sys.executable, "-X", "utf8", str(CHECK_TRANSLATIONS_PY), "--root", str(bad_dir)],
        capture_output=True,
        text=True,
    )
    assert bad.returncode == 1
    assert "unknown commit hash" in bad.stdout
    assert "1 error(s)" in bad.stdout