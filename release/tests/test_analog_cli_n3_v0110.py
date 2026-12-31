# SPDX-License-Identifier: AGPL-3.0-or-later
"""The offline checks of the N3 module (test_analog_cli_n3.py, written for v0.6.0) on the module of v0.11.0, with an adb that answers
what an owner read on a real DJI Goggles N3 (issue #73, 29.12.2026): dji.prop.external_version 01.00.09.00 and
ro.build.version.incremental 29024. Up to v0.7.0 the stand-in gave the build number as 01.00.0900, which no goggles do, so nothing
showed that the module refused every real N3.
Run: python -X utf8 -m pytest -q release/tests/test_analog_cli_n3_v0110.py"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import test_analog_cli_n3 as old
from test_analog_cli_n3 import _make_built, _run, _run_mod, adb, log_lines, writes_in  # noqa: F401

PACKAGE = Path(__file__).resolve().parents[1] / 'v0.11.0'
OLD_ANSWER = "        print('[ro.build.version.incremental]: [%s]' % os.environ.get('FAKE_FW', '01.00.0900')); sys.exit(0)\n"
# FAKE_FW empty: goggles without that property. FAKE_PART: some part of the goggles with a version of its own.
OWNERS_ANSWER = """        fw, part = os.environ.get('FAKE_FW', '01.00.09.00'), os.environ.get('FAKE_PART')
        print('[ro.build.version.release]: [10]' + ('\\n[ro.dji.part.version]: [%s]' % part if part else ''))
        print('\\n'.join((['[dji.prop.external_version]: [%s]' % fw] if fw else [])
                        + ['[ro.build.version.incremental]: [%s]' % os.environ.get('FAKE_BUILD', '29024')])); sys.exit(0)
"""


@pytest.fixture(autouse=True)
def this_version(monkeypatch):
    assert old.FAKE_ADB.count(OLD_ANSWER) == 1
    monkeypatch.setattr(old, 'FAKE_ADB', old.FAKE_ADB.replace(OLD_ANSWER, OWNERS_ANSWER))
    monkeypatch.setattr(old, 'PKG', PACKAGE / 'models/n3')
    monkeypatch.setattr(old, 'CLI', PACKAGE / 'models/n3/analog_cli_n3.py')
    monkeypatch.setattr(old, 'MENU_DIR', PACKAGE / 'models/n3/source/mods/mods/analog-menu')
    monkeypatch.setattr(old, 'STAGED', tuple(p.replace('tmp/s2_', 'tmp/odji/s2_') for p in old.STAGED))    # since v0.7.0


# every check of the older file, but for the ones written anew below
globals().update({k: v for k, v in vars(old).items() if k.startswith('test_') and k not in (
    'test_wrong_firmware_refuses', 'test_expect_incremental_mismatch', 'test_status_payload_absent', 'test_try_then_end_roundtrip')})


def test_try_then_end_roundtrip(adb, tmp_path):      # noqa: F811
    mod = _make_built(tmp_path)
    assert _run_mod(mod, ['try', '--accept-risk'], adb, tmp_path)[0] == 0
    old.clear_log(tmp_path)
    rc, o = _run_mod(mod, ['end', '--accept-risk'], adb, tmp_path)
    assert (rc, o['ok'], o['was_running'], o['state'], o['stock_now']) == (0, True, True, 'not_installed', True)
    said = '\n'.join(log_lines(tmp_path))
    assert 's2_rf_switch.sh revert' in said and 'rm -rf /data/local/tmp/odji' in said       # the radio, then all of the payload


def test_status_payload_absent(adb, tmp_path):      # noqa: F811
    rc, o = _run(['status'], adb, tmp_path)
    assert rc == 0 and o['ok'] is True and o['n3']['ready'] is False and o['n3']['reason'] == 'payload_not_built'
    assert o['state'] == 'not_installed' and o['stock_now'] is True and o['firmware'] == '01.00.09.00'
    assert writes_in(log_lines(tmp_path)) == []


@pytest.mark.parametrize('firmware', ['01.00.1300', '01.00.1500', '01.00.15.00', '01.00.06.00', '01.00.090.0', '1.0.9.0',
                                      '01.00.09.00.01', '010009.00', '01.00.0900-test'])
@pytest.mark.parametrize('verb', ['status', 'try', 'end'])
def test_no_other_firmware_is_taken(adb, tmp_path, firmware, verb):      # noqa: F811
    # a part of the goggles that has 01.00.0900 as its own version does not make them pass
    rc, o = _run([verb, '--accept-risk'], adb, tmp_path, {'FAKE_FW': firmware, 'FAKE_PART': '01.00.0900'})
    assert rc == 3 and o['n3']['reason'] == 'wrong_firmware' and firmware in o['text']
    assert writes_in(log_lines(tmp_path)) == []


@pytest.mark.parametrize('build', [[], ['--expect-incremental', '29024']], ids=['by hand', 'by Goggles Link'])
@pytest.mark.parametrize('says', [{}, {'FAKE_FW': '01.00.0900'}, {'FAKE_FW': '', 'FAKE_PART': '01.00.0900'}],
                         ids=["an owner's N3", 'without the last dot', 'in another property'])
def test_the_firmware_an_owner_reported_is_taken(adb, tmp_path, says, build):      # noqa: F811
    mod = _make_built(tmp_path)
    for verb in ('status', 'try', 'end'):
        rc, o = _run_mod(mod, [verb, '--accept-risk', *build], adb, tmp_path, says)
        assert (rc, o['ok']) == (0, True), (verb, o['text'])
        assert o['firmware'] == (says.get('FAKE_FW', '01.00.09.00') or '01.00.0900')


@pytest.mark.parametrize('build', ['32055', '1000900', '29025', '2902'])
def test_expect_incremental_is_the_build_number(adb, tmp_path, build):      # noqa: F811
    rc, o = _run(['try', '--accept-risk', '--expect-incremental', build], adb, tmp_path)
    assert rc == 3 and o['code'] == 'wrong_device' and 'build 29024, not the expected %s' % build in o['text']
    assert writes_in(log_lines(tmp_path)) == []


def test_the_whole_package_works_as_goggles_link_calls_it(adb, tmp_path):      # noqa: F811
    """analog_cli.py of the package, with its own sums and the shipped programs, and --expect-incremental as Goggles Link sends it."""
    (tmp_path / 'tasks.txt').write_text('explorer.exe    4711 Console    1    100 K\n', encoding='utf-8')
    env = dict(os.environ, FAKE_ADB_LOG=str(tmp_path / 'adb.log'), FAKE_ADB_STATE=str(tmp_path),
               ANALOG_TEST_TASKLIST=str(tmp_path / 'tasks.txt'))
    for verb in ('status', 'try', 'end', 'status'):
        r = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(PACKAGE / 'analog_cli.py'), verb, '--json', '--accept-risk',
                            '--adb', str(adb), '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'run'),
                            '--expect-incremental', '29024'], env=env, capture_output=True, encoding='utf-8', timeout=120)
        o = json.loads(r.stdout.strip().splitlines()[-1])
        assert (r.returncode, o['ok'], o['model']) == (0, True, 'e3t_zv300'), (verb, o['text'])
