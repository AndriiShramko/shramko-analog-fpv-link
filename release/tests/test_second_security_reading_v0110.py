# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks of what a second security reader found in this package at commit ab1d6ef (no goggles, no adb): no answer sends a
person to the power button before the writing to the goggles' system memory (/vendor) is known to be over. The goggles, `make`,
`test_cut_everywhere` and `test_a_write_without_a_good_end` are the reader's own probes, turned from notes into checks.
Run: python -X utf8 -m pytest -q release/tests/test_second_security_reading_v0110.py"""
import json
import os
import re
import subprocess
import sys

import pytest

import test_analog_cli_n3 as n3
from stand_in_adb import calls, stand_in
from test_analog_cli_n3 import _make_built, _run_mod, adb, log_lines, writes_in  # noqa: F401
from test_analog_cli_n3_v0110 import this_version  # noqa: F401
from test_independent_reading_v0110 import MODULES, ROOT
from test_safety_rules_v0110 import OURS, Stock, menu, whole  # noqa: F401
from test_security_reading_v0110 import PKG, am  # noqa: F401
from test_true_answers_v0110 import flat

WRITES = re.compile(r"tgd(?:\.\w+)?'? (commit|settle|uninstall)\b")
# written here, not taken from the program: what sends to the power button, and what tells to wait
OFF = re.compile(r'(?i)\bswitch(?:ing|ed)? (?:the goggles|them|it|your goggles) off\b|\bunplug\b|\bpower[- ]off\b|\bgoggles are switched off\b')
WAIT = re.compile(r'(?i)leave (?:the goggles|them) on and connected for a minute|do not switch the goggles off now')


def allows_off_too_early(text):
    """True when a sentence says to switch off, and no word before it says to wait."""
    off, wait = OFF.search(text), WAIT.search(text)
    return bool(off and not (wait and wait.start() <= off.start()))


class Vendor(Stock):
    """Goggles that know in which write to /vendor the cable came off."""
    writing_cut = None

    def _copy(self, what, name, do):
        if self.gone or (self.cut and self.calls + 1 >= self.cut[0]):
            self.calls, self.gone = self.calls + 1, True
            raise RuntimeError("%s %s failed: adb: error: device 'X' not found\r\n" % (what, name))
        return do()

    def push(self, local, remote):
        return self._copy('push', remote, lambda: super(Vendor, self).push(local, remote))

    def pull(self, remote, local):
        return self._copy('pull', remote, lambda: super(Vendor, self).pull(remote, local))

    def shell(self, cmd, check=False, timeout=60):
        m = WRITES.search(cmd)
        if m and not self.gone and self.cut and self.calls + 1 >= self.cut[0]:
            self.writing_cut = m.group(1)
        return super().shell(cmd, check, timeout)


CLEAN = ('try', 'install')
ALL = ['try', 'install', 'end', 'remove', 'boot-on', 'boot-off', 'usb-on', 'usb-off', 'pause', 'resume', 'status']


def make(command, **k):
    """Goggles on which `command` has something to do."""
    g = Vendor(**k)
    if command in CLEAN:
        return g
    if command == 'end':
        g.dir, g.ram, g.data, g.running = 'v1-ab', True, True, True
        return g
    g.dir, g.data, g.armed, g.usb, g.running = 'v1-ab', True, command != 'boot-on', 'off', command != 'resume'
    g.files[OURS + '/backup/manifest.json'], g.ours = b'{}', {OURS, OURS + '/backup'}
    return g


def keep_lines(err):
    return [ln[9:] for ln in err.splitlines() if ln[9:].startswith(('KEEP THE', 'OVER', 'NOT SURE'))]


def early_in_the_log(err):
    """The failure as the log names it."""
    return [ln for ln in err.splitlines() if ln[9:].startswith(('FAILED', 'REFUSED')) and allows_off_too_early(ln)]


# ------------------------------------------------------------------------------------------------ M1, M2: every command, every cut
@pytest.mark.parametrize('command', ALL)
def test_cut_everywhere(whole, command):      # noqa: F811
    """The cable at every call, with the step done and not done. Nobody can read /vendor then."""
    _cli, run = whole
    g = make(command)
    rc, a, _ = run(g, command, '--accept-risk')
    total, bad = g.calls, []
    assert rc == 0, a
    for n in range(1, total + 1):
        for done in (False, True):
            g = make(command, cut=(n, done, 'cable'))
            rc, a, err = run(g, command, '--accept-risk')
            text, on = a['text'], keep_lines(err)
            unsure = bool(on) and not on[-1].startswith('OVER')
            over = a['ok'] and (a['result'] or {}).get('vendor_open') is False       # the cable came off after the goggles said so
            if (allows_off_too_early(text) and not over) or early_in_the_log(err):
                bad.append((n, done, 'sends to the power button', text))
            if (unsure or g.writing_cut) and not WAIT.search(text):
                bad.append((n, done, 'no word to wait', text))
            if command == 'end' and unsure and rc and not text.startswith('Do not switch the goggles off now'):
                bad.append((n, done, 'the wait is not first', text))
            if on and on[-1].startswith('KEEP THE'):
                bad.append((n, done, 'KEEP ON never answered', on))
            if g.writing_cut and not unsure and not a['ok']:
                bad.append((n, done, 'cut in a write, but the log ends with OVER', on))
            if a['ok'] == bool(rc) or ('nothing was changed' in text and g.log):
                bad.append((n, done, 'untrue', rc, text))
            if 'does not start at power-on' in text and g.armed:
                bad.append((n, done, 'says it does not start, but it is armed', text))
            if command not in ('try', 'install', 'end', 'remove'):
                continue
            g.plug_in_again()                       # off and on, cable in: the way out has to work
            for way, state in (('status', None), ('end' if command in ('try', 'end') else 'remove', None), ('status', True)):
                rc, a, _ = run(g, way, '--accept-risk')
                if rc or (state and (g.dir or g.data or g.armed or a['stock_now'] is not True or a['needs_power_cycle'])):
                    bad.append((n, done, '%s after it' % way, rc, a['text'][:120]))
    assert not bad, '%d of %d: %s' % (len(bad), 2 * total, bad[:4])


HALF = 'receipt %s published for v1-ab (previous: none), but read-only remount failed; /vendor is NOT read-only' % ('a' * 32)


@pytest.mark.parametrize('command, step', [('try', 'commit'), ('install', 'commit'), ('install', 'settle'), ('end', 'uninstall'),
                                           ('remove', 'uninstall')])
@pytest.mark.parametrize('answer', [None, (3, HALF), (1, 'cannot remount /vendor read-write')], ids=['lost', 'open', 'no rw'])
@pytest.mark.parametrize('mounted', ['rw', 'ro', None])
def test_a_write_without_a_good_end(whole, command, step, answer, mounted):      # noqa: F811
    """adb stays, but tgd gives no good answer."""
    _cli, run = whole
    g = make(command, answers={step: answer})
    g.mounted = mounted
    rc, a, err = run(g, command, '--accept-risk')
    unsure = not keep_lines(err)[-1].startswith('OVER')
    if mounted == 'ro' and not unsure:
        return
    assert rc and not allows_off_too_early(a['text']) and not early_in_the_log(err) and WAIT.search(a['text']), a['text']
    assert mounted != 'rw' or (a['needs_power_cycle'] is True and a['stock_now'] is False and 'still open for writing' in a['text'])


@pytest.mark.parametrize('command', ['end', 'remove'])
@pytest.mark.parametrize('mounted', ['rw', None])
@pytest.mark.parametrize('why', ['killed', 'service', 'left', 'nothing'])
def test_done_but_not_sure(whole, command, mounted, why):      # noqa: F811
    """The removal says done, the goggles do not say that /vendor is closed, and something asks for a power-off."""
    _cli, run = whole
    g = make(command)
    g.mounted, g.killed, g.leaves = mounted, why == 'killed', why == 'left'
    g.dji = {'dji_sdrs_agent': 'stopped'} if why == 'service' else {}
    rc, a, err = run(g, command, '--accept-risk')
    assert not allows_off_too_early(a['text']) and a['text'].startswith('Do not switch the goggles off now'), a['text']
    assert not early_in_the_log(err)
    if rc == 0:         # L1: a program that reads only the fields
        assert a['result']['vendor_open'] is (True if mounted == 'rw' else None)


@pytest.mark.parametrize('command', ALL)
@pytest.mark.parametrize('mounted, writing', [('rw', False), (None, False), ('ro', True)], ids=['open', 'no answer', 'no OVER'])
@pytest.mark.parametrize('rc', [1, 3, 5])
def test_a_sentence_written_later_cannot_get_past_the_wait(whole, menu, monkeypatch, command, mounted, writing, rc):      # noqa: F811
    """Whatever the menu module answers one day, and whatever words it finds for it."""
    _cli, run = whole
    real, new = menu.main, 'Something new. Now switch your goggles off, pull the battery and press the button'

    def main(argv, out=print, err=None, **k):
        if argv[0] == 'status' and command != 'status':
            return real(argv, out=out, err=err, **k)
        if writing:
            out(menu.KEEP_ON)
            out(menu.KEEP_UNSURE)
        (err or out)(new)
        return rc
    monkeypatch.setattr(menu, 'main', main)
    g = make(command)
    g.mounted = mounted
    text = run(g, command, '--accept-risk')[1]['text']
    assert new in text and WAIT.search(text) and WAIT.search(text).start() == 0 or text.startswith(_cli.STILL_OPEN), text


def test_when_the_writing_is_over_nobody_has_to_wait(whole):      # noqa: F811
    _cli, run = whole
    for command in ALL:
        g = make(command)
        rc, a, _ = run(g, command, '--accept-risk')
        assert rc == 0 and not WAIT.search(a['text']), (command, a['text'])
        assert command not in ('end', 'remove') or a['result']['vendor_open'] is False
    g = make('end')
    g.killed = True
    assert run(g, 'end', '--accept-risk')[1]['text'].count('witch the goggles off and on') == 1


@pytest.mark.parametrize('answer, last', [
    (None, 'for a minute and run status. If it does not say on_at_power_on, run boot-on'),
    ((1, 'v1-ab settled, but boot start: DJI has a saved command pending'),
     'for a minute and run status, then switch them off and on, then run boot-on')], ids=['no answer', 'DJI has a command pending'])
def test_an_install_without_a_confirmed_start_names_one_next_step(whole, answer, last):      # noqa: F811
    _cli, run = whole
    a = run(make('install', answers={'settle': answer}), 'install', '--accept-risk')[1]
    assert a['text'].endswith(last) and 'remove' not in a['text'], a['text']
    if answer is None:
        g = make('install')
        run(g, 'install', '--accept-risk')
        n = next(i for i in range(1, g.calls + 1) if _settle_at(run, i))
        text = run(make('install', cut=(n, True, 'cable')), 'install', '--accept-risk')[1]['text']
        assert text.endswith(last) and 'then remove' not in text, text


def _settle_at(run, n):
    g = make('install', cut=(n, False, 'cable'))
    run(g, 'install', '--accept-risk')
    return g.writing_cut == 'settle'


# ------------------------------------------------------------------------------------------------ L5, and the very first question
@pytest.mark.parametrize('mounted, first', [('rw', 'STILL_OPEN'), (None, 'WAIT_FIRST')])
def test_end_with_an_unusable_tgd_says_that_vendor_is_open(whole, mounted, first):      # noqa: F811
    cli, run = whole
    g = make('end')
    g.mounted, g._status = mounted, lambda: 'link error'
    rc, a, _ = run(g, 'end', '--accept-risk')
    assert rc == 3 and a['text'].startswith(getattr(cli, first)) and 'use remove' in a['text']


def test_goggles_that_say_nothing_are_not_called_other_goggles(whole, monkeypatch):      # noqa: F811
    cli, run = whole
    run(Stock(), 'status')
    for command in ('status', 'try'):
        monkeypatch.setattr(cli, 'choose_goggles', lambda *a: ('X', None))
        real = cli.main

        def first(argv):
            monkeypatch.setattr(cli, 'adb_cmd', lambda adb, *a, timeout=30:      # noqa: F811
                                (0, 'List of devices attached\nX\tdevice\n') if a[0] == 'devices' else
                                (1, "error: device 'X' not found\n"))
            return real(argv)
        monkeypatch.setattr(cli, 'main', first)
        rc, a, _ = run(Stock(), command, '--accept-risk')
        monkeypatch.setattr(cli, 'main', real)
        assert (rc, a['code']) == (3, 'refused') and 'not a DJI Goggles 3' not in a['text']
        assert "the goggles did not answer (error: device 'X' not found): switch them on, connect the USB cable and run %s again" % \
            command in a['text']


# ------------------------------------------------------------------------------------------------ L2, L3, L4
def test_the_n3_try_wants_the_build_an_owner_reported(adb, tmp_path):      # noqa: F811
    mod = _make_built(tmp_path)
    for build in ('99999', ''):
        for verb in ('try', 'resume'):
            rc, o = _run_mod(mod, [verb, '--accept-risk'], adb, tmp_path, {'FAKE_BUILD': build})
            assert rc == 3 and o['n3']['reason'] == 'wrong_firmware' and '29024' in o['text'], o['text']
        assert writes_in(log_lines(tmp_path)) == []
        for verb in ('status', 'end'):          # the way out is open to anybody
            assert _run_mod(mod, [verb, '--accept-risk'], adb, tmp_path, {'FAKE_BUILD': build})[0] == 0
        n3.clear_log(tmp_path)


@pytest.mark.skipif(os.name != 'nt', reason='only Windows looks for programs in the folder one stands in')
@pytest.mark.parametrize('module', ['N3', 'Goggles 2'])
def test_the_other_two_programs_start_nothing_of_the_folder_either(tmp_path, module):
    here, path, record = tmp_path / 'here', tmp_path / 'path', tmp_path / 'record.txt'
    stand_in(here, record, name='planted')
    stand_in(path, record, name='on PATH')
    env = {k: v for k, v in os.environ.items() if k.upper() not in (
        'ANALOG_ADB', 'SHRAMKO_ADB', 'NODEFAULTCURRENTDIRECTORYINEXEPATH')}      # the last one: from tests that ran before
    env['PATH'] = str(path) + os.pathsep + env['PATH']
    subprocess.run([sys.executable, '-X', 'utf8', '-I', str(MODULES[module]), 'status', '--json', '--lock', str(tmp_path / 'lock'),
                    '--out', str(tmp_path / 'run')], cwd=here, env=env, capture_output=True, timeout=60)
    assert {c[0] for c in calls(record)} == {'on PATH'}


@pytest.mark.parametrize('module', ['Goggles 3', 'Goggles 2'])
def test_a_tasklist_that_says_nothing_is_not_a_no(module, monkeypatch):
    monkeypatch.delenv('ANALOG_TEST_TASKLIST', raising=False)
    ask = ('import importlib.util, os, subprocess, sys\nspec = importlib.util.spec_from_file_location("cli", sys.argv[1])\n'
           'cli = importlib.util.module_from_spec(spec)\nspec.loader.exec_module(cli)\nos.name = "nt"\n'
           'def slow(cmd, **k):\n    raise subprocess.TimeoutExpired(cmd, k["timeout"])\n'
           'def silent(cmd, **k):\n    return subprocess.CompletedProcess(cmd, 1, "", "")\n'
           'for cli.subprocess.run in (slow, silent):\n    print(cli.assistant_open())\n')
    r = subprocess.run([sys.executable, '-X', 'utf8', '-I', '-c', ask, str(MODULES[module])], capture_output=True, encoding='utf-8', timeout=60)
    assert r.stdout.split() == ['None', 'None'], r.stderr[-300:]


def test_an_unchecked_dji_assistant_is_said_and_stops_nothing(whole, monkeypatch):      # noqa: F811
    cli, run = whole
    monkeypatch.setattr(cli, 'assistant_open', lambda: None)
    rc, a, err = run(make('try'), 'try', '--accept-risk')
    assert rc == 0 and a['text'].endswith('It could not be checked whether DJI Assistant 2 is open: make sure that it is not.')
    assert 'could not be checked' not in run(make('status'), 'status')[1]['text'] and 'could not be checked' in err


# ------------------------------------------------------------------------------------------------ texts
def test_the_texts_of_the_second_readings():
    contract, readme, one = (flat(p) for p in (ROOT / 'docs/goggles-link-contract.md', PKG / 'README.md', ROOT / 'docs/one-button.md'))
    assert 'is not a permission to switch the goggles off at once' in contract and 'first let the goggles stay on and connected for a minute' in contract
    assert '`result` has `vendor_open` after every verb that was done, `end` and `remove` too' in contract
    assert 'two empty folders, `/data/shramko-analog` and `backup`' in readme
    for text in (contract, readme):
        assert 'No command is refused because of the battery.' in text and 'battery refuses nothing' not in text
    assert 'Nobody has seen a picture on an N3 from our package yet' in one and one.count('shows the picture') == 1     # on Goggles 3
