# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks of the machine-readable `g2` readiness object in release/v0.6.1/models/g2/analog_cli_g2.py
(no Goggles 2). Parity with the N3 module's `n3` object: Goggles Link reads result['g2'].ready / .reason / .needs
to drive one guided flow across models instead of parsing prose. The blocker steps (root ADB, Pigeon die
bring-up) report automatable_by_us=False with the official upstream tool, which is the nearest in-rules path
(see docs/one-button.md). release/v0.6.0 is the frozen published package and keeps its own test
(test_analog_cli_g2.py); this file targets the v0.6.1 copy only.
Run: python -X utf8 -m pytest -q release/tests/test_g2_object_v061.py"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[1] / 'v0.6.1' / 'models' / 'g2'
CLI = 'analog_cli_g2.py'
BASH = shutil.which('bash')     # an absolute path, or None (then the pipeline tests skip)


def run(pkg, *args, env=None):
    r = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(pkg / CLI), *args, '--json'],
                       capture_output=True, text=True, timeout=120, env=env)
    last = r.stdout.strip().splitlines()[-1]
    return r.returncode, json.loads(last)


@pytest.fixture
def pkg(tmp_path):
    dst = tmp_path / 'g2'
    shutil.copytree(PKG, dst, ignore=shutil.ignore_patterns('runs', '__pycache__', 'bin'))
    return dst


# A fake adb: a rooted Goggles 2 that answers the pipeline harmlessly. It logs every call to FAKE_ADB_LOG, reports a
# Pigeon die on USB only with FAKE_ADB_DIE, and the status reads come back stock.
FAKE_ADB = r'''
import os, sys
a = sys.argv[1:]
if a[:1] == ['-s']:
    a = a[2:]
log = os.environ.get('FAKE_ADB_LOG')
if log:
    with open(log, 'a', encoding='utf-8') as f:
        f.write(' '.join(a) + '\n')
if a[:1] == ['devices']:
    print('List of devices attached')
    if not os.environ.get('FAKE_ADB_EMPTY'):
        print(os.environ.get('FAKE_ADB_SERIAL', 'G2FAKE123') + '\tdevice')
    sys.exit(0)
full = ' '.join(a)      # a multiline adb shell cmd can be split across argv by the .cmd wrapper; match the join
if 'ro.product.device' in full:
    print(os.environ.get('FAKE_ADB_DEVICE', 'e3t_zv900'))
elif 'id -u' in full:
    print(os.environ.get('FAKE_ADB_UID', '0'))
elif 'ro.build.version.incremental' in full:
    print(os.environ.get('FAKE_ADB_INC', '19109'))
elif '/sys/bus/usb/devices' in full or 'idVendor' in full or 'bInterfaceClass' in full:
    if os.environ.get('FAKE_ADB_DIE'):
        print('/dev/bus/usb/001/002')       # a (fake) Pigeon die on USB
else:
    print('(none)')
sys.exit(0)
'''


@pytest.fixture
def fake_adb(tmp_path):
    py = tmp_path / 'fake_adb.py'
    py.write_text(FAKE_ADB, encoding='utf-8')
    cmd = tmp_path / 'adb.cmd'
    cmd.write_text('@"%s" -X utf8 -I "%s" %%*\n' % (sys.executable, py), encoding='ascii')
    return str(cmd)


def base_env(extra=None):
    env = dict(os.environ)
    env.pop('ANALOG_ADB', None)
    if extra:
        env.update(extra)
    return env


def _fake_bins(pkg):
    import hashlib
    bind = pkg / 'bin'
    bind.mkdir()
    names = ['pigeon_adb', 'pigeon_sdr_daemon', 'pigeon_iq_tx',
             'libodji_loader.so', 'mod_display_hook.so', 'mod_sdr_view.so', 'mod_g2_video0.so']
    lines = []
    for n in names:
        (bind / n).write_bytes(n.encode())
        lines.append('%s  %s' % (hashlib.sha256(n.encode()).hexdigest(), n))
    (bind / 'SHA256SUMS.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')


# -------------------------------------------- the machine-readable `g2` readiness object (one-button hand-off to GL)

def test_g2_object_always_present(pkg, tmp_path):
    rc, o = run(pkg, 'try', '--accept-risk', '--channel', 'ZZ', '--lock', str(tmp_path / 'lock'))
    assert rc == 3 and o['g2']['reason'] == 'bad_arguments' and o['g2']['ready'] is False


def test_g2_needs_root_adb_no_device(pkg, tmp_path, fake_adb):
    rc, o = run(pkg, 'status', '--adb', fake_adb, '--lock', str(tmp_path / 'lock'),
                env=base_env({'FAKE_ADB_EMPTY': '1'}))
    g = o['g2']
    assert g['ready'] is False and g['reason'] == 'needs_root_adb'
    assert g['needs']['what'] == 'root_adb' and g['needs']['automatable_by_us'] is False
    assert g['needs']['official_tool'] == 'OpenG2' and g['needs']['official_tool_url'].endswith('OpenG2')


def test_g2_needs_root_adb_not_root(pkg, tmp_path, fake_adb):
    rc, o = run(pkg, 'status', '--adb', fake_adb, '--lock', str(tmp_path / 'lock'),
                env=base_env({'FAKE_ADB_UID': '2000'}))
    assert o['g2']['reason'] == 'needs_root_adb' and o['g2']['needs']['official_tool'] == 'OpenG2'


def test_g2_payload_not_built(pkg, tmp_path, fake_adb):
    rc, o = run(pkg, 'try', '--accept-risk', '--adb', fake_adb, '--lock', str(tmp_path / 'lock'),
                env=base_env())
    assert o['g2']['reason'] == 'payload_not_built' and o['g2']['needs'] is None
    assert o['g2']['product'] == 'e3t_zv900'          # model was read before the bins check


@pytest.mark.skipif(BASH is None, reason='needs bash for g2_pipeline.sh')
def test_g2_needs_die_bringup(pkg, tmp_path, fake_adb):
    _fake_bins(pkg)
    rc, o = run(pkg, 'try', '--accept-risk', '--adb', fake_adb, '--bash', BASH,
                '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'run'), env=base_env())
    g = o['g2']
    assert g['reason'] == 'needs_die_bringup' and g['needs']['what'] == 'die_bringup'
    assert g['needs']['automatable_by_us'] is False and g['needs']['official_tool'] == 'OpenDJI'


@pytest.mark.parametrize('verb', ['install', 'remove', 'boot-off', 'boot-on'])
def test_g2_perm_not_shipped(pkg, tmp_path, verb):
    rc, o = run(pkg, verb, '--accept-risk', '--lock', str(tmp_path / 'lock'))
    assert rc == 3 and o['g2']['reason'] == 'perm_not_shipped'


@pytest.mark.parametrize('verb', ['usb-off', 'usb-on', 'pause', 'resume'])
def test_g2_verb_not_in_g2(pkg, tmp_path, verb):
    rc, o = run(pkg, verb, '--accept-risk', '--lock', str(tmp_path / 'lock'))
    assert rc == 3 and o['g2']['reason'] == 'verb_not_in_g2_v0_6_0'


@pytest.mark.skipif(BASH is None, reason='needs bash for g2_pipeline.sh')
def test_g2_stock_ready_false_on_status(pkg, tmp_path, fake_adb):
    rc, o = run(pkg, 'status', '--adb', fake_adb, '--bash', BASH,
                '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'run'), env=base_env())
    assert o['g2']['ready'] is False and o['g2']['reason'] == 'stock' and o['g2']['product'] == 'e3t_zv900'
