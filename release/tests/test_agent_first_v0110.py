# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks of where release/v0.11.0 sends a person when a fault comes that nobody foresaw: first to an AI agent of their
own, then to the report. The same address everywhere, and last in the answer, because the window of Goggles Link shows 600
characters of it. No goggles, no adb.
Run: python -X utf8 -m pytest -q release/tests/test_agent_first_v0110.py"""
import importlib.util
import json
import shutil
import subprocess

import pytest

from test_faults_v0110 import temporary
from test_safety_rules_v0110 import menu, whole  # noqa: F401
from test_security_reading_v0110 import PKG, am  # noqa: F401

AGENT = 'https://github.com/AndriiShramko/shramko-analog-fpv-link#with-your-ai-agent'
ISSUES = 'https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/'
WINDOW = 600        # TEXT_CAP in gui/analog.py of Shramko Goggles Link
BREAK = 'the goggles answered something that this program has never seen before, and it was quite a long answer too'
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
