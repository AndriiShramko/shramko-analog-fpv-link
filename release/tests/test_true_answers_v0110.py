# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks that the answers of this package are true (no goggles, no adb). Each test fails on commit 3f72c65, where a second
reader found: a power-off that is asked for once and then forgotten, a panel that kept our timing and nobody said so, a pause that
promises DJI's screen while it is dark, fields that say less than the text, and a last sentence that allows switching off while the
goggles' system memory is open. The goggles are the simulated ones of test_safety_rules_v0110.py.
Run: python -X utf8 -m pytest -q release/tests/test_true_answers_v0110.py"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from stand_in_adb import calls, stand_in
from test_faults_v0110 import temporary
from test_safety_rules_v0110 import COMMANDS, Stock, menu, permanent, whole  # noqa: F401
from test_security_reading_v0110 import BASH, PKG, am, needs_bash  # noqa: F401

DIST = PKG / 'menu/goggles-mods/dist-tinkerglass'
CHARGE = 'A nearly empty battery can switch the goggles off in the middle of a write, so charge them first.'


def flat(path):
    return ' '.join(path.read_text(encoding='utf-8').split())


# ------------------------------------------------------------------------------------------------ S1: when to switch off
@pytest.mark.parametrize('mounted', ['rw', 'ro', None], ids=['open', 'closed by now', 'no answer'])
def test_a_cut_end_does_not_allow_switching_off_at_once(whole, mounted):      # noqa: F811
    cli, run = whole
    g = temporary(answers={'uninstall': None})          # tgd gives no answer: nobody knows whether it still writes
    g.mounted = mounted
    rc, answer, err = run(g, 'end', '--accept-risk')
    assert rc == 1 and 'NOT SURE' in err and 'always ends the Temporary mode' not in answer['text']
    first = cli.STILL_OPEN if mounted == 'rw' else cli.WAIT_FIRST
    assert answer['text'].startswith(first) and first.startswith('Do not switch the goggles off now')
    told = answer['text'].removesuffix(' ' + cli.HELP)
    assert 'eave them on and connected for a minute' in first and told.endswith(cli.OFF_AFTER) == (mounted != 'rw')


def test_a_refused_end_with_vendor_open_does_not_allow_it_either(whole):      # noqa: F811
    cli, run = whole
    g = temporary(answers={'stop': (1, 'session did not stop')})
    g.mounted = 'rw'
    text = run(g, 'end', '--accept-risk')[1]['text']
    assert cli.OFF_ENDS not in text and text.startswith(cli.STILL_OPEN)
    g.mounted = 'ro'                    # nothing was written and /vendor is closed: now it is true, and allowed
    assert run(g, 'end', '--accept-risk')[1]['text'].endswith(cli.OFF_ENDS)
    readme = flat(PKG / 'README.md')
    assert 'Do it only after you have read `OVER`' in readme and 'Do it when the program does not say' not in readme


# ------------------------------------------------------------------------------------------------ B1: until they were off
def killed():
    g = temporary()
    g.killed = True
    return g


def late_service():
    g = temporary()
    g.dji = {'dji_sdrs_agent': 'stopped'}
    return g


def permanent_killed():
    g = permanent(running=True)
    g.killed = True
    return g


@pytest.mark.parametrize('make, command', [(killed, 'end'), (lambda: temporary(running=False), 'end'), (late_service, 'end'),
                                           (permanent_killed, 'remove'), (permanent_killed, 'pause')],
                         ids=['killed', 'session gone', 'service down', 'remove', 'pause'])
def test_a_power_off_is_asked_for_until_the_goggles_were_off(whole, make, command):      # noqa: F811
    _cli, run = whole
    g = make()
    assert run(g, command, '--accept-risk')[1]['code'] == 'needs_power_cycle'
    g.dji = {}                          # the service came back by itself, later: what was said stays said
    for again in ('status', 'end', 'status') if command != 'pause' else ('status', 'status'):
        answer = run(g, again, '--accept-risk')[1]
        assert answer['needs_power_cycle'] is True and answer['stock_now'] is False, again
        assert 'switch the goggles off and on' in answer['text'] and "DJI's Album" in answer['text'], again
        assert answer['ok'] is True
    if command != 'pause':
        answer = run(g, 'remove', '--accept-risk')[1]
        assert answer['code'] == 'needs_power_cycle' and 'back to stock' not in answer['text']
    g.plug_in_again()                   # off and on
    answer = run(g, 'status')[1]
    assert answer['needs_power_cycle'] is False and answer['stock_now'] is (command != 'pause')
    assert 'off and on' not in answer['text'] and answer['result']['power_off_due'] is False
    assert g.note is None               # and nothing of it stays


def test_the_note_is_there_before_the_log_is_deleted_and_can_be_missing(whole, menu):      # noqa: F811
    _cli, run = whole
    g = killed()
    g.answers = {'uninstall': None}     # cut off in the removal
    assert run(g, 'end', '--accept-risk')[0] == 1 and g.note == g.boot_id
    assert run(g, 'status')[1]['needs_power_cycle'] is True
    g = killed()
    real = g._shell
    g._shell = lambda cmd: '' if 'power_off_due' in cmd else real(cmd)          # it cannot be written: the answer is the same
    rc, answer, err = run(g, 'end', '--accept-risk')
    assert (rc, answer['code']) == (1, 'needs_power_cycle') and 'will not remind you' in err


def test_an_end_that_went_well_writes_no_note(whole):      # noqa: F811
    _cli, run = whole
    for make, command in ((temporary, 'end'), (lambda: permanent(running=True), 'remove'), (lambda: permanent(running=True), 'pause')):
        g = make()
        rc, answer, _ = run(g, command, '--accept-risk')
        assert rc == 0 and g.note is None and answer['needs_power_cycle'] is False
        assert run(g, 'status')[1]['result']['power_off_due'] is False


@needs_bash
def test_the_note_works_in_a_real_shell(menu, tmp_path):      # noqa: F811
    ours, boot = tmp_path / 'ours', tmp_path / 'boot_id'
    ours.mkdir()
    ids = ['%d0000000-1111-4111-8111-111111111111' % n for n in (1, 2)]

    class Real:
        def shell(self, cmd, check=False, timeout=60):
            cmd = cmd.replace(menu.OUR_DIR, ours.as_posix()).replace(menu.BOOT_ID, boot.as_posix())
            cmd = cmd.replace('= \'0 0 700 directory\'', '!= x')           # not root's folder here
            p = subprocess.run([BASH, '-c', cmd], capture_output=True, timeout=60)
            return (p.stdout + p.stderr).decode('utf-8', 'replace')
    said, adb, note = [], Real(), ours / 'power_off_due'
    keep = menu.ensure_our_dir
    menu.ensure_our_dir = lambda adb: menu.OUR_DIR
    try:
        boot.write_bytes(ids[0].encode() + b'\n')
        assert menu.power_off_due(adb) is False and list(ours.iterdir()) == []
        menu._note_power_off(adb, said.append)
        assert said == [] and note.read_bytes() == ids[0].encode() + b'\n' and menu.power_off_due(adb) is True and note.exists()
        boot.write_bytes(ids[1].encode() + b'\n')                           # another start
        assert menu.power_off_due(adb) is False and list(ours.iterdir()) == []
        note.write_bytes(b'')                                               # cut off while it was written
        assert menu.power_off_due(adb) is False
    finally:
        menu.ensure_our_dir = keep


# ------------------------------------------------------------------------------------------------ B2: the receiver's own word
@needs_bash
def test_a_panel_that_keeps_our_timing_counts(menu, tmp_path):      # noqa: F811
    log = tmp_path / 'service.log'
    log.write_bytes(b'[99.001] screen: the panel keeps our timing\n[99.120] service: back to digital\n')

    class Real:
        def shell(self, cmd, check=False, timeout=60):
            p = subprocess.run([BASH, '-c', cmd.replace(menu.SERVICE_LOG, log.as_posix())], capture_output=True, timeout=60)
            return p.stdout.decode('utf-8', 'replace')
    assert menu.picture_killed(Real()) is True


# ------------------------------------------------------------------------------------------------ B3: pause
def test_pause_promises_djis_screen_only_when_it_runs(whole):      # noqa: F811
    _cli, run = whole
    for dji, shown in (({}, True), ({'dji_glasses': 'stopped', 'dji_sdrs_agent': 'stopped'}, False), ({'dji_glasses': ''}, False),
                       ({'dji_sdrs_agent': 'stopped'}, True)):
        g = permanent()
        g.dji = dji
        rc, answer, err = run(g, 'pause', '--accept-risk')
        assert rc == 0 and answer['was_running'] is False
        assert ("already show DJI's own screen" in answer['text']) is shown and ("already show DJI's own screen" in err) is shown
        down = 'stopped' in dji.values()
        assert ('switch the goggles off and on' in answer['text']) is down and answer['needs_power_cycle'] is down


# ------------------------------------------------------------------------------------------------ B4: /vendor open
def test_the_fields_say_the_same_as_the_text_about_an_open_vendor(whole):      # noqa: F811
    cli, run = whole
    for command, make in (('status', Stock), ('end', Stock), ('try', Stock), ('install', Stock), ('end', temporary),
                          ('remove', permanent), ('boot-off', permanent), ('pause', permanent)):
        g = make()
        g.mounted = 'rw'
        rc, answer, _ = run(g, command, '--accept-risk')
        assert rc == 0 and cli.STILL_OPEN in answer['text'], command
        assert answer['needs_power_cycle'] is True and answer['stock_now'] is False, command
        assert 'back to stock' not in answer['text'], command
        g = make()
        rc, answer, _ = run(g, command, '--accept-risk')
        assert rc == 0 and cli.STILL_OPEN not in answer['text'] and 'off and on' not in answer['text'], command


# ------------------------------------------------------------------------------------------------ S2: the battery, once said
def test_the_battery_is_named_where_the_risk_is_and_refuses_nothing(whole):      # noqa: F811
    cli, run = whole
    for command in ('try', 'end', 'install', 'remove', 'pause', 'usb-on'):
        rc, answer, _ = run(Stock(), command)
        assert rc == 2 and (CHARGE in answer['text']) is (command in cli.WRITES_VENDOR), command
    assert CHARGE in ' '.join(cli.RISK_NOTICE.split()) and CHARGE in flat(PKG / 'README.md')
    for text in (cli.RISK_NOTICE, flat(PKG / 'README.md')):
        assert not re.search(r'\d+ ?(%|percent|mV)[^.]*batter|batter[^.]*\d+ ?(%|percent|mV)', text)


# ------------------------------------------------------------------------------------------------ S3: the notices
def test_the_third_party_notices_of_both_pins_are_in_the_package_whole():
    want = {'THIRD-PARTY-NOTICES.tinkerglass': '98eeefe7d99556c85bd2a8bf729deb7c9d7e51cb9fa04146cd344222104d87a1',
            'THIRD-PARTY-NOTICES.analog': '13b0fcc5fe2c4f7bdd1ca872c0bca7a661751344e5c50ede94374d222ad64f66',
            'LICENSE.analog-n3': '3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986'}
    notice, sums = flat(PKG / 'NOTICE.md'), (PKG / 'SHA256SUMS.txt').read_text(encoding='utf-8')
    for name, sha in want.items():
        data = (DIST / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == sha, name
        assert name in notice and '%s *menu/goggles-mods/dist-tinkerglass/%s' % (sha, name) in sums, name
    assert 'Copyright (c) 2026 LAP87' in (DIST / 'THIRD-PARTY-NOTICES.analog').read_text(encoding='utf-8')


# ------------------------------------------------------------------------------------------------ S4: which mode it is
def test_end_does_not_call_an_unknown_mode_permanent(whole):      # noqa: F811
    _cli, run = whole
    g = temporary()
    g._status = lambda: 'link error'
    rc, answer, _ = run(g, 'end', '--accept-risk')
    assert rc == 3 and 'have the Permanent mode' not in answer['text'] and 'use remove, it takes off either' in answer['text']
    assert g.log == [] and run(g, 'remove', '--accept-risk')[0] == 0 and g.dir is None
    assert 'have the Permanent mode' in run(permanent(), 'end', '--accept-risk')[1]['text']


# ------------------------------------------------------------------------------------------------ S5: "nothing was changed"
def lost(*a):
    raise RuntimeError('no devices')


@pytest.mark.parametrize('command, make', [
    ('remove', temporary), ('remove', lambda **k: permanent(running=True, **k)), ('try', Stock),
    ('try', lambda **k: Stock(unhealthy=True, **k)), ('install', lambda **k: Stock(unhealthy=True, **k))],
    ids=['end', 'remove', 'try', 'try taken back', 'install taken back'])
def test_nothing_was_changed_is_never_said_after_a_change(menu, tmp_path, monkeypatch, command, make):      # noqa: F811
    monkeypatch.setattr(Stock, 'push', lambda self, a, b: self._step(lambda: self.files.__setitem__(b, b'x'), lost))
    monkeypatch.setattr(Stock, 'pull', lambda self, a, b: self._step(lambda: Path(b).write_bytes(self.files[a]), lost))
    g, untrue = make(), []
    try:
        COMMANDS[command](menu, g, tmp_path)
    except menu.AnalogMenuError:
        pass
    for n in range(1, g.calls + 1):
        for done in (False, True):
            g = make(cut=(n, done, 'cable'))
            try:
                COMMANDS[command](menu, g, tmp_path)
            except RuntimeError:
                pass
            except menu.AnalogMenuError as e:
                if g.log and 'nothing was changed' in str(e):
                    untrue.append((n, done, g.log[-1], str(e)))
    assert untrue == []


# ------------------------------------------------------------------------------------------------ S6: whose adb it is
@pytest.mark.skipif(os.name != 'nt', reason='only Windows looks for programs in the folder one stands in')
def test_an_adb_in_the_folder_one_stands_in_is_not_started(tmp_path):
    record = tmp_path / 'record'
    adb = {n: stand_in(tmp_path / n, record, n) for n in ('path', 'here')}
    env = {k: v for k, v in os.environ.items() if k.upper() not in ('ANALOG_ADB', 'SHRAMKO_ADB', 'NODEFAULTCURRENTDIRECTORYINEXEPATH')}
    env.update(PATH=str(adb['path'].parent) + os.pathsep + env['PATH'], ANALOG_LOCK=str(tmp_path / 'lock'))
    p = subprocess.run([sys.executable, '-X', 'utf8', '-I', '-B', str(PKG / 'analog_cli.py'), 'status', '--no-service-mode', '--out',
                        str(tmp_path / 'out')], env=env, cwd=adb['here'].parent, capture_output=True, timeout=120)
    assert p.returncode == 3 and {c[0] for c in calls(record)} == {'path'}, (p.stdout + p.stderr).decode('utf-8', 'replace')[-400:]


# ------------------------------------------------------------------------------------------------ S7, S8: small ones
def test_the_small_texts_are_true():
    assert '(tag v0.11.0)' in (PKG / 'menu/orchestrator/bundle_pin.py').read_text(encoding='utf-8')
    readme = flat(PKG / 'README.md')
    changes = readme.split('## What the receiver changes while it runs')[1].split('## ')[0]
    assert 'Three things' not in changes and "DJI's radio service and 2.4 GHz service are stopped" in changes
    assert "a video from DJI's Album can stop the screen and restart the goggles" in readme
    assert '`SHRAMKO_GOGGLES`' in readme and 'SHRAMKO_GOGGLES' in (PKG / 'analog_menu.ps1').read_text(encoding='utf-8')
    assert 'the receiver empties a long one' in readme


@pytest.mark.skipif(shutil.which('powershell') is None, reason='needs Windows PowerShell')
def test_the_powershell_starter_works_in_a_folder_with_brackets(tmp_path):
    here = tmp_path / 'a [x] b'
    here.mkdir()
    for n in ('analog_menu.ps1', 'tools.json'):
        shutil.copyfile(PKG / n, here / n)
    p = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(here / 'analog_menu.ps1'), 'status',
                        '-Offline', '-ToolsDir', str(tmp_path / 'tools')], capture_output=True, timeout=120)
    text = (p.stdout + p.stderr).decode('utf-8', 'replace')
    assert 'A helper program is missing and -Offline is set' in text, text[-400:]
