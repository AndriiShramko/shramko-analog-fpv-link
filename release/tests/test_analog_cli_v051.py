# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks of release/v0.5.1/analog_cli.py (no goggles): every way out prints one JSON line and changes
nothing. Run: python -X utf8 -m pytest -q release/tests/test_analog_cli_v051.py"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[1] / 'v0.5.1'


def run(pkg, *args, env=None):
    r = subprocess.run([sys.executable, '-X', 'utf8', str(pkg / 'analog_cli.py'), *args, '--json'],
                       capture_output=True, text=True, timeout=60, env=env)
    last = r.stdout.strip().splitlines()[-1]
    return r.returncode, json.loads(last)


@pytest.fixture
def pkg(tmp_path):
    dst = tmp_path / 'v0.5.1'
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
    z = pkg / 'menu/goggles-mods/dist-tinkerglass/tinkerglass-0.3.0-dev-f5042f0.zip'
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
    assert o['label'] == 'panel-1' and o['pinned_bundle'] == '0.3.0-dev-f5042f0'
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
    spec = importlib.util.spec_from_file_location('analog_cli_v051', PKG / 'analog_cli.py')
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
    (lock / 'owner').write_text('analog v0.5.1-alpha install, pid %d, 2026-12-13 10:00:00\n' % dead.pid,
                                encoding='utf-8')
    rc, o = run(pkg, 'status', '--adb', str(tmp_path / 'no-adb.exe'), '--lock', str(lock),
                '--out', str(tmp_path / 'run'))
    assert o['code'] == 'refused' and 'adb does not run' in o['text'], o      # got past the lock
    assert not lock.exists()


def test_live_lock_is_never_taken(pkg, tmp_path):
    import os
    lock = tmp_path / 'lock'
    lock.mkdir()
    (lock / 'owner').write_text('analog v0.5.1-alpha install, pid %d, 2026-12-13 10:00:00\n' % os.getpid(),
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
