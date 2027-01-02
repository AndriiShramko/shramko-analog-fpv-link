# SPDX-License-Identifier: AGPL-3.0-or-later
"""An adb that is named is the only one v0.11.0 uses. At every other place where it could look there is a stand-in that writes
down each call: when the named one does not run, none of them is called.
Run: python -X utf8 -m pytest -q release/tests/test_named_adb_v0110.py"""
import json
import os
import re
import subprocess
import sys

import pytest

from stand_in_adb import calls, stand_in
from test_security_reading_v0110 import BASH, PKG, am, load_cli, needs_bash  # noqa: F401

MENU = PKG / 'menu' / 'orchestrator' / 'analog_menu.py'
PLACES = ['--adb', 'ANALOG_ADB', 'SHRAMKO_ADB', 'bundled', 'Homebrew', 'PATH']


@pytest.fixture
def places(am, tmp_path, monkeypatch):      # noqa: F811
    """put(places) puts a stand-in at each of them and gives the function that looks for adb, for one --adb."""
    dg = am.deploy_goggles3
    system = os.environ['PATH']

    def put(names):
        adb = {n: str(stand_in(tmp_path / n.strip('-'), tmp_path / 'record', n)) for n in names}
        for n in ('ANALOG_ADB', 'SHRAMKO_ADB'):
            monkeypatch.setenv(n, adb.get(n, ''))
        monkeypatch.setattr(dg, 'bundled_exe', lambda name: adb.get('bundled'))
        monkeypatch.setattr(dg, 'HOMEBREW_ADB', [adb['Homebrew']] if 'Homebrew' in adb else [])
        monkeypatch.setattr(dg.sys, 'platform', 'darwin')
        monkeypatch.setenv('PATH', (str(tmp_path / 'PATH') + os.pathsep if 'PATH' in adb else '') + system)
        return lambda explicit=adb.get('--adb'): dg.find_adb(explicit, log=lambda text: None)
    return put


@pytest.mark.parametrize('place', PLACES)
def test_the_stand_in_at_every_place_is_found_and_writes_it_down(places, tmp_path, place):
    """So that an empty record in the tests below means something."""
    found = places([place])()
    assert found == ('adb' if place == 'PATH' else str(tmp_path / place.strip('-') / ('adb.exe' if os.name == 'nt' else 'adb')))
    assert [c[:2] for c in calls(tmp_path / 'record')] == [[place, ['version']]]


@pytest.mark.parametrize('how', ['is not there', 'ends with an error'])
@pytest.mark.parametrize('named', ['--adb', 'ANALOG_ADB', 'SHRAMKO_ADB'])
def test_when_the_named_adb_does_not_run_no_other_one_is_tried(places, tmp_path, monkeypatch, named, how):
    find = places([p for p in PLACES[PLACES.index(named) + 1:]])
    bad = str(tmp_path / 'none' / 'adb.exe') if how == 'is not there' else str(stand_in(tmp_path / 'bad', tmp_path / 'own', code=1))
    if named != '--adb':
        monkeypatch.setenv(named, bad)
    with pytest.raises(SystemExit, match='the adb named with %s does not run .*No other adb is tried' % named):
        find(bad if named == '--adb' else None)
    assert calls(tmp_path / 'record') == [] and len(calls(tmp_path / 'own')) == (how != 'is not there')


def test_an_empty_name_is_a_name_too(places, tmp_path):
    find = places(PLACES[1:])
    with pytest.raises(SystemExit, match='the name is empty'):
        find('')
    assert calls(tmp_path / 'record') == []


@pytest.mark.parametrize('named', ['--adb', 'ANALOG_ADB'])
@pytest.mark.parametrize('program', ['analog_cli.py', 'analog_menu.py', 'analog_menu.sh'])
def test_an_install_with_a_named_adb_that_is_not_there_stops(tmp_path, program, named):
    """The whole program, as it is started: this is the way it went wrong on 29.12.2026."""
    record, none = tmp_path / 'record', str(tmp_path / 'none' / 'adb.exe')
    other = stand_in(tmp_path / 'other', record)
    (tmp_path / 'tasks.txt').write_text('explorer.exe    4711 Console    1    100 K\n', encoding='utf-8')
    env = dict(os.environ, SHRAMKO_ADB=str(other), PATH=str(other.parent) + os.pathsep + os.environ['PATH'],
               ANALOG_TEST_TASKLIST=str(tmp_path / 'tasks.txt'), ANALOG_LOCK=str(tmp_path / 'lock'),
               ANALOG_OUT=str(tmp_path / 'out'), ANALOG_PY=sys.executable)
    argv = ['install', '--accept-risk']
    if named == '--adb':
        argv += ['--adb', none]
    else:
        env['ANALOG_ADB'] = none
    if program.endswith('.sh'):
        if BASH is None:
            pytest.skip('needs bash')
        start = [BASH, (PKG / program).as_posix()]
    else:
        start = [sys.executable, '-X', 'utf8', '-I', '-B', str(MENU if program == 'analog_menu.py' else PKG / program)]
    p = subprocess.run(start + argv, env=env, capture_output=True, timeout=120)
    text = (p.stdout + p.stderr).decode('utf-8', 'replace')
    assert p.returncode == 3 and re.search('adb (named with|does not run)', text), text[-500:]
    assert calls(record) == [], text[-500:]


def test_the_menu_says_refused_when_the_named_adb_does_not_run(am, tmp_path, capsys):       # noqa: F811
    assert am.main(['status', '--adb', str(tmp_path / 'none')]) == am.RC_REFUSED
    first, second = capsys.readouterr().out.splitlines()
    assert json.loads(first) == {'menu_fields': {'code': 'refused'}} and 'nothing was changed' in second


def test_no_file_of_the_package_names_a_folder_of_our_own_pc():
    own = re.compile(rb'[A-Za-z]:[\\/]+(dev|Users)[\\/]|/c/dev/|platform-tools[\\/]+adb', re.I)
    hits = ['%s: %s' % (p.relative_to(PKG).as_posix(), m.group().decode()) for p in sorted(PKG.rglob('*')) if p.is_file()
            and '__pycache__' not in p.parts for m in own.finditer(p.read_bytes())]
    assert [h for h in hits if not h.startswith('analog_menu.ps1: ')] == []     # its own checked download
