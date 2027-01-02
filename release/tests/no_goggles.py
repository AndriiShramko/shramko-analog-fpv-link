# SPDX-License-Identifier: AGPL-3.0-or-later
"""The lock that keeps every test away from real goggles, whatever is broken in the code under test. conftest.py of
release/tests and of tests turns it on before anything else is imported.

On 29.12.2026 a test run with one rule broken on purpose installed our package on real goggles: the code no longer saw the
stand-in adb of the test and went on to a real one. A test cannot promise which adb broken code will find, so the lock sits
where every adb looks: ADB_SERVER_SOCKET. adb takes the address of its server from it, and for an address that is not this
computer it starts no server of its own. Programs hand their environment on, so the packages v0.4 to v0.11.0 and whatever
they start get it too. A real adb then says after some 20 seconds that it cannot connect.

A Goggles Link installer talks to the goggles without adb. The packages look for one in ANALOG_GGL_SETUP and in the
Downloads folder of USERPROFILE, so the first is taken away and the second is an empty folder."""
import atexit
import os
import re
import shutil
import sys
import tempfile

NAME, NOWHERE = 'ADB_SERVER_SOCKET', 'tcp:192.0.2.1:5037'       # TEST-NET-1 (RFC 5737): nobody has this address
TAKEN_AWAY = ('ANALOG_ADB', 'SHRAMKO_ADB', 'ANALOG_GGL_SETUP')
INSTALLER_BYTES = 5_000_000         # a real Goggles Link installer has some 60 MB, the stand-ins of the tests a few bytes
STARTS = ('os.system', 'os.exec', 'os.spawn', 'os.posix_spawn')


class RealGoggles(RuntimeError):
    """A test wanted to start something that could reach real goggles."""


def _watch(event, args):
    """Python calls this before it starts any program, and an exception here stops the start. Nothing takes it off."""
    if event == 'subprocess.Popen':
        program, argv, _cwd, env = args
        if (os.environ if env is None else env).get(NAME) != NOWHERE:
            raise RealGoggles('this test starts a program without %s=%s: build its environment from os.environ'
                              % (NAME, NOWHERE))
        if not program:             # Windows gives the whole command line as one string
            program = re.match(r'\s*(?:"([^"]*)"|(\S*))', argv).group(0) if isinstance(argv, str) else list(argv)[0]
        name = os.fsdecode(program).strip().strip('"')
        if 'shramkogoggleslink' in name.lower() and os.path.isfile(name) and os.path.getsize(name) > INSTALLER_BYTES:
            raise RealGoggles('this test starts a real Goggles Link installer')
    elif event.startswith('os.startfile'):
        raise RealGoggles('no test opens a file with the program Windows has for it')
    elif event in STARTS and os.environ.get(NAME) != NOWHERE:
        raise RealGoggles('this test starts a program without %s=%s' % (NAME, NOWHERE))


def lock():
    """Called by conftest.py, once for the whole run."""
    if getattr(sys, '_no_goggles', None):
        return
    os.environ[NAME] = NOWHERE
    for name in TAKEN_AWAY:
        os.environ.pop(name, None)
    home = tempfile.mkdtemp(prefix='no-goggles-')
    atexit.register(shutil.rmtree, home, ignore_errors=True)
    real = os.path.join(os.environ.get('USERPROFILE') or os.path.expanduser('~'), '.gitconfig')
    if os.path.isfile(real):        # git goes on with the settings it had
        os.environ.setdefault('GIT_CONFIG_GLOBAL', real)
    os.environ['USERPROFILE'] = home
    sys.addaudithook(_watch)
    sys._no_goggles = home


def broken():
    """What is missing of the lock, as a list of sentences; empty: it holds."""
    out = []
    home = getattr(sys, '_no_goggles', None)
    if not home:
        out.append('conftest.py did not turn the lock on')
    if os.environ.get(NAME) != NOWHERE:
        out.append('%s is %r' % (NAME, os.environ.get(NAME)))
    out += ['%s is set' % name for name in TAKEN_AWAY if name in os.environ]
    if not home or os.environ.get('USERPROFILE') != home or os.path.exists(os.path.join(home, 'Downloads')):
        out.append('USERPROFILE is not the empty folder of the lock')
    return out
