# SPDX-License-Identifier: AGPL-3.0-or-later
"""The lock of release/tests/no_goggles.py is on here too. This fails when conftest.py does not turn it on."""
import os
import subprocess
import sys

import pytest


def test_the_lock_is_on():
    assert os.environ.get("ADB_SERVER_SOCKET") == "tcp:192.0.2.1:5037" and getattr(sys, "_no_goggles", None)
    env = {k: v for k, v in os.environ.items() if k != "ADB_SERVER_SOCKET"}
    with pytest.raises(RuntimeError, match="without ADB_SERVER_SOCKET"):
        subprocess.run([sys.executable, "-c", "pass"], env=env)
