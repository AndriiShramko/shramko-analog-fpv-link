# SPDX-License-Identifier: AGPL-3.0-or-later
"""The lock of no_goggles.py is on, and it reaches whatever a package starts. These fail when conftest.py does not turn it on.
Run: python -X utf8 -m pytest -q release/tests/test_no_real_goggles.py"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import no_goggles
from stand_in_adb import calls, stand_in

RELEASE = Path(__file__).resolve().parents[1]
PACKAGES = sorted(p for g in ('v0.[4-9]*', 'v0.1[0-9]*') for p in RELEASE.glob(g) if p.is_dir())
STARTS = [(p.name, f) for p in PACKAGES + [RELEASE / 'legacy-1400']
          for f in ('analog_cli.py', 'analog_menu.sh', 'analog_v04.sh', 'menu/orchestrator/analog_menu.py') if (p / f).is_file()]


def find_bash():
    """Git Bash on Windows (a bare `bash` can be WSL's), else the bash on PATH."""
    if os.name != 'nt':
        return shutil.which('bash')
    git = shutil.which('git')
    for root in (Path(git).resolve().parents[1], Path(git).resolve().parents[2]) if git else ():
        for sub in ('bin', 'usr/bin'):
            if (root / sub / 'bash.exe').is_file():
                return str(root / sub / 'bash.exe')
    return None


BASH = find_bash()


def test_the_lock_is_on():
    assert no_goggles.broken() == []
    child = subprocess.run([sys.executable, '-I', '-c', 'import os; print([os.environ.get(n) for n in %r])'
                            % ((no_goggles.NAME, *no_goggles.TAKEN_AWAY),)], capture_output=True, text=True).stdout
    assert child.strip() == repr([no_goggles.NOWHERE] + [None] * len(no_goggles.TAKEN_AWAY))


@pytest.mark.parametrize('env', [{}, {'ADB_SERVER_SOCKET': 'tcp:localhost:5037'}], ids=['without it', 'with another address'])
def test_no_test_starts_a_program_without_the_lock(tmp_path, env):
    env = dict({k: v for k, v in os.environ.items() if k != no_goggles.NAME}, **env)
    with pytest.raises(RuntimeError, match='without ADB_SERVER_SOCKET'):
        subprocess.run([sys.executable, '-c', 'open(%r, "w")' % str(tmp_path / 'ran')], env=env)
    assert not (tmp_path / 'ran').exists()


def test_the_lock_cannot_be_taken_off_for_one_test(tmp_path, monkeypatch):
    monkeypatch.delenv(no_goggles.NAME)
    with pytest.raises(RuntimeError, match='without ADB_SERVER_SOCKET'):
        subprocess.run([sys.executable, '-c', 'pass'])
    with pytest.raises(RuntimeError, match='without ADB_SERVER_SOCKET'):
        os.system('echo ran > "%s"' % (tmp_path / 'ran'))
    assert not (tmp_path / 'ran').exists()


def test_no_test_starts_a_real_goggles_link_installer(tmp_path):
    big = tmp_path / 'ShramkoGogglesLink-Setup-1.10.2.exe'
    big.write_bytes(b'MZ' + bytes(no_goggles.INSTALLER_BYTES))      # as big as a real one; it could not run anyway
    for start in ({'args': [str(big), '--cli']}, {'args': ['x', '--cli'], 'executable': str(big)}):
        with pytest.raises(RuntimeError, match='real Goggles Link installer'):
            subprocess.run(**start)
    if os.name == 'nt':
        with pytest.raises(RuntimeError, match='no test opens a file'):
            os.startfile(str(big))


@pytest.mark.parametrize('package, start', STARTS, ids=['%s %s' % s for s in STARTS])
def test_the_adb_that_a_package_starts_has_the_lock(tmp_path, package, start):
    """Also in the packages that go on to another adb when the named one does not run (v0.5 to v0.7.0, published)."""
    record, program = tmp_path / 'record', RELEASE / package / start
    adb = stand_in(tmp_path / 'adb', record)
    (tmp_path / 'tasks.txt').write_text('explorer.exe    4711 Console    1    100 K\n', encoding='utf-8')
    # v0.4 asks adb only when it changes something; the stand-in shows it no goggles
    what = {'v0.4': ['start', '--accept-risk'], 'legacy-1400': ['try', '--accept-risk']}.get(package, ['status'])
    env = dict(os.environ, SHRAMKO_ADB=str(adb), ANALOG_ADB=adb.as_posix(), PATH=str(adb.parent) + os.pathsep + os.environ['PATH'],
               ANALOG_LOCK=(tmp_path / 'lock').as_posix(), ANALOG_OUT=(tmp_path / 'out').as_posix(),
               ANALOG_PY=Path(sys.executable).as_posix(), ANALOG_RUNS=(tmp_path / 'runs').as_posix(), ANALOG_BASH=BASH or '',
               ANALOG_TEST_PINNED_ADB_SHA=hashlib.sha256(adb.read_bytes()).hexdigest(),
               ANALOG_TEST_TASKLIST=str(tmp_path / 'tasks.txt'))
    if start.endswith('.sh'):
        if BASH is None:
            pytest.skip('needs bash')
        argv = [BASH, program.as_posix(), *what]
    else:
        argv = [sys.executable, '-X', 'utf8', '-I', '-B', str(program), *what]
        if start == 'analog_cli.py':        # else the older ones write into their own folder
            argv += ['--out', str(tmp_path / 'out')]
    p = subprocess.run(argv, env=env, capture_output=True, timeout=120)
    seen = calls(record)
    assert seen, (p.stdout + p.stderr).decode('utf-8', 'replace')[-600:]
    assert {c[2] for c in seen} == {no_goggles.NOWHERE}
    assert not (RELEASE / package / 'runs').exists()


def test_no_package_has_a_way_around_the_lock():
    """adb's own options for another server, that variable, an emptied environment, or adb's server asked without adb."""
    around = re.compile(r'ADB_SERVER|ADB_VENDOR_KEYS|\b5037\b|\benv -i\b|["\']-[HPL]["\']|adb(?:\.exe)?["\']? -[HPL]\b|env=\{')
    files = [p for d in PACKAGES + [RELEASE / 'legacy-1400'] for p in d.rglob('*') if p.suffix in ('.py', '.sh', '.ps1')
             and 'source' not in p.relative_to(d).parts]
    assert len(files) > 50
    hits = [(p.relative_to(RELEASE).as_posix(), m.group()) for p in files
            for m in around.finditer(p.read_text(encoding='utf-8', errors='replace'))]
    assert hits == []
