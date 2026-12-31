# SPDX-License-Identifier: AGPL-3.0-or-later
"""T0 looks for a C compiler with a trial build. gcc refuses to write the result over its own source."""
import importlib.util
import os
import subprocess
import tempfile
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.mark.parametrize("system", ["posix", "nt"])
def test_compiler_is_found_and_nothing_is_left_behind(monkeypatch, tmp_path, system):
    spec = importlib.util.spec_from_file_location("t0", os.path.join(ROOT, "tester", "run_t0_offline.py"))
    t0 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(t0)
    builds = []

    def like_gcc(cmd, **kw):
        out, source = cmd[cmd.index("-o") + 1], cmd[-1]
        assert os.path.isfile(source)
        builds.append((source, out))
        if os.path.abspath(source) == os.path.abspath(out):
            return subprocess.CompletedProcess(cmd, 1, b"", b"input file is the same as output file")
        with open(out, "wb") as f:
            f.write(b"result")
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(t0.subprocess, "run", like_gcc)
    # Only this script sees the other system's name; tempfile and pytest keep the real one.
    monkeypatch.setattr(t0, "os", types.SimpleNamespace(name=system, path=os.path))

    assert t0.find_compiler() is not None
    assert builds, "the stand-in compiler was never asked"
    assert os.listdir(tmp_path) == []
