#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""analog_cli_g2.py - Shramko Analog FPV Link v0.6.0-alpha: EXPERIMENTAL analog-in for DJI Goggles 2 (ZV900 / Pigeon).

Try only, and NOT verified live on a Goggles 2 by us: the owners verify it (issue #75). It shows a 5.8 GHz analog
camera on the Goggles 2's own OLEDs through the goggles' own Pigeon radio die, with the receive-only pipeline from
OpenDJI (https://github.com/LAP87/OpenDJI, MIT; see NOTICE.md). It deploys only the receive/display half:

    try   deploy + run our decoder, on-die streamer and display mod on a die the owner has ALREADY brought up for
          analog (OpenDJI's own bench step - the volatile fastboot bring-up that flashes the radio die's modem-*
          staging - which this project deliberately does NOT ship or automate).
    end   stop all of that and bring stock dji_glasses back; a power-off and on returns the volatile die to stock.

It never flashes the die, never installs a permanent mode, never downgrades firmware, never writes /system,
/vendor, the bootloader, OTP, efuse or the radio public key, and never roots the goggles. The way in is the owner's
OWN root ADB, set up with OpenG2 (https://github.com/unRealityWorks/OpenG2). Without that root ADB this CLI writes
nothing to the goggles and says what is needed.

It is the entry that Shramko Goggles Link's analog dispatcher runs for Goggles 2 firmware:
    python -X utf8 -I analog_cli_g2.py <verb> --json [--accept-risk] --adb <adb> [--no-service-mode] [options]
The last line of standard output is one JSON object; the log goes to standard error. Verbs: status, try, end.
install, remove, boot-off, boot-on, usb-off, usb-on, pause and resume are refused for Goggles 2 in v0.6.0 (Try only).
Exit codes: 0 done, 1 failed, 2 the risk was not accepted, 3 refused (nothing was changed), 64 wrong arguments.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

VERSION = 'v0.6.0-alpha'
MODEL = 'e3t_zv900'                                 # the dispatcher's model field for Goggles 2
FEATURES = ('g2', 'try', 'restore', 'channel')     # g2-specific words; a reader ignores words it does not know
PROTOCOL = 'menu-cli/1'
HERE = Path(__file__).resolve().parent
OPENDJI = HERE / 'source' / 'opendji'
PIPELINE_SH = HERE / 'g2_pipeline.sh'               # our no-flash deploy/status/stop orchestration
BIN_DIR = HERE / 'bin'                              # built by build.sh at release; not in the source tree
REPORT_URL = 'https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/75'
AGENT_URL = 'https://github.com/AndriiShramko/shramko-analog-fpv-link#with-your-ai-agent'      # as in analog_cli.py
HELP = 'Your own AI agent can find out why: %s (or report it: %s)' % (AGENT_URL, REPORT_URL)
OPENG2_URL = 'https://github.com/unRealityWorks/OpenG2'
OPENDJI_URL = 'https://github.com/LAP87/OpenDJI'
# The binaries build.sh produces and the receive/display deploy needs (sdr-view route). We do NOT build or ship the
# radio-die bring-up (the step that writes the die's modem staging partitions, and the RTA7 hook baked into the die
# image): that stays the owner's own OpenDJI bench step (see README.md / NOTICE.md).
BIN_FILES = ('pigeon_adb', 'pigeon_sdr_daemon', 'pigeon_iq_tx',
             'libodji_loader.so', 'mod_display_hook.so', 'mod_sdr_view.so')
# Verbs refused for Goggles 2 in v0.6.0: Try is the only mode. The dispatcher may still send them.
REFUSED_VERBS = ('install', 'remove', 'boot-off', 'boot-on', 'usb-off', 'usb-on', 'pause', 'resume')
# FPV 5.8 GHz R band (Raceband) centre frequencies in MHz, R1..R8. --channel takes one of these.
R_BAND = {'R1': 5658, 'R2': 5695, 'R3': 5732, 'R4': 5769, 'R5': 5806, 'R6': 5843, 'R7': 5880, 'R8': 5917}
SERIAL_RE = re.compile(r'[A-Za-z0-9._:][A-Za-z0-9._:-]{0,63}')
INCREMENTAL_RE = re.compile(r'[0-9]{1,12}')
DJI_ASSISTANT = ('dji assistant 2.exe', 'djiservice.exe', 'djiservicecore.exe', 'djibrowser.exe')
CODE_SUFFIXES = {'.py', '.pyc', '.pyo', '.pyd', '.pth', '.dll', '.so', '.exe', '.com', '.ps1', '.cmd', '.bat', '.sh'}
# Absolute locations we accept bash from. We never resolve bash from PATH or the current directory: the dispatcher
# runs this module with cwd=models/g2, where a planted bash.com/bash.exe would otherwise be picked up (and run).
BASH_CANDIDATES = (r'C:\Program Files\Git\bin\bash.exe', r'C:\Program Files\Git\usr\bin\bash.exe',
                   r'C:\Program Files (x86)\Git\bin\bash.exe', '/bin/bash', '/usr/bin/bash')

# Machine-readable readiness for Goggles Link's one-button flow, parity with the N3 module's `n3` object. When a verb
# cannot proceed, g2.reason names why in a shared vocabulary and g2.needs names the one owner step and the official
# upstream tool for it. This package never performs root or die bring-up itself: those are not automatable within the
# project's rules (no root exploit, no firmware change, reversible writes only). See docs/one-button.md for why, the
# exact blocker per model, and the nearest in-rules path (Goggles Link launches the author's official tool, then this
# package continues). `automatable_by_us` is the flag Goggles Link reads to decide whether to show a guided hand-off.
G2_NEEDS = {
    'needs_root': ('needs_root_adb',
                   {'what': 'root_adb', 'automatable_by_us': False,
                    'official_tool': 'OpenG2', 'official_tool_url': OPENG2_URL,
                    'why': 'the Goggles 3 service-mode command does not open adb on the Goggles 2 (zv900); root is a '
                           'separate owner step, and this package ships no root exploit'}),
    'needs_die_bringup': ('needs_die_bringup',
                   {'what': 'die_bringup', 'automatable_by_us': False,
                    'official_tool': 'OpenDJI', 'official_tool_url': OPENDJI_URL,
                    'why': 'bench bring-up of the Pigeon analog die; OpenDJI drives it from a PC with the die probed, '
                           'this package does not flash the die'}),
    'needs_build': ('payload_not_built', None),
    'needs_bash': ('needs_bash', None),
}


class Refused(Exception):
    def __init__(self, text, code='refused', state=None):
        super().__init__(text)
        self.code = code
        self.state = state


class Run:
    def __init__(self, as_json, out_dir):
        self.as_json, self.dir = as_json, out_dir
        self.stream = sys.stderr if as_json else sys.stdout

    def say(self, text):
        line = '%s %s' % (time.strftime('%H:%M:%S'), text)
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


def check_sums(folder):
    """Every file listed in folder/SHA256SUMS.txt has that SHA-256. Returns the names that differ or are missing."""
    sums = folder / 'SHA256SUMS.txt'
    if not sums.is_file():
        return ['SHA256SUMS.txt']
    bad = []
    for line in sums.read_text(encoding='utf-8').splitlines():
        parts = line.split()
        if len(parts) != 2 or line.lstrip().startswith('#'):
            continue
        name = parts[1].lstrip('*')
        p = folder / name
        if '..' in Path(name).parts or not p.is_file() or sha256_file(p) != parts[0].lower():
            bad.append(name)
    return bad


def unlisted_code(folder):
    """Files Python/Windows/sh could run that SHA256SUMS.txt does not list (a module dropped next to ours would be
    imported). runs/ holds only our own logs; bin/ is built separately and checked against bin/SHA256SUMS.txt."""
    sums = folder / 'SHA256SUMS.txt'
    listed = {ln.split()[1].lstrip('*') for ln in sums.read_text(encoding='utf-8').splitlines()
              if len(ln.split()) == 2 and not ln.lstrip().startswith('#')} if sums.is_file() else set()
    out = []
    for p in folder.rglob('*'):
        rel = p.relative_to(folder).as_posix()
        parts = rel.split('/')
        if (p.suffix.lower() in CODE_SUFFIXES and parts[0] not in ('runs', 'bin') and '__pycache__' not in parts
                and rel not in listed and p.is_file()):
            out.append(rel)
    return sorted(out)

UNCHECKED = 'It could not be checked whether DJI Assistant 2 is open: make sure that it is not.'


def assistant_open():
    """True when DJI Assistant 2 or its service runs (Windows only; elsewhere False). None: tasklist did not say. ANALOG_TEST_TASKLIST:
    tests. The heading of the list is in the language and the code page of the console, so it is read as it comes; the names we
    look for are plain letters."""
    test = os.environ.get('ANALOG_TEST_TASKLIST')
    if test:
        text = Path(test).read_text(encoding='utf-8', errors='replace')
    elif os.name == 'nt':
        try:
            text = subprocess.run(['tasklist'], capture_output=True, encoding='ascii', errors='replace', timeout=30).stdout
        except (OSError, subprocess.SubprocessError):
            return None
        if not text.strip():
            return None
    else:
        return False
    names = {ln.strip().strip('"').split('  ')[0].strip().lower() for ln in text.splitlines()}
    return any(n in names for n in DJI_ASSISTANT)


def adb_cmd(adb, *args, timeout=30):
    try:
        r = subprocess.run([adb, *args], capture_output=True, encoding='utf-8', errors='replace', timeout=timeout)
        return r.returncode, (r.stdout or '').replace('\r', '')
    except (OSError, subprocess.SubprocessError) as e:
        return -1, str(e)


def adb_devices(adb):
    rc, out = adb_cmd(adb, 'devices')
    if rc != 0:
        return None
    return [ln.split('\t')[0] for ln in out.splitlines()[1:] if ln.endswith('\tdevice')]


def take_lock(lock, verb):
    try:
        lock.mkdir(parents=False)
    except FileExistsError:
        try:
            owner = (lock / 'owner').read_text(encoding='utf-8', errors='replace')[:90].strip()
        except OSError:
            owner = '?'
        raise Refused('another session holds %s (%s); if none runs, delete that folder' % (lock, owner), code='busy')
    (lock / 'owner').write_text('analog-g2 %s %s, pid %d, %s\n'
                                % (VERSION, verb, os.getpid(), time.strftime('%Y-%m-%d %H:%M:%S')), encoding='utf-8')


def free_lock(lock):
    try:
        (lock / 'owner').unlink()
    except OSError:
        pass
    try:
        lock.rmdir()
    except OSError:
        pass


def find_bash(explicit):
    """An absolute path to bash, or None. Never from PATH or the current directory (cwd is models/g2 under the
    dispatcher, where a planted bash.* could be run). --bash must itself be an absolute path to an existing file."""
    if explicit:
        p = Path(explicit)
        return str(p) if p.is_absolute() and p.is_file() else None
    for c in BASH_CANDIDATES:
        if Path(c).is_file():
            return c
    return None


def device_root_uid(adb, serial):
    """The uid the goggles' adb shell runs as, or None when it cannot be read. OpenG2 root is uid 0."""
    rc, out = adb_cmd(adb, '-s', serial, 'shell', 'ulimit -c 0; id -u')
    if rc != 0:
        return None
    m = re.search(r'\d+', out)
    return int(m.group()) if m else None


def main(argv=None):
    os.environ['NoDefaultCurrentDirectoryInExePath'] = '1'      # Windows: no adb.exe or tasklist.exe of the folder one stands in
    ap = argparse.ArgumentParser(prog='analog_cli_g2.py', description=__doc__.split('\n')[0])
    ap.add_argument('verb')
    ap.add_argument('--accept-risk', action='store_true')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--adb', default=os.environ.get('ANALOG_ADB') or 'adb')
    ap.add_argument('--out')
    ap.add_argument('--lock', default=os.environ.get('ANALOG_LOCK') or
                    os.path.join(os.environ.get('TMP') or os.environ.get('TEMP') or '/tmp',
                                 'shramko-analog-g2.lock'))
    ap.add_argument('--serial')
    ap.add_argument('--expect-device')
    ap.add_argument('--expect-incremental')
    ap.add_argument('--label', default='')
    ap.add_argument('--no-service-mode', action='store_true')   # accepted; Goggles 2 has no service-mode installer
    ap.add_argument('--ggl-setup')                              # accepted for parity with G3; unused on Goggles 2
    # Goggles 2 (Try) options:
    ap.add_argument('--channel', default='R5')                  # R1..R8 (Raceband 5.8 GHz)
    ap.add_argument('--std', default='ntsc')                    # ntsc | pal | auto (validated below, so bad values
    ap.add_argument('--route', default='sdr-view')              # and bad routes answer with one JSON line, not 64)
    ap.add_argument('--bash')

    def early_refuse(verb, msg):
        """One JSON line (code refused, exit 3) for an argument/verb error, so the dispatcher gets an answer."""
        want_json = '--json' in (argv if argv is not None else sys.argv[1:])
        res = {'contract': 1, 'protocol': PROTOCOL, 'version': VERSION, 'model': MODEL, 'verb': verb, 'ok': False,
               'code': 'refused', 'message': msg, 'text': msg, 'state': None, 'features': list(FEATURES),
               'g2': {'model': MODEL, 'product': None, 'ready': False, 'reason': 'bad_arguments', 'needs': None}}
        print(json.dumps(res, ensure_ascii=False) if want_json else 'STOPPED: ' + msg,
              file=sys.stdout if want_json else sys.stderr, flush=True)
        return 3

    try:
        # The dispatcher passes the same keys it got; keys this module does not define must not fail the run.
        a, _unknown = ap.parse_known_args(argv)
    except SystemExit as e:
        if e.code:      # argparse usage error (e.g. a flag given with no value): still answer, do not exit 64 silent
            return early_refuse('?', 'bad arguments for analog_cli_g2.py')
        return 0        # --help

    if a.verb not in ('status', 'try', 'end') + REFUSED_VERBS:
        return early_refuse(a.verb, 'unknown verb %r; expected status, try or end' % a.verb[:40])
    if a.label and not re.fullmatch(r'[A-Za-z0-9._-]{1,40}', a.label):
        return early_refuse(a.verb, '--label: 1 to 40 of A-Z a-z 0-9 . _ -')
    for name in ('serial', 'expect_device'):
        v = getattr(a, name)
        if v is not None and not SERIAL_RE.fullmatch(v):
            return early_refuse(a.verb, '--%s: 1 to 64 of A-Z a-z 0-9 . _ : -, not starting with -'
                                % name.replace('_', '-'))
    if a.expect_incremental is not None and not INCREMENTAL_RE.fullmatch(a.expect_incremental):
        return early_refuse(a.verb, '--expect-incremental: 1 to 12 digits')
    if a.channel not in R_BAND:
        return early_refuse(a.verb, '--channel: one of %s' % ', '.join(sorted(R_BAND)))
    if a.std not in ('ntsc', 'pal', 'auto'):
        return early_refuse(a.verb, '--std: ntsc, pal or auto')
    if a.route not in ('sdr-view', 'video0'):
        return early_refuse(a.verb, '--route: sdr-view or video0')

    result = {'contract': 1, 'protocol': PROTOCOL, 'version': VERSION, 'model': MODEL, 'verb': a.verb,
              'ok': False, 'code': 'failed', 'text': '', 'state': None, 'run_dir': None, 'result': None,
              'tinkerglass_usb': None, 'stock_now': None, 'needs_power_cycle': None, 'firmware': None,
              'pinned_bundle': None, 'label': a.label or None, 'ours': None, 'ours_reason': None,
              'session': None, 'was_running': None, 'mode_kept': None, 'features': list(FEATURES),
              'g2': {'model': MODEL, 'product': None, 'ready': False, 'reason': None, 'needs': None}}

    def finish(rc):
        result['message'] = result['text']     # the dispatcher reads `message`; keep `text` for our own tooling
        if run.dir:
            (run.dir / 'result.json').write_text(json.dumps(result, indent=1, default=str) + '\n', encoding='utf-8')
        if a.json:
            print(json.dumps(result, default=str, ensure_ascii=False), flush=True)
        else:
            print(('DONE: ' if result['ok'] else 'STOPPED: ') + result['text'], flush=True)
        return rc

    run = Run(a.json, None)

    # Refused verbs. Goggles 2 in v0.6.0 is Try only: the permanent mode (install / remove / boot-off / boot-on)
    # that would survive a reboot is the goal, but no mechanism for power-on-start analog exists yet for Goggles 2
    # in the MIT code we build on (OpenDJI's path is volatile and PC-driven; OpenG2's analog is "in progress"), and
    # we do not ship unverified radio-firmware or /system writes. See issue #75. Refuse with no changes.
    if a.verb in REFUSED_VERBS:
        if a.verb in ('install', 'remove', 'boot-off', 'boot-on'):
            msg = ('the permanent (survives-reboot) mode is not available for Goggles 2 in v0.6.0: there is no '
                   'power-on-start mechanism for it yet in the MIT code we build on, and we do not ship unverified '
                   'persistent writes. Use try (analog until power-off) and end (back to stock). See issue #75.')
        else:
            msg = ('Goggles 2 has the Try mode only in v0.6.0 (%s is not offered). Use try to show analog until '
                   'power-off, end to go back to stock.' % a.verb)
        result.update(code='refused', text=msg)
        result['g2']['reason'] = ('perm_not_shipped' if a.verb in ('install', 'remove', 'boot-off', 'boot-on')
                                  else 'verb_not_in_g2_v0_6_0')     # shared vocabulary with the N3 module
        return finish(3)

    if a.verb != 'status' and not a.accept_risk:
        result.update(code='needs_risk', text='try changes the goggles (volatile, until power-off): read README.md, '
                      'then add --accept-risk')
        return finish(2)

    out_dir = Path(a.out) if a.out else HERE / 'runs' / ('%s-%s%s' % (time.strftime('%Y%m%d-%H%M%S'), a.verb,
                                                                       '-' + a.label if a.label else ''))
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        run.dir = out_dir
        result['run_dir'] = str(out_dir)
    except OSError as e:
        result.update(text='cannot create the run folder %s (%s)' % (out_dir, e))
        return finish(1)

    lock = Path(a.lock)
    lock_held = os.environ.get('ANALOG_LOCK_HELD') == '1'   # the dispatcher already holds --lock; do not retake it
    have_lock = False
    try:
        bad = check_sums(HERE) + ['%s (not in the package)' % n for n in unlisted_code(HERE)]
        if bad:
            raise Refused('these files differ from the pinned SHA-256: %s; download the release again'
                          % ', '.join(bad[:5]), code='tampered')
        if not lock_held:
            take_lock(lock, a.verb)
            have_lock = True
        run.say('Shramko Analog FPV Link %s (Goggles 2, Try): %s (run folder %s)' % (VERSION, a.verb, out_dir))

        dji = a.verb != 'status' and assistant_open()
        if dji is None:
            run.say(UNCHECKED)
        if dji:
            raise Refused('DJI Assistant 2 or its DJIService is running: close it first; never start this during a '
                          'firmware update; nothing was changed')

        devs = adb_devices(a.adb)
        if devs is None:
            raise Refused('adb does not run (%s): install Android platform-tools or pass --adb' % a.adb)
        if not devs:
            raise Refused('adb sees no goggles. Goggles 2 shows analog only with your own root ADB, set up with '
                          'OpenG2 (%s). We do not root the goggles or downgrade firmware; nothing was written.'
                          % OPENG2_URL, code='refused', state='needs_root')
        if len(devs) != 1:
            raise Refused('more than one adb device: leave only the DJI Goggles 2 connected')
        serial = devs[0]
        if not SERIAL_RE.fullmatch(serial):
            raise Refused('the adb device has a serial this program does not pass on: %r' % serial[:64],
                          code='not_goggles2')
        if a.serial and serial != a.serial:
            raise Refused('the adb device is %s, not %s' % (serial, a.serial), code='wrong_device')
        if a.expect_device and serial != a.expect_device:
            raise Refused('the adb device is %s, not the expected %s: nothing was changed' % (serial, a.expect_device),
                          code='wrong_device')

        rc, model = adb_cmd(a.adb, '-s', serial, 'shell', 'ulimit -c 0; getprop ro.product.device')
        if rc != 0 or model.strip() != MODEL:       # exact match, not a substring test
            raise Refused('the adb device is not a DJI Goggles 2 (%s): got %r' % (MODEL, model.strip()[:40]),
                          code='not_goggles2')
        result['g2']['product'] = model.strip()
        rc, inc = adb_cmd(a.adb, '-s', serial, 'shell', 'ulimit -c 0; getprop ro.build.version.incremental')
        result['firmware'] = inc.strip() if rc == 0 else None
        if a.expect_incremental and result['firmware'] != a.expect_incremental:
            raise Refused('the goggles have firmware build %s, not the expected %s: nothing was changed'
                          % (result['firmware'], a.expect_incremental), code='wrong_device')

        uid = device_root_uid(a.adb, serial)
        if uid != 0:
            raise Refused('the Goggles 2 adb shell is not root (uid=%s). Analog needs the owner\'s own root ADB, set '
                          'up with OpenG2 (%s). We do not root the goggles; nothing was written.'
                          % (uid, OPENG2_URL), code='refused', state='needs_root')

        if a.verb == 'status':
            return do_status(a, run, result, serial, finish)
        # try / end touch the goggles: hand off to the OpenDJI pipeline through bash.
        return do_pipeline(a, run, result, serial, finish)
    except Refused as e:
        result.update(code=e.code, text=str(e))
        if e.state:
            result['state'] = e.state
        if e.state in G2_NEEDS:
            reason, needs = G2_NEEDS[e.state]
            result['g2'].update(reason=reason, needs=needs)
        else:
            result['g2']['reason'] = e.state or e.code     # e.g. wrong_device, not_goggles2, tampered, busy
        run.say('REFUSED: %s' % e)
        return finish(3)
    except Exception as e:  # noqa: BLE001 - the JSON line must still come out
        result.update(code='failed', text='%s: %s. %s' % (type(e).__name__, str(e).rstrip('. '), HELP))
        run.say('FAILED: %s' % result['text'])
        return finish(1)
    finally:
        if have_lock:
            free_lock(lock)


PIPELINE_TIMEOUT = 780      # below the dispatcher's MODEL_TIMEOUT (900) so this process times out and cleans up first


def _kill_tree(proc):
    """End the whole g2_pipeline.sh tree (bash + adb children), not only the bash child."""
    try:
        if os.name == 'nt':
            subprocess.run(['taskkill', '/F', '/T', '/PID', str(proc.pid)], capture_output=True, timeout=30)
        else:
            os.killpg(os.getpgid(proc.pid), 9)
    except (OSError, subprocess.SubprocessError, ProcessLookupError):
        pass
    try:
        proc.kill()
    except OSError:
        pass


def run_pipeline(a, run, mode, serial):
    """Run our no-flash g2_pipeline.sh in <mode> (status|start|stop) against this one device. Returns (rc, output)."""
    bash = find_bash(a.bash)
    if bash is None:
        raise Refused('this step needs bash (Git Bash or WSL) at a known absolute path. Install Git for Windows, '
                      'or pass --bash <absolute path>; nothing was changed', state='needs_bash')
    env = dict(os.environ)
    env['ADB_BIN'] = a.adb                          # adb and the serial as separate words (a path with spaces is OK)
    env['SERIAL'] = serial
    env['G2_BIN'] = str(BIN_DIR)
    env['ROUTE'] = a.route
    env['STD'] = a.std
    env['FREQ'] = str(R_BAND[a.channel])
    # Keep MSYS/Git Bash from rewriting the goggles' /data/... and /sys/... paths into Windows paths.
    env['MSYS_NO_PATHCONV'] = '1'
    env['MSYS2_ARG_CONV_EXCL'] = '*'
    run.say('running: g2_pipeline.sh %s (route %s, %s, %d MHz)' % (mode, a.route, a.std, R_BAND[a.channel]))
    log = (run.dir / 'g2_pipeline.log') if run.dir else None
    kw = {}
    if os.name == 'nt':
        kw['creationflags'] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kw['start_new_session'] = True
    try:
        proc = subprocess.Popen([bash, str(PIPELINE_SH), mode], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                encoding='utf-8', errors='replace', env=env, **kw)
    except OSError as e:
        raise Refused('g2_pipeline.sh could not run (%s)' % e, code='failed')
    try:
        out, _ = proc.communicate(timeout=PIPELINE_TIMEOUT)
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        out, _ = proc.communicate()
        out = (out or '') + '\nTIMEOUT after %d s; the process tree was killed.' % PIPELINE_TIMEOUT
    out = out or ''
    if log:
        log.write_text(out, encoding='utf-8', errors='replace')
    for ln in out.splitlines():
        run.say(ln)
    return (proc.returncode if proc.returncode is not None else 1), out


def running_from(out):
    """True when g2_pipeline.sh status shows our analog running (analog.status present, not '(none)')."""
    tail = out.split('=== analog.status ===')[-1][:200]
    return 'analog.status' in out and '(none)' not in tail


def do_status(a, run, result, serial, finish):
    rc, out = run_pipeline(a, run, 'status', serial)
    running = running_from(out)
    result.update(ok=(rc == 0), code='done' if rc == 0 else 'failed',
                  state='temporary_until_power_off' if running else 'not_installed',
                  stock_now=not running, needs_power_cycle=False,
                  result={'route': a.route, 'status_text': out[-1500:]},
                  text=('Analog is running (Try, until you switch the goggles off).' if running
                        else 'Nothing of ours runs on the goggles.'))
    result['g2'].update(ready=bool(running), reason='ok' if running else 'stock')
    return finish(0 if rc == 0 else 1)


def do_pipeline(a, run, result, serial, finish):
    if a.verb == 'end':
        rc, out = run_pipeline(a, run, 'stop', serial)
        if rc != 0:
            result.update(code='failed', text='stop did not finish cleanly; see the log. A power-off and on returns '
                          'the Pigeon die to stock on its own.', needs_power_cycle=True)
            result['g2']['reason'] = 'failed'
            return finish(1)
        result.update(ok=True, code='done', state='not_installed', stock_now=True, needs_power_cycle=False,
                      text='Stopped: our decoder, streamer and display mod are off and stock dji_glasses is back. The '
                           'volatile Pigeon die returns to stock when you switch the goggles off and on.')
        result['g2'].update(ready=False, reason='stock')
        return finish(0)

    # verb == 'try': deploy + run the receive/display pipeline on a die the owner has ALREADY brought up (OpenDJI).
    missing = [n for n in BIN_FILES if not (BIN_DIR / n).is_file()]
    if missing:
        raise Refused('the Goggles 2 binaries are not built: %s missing from %s. Build them from source with '
                      'build.sh (an arm-none-eabi-gcc + Android NDK toolchain), then run try again. Nothing was '
                      'changed.' % (', '.join(missing[:3]), BIN_DIR), state='needs_build')
    bad_bin = check_sums(BIN_DIR)
    if bad_bin:
        # bin/SHA256SUMS.txt is written by build.sh next to the binaries, so this only catches a corrupted or
        # half-finished build, not tampering; rebuild to fix it.
        raise Refused('a built binary does not match bin/SHA256SUMS.txt (corrupted or incomplete build): %s; '
                      'rebuild with build.sh' % ', '.join(bad_bin[:3]), state='needs_build')
    run.say('try: deploy + run (channel %s / %d MHz, std %s, route %s). The channel is chosen when you bring the die '
            'up (OpenDJI); changing it needs a new bring-up and about 30 s.'
            % (a.channel, R_BAND[a.channel], a.std, a.route))
    rc, out = run_pipeline(a, run, 'start', serial)
    if rc != 0:
        # The commonest cause is the die not being brought up for analog: point there, nothing of ours changed state.
        if '2ca3:5002' in out or 'not on USB' in out:
            raise Refused('the Pigeon analog die is not up. Bring it up for analog first with OpenDJI\'s own bench '
                          'procedure on your own goggles (%s); this project does not flash the die. Nothing of ours '
                          'was started.' % OPENDJI_URL, state='needs_die_bringup')
        result.update(code='failed', text='the deploy did not finish; see the log. A power-off and on returns the '
                      'goggles to stock.', needs_power_cycle=True)
        result['g2']['reason'] = 'failed'
        return finish(1)
    running = running_from(out)
    result.update(ok=True, code='done', state='temporary_until_power_off', stock_now=False, needs_power_cycle=False,
                  result={'channel': a.channel, 'freq_mhz': R_BAND[a.channel], 'std': a.std, 'route': a.route,
                          'analog_running': running},
                  text='Deployed and started (channel %s / %d MHz). It lasts until you switch the goggles off; end '
                       '(or a power-off) returns them to stock.' % (a.channel, R_BAND[a.channel]))
    result['g2'].update(ready=True, reason='ok')
    return finish(0)


if __name__ == '__main__':
    sys.exit(main())
