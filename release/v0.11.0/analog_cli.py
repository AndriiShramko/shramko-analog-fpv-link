#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""analog_cli.py - Shramko Analog FPV Link v0.11.0-alpha: analog in DJI Goggles 3's own menu (firmware 01.00.1600),
plus DJI Goggles N3 (firmware 01.00.0900) and DJI Goggles 2 in models/n3 and models/g2 (Permanent first, Temporary too).

The model is read from the goggles (getprop ro.product.device), never from USB names: e3t_zv902 runs the Goggles 3
menu package below; e3t_zv300 and e3t_zv900 hand the same command and options to models/<n3|g2>/analog_cli_<n3|g2>.py
(every verb; a verb a model cannot do yet is refused there before any change).

Needs Python 3.9 or newer (standard library only) and adb. Every check is here: analog_menu.sh and analog_menu.ps1 only find
Python and hand the command over.
It is also the entry that Shramko Goggles Link runs (docs/goggles-link-contract.md, protocol menu-cli/1).

    python analog_cli.py status [--json]                  read-only: what of ours is on the goggles
    python analog_cli.py try --accept-risk [--json]       Temporary: Analog in Select Aircraft until power-off
    python analog_cli.py end --accept-risk [--json]       end the Temporary now
    python analog_cli.py install --accept-risk [--json]   Permanent: Analog in Select Aircraft after every power-on
    python analog_cli.py remove --accept-risk [--json]    back to stock, checked against the backup taken at install
    python analog_cli.py boot-off --accept-risk [--json]  keep it installed, do not start it at power-on (boot-on: again)
    python analog_cli.py pause --accept-risk [--json]     Permanent: DJI's screen and O4 now; the start at power-on stays
    python analog_cli.py resume --accept-risk [--json]    start the paused Permanent again from this PC
    python analog_cli.py usb-on --accept-risk [--json]    tinkerglass' own USB mode from the next power-on: any program on
                                                          the PC can then run commands on the goggles as root (usb-off)

Options: --adb PATH (else ANALOG_ADB, else SHRAMKO_ADB, else adb on PATH), --ggl-setup PATH (a Shramko Goggles Link installer to turn on service mode, run
only when its SHA-256 is one listed below; without it the newest listed one in Downloads), --out DIR (run folder, also from
ANALOG_OUT), --lock
DIR, --serial SERIAL,
--expect-device SERIAL and --expect-incremental N (refuse before any change when the one adb device is another one),
--goggles NAME (with two goggles connected: the name of the ones to use as USB shows it, for example
Goggles3-XXXXXXXXXXXXXX; also from SHRAMKO_GOGGLES), --label TEXT (a run label echoed in the result and the run folder's name), --no-service-mode (when adb sees no
device, stop with needs_service_mode and start nothing: for a program that turns service mode on itself).
With --json the last line of standard output is one JSON object (contract menu-cli/1); the log goes to standard error.
Exit codes: 0 done, 1 failed (code failed or needs_power_cycle), 2 the risk was not accepted, 3 refused (nothing was
changed), 64 wrong arguments.
"""
import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import redirect_stdout
from pathlib import Path

VERSION = 'v0.11.0-alpha'
FEATURES = ('ours', 'session', 'pause', 'resume')     # what a reader of the result may rely on
PROTOCOL = 'menu-cli/1'
# other goggles models: ro.product.device part -> (folder under models/, plain name, product)
MODELS = {'zv300': ('n3', 'DJI Goggles N3', 'e3t_zv300'), 'zv900': ('g2', 'DJI Goggles 2', 'e3t_zv900')}
MODEL_TIMEOUT = 900     # seconds: a Temporary start on N3 or Goggles 2 reloads the radio
HERE = Path(__file__).resolve().parent
MENU_DIR = HERE / 'menu' / 'orchestrator'


def bundle_pin():
    """The NAME = 'value' lines of menu/orchestrator/bundle_pin.py. Read as text: no other code of the package runs
    before its sums are checked, and a missing file is reported by that check."""
    try:
        text = (MENU_DIR / 'bundle_pin.py').read_text(encoding='utf-8')
    except (OSError, ValueError):
        return {}
    return dict(re.findall(r"^([A-Z][A-Z0-9_]*) = '([^'\\\n]*)'$", text, re.M))


PIN = bundle_pin()
PINNED_BUNDLE = PIN.get('VERSION')      # the tinkerglass this package installs: any other version is not ours
BUNDLE_DIR = HERE / 'menu' / 'goggles-mods' / 'dist-tinkerglass'
REPORT_URL = 'https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/57'
# Where a person connects an AI agent of their own. What stands there can change without a new version of this package. The same
# address is in tools.json (analog_menu.ps1) and in the modules for the N3 and Goggles 2.
AGENT_URL = 'https://github.com/AndriiShramko/shramko-analog-fpv-link#with-your-ai-agent'
# The last words of an answer about a fault, unless it asks for one clear thing (asks_one_thing). Last on purpose: the window of Goggles Link shows 600 characters, and
# what to do with the goggles has to be among them.
HELP = 'Your own AI agent can find out why: %s (or report it: %s)' % (AGENT_URL, REPORT_URL)
GGL_PAGE = 'https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/'
# The Shramko Goggles Link installers this program may start for service mode, newest first: SHA-256 -> version. Each number
# is the same in that project's release data and in the file itself. The options in bring_up_adb do the same in every one of
# them: one command turns adb on until power-off, the rest only reads. Nothing on the goggles is installed, stopped or
# removed. A new version is added here after the same reading, never by its name. This is the only list.
# Beside this analog the window of Goggles Link starts from GGL_NEEDED on: older ones cannot read this tinkerglass' status.
GGL_NEEDED = '1.10.4'
GGL_SETUPS = {
    # 1.10.4 goes here, above 1.10.3. It is not released yet (2 January 2027): its SHA-256 comes from the released file only.
    'bb97e67ae722bff4f3df2d2c4c5958578e4775bf4ef0dab10d94138eed2fc92c': '1.10.3',
    '5b9e3628502f29227c64ccdc28bfc7d1666f70db8602c9174049edce3612ade1': '1.10.2',
    '52712c59267043f2f8ccc63543ea799ab691f765bc2066e3b95d0494a18c073c': '1.10.1',
    'ea7c436b0c852f622365a63a60b1f16eeeaf6b942f15e1444135dc340b373da0': '1.10.0',
    'ee2c622e56492d1e68c2898a8e5ebc6bd411e69fb3565457e15cc573340df5e7': '1.9.1',
    '5e2dd28d51b30647dec5ba287c8c4d0b50de8b5148e68e8f04e9bdd98d4133c1': '1.9.0',
    '2dbec323b0c7b37a2436dd0e5d0b91159872fd0efc302c90f5dd2f470c116238': '1.8.7',
    'ef794bf61fff4725e7de568a63c835e4fb41e953f8a765d87a76cebe260bbc60': '1.8.6',
    '89596b0535470b809d88601f584075ae2e515dfb7337ebaa7690cd5d08c60bc5': '1.8.5',
    '38627e78379853060f509dc2262619b6d410c840bf40a9ef1c1eb7001988d099': '1.8.4',
    '01e42301e679fb751087eb97dfa8a58a720c8353fc887ababb7a023219018f49': '1.8.3',
    'e16d874635e36681c577500587fa8d4e0d8535f7595cda77edda00b808fc2768': '1.8.2',
    'cf4261a1590e5c8e2fa0a5ccb6bf5b8865af00c0862c1d314653782753950ef5': '1.8.1',
    '968b4a97bd35c811d7a3eb9183c75f97c4ecd56984f590d4e4eb79471bbe5c70': '1.8.0',
    'f9c49a1ba7acc3f67b5c3cfd84b44f47a7cbbf0d3b7bc20f5c14f92e642254b7': '1.7.3',
    'c0d45a90bf71aaf100d5ba5dfe1bfcc34c0a0c7d1be48bea9d39235db7fa3359': '1.7.2',
    '58d34a287ac344514a3cc32bf95c001a2b45442652b233075d7663726a866bdf': '1.7.1',
    'e8395676cd386c727aff69f3b5ea3103268f485db393d58b432500df0dabad2f': '1.7.0',
    '628d84fab3d82a7c6810d8bead8bd10c0e16954f705e8230e22a59d52f8dd50b': '1.6.9',
    'e626dfc34b201c2f2a1e6c541932721c6ea1f68e726e9b1f2b7e46d4ea1c7908': '1.6.8',
    'e119ffd98f3e390a42ee9ca41394797732043e6ac9144e1855ece0ce5396c282': '1.6.7',
    'def2c05aae8268c81945357067b5f7dfd152e72080079b6617139e07a189a385': '1.6.6',
}
# Goggles Link's exit codes after which waiting for adb is no use (4: from 1.7.1 on; older ones closed DJI Assistant 2)
GGL_STOPPED = {
    3: 'Shramko Goggles Link is already open: close it and run this command again',
    4: 'DJI Assistant 2 is open: close it (never during a firmware update) and run this command again',
}
# what each command does in analog_menu.py, and the plain-words result when it is done
VERBS = {
    'status': ('status', None),
    'try': ('try', 'Analog is in the goggles\' Select Aircraft list until you switch the goggles off.'),
    'end': ('uninstall', "The Temporary mode is ended and removed; DJI's screen and radio run again."),
    'install': ('install', "Analog is installed: it is in Select Aircraft after every power-on. tinkerglass' own USB "
                           'mode is off.'),
    'remove': ('uninstall', 'Removed: the goggles are back to stock, checked against the backup.'),
    'boot-off': ('boot-off', 'It stays installed but does not start at power-on.'),
    'boot-on': ('boot-on', 'It starts at power-on again.'),
    'usb-off': ('usb-off', "From the next power-on tinkerglass' own USB mode stays off: Shramko Goggles Link works with "
                           'these goggles, and Analog stays in Select Aircraft.'),
    'usb-on': ('usb-on', "From the next power-on tinkerglass' own USB mode is on: any program on this PC can then write "
                         'or delete files on the goggles and run any command there as root, without pairing. '
                         "tinkerglass' web app and Screen Cast over USB use it; Shramko Goggles Link stops on goggles "
                         'in it. usb-off turns it off again.'),
    'pause': ('pause', "Paused: the goggles show DJI's own screen and O4 works. The Analog choice and the start at "
                       'power-on stay; resume (or the next power-on) starts analog again.'),
    'resume': ('resume', 'Analog runs again: Analog is in Select Aircraft.'),
}
MENU_FIELDS = ('ours', 'ours_reason', 'session', 'was_running', 'mode_kept')     # copied from analog_menu.py's answers
OURS_REASONS = ('other_tinkerglass', 'other_mods', 'older_ours', 'no_backup')
MENU_CODES = ('refused', 'not_ours', 'o4_armed')    # the refusal words analog_menu.py may pass on (exit code 3)


def menu_fields(j):
    """The fields of analog_menu.py's line before its sentence, each kept only with a value of its own type."""
    out = {}
    for k in ('ours', 'was_running', 'mode_kept'):
        if j.get(k) is None or isinstance(j.get(k), bool):
            out[k] = j.get(k)
    if j.get('ours_reason') is None or j.get('ours_reason') in OURS_REASONS:
        out['ours_reason'] = j.get('ours_reason')
    sess = j.get('session')
    if sess is None or (isinstance(sess, dict) and set(sess) == {'running', 'healthy', 'mode'}
                        and isinstance(sess['running'], bool) and isinstance(sess['healthy'], bool)
                        and sess['mode'] in (None, 'boot', 'start')):
        out['session'] = sess
    if j.get('code') in MENU_CODES:
        out['code'] = j['code']
    return {k: v for k, v in out.items() if k in j}
SERIAL_RE = re.compile(r'[A-Za-z0-9._:][A-Za-z0-9._:-]{0,63}')      # an adb serial we pass on; never one that starts with '-'
INCREMENTAL_RE = re.compile(r'[0-9]{1,12}')
BUS_NAME_RE = re.compile(r'[A-Za-z0-9._][A-Za-z0-9._ -]{0,63}')       # a name on USB, as Goggles Link prints it
WRITES_VENDOR = ('install', 'remove', 'try', 'end')     # they write to the goggles' system memory (KEEP_ON in analog_menu.py)
STAY_ON = 'Do not switch the goggles off or unplug them while the program says KEEP THE GOGGLES ON.'
BATTERY = 'A nearly empty battery can switch the goggles off in the middle of a write, so charge them first.'
# what an answer begins with (wait_first): /vendor is open, or nobody knows that the writing is over
STILL_OPEN = ('Do not switch the goggles off now: their system memory is still open for writing. Leave them on and connected for a '
              'minute, then switch them off and on.')
WAIT_FIRST = 'Do not switch the goggles off now: leave them on and connected for a minute first.'
# after an `end` that did not go through: the first only when the writing is surely over
OFF_ENDS = 'Switching the goggles off always ends the Temporary mode.'
OFF_AFTER = 'After that minute, switching the goggles off ends the Temporary mode.'
UNREAD = 'not read'       # Run.vendor before anybody has looked
RISK_NOTICE = """RISK NOTICE. This changes your DJI goggles. It is not DJI software and DJI does not support it. Read README.md first.
The points below are about DJI Goggles 3 with firmware 01.00.1600. DJI Goggles N3 and Goggles 2: models/n3/README.md and
models/g2/README.md.
- As long as the program says KEEP THE GOGGLES ON, do not switch them off and do not unplug them: DJI's own start files are
  in the memory that is written then, and goggles whose start files are damaged may never start again. A nearly empty
  battery can switch the goggles off in the middle of a write, so charge them first.
- try: tinkerglass is loaded into the goggles' memory; /data/tinkerglass keeps its settings until you run end or
  remove. Switching the goggles off ends it.
- install: tinkerglass is written to /vendor/tinkerglass and two start files in /cache/upgrade_test start it at every
  power-on. A backup of those files is taken first, and remove checks the goggles against it.
- SELinux is set to permissive until the goggles are switched off (the same step Shramko Goggles Link uses); with
  install, tinkerglass sets it again at every power-on it starts at, until you run boot-off or remove.
- install runs only on goggles with nothing of tinkerglass on them. No firmware is refused for end, remove and boot-off, but
  when analog does not run, for example after a DJI update, they can stop without a change (README.md, "One limit of").
- pause stops the Permanent mode's session (DJI's screen and O4 come back; the start at power-on stays); resume
  starts it again from this PC, and that session ends when adb restarts or the goggles' USB layout changes.
- usb-on: from the next power-on any program on this PC can write or delete files on the goggles and run any command
  there as root, without pairing, until usb-off. install and boot-on leave that mode off.
- Never use any of this while DJI Assistant 2 is open or a firmware update is running.
If you accept this, run the same command again with --accept-risk at the end (-AcceptRisk with analog_menu.ps1)."""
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
        self.writing = False        # tgd was started on /vendor, and nobody has said OVER since
        self.vendor = UNREAD        # vendor_is_open of the last status after which nothing was started
        self.to = None              # adb's words for the one device, once it is known to be a Goggles 3
        self.notes = []             # sentences for the end of the answer
        self.fields = {}            # analog_menu.py's fields of its last failure or refusal (code, was_running...)
        self.stream = sys.stderr if as_json else sys.stdout     # taken now: run_menu redirects stdout later

    def say(self, text):
        line = '%s %s' % (time.strftime('%H:%M:%S'), text)
        self.lines.append(line)
        print(line, file=self.stream, flush=True)
        if self.dir:
            try:
                with open(self.dir / 'timeline.txt', 'a', encoding='utf-8') as f:
                    f.write(line + '\n')
            except OSError:         # a full disk or a held file: no reason to leave the goggles half way
                pass


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


CODE_SUFFIXES = {'.py', '.pyc', '.pyo', '.pyd', '.pth', '.dll', '.so', '.exe', '.ps1', '.cmd', '.bat'}


def unlisted_code(folder):
    """Files Python or Windows could run that SHA256SUMS.txt does not list (a module dropped next to ours would be
    imported). runs/ holds only our own logs; __pycache__ is never read (see run_menu)."""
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


def adb_rows(adb):
    """[(serial, transport id or None, description)] of the devices adb can talk to."""
    rc, out = adb_cmd(adb, 'devices', '-l')
    rows = []
    for ln in out.splitlines()[1:] if rc == 0 else []:
        m = re.match(r'(\S+)\s+device(?:\s+(.*))?$', ln.strip())
        if m:
            t = re.search(r'\btransport_id:(\d+)', m.group(2) or '')
            rows.append((m.group(1), t.group(1) if t else None, m.group(2) or ''))
    return rows


def target_args(row):
    return ['-t', row[1]] if row[1] else ['-s', row[0]]


def choose_goggles(run, adb, devs, want):
    """The one adb device to work on, as (serial, transport id or None). `want`: the name the goggles give themselves
    on USB (--goggles or SHRAMKO_GOGGLES), because adb cannot tell two goggles apart: a Goggles 3 and an Integra
    report the same serial number. adb does not say that name either, so the two lists are matched by model, and only
    a match without any doubt is taken; the caller then checks the model and the firmware build on that very device."""
    if not want:
        if len(devs) != 1:
            raise Refused('more than one adb device: leave only the DJI goggles connected, or name them with '
                          '--goggles <their name on USB>')
        return devs[0], None
    use_menu_modules()
    import device_profiles  # noqa: E402 - from menu/orchestrator, after the sums were checked
    import usb_names  # noqa: E402
    try:
        bus = usb_names.goggles_on_bus()
    except (LookupError, OSError) as e:
        if len(devs) != 1:
            raise Refused('more than one adb device, and the USB names cannot be read here (%s): leave only the '
                          'goggles you want connected' % e)
        run.say('the name %s cannot be checked on this system (%s); the one adb device is used' % (want, e))
        return devs[0], None
    names = ', '.join(sorted(d['name'] or 'without a name' for d in bus)) or 'none'
    named = [d for d in bus if usb_names.matches(d['name'], want)]
    if len(named) != 1:
        raise Refused('%s DJI device on USB is called %s (there: %s); nothing was changed'
                      % ('more than one' if named else 'no', want, names), code='wrong_device')
    dev = named[0]
    if not dev['adb']:
        raise Refused('%s is on USB, but not in service mode (no adb); nothing was changed' % dev['name'],
                      code='needs_service_mode')
    rows = adb_rows(adb)
    if sorted(r[0] for r in rows) != sorted(devs):
        raise Refused('the adb devices changed while they were read: try again; nothing was changed')
    if len(rows) > 1 and any(r[1] is None for r in rows) and len({r[0] for r in rows}) < len(rows):
        raise Refused('two adb devices have the same serial number and this adb cannot address them one by one: '
                      'leave only %s connected; nothing was changed' % dev['name'])
    code = device_profiles.classify_usb(dev['name'], {})[0]
    models = []
    for r in rows:
        rc, model = adb_cmd(adb, *target_args(r), 'shell', 'ulimit -c 0; getprop ro.product.device')
        models.append(model.strip() if rc == 0 else '')
    if dev['path'] and [r for r in rows if re.search(r'\busb:%s(?!\S)' % re.escape(dev['path']), r[2])]:
        fits = [r for r in rows if re.search(r'\busb:%s(?!\S)' % re.escape(dev['path']), r[2])]     # Linux: the same path
    else:
        fits = [r for r, m in zip(rows, models) if code and code in m]
        rivals = [d for d in bus if d['adb'] and device_profiles.classify_usb(d['name'], {})[0] in (code, None)]
        if '' in models or rivals != [dev]:
            fits = []       # a device that says nothing, or a second one of this model: no guess
    if len(fits) != 1 or (code and code not in models[rows.index(fits[0])]):
        raise Refused('this computer cannot tell for sure which adb device is %s (on USB: %s; adb: %s): leave only those '
                      'goggles connected; nothing was changed' % (dev['name'], names, ', '.join(m or '?' for m in models)),
                      code='wrong_device')
    run.say('%s is the adb device %s (%s)' % (dev['name'], ' '.join(target_args(fits[0])), models[rows.index(fits[0])]))
    return fits[0][0], fits[0][1] if len(rows) > 1 else None


def open_held(path):
    """(file, full path) of an installer. On Windows every other program can only read the file while it is open here: it
    cannot be overwritten, renamed or deleted, nor can a folder it is in be renamed. The full path is asked from the open file
    itself, so it has no folder link in it, and a link that is turned later changes nothing. OSError when that cannot be
    had, for example while the file is still being written."""
    if os.name != 'nt':         # these are Windows programs: nothing holds them here, and they do not run here either
        return open(path, 'rb'), os.path.realpath(path)
    import ctypes
    import msvcrt
    from ctypes import wintypes
    k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                wintypes.DWORD, wintypes.HANDLE)
    k32.GetFinalPathNameByHandleW.argtypes = (wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD)
    h = k32.CreateFileW(os.path.abspath(path), 0x80000000, 1, None, 3, 0, None)    # read; others read only; must exist
    if h in (None, wintypes.HANDLE(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    f = os.fdopen(msvcrt.open_osfhandle(h, os.O_RDONLY), 'rb')      # closing f closes h
    try:
        buf = ctypes.create_unicode_buffer(32768)
        if not 0 < k32.GetFinalPathNameByHandleW(h, buf, len(buf), 0) < len(buf):
            raise ctypes.WinError(ctypes.get_last_error())
        full = buf.value
        full = '\\\\' + full[8:] if full.startswith('\\\\?\\UNC\\') else full[4:] if full.startswith('\\\\?\\') else full
        if not os.path.samestat(os.stat(full), os.fstat(f.fileno())):
            raise OSError('%s is another file' % full)
    except BaseException:
        f.close()
        raise
    return f, full


class Installer:
    """A Shramko Goggles Link installer that is held (open_held) from the reading of its SHA-256 until it has ended."""

    def __init__(self, path):
        self.file, self.path = open_held(path)
        try:
            h = hashlib.sha256()
            for chunk in iter(lambda: self.file.read(1 << 20), b''):
                h.update(chunk)
        except BaseException:
            self.file.close()
            raise
        self.version = GGL_SETUPS.get(h.hexdigest())

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.file.close()

    def run(self, out):
        """Start it by its full path and wait for its end: its exit code. No keyboard for it: what it prints goes into the
        log, so a question would wait for a key nobody knows of."""
        return subprocess.run([self.path, '--cli', '--scan-report', '--no-update-check'], executable=self.path,
                              stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, timeout=600).returncode


def pick_ggl_setup(explicit):
    """(Installer, []) with the newest version in GGL_SETUPS: the file of --ggl-setup when it is a listed one, else from
    Downloads. It comes back held: use it with `with`. (None, names) when there is none; `names`: the installers seen there
    that are not listed. The SHA-256 alone decides, so a file that was changed, or that only has a listed one's name, is
    never started."""
    newest_first = list(GGL_SETUPS.values())
    dl = Path(os.environ.get('USERPROFILE') or Path.home()) / 'Downloads'
    unlisted = []
    for files in ([Path(explicit)] if explicit else [],
                  sorted(dl.glob('ShramkoGogglesLink-Setup*.exe')) if dl.is_dir() else []):
        best = None
        for f in files:
            try:
                if not f.is_file():
                    continue
                one = Installer(f)
            except OSError:         # still being downloaded, or held by another program
                unlisted.append(f.name)
                continue
            if one.version is None:
                unlisted.append(f.name)
            elif best is None or newest_first.index(one.version) < newest_first.index(best.version):
                one, best = best, one
            if one:
                one.file.close()
        if best:
            return best, []
    return None, unlisted


def bring_up_adb(run, adb, ggl_setup, service_mode=True):
    devs = adb_devices(adb)
    if devs is None:
        raise Refused('adb does not run (%s): install Android platform-tools or pass --adb' % adb)
    if devs:
        return devs
    if not service_mode:
        raise Refused('adb does not see the goggles: turn on service mode first; nothing was started',
                      code='needs_service_mode')
    setup, unlisted = pick_ggl_setup(ggl_setup)
    if setup is None:
        raise Refused('%sadb does not see the goggles: first switch them on and connect the USB cable. When they are on and '
                      'connected, they are not in service mode: save Shramko Goggles Link %s from %s in your Downloads '
                      'folder and run this command again, or use its Analog page' % (
                          '%s is not a version this package knows, so it was not started; ' % ', '.join(unlisted[:3])
                          if unlisted else '', GGL_NEEDED, GGL_PAGE), code='needs_service_mode')
    log = (run.dir / 'goggles_link.txt') if run.dir else None
    try:
        with setup, open(log or os.devnull, 'w', encoding='utf-8') as f:
            run.say('Shramko Goggles Link %s: turning on service mode until the goggles are switched off (up to 10 min; '
                    'follow its window if it asks)' % setup.version)
            rc = setup.run(f)
    except (OSError, subprocess.SubprocessError) as e:
        raise Refused('Shramko Goggles Link could not turn on service mode (%s)' % e, code='needs_service_mode')
    t0 = time.time()
    while time.time() - t0 < 180:
        devs = adb_devices(adb) or []
        if devs:
            return devs
        if rc in GGL_STOPPED:
            raise Refused(GGL_STOPPED[rc], code='needs_service_mode')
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


def process_started(pid):
    """When the living process with this number was started (epoch seconds); None when that cannot be read."""
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL('kernel32', use_last_error=True)
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k32.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
        k32.CloseHandle.argtypes = (wintypes.HANDLE,)
        h = k32.OpenProcess(0x1000, False, pid)         # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return None
        try:
            t = [wintypes.FILETIME() for _ in range(4)]
            if not k32.GetProcessTimes(h, *(ctypes.byref(x) for x in t)):
                return None
            return ((t[0].dwHighDateTime << 32) + t[0].dwLowDateTime) / 1e7 - 11644473600
        finally:
            k32.CloseHandle(h)
    try:
        out = subprocess.run(['ps', '-o', 'lstart=', '-p', str(pid)], capture_output=True, encoding='ascii', errors='replace',
                             timeout=10, env=dict(os.environ, LC_ALL='C')).stdout.strip()
        return time.mktime(time.strptime(' '.join(out.split()), '%a %b %d %H:%M:%S %Y'))
    except (OSError, subprocess.SubprocessError, ValueError, OverflowError):
        return None


def computer_started():
    """When this computer was started (epoch seconds), None when not known (not Windows)."""
    if os.name != 'nt':
        return None
    import ctypes
    ticks = ctypes.WinDLL('kernel32').GetTickCount64
    ticks.restype = ctypes.c_ulonglong
    return time.time() - ticks() / 1000.0


# The line in <lock>/owner: "analog v0.11.0-alpha install, pid 4711, 2026-12-28 10:00:00" (every version since v0.5,
# models/n3, models/g2 and Shramko Goggles Link write this form).
OWNER_LINE = re.compile(r'\s*analog\S* .{1,80}?pid (\d{1,10}), (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)')
OWNER_GRACE_S = 3.0     # a program writes its line right after it made the folder: no line for this long is nobody's
OWNER_SLACK_S = 2.0     # the line has whole seconds


def lock_owner(lock):
    """(line, identity) of the lock that is there: the text of its owner file, '' when there is none or it cannot be
    read, and what makes this very folder recognisable after a rename. (None, None): there is no lock."""
    try:
        st = os.stat(lock)
    except OSError:
        return None, None
    try:            # versions up to v0.4 made a file of this name, not a folder
        line = (lock if lock.is_file() else lock / 'owner').read_text(encoding='utf-8', errors='replace')
    except OSError:
        line = ''
    return line.strip()[:200], (st.st_dev, st.st_ino)


def owner_works(line):
    """B-124: a lock is busy only while the process its line names lives and is that same process: started no later
    than the time in the line. Nobody's: no line, one without a process and a time, a process that ended (crash, power
    cut, window closed), or a number the system gave to another program since."""
    m = OWNER_LINE.match(line or '')
    if not m:
        return False
    pid = int(m.group(1))
    try:
        wrote = time.mktime(time.strptime(m.group(2), '%Y-%m-%d %H:%M:%S'))
    except (ValueError, OverflowError):
        return False
    if pid <= 0 or pid > 0xFFFFFFFF or not pid_alive(pid):
        return False
    started = process_started(pid)
    if started is None:     # a living process that hides its start: another one only if the computer restarted since
        booted = computer_started()
        return booted is None or wrote >= booted - OWNER_SLACK_S
    return started <= wrote + OWNER_SLACK_S


def clear_lock(lock, identity):
    """Take away a lock that is nobody's. Moved aside first, so of two programs that see the same leftover only one
    clears it, and a lock another program made in the meantime is put back untouched."""
    aside = lock.with_name('%s.left-%d-%d' % (lock.name, os.getpid(), time.monotonic_ns()))
    try:
        os.rename(lock, aside)
    except OSError:
        return
    if lock_owner(aside)[1] != identity:
        try:
            os.rename(aside, lock)
        except OSError:
            pass
        return
    try:
        if aside.is_file():
            aside.unlink()
        else:
            free_lock(aside)
    except OSError:
        pass


def take_lock(lock, verb):
    """Make the lock folder with our line in it, or Refused('busy') while another session works (owner_works)."""
    t0 = time.monotonic()
    while True:
        try:
            lock.mkdir(parents=False)
            break
        except FileExistsError:
            line, identity = lock_owner(lock)
            if owner_works(line):
                raise Refused('another session holds %s (%s): wait until it has ended' % (lock, line[:90]), code='busy')
            waited = time.monotonic() - t0
            if line == '' and waited < OWNER_GRACE_S:       # perhaps made this moment: its line may still come
                time.sleep(0.2)
                continue
            if identity is not None:
                clear_lock(lock, identity)
            if waited > 3 * OWNER_GRACE_S:
                raise Refused('the lock %s of a session that ended cannot be removed (%s): delete that folder'
                              % (lock, line[:90] or 'no owner'), code='busy')
            time.sleep(0.05)
    try:
        (lock / 'owner').write_text('analog %s %s, pid %d, %s\n' % (VERSION, verb, os.getpid(),
                                                                    time.strftime('%Y-%m-%d %H:%M:%S')), encoding='utf-8')
    except OSError as e:        # never leave a folder without a line behind
        free_lock(lock)
        raise Refused('the lock %s could not be written (%s); nothing was changed' % (lock, e.strerror or e))


def free_lock(lock):
    try:
        (lock / 'owner').unlink()
    except OSError:
        pass
    try:
        lock.rmdir()
    except OSError:
        pass


def power_fields(st, usb_config):
    """From a status result and the goggles' sys.usb.config: tinkerglass' USB mode now and at the next power-on, whether
    the goggles are stock right now, and whether a power-off and on is still needed to reach what they will settle to
    (a Temporary that runs, a removed version still in memory, a USB layout that changes at the next power-on, and all that
    warnings_of says)."""
    import analog_menu  # noqa: E402 - loaded by run_menu before this is called
    st = st if isinstance(st, dict) else {}
    tgd = st.get('tgd') if isinstance(st.get('tgd'), dict) else None
    state = st.get('state')
    usb = analog_menu.usb_summary(tgd)
    now = ('tinkerglass' in usb_config) if usb_config is not None else usb['now']
    session = bool(((tgd or {}).get('session') or {}).get('running'))
    warned = bool(vendor_is_open(st) or warnings_of(st))        # the text asks for a power-off and on, so the fields do too
    stock_now = state == 'not_installed' and not now and not session and not warned
    needs = (state in ('leftovers', 'temporary_until_power_off') or bool(now) != bool(usb['at_power_on'])
             or (session and state != 'on_at_power_on') or warned)
    return {'now': now, 'at_power_on': usb['at_power_on']}, stock_now, bool(needs)


def then(text, more):
    """One text of sentences: `text`, which may lack its full stop, and the ones in `more`."""
    return ' '.join([text if text.endswith(('.', '!', '?')) or not more else text + '.'] + list(more))


CLEARS = {'try': 'end', 'install': 'remove'}        # what clears a command that ended half way; for the others: the same again
LEFT = 'An earlier analog left files on the goggles: run end, it clears them.'


def next_step(verb, state=None, why=''):
    """The one place that says what to do after a command that broke off, [] when `why`, its own words, does. `state`: what
    the goggles answered to a status after it, None when they gave no answer."""
    if verb == 'install' and 'run boot-o' in why:       # all but its start at power-on is done, and `why` says how to get that
        return []
    if state is None:
        return ['Connect the goggles again, run status%s.' % ('' if verb == 'status' else ', then ' + CLEARS.get(verb, verb))]
    if state == 'leftovers':
        return [LEFT]
    if state == 'not_installed' and verb in CLEARS and why.startswith(('push ', 'pull ')):
        return ['Nothing of analog is on the goggles: run %s again.' % verb]
    return []


def asks_one_thing(verb, text, step, why):
    """True when the answer to a failure asks for one clear thing: then it does not send the person to an agent as well. `step`:
    what next_step gave, `why`: the words of analog_menu.py, `text`: all of it. The longer ways back (wait a minute, switch
    off and on, then End) do not count: they clear up after a fault, and say nothing about why it came."""
    if step and (step != [LEFT] or why.startswith(('push ', 'pull '))):     # LEFT alone is no answer to another fault
        return True
    if verb == 'install' and 'run boot-o' in why or 'Remove it first' in why or 'Remove clears' in why:
        return True
    return 'off and on' in text and not any(w in text for w in ('for a minute', 'press Check', 'run boot-off, '))


def vendor_is_open(st):
    """From a status result: True while /vendor can be written to, False when it cannot, None when nobody knows."""
    st = st if isinstance(st, dict) else {}
    return True if (st.get('tgd') or {}).get('vendor_ro') is False else st.get('vendor_open')


def wait_first(text, vendor, writing, ends=False):
    """The text of an answer about Goggles 3. Every one goes through here (`finish` in main), so no sentence can send a person to
    the power button before the writing is known to be over: unless /vendor is read-only (`vendor` False) and the log said OVER
    after the last write (`writing` False), the word to wait comes before all others. `ends`: an `end` that did not go through."""
    over = vendor is False and not writing
    if ends and vendor is not True:
        text = then(text, [OFF_ENDS if over else OFF_AFTER])
    return text if over else '%s %s' % (STILL_OPEN if vendor is True else WAIT_FIRST, text[:1].upper() + text[1:])


def warnings_of(st):
    """What a person has to know of a status result, whatever the command was: sentences, [] when there is nothing. Each of them
    asks for a power-off and on. An open /vendor is not among them: wait_first says that."""
    st = st if isinstance(st, dict) else {}
    out = []
    if st.get('dji_down'):
        import analog_menu  # noqa: E402 - loaded by run_menu before this is called
        down = analog_menu.down_text([str(k) for k in st['dji_down']])
        out.append('%s after analog: switch the goggles off and on.' % (down[:1].upper() + down[1:]))
    if st.get('power_off_due'):
        out.append("Analog ended without giving everything back to DJI: switch the goggles off and on, and do not play a video "
                   "from DJI's Album before that.")
    return out


def use_menu_modules():
    """menu/orchestrator on the import path. The sums cover the .py files, not a .pyc Python would prefer when its recorded
    size and time match: write none into the package and look for them only in a folder that no longer exists."""
    sys.dont_write_bytecode = True
    nopyc = tempfile.mkdtemp(prefix='shramko-analog-')
    sys.pycache_prefix = nopyc
    os.rmdir(nopyc)
    sys.path.insert(0, str(MENU_DIR))


def run_menu(run, argv):
    """analog_menu.main in this process; returns (rc, its result dict or None, the error line or '')."""
    use_menu_modules()
    import analog_menu  # noqa: E402 - from menu/orchestrator, after the sums were checked
    said = []

    def out(line):
        said.append(str(line))
        if str(line) in (analog_menu.KEEP_ON, analog_menu.KEEP_OVER, analog_menu.KEEP_UNSURE):
            run.writing = str(line) != analog_menu.KEEP_OVER
        run.say(str(line))
    buf = io.StringIO()
    with redirect_stdout(buf):          # prints of the helpers it calls go to the log, never into the JSON line
        try:
            rc = analog_menu.main(argv, out=out, err=said.append)       # said in the answer, not before it
        except SystemExit as e:         # its argparse: still one JSON line from us, never exit 2 (needs_risk)
            out('analog_menu.py refused its arguments (%s)' % e.code)
            rc = 1
    for ln in buf.getvalue().splitlines():
        run.say(ln)
    res = None
    if rc == 0 and said:
        try:
            res = json.loads(said[-1])
        except ValueError:
            res = None
    err = '' if rc == 0 else (said[-1] if said else 'analog_menu.py ended with exit code %s' % rc)
    if err and argv[0] == 'status':
        run.say(err)
    run.fields = {}
    if rc in (1, 3, 5) and len(said) >= 2:      # analog_menu.main prints its fields as the line before the sentence
        try:
            j = json.loads(said[-2])
        except ValueError:
            j = None
        if isinstance(j, dict) and isinstance(j.get('menu_fields'), dict):
            run.fields = menu_fields(j['menu_fields'])
    return rc, res, err


def kill_tree(p):
    """Stop a timed-out module and everything it started (bash, adb), then reap it."""
    try:
        if os.name == 'nt':
            subprocess.run(['taskkill', '/T', '/F', '/PID', str(p.pid)], capture_output=True, timeout=60)
        else:
            os.killpg(p.pid, 9)
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        p.kill()
    except OSError:
        pass
    try:
        p.communicate(timeout=30)
    except (subprocess.SubprocessError, OSError, ValueError):
        pass


def run_model(run, a, verb, other, serial, out_dir, result):
    """Hand the command to models/<m>/analog_cli_<m>.py for N3 or Goggles 2 and copy its JSON answer into result.
    This process keeps the lock (ANALOG_LOCK_HELD=1 tells the module not to take it again)."""
    folder, name, product = other
    result['model'] = product
    entry = HERE / 'models' / folder / ('analog_cli_%s.py' % folder)
    if not entry.is_file():
        raise Refused('analog for %s is not in this package; nothing was changed' % name, code='model_not_ready')
    argv = [sys.executable, '-I', str(entry), verb, '--json', '--adb', a.adb, '--serial', serial,
            '--out', str(out_dir / folder)]
    for flag in ('accept_risk', 'no_service_mode'):
        if getattr(a, flag):
            argv.append('--' + flag.replace('_', '-'))
    for key in ('expect_device', 'expect_incremental', 'label', 'channel', 'ggl_setup'):
        if getattr(a, key, None):
            argv += ['--' + key.replace('_', '-'), getattr(a, key)]
    env = dict(os.environ, ANALOG_LOCK_HELD='1', ANALOG_LOCK=str(a.lock))
    run.say('%s: handing %s to models/%s' % (name, verb, folder))
    p = subprocess.Popen(argv, cwd=str(entry.parent), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, encoding='utf-8', errors='replace', start_new_session=(os.name != 'nt'))
    try:
        out, errs = p.communicate(timeout=MODEL_TIMEOUT)
    except subprocess.TimeoutExpired:
        kill_tree(p)      # the module's bash and adb go too, before the caller frees the lock
        result.update(code='failed', text='%s: %s did not answer in %d s; switch the goggles off and on to be sure '
                      'they are back to stock' % (name, verb, MODEL_TIMEOUT), needs_power_cycle=True)
        return 1
    for line in (errs or '').splitlines():
        run.say('[%s] %s' % (folder, line))
    answer = None
    for line in reversed((out or '').strip().splitlines()):
        try:
            answer = json.loads(line)
            break
        except ValueError:
            continue
    if not isinstance(answer, dict):
        result.update(code='failed', text='%s: models/%s gave no answer (exit %d)' % (name, folder, p.returncode))
        return 1
    for k, v in answer.items():
        if k not in ('contract', 'protocol', 'version', 'verb', 'run_dir', 'pinned_bundle', 'features'):
            result[k] = v
    if not result.get('text'):
        result['text'] = answer.get('message') or ''
    result['model'] = product
    result['ok'] = bool(answer.get('ok')) and p.returncode == 0
    if result['ok']:
        result['code'] = answer.get('code') or 'done'
    elif result.get('code') in (None, 'done'):
        result['code'] = 'failed'
    return p.returncode if p.returncode in (0, 1, 2, 3) else 1


def main(argv=None):
    os.environ['NoDefaultCurrentDirectoryInExePath'] = '1'      # Windows: no adb.exe or tasklist.exe of the folder one stands in
    ap = argparse.ArgumentParser(prog='analog_cli.py', description=__doc__.split('\n')[0])
    ap.add_argument('verb', choices=sorted(VERBS))
    ap.add_argument('--accept-risk', action='store_true')
    ap.add_argument('--json', action='store_true')
    # the same names in the same order as find_adb in menu/orchestrator/deploy_goggles3.py
    ap.add_argument('--adb', default=os.environ.get('ANALOG_ADB') or os.environ.get('SHRAMKO_ADB') or 'adb')
    ap.add_argument('--ggl-setup', default=os.environ.get('ANALOG_GGL_SETUP'))
    ap.add_argument('--out', default=os.environ.get('ANALOG_OUT') or None)
    ap.add_argument('--lock', default=os.environ.get('ANALOG_LOCK') or
                    os.path.join(os.environ.get('TMP') or os.environ.get('TEMP') or '/tmp',
                                 'shramko-analog-goggles.lock'))
    ap.add_argument('--serial')
    ap.add_argument('--expect-device')
    ap.add_argument('--expect-incremental')
    ap.add_argument('--goggles', default=os.environ.get('SHRAMKO_GOGGLES', '').strip() or None)
    ap.add_argument('--label', default='')
    ap.add_argument('--no-service-mode', action='store_true')
    ap.add_argument('--channel', default=None)      # N3 and Goggles 2 only: the analog channel to start on (R1..)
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
    if a.goggles is not None and not BUS_NAME_RE.fullmatch(a.goggles):
        print('--goggles: 1 to 64 of A-Z a-z 0-9 . _ - and blanks, not starting with -', file=sys.stderr)
        return 64
    if a.expect_incremental is not None and not INCREMENTAL_RE.fullmatch(a.expect_incremental):
        print('--expect-incremental: 1 to 12 digits', file=sys.stderr)
        return 64
    verb = a.verb
    menu_cmd, done_text = VERBS[verb]
    result = {'contract': 1, 'protocol': PROTOCOL, 'version': VERSION, 'verb': verb, 'ok': False, 'code': 'failed',
              'text': '', 'state': None, 'run_dir': None, 'result': None, 'tinkerglass_usb': None,
              'stock_now': None, 'needs_power_cycle': None, 'firmware': None, 'pinned_bundle': PINNED_BUNDLE,
              'label': a.label or None, 'ours': None, 'ours_reason': None, 'session': None, 'was_running': None,
              'mode_kept': None, 'features': list(FEATURES), 'model': None}

    def take(src):
        for k in MENU_FIELDS:
            if isinstance(src, dict) and k in src:
                result[k] = src[k]

    def vendor_now():
        """vendor_is_open of the last status, or of the goggles themselves when none was read since the last command."""
        if run.vendor != UNREAD:
            return run.vendor
        try:
            use_menu_modules()
            import analog_menu  # noqa: E402 - run.to is set only after the sums were checked
            rc, rows = adb_cmd(a.adb, *run.to, 'shell', 'ulimit -c 0; ' + analog_menu.VENDOR_ROWS)
            return analog_menu.vendor_in(rows) if rc == 0 else None
        except Exception:  # noqa: BLE001 - the answer must still come out
            return None

    def finish(rc, word=None):
        """The one way out for every answer. `word`: how the log names a failure."""
        if run.to:
            vendor = vendor_now()
            result['text'] = wait_first(result['text'], vendor, run.writing, off_ends and not result['ok'])
            if vendor is True:          # as the text says; settle may have read it a moment before
                result.update(stock_now=False, needs_power_cycle=True)
            if result['ok'] and isinstance(result['result'], dict):
                result['result'].setdefault('vendor_open', vendor)
        result['text'] = then(result['text'], run.notes)
        if word:
            run.say('%s: %s' % (word, result['text']))
        if run.dir:
            (run.dir / 'result.json').write_text(json.dumps(result, indent=1, default=str) + '\n', encoding='utf-8')
        if a.json:
            print(json.dumps(result, default=str, ensure_ascii=False), flush=True)
        else:
            print(('DONE: ' if result['ok'] else 'STOPPED: ') + result['text'], flush=True)
        return rc

    run = Run(verb, a.json, None)
    off_ends = verb == 'end'        # until the Permanent mode is seen
    if verb != 'status' and not a.accept_risk:
        result.update(code='needs_risk', text='%s changes the goggles: read README.md, then add --accept-risk%s'
                      % (verb, '. ' + done_text if verb == 'usb-on' else '. %s %s' % (STAY_ON, BATTERY) if verb in WRITES_VENDOR else ''))
        if not a.json:
            print(RISK_NOTICE, flush=True)
        return finish(2)

    out_dir = Path(a.out) if a.out else HERE / 'runs' / ('%s-%s%s' % (time.strftime('%Y%m%d-%H%M%S'), verb,
                                                                       '-' + a.label if a.label else ''))
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        run.dir = out_dir
        result['run_dir'] = str(out_dir)
    except OSError as e:
        result.update(text='cannot create the run folder %s (%s)' % (out_dir, e))
        return finish(1)

    lock = Path(a.lock)
    have_lock = False
    try:
        bad = check_sums(HERE) + ['menu/goggles-mods/dist-tinkerglass/' + n for n in check_sums(BUNDLE_DIR)]
        bad += ['%s (not in the package)' % n for n in unlisted_code(HERE)]
        if bad:
            raise Refused('these files differ from the pinned SHA-256: %s; download the release again'
                          % ', '.join(bad[:5]), code='tampered')
        take_lock(lock, verb)
        have_lock = True
        run.say('Shramko Analog FPV Link %s: %s (run folder %s)' % (VERSION, verb, out_dir))
        dji = verb != 'status' and assistant_open()
        if dji is None:
            run.notes.append(UNCHECKED)
            run.say(UNCHECKED)
        if dji:         # whatever adb sees: never next to a DJI firmware update
            raise Refused('DJI Assistant 2 or its DJIService is running: close DJI Assistant 2 first; never start this '
                          'during a firmware update; nothing was changed')
        devs = bring_up_adb(run, a.adb, a.ggl_setup, service_mode=not a.no_service_mode)
        serial, transport = choose_goggles(run, a.adb, devs, a.goggles)
        to = ['-t', transport] if transport else ['-s', serial]
        if not SERIAL_RE.fullmatch(serial):
            raise Refused('the adb device has a serial number this program does not pass on: %r' % serial[:64],
                          code='not_goggles3')
        if a.serial and serial != a.serial:
            raise Refused('the adb device is %s, not %s' % (serial, a.serial), code='wrong_device')
        if a.expect_device and serial != a.expect_device:
            raise Refused('the adb device is %s, not the expected %s: nothing was changed' % (serial, a.expect_device),
                          code='wrong_device')
        rc, model = adb_cmd(a.adb, *to, 'shell', 'ulimit -c 0; getprop ro.product.device')
        if rc != 0:
            raise Refused('the goggles did not answer (%s): switch them on, connect the USB cable and run %s again; nothing was '
                          'changed' % (' '.join(model.split())[:120] or 'no word from adb', verb))
        other = next((v for k, v in MODELS.items() if k in model), None)
        if other is not None:
            if transport:       # its module asks adb by serial number only
                raise Refused('%s and other goggles are connected: leave only the %s connected; nothing was changed'
                              % (other[1], other[1]))
            return finish(run_model(run, a, verb, other, serial, out_dir, result))
        if 'zv902' not in model:
            raise Refused('the adb device is not a DJI Goggles 3 (e3t_zv902)', code='not_goggles3')
        result['model'], run.to = 'e3t_zv902', to
        rc, inc = adb_cmd(a.adb, *to, 'shell', 'ulimit -c 0; getprop ro.build.version.incremental')
        result['firmware'] = inc.strip() if rc == 0 else None
        if a.expect_incremental and result['firmware'] != a.expect_incremental:
            raise Refused('the goggles have firmware build %s, not the expected %s: nothing was changed'
                          % (result['firmware'], a.expect_incremental), code='wrong_device')

        def settle(st):
            """The power fields from a status result, with the USB layout read from the goggles themselves."""
            rc_u, cfg = adb_cmd(a.adb, *to, 'shell', 'ulimit -c 0; getprop sys.usb.config')
            usb, stock, needs = power_fields(st, cfg.strip() if rc_u == 0 else None)
            result.update(tinkerglass_usb=usb, stock_now=stock, needs_power_cycle=needs)
            run.vendor = vendor_is_open(st)
            if isinstance(st, dict):
                result.update(ours=st.get('ours'), ours_reason=st.get('ours_reason'), session=st.get('session'))
        base = [menu_cmd, '--adb', a.adb, '--serial=' + serial,
                '--zip', str(BUNDLE_DIR / PIN['ZIP'])]
        if transport:       # in base[1:] too: every call of analog_menu.py goes to this one device
            base += ['--transport', transport]
        if verb == 'end':       # end only a Temporary (or what one left); a Permanent install is removed by remove
            rc, st, err = run_menu(run, ['status'] + base[1:])
            if rc != 0:
                raise Refused(then('status failed: %s' % err, next_step(verb)))
            state = (st or {}).get('state')
            if state == 'not_installed':
                result.update(ok=True, code='done', state=state,
                              text=then('Nothing of ours is installed on the goggles.', warnings_of(st)))
                settle(st)
                return finish(0)
            run.vendor = vendor_is_open(st)
            if state == 'unknown':
                raise Refused('the goggles do not say whether the Temporary or the Permanent mode is on them (%s): use remove, '
                              'it takes off either' % (st or {}).get('error'))
            if state not in ('temporary_until_power_off', 'leftovers'):
                off_ends = False
                raise Refused('the goggles have the Permanent mode (state %s): use remove to take it off' % state)
        argv_menu = base + ([] if verb == 'status' else ['--accept-risk'])
        run.say('running: analog_menu.py %s' % menu_cmd)
        run.vendor = UNREAD
        rc, res, err = run_menu(run, argv_menu)
        take(run.fields)
        if rc == 3:         # analog_menu.py refused before any change
            raise Refused(err or 'analog_menu.py refused', code=run.fields.get('code', 'refused'))
        if rc != 0:
            power = rc == 5     # done as far as it goes, but only a power-off and on brings the goggles back
            result.update(code='needs_power_cycle' if power else 'failed', text=err or 'analog_menu.py failed')
            now = None
            if verb != 'status':    # it may have reached the goggles: say where they are now (read-only)
                try:
                    rc2, st2, _ = run_menu(run, ['status'] + base[1:])
                    if rc2 == 0 and isinstance(st2, dict):
                        result['state'] = now = st2.get('state')
                        settle(st2)
                        result['text'] = then(result['text'], [] if power else warnings_of(st2))
                except Exception as e:  # noqa: BLE001 - the failure above is what this run reports
                    run.say('status after the failure failed too: %s' % e)
            step = next_step(verb, now, err)
            result['text'] = then(result['text'], step)
            if not power and not asks_one_thing(verb, result['text'], step, err):
                run.notes.append(HELP)
            if power:
                result.update(needs_power_cycle=True, stock_now=False)
            off_ends = off_ends and not power       # analog is gone then: there is no Temporary mode to end
            return finish(1, 'FAILED')
        state = (res or {}).get('state')
        take(res)
        text = done_text or 'State of the goggles: %s.' % state
        if verb == 'status' and state == 'leftovers':
            text = then(text, [LEFT])
        if verb == 'pause' and (res or {}).get('was_running') is False:
            import analog_menu  # noqa: E402 - loaded by run_menu before this is called
            text = analog_menu.nothing_ran(res.get('stock') or {})
        elif verb == 'resume' and (res or {}).get('was_running') is True:
            text = 'Analog already runs: Analog is in Select Aircraft.'
        elif verb == 'remove' and (res or {}).get('compared_with_backup') is False:
            text = ('Removed: tinkerglass and its start lines are gone; no backup of this version was there to compare '
                    'the start files with.')
        elif verb == 'boot-on':
            text += ' ' + str((res or {}).get('usb_text') or "Run status to see tinkerglass' own USB mode.")
        result.update(ok=True, code='done', state=state, result=res, text=text)
        st = res if isinstance(res, dict) and 'tgd' in res and 'state' in res else None
        if st is None:                  # a verb that changed the goggles: read where they are now (read-only)
            rc2, st, err2 = run_menu(run, ['status'] + base[1:])
            if rc2 != 0:
                st = None
                run.say('status after %s failed: %s' % (verb, err2))
            elif state is None:
                result['state'] = (st or {}).get('state')
        if st is not None:
            settle(st)
            more = warnings_of(st)
            if verb == 'remove' and text == done_text and result['needs_power_cycle']:       # not back to stock yet
                text = 'Removed.' if more or run.vendor else ('Removed, checked against the backup. Switch the goggles off and on to '
                                                              'finish it.')
            result['text'] = then(text, more)
        run.say('DONE: %s' % verb)
        return finish(0)
    except Refused as e:
        result.update(code=e.code, text=str(e))
        return finish(3, 'REFUSED')
    except Exception as e:  # noqa: BLE001 - the JSON line must still come out
        result.update(code='failed', text='%s: %s' % (type(e).__name__, e))
        if verb != 'status' and run.to:         # it may have reached the goggles
            result['text'] = then(result['text'], next_step(verb))
        run.notes.append(HELP)
        return finish(1, 'FAILED')
    finally:
        if have_lock:
            free_lock(lock)


if __name__ == '__main__':
    sys.exit(main())
