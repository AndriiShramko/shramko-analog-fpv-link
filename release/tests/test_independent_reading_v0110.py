# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks of what an independent reader found in this package at commit 3f72c65 (no goggles, no adb); each test fails there:
a Windows whose `tasklist` writes its heading in another language stopped every command, and a command that a pulled cable cut off
did not say what to do next. What an owner's Goggles N3 really say is in test_analog_cli_n3.py. The goggles are the simulated ones of
test_safety_rules_v0110.py.
Run: python -X utf8 -m pytest -q release/tests/test_independent_reading_v0110.py"""
import re
import subprocess
import sys
from pathlib import Path

import pytest

from test_faults_v0110 import temporary
from test_safety_rules_v0110 import Stock, menu, permanent, whole  # noqa: F401
from test_security_reading_v0110 import PKG, am  # noqa: F401
from test_true_answers_v0110 import flat

ROOT = PKG.parents[1]
MODULES = {'Goggles 3': PKG / 'analog_cli.py', 'Goggles 2': PKG / 'models/g2/analog_cli_g2.py',
           'N3': PKG / 'models/n3/analog_cli_n3.py'}


# ------------------------------------------------------------------------------------------------ F2: a Windows in any language
HEADINGS = {
    'English 437': ('cp437', 'Image Name                     PID Session Name        Session#    Mem Usage'),
    'Polish 852': ('cp852', 'Nazwa obrazu                   PID Nazwa sesji      Nr sesji Użycie pamięci'),
    'Russian 866': ('cp866', 'Имя образа                     PID Имя сессии          № сеанса       Память'),
    'French 850': ('cp850', "Nom de l'image                 PID Nom de la sessio Numéro de s Utilisation"),
    'German 850': ('cp850', 'Abbildname                     PID Sitzungsname       Sitz.-Nr. Größe'),
}
ROWS = '\r\n========================= ======== ================ =========== ============\r\nSystem Idle Process   0 Services  0   8 K\r\n'
DJI = 'DJI Assistant 2.exe           4711 Console                    1    90 000 K\r\n'
# The program's own subprocess.run with its own arguments: only the name of what it starts is another one, a Python that writes the
# bytes a tasklist of that language writes. -X utf8 as analog_menu.ps1 and Goggles Link's button start it.
READ = '''import importlib.util, os, subprocess, sys
path, code = sys.argv[1], sys.argv[2]
spec = importlib.util.spec_from_file_location("cli", path)
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)
real, asked = subprocess.run, []
def run(cmd, **how):
    asked.append(cmd)
    return real([sys.executable, "-I", "-c", "import sys; sys.stdout.buffer.write(bytes.fromhex(%r))" % code], **how)
os.name = "nt"
cli.subprocess.run = run
print(cli.assistant_open(), asked)
'''


@pytest.mark.parametrize('module', ['Goggles 3', 'Goggles 2'])
@pytest.mark.parametrize('language', list(HEADINGS))
def test_tasklist_is_read_in_every_language(module, language, monkeypatch):
    monkeypatch.delenv('ANALOG_TEST_TASKLIST', raising=False)
    page, heading = HEADINGS[language]
    for rows, is_open in ((ROWS, False), (ROWS + DJI, True)):
        r = subprocess.run([sys.executable, '-X', 'utf8', '-I', '-c', READ, str(MODULES[module]),
                            ('\r\n' + heading + rows).encode(page).hex()], capture_output=True, encoding='utf-8', timeout=60)
        assert r.stdout.strip() == "%s [['tasklist']]" % is_open, r.stderr[-300:]


@pytest.mark.parametrize('module', list(MODULES))
def test_what_adb_says_is_read_whatever_its_letters_are(module):
    ask = ('import importlib.util, sys\nspec = importlib.util.spec_from_file_location("cli", sys.argv[1])\n'
           'cli = importlib.util.module_from_spec(spec)\nspec.loader.exec_module(cli)\n'
           'print(ascii(cli.adb_cmd(sys.executable, "-I", "-c", "import sys; sys.stdout.buffer.write(bytes([0xB9, 0x6F, 0x6B]))")))')
    r = subprocess.run([sys.executable, '-X', 'utf8', '-I', '-c', ask, str(MODULES[module])], capture_output=True, encoding='utf-8',
                       timeout=60)
    assert r.returncode == 0 and "'\\ufffdok'" in r.stdout, r.stderr[-300:]


def test_no_program_is_read_as_text_without_saying_how():
    bare = []
    for f in PKG.rglob('*.py'):
        for call in re.findall(r'subprocess\.(?:run|Popen|check_output)\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)', f.read_text(encoding='utf-8')):
            if re.search(r'text=True|universal_newlines', call) and 'errors=' not in call:
                bare.append('%s: %s' % (f.name, call[:60]))
    assert bare == []


# ------------------------------------------------------------------------------------------------ F3: what to do after a cut
AGAIN = {'try': 'end', 'install': 'remove'}
MAKE = {'try': Stock, 'install': Stock, 'end': temporary, 'remove': lambda **k: permanent(running=True, **k),
        'boot-off': lambda **k: permanent(running=True, **k), 'pause': lambda **k: permanent(running=True, **k),
        'resume': lambda **k: permanent(running=False, **k), 'usb-on': lambda **k: permanent(running=True, **k)}


@pytest.fixture
def cable(monkeypatch):
    """A copy that fails says what deploy_goggles3.py says."""
    def lost(a, b):
        def failed():
            raise RuntimeError("push %s -> %s failed: error: device 'X' not found\n" % (Path(a).name, b))
        return failed
    monkeypatch.setattr(Stock, 'push', lambda self, a, b: self._step(lambda: self.files.__setitem__(b, Path(a).read_bytes()), lost(a, b)))
    monkeypatch.setattr(Stock, 'pull', lambda self, a, b: self._step(lambda: Path(b).write_bytes(self.files[a]), lost(a, b)))


@pytest.mark.parametrize('command', list(MAKE))
def test_a_cable_pulled_out_at_any_moment_ends_with_the_next_step(whole, cable, command):      # noqa: F811
    _cli, run = whole
    g, wrong, cuts = MAKE[command](), [], 0
    assert run(g, command, '--accept-risk')[0] == 0
    step = 'Connect the goggles again, run status, then %s.' % AGAIN.get(command, command)
    for n in range(1, g.calls + 1):
        for done in (False, True):
            g = MAKE[command](cut=(n, done, 'cable'))
            rc, answer, _ = run(g, command, '--accept-risk')
            text = answer['text']
            if rc == 0 or (rc == 3 and not g.log and command != 'end'):
                continue            # it was done before the cable went, or refused before it began
            cuts += 1
            if '\n' in text:             # the last line has to hold all of it
                wrong.append((n, done, 'two lines', text))
            if answer['code'] != 'not_goggles3' and step not in text and not text.endswith('run boot-on'):
                wrong.append((n, done, 'no next step', text))
            if g.log and 'nothing was changed' in text:
                wrong.append((n, done, 'untrue', text))
            if 'not root' in text or 'not DJI Goggles 3 (' in text or 'RuntimeError' in text:
                wrong.append((n, done, 'not what happened', text))
    assert cuts > 3 and not wrong, '%d of %d: %s' % (len(wrong), cuts, wrong[:3])


@pytest.mark.parametrize('command, at, step', [
    ('install', 'pull', 'Nothing of analog is on the goggles: run install again.'),
    ('try', 'push', 'An earlier analog left files on the goggles: run end, it clears them.')])
def test_a_cable_that_is_back_at_once_gets_the_step_for_what_is_there(whole, monkeypatch, command, at, step):      # noqa: F811
    _cli, run = whole

    def lost(self, a, b):
        raise RuntimeError("%s %s failed: error: device 'X' not found\n" % (at, Path(a).name))
    monkeypatch.setattr(Stock, at, lost)
    g = Stock()
    rc, answer, _ = run(g, command, '--accept-risk')
    assert rc == 1 and answer['text'].endswith("not found. " + step), answer['text']


def test_status_names_the_step_for_leftovers(whole):      # noqa: F811
    _cli, run = whole
    g = Stock()
    g.data = True
    rc, answer, _ = run(g, 'status')
    assert (rc, answer['state']) == (0, 'leftovers') and answer['text'].endswith('run end, it clears them.')
    assert run(g, 'end', '--accept-risk')[0] == 0 and run(g, 'status')[1]['state'] == 'not_installed'


def test_remove_does_not_say_stock_while_the_fields_say_no(whole, monkeypatch):      # noqa: F811
    _cli, run = whole
    shell = Stock._shell
    monkeypatch.setattr(Stock, '_shell', lambda self, cmd: 'tinkerglass,adb\n' if 'sys.usb.config' in cmd else shell(self, cmd))
    answer = run(permanent(running=True), 'remove', '--accept-risk')[1]
    assert answer['ok'] and answer['stock_now'] is False and answer['needs_power_cycle'] is True
    assert 'back to stock' not in answer['text'] and answer['text'].endswith('Switch the goggles off and on to finish it.')


# ------------------------------------------------------------------------------------------------ texts
def test_without_goggles_the_cable_comes_before_the_download(whole, monkeypatch):      # noqa: F811
    cli, _run = whole
    monkeypatch.setattr(cli, 'adb_devices', lambda adb: [])
    monkeypatch.setattr(cli, 'pick_ggl_setup', lambda explicit: (None, []))
    with pytest.raises(cli.Refused) as e:
        cli.bring_up_adb(cli.Run('status', True, None), 'adb', None)
    text = str(e.value)
    assert e.value.code == 'needs_service_mode'
    assert 0 < text.index('first switch them on and connect the USB cable') < text.index('service mode') < text.index('Downloads')


def test_the_contract_and_the_thanks_are_complete():
    contract, notice, credits = (flat(p) for p in (ROOT / 'docs/goggles-link-contract.md', PKG / 'NOTICE.md', ROOT / 'CREDITS.md'))
    pin = re.search(r"^VERSION = '([^']+)'", (PKG / 'menu/orchestrator/bundle_pin.py').read_text(encoding='utf-8'), re.M).group(1)
    for word in ('`model`:', '`model_not_ready`', '`unknown`', '`--goggles <name on USB>`', '`REV_0542`', '(`%s`)' % pin):
        assert word in contract, word
    for name in ('kalabayevaltair', 'FLORIANSV35'):
        assert 'https://github.com/%s' % name in notice and 'https://github.com/%s' % name in credits, name


def test_the_readme_says_of_the_n3_what_is_known():
    readme = flat(PKG / 'README.md')
    assert "the check now takes what an owner's goggles really say (issue #73)" in readme
    assert 'We checked it on a PC; the first report of a picture is yours to write, in issue #73.' in readme
    assert 'can start it' not in readme and 'unchanged since v0.7.0, a Try' not in readme
