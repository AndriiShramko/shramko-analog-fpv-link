# -*- coding: utf-8 -*-
"""The sha256sum command the puller builds must pass its own read-only guard.

Regression: it used to end with `|| echo none`, and the guard rejected the `echo`
token, so a real run always aborted before pulling anything.
"""

import importlib.util
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "fetch_sparrow2", os.path.join(REPO, "tools", "fetch_sparrow2", "fetch_sparrow2.py")
)
fs2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fs2)


def test_default_targets_hash_cmd_passes_guard():
    fs2._guard(fs2.hash_cmd(fs2.DEFAULT_TARGETS))


def test_guard_rejects_writes():
    for bad in ("rm -rf /vendor", "reboot", "mount -o remount,rw /vendor"):
        try:
            fs2._guard(bad)
        except SystemExit:
            continue
        raise AssertionError(f"guard accepted a write command: {bad!r}")


if __name__ == "__main__":
    test_default_targets_hash_cmd_passes_guard()
    test_guard_rejects_writes()
    print("OK")
