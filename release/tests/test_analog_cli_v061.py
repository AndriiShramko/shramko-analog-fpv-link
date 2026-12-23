# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks of release/v0.6.1/analog_cli.py (no goggles): every way out prints one JSON line and changes
nothing. Run: python -X utf8 -m pytest -q release/tests/test_analog_cli_v061.py"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[1] / 'v0.6.1'


def run(pkg, *args, env=None):
    r = subprocess.run([sys.executable, '-X', 'utf8', str(pkg / 'analog_cli.py'), *args, '--json'],
                       capture_output=True, text=True, timeout=60, env=env)
    last = r.stdout.strip().splitlines()[-1]
    return r.returncode, json.loads(last)


@pytest.fixture
def pkg(tmp_path):
    dst = tmp_path / 'v0.6.1'
    shutil.copytree(PKG, dst, ignore=shutil.ignore_patterns('runs', '__pycache__'))
    return dst


def test_write_needs_risk(pkg, tmp_path):
    rc, o = run(pkg, 'install', '--lock', str(tmp_path / 'lock'))
    assert rc == 2 and o['code'] == 'needs_risk' and o['ok'] is False and o['protocol'] == 'menu-cli/1'


def test_tampered_file_refuses(pkg, tmp_path):
    (pkg / 'README.md').write_text('changed', encoding='utf-8')
    rc, o = run(pkg, 'status', '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'run'))
    assert rc == 3 and o['code'] == 'tampered' and 'README.md' in o['text']
    assert not (tmp_path / 'lock').exists()


def test_tampered_bundle_refuses(pkg, tmp_path):
    z = pkg / 'menu/goggles-mods/dist-tinkerglass/tinkerglass-0.5.0-dev-90f9dfc-shramko1.zip'
    z.write_bytes(z.read_bytes() + b'x')
    rc, o = run(pkg, 'status', '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'run'))
    assert rc == 3 and o['code'] == 'tampered'


def test_busy_lock(pkg, tmp_path):
    lock = tmp_path / 'lock'
    lock.mkdir()
    (lock / 'owner').write_text('someone else', encoding='utf-8')
    rc, o = run(pkg, 'status', '--lock', str(lock), '--out', str(tmp_path / 'run'))
    assert rc == 3 and o['code'] == 'busy' and 'someone else' in o['text']
    assert (lock / 'owner').exists()        # never takes over or deletes another session's lock


def test_no_adb_refuses_and_frees_lock(pkg, tmp_path):
    lock = tmp_path / 'lock'
    rc, o = run(pkg, 'status', '--adb', str(tmp_path / 'no-adb.exe'), '--lock', str(lock),
                '--out', str(tmp_path / 'run'))
    assert rc == 3 and o['code'] == 'refused' and 'adb does not run' in o['text']
    assert not lock.exists()
    assert json.loads((tmp_path / 'run' / 'result.json').read_text(encoding='utf-8'))['code'] == 'refused'


def test_sums_cover_every_file():
    listed = {ln.split()[1].lstrip('*') for ln in (PKG / 'SHA256SUMS.txt').read_text(encoding='utf-8').splitlines()
              if ln.strip()}
    files = {str(p.relative_to(PKG)).replace('\\', '/') for p in PKG.rglob('*') if p.is_file()
             and p.name not in ('SHA256SUMS.txt', '.gitattributes') and 'runs' not in p.parts
             and '__pycache__' not in p.parts}
    assert files == listed


@pytest.mark.parametrize('verb', ['usb-off', 'usb-on'])
def test_usb_verbs_need_risk(pkg, tmp_path, verb):
    rc, o = run(pkg, verb, '--lock', str(tmp_path / 'lock'))
    assert rc == 2 and o['code'] == 'needs_risk' and o['tinkerglass_usb'] is None


def test_usb_summary():
    sys.path.insert(0, str(PKG / 'menu' / 'orchestrator'))
    from analog_menu import usb_summary
    armed = {'usb': {'enabled': True, 'active': False}, 'armed': True, 'disabled': False, 'ram': False}
    assert usb_summary(armed) == {'now': False, 'at_power_on': True}
    assert usb_summary(dict(armed, usb={'enabled': False, 'active': True})) == {'now': True, 'at_power_on': False}
    assert usb_summary(dict(armed, ram=True))['at_power_on'] is False       # a RAM try never starts at power-on
    assert usb_summary(dict(armed, armed=False))['at_power_on'] is False    # boot-off
    assert usb_summary(dict(armed, disabled=True))['at_power_on'] is False  # boot-never
    assert usb_summary(None) == {'now': None, 'at_power_on': False}


FAKE_ADB = r'''
import os, sys
a = sys.argv[1:]
if a[:1] == ['devices']:
    print('List of devices attached')
    if not os.environ.get('FAKE_ADB_EMPTY'):
        print('FAKE123\tdevice')
    sys.exit(0)
cmd = a[-1]
if 'ro.product.device' in cmd:
    print('e3t_zv902')
elif 'ro.build.version.incremental' in cmd:
    print('38460')
else:
    open(sys.argv[0] + '.unexpected', 'a').write(' '.join(a) + '\n')
    sys.exit(1)
'''


@pytest.fixture
def fake_adb(tmp_path):
    py = tmp_path / 'fake_adb.py'
    py.write_text(FAKE_ADB, encoding='utf-8')
    cmd = tmp_path / 'adb.cmd'
    cmd.write_text('@"%s" -X utf8 -I "%s" %%*\n' % (sys.executable, py), encoding='ascii')
    return cmd, py


@pytest.mark.skipif(sys.platform != 'win32', reason='the fake adb is a .cmd')
@pytest.mark.parametrize('args, word', [
    (['--expect-incremental', '32055'], 'firmware build 38460'),
    (['--expect-device', 'OTHER9'], 'not the expected OTHER9'),
    (['--serial', 'OTHER9'], 'not OTHER9'),
])
def test_wrong_goggles_refused_before_any_change(pkg, tmp_path, fake_adb, args, word):
    cmd, py = fake_adb
    rc, o = run(pkg, 'install', '--accept-risk', '--adb', str(cmd), '--lock', str(tmp_path / 'lock'),
                '--out', str(tmp_path / 'run'), '--label', 'panel-1', *args)
    assert rc == 3 and o['code'] == 'wrong_device' and word in o['text'], o
    assert o['label'] == 'panel-1' and o['pinned_bundle'] == '0.5.0-dev-90f9dfc'
    assert not Path(str(py) + '.unexpected').exists()      # nothing but the two reads reached the goggles
    assert not (tmp_path / 'lock').exists()


def test_bad_label_is_usage(pkg, tmp_path):
    r = subprocess.run([sys.executable, '-X', 'utf8', str(pkg / 'analog_cli.py'), 'status', '--label', 'a b'],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 64


MENU_MODULES = ('analog_menu', 'deploy_goggles3', 'tinkerglass_guard', '_paths', 'device_profiles', 'notices')


def load_cli():
    # another release's tests in the same pytest run may have imported its own copies of these modules first
    for name in MENU_MODULES:
        sys.modules.pop(name, None)
    sys.path[:] = [p for p in sys.path if not p.replace('\\', '/').endswith('/menu/orchestrator')]
    sys.path.insert(0, str(PKG / 'menu' / 'orchestrator'))
    import importlib.util
    spec = importlib.util.spec_from_file_location('analog_cli_v060', PKG / 'analog_cli.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize('st, cfg, want', [
    ({'state': 'not_installed', 'tgd': None}, 'mtp,adb', ({'now': False, 'at_power_on': False}, True, False)),
    ({'state': 'not_installed', 'tgd': None}, 'tinkerglass', ({'now': True, 'at_power_on': False}, False, True)),
    ({'state': 'leftovers', 'tgd': None}, 'mtp,adb', ({'now': False, 'at_power_on': False}, False, True)),
    ({'state': 'temporary_until_power_off', 'tgd': {'ram': True, 'usb': {'enabled': True, 'active': False},
                                                    'session': {'running': True}}}, 'mtp,adb',
     ({'now': False, 'at_power_on': False}, False, True)),
    ({'state': 'on_at_power_on', 'tgd': {'armed': True, 'usb': {'enabled': False, 'active': False},
                                         'session': {'running': True}}}, 'mtp,adb',
     ({'now': False, 'at_power_on': False}, False, False)),
    ({'state': 'on_at_power_on', 'tgd': {'armed': True, 'usb': {'enabled': True, 'active': True},
                                         'session': {'running': True}}}, 'tinkerglass',
     ({'now': True, 'at_power_on': True}, False, False)),
    ({'state': 'on_at_power_on', 'tgd': {'armed': True, 'usb': {'enabled': False, 'active': True},
                                         'session': {'running': True}}}, 'tinkerglass',
     ({'now': True, 'at_power_on': False}, False, True)),
    ({'state': 'installed_not_at_power_on', 'tgd': {'armed': False, 'usb': {'enabled': False, 'active': False},
                                                    'session': {'running': True}}}, None,
     ({'now': False, 'at_power_on': False}, False, True)),
])
def test_power_fields(st, cfg, want):
    assert load_cli().power_fields(st, cfg) == want


# What the code of this package imports from Python's standard library: a program that runs analog_cli.py with its
# own embedded Python must carry these. Anything else it imports is the package's own modules, or Shramko Goggles
# Link's own modules imported only inside functions of its own paths (never on the analog_cli.py path).
STDLIB = {'argparse', 'collections', 'contextlib', 'ctypes', 'hashlib', 'io', 'json', 'ntpath', 'os', 'pathlib', 're',
          'shutil', 'struct', 'subprocess', 'sys', 'tempfile', 'threading', 'time', 'uuid', 'zipfile'}
GGL_ONLY = {'deadman', 'eyepiece_pc', 'feedback', 'goggles_usb', 'hand_over', 'shramko_goggles_link', 'usb', 'winpnp'}


def test_imports_are_pinned():
    import ast
    files = [PKG / 'analog_cli.py'] + sorted((PKG / 'menu' / 'orchestrator').glob('*.py'))
    own = {p.stem for p in files}
    for f in files:
        tree = ast.parse(f.read_text(encoding='utf-8'))
        top = {id(n) for n in tree.body}
        for n in ast.walk(tree):
            if isinstance(n, ast.Import):
                names = [x.name.split('.')[0] for x in n.names]
            elif isinstance(n, ast.ImportFrom) and n.level == 0:
                names = [n.module.split('.')[0]]
            else:
                continue
            for m in names:
                assert m in STDLIB | own | GGL_ONLY, '%s imports %s: add it to the pinned list' % (f.name, m)
                assert m not in GGL_ONLY or id(n) not in top, '%s imports %s at module level' % (f.name, m)


def test_firmware_changed_state():
    load_cli()
    import analog_menu
    base = {'installed': True, 'armed': True, 'attempts': 0, 'attempts_max': 2}
    assert analog_menu.state_word(dict(base, build={'current': 'B2', 'installed': 'B1'})) == 'firmware_changed'
    assert analog_menu.state_word(dict(base, build={'current': 'B1', 'installed': 'B1'})) == 'on_at_power_on'
    assert analog_menu.state_word(dict(base, build={'current': 'B1', 'installed': None})) == 'on_at_power_on'
    assert analog_menu.state_word(dict(base, armed=False, build={'current': 'B2', 'installed': 'B1'})) == \
        'installed_not_at_power_on'


@pytest.mark.skipif(sys.platform != 'win32', reason='the fake adb is a .cmd')
def test_no_service_mode_starts_nothing(pkg, tmp_path, fake_adb):
    import os
    cmd, py = fake_adb
    home = tmp_path / 'home'
    (home / 'Downloads').mkdir(parents=True)
    setup = home / 'Downloads' / 'ShramkoGogglesLink-Setup-1.7.0.exe'
    setup.write_bytes(b'not an installer')
    env = dict(os.environ, FAKE_ADB_EMPTY='1', USERPROFILE=str(home))
    rc, o = run(pkg, 'try', '--accept-risk', '--no-service-mode', '--adb', str(cmd), '--lock', str(tmp_path / 'lock'),
                '--out', str(tmp_path / 'run'), env=env)
    assert rc == 3 and o['code'] == 'needs_service_mode' and 'nothing was started' in o['text'], o
    assert not Path(str(py) + '.unexpected').exists() and not (tmp_path / 'lock').exists()


@pytest.mark.parametrize('usb_answer, fails', [({'ok': True}, False), ({'ok': False, 'error': 'io'}, True)])
def test_install_turns_tinkerglass_usb_off(monkeypatch, tmp_path, usb_answer, fails):
    """tinkerglass' USB mode lets any PC program write files on the goggles: install leaves it off, after the settle."""
    load_cli()
    import analog_menu as am
    calls = []
    status = iter([None, {'installed': True, 'armed': True}])
    for name, fn in {
        '_need_menu': lambda adb: None, 'verify_bundle': lambda z: 'bundle',
        '_plan': lambda b, mods, fw, arm: {'dir': '/vendor/tinkerglass/x', 'files': []},
        '_permissive': lambda adb, log: None, 'tgd_status': lambda adb: next(status, {'installed': True}),
        'leftovers': lambda adb: [], 'backup': lambda adb, d, log: None,
        'sh': lambda adb, c, **k: 'STAGE_OK' if 'echo STAGE_OK' in c else '',
        '_upload': lambda adb, stage, p, tmp: None, '_wait_healthy': lambda adb, log: {'healthy': True},
        'is_healthy': lambda st: True, 'state_word': lambda st: 'on_at_power_on',
        'tgd_ok': lambda adb, args, binary=None, timeout=90: calls.append(args.split()[0]) or
        {'ok': True, 'install_id': 'a' * 32},
    }.items():
        monkeypatch.setattr(am, name, fn)

    def tgd(adb, args, binary=None, timeout=90):
        calls.append(args)
        return {'ok': True, 'boot': 'armed'} if args.startswith('settle') else usb_answer
    monkeypatch.setattr(am, 'tgd', tgd)
    if fails:
        with pytest.raises(am.AnalogMenuError, match='usb-off'):
            am._install('adb', None, True, str(tmp_path), None)
    else:
        assert am._install('adb', None, True, str(tmp_path), None)['ok']
    tail = ['usb off', 'disarm'] if fails else ['usb off']      # no start at power-on, so the link never opens
    assert calls[-len(tail):] == tail and calls[-len(tail) - 1].startswith('settle')
    assert calls[:2] == ['commit', 'start']



def test_stage_without_goggles_word_uploads_nothing(monkeypatch):
    """A symlink at /data/tinkerglass (or uploads) breaks the mkdir chain: no STAGE_OK, so nothing is uploaded."""
    load_cli()
    import analog_menu as am
    seen = []
    monkeypatch.setattr(am, 'sh', lambda adb, c, **k: seen.append(c) or '')
    with pytest.raises(am.AnalogMenuError, match='could not be made safely'):
        am._make_stage(None, '/data/tinkerglass', '/data/tinkerglass/uploads', '/data/tinkerglass/uploads/x')
    assert len(seen) == 1 and seen[0].endswith('&& echo STAGE_OK')


@pytest.mark.parametrize('flag, value', [
    ('--expect-device', 'X1" --adb \\\\evil\\x.exe'), ('--expect-device', '-rf'), ('--serial', 'a b'),
    ('--expect-incremental', '38460x'), ('--expect-incremental', '1' * 13)])
def test_bad_device_values_are_usage(pkg, tmp_path, flag, value):
    r = subprocess.run([sys.executable, '-X', 'utf8', str(pkg / 'analog_cli.py'), 'status', '--json',
                        '--lock', str(tmp_path / 'lock'), flag + '=' + value], capture_output=True, text=True,
                       timeout=60)
    assert r.returncode == 64 and r.stdout.strip() == '' and not (tmp_path / 'lock').exists()


@pytest.mark.skipif(sys.platform != 'win32', reason='the fake adb is a .cmd')
@pytest.mark.parametrize('verb, refused', [('remove', True), ('install', True), ('status', False)])
def test_assistant_checked_even_when_adb_sees_goggles(pkg, tmp_path, fake_adb, verb, refused):
    """The program turns service mode on itself, so adb already lists the goggles: DJI Assistant 2 must still stop
    every verb but status, before anything reaches the goggles."""
    import os
    cmd, py = fake_adb
    tl = tmp_path / 'tasklist.txt'
    tl.write_text('Image Name                     PID Session Name\nDJI Assistant 2.exe           1234 Console\n',
                  encoding='utf-8')
    env = dict(os.environ, ANALOG_TEST_TASKLIST=str(tl))
    rc, o = run(pkg, verb, '--accept-risk', '--no-service-mode', '--adb', str(cmd), '--lock', str(tmp_path / 'lock'),
                '--out', str(tmp_path / 'run'), '--expect-device', 'OTHER9', env=env)
    if refused:
        assert rc == 3 and o['code'] == 'refused' and 'DJI Assistant 2' in o['text'], o
        assert not Path(str(py) + '.unexpected').exists()
    else:   # status reads only; it goes on to the device check (and stops there on the serial)
        assert o['code'] == 'wrong_device', o
    assert not (tmp_path / 'lock').exists()


def test_failed_verb_still_says_where_the_goggles_are(monkeypatch, tmp_path, capsys):
    cli = load_cli()
    monkeypatch.setattr(cli, 'check_sums', lambda f: [])
    monkeypatch.setattr(cli, 'unlisted_code', lambda f: [])
    monkeypatch.setattr(cli, 'assistant_open', lambda: False)
    monkeypatch.setattr(cli, 'bring_up_adb', lambda run, adb, g, service_mode=True: ['SER1'])
    answers = {'ro.product.device': 'e3t_zv902', 'incremental': '38460', 'sys.usb.config': 'mtp,adb'}
    monkeypatch.setattr(cli, 'adb_cmd', lambda adb, *a, **k: next(((0, v) for w, v in answers.items() if w in a[-1]),
                                                                    (1, '')))
    seen = []

    def run_menu(run, argv):
        seen.append(argv[0])
        if argv[0] != 'status':
            return 1, None, "tinkerglass' own USB mode could not be turned off"
        return 0, {'state': 'installed_not_at_power_on',
                   'tgd': {'armed': False, 'usb': {'enabled': True, 'active': False}, 'session': {'running': True}}}, ''
    monkeypatch.setattr(cli, 'run_menu', run_menu)
    rc = cli.main(['install', '--json', '--accept-risk', '--no-service-mode', '--adb', 'adb',
                   '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'run')])
    o = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert rc == 1 and o['code'] == 'failed' and o['state'] == 'installed_not_at_power_on', o
    assert o['tinkerglass_usb'] == {'now': False, 'at_power_on': False} and seen[-1] == 'status'
    assert not (tmp_path / 'lock').exists()


def test_stale_lock_of_a_killed_cli_is_taken(pkg, tmp_path):
    lock = tmp_path / 'lock'
    lock.mkdir()
    dead = subprocess.Popen([sys.executable, '-c', 'pass'])
    dead.wait()
    (lock / 'owner').write_text('analog v0.6.0-alpha install, pid %d, 2026-12-13 10:00:00\n' % dead.pid,
                                encoding='utf-8')
    rc, o = run(pkg, 'status', '--adb', str(tmp_path / 'no-adb.exe'), '--lock', str(lock),
                '--out', str(tmp_path / 'run'))
    assert o['code'] == 'refused' and 'adb does not run' in o['text'], o      # got past the lock
    assert not lock.exists()


def test_live_lock_is_never_taken(pkg, tmp_path):
    import os
    lock = tmp_path / 'lock'
    lock.mkdir()
    (lock / 'owner').write_text('analog v0.6.0-alpha install, pid %d, 2026-12-13 10:00:00\n' % os.getpid(),
                                encoding='utf-8')
    rc, o = run(pkg, 'status', '--lock', str(lock), '--out', str(tmp_path / 'run'))
    assert rc == 3 and o['code'] == 'busy' and (lock / 'owner').exists()


@pytest.mark.parametrize('name', ['menu/orchestrator/shramko_goggles_link.py', 'menu/orchestrator/winpnp.pyc',
                                  'x.pth'])
def test_unlisted_code_refused(pkg, tmp_path, name):
    (pkg / name).write_text('raise SystemExit(99)', encoding='utf-8')
    rc, o = run(pkg, 'status', '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'run'))
    assert rc == 3 and o['code'] == 'tampered' and name in o['text'], o


def test_runs_and_pycache_are_not_code_of_the_package(pkg, tmp_path):
    cli = load_cli()
    (pkg / 'runs' / 'x').mkdir(parents=True)
    (pkg / 'runs' / 'x' / 'log.py').write_text('', encoding='utf-8')
    (pkg / 'menu' / 'orchestrator' / '__pycache__').mkdir(exist_ok=True)
    (pkg / 'menu' / 'orchestrator' / '__pycache__' / 'analog_menu.cpython-312.pyc').write_bytes(b'x')
    assert cli.unlisted_code(pkg) == []


# ------------------------------------------------------------------------------------------------ v0.5.2: L5, L6, pause
ZIP = PKG / 'menu' / 'goggles-mods' / 'dist-tinkerglass' / 'tinkerglass-0.5.0-dev-90f9dfc-shramko1.zip'
OUR_TGD = {     # tgd status of a v0.6.1 Permanent (the #190 bundle: analog + network + screencast), the folder
                # _plan makes for INSTALL_MODS; an older f5042f0 Permanent is V053_DIR below (older_ours)
    'ok': True, 'installed': True, 'version': '0.5.0-dev-90f9dfc', 'dir': 'v0.5.0-dev-90f9dfc-c3a0e2fb',
    'mods': [{'id': i, 'version': '1', 'kind': 'core'} for i in
             ('core.display', 'core.hub', 'core.link', 'core.menu', 'core.settings')] +
    [{'id': 'analog', 'version': '0.3.2', 'kind': 'mod'}, {'id': 'network', 'version': '0.3.0', 'kind': 'mod'},
     {'id': 'screencast', 'version': '0.4.0', 'kind': 'mod'}],
    'ram': False, 'armed': True, 'disabled': False, 'attempts': 0, 'attempts_max': 2,
    'usb': {'enabled': False, 'active': False}, 'build': {'current': 'B', 'installed': 'B'},
    'session': {'running': True, 'info': 'mode=boot tgd=2351 ui=2404 started=1 healthy=1 dir=v0.5.0-dev-90f9dfc-c3a0e2fb',
                'health': 'ok'}, 'stock_ui': 'stopped'}


def test_result_names_features_and_new_fields(pkg, tmp_path):
    rc, o = run(pkg, 'pause', '--lock', str(tmp_path / 'lock'))
    assert rc == 2 and o['code'] == 'needs_risk' and o['version'] == 'v0.6.1-alpha', o
    assert o['features'] == ['ours', 'session', 'pause', 'resume']
    for k in ('ours', 'ours_reason', 'session', 'was_running', 'mode_kept'):
        assert k in o and o[k] is None


V053_DIR = 'v0.3.0-dev-f5042f0-5444eac1'     # an earlier version of ours (v0.5.4-v0.6.0, the f5042f0 bundle): older_ours


@pytest.mark.parametrize('change, back, want', [
    ({}, 'new', (True, None)),
    ({}, 'old', (True, None)),                                  # our folder, the backup in the old place: still ours
    ({'dir': V053_DIR}, 'new', (False, 'older_ours')),          # a Permanent of v0.5.3: an earlier version's
    ({'dir': V053_DIR, 'ram': True}, None, (False, 'other_tinkerglass')),   # a running Temporary of v0.5.3
    ({}, None, (False, 'no_backup')),
    ({'ram': True}, None, (True, None)),                        # a Temporary needs no backup
    ({'dir': 'v0.5.0-dev-90f9dfc-0badf00d', 'mods': OUR_TGD['mods'][:5]}, 'new', (False, 'other_mods')),
    ({'dir': 'v0.2.9-aaaaaaaa', 'version': '0.2.9'}, 'old', (False, 'older_ours')),
    ({'dir': 'v0.2.9-aaaaaaaa', 'version': '0.2.9'}, None, (False, 'other_tinkerglass')),
    ({'installed': False}, 'new', (None, None)),
])
def test_ours(monkeypatch, change, back, want):
    load_cli()
    import analog_menu as am
    monkeypatch.setattr(am, '_backup_where', lambda adb: back)
    assert am.ours_of(None, dict(OUR_TGD, **change), str(ZIP)) == want
    assert am.ours_of(None, None, str(ZIP)) == (None, None)


def test_session_of():
    load_cli()
    import analog_menu as am
    assert am.session_of(OUR_TGD) == {'running': True, 'healthy': True, 'mode': 'boot'}
    assert am.session_of(dict(OUR_TGD, session={'running': False, 'info': None})) is None     # the contract: null
    assert am.session_of(None) is None


class FakeShell:
    """sh() of analog_menu against a table of `stat` answers; records every command."""

    def __init__(self, stats, uid='0'):
        self.stats, self.uid, self.cmds = dict(stats), uid, []

    def __call__(self, adb, cmd, timeout=60):
        self.cmds.append(cmd)
        if cmd == 'id -u':
            return self.uid
        m = re.match(r"stat -c '%u %g %a %F' '([^']+)' 2>&1$", cmd)
        if m:
            v = self.stats.get(m.group(1))
            return v if v else "stat: '%s': No such file or directory" % m.group(1)
        m = re.match(r"umask 077; mkdir -m 0700 '([^']+)'$", cmd)
        if m:
            self.stats[m.group(1)] = '0 0 700 directory'
            return ''
        raise AssertionError('unexpected command %r' % cmd)


@pytest.mark.parametrize('stats, uid, ok, word', [
    ({'/data': '1000 1000 771 directory'}, '0', True, None),                  # as on 01.00.1600
    ({'/data': '0 0 755 directory'}, '0', True, None),
    ({'/data': '0 0 777 directory'}, '0', False, 'only root or system'),     # like /data/local there: refused
    ({'/data': '0 0 777 symbolic link'}, '0', False, 'only root or system'),
    ({'/data': '2000 2000 771 directory'}, '0', False, 'only root or system'),
    ({'/data': '1000 1000 771 directory'}, '2000', False, 'not root'),
    ({'/data': '1000 1000 771 directory', '/data/shramko-analog': '0 0 600 regular file'}, '0', False, 'mode 0700'),
    ({'/data': '1000 1000 771 directory', '/data/shramko-analog': '0 0 777 symbolic link'}, '0', False, 'mode 0700'),
    ({'/data': '1000 1000 771 directory', '/data/shramko-analog': '0 0 755 directory'}, '0', False, 'mode 0700'),
    ({'/data': '1000 1000 771 directory', '/data/shramko-analog': '2000 2000 700 directory'}, '0', False, 'mode 0700'),
])
def test_our_folder(monkeypatch, stats, uid, ok, word):
    load_cli()
    import analog_menu as am
    fake = FakeShell(stats, uid)
    monkeypatch.setattr(am, 'sh', fake)
    if ok:
        assert am.ensure_our_dir(None) == '/data/shramko-analog'
        made = [c for c in fake.cmds if 'mkdir' in c]
        assert made == ["umask 077; mkdir -m 0700 '/data/shramko-analog'",
                        "umask 077; mkdir -m 0700 '/data/shramko-analog/backup'"]     # no -p: never through a link
    else:
        with pytest.raises(am.AnalogMenuError, match=word):
            am.ensure_our_dir(None)
        if '/data/shramko-analog' in stats:     # an existing wrong one is never made over or fixed up
            assert not [c for c in fake.cmds if c.endswith("'/data/shramko-analog'") and 'stat' not in c]
        else:
            assert not [c for c in fake.cmds if 'mkdir' in c]


def test_old_folder_is_only_read():
    """/data/local/tmp is open to all: v0.5.2 only reads the backup an older version left there (issue #140, L6)."""
    src = (PKG / 'menu' / 'orchestrator' / 'analog_menu.py').read_text(encoding='utf-8')
    uses = [ln.strip() for ln in src.splitlines() if 'OLD_OUR_DIR' in ln and not ln.lstrip().startswith('#')]
    assert len(uses) == 3, uses
    assert uses[0].startswith('OLD_OUR_DIR = LOCAL_TMP')
    assert uses[1].startswith("old = _stat(adb, OLD_OUR_DIR + '/backup/manifest.json')")
    assert "'head -c 65536 %s 2>/dev/null'" in uses[2]
    assert [ln for ln in src.splitlines() if 'LOCAL_TMP' in ln and 'LOCAL_TMP =' not in ln] == \
        ["OLD_OUR_DIR = LOCAL_TMP + '/shramko-analog-menu'   # v0.5.1 and older: its backup is read, never written"]


@pytest.mark.parametrize('answer, want', [
    ('0 0 644 regular file', 'old'),             # v0.5.1 pushed it as root
    ('2000 2000 666 regular file', None),        # anyone may write in /data/local/tmp: not root's, not ours
    ('0 0 777 symbolic link', None),
    ('', None),                                  # not there
    ('stat: Permission denied', None),
])
def test_old_backup_counts_only_as_a_file_of_roots(monkeypatch, answer, want):
    load_cli()
    import analog_menu as am
    old = am.OLD_OUR_DIR + '/backup/manifest.json'
    monkeypatch.setattr(am, '_our_dir_ok', lambda adb: False)
    monkeypatch.setattr(am, 'sh', FakeShell({old: answer}) if 'Permission' not in answer else
                        lambda adb, cmd, timeout=60: answer)
    assert am._backup_where(None) == want


def test_the_tgd_copy_runs_in_the_folder_its_shell_checked():
    """Review 3: /data is writable by system, which could rename our folder aside between two adb calls."""
    load_cli()
    import analog_menu as am
    cmd = am.in_our_dir('./tgd.x uninstall --purge')
    assert cmd.startswith("cd '/data/shramko-analog' || exit 1; [ \"$(stat -c '%u %g %a %F' .)\" = '0 0 700 directory' ]")
    assert cmd.index('stat -c') < cmd.index('./tgd.x') and cmd.endswith('./tgd.x uninstall --purge')


def test_install_refuses_folders_left_before_selinux(monkeypatch):
    """Review 4: a tinkerglass whose tgd does not answer is refused before SELinux is switched."""
    load_cli()
    import analog_menu as am
    calls = []
    monkeypatch.setattr(am, '_need_menu', lambda adb: {'route': 'menu'})
    monkeypatch.setattr(am, 'tgd_status', lambda adb: None)
    monkeypatch.setattr(am, 'folders_left', lambda adb: ['/vendor/tinkerglass'])
    monkeypatch.setattr(am, '_permissive', lambda adb, log: calls.append('permissive'))
    with pytest.raises(am.AnalogMenuError, match='Remove clears it; nothing was changed'):
        am._install(None, str(ZIP), True, None, None)
    assert calls == []


class Goggles:
    """Just enough of the goggles for pause and resume: tgd status, init services, the analog mod's files."""

    def __init__(self, st, services=('running', 'running'), flying=False, mode='1', healthy_after_start=True,
                 mode_after='1', ours=(True, None), services_after_stop=None):
        self.st, self.flying, self.mode, self.mode_after = st, flying, mode, mode_after
        self.ours, self.services_after_stop = ours, services_after_stop
        self.services = dict(zip(('dji_glasses', 'dji_sdrs_agent'), services))
        self.healthy_after_start, self.calls = healthy_after_start, []

    def install(self, am, monkeypatch):
        monkeypatch.setattr(am, 'route', lambda adb: {'route': 'menu'})
        monkeypatch.setattr(am, '_need_menu', lambda adb: {'route': 'menu'})
        monkeypatch.setattr(am, '_permissive', lambda adb, log: self.calls.append('permissive'))
        monkeypatch.setattr(am, 'tgd_status', lambda adb: self.st)
        monkeypatch.setattr(am, 'ours_of', lambda adb, st, zip_path=None: self.ours)
        monkeypatch.setattr(am, 'SLEEP', lambda s: None)
        clock = iter(range(0, 10000))
        monkeypatch.setattr(am, 'CLOCK', lambda: next(clock))

        def tgd(adb, args, binary=am.TGD, timeout=90):
            self.calls.append(('%s %s' % (binary, args)).strip())
            if args == 'stop':
                self.st = dict(self.st, session={'running': False, 'info': None})
                if self.services_after_stop:
                    self.services = dict(zip(('dji_glasses', 'dji_sdrs_agent'), self.services_after_stop))
                return {'ok': True}
            if args == 'start --detach':
                self.mode = self.mode_after
                info = 'mode=start tgd=9 ui=9 started=1 healthy=%d dir=x' % self.healthy_after_start
                self.st = dict(self.st, session={'running': True, 'info': info})
                return {'ok': True, 'detached': True, 'pid': 9}
            return {'ok': False, 'error': 'unexpected ' + args}
        monkeypatch.setattr(am, 'tgd', tgd)
        monkeypatch.setattr(am, 'tgd_ok', lambda adb, args, binary=am.TGD, timeout=90: tgd(adb, args, binary, timeout))

        def sh(adb, cmd, timeout=60):
            if cmd.startswith('getprop init.svc.'):
                return self.services[cmd.split('.')[-1]]
            if cmd.startswith('[ -e ') and cmd.endswith("/analog/flying' ] && echo FLYING"):
                return 'FLYING' if self.flying else ''
            if cmd.startswith('cat ') and 'analog.conf' in cmd:
                return 'band=R\nmode=%s\nlocked=1\n' % self.mode if self.mode is not None else ''
            raise AssertionError('unexpected command %r' % cmd)
        monkeypatch.setattr(am, 'sh', sh)
        return self


def test_pause_stops_the_session_and_keeps_the_choice(monkeypatch):
    load_cli()
    import analog_menu as am
    g = Goggles(OUR_TGD).install(am, monkeypatch)
    r = am._pause(None, None)
    assert r['ok'] and r['was_running'] is True and r['stock'] == {'dji_glasses': 'running', 'dji_sdrs_agent': 'running'}
    assert g.calls == [am.TGD + ' stop']        # never `safe on`, never a property, SELinux untouched


def test_pause_without_a_session_changes_nothing(monkeypatch):
    load_cli()
    import analog_menu as am
    g = Goggles(dict(OUR_TGD, session={'running': False, 'info': None})).install(am, monkeypatch)
    r = am._pause(None, None)
    assert r['ok'] and r['was_running'] is False and g.calls == []


@pytest.mark.parametrize('st, word', [(None, 'not installed'), (dict(OUR_TGD, ram=True), 'Temporary')])
def test_pause_refuses(monkeypatch, st, word):
    load_cli()
    import analog_menu as am
    g = Goggles(st).install(am, monkeypatch)
    with pytest.raises(am.Refusal, match=word):
        am._pause(None, None)
    assert g.calls == []


def test_pause_without_the_radio_service_needs_a_power_cycle(monkeypatch):
    load_cli()
    import analog_menu as am
    Goggles(OUR_TGD, services=('running', 'stopped')).install(am, monkeypatch)
    with pytest.raises(am.NeedsPowerCycle, match='dji_sdrs_agent') as e:
        am._pause(None, None)
    assert e.value.fields == {'was_running': True}


def test_resume_starts_it_from_this_pc(monkeypatch):
    load_cli()
    import analog_menu as am
    g = Goggles(dict(OUR_TGD, session={'running': False, 'info': None})).install(am, monkeypatch)
    r = am._resume(None, None)
    assert r['ok'] and r['was_running'] is False and r['mode_kept'] is True
    assert r['session'] == {'running': True, 'healthy': True, 'mode': 'start'}
    assert g.calls == ['permissive', 'runcon u:r:dji_services:s0 %s start --detach' % am.TGD]


def test_resume_that_fails_says_whether_analog_is_kept(monkeypatch):
    load_cli()
    import analog_menu as am
    g = Goggles(dict(OUR_TGD, session={'running': False, 'info': None}), healthy_after_start=False,
                mode_after='0').install(am, monkeypatch)
    with pytest.raises(am.AnalogMenuError, match='was stopped.*O4') as e:
        am._resume(None, None)
    assert e.value.fields == {'mode_kept': False, 'was_running': False}
    assert g.calls[-1] == am.TGD + ' stop'      # review 7: an unhealthy session does not stay running


def test_resume_that_fails_and_leaves_dji_down_needs_a_power_cycle(monkeypatch):
    load_cli()
    import analog_menu as am
    Goggles(dict(OUR_TGD, session={'running': False, 'info': None}), healthy_after_start=False,
            services_after_stop=('stopped', 'running')).install(am, monkeypatch)
    with pytest.raises(am.NeedsPowerCycle, match='dji_glasses') as e:
        am._resume(None, None)
    assert e.value.fields == {'mode_kept': True, 'was_running': False}


@pytest.mark.parametrize('running', [False, True])
def test_resume_refuses_a_tinkerglass_not_ours(monkeypatch, running):
    """Review 5: resume never starts a tinkerglass this package did not install."""
    load_cli()
    import analog_menu as am
    g = Goggles(OUR_TGD if running else dict(OUR_TGD, session={'running': False, 'info': None}),
                ours=(False, 'other_tinkerglass')).install(am, monkeypatch)
    with pytest.raises(am.Refusal, match='did not install') as e:
        am._resume(None, None)
    assert e.value.code == 'not_ours' and e.value.fields['ours_reason'] == 'other_tinkerglass' and g.calls == []


@pytest.mark.parametrize('change, flying, code, word', [
    ({}, True, 'o4_armed', 'O4 aircraft'),
    ({'disabled': True}, False, 'refused', 'boot-on'),
    ({'build': {'current': 'B2', 'installed': 'B1'}}, False, 'refused', 'firmware changed'),
    ({'ram': True}, False, 'refused', 'Temporary'),
])
def test_resume_refuses_before_any_change(monkeypatch, change, flying, code, word):
    load_cli()
    import analog_menu as am
    st = dict(OUR_TGD, session={'running': False, 'info': None}, **change)
    g = Goggles(st, flying=flying).install(am, monkeypatch)
    with pytest.raises(am.Refusal, match=word) as e:
        am._resume(None, None)
    assert e.value.code == code and g.calls == []


def test_resume_of_a_running_session_starts_nothing(monkeypatch):
    load_cli()
    import analog_menu as am
    g = Goggles(OUR_TGD).install(am, monkeypatch)
    assert am._resume(None, None)['was_running'] is True and g.calls == []


@pytest.mark.parametrize('exc, rc', [('refusal', 3), ('power', 5), ('plain', 1)])
def test_menu_exit_codes_and_fields(monkeypatch, exc, rc):
    load_cli()
    import analog_menu as am
    said = []

    def boom(adb, log=None):
        if exc == 'refusal':
            raise am.Refusal('no', code='o4_armed')
        if exc == 'power':
            raise am.NeedsPowerCycle('off and on', was_running=True)
        raise am.AnalogMenuError('failed')
    monkeypatch.setattr(am, 'resume', boom)
    assert am.main(['resume', '--accept-risk'], connect_fn=lambda *a: None, out=said.append) == rc
    if exc == 'plain':
        assert said == ['failed']
    else:
        fields = json.loads(said[-2])['menu_fields']
        assert fields == ({'code': 'o4_armed'} if exc == 'refusal' else {'was_running': True})


def cli_against(monkeypatch, tmp_path, answer):
    cli = load_cli()
    monkeypatch.setattr(cli, 'check_sums', lambda f: [])
    monkeypatch.setattr(cli, 'unlisted_code', lambda f: [])
    monkeypatch.setattr(cli, 'assistant_open', lambda: False)
    monkeypatch.setattr(cli, 'bring_up_adb', lambda run, adb, g, service_mode=True: ['SER1'])
    answers = {'ro.product.device': 'e3t_zv902', 'incremental': '38460', 'sys.usb.config': 'acm,adb'}
    monkeypatch.setattr(cli, 'adb_cmd', lambda adb, *a, **k: next(((0, v) for w, v in answers.items() if w in a[-1]),
                                                                    (1, '')))
    after = {'state': 'on_at_power_on', 'tgd': dict(OUR_TGD, session={'running': False, 'info': None}),
             'ours': True, 'ours_reason': None, 'session': {'running': False, 'healthy': False, 'mode': None}}

    def run_menu(run, argv):
        if argv[0] == 'status':
            return 0, after, ''
        rc, res, err, fields = answer
        run.fields = fields
        return rc, res, err
    monkeypatch.setattr(cli, 'run_menu', run_menu)
    return cli


def cli_main(cli, tmp_path, capsys, verb):
    rc = cli.main([verb, '--json', '--accept-risk', '--no-service-mode', '--adb', 'adb',
                   '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'run')])
    return rc, json.loads(capsys.readouterr().out.strip().splitlines()[-1])


def test_cli_not_ours_is_refused_with_the_reason(monkeypatch, tmp_path, capsys):
    cli = cli_against(monkeypatch, tmp_path, (3, None, 'a tinkerglass this package did not install ...',
                                              {'code': 'not_ours', 'ours': False, 'ours_reason': 'other_tinkerglass'}))
    rc, o = cli_main(cli, tmp_path, capsys, 'install')
    assert rc == 3 and o['code'] == 'not_ours' and o['ours'] is False and o['ours_reason'] == 'other_tinkerglass', o
    assert not (tmp_path / 'lock').exists()


def test_cli_pause_needs_power_cycle(monkeypatch, tmp_path, capsys):
    cli = cli_against(monkeypatch, tmp_path, (5, None, "paused, but DJI's dji_sdrs_agent did not come back",
                                              {'was_running': True}))
    rc, o = cli_main(cli, tmp_path, capsys, 'pause')
    assert rc == 1 and o['code'] == 'needs_power_cycle' and o['ok'] is False and o['needs_power_cycle'] is True, o
    assert o['was_running'] is True and o['state'] == 'on_at_power_on'


def test_cli_pause_with_nothing_running(monkeypatch, tmp_path, capsys):
    cli = cli_against(monkeypatch, tmp_path, (0, {'ok': True, 'was_running': False, 'state': 'on_at_power_on'}, '', {}))
    rc, o = cli_main(cli, tmp_path, capsys, 'pause')
    assert rc == 0 and o['code'] == 'done' and o['was_running'] is False and 'Nothing was running' in o['text'], o
    assert o['ours'] is True and o['session'] == {'running': False, 'healthy': False, 'mode': None}


def test_cli_failed_resume_keeps_mode_kept(monkeypatch, tmp_path, capsys):
    cli = cli_against(monkeypatch, tmp_path, (1, None, 'it did not become healthy within 75 s',
                                              {'mode_kept': False, 'was_running': False}))
    rc, o = cli_main(cli, tmp_path, capsys, 'resume')
    assert rc == 1 and o['code'] == 'failed' and o['mode_kept'] is False and o['was_running'] is False, o


@pytest.mark.parametrize('given, want', [
    ({'code': 'o4_armed', 'was_running': False}, {'code': 'o4_armed', 'was_running': False}),
    ({'code': 'rm -rf', 'ours': 'yes'}, {}),                                   # unknown code, wrong type: dropped
    ({'ours': False, 'ours_reason': 'other_tinkerglass'}, {'ours': False, 'ours_reason': 'other_tinkerglass'}),
    ({'ours_reason': 'made up'}, {}),
    ({'session': {'running': True, 'healthy': True, 'mode': 'start'}},
     {'session': {'running': True, 'healthy': True, 'mode': 'start'}}),
    ({'session': {'running': True, 'healthy': True, 'mode': 'start', 'x': 1}}, {}),
    ({'session': None, 'mode_kept': None}, {'session': None, 'mode_kept': None}),
])
def test_cli_keeps_only_menu_fields_of_their_own_type(given, want):
    """Review 8: what analog_menu.py passes on is checked before it goes into the result."""
    cli = load_cli()
    assert cli.menu_fields(given) == want


@pytest.mark.parametrize('rc, fields, want', [
    (3, {'code': 'rm -rf', 'ours': 'x'}, {}),
    (3, {'code': 'not_ours', 'ours': False}, {'code': 'not_ours', 'ours': False}),
    (5, {'was_running': True}, {'was_running': True}),
    (2, {'was_running': True}, {}),          # only exit codes 1, 3 and 5 come with fields
])
def test_run_menu_filters_the_fields_line(monkeypatch, rc, fields, want):
    cli = load_cli()

    def main(argv, out):
        out(json.dumps({'menu_fields': fields}))
        out('the sentence')
        return rc
    monkeypatch.setitem(sys.modules, 'analog_menu', type(sys)('analog_menu'))
    sys.modules['analog_menu'].main = main

    class Run:
        def say(self, line):
            pass
    run = Run()
    assert cli.run_menu(run, ['resume'])[0] == rc and run.fields == want


@pytest.mark.parametrize('compared, word', [(True, 'checked against the backup'), (False, 'no backup of this version')])
def test_cli_remove_says_what_it_compared_with(monkeypatch, tmp_path, capsys, compared, word):
    cli = cli_against(monkeypatch, tmp_path, (0, {'ok': True, 'state': 'not_installed', 'compared_with_backup': compared,
                                                  'notes': []}, '', {}))
    rc, o = cli_main(cli, tmp_path, capsys, 'remove')
    assert rc == 0 and o['code'] == 'done' and word in o['text']


# ------------------------------------------------------------------------------------------------ v0.5.3: Clean up when frozen
class FakeAdb:
    def __init__(self):
        self.pushed = []

    def push(self, local, remote):
        self.pushed.append(Path(local).read_bytes())


def frozen_leftovers(am, monkeypatch, tmp_path):
    """Shramko Goggles Link runs analog_cli.py in its own frozen interpreter: sys._MEIPASS is the program's folder,
    without the tinkerglass bundle. The goggles were switched off after a Temporary: tgd is gone, its folders are left."""
    program = tmp_path / 'program'
    program.mkdir()
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, '_MEIPASS', str(program), raising=False)
    calls = []
    monkeypatch.setattr(am, 'route', lambda adb: {'route': 'menu'})
    monkeypatch.setattr(am, '_permissive', lambda adb, log: None)
    monkeypatch.setattr(am, '_restore', lambda adb, log: None)
    monkeypatch.setattr(am, 'tgd_status', lambda adb: None)
    monkeypatch.setattr(am, 'leftovers', lambda adb: ['/vendor/tinkerglass', '/data/tinkerglass'])
    monkeypatch.setattr(am, 'ensure_our_dir', lambda adb: None)
    monkeypatch.setattr(am, 'trigger_marks', lambda adb: [])
    monkeypatch.setattr(am, '_read_manifest', lambda adb: (None, None))
    monkeypatch.setattr(am, '_backup_where', lambda adb: None)
    monkeypatch.setattr(am, 'sh', lambda adb, cmd, timeout=60: calls.append(cmd) or '')
    monkeypatch.setattr(am, 'tgd', lambda adb, args, binary=None, timeout=90: calls.append('%s %s' % (binary, args))
                        or {'ok': True})
    return calls


def test_frozen_clean_up_reads_the_zip_it_is_given(monkeypatch, tmp_path):
    """Live 14.12.2026, v0.5.2 under Goggles Link 1.7.1: Clean up of a Temporary's leftovers failed with 'the
    tinkerglass bundle cannot be read': the tgd that clears them came from the frozen program's folder, not --zip."""
    load_cli()
    import analog_menu as am
    calls = frozen_leftovers(am, monkeypatch, tmp_path)
    adb, out = FakeAdb(), []
    rc = am.main(['uninstall', '--zip', str(ZIP), '--accept-risk'], connect_fn=lambda a, s, log: adb, out=out.append)
    assert rc == 0, out
    assert json.loads(out[-1])['state'] == 'not_installed'
    tgd_bin = am.verify_bundle(str(ZIP))['files']['bin/tgd']
    assert adb.pushed == [tgd_bin]
    assert [c for c in calls if am._sha(tgd_bin) in c and c.endswith('uninstall --purge')]


def test_frozen_default_zip_is_the_packages_own(monkeypatch, tmp_path):
    load_cli()
    import analog_menu as am
    frozen_leftovers(am, monkeypatch, tmp_path)
    assert os.path.normcase(am.default_zip()) == os.path.normcase(str(ZIP))
    adb = FakeAdb()
    assert am.uninstall(adb)['state'] == 'not_installed'
    assert adb.pushed == [am.verify_bundle(str(ZIP))['files']['bin/tgd']]


def test_every_removal_gets_the_zip():
    """Remove, End and the take-back of a failed install or try all clear leftovers with the zip they were given."""
    src = (PKG / 'menu' / 'orchestrator' / 'analog_menu.py').read_text(encoding='utf-8')
    assert re.findall(r'\b_uninstall\(adb, log(?:, zip_path)?\)', src) == ['_uninstall(adb, log, zip_path)'] * 3
    assert 'res = uninstall(adb, out, a.zip)' in src
    assert 'verify_bundle(default_zip())' not in src


# ------------------------------------------------------------ v0.6.1: built-from-source #190 bundle (analog+network+screencast)
DIST = PKG / 'menu' / 'goggles-mods' / 'dist-tinkerglass'
NEW_SHA = '2835bee65aaefd9d156c448282d31ef7e1736f65df821dd9070e2970eca6e784'
PATCH = 'tinkerglass-90f9dfc-shramko1-menu-search-nav.patch'
COMMIT = '90f9dfc94f486417ef50e165d5603a19f1b03ce4'


def _file_sha(p):
    import hashlib
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def test_pins_name_the_built_bundle():
    load_cli()
    import analog_menu as am
    assert am.PINNED_ZIP == ZIP.name and am.PINNED_SHA256 == NEW_SHA == _file_sha(ZIP)
    assert ZIP.stat().st_size == 652874
    sums = dict(reversed(ln.split()) for ln in (DIST / 'SHA256SUMS.txt').read_text(encoding='utf-8').splitlines()
                if ln.strip())
    assert sums == {'*' + ZIP.name: NEW_SHA, '*' + PATCH: _file_sha(DIST / PATCH)}
    assert os.path.normcase(am.default_zip()) == os.path.normcase(str(ZIP))
    assert am.verify_bundle(str(ZIP))['meta']['version'] == '0.5.0-dev-90f9dfc'


def test_bundle_carries_three_mods_and_the_190_usb_layout():
    """v0.6.1 installs analog, network and screencast; the #190 bundle's boot.rc restores RNDIS and the SD card."""
    import zipfile
    z = zipfile.ZipFile(ZIP)
    meta = json.loads(z.read('bundle.json'))
    assert meta['schema'] == 2 and meta['sdk'] == '1.4.0' and '90f9dfc' in meta['version']
    ids = {m['manifest']['id'] for m in meta['mods']}
    assert {'analog', 'network', 'screencast'} <= ids
    boot = z.read('files/boot.rc').decode('utf-8', 'replace')
    assert 'tinkerglass,rndis,mass_storage' in boot and '0541' in boot


def test_plan_installs_the_three_mods():
    load_cli()
    import analog_menu as am
    p = am._plan(am.verify_bundle(str(ZIP)), am.INSTALL_MODS, am.FIRMWARE_MENU, True)
    ids = [m['manifest']['id'] for m in p['mods']]
    assert am.INSTALL_MODS == ('analog', 'network', 'screencast')
    for mod in am.INSTALL_MODS:
        assert mod in ids
    assert p['dir'] == 'v0.5.0-dev-90f9dfc-c3a0e2fb'       # byte-equal to upstream makePlan at 90f9dfc


def test_altered_bundle_rejected_by_verify():
    """new-pin: a changed byte in the pinned zip is refused by its SHA-256 (good bytes accepted above)."""
    load_cli()
    import analog_menu as am
    import tempfile
    tmp = Path(tempfile.mkdtemp()) / ZIP.name
    tmp.write_bytes(ZIP.read_bytes() + b'x')
    with pytest.raises(am.AnalogMenuError, match='SHA-256 differs'):
        am.verify_bundle(str(tmp))


def test_no_code_names_the_old_bundle():
    """The CLI hands analog_menu.py the zip by name: a stale name or SDK would make every verb fail or misplan."""
    for f in [PKG / 'analog_cli.py', PKG / 'analog_menu.sh', PKG / 'analog_menu.ps1'] + \
            sorted((PKG / 'menu' / 'orchestrator').glob('*.py')):
        text = f.read_text(encoding='utf-8')
        assert 'f5042f0' not in text, f.name
    assert "str(BUNDLE_DIR / 'tinkerglass-0.5.0-dev-90f9dfc-shramko1.zip')" in (PKG / 'analog_cli.py').read_text(
        encoding='utf-8')
    assert not list(DIST.glob('tinkerglass-0.3.0-dev-f5042f0*'))


def test_older_folder_is_not_ours_any_more():
    """v0.5.4-v0.6.0 made the f5042f0 folder; the new #190 bundle gives v0.6.1 its own folder (older_ours, see test_ours)."""
    load_cli()
    import analog_menu as am
    p = am._plan(am.verify_bundle(str(ZIP)), am.INSTALL_MODS, am.FIRMWARE_MENU, True)
    assert p['dir'] == OUR_TGD['dir'] != V053_DIR


def test_patch_and_modification_notice_are_shipped():
    patch = (DIST / PATCH).read_text(encoding='utf-8')
    assert patch.startswith('diff --git a/mods/analog/channels.c b/mods/analog/channels.c\n')
    assert '+++ b/' in patch and patch.count('diff --git ') == 1
    notice = (DIST / 'NOTICE.tinkerglass').read_text(encoding='utf-8')
    readme = (DIST / 'README.md').read_text(encoding='utf-8')
    for text in (notice, readme, (PKG / 'NOTICE.md').read_text(encoding='utf-8')):
        assert 'Modified by Andrii Shramko on 2026-12-14' in text
    assert notice.index('Modified by Andrii Shramko') < notice.index('toolya — https://toolya.dev')
    for word in ('toolya — https://toolya.dev', 'Zuim', 'MacieGx', 'dmitrii-galantsev', 'rodrigoniebla-cyber',
                 'grom-labs', COMMIT, PATCH, NEW_SHA, 'reproducible'):
        assert word in readme, word
    assert 'unmodified' not in readme


# ------------------------------------------------------------------------------- v0.6.0: N3 and Goggles 2 dispatch
STUB_MODEL = r'''
import json, os, sys
a = sys.argv[1:]
mode = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'mode.txt')).read().strip()
if mode == 'garbage':
    print('not json at all')
    sys.exit(0)
if mode == 'hang':     # starts a grandchild (like bash or adb) and never answers
    import subprocess, time
    g = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])
    open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'grandchild.pid'), 'w').write(str(g.pid))
    time.sleep(120)
print('log line from the module', file=sys.stderr)
print(json.dumps({'contract': 1, 'protocol': 'menu-cli/1', 'version': 'v0.6.0-alpha', 'verb': a[0], 'ok': True,
                  'code': 'done', 'message': 'stub ' + a[0], 'firmware': '0900', 'model': 'ignored',
                  'session': None, 'ours': True, 'argv': a, 'lock_held': os.environ.get('ANALOG_LOCK_HELD')}))
'''


def model_cli(monkeypatch, tmp_path, product, stub_mode=None, folder='n3'):
    cli = load_cli()
    here = tmp_path / 'pkg'
    here.mkdir()
    if stub_mode:
        (here / 'models' / folder).mkdir(parents=True)
        (here / 'models' / folder / ('analog_cli_%s.py' % folder)).write_text(STUB_MODEL, encoding='utf-8')
        (here / 'models' / folder / 'mode.txt').write_text(stub_mode, encoding='utf-8')
    monkeypatch.setattr(cli, 'HERE', here)
    monkeypatch.setattr(cli, 'check_sums', lambda f: [])
    monkeypatch.setattr(cli, 'unlisted_code', lambda f: [])
    monkeypatch.setattr(cli, 'assistant_open', lambda: False)
    monkeypatch.setattr(cli, 'bring_up_adb', lambda run, adb, g, service_mode=True: ['SER1'])
    answers = {'ro.product.device': product, 'incremental': '1234'}
    monkeypatch.setattr(cli, 'adb_cmd', lambda adb, *a, **k: next(((0, v) for w, v in answers.items() if w in a[-1]),
                                                                    (1, '')))
    monkeypatch.setattr(cli, 'run_menu', lambda run, argv: pytest.fail('the Goggles 3 menu must not run here'))
    return cli


def test_n3_try_is_handed_to_the_module(monkeypatch, tmp_path, capsys):
    cli = model_cli(monkeypatch, tmp_path, 'e3t_zv300', 'ok')
    rc = cli.main(['try', '--json', '--accept-risk', '--no-service-mode', '--channel', 'R1', '--adb', 'adb',
                   '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'run'), '--label', 'panel-2'])
    o = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert rc == 0 and o['ok'] is True and o['code'] == 'done' and o['model'] == 'e3t_zv300', o
    assert o['version'] == 'v0.6.1-alpha' and o['protocol'] == 'menu-cli/1' and o['text'] == 'stub try'
    a = o['argv']
    assert a[0] == 'try' and a[a.index('--serial') + 1] == 'SER1' and a[a.index('--channel') + 1] == 'R1'
    assert '--accept-risk' in a and '--no-service-mode' in a and a[a.index('--label') + 1] == 'panel-2'
    assert o['lock_held'] == '1' and not (tmp_path / 'lock').exists()     # the dispatcher held and freed the lock


def test_g2_status_is_handed_to_the_module(monkeypatch, tmp_path, capsys):
    cli = model_cli(monkeypatch, tmp_path, 'e3t_zv900', 'ok', folder='g2')
    rc = cli.main(['status', '--json', '--adb', 'adb', '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'r')])
    o = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert rc == 0 and o['model'] == 'e3t_zv900' and o['argv'][0] == 'status', o


def test_model_without_module_refuses(monkeypatch, tmp_path, capsys):
    cli = model_cli(monkeypatch, tmp_path, 'e3t_zv900')
    rc = cli.main(['try', '--json', '--accept-risk', '--adb', 'adb', '--lock', str(tmp_path / 'lock'),
                   '--out', str(tmp_path / 'run')])
    o = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert rc == 3 and o['code'] == 'model_not_ready' and 'DJI Goggles 2' in o['text'], o
    assert not (tmp_path / 'lock').exists()


@pytest.mark.parametrize('verb', ['install', 'remove', 'boot-off', 'boot-on', 'pause', 'resume'])
def test_permanent_verbs_are_handed_to_the_model(monkeypatch, tmp_path, capsys, verb):
    cli = model_cli(monkeypatch, tmp_path, 'e3t_zv300', 'ok')
    rc = cli.main([verb, '--json', '--accept-risk', '--adb', 'adb', '--lock', str(tmp_path / 'lock'),
                   '--out', str(tmp_path / 'run')])
    o = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert rc == 0 and o['argv'][0] == verb and '--accept-risk' in o['argv'], o
    assert not (tmp_path / 'lock').exists()


def test_model_write_needs_risk_before_adb(monkeypatch, tmp_path, capsys):
    cli = model_cli(monkeypatch, tmp_path, 'e3t_zv300', 'ok')
    rc = cli.main(['install', '--json', '--adb', 'adb', '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'r')])
    o = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert rc == 2 and o['code'] == 'needs_risk' and 'argv' not in o, o


def test_module_without_json_answer_fails(monkeypatch, tmp_path, capsys):
    cli = model_cli(monkeypatch, tmp_path, 'e3t_zv300', 'garbage')
    rc = cli.main(['status', '--json', '--adb', 'adb', '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'r')])
    o = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert rc == 1 and o['ok'] is False and o['code'] == 'failed' and 'no answer' in o['text'], o


def test_unknown_model_still_refused(monkeypatch, tmp_path, capsys):
    cli = model_cli(monkeypatch, tmp_path, 'e3t_zv999')
    rc = cli.main(['status', '--json', '--adb', 'adb', '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'r')])
    o = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert rc == 3 and o['code'] == 'not_goggles3', o


def pid_alive(pid):
    if os.name == 'nt':
        r = subprocess.run(['tasklist', '/FI', 'PID eq %d' % pid, '/NH'], capture_output=True, text=True)
        return str(pid) in r.stdout
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def test_model_timeout_kills_the_whole_tree_before_the_lock_is_freed(monkeypatch, tmp_path, capsys):
    cli = model_cli(monkeypatch, tmp_path, 'e3t_zv300', 'hang')
    monkeypatch.setattr(cli, 'MODEL_TIMEOUT', 4)
    rc = cli.main(['status', '--json', '--adb', 'adb', '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'r')])
    o = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert rc == 1 and o['code'] == 'failed' and o['needs_power_cycle'] is True, o
    pid = int((tmp_path / 'pkg' / 'models' / 'n3' / 'grandchild.pid').read_text())
    assert not pid_alive(pid), 'the module\'s child outlived the timeout'
    assert not (tmp_path / 'lock').exists()
