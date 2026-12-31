# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks of the faults that two readers found in the draft of this package (no goggles, no adb). Each test fails on
that draft: DJI's radio that stays down after `end`, a battery that locks the way out, `status` that says nothing of an open
/vendor, SHRAMKO_ADB that is not obeyed, a killed picture, "over" said while /vendor is open, and a log that cannot be written.
The goggles are the simulated ones of test_safety_rules_v0110.py.
Run: python -X utf8 -m pytest -q release/tests/test_faults_v0110.py"""
import os
import re
import subprocess
import sys

import pytest

from stand_in_adb import calls, stand_in
from test_safety_rules_v0110 import COMMANDS, OURS, Stock, menu, permanent, put_on, whole  # noqa: F401
from test_security_reading_v0110 import BASH, PKG, am, load_cli, needs_bash  # noqa: F401

GO_OFF = 'Switch the goggles off and on'


def temporary(running=True, **k):
    """Goggles on which `try` was run."""
    g = Stock(**k)
    g.dir, g.ram, g.data, g.running = 'v1-ab', True, True, running
    return g


# ------------------------------------------------------------------------------------------------ F1: DJI's radio after `end`
@pytest.mark.parametrize('service', ['dji_glasses', 'dji_sdrs_agent', 'dji_gfsk_agent'])
@pytest.mark.parametrize('state', ['stopped', ''], ids=['stopped', 'no answer'])
def test_end_is_not_done_while_something_of_djis_does_not_run(whole, service, state):      # noqa: F811
    _cli, run = whole
    g = temporary()
    g.dji = {service: state}
    rc, answer, _ = run(g, 'end', '--accept-risk')
    assert (rc, answer['ok'], answer['code']) == (1, False, 'needs_power_cycle'), answer
    assert service in answer['text'] and GO_OFF in answer['text']
    assert answer['needs_power_cycle'] is True and answer['stock_now'] is False
    assert g.dir is None and g.log == ['stop', 'uninstall']         # it was removed all the same


def test_end_waits_until_djis_programs_are_back(whole, menu):      # noqa: F811
    _cli, run = whole
    g = temporary()
    g.dji = {'dji_sdrs_agent': 'restarting'}
    t0, real = menu.CLOCK(), g._shell
    g._shell = lambda cmd: (g.dji.clear() if menu.CLOCK() - t0 >= 5 else None) or real(cmd)
    rc, answer, _ = run(g, 'end', '--accept-risk')
    assert rc == 0 and answer['stock_now'] is True and answer['needs_power_cycle'] is False
    assert 5 <= menu.CLOCK() - t0 < menu.STOCK_WAIT_S


def test_end_is_not_done_while_the_receiver_runs(whole):      # noqa: F811
    _cli, run = whole
    g = temporary()
    g.receiver = True
    rc, answer, _ = run(g, 'end', '--accept-risk')
    assert (rc, answer['code']) == (1, 'needs_power_cycle') and 'receiver' in answer['text'] and GO_OFF in answer['text']


def test_end_of_a_temporary_whose_session_is_gone_asks_for_a_power_off(whole):      # noqa: F811
    """adb on the goggles ended, and took the session, the menu and the receiver with it: nobody gave anything back."""
    _cli, run = whole
    rc, answer, _ = run(temporary(running=False), 'end', '--accept-risk')
    assert (rc, answer['code']) == (1, 'needs_power_cycle') and 'had already ended' in answer['text']
    g = temporary(running=False)            # after a power-off and on only two folders are left of it: then all is well
    g.dir, g.ram = None, False
    rc, answer, _ = run(g, 'end', '--accept-risk')
    assert rc == 0 and answer['ok'] and g.data is False


def test_status_says_when_djis_radio_is_down_after_analog(whole):      # noqa: F811
    _cli, run = whole
    g = Stock()
    assert run(g, 'status')[1]['needs_power_cycle'] is False
    g.dji = {'dji_sdrs_agent': 'stopped'}
    answer = run(g, 'status')[1]
    assert answer['stock_now'] is False and answer['needs_power_cycle'] is True
    assert 'dji_sdrs_agent' in answer['text'] and 'switch the goggles off and on' in answer['text']
    answer = run(g, 'end', '--accept-risk')[1]          # nothing is installed: `end` has nothing to do, and says it too
    assert answer['state'] == 'not_installed' and 'switch the goggles off and on' in answer['text']
    g = permanent(running=True)             # while analog runs these services are stopped, and that is right
    g.dji = {'dji_sdrs_agent': 'stopped', 'dji_gfsk_agent': 'stopped', 'dji_glasses': 'stopped'}
    answer = run(g, 'status')[1]
    assert answer['needs_power_cycle'] is False and 'did not come back' not in answer['text']


@pytest.mark.parametrize('command', ['install', 'try'])
def test_one_that_was_taken_back_does_not_say_stock_while_the_radio_is_down(menu, tmp_path, command):      # noqa: F811
    g = Stock(unhealthy=True)
    g.dji = {'dji_sdrs_agent': 'stopped'}
    with pytest.raises(menu.AnalogMenuError) as e:
        COMMANDS[command](menu, g, tmp_path)
    assert 'run stock' not in str(e.value) and GO_OFF in str(e.value) and g.dir is None


# ------------------------------------------------------------------------------------------------ F2, R1, R2: no battery rule
@pytest.mark.parametrize('mv', [7399, 6900, 5000, None])
def test_no_command_asks_for_the_battery_or_stops_because_of_it(whole, menu, tmp_path, mv):      # noqa: F811
    _cli, run = whole
    for command, g in (('try', Stock(battery=mv)), ('end', temporary(battery=mv)), ('install', Stock(battery=mv)),
                       ('remove', permanent(running=True, battery=mv)), ('pause', permanent(running=True, battery=mv))):
        asked, real = [], g._shell
        g._shell = lambda cmd, real=real, asked=asked: asked.append(cmd) or real(cmd)
        rc, answer, err = run(g, command, '--accept-risk')
        assert rc == 0 and answer['ok'], (command, answer['text'])
        assert not [c for c in asked if '/blackbox' in c or 'power_supply' in c or 'battery' in c.lower()], command
        assert 'battery' not in (err + answer['text']).lower(), command


def test_an_end_that_does_not_go_through_says_that_switching_off_ends_it(whole):      # noqa: F811
    cli, run = whole
    g = temporary(answers={'stop': (1, 'session did not stop')})
    rc, answer, _ = run(g, 'end', '--accept-risk')
    assert rc == 1 and g.running and cli.OFF_ENDS in answer['text'] and 'always ends the Temporary mode' in cli.OFF_ENDS
    rc, answer, _ = run(permanent(running=True), 'end', '--accept-risk')        # not true of a Permanent install
    assert rc == 3 and cli.OFF_ENDS not in answer['text']


# ------------------------------------------------------------------------------------------------ R3: /vendor left open
@pytest.mark.parametrize('state', ['nothing there', 'folders left', 'no usable answer'])
def test_status_sees_an_open_vendor_without_tgd(whole, state):      # noqa: F811
    _cli, run = whole
    for mounted, said in (('rw', True), ('ro', False)):
        g = Stock()
        g.mounted, g.data = mounted, state == 'folders left'
        if state == 'no usable answer':
            g.dir, g._status = 'v1-ab', lambda: 'link error'
        answer = run(g, 'status')[1]
        assert answer['ok'] and ('still open for writing' in answer['text']) == said, answer['text']
        assert answer['result']['vendor_open'] is said


@pytest.mark.parametrize('command', ['try', 'end'])
def test_a_cut_try_or_end_that_left_vendor_open_says_so(whole, command):      # noqa: F811
    _cli, run = whole
    g = Stock() if command == 'try' else temporary()
    g.answers = {'commit' if command == 'try' else 'uninstall': None}       # no answer comes, and /vendor stays open
    g.mounted = 'rw'
    rc, answer, _ = run(g, command, '--accept-risk')
    assert rc == 1 and 'still open for writing' in answer['text']


# ------------------------------------------------------------------------------------------------ F6: "over" said too early
@pytest.mark.parametrize('mounted', ['rw', None], ids=['open', 'no answer'])
def test_over_is_said_only_when_the_goggles_list_vendor_read_only(menu, tmp_path, mounted):      # noqa: F811
    """tgd answers "done" or an error without a word about /vendor, and /vendor is open."""
    for command, g in (('try', Stock()), ('remove', temporary())):
        g.mounted = mounted
        COMMANDS[command](menu, g, tmp_path)
        assert menu.KEEP_UNSURE in g.lines() and menu.KEEP_OVER not in g.lines(), command
        g = Stock() if command == 'try' else temporary()
        COMMANDS[command](menu, g, tmp_path)
        assert menu.KEEP_OVER in g.lines() and menu.KEEP_UNSURE not in g.lines(), command


def test_the_last_mount_over_vendor_counts(menu):      # noqa: F811
    class Adb:
        def __init__(self, text):
            self.text = text

        def shell(self, cmd, check=False, timeout=60):
            if isinstance(self.text, Exception):
                raise self.text
            return self.text
    row = '/dev/block/mmcblk0p16 /vendor ext4 %s,seclabel,relatime 0 0\n'
    assert menu.vendor_open(Adb(row % 'ro')) is False and menu.vendor_open(Adb(row % 'rw')) is True
    assert menu.vendor_open(Adb(row % 'ro' + row % 'rw')) is True
    for none in ('', "error: device 'X' not found\n", 'tmpfs /vendor/tinkerglass tmpfs ro 0 0\n', RuntimeError('adb')):
        assert menu.vendor_open(Adb(none)) is None


# ------------------------------------------------------------------------------------------------ F4: a killed picture
@pytest.mark.parametrize('when', ['while it ran', 'on leaving'])
def test_a_killed_picture_asks_for_a_power_off(whole, when):      # noqa: F811
    _cli, run = whole
    for command, make in (('end', temporary), ('remove', permanent), ('pause', permanent)):
        g = make(running=True)
        g.killed, g.dies_on_leaving = when == 'while it ran', when == 'on leaving'
        rc, answer, _ = run(g, command, '--accept-risk')
        assert (rc, answer['code']) == (1, 'needs_power_cycle'), (command, answer['text'])
        assert 'picture was killed' in answer['text'] and "DJI's Album" in answer['text'], command
        assert 'the goggles off and on' in answer['text'], command
        assert run(make(running=True), command, '--accept-risk')[0] == 0, command       # one that ended well: nothing is asked


@needs_bash
@pytest.mark.parametrize('line, killed', [
    ('service: pid 412 does not stop; killing it', True), ('service: the picture hangs', True),
    ('service: the picture died of signal 9 (1)', True), ('service: a setting changed: the picture starts again', False),
    ("service: the panel's clock could not be put back: it stays as the picture left it", True),
    ('service: back to digital', False), ('service: the search died of signal 9 (1)', False)])
def test_the_command_that_reads_the_log_works_in_a_real_shell(menu, tmp_path, line, killed):      # noqa: F811
    log = tmp_path / 'service.log'

    class Real:
        def shell(self, cmd, check=False, timeout=60):
            assert cmd.count(menu.SERVICE_LOG) == 2
            p = subprocess.run([BASH, '-c', cmd.replace(menu.SERVICE_LOG, log.as_posix())], capture_output=True, timeout=60)
            return (p.stdout + p.stderr).decode('utf-8', 'replace')
    assert menu.picture_killed(Real()) is False         # no log
    log.write_bytes(b'[12.345] service: asked for R1\n\0\xff\n[99.001] ' + line.encode() + b'\n')
    assert menu.picture_killed(Real()) is killed
    os.utime(log, (1000000000, 1000000000))             # written before the goggles were switched on: a power-off was since
    assert menu.picture_killed(Real()) is False


# ------------------------------------------------------------------------------------------------ R4: the named adb
@pytest.mark.parametrize('names, used', [(['SHRAMKO_ADB'], 'SHRAMKO_ADB'), (['ANALOG_ADB', 'SHRAMKO_ADB'], 'ANALOG_ADB'),
                                         ([], 'PATH')])
def test_the_whole_program_obeys_shramko_adb(tmp_path, names, used):
    """analog_cli.py as it is started, with a stand-in at every place where it could look."""
    record = tmp_path / 'record'
    adb = {n: stand_in(tmp_path / n, record, n) for n in names + ['PATH']}
    env = {k: v for k, v in os.environ.items() if k not in ('ANALOG_ADB', 'SHRAMKO_ADB')}
    env.update({n: str(adb[n]) for n in names}, PATH=str(adb['PATH'].parent) + os.pathsep + env['PATH'],
               ANALOG_LOCK=str(tmp_path / 'lock'))
    p = subprocess.run([sys.executable, '-X', 'utf8', '-I', '-B', str(PKG / 'analog_cli.py'), 'status', '--no-service-mode',
                        '--out', str(tmp_path / 'out')], env=env, capture_output=True, timeout=120)
    assert p.returncode == 3, (p.stdout + p.stderr).decode('utf-8', 'replace')[-400:]
    assert {c[0] for c in calls(record)} == {used}


# ------------------------------------------------------------------------------------------------ M2: the log of the run
def test_a_log_that_cannot_be_written_stops_nothing(whole, menu, tmp_path):      # noqa: F811
    _cli, run = whole
    (tmp_path / 'run' / 'timeline.txt').mkdir(parents=True)         # a folder in its place: every write fails
    g = Stock()
    rc, answer, err = run(g, 'try', '--accept-risk')
    assert rc == 0 and answer['ok'] and menu.KEEP_ON in err and menu.KEEP_OVER in err


# ------------------------------------------------------------------------------------------------ M5: a gap in the tests
def test_stopped_by_hand_inside_the_writing_never_says_over(menu, tmp_path):      # noqa: F811
    whole_run = Stock()
    put_on(menu, whole_run, tmp_path)
    inside = 0
    for n in range(1, whole_run.calls + 1):
        g = Stock(cut=(n, True, 'killed'))
        try:
            put_on(menu, g, tmp_path)
        except KeyboardInterrupt:
            pass
        writes = [e[1] for e in g.changes() if e[0] == 'sh'][-1:]
        if g.lines() and writes and re.search(r"tgd(?:\.\w+)?'? (commit|settle)\b", writes[0]) and menu.KEEP_ON in g.lines()[-2:]:
            inside += 1
            assert g.lines()[-1] == menu.KEEP_UNSURE, n
    assert inside >= 2


# ------------------------------------------------------------------------------------------------ what a person reads
def test_no_text_of_the_package_names_a_battery_limit():
    contract = PKG.parents[1] / 'docs' / 'goggles-link-contract.md'
    for f in (PKG / 'README.md', PKG / 'NOTICE.md', PKG / 'analog_cli.py', PKG / 'analog_menu.sh', PKG / 'analog_menu.ps1',
              PKG / 'menu/orchestrator/analog_menu.py', contract):
        text = ' '.join(f.read_text(encoding='utf-8').split())
        for words in ('at least half', '7400', 'battery is low', 'charged enough', 'well charged'):
            assert words not in text, '%s: %s' % (f.name, words)


def test_the_readme_says_what_ends_the_temporary_mode_and_what_a_killed_picture_needs():
    text = ' '.join((PKG / 'README.md').read_text(encoding='utf-8').split())
    assert 'Switching the goggles off always ends the Temporary mode' in text
    assert "a video from DJI's Album" in text and 'needs_power_cycle' in text


def test_a_service_folder_of_ours_is_all_that_stays(whole):      # noqa: F811
    _cli, run = whole
    g = temporary()
    rc, answer, _ = run(g, 'end', '--accept-risk')
    assert rc == 0 and g.ours <= {OURS, OURS + '/backup'} and not g.data and 'nothing of it is left' not in answer['text']
