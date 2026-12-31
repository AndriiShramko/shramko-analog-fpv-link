# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks of what release/v0.11.0 changed against v0.7.0 (no goggles, no adb): the lock a session left behind,
two goggles with one serial number, SELinux that refuses to be read, and the newer tinkerglass' answers in text.
Run: python -X utf8 -m pytest -q release/tests/test_known_faults_v0110.py"""
import hashlib
import importlib.util
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[1] / 'v0.11.0'
MODULES = ('analog_menu', 'deploy_goggles3', 'tinkerglass_guard', '_paths', 'device_profiles', 'notices', 'usb_names')


def load_cli():
    # another release's tests in the same pytest run may have imported its own copies of these modules first
    for name in MODULES:
        sys.modules.pop(name, None)
    sys.path[:] = [p for p in sys.path if not p.replace('\\', '/').endswith('/menu/orchestrator')]
    sys.path.insert(0, str(PKG / 'menu' / 'orchestrator'))
    spec = importlib.util.spec_from_file_location('analog_cli_v0110', PKG / 'analog_cli.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def line(pid, when=None):
    return 'analog v0.11.0-alpha install, pid %d, %s\n' % (
        pid, time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(when)))


def dead_pid():
    p = subprocess.Popen([sys.executable, '-c', 'pass'])
    p.wait()
    return p.pid


# ------------------------------------------------------------------------------------------------ the lock (B-124)
@pytest.mark.parametrize('owner', ['none', 'empty', 'someone', 'dead', 'number given to another program'])
def test_a_lock_that_is_nobodys_is_taken(monkeypatch, tmp_path, owner):
    cli = load_cli()
    monkeypatch.setattr(cli, 'OWNER_GRACE_S', 0.3, raising=False)
    lock = tmp_path / 'lock'
    lock.mkdir()
    text = {'none': None, 'empty': '', 'someone': 'someone else', 'dead': line(dead_pid()),
            # this very process lives, but it was started long after that line was written
            'number given to another program': line(os.getpid(), time.time() - 40 * 86400)}[owner]
    if text is not None:
        (lock / 'owner').write_text(text, encoding='utf-8')
    cli.take_lock(lock, 'status')
    assert ', pid %d, ' % os.getpid() in (lock / 'owner').read_text(encoding='utf-8')
    cli.free_lock(lock)
    assert list(tmp_path.iterdir()) == []       # nothing of the old lock is left lying around


def test_a_working_session_keeps_its_lock(tmp_path):
    cli = load_cli()
    lock = tmp_path / 'lock'
    lock.mkdir()
    mine = line(os.getpid())
    (lock / 'owner').write_text(mine, encoding='utf-8')
    with pytest.raises(cli.Refused, match='another session holds') as e:
        cli.take_lock(lock, 'install')
    assert e.value.code == 'busy' and (lock / 'owner').read_text(encoding='utf-8') == mine


def test_a_lock_being_made_right_now_is_not_taken(tmp_path):
    """A program makes the folder first and writes its line a moment later."""
    cli = load_cli()
    lock = tmp_path / 'lock'
    lock.mkdir()
    t = threading.Timer(0.4, lambda: (lock / 'owner').write_text(line(os.getpid()), encoding='utf-8'))
    t.start()
    try:
        with pytest.raises(cli.Refused) as e:
            cli.take_lock(lock, 'install')
    finally:
        t.join()
    assert e.value.code == 'busy' and (lock / 'owner').exists()


def test_a_lock_made_by_another_program_meanwhile_is_put_back(tmp_path):
    cli = load_cli()
    old, lock = tmp_path / 'old', tmp_path / 'lock'
    old.mkdir()
    lock.mkdir()
    (lock / 'owner').write_text(line(os.getpid()), encoding='utf-8')
    cli.clear_lock(lock, cli.lock_owner(old)[1])        # judged one folder, found another
    assert (lock / 'owner').exists() and sorted(p.name for p in tmp_path.iterdir()) == ['lock', 'old']


def test_when_a_process_was_started():
    cli = load_cli()
    before = time.time()
    p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
    try:
        assert before - 2 <= cli.process_started(p.pid) <= time.time() + 1
    finally:
        p.kill()
        p.wait()


# ------------------------------------------------------------------------------------------------ two goggles
class Run:
    def __init__(self):
        self.said = []

    def say(self, text):
        self.said.append(text)


def two(monkeypatch, models, bus):
    """adb lists one device per model, all with the same serial number; `bus`: (name, shows adb)."""
    cli = load_cli()
    asked = []

    def adb_cmd(adb, *args, timeout=30):
        asked.append(args)
        if args[0] == 'devices':
            return 0, 'List of devices attached\n' + ''.join(
                'SAME  device product:p model:m device:d transport_id:%d\n' % (i + 1) for i in range(len(models)))
        assert args[0] == '-t', args        # never by the serial two devices share
        model = models[int(args[1]) - 1]
        return (0, model + '\n') if model else (1, '')
    monkeypatch.setattr(cli, 'adb_cmd', adb_cmd)
    sys.path.insert(0, str(PKG / 'menu' / 'orchestrator'))
    import usb_names
    monkeypatch.setattr(usb_names, 'goggles_on_bus', lambda: [{'name': n, 'adb': a, 'path': None} for n, a in bus])
    return cli, asked


G3, INTEGRA = 'e3t_zv902', 'e3t_zv901'


@pytest.mark.parametrize('models, bus, transport', [
    ([G3, INTEGRA], [('Goggles3-A', True), ('GogglesIntegra-1', True)], '1'),
    ([INTEGRA, G3], [('GogglesIntegra-1', True), ('Goggles3-A', True)], '2'),
    ([INTEGRA, G3], [('GogglesIntegra-1', True), ('Goggles3-A', True), ('Goggles3-B', False)], '2'),
])
def test_the_goggles_named_on_usb_are_taken(monkeypatch, models, bus, transport):
    cli, _asked = two(monkeypatch, models, bus)
    assert cli.choose_goggles(Run(), 'adb', ['SAME', 'SAME'], 'Goggles3-A') == ('SAME', transport)


@pytest.mark.parametrize('models, bus, want, code', [
    ([G3, INTEGRA], [('Goggles3-A', True), ('GogglesIntegra-1', True)], None, 'refused'),
    ([G3, INTEGRA], [('Goggles3-A', True), ('GogglesIntegra-1', True)], 'Goggles3-Z', 'wrong_device'),
    ([G3, G3], [('Goggles3-A', True), ('Goggles3-B', True)], 'Goggles3-A', 'wrong_device'),       # one model twice
    ([G3, ''], [('Goggles3-A', True), ('Goggles3-B', True)], 'Goggles3-A', 'wrong_device'),       # one says nothing
    ([G3, INTEGRA], [('Goggles3-A', True), ('', True)], 'Goggles3-A', 'wrong_device'),            # a nameless rival
    ([G3, INTEGRA], [('Goggles3-A', False), ('Goggles3-B', True), ('GogglesIntegra-1', True)], 'Goggles3-A',
     'needs_service_mode'),                                                                       # the other one has adb
])
def test_a_doubt_about_the_goggles_refuses(monkeypatch, models, bus, want, code):
    cli, _asked = two(monkeypatch, models, bus)
    with pytest.raises(cli.Refused) as e:
        cli.choose_goggles(Run(), 'adb', ['SAME', 'SAME'], want)
    assert e.value.code == code


def test_every_command_goes_to_the_chosen_goggles_and_the_build_is_checked(monkeypatch, tmp_path, capsys):
    cli, asked = two(monkeypatch, [INTEGRA, G3], [('GogglesIntegra-1', True), ('Goggles3-A', True)])
    monkeypatch.setattr(cli, 'check_sums', lambda f: [])
    monkeypatch.setattr(cli, 'unlisted_code', lambda f: [])
    monkeypatch.setattr(cli, 'assistant_open', lambda: False)
    monkeypatch.setattr(cli, 'bring_up_adb', lambda run, adb, g, service_mode=True: ['SAME', 'SAME'])
    menu = []
    monkeypatch.setattr(cli, 'run_menu', lambda run, argv: menu.append(argv) or (0, {'state': 'not_installed'}, ''))
    args = ['status', '--json', '--adb', 'adb', '--goggles', 'Goggles3-A', '--lock', str(tmp_path / 'lock'),
            '--out', str(tmp_path / 'run')]
    assert cli.main(args) == 0
    assert all(a[:2] == ('-t', '2') for a in asked if a[0] != 'devices' and 'getprop ro.product.device' not in a[-1])
    assert menu and all(a[a.index('--transport') + 1] == '2' for a in menu)
    menu.clear()
    assert cli.main(args + ['--expect-incremental', '99999']) == 3 and menu == []
    assert '"wrong_device"' in capsys.readouterr().out.strip().splitlines()[-1]


def test_names_on_the_usb_list_of_windows():
    load_cli()
    import usb_names
    dji = 'USB\\VID_2CA3&PID_0020'
    adb = 'USB\\Class_ff&SubClass_42&Prot_01'
    nodes = [{'id': dji + '\\SAME', 'parent': 'HUB', 'ids': [], 'name': 'Goggles3-A'},
             {'id': dji + '&MI_02\\6&1&0&0002', 'parent': dji + '\\SAME', 'ids': [adb], 'name': 'ADB'},
             {'id': dji + '\\6&2&0&3', 'parent': 'HUB', 'ids': [], 'name': 'GogglesIntegra-1'},
             {'id': dji + '&MI_00\\6&2&0&0000', 'parent': dji + '\\6&2&0&3', 'ids': ['USB\\Class_e0'], 'name': ''},
             {'id': 'USB\\VID_18D1&PID_4EE7\\PHONE', 'parent': 'HUB', 'ids': [adb], 'name': 'Phone'}]
    got = {d['name']: d['adb'] for d in usb_names.goggles_on_bus('win32', lambda: nodes)}
    assert got == {'Goggles3-A': True, 'GogglesIntegra-1': False}
    with pytest.raises(LookupError):
        usb_names.goggles_on_bus('win32', lambda: [])       # could not look is not "nothing there"


# ------------------------------------------------------------------------------------------------ SELinux (B-051)
class Shell:
    """A root shell that keeps or drops the error lines as the command asked for."""

    def __init__(self, out, err=''):
        self.out, self.err = out, err

    def shell(self, cmd, check=False, timeout=60):
        return self.out + ('' if '2>/dev/null' in cmd else self.err)


DENIED = "getenforce: Couldn't get enforcing status: Permission denied\ncat: /sys/fs/selinux/enforce: Permission denied\n"


@pytest.mark.parametrize('out, err, want', [
    ('', DENIED, 'enforcing'),                                                      # straight after a power-on
    ('', '/system/bin/sh: getenforce: Permission denied\n', 'enforcing'),
    ('Enforcing\n1', '', 'enforcing'),
    ('Permissive\n0', '', 'permissive'),
    ('Enforcing\n0', '', None),
    ('', '', None),
    ('', 'error: closed\n', None),
    ('', 'cat: /data/x: Permission denied\n', None),                                # another file says nothing about it
])
def test_selinux_that_refuses_to_be_read_is_on(out, err, want):
    load_cli()
    import deploy_goggles3 as dg
    assert dg.selinux_read(Shell(out, err)) == want
    if want == 'enforcing':
        assert dg._selinux_is_permissive(Shell(out, err)) is False


# ------------------------------------------------------------------------------------------------ tgd that answers in text
STATUS = '''tgd: 0.5.0-dev-0274146
installed: yes
version: 0.5.0-dev-0274146
dir: v0.5.0-dev-0274146-ed22a8da
mods: core.display 1.1.1 (core), core.hub 1.0.0 (core), analog 0.11.0
other_versions: -
tree: /vendor/tinkerglass
ram: no
boot_start_installed: yes
boot_trigger: not readable
armed: yes
disabled: no
attempts: 0 of 2
usb: off at boot start, not active now
build: B
build_installed: B
last_boot: started
last_crash: -
battery: 80%, 31.0 C
session: boot, tgd 2351 (0.5.0-dev-0274146), ui 2404, healthy, dir v0.5.0-dev-0274146-ed22a8da
health: ui 2404, 9 of 9 modules, 100 frames, 5 s
stock_ui: stopped
vendor_ro: yes
{"ok":false,"error":"tinkerglass 0.5.0 on the goggles needs a newer tinkerglass web app"}
'''


def test_the_status_text_reads_as_the_old_json():
    load_cli()
    import analog_menu as am
    st = am.status_from_text(STATUS)
    assert st['installed'] and st['armed'] and not st['ram'] and st['attempts_max'] == 2
    assert st['mods'][0] == {'id': 'core.display', 'version': '1.1.1', 'kind': 'core'}
    assert st['mods'][-1] == {'id': 'analog', 'version': '0.11.0', 'kind': 'mod'}
    assert am.state_word(st) == 'on_at_power_on' and am.is_healthy(st)
    assert am.session_of(st) == {'running': True, 'healthy': True, 'mode': 'boot'}
    assert am.usb_summary(st) == {'now': False, 'at_power_on': False}
    waiting = am.status_from_text(STATUS.replace(', healthy,', ', not yet healthy,'))
    assert am.session_of(waiting) == {'running': True, 'healthy': False, 'mode': 'boot'}


@pytest.mark.parametrize('cut', ['armed: yes\n', 'attempts: 0 of 2\n', 'session: boot, tgd 2351'])
def test_half_a_status_is_no_status(cut):
    load_cli()
    import analog_menu as am
    assert cut in STATUS and am.status_from_text(STATUS.replace(cut, '')) is None


@pytest.mark.parametrize('name, out, want', [
    ('commit', 'I tgd copying\ninstalled v1-ab (install id %s, previous none)\nTG_RC=0\n' % ('a' * 32),
     {'ok': True, 'dir': 'v1-ab', 'ram': False, 'install_id': 'a' * 32}),
    ('commit', 'installed v1-ab in RAM (install id %s, previous none)\nTG_RC=0\n' % ('b' * 32), {'ok': True, 'ram': True}),
    ('settle', 'kept v1-ab; boot start armed\nTG_RC=0\n', {'ok': True, 'boot': 'armed'}),
    ('settle', 'kept v1-ab; boot start off\nTG_RC=0\n', {'ok': True, 'boot': 'off'}),
    ('uninstall', 'removed with config and data; 1 version(s) still in use stay on /vendor until idle\nTG_RC=0\n',
     {'ok': True, 'left': 1}),
    ('stop', 'stopped, but the stock UI does not run (init did not start it)\nTG_RC=3\n', {'ok': False, 'rc': 3}),
    ('commit', 'hash mismatch: bin/tgd\nTG_RC=1\n', {'ok': False, 'error': 'hash mismatch: bin/tgd'}),
    ('stop', '{"ok":true}\nTG_RC=0\n', {'ok': True}),                                        # the tgd of v0.7.0
    ('stop', '{"ok":false,"error":"x"}\nTG_RC=1\n', {'ok': False, 'error': 'x'}),
])
def test_what_a_tgd_command_answers(name, out, want):
    load_cli()
    import analog_menu as am
    got = am.tgd_answer(name, out)
    assert {k: got.get(k) for k in want} == want


@pytest.mark.parametrize('out', ['', 'TG_NOT_OUR_DIR\n', 'sh: tgd: not found\nTG_RC=127\n', 'Killed\nTG_RC=137\n'])
def test_no_answer_is_never_a_yes(out):
    load_cli()
    import analog_menu as am
    got = am.tgd_answer('uninstall', out)
    assert got['ok'] is False and 'no answer' in got['error']


def test_the_install_plan_is_upstreams_own():
    """dir and index as makePlan of tinkerglass 0274146 gives them for the same bundle, mods and firmware."""
    load_cli()
    import analog_menu as am
    p = am._plan(am.verify_bundle(am.default_zip()), am.INSTALL_MODS, am.FIRMWARE_MENU, True)
    assert p['dir'] == 'v0.5.0-dev-0274146-488c133e' and len(p['files']) == 40
    assert hashlib.sha256(p['index'].encode()).hexdigest() == \
        'fb7741dfbdaee68cad049edef4059621c18d866b3435944b60f84c5dad6fda94'


@pytest.mark.parametrize('rev', ['0542', '0541', '0540'])
def test_the_guard_knows_every_usb_mode(rev):
    load_cli()
    import tinkerglass_guard as g
    ids = ['USB\\VID_2CA3&PID_0020&REV_' + rev]
    assert g.detect('win32', windows_paths=lambda: [], hardware_ids=lambda: ids) is True
    assert g.detect('win32', windows_paths=lambda: [], hardware_ids=lambda: ['USB\\VID_2CA3&PID_0020&REV_0404']) is False
