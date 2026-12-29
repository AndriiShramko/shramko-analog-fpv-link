# SPDX-License-Identifier: AGPL-3.0-or-later
"""The first build of `zig cc` also builds the compiler's libraries. It takes minutes; T0 has to wait for it."""
import importlib.util
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIRST_BUILD_S = 600  # measured on a busy PC, 2026-12-29


def _t0_with_slow_compiler(monkeypatch):
    """run_t0_offline with a stand-in compiler: the only one present, and FIRST_BUILD_S slow."""
    spec = importlib.util.spec_from_file_location("t0", os.path.join(ROOT, "tester", "run_t0_offline.py"))
    t0 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(t0)

    def slow(cmd, timeout=None, **kw):
        if timeout is not None and timeout < FIRST_BUILD_S:
            raise subprocess.TimeoutExpired(cmd, timeout)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(t0.subprocess, "run", slow)
    monkeypatch.setattr(t0.shutil, "which", lambda name: None)
    return t0


def test_slow_first_build_is_not_no_compiler(monkeypatch):
    t0 = _t0_with_slow_compiler(monkeypatch)
    assert t0.find_compiler() is not None


def test_slow_first_build_of_the_decoder_is_waited_for(monkeypatch, tmp_path):
    t0 = _t0_with_slow_compiler(monkeypatch)
    assert t0.build_decode_data(["zig", "cc"], str(tmp_path)) is not None
