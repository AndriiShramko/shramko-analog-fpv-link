# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks of the installers release/v0.11.0 may start for service mode: which file is taken, how it is started and
what its exit code means. The installers here are a few bytes of text, or a small program of Windows (hostname.exe); no
installer is ever started, and adb is not used.
Run: python -X utf8 -m pytest -q release/tests/test_goggles_link_installers_v0110.py"""
import hashlib
import importlib.util
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[1] / 'v0.11.0'
CLI = PKG / 'analog_cli.py'
NAME = 'ShramkoGogglesLink-Setup-%s.exe'


def load_cli(path=CLI):
    spec = importlib.util.spec_from_file_location('analog_cli_v0110_installers', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def picked(cli, explicit=None):
    """pick_ggl_setup's answer as (path, version, names), with the file let go again."""
    held, names = cli.pick_ggl_setup(explicit)
    if held is None:
        return None, None, names
    with held:
        return Path(held.path), held.version, names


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


windows = pytest.mark.skipif(os.name != 'nt', reason='the installers are Windows programs; only there they are held')


# --------------------------------------------------------------------------------------------------- the list itself
def test_the_list_goes_from_the_newest_version_to_the_oldest_and_has_todays():
    setups = load_cli().GGL_SETUPS
    versions = [tuple(int(n) for n in v.split('.')) for v in setups.values()]
    assert versions == sorted(set(versions), reverse=True)      # the first is the newest; no version twice
    assert all(re.fullmatch('[0-9a-f]{64}', sha) for sha in setups)
    assert setups['bb97e67ae722bff4f3df2d2c4c5958578e4775bf4ef0dab10d94138eed2fc92c'] == '1.10.3'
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
    assert picked(cli) == (f, version, [])


def test_the_newest_listed_one_is_taken_whatever_the_files_are_called(cli, tmp_path):
    put(tmp_path, '1.9.1')                      # by its name it comes after 1.10.2
    put(tmp_path, '1.7.0', name=NAME % '9.9.9')
    newest = put(tmp_path, '1.10.2', name='ShramkoGogglesLink-Setup (3).exe')
    put(tmp_path, '1.11.0')                     # newer still, and not listed
    assert picked(cli) == (newest, '1.10.2', [])


@pytest.mark.parametrize('data', [b'another program', body('1.10.2')[:-1], body('1.10.2') + b'\0', b''],
                         ids=['renamed', 'cut off', 'changed', 'empty'])
def test_a_file_with_only_the_name_of_a_listed_one_is_refused(cli, tmp_path, data):
    put(tmp_path, '1.10.2', data)
    assert picked(cli) == (None, None, [NAME % '1.10.2'])


def test_the_named_file_goes_by_its_sha256_too(cli, tmp_path):
    here, elsewhere = put(tmp_path, '1.10.2'), tmp_path / 'my own name.exe'
    elsewhere.write_bytes(body('1.8.0'))
    assert picked(cli, str(elsewhere)) == (elsewhere, '1.8.0', [])
    elsewhere.write_bytes(b'another program')
    assert picked(cli, str(elsewhere)) == (here, '1.10.2', [])      # never the named one
    here.unlink()
    assert picked(cli, str(elsewhere)) == (None, None, ['my own name.exe'])


@windows
def test_a_file_that_is_still_being_written_is_not_taken(cli, tmp_path):
    loading, good = put(tmp_path, '1.10.2'), put(tmp_path, '1.8.0')
    with open(loading, 'r+b'):
        assert picked(cli) == (good, '1.8.0', [])
    assert picked(cli) == (loading, '1.10.2', [])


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
    assert cmd[1:] == ['--cli', '--scan-report', '--no-update-check'] and os.path.samefile(cmd[0], f)
    assert os.path.isabs(cmd[0]) and kw['executable'] == cmd[0]         # by its full path: nothing is searched for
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
    assert 'save Shramko Goggles Link 1.10.4 from %s in your Downloads folder and run this command again' \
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


# ---------------------------------------------------------------------- the file that is checked is the file that starts
LISTED, OTHER = body('1.10.2'), b'another program'


def start_after(cli, monkeypatch, explicit, between):
    """bring_up_adb with `between` done after the check and before the start: (the program Windows is told to start, its
    bytes at that moment, what `between` was refused)."""
    seen, refused = [], []

    class Hook(Log):
        def say(self, text):
            for do in between:
                try:
                    do()
                except OSError as e:
                    refused.append(e)

    def run(cmd, **kw):
        seen.append((kw.get('executable') or cmd[0], Path(kw.get('executable') or cmd[0]).read_bytes()))
        return subprocess.CompletedProcess(cmd, 0)
    monkeypatch.setattr(cli.subprocess, 'run', run)
    answers = [[], ['SERIAL']]
    monkeypatch.setattr(cli, 'adb_devices', lambda adb: answers.pop(0))
    assert cli.bring_up_adb(Hook(), 'adb', explicit) == ['SERIAL'] and len(seen) == 1
    return Path(seen[0][0]), seen[0][1], refused


@windows
@pytest.mark.parametrize('how', ['written over', 'exchanged', 'deleted', 'its folder renamed'])
def test_a_checked_installer_cannot_be_exchanged_before_the_start(cli, tmp_path, monkeypatch, how):
    f, other = put(tmp_path, '1.10.2'), tmp_path / 'other.exe'
    other.write_bytes(OTHER)

    def turn():
        if how == 'its folder renamed':
            os.rename(f.parent, tmp_path / 'aside')
            f.parent.mkdir()
        if how == 'exchanged':
            os.replace(other, f)
        elif how == 'deleted':
            f.unlink()
        else:
            f.write_bytes(OTHER)
    _path, data, refused = start_after(cli, monkeypatch, None, [turn])
    assert data == LISTED and len(refused) == 1
    f.write_bytes(OTHER)            # let go again when the installer has ended


def link(at, to):
    if os.path.lexists(at):
        os.rmdir(at) if os.name == 'nt' else os.unlink(at)
    if os.name == 'nt':
        real(['cmd', '/c', 'mklink', '/J', str(at), str(to)], check=True, stdout=subprocess.DEVNULL)
    else:
        os.symlink(to, at)


real = subprocess.run


def test_a_folder_link_that_is_turned_in_between_changes_nothing(cli, tmp_path, monkeypatch):
    for name, data in (('good', LISTED), ('bad', OTHER)):
        (tmp_path / name).mkdir()
        (tmp_path / name / 'Setup.exe').write_bytes(data)
    at = tmp_path / 'link'
    link(at, tmp_path / 'good')
    path, data, refused = start_after(cli, monkeypatch, str(at / 'Setup.exe'), [lambda: link(at, tmp_path / 'bad')])
    assert refused == [] and (at / 'Setup.exe').read_bytes() == OTHER       # the link did turn
    assert data == LISTED and os.path.samefile(path, tmp_path / 'good' / 'Setup.exe')


def test_a_bare_name_is_the_file_in_this_folder_and_no_other_one(cli, tmp_path, monkeypatch):
    for name, data in (('here', LISTED), ('on path', OTHER)):
        (tmp_path / name).mkdir()
        (tmp_path / name / 'MySetup.exe').write_bytes(data)
    monkeypatch.chdir(tmp_path / 'here')
    monkeypatch.setenv('PATH', str(tmp_path / 'on path') + os.pathsep + os.environ['PATH'])
    path, data, _ = start_after(cli, monkeypatch, 'MySetup.exe', [lambda: os.chdir(tmp_path)])
    assert data == LISTED and path.is_absolute() and os.path.samefile(path, tmp_path / 'here' / 'MySetup.exe')


@windows
def test_a_held_program_does_start(cli, tmp_path, monkeypatch):
    f = tmp_path / 'a b & c.exe'
    small = Path(os.environ['SystemRoot']) / 'System32' / 'HOSTNAME.EXE'
    shutil.copyfile(small, f)
    monkeypatch.setattr(cli, 'GGL_SETUPS', {hashlib.sha256(f.read_bytes()).hexdigest(): '1.10.2'})
    held, _ = cli.pick_ggl_setup(str(f))
    with held, open(tmp_path / 'log.txt', 'w') as out:
        assert held.run(out) == real([str(small), '--cli'], capture_output=True).returncode     # it knows no options
        with pytest.raises(OSError):
            f.unlink()
    f.unlink()
