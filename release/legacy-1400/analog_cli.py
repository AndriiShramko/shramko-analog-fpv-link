#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""analog_cli.py - Shramko Analog FPV Link v0.4.2-alpha: the colour one-click on DJI Goggles 3 (firmware 01.00.1400),
as a menu-cli/1 entry a program can drive. The same session as the one-click package's start script (analog_v04.sh),
with no second window. Python 3.9 or newer (standard library only).

    python analog_cli.py status [--json]                  read-only: is a colour session on, and the goggles' state
    python analog_cli.py try --accept-risk [--json]       start the colour session: the PC holds it for --minutes
    python analog_cli.py end --accept-risk [--json]       end the colour session now; the goggles go back to normal

The temporary mode on 01.00.1400 is a session the PC holds for N minutes and then undoes; there is no "until
power-off" mode here, so there is no install, remove, boot-off or usb verb. Options: --adb PATH (the program's adb;
it is used only when its SHA-256 is the pinned r37.0.3 below, otherwise the pinned adb of the package is used),
--minutes N (1 to 60, how long the session runs, default 5), --ggl-setup PATH (a Shramko Goggles Link installer, run
only when its SHA-256 is one listed below, to turn on service mode), --out DIR (run folder), --lock DIR,
--expect-device SERIAL and --expect-incremental N (refuse before any change when the one adb device is another one),
--label TEXT (a run label echoed in the result and the run folder's name), --no-service-mode (the program turned
service mode on itself and always passes this: with no adb device the answer is needs_service_mode at once, no
installer is started and Downloads is not searched; the v0.4 session would start a Goggles Link installer for its
SELinux step, so when SELinux on the goggles is not permissive yet `try` is refused (exit 3) before any change, and
the session it starts gets no installer path and no Downloads folder to look in).
With --json the last line of standard output is one JSON object (contract menu-cli/1); the log goes to standard error.
Exit codes: 0 done, 1 failed, 2 the risk was not accepted, 3 refused (nothing was changed), 64 wrong arguments.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

VERSION = 'v0.4.2-alpha'
PROTOCOL = 'menu-cli/1'
HERE = Path(__file__).resolve().parent
# The v0.4 one-click package this entry drives: next to this file when a zip is built with both in one folder, else
# release/v0.4 of the repository (this file lives in release/legacy-1400/, not in the published v0.4 folder, and not
# inside release/v0.6.0/, whose builder and CLI refuse any file their SHA256SUMS.txt does not list).
APP = HERE if (HERE / 'analog_v04.sh').is_file() else HERE.parent / 'v0.4'
V04 = APP / 'analog_v04.sh'           # the one-click's start script: this CLI drives it, it does not copy it
RUNS = Path(os.environ.get('ANALOG_RUNS') or (Path.home() / 'shramko-analog-runs'))
REPORT_URL = 'https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/57'
GGL_PAGE = 'https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/'
# The adb this session is pinned to: Android platform-tools r37.0.3 for Windows, the same SHA-256 as tools.json and
# the GL_SHAS list analog_v04.sh checks. A program's adb of any other build is not used for the session.
PINNED_ADB_SHA = '89d108360a3bf2924d3bea837239edaccc22fd6ff5befd3787c4348a9fe4f09d'
# The one firmware this package works on: 01.00.1400, whose ro.build.version.incremental is 32055
# (docs/goggles-link-contract.md, the known firmware pairs). The session re-checks the radio images itself.
FW_1400 = '32055'
# Shramko Goggles Link installers 1.6.6 to 1.7.0, the same list as tools.json, to turn on service mode
GGL_SHAS = frozenset((
    'def2c05aae8268c81945357067b5f7dfd152e72080079b6617139e07a189a385',
    'e119ffd98f3e390a42ee9ca41394797732043e6ac9144e1855ece0ce5396c282',
    'e626dfc34b201c2f2a1e6c541932721c6ea1f68e726e9b1f2b7e46d4ea1c7908',
    '628d84fab3d82a7c6810d8bead8bd10c0e16954f705e8230e22a59d52f8dd50b',
    'e8395676cd386c727aff69f3b5ea3103268f485db393d58b432500df0dabad2f',
))
# What each verb does and the plain-words result when it is done. 01.00.1400 has no Permanent mode: the session the
# PC holds is all there is, so `end` is the only way off it and there is nothing to install or remove.
VERBS = {
    'status': ('check', None),
    'try': ('start', 'The colour session is running: the goggles show the analog picture for the minutes you set.'),
    'end': ('stop', 'The colour session is ended; the goggles are back to normal (DJI digital mode).'),
}
SERIAL_RE = re.compile(r'[A-Za-z0-9._:][A-Za-z0-9._:-]{0,63}')      # an adb serial we pass on; never one that starts with '-'
INCREMENTAL_RE = re.compile(r'[0-9]{1,12}')
DJI_ASSISTANT = ('dji assistant 2.exe', 'djiservice.exe', 'djiservicecore.exe', 'djibrowser.exe')


class Refused(Exception):
    """Stopped before anything on the goggles was changed. `code` is the contract's machine word."""

    def __init__(self, text, code='refused'):
        super().__init__(text)
        self.code = code


class Run:
    def __init__(self, verb, as_json, out_dir):
        self.verb, self.as_json, self.dir = verb, as_json, out_dir
        self.lines = []
        self.stream = sys.stderr if as_json else sys.stdout     # the log never mixes into the JSON line

    def say(self, text):
        line = '%s %s' % (time.strftime('%H:%M:%S'), text)
        self.lines.append(line)
        print(line, file=self.stream, flush=True)
        if self.dir:
            with open(self.dir / 'timeline.txt', 'a', encoding='utf-8') as f:
                f.write(line + '\n')


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


CODE_SUFFIXES = {'.py', '.pyc', '.pyo', '.pyd', '.pth', '.dll', '.so', '.exe', '.ps1', '.cmd', '.bat'}


def unlisted_code(folder):
    """Files Python or Windows could run that SHA256SUMS.txt does not list (a module dropped next to ours would be
    imported). runs/ holds only our own logs; __pycache__ is never read."""
    sums = folder / 'SHA256SUMS.txt'
    listed = {ln.split()[1].lstrip('*') for ln in sums.read_text(encoding='utf-8').splitlines()
              if len(ln.split()) == 2} if sums.is_file() else set()
    out = []
    for p in folder.rglob('*'):
        rel = p.relative_to(folder).as_posix()
        parts = rel.split('/')
        if (p.suffix.lower() in CODE_SUFFIXES and parts[0] != 'runs' and '__pycache__' not in parts
                and rel not in listed and p.is_file()):
            out.append(rel)
    return sorted(out)


def check_sums(folder):
    """Every file listed in folder/SHA256SUMS.txt has that SHA-256. Returns the names that differ or are missing."""
    bad = []
    sums = folder / 'SHA256SUMS.txt'
    if not sums.is_file():
        return ['SHA256SUMS.txt']
    for line in sums.read_text(encoding='utf-8').splitlines():
        parts = line.split()
        if len(parts) != 2:
            continue
        name = parts[1].lstrip('*')
        p = folder / name
        if '..' in Path(name).parts or not p.is_file() or sha256_file(p) != parts[0].lower():
            bad.append(name)
    return bad


def assistant_open():
    """True when DJI Assistant 2 or its service runs (Windows only; elsewhere False). ANALOG_TEST_TASKLIST: tests."""
    test = os.environ.get('ANALOG_TEST_TASKLIST')
    if test:
        text = Path(test).read_text(encoding='utf-8', errors='replace')
    elif os.name == 'nt':
        try:
            text = subprocess.run(['tasklist'], capture_output=True, text=True, timeout=30).stdout
        except (OSError, subprocess.SubprocessError):
            return False
    else:
        return False
    names = {ln.strip().strip('"').split('  ')[0].strip().lower() for ln in text.splitlines()}
    return any(n in names for n in DJI_ASSISTANT)


def adb_cmd(adb, *args, timeout=30):
    try:
        r = subprocess.run([adb, *args], capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or '').replace('\r', '')
    except (OSError, subprocess.SubprocessError) as e:
        return -1, str(e)


def adb_devices(adb):
    rc, out = adb_cmd(adb, 'devices')
    if rc != 0:
        return None
    return [ln.split('\t')[0] for ln in out.splitlines()[1:] if ln.endswith('\tdevice')]


def selinux_permissive(adb, serial):
    """Read-only, the same test as perm_ok in release/v0.3.1/analog_common.sh: True when the goggles report SELinux
    permissive (getenforce says so, or /sys/fs/selinux/enforce ends in 0). Anything else, also no answer, is False."""
    rc, out = adb_cmd(adb, '-s', serial, 'shell',
                      'ulimit -c 0; getenforce 2>/dev/null; cat /sys/fs/selinux/enforce 2>/dev/null')
    out = out.strip()
    return rc == 0 and ('permissive' in out.lower() or out.endswith('0'))


def pick_ggl_setup(explicit):
    cands = []
    if explicit:
        cands.append(Path(explicit))
    dl = Path(os.environ.get('USERPROFILE') or Path.home()) / 'Downloads'
    if dl.is_dir():
        cands += sorted(dl.glob('ShramkoGogglesLink-Setup*.exe'), reverse=True)
    for c in cands:
        if c.is_file() and sha256_file(c) in GGL_SHAS:
            return c
    return None


def bring_up_adb(run, adb, ggl_setup, service_mode=True):
    """One adb device, or service mode turned on through a pinned Shramko Goggles Link installer. Returns the serials.
    service_mode=False (--no-service-mode, what Goggles Link always passes): the caller turned service mode on itself,
    so with no device this answers needs_service_mode at once, starts no installer and does not look in Downloads."""
    devs = adb_devices(adb)
    if devs is None:
        raise Refused('adb does not run (%s): pass the program\'s pinned adb with --adb' % adb)
    if devs:
        return devs
    if not service_mode:
        raise Refused('adb does not see the goggles: turn service mode on first, then try again; nothing was changed',
                      code='needs_service_mode')
    setup = pick_ggl_setup(ggl_setup)
    if setup is None:
        raise Refused('adb does not see the goggles, and no Shramko Goggles Link installer (1.6.6 to 1.7.0) with a '
                      'known SHA-256 was found to turn on service mode: download it from %s into Downloads, '
                      'or pass --ggl-setup' % GGL_PAGE, code='needs_service_mode')
    run.say('Shramko Goggles Link: turning on service mode until the goggles are switched off (up to 10 min)')
    log = (run.dir / 'goggles_link.txt') if run.dir else None
    # An installer in Downloads can be swapped between its SHA-256 check and its start (same user): run a private
    # copy whose hash is checked once more, so what runs is what was verified (#140, point 3).
    fd, tmp = tempfile.mkstemp(prefix='ShramkoGogglesLink-Setup-', suffix='.exe')
    try:
        with os.fdopen(fd, 'wb') as out, open(setup, 'rb') as src:
            shutil.copyfileobj(src, out)
        if sha256_file(tmp) not in GGL_SHAS:
            raise Refused('the Shramko Goggles Link installer changed while it was being copied; try again',
                          code='needs_service_mode')
        with open(log or os.devnull, 'w', encoding='utf-8') as f:
            subprocess.run([tmp, '--cli', '--scan-report', '--no-update-check'], stdout=f,
                           stderr=subprocess.STDOUT, timeout=600)
    except (OSError, subprocess.SubprocessError) as e:
        raise Refused('Shramko Goggles Link could not turn on service mode (%s)' % e, code='needs_service_mode')
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    t0 = time.time()
    while time.time() - t0 < 180:
        devs = adb_devices(adb) or []
        if devs:
            return devs
        time.sleep(5)
    raise Refused('no adb device 3 minutes after Shramko Goggles Link (see %s)' % log, code='needs_service_mode')


def pid_alive(pid):
    """True unless the process is surely gone. Never os.kill on Windows: there it ends the process."""
    if pid <= 0:
        return True
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL('kernel32', use_last_error=True)
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        k32.CloseHandle.argtypes = (wintypes.HANDLE,)
        h = k32.OpenProcess(0x1000, False, pid)         # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ctypes.get_last_error() != 87        # 87: no such process; access denied means it runs
        try:
            code = wintypes.DWORD()
            return not k32.GetExitCodeProcess(h, ctypes.byref(code)) or code.value == 259   # STILL_ACTIVE
        finally:
            k32.CloseHandle(h)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def take_lock(lock, verb, again=True):
    try:
        lock.mkdir(parents=False)
    except FileExistsError:
        try:
            owner = (lock / 'owner').read_text(encoding='utf-8', errors='replace')[:90].strip()
        except OSError:
            owner = '?'
        m = re.match(r'analog \S+ \S+, pid (\d+), ', owner)
        if again and m and not pid_alive(int(m.group(1))):     # a CLI of ours that was killed: its lock is stale
            free_lock(lock)
            return take_lock(lock, verb, again=False)
        raise Refused('another session holds %s (%s); if none runs, delete that folder' % (lock, owner), code='busy')
    (lock / 'owner').write_text('analog %s %s, pid %d, %s\n' % (VERSION, verb, os.getpid(),
                                                                  time.strftime('%Y-%m-%d %H:%M:%S')), encoding='utf-8')


def free_lock(lock):
    try:
        (lock / 'owner').unlink()
    except OSError:
        pass
    try:
        lock.rmdir()
    except OSError:
        pass


def default_lock():
    """The lock folder. On Windows this and the one-click's Git Bash scripts both use %TMP%; on POSIX a lock in
    shared /tmp could be held by another local user, so the name carries the uid (#140, point 3). The session is
    started with ANALOG_LOCK set to this, so the start script uses the same folder."""
    base = os.environ.get('TMP') or os.environ.get('TEMP')
    if base:
        return os.path.join(base, 'shramko-analog-goggles.lock')
    uid = getattr(os, 'getuid', lambda: -1)()
    name = 'shramko-analog-goggles-%d.lock' % uid if uid >= 0 else 'shramko-analog-goggles.lock'
    return os.path.join('/tmp', name)


def tools_dir():
    """Where the one-click launcher keeps its downloaded, SHA-256-checked tools (launcher.ps1: -ToolsDir, else
    ANALOG_HOME/tools, else the local app data). None when neither is set."""
    home = os.environ.get('ANALOG_HOME')
    if home:
        return Path(home) / 'tools'
    local = os.environ.get('LOCALAPPDATA')
    if local:
        return Path(local) / 'ShramkoAnalogFPV' / 'tools'
    return None


def find_bash():
    """The Git Bash the start script runs in, in the launcher's own order: ANALOG_BASH, then a system Git for
    Windows installation, then the Git Bash the launcher downloaded into its tools folder, then PATH."""
    env = os.environ.get('ANALOG_BASH')
    if env and Path(env).is_file():
        return env
    cands = []
    for base in (os.environ.get('ProgramFiles'), os.environ.get('ProgramFiles(x86)'),
                 os.path.join(os.environ.get('LOCALAPPDATA') or '', 'Programs')):
        if base:
            cands.append(Path(base) / 'Git' / 'usr' / 'bin' / 'bash.exe')
    t = tools_dir()
    if t:
        cands.append(t / 'git' / 'usr' / 'bin' / 'bash.exe')
    for c in cands:
        if c.is_file():
            return str(c)
    for name in ('bash', 'sh'):
        p = shutil_which(name)
        if p:
            return p
    raise Refused('no Git Bash found to run the start script: set ANALOG_BASH to its bash.exe, or run the '
                  'one-click launcher once so it downloads the tools', code='failed')


def pick_adb(run, explicit):
    """The adb the session runs with. The program's own adb is used only when its SHA-256 is the pinned r37.0.3;
    otherwise the package's pinned adb (the launcher downloaded and checked it against tools.json) is used.
    ANALOG_TEST_PINNED_ADB_SHA: tests run with a fake adb."""
    pinned = os.environ.get('ANALOG_TEST_PINNED_ADB_SHA') or PINNED_ADB_SHA

    def pinned_ok(p):
        try:
            return sha256_file(str(p)) == pinned
        except OSError:
            return False

    if explicit and explicit != 'adb':
        if pinned_ok(explicit):
            return explicit
        run.say('the adb at %s is not the pinned r37.0.3: the session uses the package\'s own adb' % explicit)
    t = tools_dir()
    if t:
        p = t / 'adb' / 'platform-tools' / 'adb.exe'
        if p.is_file():
            if not pinned_ok(p):
                raise Refused('the package\'s adb at %s differs from the pinned r37.0.3: run the one-click '
                              'launcher once so it downloads the tools again' % p, code='tampered')
            return str(p)
    if explicit and explicit != 'adb':
        raise Refused('the adb at %s is not the pinned r37.0.3 (sha256 %s...) and the package has no adb of its '
                      'own: pass the pinned one, or run the one-click launcher once so it downloads the tools'
                      % (explicit, pinned[:12]), code='wrong_device')
    return 'adb'      # by hand with no --adb and no tools folder: whatever adb is on PATH


def shutil_which(name):
    for d in os.environ.get('PATH', '').split(os.pathsep):
        if not d:
            continue
        p = Path(d) / (name + '.exe' if os.name == 'nt' else name)
        if p.is_file():
            return str(p)
    return None


def read_state():
    """(state line, run folder) from the runs folder's last_run.state, or (None, None). The supervisor of the
    one-click and this CLI write the same file, so a session started either way is seen by both."""
    try:
        line = (RUNS / 'last_run.state').read_text(encoding='utf-8', errors='replace').strip()
    except OSError:
        return None, None
    if line.startswith('started '):
        return 'started', line[len('started '):].strip()
    if line.startswith('finished '):
        return 'finished', line
    return None, None


def session_pid(run_dir):
    """The Git Bash pid in the run folder's .child.pid, or None. Only a plain positive number counts: `kill -1` or
    `kill 0` would signal every process of the user or the whole group."""
    try:
        text = (Path(run_dir) / '.child.pid').read_text(encoding='utf-8').strip()
    except OSError:
        return None
    if not re.fullmatch(r'[0-9]{1,10}', text) or int(text) <= 0:
        return None
    return int(text)


def bash_alive(bash, pid):
    """True when the session process is still up. The pid is the Git Bash one in .child.pid, so the check runs in
    Git Bash too (kill -0); a Windows-side check would look at a different pid space. The answer is what the shell
    prints (`up` / `down`), not its exit code: `... && echo up || echo down` exits 0 either way."""
    if not isinstance(pid, int) or pid <= 0:
        return False
    rc, out = bash_cmd(bash, 'kill -0 "$1" 2>/dev/null && echo up || echo down', str(pid))
    return rc == 0 and out == 'up'


def bash_cmd(bash, script, *args, timeout=30):
    """Run a fixed script in Git Bash. Values go in as "$1", "$2"... (argv), never pasted into the script text."""
    try:
        r = subprocess.run([bash, '-c', script, '_', *args], capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or '').strip()
    except (OSError, subprocess.SubprocessError) as e:
        return -1, str(e)


def launch_session(run, bash, adb, ggl_setup, out_dir, seconds, service_mode=True):
    """Start analog_v04.sh in the background, the same way the one-click supervisor does: a Git Bash process that
    writes its own pid to .child.pid and then execs the start script. It restores the goggles itself when it ends
    (analog_v04.sh traps TERM), so this returns at once and `end` can stop it from another process.
    service_mode=False (--no-service-mode): the published scripts look for a Goggles Link installer in
    ANALOG_GGL_SETUP and in ${USERPROFILE:-$HOME}/Downloads (pick_gl in analog_v04.sh, SETUP in analog_common.sh).
    The session gets neither: ANALOG_GGL_SETUP is removed and USERPROFILE points at an empty folder of the run, so
    should the session ever need Goggles Link (adb gone, SELinux enforcing) it finds no installer and refuses."""
    pidf = out_dir / '.child.pid'
    env = dict(os.environ)
    env.update(ANALOG_OUT=str(out_dir), ANALOG_ADB=str(adb), ANALOG_LOCK=str(run.lock_dir),
               ANALOG_ONECLICK_CONSENT='yes')
    env.pop('ANALOG_GGL_SETUP', None)
    if not service_mode:
        empty = out_dir / 'no-installer'
        empty.mkdir(exist_ok=True)
        env['USERPROFILE'] = str(empty)
    elif ggl_setup:
        env['ANALOG_GGL_SETUP'] = str(ggl_setup)
    log = open(out_dir / 'session_output.txt', 'w', encoding='utf-8')
    script = 'echo $$ > "$1"; shift; exec bash "$@"'
    args = [bash, '-c', script, '_', str(pidf), str(V04), 'start', '--accept-risk', '--seconds', str(seconds)]
    flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
    try:
        subprocess.Popen(args, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                         creationflags=flags, close_fds=True)
    except OSError as e:
        log.close()
        raise Refused('the start script could not be launched (%s)' % e)
    for _ in range(50):                       # wait for the pid file: the session is up when it appears
        if pidf.is_file():
            break
        time.sleep(0.1)
    log.close()
    if not pidf.is_file():
        raise Refused('the start script did not start (no %s); see %s' % (pidf.name, out_dir / 'session_output.txt'))


def stop_session(run, bash, run_dir):
    """Send the session a TERM (the graceful stop analog_v04.sh restores on) and wait for it to finish restoring.
    Returns the exit state. A session that is already gone needs nothing."""
    pid = session_pid(run_dir)
    if not pid or not bash_alive(bash, pid):
        return 'gone'
    run.say('Stopping the colour session (pid %d); the goggles go back to normal (about a minute)' % pid)
    # TERM, then wait for the process to be gone: analog_v04.sh restores on its way out (trap 'exit 130' TERM).
    # The pid parsed above goes in as "$1"; the run folder (it comes from --out) never enters the command line.
    bash_cmd(bash, 'kill -TERM "$1" 2>/dev/null; true', str(pid), timeout=30)
    t0 = time.time()
    while time.time() - t0 < 180:
        if not bash_alive(bash, pid):
            return 'stopped'
        time.sleep(1)
    return 'timeout'


def main(argv=None):
    ap = argparse.ArgumentParser(prog='analog_cli.py', description=__doc__.split('\n')[0])
    ap.add_argument('verb', choices=sorted(VERBS))
    ap.add_argument('--accept-risk', action='store_true')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--adb', default=os.environ.get('ANALOG_ADB') or 'adb')
    ap.add_argument('--ggl-setup', default=os.environ.get('ANALOG_GGL_SETUP'))
    ap.add_argument('--minutes', type=int, default=5)
    ap.add_argument('--out')
    ap.add_argument('--lock', default=os.environ.get('ANALOG_LOCK') or default_lock())
    ap.add_argument('--serial')
    ap.add_argument('--expect-device')
    ap.add_argument('--expect-incremental')
    ap.add_argument('--label', default='')
    ap.add_argument('--no-service-mode', action='store_true')   # Goggles Link passes it on every call (menu-cli/1)
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return 64 if e.code else 0
    if a.label and not re.fullmatch(r'[A-Za-z0-9._-]{1,40}', a.label):
        print('--label: 1 to 40 of A-Z a-z 0-9 . _ -', file=sys.stderr)
        return 64
    for name in ('serial', 'expect_device'):
        v = getattr(a, name)
        if v is not None and not SERIAL_RE.fullmatch(v):
            print('--%s: 1 to 64 of A-Z a-z 0-9 . _ : -, not starting with -' % name.replace('_', '-'), file=sys.stderr)
            return 64
    if a.expect_incremental is not None and not INCREMENTAL_RE.fullmatch(a.expect_incremental):
        print('--expect-incremental: 1 to 12 digits', file=sys.stderr)
        return 64
    if not 1 <= a.minutes <= 60:
        print('--minutes: 1 to 60', file=sys.stderr)
        return 64
    verb = a.verb
    result = {'contract': 1, 'protocol': PROTOCOL, 'version': VERSION, 'verb': verb, 'ok': False, 'code': 'failed',
              'text': '', 'state': None, 'run_dir': None, 'result': None, 'tinkerglass_usb': None,
              'stock_now': None, 'needs_power_cycle': None, 'firmware': None, 'pinned_bundle': None,
              'label': a.label or None}

    def finish(rc):
        if run.dir:
            (run.dir / 'result.json').write_text(json.dumps(result, indent=1, default=str) + '\n', encoding='utf-8')
        if a.json:
            print(json.dumps(result, default=str, ensure_ascii=False), flush=True)
        else:
            print(('DONE: ' if result['ok'] else 'STOPPED: ') + result['text'], flush=True)
        return rc

    run = Run(verb, a.json, None)
    if verb != 'status' and not a.accept_risk:
        result.update(code='needs_risk', text='%s changes the goggles: read README.md, then add --accept-risk' % verb)
        return finish(2)

    out_dir = Path(a.out) if a.out else RUNS / ('%s-%s%s' % (time.strftime('%Y%m%d-%H%M%S'), verb,
                                                              '-' + a.label if a.label else ''))
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        run.dir = out_dir
        result['run_dir'] = str(out_dir)
    except OSError as e:
        result.update(text='cannot create the run folder %s (%s)' % (out_dir, e))
        return finish(1)

    lock = Path(a.lock)
    run.lock_dir = str(lock)
    have_lock = False
    try:
        # release/v0.4/SHA256SUMS.txt is the bin/ manifest analog_v04.sh checks when it pushes to the goggles, not a
        # package list like v0.5.1's, so the entry point itself is not counted as "unlisted code"; foreign code still is.
        # This entry's own folder (release/legacy-1400) has its own SHA256SUMS.txt that lists this file.
        own = Path(__file__).name
        bad = check_sums(APP)
        bad += ['%s (not in the package)' % n for n in unlisted_code(APP) if not (APP == HERE and n == own)]
        if APP != HERE:
            bad += check_sums(HERE)
            bad += ['%s (not in the package)' % n for n in unlisted_code(HERE)]
        if bad:
            raise Refused('these files differ from the pinned SHA-256: %s; download the release again'
                          % ', '.join(bad[:5]), code='tampered')
        run.say('Shramko Analog FPV Link %s: %s (run folder %s)' % (VERSION, verb, out_dir))
        state, run_dir = read_state()
        running = False
        if state == 'started' and run_dir:
            pid = session_pid(run_dir)
            if pid:                       # the pid is a Git Bash one: only Git Bash can ask whether it lives
                running = bash_alive(find_bash(), pid)

        # `end` and `status` never take the lock: the session holds it while it runs and neither verb changes the
        # goggles, so fighting the session for the lock would only get in the way.
        if verb == 'end':
            if not running:
                if state == 'started':    # a session that died with its window: tidy the state file
                    (RUNS / 'last_run.state').write_text('finished 1 %s\n' % run_dir, encoding='utf-8')
                result.update(ok=True, code='done', state='idle',
                              text='No colour session is running; the goggles are already back to normal.')
                return finish(0)
            how = stop_session(run, find_bash(), run_dir)
            (RUNS / 'last_run.state').write_text('finished %s %s\n' % (0 if how != 'timeout' else 1, run_dir),
                                                 encoding='utf-8')
            if how == 'timeout':
                result.update(code='failed', state='session_running',
                              text='The session did not end in 3 minutes: switch the goggles off and on to undo it.')
                return finish(1)
            result.update(ok=True, code='done', state='idle', text=VERBS['end'][1])
            return finish(0)

        if verb == 'status':
            # read-only: report the session, touch nothing on the goggles (no service mode, no writes)
            if running:
                result.update(ok=True, code='done', state='session_running', run_dir=run_dir,
                              text='A colour session is running (run folder %s).' % run_dir)
            else:
                result.update(ok=True, code='done', state='idle', stock_now=True, needs_power_cycle=False,
                              text='No colour session is running; the goggles are in their normal (DJI digital) mode.')
            return finish(0)

        # try
        if running:
            result.update(code='busy', state='session_running', run_dir=run_dir,
                          text='A colour session is already running (run folder %s); end it first.' % run_dir)
            return finish(3)
        bash = find_bash()
        # take the lock for the checks below, then hand it back so the session can take it itself
        take_lock(lock, verb)
        have_lock = True
        try:
            adb = pick_adb(run, a.adb)
            if assistant_open():     # whatever adb sees: never next to a DJI firmware update
                raise Refused('DJI Assistant 2 or its DJIService is running: close DJI Assistant 2 first; never start '
                              'this during a firmware update; nothing was changed')
            devs = bring_up_adb(run, adb, a.ggl_setup, service_mode=not a.no_service_mode)
            if len(devs) != 1:
                raise Refused('more than one adb device: leave only the DJI Goggles 3 connected')
            if not SERIAL_RE.fullmatch(devs[0]):
                raise Refused('the adb device has a serial number this program does not pass on: %r' % devs[0][:64],
                              code='not_goggles3')
            if a.serial and devs[0] != a.serial:
                raise Refused('the adb device is %s, not %s' % (devs[0], a.serial), code='wrong_device')
            if a.expect_device and devs[0] != a.expect_device:
                raise Refused('the adb device is %s, not the expected %s: nothing was changed'
                              % (devs[0], a.expect_device), code='wrong_device')
            rc, model = adb_cmd(adb, '-s', devs[0], 'shell', 'ulimit -c 0; getprop ro.product.device')
            if rc != 0 or 'zv902' not in model:
                raise Refused('the adb device is not a DJI Goggles 3 (e3t_zv902)', code='not_goggles3')
            rc, inc = adb_cmd(adb, '-s', devs[0], 'shell', 'ulimit -c 0; getprop ro.build.version.incremental')
            result['firmware'] = inc.strip() if rc == 0 else None
            if result['firmware'] != FW_1400:
                raise Refused('the goggles have firmware build %s; this package works on 01.00.1400 (%s) only: '
                              'nothing was changed' % (result['firmware'], FW_1400), code='wrong_device')
            if a.expect_incremental and result['firmware'] != a.expect_incremental:
                raise Refused('the goggles have firmware build %s, not the expected %s: nothing was changed'
                              % (result['firmware'], a.expect_incremental), code='wrong_device')
            if a.no_service_mode and not selinux_permissive(adb, devs[0]):
                # analog_v04.sh (published, never edited) runs a Goggles Link installer from its SELinux step whenever
                # SELinux is not permissive yet, and looks for it in Downloads. --no-service-mode forbids both.
                raise Refused('SELinux on the goggles is not permissive yet, and the 01.00.1400 session would start a '
                              'Shramko Goggles Link installer (and look in Downloads) to make it so, which '
                              '--no-service-mode forbids: run Goggles Link\'s service mode with its SELinux step '
                              'first, then try again; nothing was changed')
        finally:
            free_lock(lock)
            have_lock = False
        # with --no-service-mode the session gets no installer either: the caller owns service mode
        launch_session(run, bash, adb, None if a.no_service_mode else a.ggl_setup, out_dir, a.minutes * 60,
                       service_mode=not a.no_service_mode)
        RUNS.mkdir(parents=True, exist_ok=True)
        (RUNS / 'last_run.state').write_text('started %s\n' % out_dir, encoding='utf-8')
        result.update(ok=True, code='done', state='session_running',
                      text=VERBS['try'][1] + ' It runs for %d minute(s); use end to stop it sooner.' % a.minutes)
        return finish(0)
    except Refused as e:
        result.update(code=e.code, text=str(e))
        run.say('REFUSED: %s' % e)
        return finish(3)
    except Exception as e:  # noqa: BLE001 - the JSON line must still come out
        result.update(code='failed', text='%s: %s (report it: %s)' % (type(e).__name__, e, REPORT_URL))
        run.say('FAILED: %s' % result['text'])
        return finish(1)
    finally:
        if have_lock:
            free_lock(lock)


if __name__ == '__main__':
    sys.exit(main())