# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks of the installers release/v0.8.0 may start for service mode: which file is taken, how it is started and
what its exit code means. The installers here are a few bytes of text; none is ever started, and adb is not used.
Run: python -X utf8 -m pytest -q release/tests/test_goggles_link_installers_v080.py"""
import hashlib
import importlib.util
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[1] / 'v0.8.0'
CLI = PKG / 'analog_cli.py'
NAME = 'ShramkoGogglesLink-Setup-%s.exe'


def load_cli(path=CLI):
    spec = importlib.util.spec_from_file_location('analog_cli_v080_installers', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def body(version):
    return ('the installer of %s' % version).encode()


def made_up_list():
    """The versions of the real list, each with the SHA-256 of a made-up file."""
    return {hashlib.sha256(body(v)).hexdigest(): v for v in load_cli().GGL_SETUPS.values()}


@pytest.fixture
def cli(monkeypatch, tmp_path):
    mod = load_cli()
    monkeypatch.setattr(mod, 'GGL_SETUPS', made_up_list())
    monkeypatch.setenv('USERPROFILE', str(tmp_path))
    monkeypatch.setattr(mod.Path, 'home', staticmethod(lambda: tmp_path))
    (tmp_path / 'Downloads').mkdir()
    return mod


def put(tmp_path, version, data=None, name=None):
    p = tmp_path / 'Downloads' / (name or NAME % version)
    p.write_bytes(body(version) if data is None else data)
    return p


class Log:
    dir = None

    def __init__(self):
        self.lines = []

    def say(self, text):
        self.lines.append(text)


# --------------------------------------------------------------------------------------------------- the list itself
def test_the_list_goes_from_the_newest_version_to_the_oldest_and_has_todays():
    setups = load_cli().GGL_SETUPS
    versions = [tuple(int(n) for n in v.split('.')) for v in setups.values()]
    assert versions == sorted(set(versions), reverse=True)      # the first is the newest; no version twice
    assert all(re.fullmatch('[0-9a-f]{64}', sha) for sha in setups)
    assert setups['5b9e3628502f29227c64ccdc28bfc7d1666f70db8602c9174049edce3612ade1'] == '1.10.2'
    assert setups['e8395676cd386c727aff69f3b5ea3103268f485db393d58b432500df0dabad2f'] == '1.7.0'
    assert versions[-1] == (1, 6, 6)


def test_only_one_file_of_the_package_holds_the_list():
    shas = list(load_cli().GGL_SETUPS)
    holders = [p.name for p in PKG.rglob('*') if p.is_file() and p.suffix in ('.py', '.sh', '.ps1', '.json', '.md')
               and any(s in p.read_text(encoding='utf-8', errors='replace') for s in shas)]
    assert holders == ['analog_cli.py']


# --------------------------------------------------------------------------------------------------- which file
@pytest.mark.parametrize('version', ['1.6.6', '1.8.5', '1.10.2'])
def test_a_listed_file_is_taken(cli, tmp_path, version):
    f = put(tmp_path, version)
    assert cli.pick_ggl_setup(None) == (f, version, [])


def test_the_newest_listed_one_is_taken_whatever_the_files_are_called(cli, tmp_path):
    put(tmp_path, '1.9.1')                      # by its name it comes after 1.10.2
    put(tmp_path, '1.7.0', name=NAME % '9.9.9')
    newest = put(tmp_path, '1.10.2', name='ShramkoGogglesLink-Setup (3).exe')
    put(tmp_path, '1.11.0')                     # newer still, and not listed
    assert cli.pick_ggl_setup(None) == (newest, '1.10.2', [])


@pytest.mark.parametrize('data', [b'another program', body('1.10.2')[:-1], body('1.10.2') + b'\0', b''],
                         ids=['renamed', 'cut off', 'changed', 'empty'])
def test_a_file_with_only_the_name_of_a_listed_one_is_refused(cli, tmp_path, data):
    put(tmp_path, '1.10.2', data)
    assert cli.pick_ggl_setup(None) == (None, None, [NAME % '1.10.2'])


def test_the_named_file_goes_by_its_sha256_too(cli, tmp_path):
    here, elsewhere = put(tmp_path, '1.10.2'), tmp_path / 'my own name.exe'
    elsewhere.write_bytes(body('1.8.0'))
    assert cli.pick_ggl_setup(str(elsewhere)) == (elsewhere, '1.8.0', [])
    elsewhere.write_bytes(b'another program')
    assert cli.pick_ggl_setup(str(elsewhere)) == (here, '1.10.2', [])      # never the named one
    here.unlink()
    assert cli.pick_ggl_setup(str(elsewhere)) == (None, None, ['my own name.exe'])


def test_a_file_that_cannot_be_read_is_not_taken(cli, tmp_path, monkeypatch):
    held, good = put(tmp_path, '1.10.2'), put(tmp_path, '1.8.0')
    real = cli.sha256_file

    def sha256_file(p):
        if Path(p) == held:
            raise PermissionError(13, 'in use')
        return real(p)
    monkeypatch.setattr(cli, 'sha256_file', sha256_file)
    assert cli.pick_ggl_setup(None) == (good, '1.8.0', [])


# --------------------------------------------------------------------------------------------------- how it is started
def started(cli, monkeypatch, devices, code=0):
    """bring_up_adb with adb's answers from `devices` and an installer that ends with `code`: (devices or the refusal,
    the starts, the waits)."""
    starts, waits, answers = [], [], list(devices)

    def run(cmd, **kw):
        starts.append((cmd, kw))
        return subprocess.CompletedProcess(cmd, code)
    monkeypatch.setattr(cli.subprocess, 'run', run)
    monkeypatch.setattr(cli.time, 'sleep', waits.append)
    monkeypatch.setattr(cli, 'adb_devices', lambda adb: answers.pop(0) if len(answers) > 1 else answers[0])
    log = Log()
    try:
        got = cli.bring_up_adb(log, 'adb', None)
    except cli.Refused as e:
        got = e
    return got, starts, waits, log


def test_the_taken_file_is_started_once_with_the_reading_options_and_no_keyboard(cli, tmp_path, monkeypatch):
    f = put(tmp_path, '1.10.2')
    got, starts, waits, log = started(cli, monkeypatch, [[], [], ['SERIAL']])
    assert got == ['SERIAL'] and len(starts) == 1 and len(waits) == 1
    cmd, kw = starts[0]
    assert cmd == [str(f), '--cli', '--scan-report', '--no-update-check']
    assert kw['stdin'] == subprocess.DEVNULL        # its questions go into a log: nobody would see them
    assert 'Goggles Link 1.10.2' in log.lines[0]


@pytest.mark.parametrize('code, word', [(3, 'already open'), (4, 'DJI Assistant 2')])
def test_an_installer_that_stopped_before_the_goggles_is_told_at_once(cli, tmp_path, monkeypatch, code, word):
    put(tmp_path, '1.10.2')
    got, starts, waits, _ = started(cli, monkeypatch, [[]], code)
    assert isinstance(got, cli.Refused) and got.code == 'needs_service_mode' and word in str(got)
    assert len(starts) == 1 and waits == []


def test_goggles_that_answer_count_more_than_the_exit_code(cli, tmp_path, monkeypatch):
    put(tmp_path, '1.10.2')
    assert started(cli, monkeypatch, [[], ['SERIAL']], 3)[0] == ['SERIAL']


@pytest.mark.parametrize('there', [False, True], ids=['no installer', 'an unlisted one'])
def test_without_a_listed_one_nothing_starts_and_one_sentence_says_what_to_do(cli, tmp_path, monkeypatch, there):
    if there:
        put(tmp_path, '1.11.0')
    got, starts, _, _ = started(cli, monkeypatch, [[]])
    assert isinstance(got, cli.Refused) and got.code == 'needs_service_mode' and starts == []
    assert 'save Shramko Goggles Link 1.10.2 from %s in your Downloads folder and run this command again' \
        % cli.GGL_PAGE in str(got)
    assert (NAME % '1.11.0' in str(got)) == there


# --------------------------------------------------------------------------------- started from inside Goggles Link
def test_from_inside_goggles_link_no_installer_is_looked_for_or_started(cli, tmp_path, monkeypatch):
    put(tmp_path, '1.10.2')
    monkeypatch.setattr(cli, 'pick_ggl_setup', lambda explicit: pytest.fail('looked for an installer'))
    monkeypatch.setattr(cli.subprocess, 'run', lambda *a, **k: pytest.fail('started a program'))
    monkeypatch.setattr(cli, 'adb_devices', lambda adb: [])
    with pytest.raises(cli.Refused) as e:
        cli.bring_up_adb(Log(), 'adb', str(tmp_path / 'Downloads' / (NAME % '1.10.2')), service_mode=False)
    assert e.value.code == 'needs_service_mode'
    assert str(e.value) == 'adb does not see the goggles: turn on service mode first; nothing was started'
    monkeypatch.setattr(cli, 'adb_devices', lambda adb: ['SERIAL'])
    assert cli.bring_up_adb(Log(), 'adb', None, service_mode=False) == ['SERIAL']
    assert cli.bring_up_adb(Log(), 'adb', None) == ['SERIAL']           # adb is there already: nothing to turn on


# --------------------------------------------------------------------------------------------------- analog_menu.sh
def find_bash():
    """Git Bash on Windows (a bare `bash` can be WSL's), else the bash on PATH."""
    if os.name != 'nt':
        return shutil.which('bash')
    git = shutil.which('git')
    for root in Path(git).resolve().parents if git else ():
        for sub in ('bin', 'usr/bin'):
            if (root / sub / 'bash.exe').is_file():
                return str(root / sub / 'bash.exe')
    return None


BASH = find_bash()


@pytest.mark.skipif(BASH is None, reason='needs bash')
def test_the_shell_script_takes_the_same_file(tmp_path):
    text = (PKG / 'analog_menu.sh').read_text(encoding='utf-8')
    function = text[text.index('pick_gl() {'):text.index('if ! adb_up; then')]
    source = CLI.read_text(encoding='utf-8')
    begin = source.index('GGL_SETUPS = {')
    end = source.index('}\n', begin) + 2
    (tmp_path / 'analog_cli.py').write_text(source[:begin] + 'GGL_SETUPS = %r\n' % made_up_list() + source[end:],
                                            encoding='utf-8')
    (tmp_path / 'pick.sh').write_text('REL=%s\nPY="%s"\n%s\nif pick_gl; then echo "$GL_VERSION|$SETUP"; '
                                      'else echo "none|${UNLISTED:-}"; fi\n'
                                      % (tmp_path.as_posix(), Path(sys.executable).as_posix(), function),
                                      encoding='utf-8', newline='\n')
    (tmp_path / 'Downloads').mkdir()
    env = dict(os.environ, USERPROFILE=str(tmp_path), HOME=str(tmp_path), MSYS_NO_PATHCONV='1')
    env.pop('ANALOG_GGL_SETUP', None)

    def ask(**more):
        r = subprocess.run([BASH, (tmp_path / 'pick.sh').as_posix()], env=dict(env, **more), capture_output=True,
                           text=True, encoding='utf-8', timeout=60)
        return r.stdout.strip()
    assert ask() == 'none|'
    put(tmp_path, '1.11.0')
    assert ask() == 'none|' + NAME % '1.11.0'
    put(tmp_path, '1.9.1')
    newest = put(tmp_path, '1.10.2')
    assert ask() == '1.10.2|' + newest.as_posix()
    own = tmp_path / 'my own name.exe'
    own.write_bytes(body('1.8.0'))
    assert ask(ANALOG_GGL_SETUP=str(own)) == '1.8.0|' + own.as_posix()


def test_the_shell_script_starts_it_the_same_way():
    text = (PKG / 'analog_menu.sh').read_text(encoding='utf-8')
    begin = text.index('  timeout 600 "$SETUP"')
    lines = text[begin:text.index('  t0=$SECONDS', begin)].splitlines()
    assert lines[0].split(' > ')[0] == '  timeout 600 "$SETUP" --cli --scan-report --no-update-check < /dev/null'
    for code, words in load_cli().GGL_STOPPED.items():
        assert '    %d) adb_up || refuse "%s";;' % (code, words) in lines
    newest = next(iter(load_cli().GGL_SETUPS.values()))
    assert 'save Shramko Goggles Link %s from %s in your Downloads folder' % (newest, load_cli().GGL_PAGE) in text
