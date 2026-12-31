# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks of the safety rules of v0.11.0, each written so that it fails when its rule is taken out (no goggles, no
adb): firmware and model, the backup before the first write, no start at power-on without the health check, the sums of the
bundle and the package, DJI Assistant 2, an unhealthy install taken back, what `remove` says, the battery, and the lines that
tell a person to keep the goggles on. The goggles are the simulated ones of test_security_reading_v0110.py, with DJI's two
start files, a battery and a firmware added.
Run: python -X utf8 -m pytest -q release/tests/test_safety_rules_v0110.py"""
import datetime
import hashlib
import json
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

from test_security_reading_v0110 import BASH, PKG, Goggles, am, install, load, load_cli, needs_bash, start_sh  # noqa: F401

CACHE = '/cache/upgrade_test/'
OURS = '/data/shramko-analog'
START_FILES = {CACHE + 'upgrade_info': b'what DJI wrote', CACHE + 'UP_INFO_BLK_UP_TEST_SAVED_CMD': b'and a command'}
READS = ('date ', 'getprop ', 'id -u', 'stat ', 'cat ', 'sha256sum ', 'tail ', 'head ', 'wc ', 'ls ', 'getenforce', '[ -e ', '[ -f ',
         'for p in', 'for d in', 'if [ -x ')
G3, FW_1600 = 'e3t_zv902', ('10.00.67.17', '38460')
OTHER_FW = [('10.00.67.17', '99999'), ('10.00.99.01', '38460'), ('10.00.60.00', '32055')]     # the last one: 01.00.1400


# Lines of DJI's log as they were on our Goggles 3 (01.00.1600) in the night of 28 to 29.12.2026; both percentages stayed at 100
VOLTAGE = ('%s.980  5943  5996 I DUSS70  : [app_utils] handleGetBatteryInfoCb() line 71: IntegratedBatteryManager: get battery '
           'dynamic info: voltage[%smv], percent[100], temp[270]\n')
SOC = ('%s.293  1271  1271 I DUSS7F  : 1,10,real_soc:100,bat_on_charge:0,full_capacity:2,batery_circle_time:0,current:0,'
       'temperature:270,bat_in_pos:0,authen_state:1,len:43\n')
READ_BATTERY = (r"date '\+%Y-%m-%d %H:%M:%S'; tail -c (\d+) '/blackbox/system/system\.log' 2>/dev/null \| "
                r"grep -a '([^']+)' \| tail -n 1")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def dji_log(clock, mv, age, voltage=VOLTAGE):
    """What DJI's log ends with at `clock`: the voltage `mv`, `age` seconds old (None: no such line), after a full battery's
    voltage a second before it, and always 100 percent."""
    def stamp(seconds):
        now = datetime.datetime.strptime(clock, '%Y-%m-%d %H:%M:%S')
        return (now - datetime.timedelta(seconds=seconds)).strftime('%m-%d %H:%M:%S')
    lines = [] if mv is None else [VOLTAGE % (stamp(age + 1), 8144), voltage % (stamp(age), mv)]
    return ''.join([SOC % stamp(2)] + lines + [SOC % stamp(0)])


class Stock(Goggles):
    """`events`: every change in its order (SELinux, folders, copies, uploads, tgd) and every line the program said."""

    def __init__(self, battery=7976, firmware=FW_1600, model=G3, owners=None, bad_copy=False, bad_pull=False, leaves=False,
                 vendor_open=False, answers=None, battery_age=1, clock='2026-12-29 03:38:00', **k):
        super().__init__(**k)
        self.battery_age, self.clock = battery_age, clock       # battery: mV
        self.battery, self.firmware, self.model, self.owners = battery, firmware, model, owners or {}
        self.bad_copy, self.bad_pull, self.leaves, self.vendor_open = bad_copy, bad_pull, leaves, vendor_open
        self.flying, self.dji = False, 'running'    # an O4 aircraft was armed; what init says of DJI's two services
        self.answers = answers or {}        # tgd's command -> (exit code, its line), None: no answer comes
        self.files, self.events = dict(START_FILES), []

    def changes(self):
        return [e for e in self.events if e[0] != 'said']

    def said(self, text):
        self.events.append(('said', text))

    def lines(self):
        return [e[1] for e in self.events if e[0] == 'said']

    def push(self, local, remote):
        def do():
            self.files[remote] = Path(local).read_bytes()
            self.events.append(('push', remote))
        return self._step(do, lambda: pytest.fail('cut'))

    def pull(self, remote, local):
        self._step(lambda: Path(local).write_bytes(b'cut off' if self.bad_pull else self.files[remote]), None)

    def _shell(self, cmd):
        if not cmd.startswith(READS) and ' status 2>&1' not in cmd:
            self.events.append(('sh', cmd))
        path = (re.findall(r"'(/[^']*)'", cmd) or [''])[0]
        name = re.search(r"tgd(?:\.\w+)?'? (commit|start|settle|stop|uninstall)\b", cmd)
        if name and name.group(1) in self.answers:
            answer = self.answers[name.group(1)]
            if name.group(1) == 'commit' and (answer is None or answer[0] == 3):
                self._commit([])            # it does its work, whatever is heard of it
            return 'adb timed out after 90 s' if answer is None else '%s\nTG_RC=%d\n' % (answer[1], answer[0])
        if cmd.startswith('getprop init.svc.'):
            return self.dji + '\n'
        if cmd.endswith('echo FLYING'):
            return 'FLYING\n' if self.flying else ''
        if cmd.startswith('getprop '):
            return {'ro.product.device': self.model, 'ro.dji.build.version': self.firmware[0],
                    'ro.build.version.incremental': self.firmware[1]}.get(cmd.split()[1], '') + '\n'
        if path == '/blackbox/system/system.log':
            text, how = dji_log(self.clock, self.battery, self.battery_age), re.fullmatch(READ_BATTERY, cmd)
            if not how:
                return text             # any other way to read it finds the 100 percent
            rows = [r for r in text[-int(how.group(1)):].splitlines(True) if how.group(2) in r]
            return self.clock + '\n' + ''.join(rows[-1:])
        if cmd.startswith('stat -c ') and path in self.owners:
            return self.owners[path] + '\n'
        if cmd.startswith('sha256sum ') and path:
            return '%s  %s\n' % (sha(self.files[path]), path) if path in self.files else 'sha256sum: %s: No such file\n' % path
        if cmd.startswith('wc ') and path in self.files:
            return '%d\n' % len(self.files[path])
        if cmd.startswith(('cat ', 'head ')) and path in self.files:
            return self.files[path].decode()
        if cmd.startswith('cp '):
            self.files[re.findall(r"'(/[^']*)'", cmd)[1]] = b'half of it' if self.bad_copy else self.files[path]
            return ''
        if cmd.startswith('[ -f ') and path in self.files:
            return 'YES\n'
        return super()._shell(cmd)

    def _status(self):
        return super()._status() + 'vendor_ro: %s\n' % ('no' if self.vendor_open else 'yes')

    def _uninstall(self, args):
        if self.leaves:
            return 0, 'removed with config and data'
        return super()._uninstall(args)


@pytest.fixture
def menu(am, monkeypatch):      # noqa: F811
    monkeypatch.setattr(am.deploy_goggles3, 'selinux_permissive',
                        lambda adb, log=None: adb.events.append(('sh', 'SELinux permissive')) or True)
    return am


def put_on(am, g, tmp_path):    # noqa: F811
    return am.install(g, 'bundle.zip', True, str(tmp_path / 'backup'), g.said)


COMMANDS = {
    'install': lambda am, g, tmp: put_on(am, g, tmp),
    'try': lambda am, g, tmp: am.try_ram(g, 'bundle.zip', g.said),
    'remove': lambda am, g, tmp: am.uninstall(g, g.said, 'bundle.zip'),
    'boot-on': lambda am, g, tmp: am.boot_on(g, g.said),
    'usb-on': lambda am, g, tmp: am.usb_mode(g, True, g.said),
    'resume': lambda am, g, tmp: am.resume(g, g.said),
}


# ------------------------------------------------------------------------------------------------ the right goggles
@pytest.mark.parametrize('firmware', OTHER_FW, ids=['other build', 'other DJI number', '01.00.1400'])
@pytest.mark.parametrize('command', ['install', 'try', 'boot-on', 'usb-on', 'resume'])
def test_no_firmware_but_01_00_1600_is_changed(menu, tmp_path, command, firmware):
    g = Stock(firmware=firmware)
    if command not in ('install', 'try'):
        g.dir = 'v1-ab'
    with pytest.raises(menu.AnalogMenuError, match='firmware'):
        COMMANDS[command](menu, g, tmp_path)
    assert g.changes() == [] and g.log == []


@pytest.mark.parametrize('command', ['install', 'try', 'remove'])
def test_no_other_model_is_changed_by_the_menu(menu, tmp_path, command):
    g = Stock(model='e3t_zv901')
    with pytest.raises(menu.AnalogMenuError, match='not DJI Goggles 3'):
        COMMANDS[command](menu, g, tmp_path)
    assert g.changes() == []


# ------------------------------------------------------------------------------------------------ the backup
def test_the_backup_is_whole_before_the_first_write(menu, tmp_path):
    g = Stock()
    put_on(menu, g, tmp_path)
    first = next(i for i, e in enumerate(g.changes()) if OURS not in e[1] and e[1] != 'SELinux permissive' and e[1] != 'sync')
    assert ('push', OURS + '/backup/manifest.json') in g.changes()[:first], g.changes()[:first + 1]
    listed = json.loads((tmp_path / 'backup' / 'manifest.json').read_text(encoding='utf-8'))['files']
    assert {f['path']: f['sha256_goggles'] for f in listed} == {p: sha(d) for p, d in START_FILES.items()}
    for p, data in START_FILES.items():         # on the PC and on the goggles
        assert (tmp_path / 'backup' / p.split('/')[-1]).read_bytes() == g.files[OURS + '/backup/' + p.split('/')[-1]] == data


@pytest.mark.parametrize('wrong, words', [({'bad_copy': True}, 'on the goggles does not match the original'),
                                          ({'bad_pull': True}, 'on this PC does not match the goggles')])
def test_a_copy_that_is_not_equal_is_no_backup(menu, tmp_path, wrong, words):
    g = Stock(**wrong)
    with pytest.raises(menu.AnalogMenuError, match=words + '; nothing was changed'):
        put_on(menu, g, tmp_path)
    assert g.log == [] and not [e for e in g.changes() if e[0] == 'push' or '/data/tinkerglass' in e[1]]


@pytest.mark.parametrize('path, whose', [(OURS, '2000 2000 777 directory'), (OURS, '0 0 755 directory'),
                                         (OURS, '0 0 700 symbolic link'), (OURS + '/backup', '2000 2000 700 directory'),
                                         ('/data', '1000 1000 777 directory')])
def test_our_folder_belongs_to_root_alone_or_nothing_goes_into_it(menu, tmp_path, path, whose):
    g = Stock(owners={path: whose})
    with pytest.raises(menu.AnalogMenuError, match='is not a folder .*nothing was changed'):
        put_on(menu, g, tmp_path)
    assert g.log == [] and not [e for e in g.changes() if e[0] == 'push' or e[1].startswith('cp ')]
    g = Stock(owners={path: whose})
    g.dir = 'v1-ab'
    with pytest.raises(menu.AnalogMenuError, match='is not a folder'):      # and no copy of tgd runs from it as root
        COMMANDS['remove'](menu, g, tmp_path)
    assert g.log == [] and g.dir


# ------------------------------------------------------------------------------------------------ what is installed
def other_bundle(m, path):
    """The bundle with one byte more in one program, and its own list of sums right again: only the pin can tell."""
    real = zipfile.ZipFile(m.default_zip())
    meta = json.loads(real.read('bundle.json'))
    entry = meta['runtime']['files'][0]
    data = real.read('files/' + entry['path']) + b'\0'
    entry.update(size=len(data), sha256=sha(data))
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        for n in real.namelist():
            z.writestr(n, json.dumps(meta) if n == 'bundle.json' else
                       data if n == 'files/' + entry['path'] else real.read(n))
    return path


@pytest.mark.parametrize('command', ['install', 'try'])
def test_only_the_pinned_bundle_is_installed(tmp_path, command, monkeypatch):
    load_cli()
    import analog_menu as m
    monkeypatch.setattr(m.deploy_goggles3, 'selinux_permissive', lambda adb, log=None: pytest.fail('SELinux was switched'))
    changed, g = other_bundle(m, tmp_path / 'changed.zip'), Stock()
    with pytest.raises(m.AnalogMenuError, match='not the pinned one .SHA-256 differs.; nothing was changed'):
        if command == 'install':
            m.install(g, str(changed), True, str(tmp_path / 'backup'))
        else:
            m.try_ram(g, str(changed))
    assert g.changes() == []


@pytest.mark.parametrize('ram', [False, True])
def test_nothing_is_installed_over_a_tinkerglass_that_is_there(menu, tmp_path, ram):
    g = Stock()
    g.dir, g.ram, g.data, g.armed = 'v1-ab', ram, True, not ram
    g.files[OURS + '/backup/manifest.json'], g.ours = b'{}', {OURS, OURS + '/backup'}       # it is ours, with its backup
    with pytest.raises(menu.Refusal, match='already on these goggles .*nothing was changed'):
        put_on(menu, g, tmp_path)
    assert g.changes() == [] and g.dir == 'v1-ab'
    g.dir = 'v0-other'
    with pytest.raises(menu.Refusal, match='nothing was changed') as e:
        put_on(menu, g, tmp_path)
    assert e.value.code == 'not_ours' and g.changes() == []


# ------------------------------------------------------------------------------------------------ the start at power-on
def test_a_start_that_is_not_healthy_never_gets_a_start_at_power_on_and_is_taken_back(menu, tmp_path):
    g = Stock(unhealthy=True)
    with pytest.raises(menu.AnalogMenuError, match='did not start healthy, so it was taken back; the goggles run stock'):
        put_on(menu, g, tmp_path)
    assert 'start' in g.log and 'settle arm' not in g.log and 'arm' not in g.log, 'a start at power-on: %s' % g.log
    assert g.dir is None and g.log[-1] == 'uninstall' and not g.armed, 'it is still installed'
    assert {p: g.files[p] for p in START_FILES} == START_FILES


def test_one_that_cannot_be_taken_back_says_so_and_does_not_start_at_power_on(menu, tmp_path):
    g = Stock(unhealthy=True, stuck=True)
    with pytest.raises(menu.AnalogMenuError, match='taking it back failed.*It does not start at power-on.*Remove'):
        put_on(menu, g, tmp_path)
    assert g.dir and not g.armed and 'settle arm' not in g.log


# ------------------------------------------------------------------------------------------------ remove
def test_remove_says_so_when_something_is_left(menu, tmp_path):
    g = Stock(leaves=True)
    g.dir, g.data = 'v1-ab', True
    with pytest.raises(menu.AnalogMenuError) as e:
        COMMANDS['remove'](menu, g, tmp_path)
    for left in ('/vendor/tinkerglass is still there', '/data/tinkerglass is still there', 'then End or Remove again'):
        assert left in str(e.value)


def test_remove_compares_with_the_backup(menu, tmp_path):
    g = Stock()
    put_on(menu, g, tmp_path)
    assert COMMANDS['remove'](menu, g, tmp_path)['compared_with_backup'] is True
    g = Stock()
    put_on(menu, g, tmp_path)
    g.files[CACHE + 'upgrade_info'] += b'\non property:dji.tinkerglass.boot=1'
    with pytest.raises(menu.AnalogMenuError, match='upgrade_info still holds the tinkerglass start'):
        COMMANDS['remove'](menu, g, tmp_path)


# ------------------------------------------------------------------------------------------------ keep the goggles on
def windows_of_writing(am, g):      # noqa: F811
    """[(tgd's command, how the lines around it end)] of every command that writes to /vendor."""
    out, on = [], None
    for kind, text in g.events:
        if kind == 'said' and text in (am.KEEP_ON, am.KEEP_OVER, am.KEEP_UNSURE):
            if text == am.KEEP_ON:
                assert on is None, 'said twice'
                on = []
            else:
                out += [(c, 'over' if text == am.KEEP_OVER else 'unsure') for c in on]
                on = None
        name = re.search(r"tgd(?:\.\w+)?'? (commit|settle|uninstall)\b", text) if kind == 'sh' else None
        if name:
            assert on is not None, '%s writes to /vendor, and nobody was told to keep the goggles on' % name.group(1)
            on.append(name.group(1))
    assert on is None, 'it never said that it is over'
    return out


def test_every_step_that_writes_to_vendor_says_keep_on_and_over(menu, tmp_path):
    g = Stock()
    put_on(menu, g, tmp_path)
    COMMANDS['remove'](menu, g, tmp_path)
    COMMANDS['try'](menu, g, tmp_path)
    COMMANDS['remove'](menu, g, tmp_path)
    assert windows_of_writing(menu, g) == [(c, 'over') for c in ('commit', 'settle', 'uninstall', 'commit', 'uninstall')]
    g = Stock(unhealthy=True)
    with pytest.raises(menu.AnalogMenuError):
        put_on(menu, g, tmp_path)
    assert windows_of_writing(menu, g) == [('commit', 'over'), ('uninstall', 'over')]


HALF = 'receipt %s published for v1-ab (previous: none), but read-only remount failed; /vendor is NOT read-only' % ('a' * 32)


@pytest.mark.parametrize('command, tgd', [('install', 'commit'), ('install', 'settle'), ('remove', 'uninstall'),
                                          ('try', 'commit')])
@pytest.mark.parametrize('answer', [None, (3, HALF)], ids=['no answer', 'still open'])
def test_it_is_not_over_until_the_goggles_say_so(menu, tmp_path, command, tgd, answer):
    g = Stock(answers={tgd: answer})
    if command == 'remove':
        g.dir, g.data = 'v1-ab', True
    with pytest.raises(menu.AnalogMenuError):
        COMMANDS[command](menu, g, tmp_path)
    assert (tgd, 'unsure') in windows_of_writing(menu, g) and 'one more minute' in menu.KEEP_UNSURE


def test_stopped_by_hand_while_it_writes_it_says_that_it_is_not_over(menu, tmp_path):
    whole = Stock()
    put_on(menu, whole, tmp_path)
    for n in range(1, whole.calls + 1):         # Ctrl-C at every call
        g = Stock(cut=(n, True, 'killed'))
        try:
            put_on(menu, g, tmp_path)
        except KeyboardInterrupt:
            pass
        said = [t for t in g.lines() if t in (menu.KEEP_ON, menu.KEEP_OVER, menu.KEEP_UNSURE)]
        assert not said or said[-1] != menu.KEEP_ON, n


# ------------------------------------------------------------------------------------------------ the battery
@pytest.mark.parametrize('command', ['install', 'try', 'remove'])
def test_a_low_battery_stops_before_any_change(menu, tmp_path, command):
    g = Stock(battery=7399)
    if command == 'remove':
        g.dir = 'v1-ab'
    with pytest.raises(menu.Refusal, match=r'battery is low \(7399 mV\): charge it to at least half first.*nothing was changed'):
        COMMANDS[command](menu, g, tmp_path)
    assert g.changes() == [] and g.log == []
    g.battery = 7400
    COMMANDS[command](menu, g, tmp_path)
    assert any('battery is charged enough (7400 mV)' in t for t in g.lines())


# 7000 mV has to stop, whatever the two percentages in the same log say (always 100 there)
@pytest.mark.parametrize('when', [{}, {'battery_age': 0}, {'battery_age': 120}, {'battery_age': -10},
                                  {'clock': '2027-01-01 00:00:40', 'battery_age': 60},
                                  {'clock': '2027-03-01 00:00:40', 'battery_age': 60},
                                  {'clock': '2028-03-01 00:00:40', 'battery_age': 60}],
                         ids=['100 percent', 'just written', 'two minutes old', 'newer than the clock that was read first',
                              'the turn of the year', 'after 28 February', 'after 29 February'])
def test_the_newest_voltage_decides_and_no_percentage(menu, tmp_path, when):
    g = Stock(battery=7000, **when)
    with pytest.raises(menu.Refusal, match=r'battery is low \(7000 mV\)') as e:
        put_on(menu, g, tmp_path)
    assert g.changes() == [] and '100' not in str(e.value) and '%' not in str(e.value)


@pytest.mark.parametrize('what', [{'battery': None}, {'battery': 7000, 'battery_age': 121}, {'battery': 7976, 'battery_age': 121},
                                  {'battery': 7000, 'battery_age': -11},
                                  {'battery': 7000, 'clock': '2027-01-01 00:00:40', 'battery_age': 121},
                                  {'battery': 7000, 'clock': '2027-01-01 00:00:40', 'battery_age': 364 * 86400},
                                  {'battery': 0}, {'battery': 4999}, {'battery': 9501}, {'battery': 79760}, {'battery': '-1'}],
                         ids=lambda w: ' '.join(str(v) for v in w.values()))
def test_a_battery_that_cannot_be_read_is_said_and_does_not_stop(menu, tmp_path, what):
    g = Stock(**what)
    put_on(menu, g, tmp_path)
    assert g.armed and any('could not be read' in t and 'at least half full' in t for t in g.lines())
    assert not any('charged enough' in t for t in g.lines())        # nor does it fall back to the 100 percent


@pytest.mark.parametrize('mv', [5000, 9500])
def test_the_ends_of_what_can_be_right(menu, mv):
    assert menu.battery_mv(Stock(battery=mv)) == mv


def test_the_voltage_of_another_battery_is_not_taken(menu):
    """No such line was seen; if one ever comes (an aircraft's battery), it says nothing about the goggles."""
    class Other(Stock):
        def _shell(self, cmd):
            how = re.fullmatch(READ_BATTERY, cmd)
            text = dji_log(self.clock, 8300, 1, VOLTAGE.replace('IntegratedBatteryManager', 'AircraftBatteryManager'))
            return self.clock + '\n' + ''.join([r for r in text.splitlines(True) if how.group(2) in r][-1:])
    assert menu.battery_mv(Other()) == 8144


@needs_bash
def test_the_command_that_reads_the_battery_works_in_a_real_shell(menu, tmp_path):
    def bash(cmd):
        p = subprocess.run([BASH, '-c', cmd], capture_output=True, timeout=60)
        return (p.stdout + p.stderr).decode('utf-8', 'replace')

    class Real:
        def shell(self, cmd, check=False, timeout=60):
            assert menu.BATTERY_LOG in cmd
            return bash(cmd.replace(menu.BATTERY_LOG, (tmp_path / 'system.log').as_posix()))
    assert menu.battery_mv(Real()) is None      # no log
    clock = bash("date '+%Y-%m-%d %H:%M:%S'").strip()
    (tmp_path / 'system.log').write_bytes(b'\0\xff' * 300000 + b'\n' + dji_log(clock, 7430, 1).encode())
    assert menu.battery_mv(Real()) == 7430
    (tmp_path / 'system.log').write_bytes(dji_log(clock, 7430, 1000).encode())
    assert menu.battery_mv(Real()) is None


def test_an_install_is_taken_back_whatever_the_battery_says_by_then(menu, tmp_path):
    g = Stock(unhealthy=True)
    start = g._start
    g._start = lambda args: setattr(g, 'battery', 7000) or start(args)
    with pytest.raises(menu.AnalogMenuError, match='was taken back'):
        put_on(menu, g, tmp_path)
    assert g.dir is None


# ------------------------------------------------------------------------------------------------ what to do next
@pytest.mark.parametrize('answers', [{'start': (1, 'index: cannot read')}, {'commit': (3, HALF)}, {'commit': None},
                                     {'commit': (1, 'hash mismatch: bin/tgd')}],
                         ids=['the start fails', 'commit partly done', 'commit without an answer', 'commit fails'])
def test_an_install_that_ends_half_way_says_what_to_do(menu, tmp_path, answers):
    g = Stock(answers=answers)
    with pytest.raises(menu.AnalogMenuError) as e:
        put_on(menu, g, tmp_path)
    said = str(e.value)
    for words in ('It does not start at power-on.', 'connected for a minute and run status', 'off and on, then remove'):
        assert words in said, said
    assert not g.armed and not g.root_shell_open_after_power_on()
    if answers.get('commit'):
        assert answers['commit'][1] in said         # and tgd's own reason


@pytest.mark.parametrize('answers', [{'start': (1, 'x')}, {'commit': None}, {'commit': (1, 'x')}])
def test_a_try_that_ends_half_way_says_what_to_do(menu, tmp_path, answers):
    g = Stock(answers=answers)
    with pytest.raises(menu.AnalogMenuError, match='Nothing of it starts at power-on.*switch them off and on, then End'):
        COMMANDS['try'](menu, g, tmp_path)
    assert not g.armed


def test_a_try_over_one_that_does_not_stop_says_what_to_do(menu, tmp_path, monkeypatch):
    g = Stock(answers={'stop': (1, 'session did not stop')})
    g.dir, g.ram, g.running, g.data = 'v1-ab', True, True, True
    with pytest.raises(menu.AnalogMenuError, match='did not stop.*no new one was loaded: switch the goggles off and on, then '
                                                   'try again'):
        COMMANDS['try'](menu, g, tmp_path)
    assert not [e for e in g.changes() if e[0] == 'push']


def test_a_remove_and_a_resume_that_fail_say_what_to_do(menu, tmp_path):
    g = Stock(answers={'uninstall': (1, 'uninstall incomplete')})
    g.dir = 'v1-ab'
    with pytest.raises(menu.AnalogMenuError, match='uninstall incomplete.*switch them off and on, then Remove again'):
        COMMANDS['remove'](menu, g, tmp_path)
    g = Stock(answers={'start': (1, 'index: cannot read')})
    g.dir, g.armed = 'v1-ab', True
    g.files[OURS + '/backup/manifest.json'], g.ours = b'{}', {OURS, OURS + '/backup'}
    with pytest.raises(menu.AnalogMenuError, match='index: cannot read.*switch the goggles off and on, then run status'):
        COMMANDS['resume'](menu, g, tmp_path)


# ------------------------------------------------------------------------------------------------ analog_cli.py as a whole
@pytest.fixture
def whole(menu, monkeypatch, tmp_path, capsys):
    """(cli, run): run(goggles, command...) is `analog_cli.py <command> --json` with these goggles on adb."""
    cli = load(PKG / 'analog_cli.py', 'analog_cli_v0110_rules')
    monkeypatch.setattr(cli, 'check_sums', lambda f: [])        # the sums have their own test below
    monkeypatch.setattr(cli, 'unlisted_code', lambda f: [])
    (tmp_path / 'tasks.txt').write_text('explorer.exe    4711 Console    1    100 K\n', encoding='utf-8')
    monkeypatch.setenv('ANALOG_TEST_TASKLIST', str(tmp_path / 'tasks.txt'))
    monkeypatch.setattr(menu, 'default_backup_dir', lambda: str(tmp_path / 'backup'))

    def run(g, *argv, as_json=True):
        monkeypatch.setattr(cli, 'adb_cmd', lambda adb, *a, timeout=30:
                            (0, 'List of devices attached\nX\tdevice\n' if a[0] == 'devices' else g.shell(a[-1])))
        monkeypatch.setattr(menu, 'connect', lambda *a, **k: g)
        rc = cli.main([*argv, *(['--json'] if as_json else []), '--adb', 'adb', '--lock', str(tmp_path / 'lock'), '--out',
                       str(tmp_path / 'run')])
        said = capsys.readouterr()
        return rc, json.loads(said.out) if as_json else said.out, said.err
    return cli, run


CHANGING = ['install', 'try', 'end', 'remove', 'boot-on', 'boot-off', 'usb-on', 'usb-off', 'pause', 'resume']


@pytest.mark.parametrize('program', ['DJI Assistant 2.exe', 'DJIService.exe', 'DJIServiceCore.exe', 'DJIBrowser.exe'])
def test_no_command_runs_while_dji_assistant_is_open(whole, tmp_path, program):
    _cli, run = whole
    (tmp_path / 'tasks.txt').write_text('%s    4711 Console    1    100 K\n' % program, encoding='utf-8')
    for command in CHANGING:
        g = Stock()
        rc, answer, _ = run(g, command, '--accept-risk')
        assert (rc, answer['code']) == (3, 'refused') and 'close DJI Assistant 2 first' in answer['text'], command
        assert g.calls == 0, command        # the goggles were not even asked
    assert run(Stock(), 'status')[0] == 0       # reading is allowed


@pytest.mark.parametrize('model', ['e3t_zv901', 'phone', ''])
def test_only_goggles_3_get_this_package(whole, model):
    _cli, run = whole
    for command in CHANGING:
        g = Stock(model=model)
        rc, answer, _ = run(g, command, '--accept-risk')
        assert (rc, answer['code']) == (3, 'not_goggles3') and g.changes() == [], command


def test_a_program_that_starts_it_hears_when_to_keep_the_goggles_on(whole, menu):
    _cli, run = whole
    asked = run(Stock(), 'install')
    assert asked[0] == 2 and 'at least half first' in asked[1]['text'] and 'KEEP THE GOGGLES ON' in asked[1]['text']
    g = Stock()
    for command in ('install', 'remove'):
        rc, answer, err = run(g, command, '--accept-risk')
        assert rc == 0 and answer['ok'], answer
        said = [ln.split(' ', 1)[1] for ln in err.splitlines() if re.match(r'\d\d:\d\d:\d\d ', ln)]
        on, over = said.index(menu.KEEP_ON), said.index(menu.KEEP_OVER)
        assert on < over
    rc, answer, _ = run(Stock(battery=7000), 'install', '--accept-risk')
    assert (rc, answer['code']) == (3, 'refused') and 'battery is low (7000 mV)' in answer['text']


def test_status_says_when_the_system_memory_is_still_open(whole):
    _cli, run = whole
    for still_open in (False, True):
        g = Stock(vendor_open=still_open)
        g.dir = 'v1-ab'
        assert ('still open for writing' in run(g, 'status')[1]['text']) == still_open


def test_a_person_reads_the_risks_first(whole):
    cli, run = whole
    rc, out, _ = run(Stock(), 'install', as_json=False)
    assert rc == 2 and out.startswith(cli.RISK_NOTICE) and 'STOPPED: install changes the goggles' in out


# ------------------------------------------------------------------------------------------------ end, pause and resume
def permanent(running=False, **k):
    """Goggles with our Permanent install, its backup and a start at power-on."""
    g = Stock(**k)
    g.dir, g.data, g.armed, g.usb, g.running = 'v1-ab', True, True, 'off', running
    g.files[OURS + '/backup/manifest.json'], g.ours = b'{}', {OURS, OURS + '/backup'}
    return g


def test_end_never_takes_a_permanent_install_off(whole):
    _cli, run = whole
    g = permanent(running=True)
    rc, answer, _ = run(g, 'end', '--accept-risk')
    assert (rc, answer['code']) == (3, 'refused') and 'use remove' in answer['text']
    assert g.changes() == [] and g.dir and g.running


def test_pause_is_done_only_when_djis_programs_run_again(whole):
    _cli, run = whole
    g = permanent(running=True)
    rc, answer, _ = run(g, 'pause', '--accept-risk')
    assert rc == 0 and answer['was_running'] is True and g.log == ['stop'] and g.armed and not g.running
    g = permanent(running=True)
    g.dji = 'stopped'
    rc, answer, _ = run(g, 'pause', '--accept-risk')
    assert (rc, answer['code'], answer['ok']) == (1, 'needs_power_cycle', False)
    assert 'switch the goggles off and on' in answer['text']


def test_resume_does_not_start_while_an_o4_aircraft_is_armed(whole):
    _cli, run = whole
    g = permanent()
    g.flying = True
    rc, answer, _ = run(g, 'resume', '--accept-risk')
    assert (rc, answer['code']) == (3, 'o4_armed') and g.changes() == [] and not g.running


def test_a_resume_that_is_not_healthy_is_stopped_again(whole):
    _cli, run = whole
    g = permanent(unhealthy=True)
    rc, answer, _ = run(g, 'resume', '--accept-risk')
    assert rc == 1 and 'did not become healthy' in answer['text'] and "DJI's screen and O4 run" in answer['text']
    assert g.log == ['start', 'stop'] and not g.running and g.armed


# ------------------------------------------------------------------------------------------------ the package itself
def package(tmp_path):
    """A copy of the package as it is now, with its lists of sums written for it."""
    pkg = tmp_path / 'v0.11.0'
    shutil.copytree(PKG, pkg, ignore=shutil.ignore_patterns('runs', '__pycache__', 'SHA256SUMS.txt'))
    for folder in (pkg / 'menu/goggles-mods/dist-tinkerglass', pkg):
        rows = ['%s *%s\n' % (sha(p.read_bytes()), p.relative_to(folder).as_posix())
                for p in sorted(folder.rglob('*')) if p.is_file()]
        (folder / 'SHA256SUMS.txt').write_text(''.join(rows), encoding='utf-8', newline='\n')
    return pkg


MARK = 'import pathlib\npathlib.Path(%r).write_text("ran")\n'


def spoil(pkg, how, tmp_path):
    """One file of the package changed or added; if Python reads it, a file `ran` is there."""
    mark = (MARK % str(tmp_path / 'ran')).encode()
    if how == 'changed module':
        f = pkg / 'menu/orchestrator/notices.py'
        f.write_bytes(mark + f.read_bytes())
    elif how == 'changed bundle':
        f = next((pkg / 'menu/goggles-mods/dist-tinkerglass').glob('*.zip'))
        f.write_bytes(f.read_bytes() + b'\0')
    elif how == 'file added':
        (pkg / 'menu/orchestrator/json.py').write_bytes(mark)
    else:
        (pkg / 'menu/orchestrator/base64.pyc').write_bytes(b'')


SPOILED = ['changed module', 'changed bundle', 'file added', 'pyc added']


@pytest.mark.parametrize('how', SPOILED)
def test_a_package_with_changed_files_does_not_run(tmp_path, monkeypatch, capsys, how):
    pkg = package(tmp_path)
    cli = load(pkg / 'analog_cli.py', 'analog_cli_v0110_copy')
    asked = []
    monkeypatch.setattr(cli, 'adb_cmd', lambda *a, **k: asked.append(a) or (1, ''))
    argv = ['install', '--accept-risk', '--json', '--no-service-mode', '--lock', str(tmp_path / 'lock'), '--out',
            str(tmp_path / 'run')]
    monkeypatch.setenv('ANALOG_TEST_TASKLIST', str(pkg / 'README.md'))
    assert cli.main(argv) == 3 and json.loads(capsys.readouterr().out)['code'] == 'refused' and asked     # whole: it goes on
    asked.clear()
    spoil(pkg, how, tmp_path)
    assert cli.main(argv) == 3 and json.loads(capsys.readouterr().out)['code'] == 'tampered'
    assert asked == [] and not (tmp_path / 'ran').exists()


@needs_bash
@pytest.mark.parametrize('how', SPOILED)
def test_the_shell_menu_does_not_run_a_changed_package(tmp_path, how):
    pkg = package(tmp_path)
    spoil(pkg, how, tmp_path)
    (tmp_path / 'go').write_text('')
    p = start_sh(tmp_path, 'status', package=pkg, FAKE_ADB_DEVICE='X')
    text = p.communicate(timeout=60)[0]
    assert p.returncode == 3 and 'differ from the pinned SHA-256' in text, text[-300:]
    assert not (tmp_path / 'ran').exists() and not (tmp_path / 'adb.log').exists()


@needs_bash
def test_the_shell_menu_stops_while_dji_assistant_is_open_though_adb_is_up(tmp_path):
    (tmp_path / 'tasks.txt').write_text('DJI Assistant 2.exe    4711 Console    1    100 K\n', encoding='utf-8')
    (tmp_path / 'go').write_text('')
    p = start_sh(tmp_path, 'install', '--accept-risk', package=package(tmp_path), FAKE_ADB_DEVICE='X',
                 ANALOG_TEST_TASKLIST=str(tmp_path / 'tasks.txt'))
    text = p.communicate(timeout=60)[0]
    assert p.returncode == 3 and 'close DJI Assistant 2 first' in text and not (tmp_path / 'adb.log').exists(), text[-300:]


@needs_bash
def test_the_shell_menu_only_hands_the_command_over(tmp_path):
    shutil.copyfile(PKG / 'analog_menu.sh', tmp_path / 'analog_menu.sh')
    (tmp_path / 'analog_cli.py').write_text('import json, sys\nprint(json.dumps([sys.argv[1:], sys.flags.isolated]))\n'
                                            'sys.exit(5)\n', encoding='utf-8')
    given = ['install', '--accept-risk', '--label', 'a b & "c" $d', '--ggl-setup', 'C:/x y/Setup.exe']
    p = start_sh(tmp_path, *given, package=tmp_path)
    text = p.communicate(timeout=60)[0]
    assert p.returncode == 5 and json.loads(text) == [given, 1], text[-300:]
    code = '\n'.join(ln for ln in (PKG / 'analog_menu.sh').read_text(encoding='utf-8').splitlines() if not ln.startswith('#'))
    for word in ('adb', 'sha256sum', 'tasklist', 'Setup', 'analog_menu.py'):
        assert word not in code, 'a check or a start of its own: ' + word


def test_every_text_a_person_reads_first_says_keep_on_and_charge():
    contract = Path(__file__).resolve().parents[2] / 'docs' / 'goggles-link-contract.md'
    load_cli()
    import analog_menu as m
    for name, text in ((f.name, f.read_text(encoding='utf-8')) for f in (PKG / 'README.md', PKG / 'analog_menu.sh', contract)):
        text = ' '.join(text.replace('\n#', '\n').split())
        assert 'KEEP THE GOGGLES ON' in text and 'at least half' in text, name
    text = ' '.join(contract.read_text(encoding='utf-8').split())
    for line in (m.KEEP_ON, m.KEEP_OVER, m.KEEP_UNSURE):        # the program that starts ours looks for these words
        assert '`%s`' % line.split(' until this')[0].split(':')[0] in text, line
