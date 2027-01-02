# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks of what the security reading of v0.11.0 asked for (no goggles, no adb): tinkerglass' USB mode, which
opens a root shell to every program on the PC, comes on only after usb-on; the texts that say so; the ways out; the one
place that names the bundle; and the lock of analog_menu.sh.
Run: python -X utf8 -m pytest -q release/tests/test_security_reading_v0110.py"""
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

RELEASE = Path(__file__).resolve().parents[1]
PKG = RELEASE / 'v0.11.0'
MODULES = ('analog_menu', 'deploy_goggles3', 'tinkerglass_guard', '_paths', 'device_profiles', 'notices', 'usb_names',
           'bundle_pin')
OPEN = 'the root shell is open at the next power-on'
VERSION = '0.5.0-dev-0274146'


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_cli():
    # another release's tests in the same pytest run may have imported its own copies of these modules first
    for name in MODULES:
        sys.modules.pop(name, None)
    sys.path[:] = [p for p in sys.path if not p.replace('\\', '/').endswith('/menu/orchestrator')]
    sys.path.insert(0, str(PKG / 'menu' / 'orchestrator'))
    return load(PKG / 'analog_cli.py', 'analog_cli_v0110s')


# ------------------------------------------------------------------------------------------------ the goggles
class Goggles:
    """What tgd keeps on the goggles (device/runtime/tgd at 0274146), behind an adb that can go away at one call.

    usb: the text of state/usb_mode, None = no such file, which tgd takes for on. cut: (number of the call, does the
    goggles still do it, how it ends on the PC: 'cable' = adb answers an error, 'killed' = this program is ended)."""

    def __init__(self, cut=None, pending=False, usb_off='works', unhealthy=False, stuck=False):
        self.dir, self.ram, self.armed, self.disabled, self.running = None, False, False, False, False
        self.usb, self.data, self.ours = None, False, set()
        self.cut, self.pending, self.usb_off, self.unhealthy, self.stuck = cut, pending, usb_off, unhealthy, stuck
        self.calls, self.gone, self.log = 0, False, []
        self.mounted = 'ro'         # how /vendor is mounted, as /proc/mounts has it; None: no answer
        self.dji = {}               # what init says of DJI's services, 'running' when not named here
        self.receiver = False       # an analog_view runs
        self.boot_id, self.note = '0' * 8 + '-1111-4111-8111-' + '1' * 12, None        # this start; power_off_due of ours
        self.killed = self.dies_on_leaving = False      # the service's log says that a picture was killed, or will at a stop

    # what a power-off and on does
    def root_shell_open_after_power_on(self):
        return bool(self.dir and not self.ram and self.armed and not self.disabled and (self.usb or 'on') != 'off')

    def plug_in_again(self):
        self.cut, self.gone, self.running, self.pending, self.usb_off = None, False, False, False, 'works'
        self.killed, self.dji, self.mounted, self.boot_id = False, {}, 'ro', '2' + self.boot_id[1:]
        if self.ram:
            self.dir, self.ram = None, False

    # adb
    def _step(self, do, failed):
        self.calls += 1
        if self.gone or (self.cut and self.calls >= self.cut[0]):
            first, self.gone = not self.gone, True
            if first and self.cut[1]:
                do()
            if self.cut[2] == 'killed':
                raise KeyboardInterrupt
            return failed()
        return do()

    def shell(self, cmd, check=False, timeout=60):
        return self._step(lambda: self._shell(cmd.replace('ulimit -c 0; ', '', 1)),
                          lambda: "error: device 'X' not found\n")

    def push(self, local, remote):
        def failed():
            raise RuntimeError('push failed: no devices')
        return self._step(lambda: None, failed)

    pull = push

    def _shell(self, cmd):
        m = re.search(r"tgd(?:\.\w+)?'? (status|commit|start|settle|usb|arm|disarm|safe|stop|uninstall)\b([^;]*)", cmd)
        if m:
            if m.group(1) == 'status':
                return self._status() if self.dir else 'TG_NO_TGD\n'
            args = m.group(2).replace('2>&1', '').split()
            self.log.append(' '.join([m.group(1)] + [a for a in args if a in ('on', 'off', 'arm', 'disarm', '--ram')]))
            rc, text = getattr(self, '_' + m.group(1))(args)
            return '%s\nTG_RC=%d\n' % (text, rc)
        if cmd.startswith('getprop init.svc.'):
            return self.dji.get(cmd.split('init.svc.')[1], 'running') + '\n'
        if '/proc/mounts' in cmd:
            return '/dev/block/mmcblk0p16 /vendor ext4 %s,seclabel,relatime 0 0\n' % self.mounted if self.mounted else ''
        if 'power_off_due' in cmd:
            if cmd.startswith('cat '):
                return ''.join(i + '\n' for i in (self.note, self.boot_id) if i)
            assert cmd.startswith("cd '/data/shramko-analog' ") and "= '0 0 700 directory'" in cmd, cmd
            self.note = None if 'rm -f ./power_off_due' in cmd else self.boot_id
            return ''
        if cmd.startswith('pidof '):
            return '3390 4057\n' if self.receiver else ''
        if 'run/analog/service.log' in cmd:
            return 'KILLED\n' if self.killed and self.data else ''
        if cmd.startswith('getprop '):
            return {'ro.product.device': 'e3t_zv902', 'ro.dji.build.version': '10.00.67.17',
                    'ro.build.version.incremental': '38460'}.get(cmd.split()[1], '') + '\n'
        if cmd.startswith('id -u'):
            return '0\n'
        if cmd.startswith('stat -c '):
            path = cmd.split("'")[3]
            return '1000 1000 771 directory\n' if path == '/data' else \
                '0 0 700 directory\n' if path in self.ours else 'stat: %s: No such file or directory\n' % path
        if 'mkdir -m 0700' in cmd:
            self.ours.add(cmd.split("'")[1])
            return ''
        if 'STAGE_OK' in cmd:
            self.data = True
            return 'STAGE_OK\n'
        if 'usb_mode' in cmd:       # our own word in tgd's file, written and read
            if 'echo on >' in cmd:
                self.usb = 'on'
                return ''
            return (self.usb or '') + '\n'
        if cmd.startswith('for p in'):
            return ('/vendor/tinkerglass\n' if self.dir else '') + ('/data/tinkerglass\n' if self.data else '')
        if cmd.startswith('sha256sum'):
            return 'sha256sum: No such file or directory\n'
        there = re.match(r"\[ -[ef] '([^']+)' \] && echo", cmd)
        if there:
            p = there.group(1)
            return 'THERE\n' if (self.dir if p.startswith('/vendor/') else self.data if p == '/data/tinkerglass'
                                 else False) else ''
        return ''

    # tgd
    def _status(self):
        yes = {True: 'yes', False: 'no'}
        session = 'start, tgd 1 (%s), ui 2, %s, dir %s' % (
            VERSION, 'not yet healthy' if self.unhealthy else 'healthy', self.dir) if self.running else '-'
        return '\n'.join((
            'installed: yes', 'version: ' + VERSION, 'dir: ' + self.dir, 'mods: core.display 1.1.1 (core), analog 0.11.0',
            'ram: ' + yes[self.ram], 'armed: ' + yes[self.armed], 'disabled: ' + yes[self.disabled], 'attempts: 0 of 2',
            'usb: %s at boot start, not active now' % ('off' if self.usb == 'off' else 'on'), 'build: B',
            'build_installed: B', 'session: ' + session)) + '\n'

    def _commit(self, args):
        self.dir, self.ram, self.data = 'v1-ab', '--ram' in args, True
        return 0, 'installed v1-ab%s (install id %s, previous none)' % (' in RAM' if self.ram else '', 'a' * 32)

    def _start(self, args):
        self.running = True
        return 0, 'started'

    def _settle(self, args):
        if args[-1] == 'arm':
            if self.pending:
                return 1, 'v1-ab settled, but boot start: DJI has a saved command pending'
            self.armed = True
        return 0, 'kept v1-ab; boot start %s' % ('armed' if self.armed else 'off')

    def _usb(self, args):
        if args == ['off']:
            if self.usb_off == 'fails':
                return 1, 'cannot write /data/tinkerglass/state/usb_mode'
            if self.usb_off == 'works':
                self.usb = 'off'
            return 0, 'USB mode off at boot start'
        self.usb = None
        return 0, 'USB mode on at boot start'

    def _arm(self, args):
        self.armed = True
        return 0, 'boot start armed'

    def _disarm(self, args):
        self.armed = False
        return 0, 'boot start off'

    def _safe(self, args):
        self.disabled = args == ['on']
        return 0, 'kill switch'

    def _stop(self, args):
        if self.stuck:
            return 1, 'session did not stop'
        self.running, self.killed = False, self.killed or self.dies_on_leaving
        return 0, 'stopped'

    def _uninstall(self, args):
        if self.stuck:
            return 1, 'session did not stop'
        self.dir, self.usb, self.data, self.armed, self.running = None, None, False, False, False
        return 0, 'removed with config and data'


@pytest.fixture
def am(monkeypatch):
    load_cli()
    import analog_menu as m
    clock = [0.0]
    bundle = m.verify_bundle(m.default_zip())
    plan = m._plan(bundle, m.INSTALL_MODS, m.FIRMWARE_MENU, True)
    plan = dict(plan, files=plan['files'][:3], dir='v1-ab')         # three uploads show what forty do
    monkeypatch.setattr(m, 'verify_bundle', lambda z: bundle)
    monkeypatch.setattr(m, '_plan', lambda *a: plan)
    monkeypatch.setattr(m, 'CLOCK', lambda: clock[0])
    monkeypatch.setattr(m, 'SLEEP', lambda s: clock.__setitem__(0, clock[0] + s))
    monkeypatch.setattr(m.deploy_goggles3, 'selinux_permissive', lambda adb, log=None: True)
    monkeypatch.setattr(m.tinkerglass_guard, 'present', lambda *a, **k: False)
    return m


def install(am, g, tmp_path, said=None):
    return am.install(g, 'bundle.zip', True, str(tmp_path / 'backup'), said.append if said is not None else None)


# ------------------------------------------------------------------------------------------------ S1
@pytest.mark.parametrize('how', ['cable', 'killed'])
@pytest.mark.parametrize('done', [False, True], ids=['before the step', 'after the step'])
def test_an_install_cut_off_at_any_step_never_opens_the_root_shell(am, tmp_path, how, done):
    whole = Goggles()
    install(am, whole, tmp_path)
    assert whole.armed and whole.usb == 'off' and whole.calls > 20
    seen, at_once, later = set(), [], []
    for n in range(1, whole.calls + 1):
        g = Goggles(cut=(n, done, how))
        try:
            install(am, g, tmp_path)
        except (am.AnalogMenuError, KeyboardInterrupt):
            pass
        if g.root_shell_open_after_power_on():
            at_once.append((n, g.log[-1]))
        if not g.dir:
            continue
        seen.add(len(g.log))
        g.plug_in_again()
        res = am.boot_on(g)         # what a person does next with an install that does not start by itself
        assert g.armed
        if g.root_shell_open_after_power_on() or 'USB mode is off' not in res.get('usb_text', ''):
            later.append((n, g.log[-1]))
    assert at_once == [], '%s, install cut at call %s' % (OPEN, at_once)
    assert later == [], '%s after boot-on, install cut at call %s' % (OPEN, later)
    assert len(seen) >= 4       # it was cut after the commit, the USB step, the start and the settle


def test_not_armed_then_boot_on_keeps_the_root_shell_closed(am, tmp_path):
    g = Goggles(pending=True)       # DJI has a saved command pending: tgd does not arm
    with pytest.raises(am.AnalogMenuError) as e:
        install(am, g, tmp_path)
    assert g.dir and not g.armed
    g.plug_in_again()
    am.boot_on(g)
    assert g.armed and not g.root_shell_open_after_power_on(), OPEN + ' after "not armed" and boot-on'
    assert 'USB mode off' in str(e.value) and 'boot-on' in str(e.value)


def test_the_usb_mode_is_closed_right_after_the_commit(am, tmp_path):
    g = Goggles()
    install(am, g, tmp_path)
    assert g.log == ['commit', 'usb off', 'start', 'settle arm'], 'order: %s' % g.log


@pytest.mark.parametrize('usb_off', ['fails', 'says yes and does nothing'])
def test_an_install_that_cannot_close_it_is_taken_back(am, tmp_path, usb_off):
    g = Goggles(usb_off=usb_off)
    with pytest.raises(am.AnalogMenuError, match='USB mode could not be turned off.*taken back; the goggles run stock'):
        install(am, g, tmp_path)
    assert g.dir is None and 'start' not in g.log and 'settle arm' not in g.log
    g = Goggles(usb_off=usb_off, stuck=True)
    with pytest.raises(am.AnalogMenuError, match='taking it back failed.*does not start at power-on.*Remove'):
        install(am, g, tmp_path)
    assert g.dir and not g.armed and not g.root_shell_open_after_power_on()


@pytest.mark.parametrize('disabled', [False, True])
def test_boot_on_closes_a_mode_nobody_chose_and_says_so(am, disabled):
    g = Goggles()
    g.dir, g.disabled, g.armed = 'v1-ab', disabled, disabled       # `safe off` alone would start an armed one again
    said = []
    res = am.boot_on(g, said.append)
    assert not g.root_shell_open_after_power_on(), OPEN + ' after boot-on'
    assert g.log[0] == 'usb off' and g.log[-1] == 'arm'
    assert 'USB mode is off' in res['usb_text'] and res['usb_text'] in said


def test_boot_on_does_not_arm_when_the_mode_cannot_be_closed(am):
    g = Goggles(usb_off='fails')
    g.dir, g.disabled = 'v1-ab', True
    with pytest.raises(am.AnalogMenuError, match='its start at power-on was not switched on'):
        am.boot_on(g)
    assert not g.armed and g.disabled


def test_a_mode_the_person_chose_stays_and_is_told(am):
    g = Goggles()
    g.dir, g.usb = 'v1-ab', 'off'
    res = am.usb_mode(g, True)
    assert g.usb == 'on' and not g.root_shell_open_after_power_on()     # nothing starts at power-on yet
    assert 'only with a start at power-on' in res['usb_text'] and 'as root, without pairing' in res['usb_text']
    res = am.boot_on(g)
    assert g.usb == 'on' and g.root_shell_open_after_power_on()
    assert 'comes on at the next power-on' in res['usb_text'] and 'as root, without pairing' in res['usb_text']
    res = am.usb_mode(g, False)
    assert g.usb == 'off' and not g.root_shell_open_after_power_on() and 'USB mode is off' in res['usb_text']


# ------------------------------------------------------------------------------------------------ S2: the answers
def answer(monkeypatch, tmp_path, capsys, argv, res):
    cli = load_cli()
    monkeypatch.setattr(cli, 'check_sums', lambda f: [])
    monkeypatch.setattr(cli, 'unlisted_code', lambda f: [])
    monkeypatch.setattr(cli, 'assistant_open', lambda: False)
    monkeypatch.setattr(cli, 'bring_up_adb', lambda run, adb, g, service_mode=True: ['X'])
    monkeypatch.setattr(cli, 'adb_cmd', lambda adb, *a, timeout=30: (0, 'e3t_zv902\n'))
    monkeypatch.setattr(cli, 'power_fields', lambda st, cfg: ({'now': False, 'at_power_on': False}, False, False))
    monkeypatch.setattr(cli, 'run_menu', lambda run, a: (0, dict(res), ''))
    cli.main(argv + ['--json', '--adb', 'adb', '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'run')])
    return json.loads(capsys.readouterr().out.strip().splitlines()[-1])


def test_usb_on_says_that_it_opens_a_root_shell(monkeypatch, tmp_path, capsys):
    want = 'any program on this PC can then write or delete files on the goggles and run any command there as root, ' \
           'without pairing'
    asked = answer(monkeypatch, tmp_path, capsys, ['usb-on'], {})
    assert asked['code'] == 'needs_risk' and want in asked['text']      # before the person agrees
    done = answer(monkeypatch, tmp_path, capsys, ['usb-on', '--accept-risk'], {'state': 'on_at_power_on', 'tgd': {}})
    assert done['ok'] and want in done['text']


def test_the_answer_of_boot_on_says_what_the_next_power_on_does(monkeypatch, tmp_path, capsys):
    done = answer(monkeypatch, tmp_path, capsys, ['boot-on', '--accept-risk'],
                  {'state': 'on_at_power_on', 'tgd': {}, 'usb_text': "tinkerglass' own USB mode is off: ..."})
    assert done['ok'] and done['text'].endswith("tinkerglass' own USB mode is off: ...")


def test_no_pyc_is_read_for_any_module_of_the_menu(monkeypatch):
    cli = load_cli()
    monkeypatch.setattr(sys, 'pycache_prefix', None)
    monkeypatch.setattr(sys, 'dont_write_bytecode', False)
    with pytest.raises(cli.Refused):        # --goggles imports two modules before the menu itself is loaded
        cli.choose_goggles(type('R', (), {'say': lambda s, t: None})(), 'adb', [], 'Goggles3-NOBODY-HAS-THIS')
    assert sys.dont_write_bytecode and sys.pycache_prefix and not os.path.exists(sys.pycache_prefix)


# ------------------------------------------------------------------------------------------------ S3, N1 to N4
def test_the_sentence_about_selinux_only_where_it_is_true(am, tmp_path):
    back = 'switching them off and on sets it back'
    said = []
    install(am, Goggles(), tmp_path, said)
    assert not any(back in s for s in said) and any('again after every power-on' in s for s in said)
    said = []
    g = Goggles()
    am.try_ram(g, 'bundle.zip', said.append)
    assert g.ram and any(back in s for s in said)
    said = []
    am.uninstall(g, said.append, 'bundle.zip')
    assert g.dir is None and any(back in s for s in said)


@pytest.mark.parametrize('ram, step', [(False, 'run boot-off, switch the goggles off and on, then Remove again'),
                                       (True, 'nothing was removed: switch the goggles off and on, then End again')])
def test_a_session_that_does_not_stop_comes_with_a_next_step(am, ram, step):
    g = Goggles(stuck=True)
    g.dir, g.ram, g.running = 'v1-ab', ram, True
    with pytest.raises(am.AnalogMenuError) as e:
        am.uninstall(g, None, 'bundle.zip')
    assert step in str(e.value)


def test_the_way_out_says_what_happens_without_the_selinux_address(am, monkeypatch):
    monkeypatch.setattr(am.deploy_goggles3, 'selinux_permissive', lambda adb, log=None: False)
    g = Goggles()
    g.dir = 'v1-ab'
    for fn in (am.uninstall, am.boot_off):
        with pytest.raises(am.AnalogMenuError, match="nothing was changed. After a DJI update .* DJI's own menu"):
            fn(g)
    assert g.dir and g.log == []


def test_the_readme_says_what_the_code_does():
    text = ' '.join((PKG / 'README.md').read_text(encoding='utf-8').split())
    dist = ' '.join((PKG / 'menu/goggles-mods/dist-tinkerglass/README.md').read_text(encoding='utf-8').split())
    for wrong in ("the goggles switch to tinkerglass' USB mode at the next power-on", 'adb is there by itself.',
                  'the way out never depends on the firmware'):
        assert wrong not in text
    for right in ('Only `usb-on` turns that on', 'password is `tinkerglass`, and that is public', 'Leave Network off',
                  'What the receiver changes while it runs', 'One limit of `remove` and `boot-off`'):
        assert right in text
    assert 'Screen Cast does not switch the USB mode' in dist and 'default password is public' in dist


# ------------------------------------------------------------------------------------------------ N5 and the one place
def pin():
    return load(PKG / 'menu/orchestrator/bundle_pin.py', 'bundle_pin_v0110')


def test_the_bundle_is_the_pinned_one_and_named_in_one_place():
    p = pin()
    dist = PKG / 'menu/goggles-mods/dist-tinkerglass'
    assert [z.name for z in dist.glob('*.zip')] == [p.ZIP] == ['tinkerglass-%s-zv902-%s.zip' % (p.VERSION, p.TAG)]
    assert hashlib.sha256((dist / p.ZIP).read_bytes()).hexdigest() == p.SHA256
    cli = load_cli()
    import analog_menu
    assert (analog_menu.PINNED_ZIP, analog_menu.PINNED_SHA256) == (p.ZIP, p.SHA256)
    assert cli.PINNED_BUNDLE == p.VERSION and cli.PIN['ZIP'] == p.ZIP
    named = []
    for f in [f for f in PKG.rglob('*') if f.is_file() and 'runs' not in f.relative_to(PKG).parts] + \
            sorted(RELEASE.glob('build_*_v0.11.0.py')):
        data = f.read_bytes()
        if f.suffix != '.zip' and (p.ZIP.encode() in data or p.SHA256.encode() in data or b"'%s'" % p.TAG.encode() in data):
            named.append(f.name)
    assert sorted(named) == ['SHA256SUMS.txt', 'SHA256SUMS.txt', 'bundle_pin.py']       # the sums are written from it


def test_the_build_compares_the_mod_and_the_zip_with_the_pin(tmp_path):
    b = load(RELEASE / 'build_bundle_v0.11.0.py', 'build_bundle_v0110')
    p = b.read_pin()
    assert p['SHA256'] == pin().SHA256 and re.fullmatch('[0-9a-f]{40}', p['MOD_COMMIT'])
    mod = tmp_path / 'mod'
    mod.mkdir()
    (mod / 'mod.json').write_bytes(b'{}\n')
    with pytest.raises(b.Stop, match='SHA-256'):
        b.check_mod(mod, p)
    mine = dict(p, MOD_TREE_SHA256=b.tree_sha(mod))
    b.check_mod(mod, mine)
    git = ['git', '-C', str(mod), '-c', 'user.name=x', '-c', 'user.email=x@example.invalid', '-c', 'core.hooksPath=']
    subprocess.run(['git', 'init', '-q', str(mod)], check=True)
    subprocess.run(git + ['commit', '-q', '--allow-empty', '-m', 'other'], check=True)
    with pytest.raises(b.Stop, match='is at commit'):       # the right files in another commit are not the pin
        b.check_mod(mod, mine)
    b.check_pin(p['ZIP'], p['SHA256'], p)
    for name, sha in ((p['ZIP'], '0' * 64), ('other.zip', p['SHA256'])):
        with pytest.raises(b.Stop, match='bundle_pin.py names'):
            b.check_pin(name, sha, p)


# ------------------------------------------------------------------------------------------------ analog_menu.sh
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
needs_bash = pytest.mark.skipif(BASH is None, reason='needs bash')


FAKE_ADB = '''import os, sys, time
with open(os.environ['FAKE_ADB_LOG'], 'a') as f:
    f.write(' '.join(sys.argv[1:]) + chr(10))
if sys.argv[1:] == ['devices']:
    while not os.path.exists(os.environ['FAKE_ADB_GO']):
        time.sleep(0.05)
    print('List of devices attached')
    if os.environ.get('FAKE_ADB_DEVICE'):
        print(os.environ['FAKE_ADB_DEVICE'] + chr(9) + 'device')
'''


def fake_adb(tmp_path):
    """(program, the environment it needs). It says what it was asked in adb.log and answers `devices` once `go` is there."""
    (tmp_path / 'fake_adb.py').write_text(FAKE_ADB, encoding='utf-8')
    if os.name == 'nt':
        adb = tmp_path / 'adb.cmd'
        adb.write_text('@"%s" -I "%s" %%*\n' % (sys.executable, tmp_path / 'fake_adb.py'), encoding='utf-8')
    else:
        adb = tmp_path / 'adb'
        adb.write_text('#!/bin/sh\nexec "%s" -I "%s" "$@"\n' % (sys.executable, tmp_path / 'fake_adb.py'), encoding='utf-8')
        adb.chmod(0o755)
    return adb, {'FAKE_ADB_LOG': str(tmp_path / 'adb.log'), 'FAKE_ADB_GO': str(tmp_path / 'go')}


def start_sh(tmp_path, *args, package=PKG, **more):
    """analog_menu.sh with an adb that sees no goggles, unless FAKE_ADB_DEVICE names one, once the file `go` is there."""
    adb, own = fake_adb(tmp_path)
    env = dict(os.environ, ANALOG_ADB=adb.as_posix(), ANALOG_OUT=(tmp_path / 'out').as_posix(),
               ANALOG_PY=Path(sys.executable).as_posix(), ANALOG_LOCK=(tmp_path / 'lock').as_posix(),
               USERPROFILE=str(tmp_path), HOME=str(tmp_path), **own)
    env.pop('ANALOG_GGL_SETUP', None)
    env.update(more)
    return subprocess.Popen([BASH, (package / 'analog_menu.sh').as_posix(), *(args or ['status'])], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace')


def owner(pid):
    return 'analog v0.11.0-alpha install, pid %d, %s\n' % (pid, time.strftime('%Y-%m-%d %H:%M:%S'))


@needs_bash
def test_the_shell_menu_clears_a_lock_that_is_nobodys_and_holds_its_own(tmp_path):
    cli = load_cli()
    p = subprocess.Popen([sys.executable, '-c', 'pass'])
    p.wait()
    lock = tmp_path / 'lock'
    lock.mkdir()
    (lock / 'owner').write_text(owner(p.pid), encoding='utf-8')
    sh = start_sh(tmp_path)
    try:
        t0, line = time.time(), ''
        while sh.poll() is None and time.time() - t0 < 25 and ' status, pid ' not in line:
            time.sleep(0.1)
            line = cli.lock_owner(lock)[0] or ''
        assert ' status, pid ' in line, 'the leftover lock stopped it: %r' % line
        assert cli.owner_works(line)            # the other programs take this session for a working one
        with pytest.raises(cli.Refused, match='another session holds'):
            cli.take_lock(lock, 'install')
    finally:
        (tmp_path / 'go').write_text('')
        text = sh.communicate(timeout=60)[0]
    assert sh.returncode == 3 and 'not in service mode' in text, text[-300:]
    assert not lock.exists()


@needs_bash
def test_the_shell_menu_waits_for_a_session_that_works(tmp_path):
    lock = tmp_path / 'lock'
    lock.mkdir()
    mine = owner(os.getpid())
    (lock / 'owner').write_text(mine, encoding='utf-8')
    (tmp_path / 'go').write_text('')
    sh = start_sh(tmp_path)
    text = sh.communicate(timeout=60)[0]
    assert sh.returncode == 3 and 'another session holds' in text and 'wait until it has ended' in text, text[-300:]
    assert (lock / 'owner').read_text(encoding='utf-8') == mine
