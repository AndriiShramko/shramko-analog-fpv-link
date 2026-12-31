# -*- coding: utf-8 -*-
"""The overload report scripts must print plain text that survives a Windows
redirect (`python script.py > result.txt`), i.e. run under a legacy code page
without PYTHONUTF8. Issue #373."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
REPORT_DIR = REPO / "docs" / "reports" / "32-iq-collapse"
SCRIPTS = ["adc_tap.py", "overload_flag.py", "reproduce_table.py", "collapse_model.py"]


@pytest.mark.parametrize("encoding", ["cp1252", "cp1250"])
@pytest.mark.parametrize("script", SCRIPTS)
def test_report_script_prints_under_legacy_code_page(script, encoding):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = encoding
    env.pop("PYTHONUTF8", None)
    # Do not use -I here: it ignores PYTHONIOENCODING and would hide the problem.
    proc = subprocess.run(
        [sys.executable, script],
        cwd=REPORT_DIR,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
    )
    assert proc.returncode == 0, "exit %d under %s: %s" % (
        proc.returncode, encoding, proc.stderr.strip().splitlines()[-1:])
