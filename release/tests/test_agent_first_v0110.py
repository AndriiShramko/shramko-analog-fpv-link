# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks of where release/v0.11.0 sends a person after a fault: first to an AI agent of their own, then to the report. The
same address everywhere, and last in the answer, because the window of Goggles Link shows 600 characters of it. An answer that
asks for one clear thing stays as it is. No goggles, no adb.
Run: python -X utf8 -m pytest -q release/tests/test_agent_first_v0110.py"""
import importlib.util
import json
import shutil
import subprocess

import pytest

from test_faults_v0110 import temporary
from test_safety_rules_v0110 import Stock, menu, permanent, whole  # noqa: F401
from test_security_reading_v0110 import PKG, am  # noqa: F401

AGENT = 'https://github.com/AndriiShramko/shramko-analog-fpv-link#with-your-ai-agent'
ISSUES = 'https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/'
WINDOW = 600        # TEXT_CAP in gui/analog.py of Shramko Goggles Link
BREAK = 'the goggles answered something that this program has never seen before, and it was quite a long answer too'
LEFT = 'An earlier analog left files on the goggles: run end, it clears them.'
MODULES = {'g2': 'models/g2/analog_cli_g2.py', 'n3': 'models/n3/analog_cli_n3.py'}


def broken(*_a, **_k):
    raise RuntimeError(BREAK)


def module(name):
    spec = importlib.util.spec_from_file_location('agent_first_' + name, PKG / MODULES[name])
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize('command', ['try', 'end', 'install', 'remove', 'status'])
def test_goggles_3_what_to_do_first_then_the_agent_then_the_report(whole, monkeypatch, command):     # noqa: F811
    cli, run = whole
    monkeypatch.setattr(cli, 'run_menu', broken)
    rc, answer, _ = run(temporary(), command, *([] if command == 'status' else ['--accept-risk']))
    text = answer['text']
    assert (rc, answer['code']) == (1, 'failed') and BREAK in text and '..' not in text
    assert text.endswith('%s (or report it: %s57)' % (AGENT, ISSUES)) and text.count(AGENT) == 1
    before = text[:text.index('Your own AI agent')]
    assert command == 'status' or 'Connect the goggles again, run status, then' in before
    assert command != 'end' or 'ends the Temporary mode' in before
    assert len(text) <= WINDOW


@pytest.mark.parametrize('command, make, last', [
    ('try', lambda: Stock(unhealthy=True), 'did not start healthy and was ended; the goggles run stock.'),
    ('try', lambda: Stock(answers={'start': (1, 'x')}), 'then End.'),
    ('try', lambda: Stock(answers={'commit': (1, 'x')}), LEFT),
    ('install', lambda: Stock(unhealthy=True), 'did not start healthy, so it was taken back; the goggles run stock.'),
    ('install', lambda: Stock(answers={'commit': (1, 'x')}), LEFT),
    ('end', lambda: temporary(answers={'uninstall': None}), 'After that minute, switching the goggles off ends the Temporary mode.'),
    ('end', lambda: temporary(answers={'uninstall': (1, 'x')}), 'Switching the goggles off always ends the Temporary mode.'),
    ('remove', lambda: permanent(running=True, answers={'stop': (1, 'it runs on')}),
     'run boot-off, switch the goggles off and on, then Remove again (it runs on).'),
    ('remove', lambda: permanent(answers={'uninstall': (1, 'x')}), 'then Remove again.')],
    ids=['try not healthy', 'try not started', 'try not loaded', 'install not healthy', 'install not done', 'end without an answer',
         'end not done', 'remove not stopped', 'remove not done'])
def test_a_failure_of_the_work_on_the_goggles_ends_with_the_agent_too(whole, command, make, last):     # noqa: F811
    cli, run = whole
    rc, answer, log = run(make(), command, '--accept-risk')
    told, space, rest = answer['text'].partition(' ' + cli.HELP)
    assert (rc, answer['code']) == (1, 'failed') and space and rest == '', answer['text']
    assert told.endswith(last) and len(told) < WINDOW, told         # all about the goggles can be read in the window
    assert 'FAILED: ' + answer['text'] in log


@pytest.mark.parametrize('command, make, last', [
    ('end', lambda: temporary(answers={'stop': (1, 'session did not stop')}), 'switch the goggles off and on, then End again'),
    ('install', lambda: Stock(answers={'settle': None}), 'If it does not say on_at_power_on, run boot-on'),
    ('boot-on', temporary, 'switch the goggles off and on first'),
    ('resume', lambda: permanent(answers={'start': (1, 'x')}), 'switch the goggles off and on, then run status')],
    ids=['the session did not stop', 'only the start is missing', 'a try runs', 'switch off and on'])
def test_a_failure_that_asks_for_one_clear_thing_asks_for_nothing_else(whole, command, make, last):     # noqa: F811
    _cli, run = whole
    rc, answer, _ = run(make(), command, '--accept-risk')
    assert (rc, answer['code']) == (1, 'failed') and last in answer['text'] and AGENT not in answer['text'], answer['text']


def test_a_cable_that_is_out_is_one_clear_thing(whole):     # noqa: F811
    _cli, run = whole
    g, seen = temporary(), 0
    run(g, 'end', '--accept-risk')
    for n in range(1, g.calls + 1):
        answer = run(temporary(cut=(n, True, 'cable')), 'end', '--accept-risk')[1]
        if answer['code'] == 'failed':
            seen += 1
            assert 'Connect the goggles again, run status, then end.' in answer['text'] and AGENT not in answer['text'], (n, answer['text'])
    assert seen > 3


def test_a_needed_power_off_is_one_clear_thing(whole):     # noqa: F811
    _cli, run = whole
    g = temporary()
    g.dji = {'dji_sdrs_agent': 'stopped'}
    answer = run(g, 'end', '--accept-risk')[1]
    assert answer['code'] == 'needs_power_cycle' and AGENT not in answer['text']


@pytest.mark.parametrize('verb, text, step, one', [
    ('install', 'an earlier tinkerglass left /vendor/tinkerglass on these goggles: Remove clears it; nothing was changed', 'LEFT', True),
    ('try', 'upgrade_info still holds a tinkerglass start: Remove it first; nothing else was changed', None, True),
    ('try', 'push /data/x failed: error', 'LEFT', True),
    ('end', 'SELinux could not be switched to permissive on these goggles; nothing was changed', 'LEFT', False),
    ('status', 'adb does not see the goggles', 'step', True),
    ('boot-off', 'tgd does not report it as off', None, False)])
def test_what_counts_as_one_clear_thing(whole, verb, text, step, one):     # noqa: F811
    cli, _run = whole
    steps = {None: [], 'LEFT': [cli.LEFT], 'step': cli.next_step(verb)}[step]
    assert cli.asks_one_thing(verb, cli.then(text, steps), steps, text) is one


@pytest.mark.parametrize('name, issue', [('g2', '75'), ('n3', '57')])
@pytest.mark.parametrize('stop', ['', '.'])
def test_the_modules_say_it_too(monkeypatch, tmp_path, capsys, name, issue, stop):
    mod = module(name)

    def cut(*_a):
        raise RuntimeError(BREAK + stop)
    monkeypatch.setattr(mod, 'check_sums', cut)
    rc = mod.main(['status', '--json', '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'run')])
    answer = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert (rc, answer['code']) == (1, 'failed') and len(answer['text']) <= WINDOW
    assert answer['text'] == 'RuntimeError: %s. Your own AI agent can find out why: %s (or report it: %s%s)' % (
        BREAK, AGENT, ISSUES, issue)


def test_a_refusal_that_asks_for_one_clear_thing_does_not_send_to_an_agent(whole, tmp_path):     # noqa: F811
    _cli, run = whole
    (tmp_path / 'tasks.txt').write_text('DJI Assistant 2.exe    4711 Console    1    100 K\n', encoding='utf-8')
    rc, answer, _ = run(temporary(), 'try', '--accept-risk')
    assert rc == 3 and 'close DJI Assistant 2 first' in answer['text'] and 'agent' not in answer['text']


def test_one_address_in_the_whole_package(whole):     # noqa: F811
    cli, _run = whole
    told = [cli.AGENT_URL, module('g2').AGENT_URL, module('n3').AGENT_URL,
            json.loads((PKG / 'tools.json').read_text(encoding='utf-8'))['agent_help']]
    assert told == [AGENT] * 4
    assert '<%s>' % AGENT in (PKG / 'README.md').read_text(encoding='utf-8')


@pytest.mark.skipif(shutil.which('powershell') is None, reason='needs Windows PowerShell')
def test_the_powershell_starter_names_both(tmp_path):
    for n in ('analog_menu.ps1', 'tools.json'):
        shutil.copyfile(PKG / n, tmp_path / n)
    p = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(tmp_path / 'analog_menu.ps1'), 'status',
                        '-Offline', '-ToolsDir', str(tmp_path / 'tools')], capture_output=True, timeout=240)
    text = ''.join((p.stdout + p.stderr).decode('utf-8', 'replace').split())
    assert ('Help,yourownAIagentfirst:%s(orreportit:%s57)' % (AGENT, ISSUES)) in text, text[-400:]
