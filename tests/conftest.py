# SPDX-License-Identifier: AGPL-3.0-or-later
"""No test here reaches real goggles: release/tests/no_goggles.py says how. This has to stay the first thing that runs."""
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "no_goggles", Path(__file__).resolve().parents[1] / "release" / "tests" / "no_goggles.py")
no_goggles = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(no_goggles)
no_goggles.lock()

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def no_real_goggles():
    """Every test starts with the whole lock, and leaves it whole."""
    assert no_goggles.broken() == []
    yield
    assert no_goggles.broken() == []
