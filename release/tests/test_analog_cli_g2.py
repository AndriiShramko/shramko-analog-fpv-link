# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks of release/v0.6.0/models/g2/analog_cli_g2.py and g2_pipeline.sh (no Goggles 2): every way out
prints one JSON line, bad input still answers, and stop/end remove everything start wrote.
Run: python -X utf8 -m pytest -q release/tests/test_analog_cli_g2.py"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[1] / 'v0.6.0' / 'models' / 'g2'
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


# ---------------------------------------------------------------------------- contract / envelope

def test_try_needs_risk(pkg, tmp_path):
    rc, o = run(pkg, 'try', '--lock', str(tmp_path / 'lock'))
    assert rc == 2 and o['code'] == 'needs_risk' and o['ok'] is False
    assert o['protocol'] == 'menu-cli/1' and o['version'] == 'v0.6.0-alpha' and o['model'] == 'e3t_zv900'
    assert o['message'] == o['text']        # the dispatcher reads `message`


def test_json_refused_unknown_verb(pkg):
    # An unknown verb must answer with one JSON line (code refused), never a bare exit 64.
    r = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(pkg / CLI), 'frobnicate', '--json'],
                       capture_output=True, text=True, timeout=60)
    o = json.loads(r.stdout.strip().splitlines()[-1])
    assert r.returncode == 3 and o['code'] == 'refused' and 'unknown verb' in o['text'] and o['model'] == 'e3t_zv900'


def test_json_refused_bad_channel(pkg):
    # Bad --channel is a JSON refused, not exit 64 with nothing (the dispatcher passes --channel as free text).
    r = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(pkg / CLI), 'try', '--accept-risk',
                        '--channel', 'R9', '--json'], capture_output=True, text=True, timeout=60)
    o = json.loads(r.stdout.strip().splitlines()[-1])
    assert r.returncode == 3 and o['code'] == 'refused' and 'channel' in o['text']


@pytest.mark.parametrize('verb', ['install', 'remove', 'boot-off', 'boot-on'])
def test_refused_permanent_verbs(pkg, tmp_path, fake_adb, verb):
    # Permanent (survives-reboot) mode is deferred: refuse, nothing changed, and adb is never called.
    log = tmp_path / 'adb.log'
    rc, o = run(pkg, verb, '--accept-risk', '--adb', fake_adb, '--lock', str(tmp_path / 'lock'),
                env=base_env({'FAKE_ADB_LOG': str(log)}))
    assert rc == 3 and o['code'] == 'refused' and 'permanent' in o['text'] and o['state'] is None
    assert not log.exists()     # refused before any device work


@pytest.mark.parametrize('verb', ['usb-off', 'usb-on', 'pause', 'resume'])
def test_refused_other_verbs(pkg, tmp_path, verb):
    rc, o = run(pkg, verb, '--accept-risk', '--lock', str(tmp_path / 'lock'))
    assert rc == 3 and o['code'] == 'refused' and 'Try mode only' in o['text'] and o['state'] is None


def test_tampered_file_refuses(pkg, tmp_path):
    (pkg / 'README.md').write_text('changed', encoding='utf-8')
    rc, o = run(pkg, 'status', '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'run'))
    assert rc == 3 and o['code'] == 'tampered' and 'README.md' in o['text']
    assert not (tmp_path / 'lock').exists()


def test_unlisted_code_refuses(pkg, tmp_path):
    (pkg / 'source' / 'opendji' / 'evil.com').write_text('x', encoding='utf-8')   # .com is now in CODE_SUFFIXES
    rc, o = run(pkg, 'status', '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'run'))
    assert rc == 3 and o['code'] == 'tampered' and 'evil.com' in o['text']


def test_busy_lock(pkg, tmp_path):
    lock = tmp_path / 'lock'
    lock.mkdir()
    (lock / 'owner').write_text('someone else', encoding='utf-8')
    rc, o = run(pkg, 'status', '--lock', str(lock), '--out', str(tmp_path / 'run'))
    assert rc == 3 and o['code'] == 'busy' and 'someone else' in o['text']
    assert (lock / 'owner').exists()


def test_no_adb_refuses_and_frees_lock(pkg, tmp_path):
    lock = tmp_path / 'lock'
    rc, o = run(pkg, 'status', '--adb', str(tmp_path / 'no-adb.exe'), '--lock', str(lock),
                '--out', str(tmp_path / 'run'), env=base_env())
    assert rc == 3 and o['code'] == 'refused' and 'adb does not run' in o['text']
    assert not lock.exists()
    assert json.loads((tmp_path / 'run' / 'result.json').read_text(encoding='utf-8'))['code'] == 'refused'


def test_empty_adb_needs_root(pkg, tmp_path, fake_adb):
    rc, o = run(pkg, 'status', '--adb', fake_adb, '--lock', str(tmp_path / 'lock'),
                env=base_env({'FAKE_ADB_EMPTY': '1'}))
    assert rc == 3 and o['code'] == 'refused' and o['state'] == 'needs_root' and 'OpenG2' in o['text']


def test_not_goggles2_exact_match(pkg, tmp_path, fake_adb):
    # e3t_zv900x must NOT pass (the check is exact, not a substring).
    for dev in ('e3t_zv902', 'e3t_zv900x', 'xe3t_zv900'):
        rc, o = run(pkg, 'status', '--adb', fake_adb, '--lock', str(tmp_path / ('lock-' + dev)),
                    env=base_env({'FAKE_ADB_DEVICE': dev}))
        assert rc == 3 and o['code'] == 'not_goggles2', dev


def test_not_root_needs_root(pkg, tmp_path, fake_adb):
    rc, o = run(pkg, 'status', '--adb', fake_adb, '--lock', str(tmp_path / 'lock'),
                env=base_env({'FAKE_ADB_UID': '2000'}))
    assert rc == 3 and o['code'] == 'refused' and o['state'] == 'needs_root' and 'not root' in o['text']


def test_no_service_mode_accepted(pkg, tmp_path, fake_adb):
    rc, o = run(pkg, 'status', '--no-service-mode', '--adb', fake_adb, '--lock', str(tmp_path / 'lock'),
                env=base_env({'FAKE_ADB_UID': '2000'}))
    assert rc == 3 and o['code'] == 'refused' and o['state'] == 'needs_root'


def test_bash_must_be_absolute(pkg, tmp_path, fake_adb):
    # A relative --bash (which could resolve from the cwd, models/g2) is rejected: bash is taken by absolute path only.
    rc, o = run(pkg, 'end', '--accept-risk', '--adb', fake_adb, '--bash', 'bash',
                '--lock', str(tmp_path / 'lock'), env=base_env())
    assert rc == 3 and o['code'] == 'refused' and o['state'] == 'needs_bash'


def test_lock_held_by_dispatcher(pkg, tmp_path, fake_adb):
    lock = tmp_path / 'lock'
    lock.mkdir()
    (lock / 'owner').write_text('dispatcher', encoding='utf-8')
    args = ['status', '--adb', fake_adb, '--lock', str(lock)]
    if BASH:
        args += ['--bash', BASH]
    rc, o = run(pkg, *args, env=base_env({'ANALOG_LOCK_HELD': '1'}))
    assert o['code'] != 'busy'
    assert (lock / 'owner').read_text(encoding='utf-8') == 'dispatcher'   # untouched: the dispatcher still owns it


def test_dispatcher_keys_tolerated(pkg, tmp_path, fake_adb):
    args = ['status', '--adb', fake_adb, '--no-service-mode', '--ggl-setup', 'x.exe',
            '--serial', 'G2FAKE123', '--expect-device', 'G2FAKE123', '--expect-incremental', '19109',
            '--some-future-flag', 'v', '--lock', str(tmp_path / 'lock')]
    if BASH:
        args += ['--bash', BASH]
    rc, o = run(pkg, *args, env=base_env({'FAKE_ADB_SERIAL': 'G2FAKE123'}))
    assert rc != 64 and o['code'] != 'busy' and o['model'] == 'e3t_zv900'


def test_try_missing_bins(pkg, tmp_path, fake_adb):
    rc, o = run(pkg, 'try', '--accept-risk', '--adb', fake_adb, '--lock', str(tmp_path / 'lock'),
                '--out', str(tmp_path / 'run'), env=base_env())
    assert rc == 3 and o['code'] == 'refused' and o['state'] == 'needs_build'
    assert 'not built' in o['text'] and 'build.sh' in o['text']


def test_try_corrupt_bin(pkg, tmp_path, fake_adb):
    # A built binary that does not match bin/SHA256SUMS.txt -> refused needs_build (not called "tampered").
    _fake_bins(pkg)
    (pkg / 'bin' / 'pigeon_adb').write_bytes(b'corrupt')
    rc, o = run(pkg, 'try', '--accept-risk', '--adb', fake_adb, '--lock', str(tmp_path / 'lock'),
                '--out', str(tmp_path / 'run'), env=base_env())
    assert rc == 3 and o['code'] == 'refused' and o['state'] == 'needs_build' and 'tampered' not in o['text']


@pytest.mark.skipif(BASH is None, reason='needs bash for g2_pipeline.sh')
def test_try_bins_present_needs_die_bringup(pkg, tmp_path, fake_adb):
    _fake_bins(pkg)
    rc, o = run(pkg, 'try', '--accept-risk', '--adb', fake_adb, '--bash', BASH,
                '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'run'), env=base_env())
    assert rc == 3 and o['code'] == 'refused' and o['state'] == 'needs_die_bringup' and 'OpenDJI' in o['text']


@pytest.mark.skipif(BASH is None, reason='needs bash for g2_pipeline.sh')
def test_status_happy_path(pkg, tmp_path, fake_adb):
    rc, o = run(pkg, 'status', '--adb', fake_adb, '--bash', BASH,
                '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'run'), env=base_env())
    assert rc == 0 and o['ok'] is True and o['code'] == 'done'
    assert o['state'] == 'not_installed' and o['stock_now'] is True and o['firmware'] == '19109'


@pytest.mark.skipif(BASH is None, reason='needs bash for g2_pipeline.sh')
def test_end_removes_every_file(pkg, tmp_path, fake_adb):
    # end must delete everything Try writes on /data (the report flagged sdr-canvas.shm left on flash).
    log = tmp_path / 'adb.log'
    rc, o = run(pkg, 'end', '--accept-risk', '--adb', fake_adb, '--bash', BASH,
                '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'run'),
                env=base_env({'FAKE_ADB_LOG': str(log)}))
    assert rc == 0 and o['code'] == 'done' and o['stock_now'] is True
    seen = log.read_text(encoding='utf-8')
    assert 'rm -f /data/local/tmp/odji/sdr-canvas.shm' in seen
    assert 'rm -f /data/local/tmp/odji/mods/mod_sdr_view.so' in seen
    assert 'rm -f /data/local/tmp/pigeon_adb' in seen            # the two helpers go in one rm line
    assert '/data/local/tmp/pigeon_sdr_daemon' in seen


@pytest.mark.skipif(BASH is None, reason='needs bash for g2_pipeline.sh')
def test_end_stops_streamer_when_die_present(pkg, tmp_path, fake_adb):
    # With the die on USB and pigeon_adb present, end must stop the on-die streamer (the -x->-f fix).
    _fake_bins(pkg)
    log = tmp_path / 'adb.log'
    rc, o = run(pkg, 'end', '--accept-risk', '--adb', fake_adb, '--bash', BASH,
                '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'run'),
                env=base_env({'FAKE_ADB_LOG': str(log), 'FAKE_ADB_DIE': '1'}))
    assert rc == 0 and 'pigeon_stop' in log.read_text(encoding='utf-8')     # streamer stop ran


@pytest.mark.skipif(BASH is None, reason='needs bash for g2_pipeline.sh')
def test_pipeline_ignores_env_dirs(tmp_path, fake_adb):
    # g2_pipeline.sh must pin the on-goggles paths, not take STAGE_DIR/ODJI_DIR from a hostile environment.
    log = tmp_path / 'adb.log'
    (tmp_path / 'bin').mkdir()
    for n in ('pigeon_adb', 'pigeon_sdr_daemon', 'pigeon_iq_tx', 'libodji_loader.so', 'mod_display_hook.so'):
        (tmp_path / 'bin' / n).write_bytes(b'x')
    env = base_env({'ADB_BIN': fake_adb, 'SERIAL': 'G2FAKE123', 'G2_BIN': str(tmp_path / 'bin'),
                    'FAKE_ADB_LOG': str(log), 'STAGE_DIR': '/evil', 'ODJI_DIR': '/evil/odji',
                    'MSYS_NO_PATHCONV': '1', 'MSYS2_ARG_CONV_EXCL': '*'})
    subprocess.run([BASH, str(PKG / 'g2_pipeline.sh'), 'stop'], capture_output=True, text=True, timeout=120, env=env)
    seen = log.read_text(encoding='utf-8')
    assert '/data/local/tmp/odji' in seen and '/evil' not in seen


def test_sums_cover_every_file():
    listed = {ln.split()[1].lstrip('*') for ln in (PKG / 'SHA256SUMS.txt').read_text(encoding='utf-8').splitlines()
              if ln.strip() and not ln.lstrip().startswith('#')}
    files = {str(p.relative_to(PKG)).replace('\\', '/') for p in PKG.rglob('*') if p.is_file()
             and p.name != 'SHA256SUMS.txt' and 'runs' not in p.parts and 'bin' not in p.parts
             and '__pycache__' not in p.parts}
    assert files == listed

# ---------------------------------------------------------------------------- the binaries this release ships
SHIPPED_BINS = ('pigeon_adb', 'pigeon_sdr_daemon', 'pigeon_iq_tx',
                'libodji_loader.so', 'mod_display_hook.so', 'mod_sdr_view.so', 'mod_g2_video0.so')


def test_shipped_bins_are_listed_and_match():
    # The release ships bin/ built by build.sh (NDK r26d + Arm GNU Toolchain 15.2.rel1, twice, byte-identical).
    import hashlib
    sums = {}
    for ln in (PKG / 'bin' / 'SHA256SUMS.txt').read_text(encoding='utf-8').splitlines():
        h, n = ln.split()
        sums[n.lstrip('*')] = h
    assert set(sums) == set(SHIPPED_BINS)
    for n, h in sums.items():
        b = (PKG / 'bin' / n).read_bytes()
        assert b[:4] == b'\x7fELF', n
        assert hashlib.sha256(b).hexdigest() == h, n


@pytest.mark.skipif(BASH is None, reason='needs bash for g2_pipeline.sh')
def test_try_with_shipped_bins_reaches_die_bringup(tmp_path, fake_adb):
    # With the real bin/ the module gets past needs_build and stops at OpenDJI's own bring-up check.
    dst = tmp_path / 'g2real'
    shutil.copytree(PKG, dst, ignore=shutil.ignore_patterns('runs', '__pycache__'))
    rc, o = run(dst, 'try', '--accept-risk', '--adb', fake_adb, '--bash', BASH,
                '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'run'), env=base_env())
    assert rc == 3 and o['code'] == 'refused' and o['state'] == 'needs_die_bringup'
