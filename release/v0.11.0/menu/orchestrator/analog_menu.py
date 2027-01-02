# SPDX-License-Identifier: AGPL-3.0-or-later
"""Analog in the goggles' own menu: installs, manages and removes tinkerglass' analog, network and screen-cast mods on DJI Goggles 3
with firmware 01.00.1600 (Analog becomes one more aircraft in the stock Select Aircraft menu).

tinkerglass (https://github.com/tinkerglass-org/tinkerglass, AGPL-3.0-or-later, by Zuim; the analog mod by MacieGx, the network mod by dmitrii-galantsev, the screen-cast mod by rodrigoniebla-cyber;
based on toolya https://toolya.dev and natartos by grom-labs) is installed from the bundle pinned in
goggles-mods/dist-tinkerglass/. This module ports the host side of upstream's install (host/core/src/plan.ts,
install.ts, tgd.ts, bundle.ts at commit 0274146); every write on the goggles goes through tinkerglass' own `tgd`
(it writes /vendor/tinkerglass, /data/tinkerglass and the two trigger files in /cache/upgrade_test), plus our backup
and the copy of tgd in /data/shramko-analog (owned by root, mode 0700, in /data where only root and system may add
or rename entries; v0.5.1 and older kept them in /data/local/tmp, open to all, which is now only read). It never writes /system, never touches this program's own
receiver in /vendor, never reboots and never sets a property itself. Every adb shell string starts with `ulimit -c 0; `.

Firmware routes: 10.00.67.17 / 38460 (01.00.1600) -> 'menu'; incremental 32055 (01.00.1400) -> 'pc' (the analog is run
from this PC; not this module's job); anything else 'unsupported'. install, try and boot-on need 'menu'; status,
uninstall, boot-off, boot-never and pause work on any Goggles 3 firmware (the way out is never gated); resume needs
'menu'. install runs only on goggles with nothing of tinkerglass on them. pause stops a Permanent install's session
(the stock screen program comes back; the Analog choice and the start at power-on stay) and resume starts it again
from this PC. Public functions raise AnalogMenuError with one plain sentence and nothing else (NeedsPowerCycle when
the goggles need a power-off and on).

    python -m orchestrator.analog_menu {route,status,backup,install,try,uninstall,boot-off,boot-on,boot-never,pause,
                                        resume} ...
"""
import argparse
import hashlib
import io
import json
import os
import re
import sys
import tempfile
import time
import uuid
import zipfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bundle_pin  # noqa: E402
import deploy_goggles3  # noqa: E402
import tinkerglass_guard  # noqa: E402
from _paths import resource_path  # noqa: E402

PINNED_ZIP, PINNED_SHA256 = bundle_pin.ZIP, bundle_pin.SHA256
MENU_FW = ('10.00.67.17', '38460')            # ro.dji.build.version, ro.build.version.incremental of 01.00.1600
PC_FW = {'32055': '01.00.1400'}               # incremental -> firmware where the analog is run from the PC
FIRMWARE_MENU = '01.00.1600'
RELEASES_URL = 'https://github.com/AndriiShramko/shramko-analog-fpv-link/releases'

# contract/device.json of the pinned tinkerglass
PLATFORM = 'zv902'
SDK = '1.6.0'
INDEX_FORMAT = 1
MAX_FILES, MAX_PATH = 512, 200
# The mods this package installs (plan.ts resolveSelection adds the core modules): analog gives
# Analog in Select Aircraft, network + screencast give Screen Cast / LiveView over the tinkerglass USB mode.
INSTALL_MODS = ('analog', 'network', 'screencast')
MENU_ENTRIES_MAX = 32
HOME_ORDER, HOME_STATUS = 500, 'status'
VENDOR_ROOT = '/vendor/tinkerglass'
TGD = VENDOR_ROOT + '/current/bin/tgd'
DATA_ROOT = '/data/tinkerglass'
LEGACY_DATA_ROOT = '/data/vendor/tinkerglass'     # tgd uninstall --purge removes it too (contract TG_PATH_LEGACY_DATA_ROOT)
UPLOADS = DATA_ROOT + '/uploads'
SESSION_DOMAIN = 'u:r:dji_services:s0'
CACHE_DIR = '/cache/upgrade_test'
TRIGGER_FILES = ('upgrade_info', 'UP_INFO_BLK_UP_TEST_SAVED_CMD')
LOCAL_TMP = '/data/local/tmp'
# what tinkerglass' saved boot command names (contract TG_PATH_BOOT_RC, TG_INIT_BOOT_TRIGGER_PROPERTY)
TG_MARKS = ('/vendor/tinkerglass/boot.rc', 'dji.tinkerglass.boot')
# Our folder (issue #140, L6). /data/local is mode 0777 on these goggles (seen 2026-12-13 on 01.00.1600), so any
# process could rename a folder of ours there and put its own in its place between our check and our use. /data
# belongs to system (1000:1000, 0771): only root and system may add, rename or delete entries in it.
OUR_PARENT = '/data'
PARENT_IDS = (0, 1000)                        # root or system may own the parent; no one else may write in it
OUR_DIR = OUR_PARENT + '/shramko-analog'      # ours, root 0700: the backup and the copy of tgd for remove
OLD_OUR_DIR = LOCAL_TMP + '/shramko-analog-menu'   # v0.5.1 and older: its backup is read, never written
# While the goggles wait for a power-off and on: the boot_id of the start in which analog did not give everything back to DJI.
# The removal deletes the log that told it, so without this file the next status would say that all is well.
POWER_OFF_NOTE = 'power_off_due'
BOOT_ID = '/proc/sys/kernel/random/boot_id'
ANALOG_DIR = DATA_ROOT + '/data/analog'       # the analog mod's files (contract TG_PATH_ANALOG_DIR)
ANALOG_CONF = ANALOG_DIR + '/analog.conf'     # mode=1: Analog is the choice at the next power-on; mode=0: O4
# tgd's own file for its USB mode: "off", or anything else and also NO file = on. usb-on writes "on" into it, so that a
# file that is not there means nobody ever chose the mode.
USB_SETTING = DATA_ROOT + '/state/usb_mode'
USB_OPENS = ('any program on this PC can then write or delete files on the goggles and run any command there as root, '
             'without pairing')
FLYING = ANALOG_DIR + '/flying'               # there while an O4 aircraft is armed (mods/analog/entry.c flying_step)
HEALTH_S = 35
UI_SETTLE_S = 15                              # TG_LIMIT_UI_SETTLE_S: a start waits until the stock UI is this old
# DJI's screen program, the O4 radio's service and the 2.4 GHz link to DJI's remotes. All three ran on our stock Goggles 3
# (01.00.1600, 30.12.2026); while analog is on, tinkerglass and the analog mod keep them stopped.
STOCK_SERVICES = ('dji_glasses', 'dji_sdrs_agent', 'dji_gfsk_agent')
RECEIVER = 'analog_view'                      # the analog mod's program: it has DJI's radio while analog is on
SERVICE_LOG = DATA_ROOT + '/run/analog/service.log'
# What that log says when the screen may have kept the timing of analog. The first three are of view/service.c: a picture that did
# not end by itself, and on Goggles 3 nobody then gives DJI's timing back (panel_back does it only where TG_PANEL_OWN_MODE is set),
# also in v0.11.0. The last is of view/screen.c: the picture ended in order, but the panel did not take DJI's timing.
KILLED = 'does not stop; killing it|the picture hangs|the picture died of signal|could not be put back|the panel keeps our timing'
STOCK_WAIT_S = 15
CORE_ORDER = ['core.display', 'core.menu']
# These commands of tgd write to /vendor: commit, settle, uninstall, and commit --ram once, for its empty mount point
# (install.c of the pinned tinkerglass). DJI's own start files are on the same file system. Goggles that still start can get
# their firmware again from DJI Assistant 2, but nobody has shown a way to repair Goggles 3 that do not start any more. So each
# of them runs between KEEP_ON and one of the two lines after it (tgd_on_vendor). A program that starts this one finds the
# lines in the log (docs/goggles-link-contract.md).
KEEP_ON = ('KEEP THE GOGGLES ON until this log says OVER: do not switch them off and do not unplug them, because their '
           'system memory is being written.')
KEEP_OVER = "OVER: the goggles' system memory is closed again. Wait until this program has ended."
KEEP_UNSURE = ('NOT SURE THAT IT IS OVER: the goggles did not confirm that their system memory is closed again. Leave '
               'them on and connected for one more minute. After that, status says whether it is still open.')
# what to do after an install or a try that ended half way: neither has a start at power-on then
WAY_BACK = ('It does not start at power-on. Leave the goggles on and connected for a minute and run status, then switch '
            'them off and on, then remove')
TRY_BACK = ('Nothing of it starts at power-on. Leave the goggles on and connected for a minute, then switch them off and '
            'on, then End')
NO_TGD = 'TG_NO_TGD'
TGD_RC = 'TG_RC='                             # our shell's line after tgd's answer: the exit code of tgd

ULIMIT = 'ulimit -c 0; '
SLEEP = time.sleep
CLOCK = time.monotonic


class AnalogMenuError(Exception):
    """One plain sentence for the user; `fields` go into the menu-cli result (ours, was_running, mode_kept...)."""

    def __init__(self, text, **fields):
        super().__init__(text)
        self.fields = fields


class Refusal(AnalogMenuError):
    """Stopped before anything on the goggles was changed. `code` is the contract's machine word."""

    def __init__(self, text, code='refused', **fields):
        super().__init__(text, **fields)
        self.code = code


class NeedsPowerCycle(AnalogMenuError):
    """The step was done, but the goggles reach a working state again only after a power-off and on."""


def _say(log, text):
    if log:
        log(text)


# ----------------------------------------------------------------------------------------------- adb helpers
def sh(adb, cmd, timeout=60):
    """Every shell string of this module goes through here: it starts with `ulimit -c 0; `."""
    return adb.shell(ULIMIT + cmd, timeout=timeout)


def shq(s):
    return "'" + str(s).replace("'", "'\\''") + "'"


def _prop(adb, name):
    return sh(adb, 'getprop ' + name).strip()


def _guard_exit(fn, *a, **k):
    """Call the program's own helpers; their SystemExit/RuntimeError become one plain sentence."""
    try:
        return fn(*a, **k)
    except AnalogMenuError:
        raise
    except SystemExit as e:
        raise AnalogMenuError(str(e.code) if e.code else 'the goggles refused; nothing was changed') from None
    except RuntimeError as e:       # a copy to or from the goggles that failed: deploy_goggles3 says it, with adb's line end
        raise AnalogMenuError(' '.join(str(e).split())) from None
    except Exception as e:  # noqa: BLE001
        raise AnalogMenuError('%s: %s' % (type(e).__name__, e)) from None


# ----------------------------------------------------------------------------------------------- route
class NoAnswer(AnalogMenuError):
    """The goggles do not answer at all: a cable that came off, not something wrong on them."""


def must_answer(adb):
    """The uid of the adb shell, as text. Raises NoAnswer when no number comes back: then nothing read before says anything."""
    uid = sh(adb, 'id -u').strip()
    if not uid.isdigit():
        raise NoAnswer('the goggles do not answer (%s)' % (uid[:120] or 'an empty line'))
    return uid


def route(adb):
    """{'route': 'menu'|'pc'|'unsupported', 'firmware', 'build', 'incremental'}; Goggles 3 only (else AnalogMenuError)."""
    model = _prop(adb, 'ro.product.device')
    if model != deploy_goggles3.GOGGLES3_PRODUCT:
        must_answer(adb)
        raise AnalogMenuError('these are not DJI Goggles 3 (model %s); the analog menu is offered for Goggles 3 only; '
                              'nothing was changed' % (model[:40] or 'unknown'))
    build = _prop(adb, 'ro.dji.build.version')
    inc = _prop(adb, 'ro.build.version.incremental')
    if (build, inc) == MENU_FW:
        r, fw = 'menu', FIRMWARE_MENU
    elif inc in PC_FW:
        r, fw = 'pc', PC_FW[inc]
    else:
        r, fw = 'unsupported', None
    return {'route': r, 'firmware': fw, 'build': build, 'incremental': inc}


def _need_menu(adb):
    info = route(adb)
    if info['route'] != 'menu':
        if info['route'] == 'pc':
            raise AnalogMenuError("these goggles have firmware 01.00.1400: the goggles' own menu needs 01.00.1600; "
                                  'nothing was changed')
        raise AnalogMenuError("this firmware (build %s, %s) is not one the goggles' own analog menu supports; "
                              'nothing was changed' % (info['build'] or '?', info['incremental'] or '?'))
    return info


# ----------------------------------------------------------------------------------------------- bundle
def _sha(data):
    return hashlib.sha256(data).hexdigest()


def verify_bundle(zip_path):
    """The pinned zip, every file as bundle.json lists it. Returns {'meta', 'files': {path: bytes}}; else AnalogMenuError."""
    try:
        raw = Path(zip_path).read_bytes()
    except OSError as e:
        raise AnalogMenuError('the tinkerglass bundle cannot be read (%s)' % e.strerror) from None
    if _sha(raw) != PINNED_SHA256:
        raise AnalogMenuError('the tinkerglass bundle is not the pinned one (SHA-256 differs); nothing was changed')
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
        meta = json.loads(z.read('bundle.json').decode('utf-8'))
        names = {n for n in z.namelist() if not n.endswith('/')}
        files, seen = {}, set()
        listed = list(meta['runtime']['files']) + [f for m in meta['mods'] for f in m['files']]
        for f in listed:
            p = f['path']
            if p in seen or not re.fullmatch(r'[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*', p) or '..' in p.split('/'):
                raise ValueError('bad or duplicate path %s' % p)
            seen.add(p)
            data = z.read('files/' + p)
            if len(data) != f['size'] or _sha(data) != f['sha256']:
                raise ValueError('hash mismatch for %s' % p)
            files[p] = data
        extra = [n for n in names if n.startswith('files/') and n[6:] not in seen]
        if extra:
            raise ValueError('unlisted file %s' % extra[0])
        if meta.get('schema') != 2 or meta.get('name') != 'tinkerglass':
            raise ValueError('unsupported bundle format')
        if meta.get('platform') != PLATFORM:        # since SDK 1.5 upstream builds one bundle per goggles model
            raise ValueError('it is built for %s, not for %s' % (meta.get('platform'), PLATFORM))
    except AnalogMenuError:
        raise
    except Exception as e:  # noqa: BLE001
        raise AnalogMenuError('the tinkerglass bundle failed its check (%s); nothing was changed' % e) from None
    return {'meta': meta, 'files': files}


# ----------------------------------------------------------------------------------------------- plan (port of plan.ts)
def _ver(v):
    return tuple(int(x) for x in v.split('-')[0].split('.'))


def _satisfies(version, rng):
    """The few range forms the pinned bundle uses: exact, ^x.y.z, >=x.y.z. Anything else refuses."""
    v = _ver(version)
    if re.fullmatch(r'\d+\.\d+\.\d+', rng):
        return v == _ver(rng)
    if rng.startswith('^'):
        r = _ver(rng[1:])
        top = (r[0] + 1, 0, 0) if r[0] else ((0, r[1] + 1, 0) if r[1] else (0, 0, r[2] + 1))
        return r <= v < top
    if rng.startswith('>='):
        return v >= _ver(rng[2:])
    raise AnalogMenuError('a version range of the bundle (%s) is not understood; nothing was changed' % rng)


def _fw_semver(version):
    return '.'.join(str(int(p)) for p in version.split('.'))


def _is_core(i):
    return i.startswith('core.')


def _dir_name(i):
    return i[5:] if _is_core(i) else i


def _mod_root(i):
    return 'core' if _is_core(i) else 'mods/' + i


def _preload_path(i):
    return 'core/%s.so' % _dir_name(i) if _is_core(i) else 'mods/%s/%s.so' % (i, i)


def _resolve(bundle, wanted, firmware):
    mods = bundle['meta']['mods']
    by_id = {m['manifest']['id']: m for m in mods}
    chosen = {m['manifest']['id']: None for m in mods if _is_core(m['manifest']['id'])}

    def add(i, why):
        if i in chosen:
            return
        if i not in by_id:
            raise AnalogMenuError('%s: no mod "%s" in this bundle' % (why, i))
        chosen[i] = None
        man = by_id[i]['manifest']
        if man['schema'] == 2:
            for r in man.get('requires') or []:
                add(r, '%s requires %s' % (i, r))
    for i in wanted:
        add(i, 'selection')
    for i in list(chosen):
        man = by_id[i]['manifest']
        if man['schema'] == 2:
            for c in man.get('conflicts') or []:
                if c in chosen:
                    raise AnalogMenuError('%s conflicts with %s' % (i, c))
            continue
        if not _satisfies(bundle['meta']['sdk'], man['sdk']):
            raise AnalogMenuError('%s needs another mod SDK than the bundle has' % i)
        for req, rng in (man.get('requires') or {}).items():
            if req not in chosen or not _satisfies(by_id[req]['manifest']['version'], rng):
                raise AnalogMenuError('%s requires %s %s' % (i, req, rng))
        for c in (man.get('conflicts') or {}):
            if c in chosen:
                raise AnalogMenuError('%s conflicts with %s' % (i, c))
        plat = man['platforms']
        if PLATFORM not in plat or not _satisfies(_fw_semver(firmware), plat[PLATFORM]):
            raise AnalogMenuError('%s is not compatible with firmware %s' % (man['name'], firmware))
    return [by_id[i] for i in chosen]


def _clean(s):
    return re.sub(r'[\t\r\n]', ' ', str(s)).strip()


def _clean_nostrip(s):
    return re.sub(r'[\t\r\n]', ' ', str(s))


def menu_text(mods):
    rows = []
    for m in mods:
        man = m['manifest']
        root = _mod_root(man['id'])
        for i, e in enumerate(man.get('menu') or []):
            prio = e.get('priority', 500)
            cols = ['%s.%d' % (man['id'], i), str(prio), _clean(e['label']), _clean(e.get('subtitle', '')),
                    '%s/%s' % (root, e['icon']) if e.get('icon') else '', '%s/bin/%s' % (root, e['run']),
                    ' '.join(e.get('args') or [])]
            if e.get('kind'):
                cols += [e['kind'], e.get('state', '')]
            rows.append((prio, '\t'.join(cols)))
    if len(rows) > MENU_ENTRIES_MAX:
        raise AnalogMenuError('too many menu entries in this selection')
    rows.sort(key=lambda r: r[0])
    return ''.join(r[1] + '\n' for r in rows)


def _jsnum(v):
    return str(v)


def _when_val(v):
    return ('1' if v else '0') if isinstance(v, bool) else str(v)


def settings_text(mods):
    lines = ['tinkerglass-settings\t1']
    for m in mods:
        man = m['manifest']
        i = man['id']
        fields = list((man.get('config') or {}).items())
        h = man.get('home')
        menu = man.get('menu') or []
        entries = [] if _is_core(i) else sorted(
            [(k, e) for k, e in enumerate(menu) if e.get('kind') != 'hidden'], key=lambda t: t[1].get('priority', 500))
        if not fields and not h and not entries:
            continue
        lines.append('\t'.join(['mod', i, _clean_nostrip(man['name'])]))
        if h:
            entry = next((e for e in menu if e.get('kind') != 'hidden'), None)
            lines.append('\t'.join(['home', i, str(h.get('order', HOME_ORDER)), h.get('glyph', ''),
                                    h.get('status', HOME_STATUS), _clean_nostrip(entry['label'] if entry else man['name']),
                                    h.get('idle', ''), h.get('hint', '')]))
            if h.get('card'):
                lines.append('\t'.join(['card', i]))
            if h.get('footer'):
                lines.append('\t'.join(['footer', i, h['footer']]))
            if h.get('pills'):
                lines.append('\t'.join(['pills', i, '|'.join(h['pills'])]))
            for lg in h.get('logs') or []:
                lines.append('\t'.join(['log', i, lg['label'], lg['file']]))
            if (man.get('page') or {}).get('status'):
                lines.append('\t'.join(['page', i, _clean_nostrip(man['page'].get('idle', '')),
                                        _clean_nostrip(man['page'].get('hint', ''))]))
        for k, e in entries:
            lines.append('\t'.join(['open', i, '%s.%d' % (i, k), _clean_nostrip(e.get('page_label') or e['label'])]))
        for k, f in fields:
            t = f['type']
            if t == 'bool':
                lines.append('\t'.join(['bool', i, k, '1' if f.get('default') else '0', f['label']]))
            elif t == 'enum':
                lines.append('\t'.join(['enum', i, k, str(f['default']), f['label'], '|'.join(f.get('options') or [])]))
            elif t == 'string':
                lines.append('\t'.join(['string', i, k, _clean_nostrip(f.get('default', '')), _clean_nostrip(f['label'])]))
            else:
                lines.append('\t'.join(['int', i, k, _jsnum(f['default']), f['label'],
                                        '|'.join([_jsnum(f.get('min', 0)), _jsnum(f.get('max', 100)), _jsnum(f.get('step', 1))]
                                                 + ([f['unit']] if f.get('unit') else []))]))
            if f.get('live'):
                lines.append('\t'.join(['live', i, k]))
            if f.get('secret'):
                lines.append('\t'.join(['secret', i, k]))
            for ref, want in (f.get('when') or {}).items():
                want = want if isinstance(want, list) else [want]
                lines.append('\t'.join(['when', i, k, ref, '|'.join(_when_val(v) for v in want)]))
    return '\n'.join(lines) + '\n'


def _path_key(p):
    """Order of JS String.localeCompare on these paths: punctuation before digits before letters, case-folded."""
    return [(0 if not c.isalnum() else (1 if c.isdigit() else 2), c.lower(), c) for c in p]


def plan(bundle, mods=INSTALL_MODS, firmware=FIRMWARE_MENU, boot_start=True):
    """(index, menu, settings) text for a selection; byte-equal to upstream's makePlan (golden test)."""
    p = _plan(bundle, mods, firmware, boot_start)
    return p['index'], p['menu'], p['settings']


def _plan(bundle, mods, firmware, boot_start):
    chosen = _resolve(bundle, list(mods), firmware)
    files = []         # (path, data, mode, label)
    meta = bundle['meta']
    for e in meta['runtime']['files']:
        files.append((e['path'], bundle['files'][e['path']], e['mode'], e['label'], e['sha256'], e['size']))
    for m in chosen:
        for e in m['files']:
            files.append((e['path'], bundle['files'][e['path']], e['mode'], e['label'], e['sha256'], e['size']))
    menu = menu_text(chosen).encode('utf-8')
    settings = settings_text(chosen).encode('utf-8')
    files.append(('menu', menu, '0644', 'file', _sha(menu), len(menu)))
    files.append(('settings', settings, '0644', 'file', _sha(settings), len(settings)))
    for m in chosen:        # each mod's own manifest, as JSON.stringify writes it (core.link reads it)
        man = json.dumps(m['manifest'], ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        files.append(('manifests/%s.json' % m['manifest']['id'], man, '0644', 'file', _sha(man), len(man)))
    if len(files) > MAX_FILES or any(len(f[0]) > MAX_PATH for f in files):
        raise AnalogMenuError('this selection does not fit the file list of the goggles; nothing was changed')
    files.sort(key=lambda f: _path_key(f[0]))
    ident = _sha(''.join('%s %s\n' % (f[0], f[4]) for f in files).encode('utf-8'))[:8]

    def order(i):
        return CORE_ORDER.index(i) if i in CORE_ORDER else 100
    pre = sorted([m['manifest']['id'] for m in chosen if (m['manifest'].get('build') or {}).get('preload')],
                 key=lambda i: (order(i), _path_key(i)))
    lines = ['tinkerglass-index %d' % INDEX_FORMAT, 'version %s' % meta['version'], 'id %s' % ident, 'sdk %s' % SDK]
    for f in files:
        lines.append('file %s %s %s %s %d' % (f[0], f[2], f[3], f[4], f[5]))
    lines.append('preload lib/loader.so')
    lines += ['preload %s' % _preload_path(i) for i in pre]
    for m in chosen:
        man = m['manifest']
        lines.append('mod %s %s %s' % (man['id'], man['version'], 'core' if _is_core(man['id']) else 'mod'))
    for m in chosen:
        lines.append('dir %s' % _dir_name(m['manifest']['id']))
    lines.append('boot_rc boot.rc')
    return {'index': '\n'.join(lines) + '\n', 'menu': menu.decode(), 'settings': settings.decode(), 'id': ident,
            'dir': 'v%s-%s' % (meta['version'], ident), 'files': files, 'mods': chosen, 'boot_start': boot_start}


def plan_full(bundle, mods=INSTALL_MODS, firmware=FIRMWARE_MENU, boot_start=True):
    return _plan(bundle, mods, firmware, boot_start)


# ----------------------------------------------------------------------------------------------- tgd client
def _json_line(out):
    for line in reversed(out.strip().splitlines()):
        if line.startswith('{'):
            try:
                return json.loads(line)
            except ValueError:
                return None
    return None


def tgd_answer(name, out):
    """What tgd said, as a dict with 'ok' (and 'error' when it is False). Two languages: up to the tinkerglass of this
    package's v0.7.0 (90f9dfc) every command ends with one JSON object; since then a command says one line of text and
    the exit code decides (0 done, 1 failed, 2 wrong use, 3 partly done), which our shell adds as TG_RC=<n>. Both are
    read, because status, pause, boot-off, usb-off and remove run the tgd that is on the goggles."""
    j = _json_line(out)
    if isinstance(j, dict) and isinstance(j.get('ok'), bool):
        return j
    said, rc = [], None
    for ln in out.splitlines():
        m = re.fullmatch(re.escape(TGD_RC) + r'(\d{1,3})', ln.strip())
        if m:
            rc = int(m.group(1))
        elif ln.strip():
            said.append(ln.strip())
    if rc is None or (rc in (126, 127) or rc > 128):    # the shell stopped before tgd, could not run it, or it died
        return {'ok': False, 'silent': True, 'error': 'tgd %s: no answer (%s)' % (name, ' '.join(said)[-200:] or 'empty')}
    text = said[-1] if said else ''
    r = {'ok': rc == 0, 'rc': rc, 'text': text}
    if rc:
        r['error'] = text or 'tgd %s failed (exit code %d)' % (name, rc)
        return r
    if name == 'commit':
        m = re.match(r'installed (\S+)( in RAM)? \(install id ([0-9a-f]{32}), ', text)
        if m:
            r.update(dir=m.group(1), ram=bool(m.group(2)), install_id=m.group(3))
    elif name == 'settle':
        m = re.search(r'; boot start (armed|off)$', text)
        r['boot'] = m.group(1) if m else None
    elif name == 'uninstall':
        m = re.search(r'; (\d+) version\(s\) still in use ', text)
        r['left'] = int(m.group(1)) if m else 0
    return r


def tgd(adb, args, binary=TGD, timeout=90):
    """`<binary> <args>` on the goggles, answered as tgd_answer says."""
    return tgd_answer(args.split(' ')[0], sh(adb, '%s %s 2>&1; echo %s$?' % (binary, args, TGD_RC), timeout=timeout))


def tgd_ok(adb, args, binary=TGD, timeout=90):
    r = tgd(adb, args, binary, timeout)
    if not r.get('ok'):
        raise AnalogMenuError(str(r.get('error', 'tgd failed')))
    return r


VENDOR_ROWS = "grep ' /vendor ' /proc/mounts"


def vendor_in(rows):
    """From the goggles' list of mounts: True while /vendor can be written to, False when it is read-only, None when it is not in it."""
    rows = re.findall(r'^\S+ /vendor \S+ (\S+) ', rows, re.M)
    return 'ro' not in rows[-1].split(',') if rows else None


def vendor_open(adb):
    """vendor_in now, None too when the goggles do not say. Read-only."""
    try:
        return vendor_in(sh(adb, VENDOR_ROWS))
    except Exception:  # noqa: BLE001 - no answer is an answer here: nobody knows
        return None


def tgd_on_vendor(adb, args, log, binary=TGD, timeout=90):
    """A tgd command that writes to /vendor: KEEP_ON before it, and after it whether the writing has surely ended. tgd's word
    is not enough: it does not always say when /vendor stayed open (install.c, "cannot remount /vendor read-write"), so the
    goggles' own list of mounts has to say read-only too."""
    _say(log, KEEP_ON)
    sure = False
    try:
        r = tgd(adb, args, binary, timeout)
        said = str(r.get('error') or '')
        sure = (not r.get('silent') or NOT_OUR_DIR in said) and 'NOT read-only' not in said and vendor_open(adb) is False
    finally:
        _say(log, KEEP_OVER if sure else KEEP_UNSURE)
    return r


_YES_NO = {'yes': True, 'no': False}


def status_from_text(out):
    """The `name: value` lines of a newer tgd's status as the dict an older one printed as JSON, or None when they are
    not all there and well formed (a guess here could call a running session stopped). The JSON object that follows them
    is upstream's word to its own older web app ("needs a newer ..."), not an answer to us."""
    v = {}
    for ln in out.splitlines():
        m = re.fullmatch(r'([a-z_]+):(?: (.*))?', ln.strip())
        if m:
            v.setdefault(m.group(1), (m.group(2) or '').strip())
    att = re.fullmatch(r'(\d+) of (\d+)', v.get('attempts', ''))
    usb = re.match(r'(on|off) at boot start, (active|not active) now', v.get('usb', ''))
    flags = {k: _YES_NO.get(v.get(k)) for k in ('installed', 'ram', 'armed', 'disabled')}
    if not att or not usb or None in flags.values() or not v.get('session'):
        return None
    dash = {k: None if v.get(k) in ('-', '', None) else v[k] for k in ('version', 'dir', 'build', 'build_installed',
                                                                      'stock_ui', 'last_boot', 'last_crash')}
    mods = []
    for part in ([] if v.get('mods') in ('-', '', None) else v['mods'].split(', ')):
        m = re.fullmatch(r'(\S+) (\S+)( \(core\))?', part)
        if not m:
            return None
        mods.append({'id': m.group(1), 'version': m.group(2), 'kind': 'core' if m.group(3) else 'mod'})
    session = {'running': v['session'] != '-', 'info': None, 'health': None if v.get('health') in ('-', None) else v['health']}
    if v['session'] not in ('-', 'running'):
        m = re.fullmatch(r'(\w+), tgd (\d+) \((.*)\), ui (-?\d+), (healthy|not yet healthy), dir (\S+)', v['session'])
        if not m:
            return None
        session['info'] = 'mode=%s tgd=%s ui=%s healthy=%d dir=%s' % (m.group(1), m.group(2), m.group(4),
                                                                      m.group(5) == 'healthy', m.group(6))
    return dict(flags, ok=True, version=dash['version'], dir=dash['dir'], mods=mods, attempts=int(att.group(1)),
                attempts_max=int(att.group(2)), usb={'enabled': usb.group(1) == 'on', 'active': usb.group(2) == 'active'},
                build={'current': dash['build'], 'installed': dash['build_installed']}, session=session,
                stock_ui=dash['stock_ui'], last_boot=dash['last_boot'], last_crash=dash['last_crash'],
                boot_trigger=_YES_NO.get(v.get('boot_trigger')), vendor_ro=_YES_NO.get(v.get('vendor_ro')))


def tgd_status(adb):
    """The status of the installed tgd as a dict, or None when tinkerglass is not installed."""
    out = sh(adb, 'if [ -x %s ]; then %s status 2>&1; else echo %s; fi' % (shq(TGD), shq(TGD), NO_TGD))
    if NO_TGD in out:
        return None
    j = status_from_text(out) or _json_line(out)
    if j is None or not j.get('ok'):
        must_answer(adb)
        raise AnalogMenuError('tinkerglass on the goggles gave no usable status (%s)' % ((j or {}).get('error') or out.strip()[-120:]))
    return j


def is_healthy(st):
    sess = (st or {}).get('session') or {}
    return bool(sess.get('running')) and bool(re.search(r'healthy=1', sess.get('info') or ''))


def state_word(st):
    """Plain-word state of the install."""
    if not st or not st.get('installed'):
        return 'not_installed'
    if st.get('ram'):
        return 'temporary_until_power_off'
    if st.get('disabled'):
        return 'turned_off'
    b = st.get('build') if isinstance(st.get('build'), dict) else {}
    if st.get('armed') and b.get('installed') and b.get('current') and b['installed'] != b['current']:
        return 'firmware_changed'   # tgd skips the start at every power-on after a DJI update: Remove, then Install
    if st.get('armed') and st.get('attempts', 0) >= st.get('attempts_max', 2):
        return 'paused_after_failed_starts'
    if st.get('armed'):
        return 'on_at_power_on'
    return 'installed_not_at_power_on'


def trigger_marks(adb):
    """Names of the trigger files in /cache/upgrade_test that hold a tinkerglass start (TG_MARKS), or None when they
    cannot be read (closed to adb under enforcing on a stock 1600 boot). Read-only."""
    found = []
    for name in TRIGGER_FILES:
        body = sh(adb, 'cat %s 2>&1' % shq('%s/%s' % (CACHE_DIR, name)))
        if 'Permission denied' in body:
            return None
        if any(mark in body for mark in TG_MARKS):
            found.append(name)
    return found


def leftovers(adb):
    """What a tinkerglass that no longer runs left behind: the empty mount point a Temporary try made once in
    /vendor, its folders in /data (also the older /data/vendor one), and a start line in the trigger files (read
    only when they can be read). Read-only."""
    return folders_left(adb) + ['%s/%s' % (CACHE_DIR, n) for n in (trigger_marks(adb) or [])]


def folders_left(adb):
    """The folders of leftovers(), which a shell sees before SELinux is switched. Read-only."""
    roots = (VENDOR_ROOT, DATA_ROOT, LEGACY_DATA_ROOT)
    out = sh(adb, 'for p in %s; do [ -e "$p" ] && echo "$p"; done' % ' '.join(shq(r) for r in roots))
    return [ln.strip() for ln in out.splitlines() if ln.strip() in roots]


def session_of(st):
    """{'running', 'healthy', 'mode'} of the tinkerglass session from a tgd status; mode 'boot' (started at power-on
    by init) or 'start' (started from a PC: it ends with adbd, see the contract), None when none runs."""
    sess = (st or {}).get('session') or {}
    if not sess.get('running'):
        return None
    m = re.search(r'\bmode=(\w+)', sess.get('info') or '')
    return {'running': True, 'healthy': is_healthy(st), 'mode': m.group(1) if m else None}


def ours_of(adb, st, zip_path=None):
    """(ours, reason) for an installed tinkerglass (issue #140, L5). ours True: its folder is the one this package's
    pinned bundle makes, and a Permanent one has our backup of the start files. False with the reason:
    'other_mods' (the same tinkerglass with other mods), 'older_ours' (another folder, but a backup of this package
    is there: an earlier version of it installed it), 'no_backup' (our folder without our backup), or
    'other_tinkerglass'. (None, None) when nothing is installed or the bundle cannot be read. Read-only."""
    if not st or not st.get('installed'):
        return None, None
    try:
        bundle = verify_bundle(zip_path or default_zip())
        p = _plan(bundle, INSTALL_MODS, FIRMWARE_MENU, True)
    except Exception:  # noqa: BLE001 - without the bundle nothing can be compared
        return None, None
    back = _backup_where(adb)
    if st.get('dir') == p['dir']:
        return (True, None) if st.get('ram') or back else (False, 'no_backup')
    want = sorted(m['manifest']['id'] for m in p['mods'])
    have = sorted(str(m.get('id')) for m in (st.get('mods') or []) if isinstance(m, dict))
    if st.get('version') == bundle['meta']['version'] and have != want:
        return False, 'other_mods'
    return False, 'older_ours' if back else 'other_tinkerglass'


NOT_OURS_TEXT = {
    'other_tinkerglass': 'a tinkerglass this package did not install is on these goggles',
    'other_mods': 'tinkerglass with other mods than this package installs is on these goggles',
    'older_ours': 'an earlier version of this package installed tinkerglass on these goggles',
    'no_backup': "this package's tinkerglass is on these goggles, but without our backup of the start files",
}


def _refuse_not_ours(adb, st, zip_path):
    """Install and Try stop on a tinkerglass that is not ours (issue #140, L5, Goggles Link lead 38): a backup taken
    over it would keep its start instead of DJI's, and Remove would later put that back. Read-only."""
    ours, why = ours_of(adb, st, zip_path)
    if ours is False:
        raise Refusal('%s (%s): Remove takes it off with its settings, then Install puts ours on; nothing was changed'
                      % (NOT_OURS_TEXT[why], _clean(st.get('dir') or '?')[:80]), code='not_ours', ours=False,
                      ours_reason=why)
    return ours


def _status(adb, zip_path=None):
    due = power_off_due(adb)
    try:
        st = tgd_status(adb)
    except NoAnswer:
        raise
    except AnalogMenuError as e:      # its tgd answers nothing usable: Remove still works, with the bundle's own tgd
        return {'state': 'unknown', 'tgd': None, 'left': [], 'error': str(e), 'ours': None, 'ours_reason': None,
                'session': None, 'vendor_open': vendor_open(adb), 'dji_down': [], 'power_off_due': due}
    left = [] if st else leftovers(adb)
    ours, why = ours_of(adb, st, zip_path)
    session = session_of(st)
    down = [] if session else dji_down(adb)
    if down:            # a service that says nothing counts as down
        must_answer(adb)
    return {'state': 'leftovers' if left else state_word(st), 'tgd': st, 'left': left, 'ours': ours,
            'ours_reason': why, 'session': session, 'vendor_open': vendor_open(adb),
            'dji_down': down, 'power_off_due': due}


def status(adb, zip_path=None):
    """{'state': plain word, 'tgd': raw JSON or None, 'left': [paths], 'ours', 'ours_reason', 'session', 'vendor_open':
    whether /vendor can be written to (None: not known; also when no tgd is there to ask), 'dji_down': what of DJI's does not
    run though no session of ours does, 'power_off_due': analog ended without giving everything back to DJI, and the goggles
    were not switched off since}, on any Goggles 3 firmware. Read-only, but for our own POWER_OFF_NOTE, which it deletes when
    the goggles were started since. 'leftovers': nothing runs or starts, but folders or a start line of an earlier tinkerglass are there (Remove clears them); 'unknown': its tgd gave no usable status (Remove clears it with the
    bundle's tgd)."""
    return _guard_exit(_status, adb, zip_path)


# ----------------------------------------------------------------------------------------------- SELinux (existing helpers)
def _permissive(adb, log, way_out=False):
    def note(line):     # the picture path's words for a state it would set back; here it stays until power-off
        if 'set back to enforcing when this run ends' in str(line):
            line = '      SELinux is already permissive (switched since the goggles were powered on).'
        if log:
            log(line)
    ok = deploy_goggles3.selinux_permissive(adb, log=note)
    if not ok:
        raise AnalogMenuError('SELinux could not be switched to permissive on these goggles; nothing was changed'
                              + ('. After a DJI update tinkerglass does not start, so the goggles run DJI\'s own menu; '
                                 'its files stay until a version of this program that knows this firmware removes them'
                                 if way_out else ''))


def _restore(adb, log):
    """No write: like tinkerglass' own host, SELinux stays permissive until the goggles are switched off (the picture
    path's restore_enforcing expects its watchdog and would print its RECOVERY text here, which does not apply). Said
    only where nothing starts at power-on afterwards (Try, Remove, the backup alone): with Permanent every start at
    power-on makes SELinux permissive again."""
    _say(log, 'SELinux stays permissive until the goggles are switched off; switching them off and on sets it back.')


# ----------------------------------------------------------------------------------------------- our folder
OURS = (0, 0, 0o700, 'directory')


def _stat(adb, path):
    """(uid, gid, mode, kind) of path itself (a symlink is not followed: its kind is 'symbolic link'), or None when it
    does not exist. Read-only."""
    out = sh(adb, "stat -c '%%u %%g %%a %%F' %s 2>&1" % shq(path)).strip()
    m = re.fullmatch(r'(\d+) (\d+) ([0-7]{3,4}) ([a-z ]+)', out.splitlines()[-1].strip() if out else '')
    if m:
        return int(m.group(1)), int(m.group(2)), int(m.group(3), 8), m.group(4)
    if 'No such file' in out:
        return None
    raise AnalogMenuError('%s could not be checked on the goggles (%s)' % (path, out[:120]))


def _parent_ok(par):
    """A real folder (not a symlink) of root or system, where no one else may add, rename or delete entries."""
    return (par is not None and par[3] == 'directory' and par[0] in PARENT_IDS and par[1] in PARENT_IDS
            and not par[2] & 0o002)


def ensure_our_dir(adb):
    """OUR_DIR as a folder only root may enter (issue #140, L6; review of PR #137, LOW 6): in /data/local/tmp a
    process of another uid could swap our copy of tgd before it runs as root, or the backup. The parent must be a real
    folder of root or system closed to others for writing; each folder is made new by root (mkdir without -p, umask
    077, mode 0700), and an existing one is used only when it is a real folder of root's with exactly that mode: never
    a file or a symlink, and never fixed up by us. Returns OUR_DIR."""
    if must_answer(adb) != '0':
        raise AnalogMenuError('the adb shell on these goggles is not root; nothing was changed')
    par = _stat(adb, OUR_PARENT)
    if not _parent_ok(par):
        raise AnalogMenuError('%s is not a folder only root or system can write to (%s); nothing was changed'
                              % (OUR_PARENT, par))
    for d in (OUR_DIR, OUR_DIR + '/backup'):
        st = _stat(adb, d)
        if st is None:
            sh(adb, 'umask 077; mkdir -m 0700 %s' % shq(d))
            st = _stat(adb, d)
        if st != OURS:
            raise AnalogMenuError('%s is not a folder of root with mode 0700 (%s): delete it as root, then try again; '
                                  'nothing was changed' % (d, st))
    return OUR_DIR


NOT_OUR_DIR = 'TG_NOT_OUR_DIR'


def in_our_dir(cmd):
    """`cmd` run inside OUR_DIR by one shell, after it checks that the folder it is in is root's with mode 0700: a
    folder renamed aside and replaced after any earlier check cannot change where the command runs (review 3; /data
    is writable by system)."""
    return ("cd %s || exit 1; [ \"$(stat -c '%%u %%g %%a %%F' .)\" = '0 0 700 directory' ] || { echo %s; exit 1; }; %s"
            % (shq(OUR_DIR), NOT_OUR_DIR, cmd))


def _our_dir_ok(adb):
    """True when OUR_DIR is there as ensure_our_dir leaves it, under a parent it accepts. Read-only."""
    return _parent_ok(_stat(adb, OUR_PARENT)) and _stat(adb, OUR_DIR) == OURS and _stat(adb, OUR_DIR + '/backup') == OURS


def power_off_due(adb):
    """True while the goggles run on in the start that POWER_OFF_NOTE names. One of an earlier start has done its job: it is
    deleted here, and that is all this ever writes."""
    ids = re.findall(r'^[0-9a-f-]{36}$', sh(adb, 'cat %s %s 2>/dev/null' % (shq('%s/%s' % (OUR_DIR, POWER_OFF_NOTE)), BOOT_ID)),
                     re.M)
    if len(ids) == 2 and ids[0] != ids[1]:
        sh(adb, in_our_dir('rm -f ./' + POWER_OFF_NOTE))
    return len(ids) == 2 and ids[0] == ids[1]


def _note_power_off(adb, log):
    """POWER_OFF_NOTE for this start. When it cannot be written, that is said and nothing stops: the answer of this command
    tells the person all the same."""
    try:
        ensure_our_dir(adb)
        sh(adb, in_our_dir('umask 077; cat %s > ./%s; sync' % (BOOT_ID, POWER_OFF_NOTE)))
        noted = power_off_due(adb)
    except Exception:  # noqa: BLE001 - the goggles may be gone by now
        noted = False
    if not noted:
        _say(log, 'This could not be noted on the goggles: a later status will not remind you of the power-off.')


def _backup_where(adb):
    """'new' when our backup is in OUR_DIR, 'old' when only one by v0.5.1 or older is in /data/local/tmp (read, never
    written: anyone could have put it there, so it only names the install as ours, it restores nothing), else None."""
    if _our_dir_ok(adb) and sh(adb, '[ -f %s ] && echo YES' % shq(OUR_DIR + '/backup/manifest.json')).strip() == 'YES':
        return 'new'
    try:
        old = _stat(adb, OLD_OUR_DIR + '/backup/manifest.json')
    except AnalogMenuError:
        old = None
    if old is not None and old[0] == 0 and old[3] == 'regular file':     # root's own, not a symlink (review 2)
        return 'old'
    return None


# ----------------------------------------------------------------------------------------------- backup
def backup(adb, pc_dir, log=None):
    """State listings and copies of the two trigger files, on the goggles and on the PC, with a manifest that
    must match. Returns the manifest dict."""
    return _guard_exit(_backup_alone, adb, pc_dir, log)


def _backup_alone(adb, pc_dir, log):
    """The backup on its own: /cache/upgrade_test is closed to adb under enforcing (stock 1600), so SELinux is
    switched first and set back after."""
    _need_menu(adb)
    _permissive(adb, log)
    try:
        return _backup(adb, pc_dir, log)
    finally:
        _restore(adb, log)


def _backup(adb, pc_dir, log):
    _need_menu(adb)
    pc = Path(pc_dir)
    pc.mkdir(parents=True, exist_ok=True)
    gdir = ensure_our_dir(adb) + '/backup'
    state =['## ls -la %s' % CACHE_DIR, sh(adb, 'ls -la %s 2>&1' % CACHE_DIR),
             '## sha256sum %s/*' % CACHE_DIR, sh(adb, 'sha256sum %s/* 2>&1' % CACHE_DIR),
             '## ls /vendor', sh(adb, 'ls /vendor 2>&1'), '## ls /data', sh(adb, 'ls /data 2>&1'),
             '## getenforce', sh(adb, 'getenforce 2>&1')]
    for p in ('ro.dji.build.version', 'ro.build.version.incremental', 'ro.build.display.id', 'ro.product.device'):
        state += ['## ' + p, _prop(adb, p)]
    (pc / 'state.txt').write_text('\n'.join(state) + '\n', encoding='utf-8')
    marks = trigger_marks(adb)
    if marks is None:
        raise AnalogMenuError('the start files in %s could not be read; nothing was changed' % CACHE_DIR)
    if marks:       # a backup of a start of ours would later hide one that was left (review M2)
        raise AnalogMenuError('%s already holds a tinkerglass start: Remove it first; nothing was changed' % ', '.join(marks))
    entries, absent = [], []
    for name in TRIGGER_FILES:
        remote = '%s/%s' % (CACHE_DIR, name)
        out = sh(adb, 'sha256sum %s 2>&1' % shq(remote)).strip()
        m = re.match(r'([0-9a-f]{64})\s', out)
        if not m:
            if 'No such file' not in out:       # "Permission denied" and the like: unreadable is not absent
                raise AnalogMenuError('%s could not be read (%s); nothing was changed' % (remote, out[:120]))
            absent.append(name)
            continue
        sha_g = m.group(1)
        size = int(re.sub(r'\D', '', sh(adb, 'wc -c < %s' % shq(remote)) or '0') or 0)
        sh(adb, 'cp %s %s && sync' % (shq(remote), shq(gdir + '/' + name)))
        again = sh(adb, 'sha256sum %s 2>&1' % shq(gdir + '/' + name)).strip()
        if not again.startswith(sha_g):
            raise AnalogMenuError('the copy of %s on the goggles does not match the original; nothing was changed' % name)
        local = pc / name
        adb.pull(remote, str(local))
        sha_p = _sha(local.read_bytes())
        if sha_p != sha_g or local.stat().st_size != size:
            raise AnalogMenuError('the copy of %s on this PC does not match the goggles; nothing was changed' % name)
        entries.append({'path': remote, 'size': size, 'sha256_goggles': sha_g, 'sha256_pc': sha_p})
    manifest = {'files': entries, 'absent': absent, 'taken': time.strftime('%Y-%m-%d %H:%M:%S')}
    text = json.dumps(manifest, indent=1)
    (pc / 'manifest.json').write_text(text, encoding='utf-8')
    local_tmp = Path(tempfile.mkdtemp()) / 'manifest.json'
    local_tmp.write_text(text, encoding='utf-8')
    adb.push(str(local_tmp), gdir + '/manifest.json')
    sh(adb, 'sync')
    _say(log, 'Backup written to %s (%d trigger file(s), %d absent)' % (pc, len(entries), len(absent)))
    return manifest


# ----------------------------------------------------------------------------------------------- install
def _upload(adb, stage, p, tmp):
    dirs = {stage + '/files'}
    for f in p['files']:
        dirs.add((stage + '/files/' + f[0]).rsplit('/', 1)[0])
    sh(adb, 'umask 022; mkdir -p %s' % ' '.join(shq(d) for d in sorted(dirs)))
    for k, f in enumerate(p['files']):
        local = Path(tmp) / ('f%d' % k)
        local.write_bytes(f[1])
        adb.push(str(local), '%s/files/%s' % (stage, f[0]))
    sh(adb, 'chmod 755 %s' % ' '.join(shq('%s/files/%s' % (stage, f[0])) for f in p['files'] if f[2] == '0755'))
    sh(adb, 'chmod 644 %s' % ' '.join(shq('%s/files/%s' % (stage, f[0])) for f in p['files'] if f[2] != '0755'))
    idx = Path(tmp) / 'index'
    idx.write_bytes(p['index'].encode('utf-8'))
    adb.push(str(idx), stage + '/index')
    sh(adb, 'chmod 644 %s' % shq(stage + '/index'))


def install(adb, zip_path=None, arm=True, backup_dir=None, log=None):
    """Install the pinned bundle with analog, start it, wait for health, settle (arm or disarm); revert on failure.
    Returns {'ok': True, 'dir', 'state'}. Raises AnalogMenuError."""
    return _guard_exit(_install, adb, zip_path, arm, backup_dir, log)


def default_zip():
    """The pinned bundle that came with the program. A package run inside a frozen program (Shramko Goggles Link runs
    analog_cli.py in its own interpreter, so sys._MEIPASS is that program's folder, without this bundle) falls back to
    the package's own copy next to this file (v0.5.3)."""
    given = Path(resource_path('goggles-mods/dist-tinkerglass')) / PINNED_ZIP
    if given.is_file():
        return str(given)
    return str(Path(__file__).resolve().parents[1] / 'goggles-mods' / 'dist-tinkerglass' / PINNED_ZIP)


def default_backup_dir():
    return str(Path.home() / 'ShramkoGogglesLink' / 'analog-menu-backup' / time.strftime('%Y%m%d-%H%M%S'))


def _make_stage(adb, root, uploads, stage):
    """The upload folder: only when neither /data/tinkerglass nor its uploads is a symlink, and only a new folder.
    Without the goggles' word that all of it went through, nothing is uploaded (review of PR #137, LOW 7)."""
    out = sh(adb, 'umask 022; [ ! -L %s ] && mkdir -p -m 0771 %s && [ ! -L %s ] && mkdir -p -m 0771 %s && mkdir -m 0771 %s'
             ' && echo STAGE_OK' % (root, root, uploads, uploads, shq(stage)))
    if 'STAGE_OK' not in out:
        raise AnalogMenuError('the upload folder %s could not be made safely (a symlink or a leftover is in the way): '
                              'nothing was changed; Remove clears leftovers' % stage)


def _install(adb, zip_path, arm, backup_dir, log):
    _need_menu(adb)
    zip_path = zip_path or default_zip()
    bundle = verify_bundle(zip_path)
    p = _plan(bundle, INSTALL_MODS, FIRMWARE_MENU, arm)
    before = tgd_status(adb)        # read before any change: a refusal changes nothing, SELinux included
    if before is not None:      # a RAM try, an install of ours or the user's own tinkerglass (review M1)
        ours = _refuse_not_ours(adb, before, zip_path)
        raise Refusal('tinkerglass is already on these goggles (%s): End or Remove it first; nothing was changed'
                      % state_word(before), ours=ours)
    left = folders_left(adb)        # a tinkerglass whose tgd does not answer: refused before SELinux is switched
    if left:
        raise AnalogMenuError('an earlier tinkerglass left %s on these goggles: Remove clears it; nothing was changed'
                              % ', '.join(left))
    _permissive(adb, log)
    left = leftovers(adb)       # now with the start files, which only a permissive shell can read
    if left:
        raise AnalogMenuError('an earlier tinkerglass left %s on these goggles: Remove clears it; nothing else was '
                              'changed (SELinux stays permissive until the goggles are switched off)' % ', '.join(left))
    pc_dir = backup_dir or default_backup_dir()
    _backup(adb, pc_dir, log)       # SELinux is permissive already
    notes = ['A copy of the two start files is on this PC in %s.' % pc_dir]
    stage = '%s/%s' % (UPLOADS, uuid.uuid4())
    root, uploads = shq(DATA_ROOT), shq(UPLOADS)
    _make_stage(adb, root, uploads, stage)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            _say(log, 'Uploading %d files...' % len(p['files']))
            _upload(adb, stage, p, tmp)
        _say(log, 'Installing (atomic swap)...')
        commit = tgd_on_vendor(adb, 'commit %s' % shq(stage), log, binary='%s/files/bin/tgd' % stage)
        if not commit.get('ok'):
            raise AnalogMenuError('the install did not finish (%s). %s' % (commit.get('error') or 'tgd failed', WAY_BACK))
    except BaseException:
        sh(adb, '[ ! -L %s ] && [ ! -L %s ] && rm -rf %s' % (root, uploads, shq(stage)))
        raise
    # tinkerglass' USB mode opens a root shell on the goggles to every program on the PC, and to tgd no file means on. So
    # it is closed before anything starts and before a start at power-on exists: from the commit on nothing of it runs
    # by itself, and from the settle on the file is there. `tgd usb off` only writes that file, into the folder the
    # commit made for its receipt; it needs no session.
    _say(log, "Turning tinkerglass' own USB mode off...")
    try:
        _usb_off(adb)
    except Exception as e:  # noqa: BLE001 - whatever stopped it, an install with the mode on must not stay
        _take_back(adb, log, zip_path, "tinkerglass' own USB mode could not be turned off (%s)" % e)
    iid = commit.get('install_id')
    if not isinstance(iid, str) or not re.fullmatch(r'[0-9a-f]{32}', iid):
        raise AnalogMenuError('tinkerglass was committed but returned no install id; it was not started. ' + WAY_BACK)
    receipt = '%s %s' % (shq(p['dir']), shq(iid))
    _say(log, 'Starting...')
    r = tgd(adb, 'start --detach', binary='runcon %s %s' % (SESSION_DOMAIN, TGD))
    if not r.get('ok'):
        raise AnalogMenuError('it is installed, but it could not be started (%s). %s' % (r.get('error') or 'tgd failed',
                                                                                          WAY_BACK))
    st = _wait_healthy(adb, log)
    if is_healthy(st):
        r = tgd_on_vendor(adb, 'settle %s %s' % (receipt, 'arm' if arm else 'disarm'), log)
        want = 'armed' if arm else 'off'
        if not r.get('ok') or r.get('boot') != want:
            # settle writes to /vendor: a minute first, whatever comes after it. Without an answer it may have done its work.
            word, there = ('boot-on', 'on_at_power_on') if arm else ('boot-off', 'installed_not_at_power_on')
            raise AnalogMenuError("installed and running, with tinkerglass' own USB mode off, but its start at power-on "
                                  'is not confirmed (%s). Leave the goggles on and connected for a minute and run status%s'
                                  % (r.get('error') or 'no confirmation',
                                     '. If it does not say %s, run %s' % (there, word) if r.get('silent') else
                                     ', then switch them off and on, then run %s' % word))
        _say(log, 'Installed and running; it %s at power-on; its own USB mode is off.'
             % ('starts' if arm else 'does not start'))
        if arm:
            _say(log, 'SELinux is permissive now, and again after every power-on tinkerglass starts at, until boot-off '
                      'or remove.')
        return {'ok': True, 'dir': p['dir'], 'state': state_word(tgd_status(adb)), 'backup': pc_dir, 'notes': notes}
    _take_back(adb, log, zip_path, 'the analog menu did not start healthy')


def without_unchanged(e):
    """The words of a failed removal inside a command that has changed the goggles before: without its "nothing was changed"."""
    return re.sub(r'; nothing (else )?was changed', '', str(e))


def _take_back(adb, log, zip_path, why):
    """Undo an install that has no start at power-on yet: the same removal as Remove, with its checks (only clean goggles
    get this far). Always raises, with `why` first."""
    _say(log, '%s; taking it back...' % (why[0].upper() + why[1:]))
    try:
        res = _guard_exit(_uninstall, adb, log, zip_path)
    except AnalogMenuError as e:
        raise AnalogMenuError('%s, and taking it back failed (%s). It does not start at power-on: leave the goggles on and '
                              'connected for a minute, switch them off and on, press Check, then Remove'
                              % (why, without_unchanged(e))) from None
    raise AnalogMenuError('%s, so it was taken back; %s' % (why, stock_or_not(res)))


def try_ram(adb, zip_path=None, log=None):
    """Temporary on 01.00.1600: tinkerglass with analog in a RAM disk (tmpfs) over /vendor/tinkerglass, started from
    this PC. No boot start: after power-off nothing of it runs again. Returns {'ok': True, 'dir', 'state'}."""
    return _guard_exit(_try, adb, zip_path, log)


def _try(adb, zip_path, log):
    _need_menu(adb)
    zip_path = zip_path or default_zip()
    bundle = verify_bundle(zip_path)
    p = _plan(bundle, INSTALL_MODS, FIRMWARE_MENU, False)
    before = tgd_status(adb)        # read before any change: a refusal changes nothing, SELinux included
    ours = _refuse_not_ours(adb, before, zip_path) if before is not None else None
    if before and not before.get('ram'):
        raise Refusal('Permanent is installed on these goggles: use it, or Remove it first; nothing was changed',
                      ours=ours)
    _permissive(adb, log)
    if before is None:      # the start files can be read only now (review 4: so these say what did change)
        marks = trigger_marks(adb)
        if marks:
            raise AnalogMenuError('%s still holds a tinkerglass start: Remove it first; nothing else was changed '
                                  '(SELinux stays permissive until the goggles are switched off)' % ', '.join(marks))
        if tinkerglass_guard.present():     # a removed one whose USB mode still runs until power-off
            raise AnalogMenuError("tinkerglass' USB mode still runs on these goggles: switch them off and on first; "
                                  'nothing else was changed (SELinux stays permissive until then)')
    if before and (before.get('session') or {}).get('running'):
        _say(log, 'Stopping the running tinkerglass session...')
        r = tgd(adb, 'stop')
        if not r.get('ok'):
            raise AnalogMenuError('the temporary analog that runs did not stop (%s), so no new one was loaded: switch the '
                                  'goggles off and on, then try again' % (r.get('error') or 'tgd failed'))
    stage = '%s/%s' % (UPLOADS, uuid.uuid4())
    root, uploads = shq(DATA_ROOT), shq(UPLOADS)
    _make_stage(adb, root, uploads, stage)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            _say(log, 'Uploading %d files...' % len(p['files']))
            _upload(adb, stage, p, tmp)
        _say(log, "Loading it into the goggles' memory...")
        commit = tgd_on_vendor(adb, 'commit %s --ram' % shq(stage), log, binary='%s/files/bin/tgd' % stage)
        if not commit.get('ok'):
            raise AnalogMenuError('the temporary analog could not be loaded (%s). %s'
                                  % (commit.get('error') or 'tgd failed', TRY_BACK))
    except BaseException:
        sh(adb, '[ ! -L %s ] && [ ! -L %s ] && rm -rf %s' % (root, uploads, shq(stage)))
        raise
    if not commit.get('ram'):
        _end_try(adb, log, zip_path, 'tinkerglass did not confirm the RAM install')
        raise AnalogMenuError('tinkerglass did not confirm the RAM install; it was not started and was taken back')
    _say(log, 'Starting...')
    r = tgd(adb, 'start --detach', binary='runcon %s %s' % (SESSION_DOMAIN, TGD))
    if not r.get('ok'):
        raise AnalogMenuError('the temporary analog could not be started (%s). %s' % (r.get('error') or 'tgd failed',
                                                                                      TRY_BACK))
    st = _wait_healthy(adb, log)
    if is_healthy(st):
        _say(log, 'Running until the goggles are switched off: pick Analog in Status > Switch.')
        _restore(adb, log)
        return {'ok': True, 'dir': p['dir'], 'state': state_word(tgd_status(adb))}
    _say(log, 'It did not become healthy; ending it...')
    res = _end_try(adb, log, zip_path, 'the temporary analog did not start healthy')
    raise AnalogMenuError('the temporary analog did not start healthy and was ended; ' + stock_or_not(res))


def _end_try(adb, log, zip_path, why):
    try:
        return _uninstall(adb, log, zip_path)
    except AnalogMenuError as e:
        raise AnalogMenuError('%s, and ending it failed (%s). %s' % (why, without_unchanged(e), TRY_BACK)) from None


def _wait_healthy(adb, log, timeout_s=HEALTH_S + 25):
    _say(log, 'Waiting for the health check (up to %d s after the UI starts)...' % HEALTH_S)
    t0, st = CLOCK(), None
    while CLOCK() - t0 < timeout_s:
        try:
            st = tgd_status(adb)
        except AnalogMenuError:
            st = None
        if is_healthy(st):
            return st
        SLEEP(1)
    return st


# ----------------------------------------------------------------------------------------------- uninstall and boot
def uninstall(adb, log=None, zip_path=None):
    """Remove tinkerglass with its own tgd, run from a copy outside /vendor; verify; set SELinux back. zip_path: the
    pinned bundle, whose tgd clears what is left when the installed one is gone (default: default_zip())."""
    return _guard_exit(_remove, adb, log, zip_path)


def _remove(adb, log, zip_path):
    res = _uninstall(adb, log, zip_path)
    if res['power_cycle']:
        raise NeedsPowerCycle('it is removed, but ' + off_and_on(res['power_cycle']))
    return res


def _read_manifest(adb):
    """(manifest, where): OUR_DIR's ('new'), else one that v0.5.1 or older left in /data/local/tmp ('old': anyone on
    the goggles could have changed it, so it is only a hint). (None, None) when there is none."""
    where = _backup_where(adb)
    if where is None:
        return None, None
    out = sh(adb, 'head -c 65536 %s 2>/dev/null' % shq((OUR_DIR if where == 'new' else OLD_OUR_DIR) +
                                                         '/backup/manifest.json'))
    try:
        man = json.loads(out)
    except ValueError:
        return None, None
    return (man, where) if isinstance(man, dict) else (None, None)


def _not_stopped(st):
    return ("tinkerglass' session did not stop, so nothing was removed: %sswitch the goggles off and on, then %s again"
            % (('', 'End') if st and st.get('ram') else ('run boot-off, ', 'Remove')))


def _end_session(adb, log, st):
    """Before a removal: stop the session with tgd's own `stop`, while its log is still there to be read (the removal deletes
    it). Returns the reasons why the goggles need a power-off and on afterwards, [] when there is none."""
    why = []
    if (st.get('session') or {}).get('running'):
        _say(log, 'Stopping analog: DJI gets its screen and its radio back...')
        r = tgd(adb, 'stop')
        try:
            after = tgd_status(adb)
        except AnalogMenuError:
            after = None            # `uninstall` stops it too, and says when it cannot
        if after and (after.get('session') or {}).get('running'):
            raise AnalogMenuError('%s (%s)' % (_not_stopped(st), r.get('error') or 'still running'))
    elif st.get('ram'):     # adb on the goggles ended, or the session was killed: nobody handed anything back
        why.append('analog had already ended without giving everything back to DJI')
    if picture_killed(adb):
        why.append('the analog picture was killed, and the screen can still have the timing of analog: a video from '
                   "DJI's Album can then stop the screen and restart the goggles")
    return why


def _uninstall(adb, log, zip_path=None):
    """Takes everything off. {'ok', 'state', 'compared_with_backup', 'notes', 'power_cycle'}; 'power_cycle' holds the reasons
    why only a power-off and on brings DJI's own state back, [] when DJI's programs run and nothing speaks against it."""
    route(adb)          # any Goggles 3 firmware: the way out is never gated (review M5)
    _permissive(adb, log, way_out=True)
    notes = []
    try:
        st, broken = tgd_status(adb), False
    except NoAnswer:
        raise
    except AnalogMenuError:
        st, broken = None, True     # its tgd answers nothing usable: the pinned bundle's tgd removes it
    src, why = None, []             # why: what only a power-off and on puts right
    if st:
        src = TGD
        ensure_our_dir(adb)         # before anything is stopped: it says "nothing was changed"
        why = _end_session(adb, log, st)
        if why:                     # now: the removal deletes the log that says it, and can be cut off
            _note_power_off(adb, log)
    elif not broken:
        out = sh(adb, 'for d in %s/v*; do [ -x "$d"/bin/tgd ] && echo "$d/bin/tgd"; done' % VENDOR_ROOT)
        found = [ln.strip() for ln in out.splitlines() if ln.strip().endswith('/bin/tgd')]
        src = found[0] if found else None
    left = leftovers(adb) if src is None else []
    if broken and not left:
        left = [VENDOR_ROOT]
    if src is None and not left:
        _say(log, 'Nothing is installed.')
    else:
        name = 'tgd.%s' % uuid.uuid4().hex[:16]
        if not st:                  # else it was made above; in_our_dir looks at it again in the shell that uses it
            ensure_our_dir(adb)
        try:
            if src is None:     # its tgd is gone (RAM disk) or broken: the pinned bundle's tgd clears what is left,
                # its start lines in the trigger files too (tgd uninstall always runs boot_trigger_remove)
                _say(log, 'Clearing what is left: %s' % ', '.join(left))
                with tempfile.TemporaryDirectory() as tmp:
                    local = Path(tmp) / 'tgd'
                    data = verify_bundle(zip_path or default_zip())['files']['bin/tgd']
                    local.write_bytes(data)
                    adb.push(str(local), '%s/%s' % (OUR_DIR, name))
                run = 'set -- $(sha256sum ./%s) && [ "$1" = %s ] && chmod 700 ./%s && ./%s' % (name, _sha(data), name,
                                                                                          name)
                src = '%s/%s' % (OUR_DIR, name)
            else:
                run = 'cp %s ./%s && chmod 700 ./%s && ./%s' % (shq(src), name, name, name)
            _say(log, 'Removing tinkerglass...')
            r = tgd_on_vendor(adb, 'uninstall --purge', log, binary=in_our_dir(run))     # settings too: as in the backup
            if not r.get('ok') and 'session did not stop' in str(r.get('error')):     # tgd stops it before it removes
                raise AnalogMenuError(_not_stopped(st))
            if not r.get('ok'):
                raise AnalogMenuError('%s is not a folder of root with mode 0700: delete it as root, then Remove again'
                                      % OUR_DIR if NOT_OUR_DIR in str(r.get('error'))
                                      else 'the removal did not finish (%s): leave the goggles on and connected for a '
                                           'minute, then switch them off and on, then %s again'
                                           % (r.get('error') or 'tgd failed', 'End' if st and st.get('ram') else 'Remove'))
        finally:
            sh(adb, 'rm -f %s/tgd.*' % OUR_DIR)      # only this module's copies of tgd (a fixed path, no quoting needed)
        left = r.get('left')
        if left:
            notes.append('%s version(s) still in use (its USB mode runs until power-off) stay in /vendor/tinkerglass '
                         'without any start file: they never start again, and Remove clears them after the next '
                         'power-on.' % left)
    problems = []
    if sh(adb, '[ -e %s ] && echo THERE' % shq(VENDOR_ROOT + '/current')).strip() == 'THERE':
        problems.append('/vendor/tinkerglass is still there')
    if sh(adb, '[ -e %s ] && echo THERE' % shq(TG_MARKS[0])).strip() == 'THERE':    # an older tgd's start script
        problems.append('%s is still there' % TG_MARKS[0])
    if src is not None:
        for root in (DATA_ROOT, LEGACY_DATA_ROOT):
            if sh(adb, '[ -e %s ] && echo THERE' % shq(root)).strip() == 'THERE':
                problems.append('%s is still there' % root)
    marks = trigger_marks(adb)      # always, not only when a file differs from the backup (review M2)
    if marks is None:
        problems.append('the start files in %s could not be read' % CACHE_DIR)
    for name in marks or []:
        problems.append('%s still holds the tinkerglass start' % name)
    man, where = _read_manifest(adb)
    kept = {os.path.basename(str(e.get('path'))): e.get('sha256_goggles') for e in (man or {}).get('files') or []
            if isinstance(e, dict)}
    for name in TRIGGER_FILES:
        out = sh(adb, 'sha256sum %s 2>&1' % shq('%s/%s' % (CACHE_DIR, name))).strip()
        m = re.match(r'([0-9a-f]{64})\s', out)
        if man is None:
            if m and src is not None:
                notes.append('No backup to compare %s with.' % name)
            continue
        if m and kept.get(name) != m.group(1) and name not in (marks or []):
            # DJI's own reader rewrites upgrade_info at every boot: a change without our lines is theirs
            notes.append('%s changed since the backup, without any tinkerglass line in it.' % name)
        if not m and name in kept:
            if where == 'new':
                problems.append('%s from the backup is missing' % name)
            else:   # an older version's backup in /data/local/tmp: anyone could have written it (review 2)
                notes.append('%s is missing, though the backup an older version left says it was there.' % name)
    for n in notes:
        _say(log, n)
    if problems:
        raise AnalogMenuError('after the removal: ' + '; '.join(problems) + '. Switch the goggles off and on, then '
                              'press Check, then End or Remove again. The copy of the two start files is on this PC in '
                              'ShramkoGogglesLink/analog-menu-backup.')
    if _backup_where(adb) == 'new':     # stock again and checked: our copies have done their job; Install takes new ones
        sh(adb, 'rm -f %s' % ' '.join(shq('%s/backup/%s' % (OUR_DIR, n)) for n in ('manifest.json',) + TRIGGER_FILES))
    _restore(adb, log)
    down = dji_down(adb, STOCK_WAIT_S)
    if down:
        why.append('%s within %d s' % (down_text(down), STOCK_WAIT_S))
        _note_power_off(adb, log)
    elif not why and power_off_due(adb):
        why.append('the goggles were not switched off since analog ended without giving everything back to DJI')
    return {'ok': True, 'state': 'not_installed', 'compared_with_backup': where == 'new', 'notes': notes, 'power_cycle': why}


def _boot(adb, log, fn, menu_only=False):
    if menu_only:
        _need_menu(adb)
    else:
        route(adb)      # turning the start off is never gated by the firmware (review M5)
    _permissive(adb, log, way_out=not menu_only)
    if tgd_status(adb) is None:
        raise AnalogMenuError('the analog menu is not installed on these goggles')
    fn()
    return status(adb)


def boot_never(adb, log=None):
    """The kill switch: stop the session and keep it off, at power-on too, until boot_on or boot_off."""
    def go():
        tgd(adb, 'stop')
        tgd_ok(adb, 'safe on')
    return _guard_exit(_boot, adb, log, go)


def boot_off(adb, log=None):
    """Do not start at power-on (starts only when started by hand)."""
    def go():
        tgd_ok(adb, 'disarm')
        st = tgd_status(adb)
        if st and st.get('disabled'):
            tgd_ok(adb, 'safe off')
    return _guard_exit(_boot, adb, log, go)


def boot_on(adb, log=None):
    """Start at power-on again. The start is what opens tinkerglass' USB mode, so the mode is closed first unless the
    person chose it with usb-on (an install that was cut off, or an older version's, may have left it on). The answer
    says what the next power-on does with it ('usb_text')."""
    def go():
        st = tgd_status(adb)
        if st and st.get('ram'):
            raise AnalogMenuError('a RAM try is running: switch the goggles off and on first')
        if ((st or {}).get('usb') or {}).get('enabled') is not False and not _usb_chosen(adb):
            _say(log, "tinkerglass' own USB mode was on, but not by usb-on of this version: turning it off first...")
            try:
                _usb_off(adb)
            except AnalogMenuError as e:
                raise AnalogMenuError("tinkerglass' own USB mode could not be turned off (%s), so its start at power-on "
                                      'was not switched on; nothing else was changed' % e) from None
        was = bool(st and st.get('disabled'))
        if was:
            tgd_ok(adb, 'safe off')
        try:
            tgd_ok(adb, 'arm')
        except AnalogMenuError:
            if was:
                tgd(adb, 'safe on')
            raise
    return _tell_usb(_guard_exit(_boot, adb, log, go, True), log)


def _usb_off(adb):
    """`tgd usb off`, confirmed by a second look at its status; else AnalogMenuError."""
    tgd_ok(adb, 'usb off')
    if ((tgd_status(adb) or {}).get('usb') or {}).get('enabled') is not False:
        raise AnalogMenuError('tgd does not report it as off')


def _usb_chosen(adb):
    """True when usb-on of this program switched the mode on (its word is in USB_SETTING). Read-only."""
    return sh(adb, 'cat %s 2>/dev/null' % shq(USB_SETTING)).strip() == 'on'


def _usb_remember(adb, log):
    """Write the person's choice into tgd's own file (usb-off and Remove take it away with everything else there)."""
    tmp = '%s.%s' % (USB_SETTING, uuid.uuid4().hex[:16])
    sh(adb, "umask 022; [ ! -L %s ] && [ ! -L %s ] && echo on > %s && mv %s %s; sync"
       % (shq(DATA_ROOT), shq(DATA_ROOT + '/state'), shq(tmp), shq(tmp), shq(USB_SETTING)))
    if not _usb_chosen(adb):
        _say(log, 'The choice could not be written down on the goggles: a later boot-on turns the USB mode off again.')


def usb_sentence(st):
    """What the next power-on does with tinkerglass' USB mode, from a tgd status, in one or two sentences."""
    usb = (st or {}).get('usb') or {}
    if usb.get('enabled') is False:
        return "tinkerglass' own USB mode is off: at the next power-on USB stays as DJI sets it."
    if usb.get('enabled') is not True:
        return "Whether tinkerglass' own USB mode comes on at the next power-on could not be read: run status."
    if usb_summary(st)['at_power_on']:
        return "tinkerglass' own USB mode comes on at the next power-on: %s. usb-off turns it off." % USB_OPENS
    return ("tinkerglass' own USB mode is allowed, but it comes on only with a start at power-on, and that is off now. "
            'After boot-on: %s. usb-off turns it off.' % USB_OPENS)


def _tell_usb(res, log):
    res['usb_text'] = usb_sentence(res.get('tgd'))
    _say(log, res['usb_text'])
    return res


def usb_mode(adb, on, log=None):
    """tinkerglass' own USB mode, from the next power-on (`tgd usb on|off`). With it on, a power-on start switches the
    goggles' USB to tinkerglass' layout (bcdDevice 0x0542: RNDIS and the SD card as DJI's stock mode, then its two
    control interfaces next to ADB), which its web app and Screen Cast use and Shramko Goggles Link stops on;
    through it any program on the PC may also write files on the goggles and run any command there as root, without
    pairing. Nothing but this call with `on` switches it on: install and boot-on turn it off. With it off, USB stays as
    DJI sets it; Analog stays in Select Aircraft either way. The USB of this power-on does not change."""
    def go():
        if on:
            tgd_ok(adb, 'usb on')
            _usb_remember(adb, log)
        else:
            _usb_off(adb)
    return _tell_usb(_guard_exit(_boot, adb, log, go, on), log)


def usb_summary(st):
    """{'now', 'at_power_on'} of tinkerglass' USB mode from a tgd status (None: not installed or unknown)."""
    if not st:
        return {'now': None, 'at_power_on': False}
    usb = st.get('usb') or {}
    return {'now': bool(usb.get('active')),
            'at_power_on': bool(usb.get('enabled')) and bool(st.get('armed')) and not st.get('disabled')
            and not st.get('ram')}


# ----------------------------------------------------------------------------------------------- pause and resume
def stock_services(adb):
    """{service: state} of STOCK_SERVICES from init (getprop init.svc.*). Read-only."""
    return {s: _prop(adb, 'init.svc.' + s) for s in STOCK_SERVICES}


def dji_down(adb, wait_s=0):
    """What does not run of DJI's three services, and RECEIVER when that still runs: [] when all is DJI's again. With wait_s
    it asks again for so long, and a service whose state cannot be read counts as down; without, only one that init calls
    stopped does. Read-only."""
    t0 = CLOCK()
    while True:
        down = [k for k, v in stock_services(adb).items()
                if (v != 'running' if wait_s else v in ('stopped', 'stopping', 'restarting'))]
        if re.search(r'^\d+( \d+)*\s*$', sh(adb, 'pidof ' + RECEIVER), re.M):
            down.append(RECEIVER)
        if not down or CLOCK() - t0 >= wait_s:
            return down
        SLEEP(1)


def down_text(down):
    """dji_down's list as a sentence without its end."""
    parts = []
    dji = [k for k in down if k != RECEIVER]
    if dji:
        parts.append("DJI's %s did not come back" % ' and '.join(dji))
    if RECEIVER in down:
        parts.append('the analog receiver (%s) did not end' % RECEIVER)
    return ' and '.join(parts)


def picture_killed(adb):
    """True when the analog service's log of this power-on says that a picture was killed. The file outlives a power-off, so
    one that was last written before the goggles were started does not count. Read-only."""
    log = shq(SERVICE_LOG)
    out = sh(adb, 'up=$(cut -d. -f1 /proc/uptime) && age=$(($(date +%%s) - $(stat -c %%Y %s))) && [ "$age" -lt "$up" ] && '
                  "grep -aqE '%s' %s && echo KILLED" % (log, KILLED, log))
    return out.strip().endswith('KILLED')


def off_and_on(why):
    return '%s. Switch the goggles off and on: that puts it right, and nothing of analog starts then' % '; '.join(why)


def stock_or_not(res):
    return off_and_on(res['power_cycle']) if res.get('power_cycle') else 'the goggles run stock'


def analog_mode(adb):
    """'1' when Analog is the choice in the analog mod's analog.conf, '0' when O4 is, None without the file. Read-only."""
    m = re.search(r'^mode=([01])\s*$', sh(adb, 'cat %s 2>/dev/null' % shq(ANALOG_CONF)), re.M)
    return m.group(1) if m else None


def o4_armed(adb):
    """True while the analog mod's `flying` file is there: an O4 aircraft was armed when it last looked. Read-only."""
    return sh(adb, '[ -e %s ] && echo FLYING' % shq(FLYING)).strip() == 'FLYING'


def nothing_ran(svc):
    """The answer of a pause that had nothing to stop. DJI's screen is promised only when its program runs."""
    return 'Nothing was running%s.' % (": the goggles already show DJI's own screen" if svc.get(STOCK_SERVICES[0]) == 'running'
                                       else '')


def pause(adb, log=None):
    """Stop the session of a Permanent install (`tgd stop`, never `safe on`): DJI's screen program and the O4 radio's
    service come back, and the Analog choice and the start at power-on stay. {'ok', 'was_running', 'state', 'stock'}.
    Refusal when nothing of ours is installed or it is the Temporary; NeedsPowerCycle when DJI's services are not both
    running STOCK_WAIT_S seconds after the stop (their properties are never set by hand)."""
    return _guard_exit(_pause, adb, log)


def _pause(adb, log):
    route(adb)          # any Goggles 3 firmware: pausing is a way out
    st = tgd_status(adb)
    if st is None or not st.get('installed'):
        raise Refusal('the analog menu is not installed on these goggles: there is nothing to pause; nothing was changed')
    if st.get('ram'):
        raise Refusal('the Temporary mode runs on these goggles: pause is for the Permanent one, End ends the Temporary; '
                      'nothing was changed')
    if not (st.get('session') or {}).get('running'):
        svc = stock_services(adb)
        _say(log, nothing_ran(svc))
        return {'ok': True, 'was_running': False, 'state': state_word(st), 'stock': svc}
    _say(log, 'Pausing: tinkerglass stops its apps and gives the screen back to DJI (up to 30 s)...')
    after, svc = _stop_session(adb, log, 'paused', was_running=True)
    _say(log, "Paused: DJI's screen and O4 run; the Analog choice and the start at power-on stay.")
    return {'ok': True, 'was_running': True, 'state': state_word(after), 'stock': svc}


def _stop_session(adb, log, what, **fields):
    """`tgd stop` (a running session already made SELinux permissive), then wait until init runs both of DJI's
    services again. (tgd status after, services). AnalogMenuError when the session still runs, NeedsPowerCycle when a
    service is not back within STOCK_WAIT_S; both carry `fields`."""
    r = tgd(adb, 'stop', timeout=90)
    after = tgd_status(adb)
    if after and (after.get('session') or {}).get('running'):
        raise AnalogMenuError('the tinkerglass session did not stop (%s): switch the goggles off and on'
                              % (r.get('error') or 'still running'), **fields)
    t0, svc = CLOCK(), stock_services(adb)
    while any(v != 'running' for v in svc.values()) and CLOCK() - t0 < STOCK_WAIT_S:
        SLEEP(1)
        svc = stock_services(adb)
    down = [k for k, v in svc.items() if v != 'running']
    killed = picture_killed(adb)
    if down or killed:
        _note_power_off(adb, log)
    if down:
        raise NeedsPowerCycle("%s, but DJI's %s did not come back within %d s: switch the goggles off and on "
                              '(analog starts again at power-on as before)' % (what, ' and '.join(down), STOCK_WAIT_S),
                              **fields)
    if killed:
        raise NeedsPowerCycle('%s, but the analog picture was killed, and the screen can still have the timing of analog. Do '
                              "not play a video from DJI's Album before you have switched the goggles off and on (analog "
                              'starts again at power-on as before)' % what, **fields)
    return after, svc


def resume(adb, log=None):
    """Start the session of a Permanent install again from this PC (`runcon dji_services tgd start --detach`) and wait
    for its health check. {'ok', 'was_running', 'state', 'mode_kept', 'session'}. Such a session lives in adbd's
    group: it ends when adbd restarts or sys.usb.config changes (the contract says so); the next power-on starts it
    as init's own again. Refusal when there is nothing to resume or it must not start now (o4_armed: the analog mod
    would give Analog up for O4 at its first start, mods/analog/view/service.c)."""
    return _guard_exit(_resume, adb, log)


def _resume(adb, log):
    _need_menu(adb)
    st = tgd_status(adb)
    word = state_word(st)
    if st is None or not st.get('installed'):
        raise Refusal('the analog menu is not installed on these goggles: there is nothing to resume; nothing was changed')
    if st.get('ram'):
        raise Refusal('the Temporary mode runs on these goggles: resume is for the Permanent one; nothing was changed')
    _refuse_not_ours(adb, st, None)         # never start a tinkerglass this package did not install (review 5)
    if (st.get('session') or {}).get('running'):
        _say(log, 'It already runs.')
        return {'ok': True, 'was_running': True, 'state': word, 'mode_kept': None, 'session': session_of(st)}
    if word == 'turned_off':
        raise Refusal('it is turned off (boot-never): boot-on turns it on again; nothing was changed')
    if word == 'firmware_changed':
        raise Refusal('the DJI firmware changed since the install: Remove, then Install; nothing was changed')
    if o4_armed(adb):
        raise Refusal('an O4 aircraft was armed when analog last looked: starting now would make the goggles forget '
                      'Analog; disarm it, then switch the goggles off and on; nothing was changed', code='o4_armed')
    mode = analog_mode(adb)
    _permissive(adb, log)
    _say(log, 'Starting tinkerglass from this PC...')
    r = tgd(adb, 'start --detach', binary='runcon %s %s' % (SESSION_DOMAIN, TGD))
    if not r.get('ok'):
        raise AnalogMenuError('analog could not be started from this PC (%s): switch the goggles off and on, then run status'
                              % (r.get('error') or 'tgd failed'))
    st = _wait_healthy(adb, log, HEALTH_S + UI_SETTLE_S + 25)
    kept = None if mode is None else analog_mode(adb) == mode
    if is_healthy(st):
        _say(log, 'Running again: Analog is in Select Aircraft.')
        return {'ok': True, 'was_running': False, 'state': state_word(st), 'mode_kept': kept, 'session': session_of(st)}
    lost = '' if kept is not False else (' tinkerglass gave Analog up: at the next power-on the goggles start with '
                                         "DJI's O4; pick Analog again in Select Aircraft.")
    _say(log, 'It did not become healthy: stopping it again (review 7)...')
    _stop_session(adb, log, 'it did not become healthy and was stopped', mode_kept=kept, was_running=False)
    raise AnalogMenuError("it did not become healthy within %d s and was stopped: DJI's screen and O4 run; switch the "
                          'goggles off and on to start it as at every power-on.%s' % (HEALTH_S + UI_SETTLE_S + 25, lost),
                          mode_kept=kept, was_running=False)


# ----------------------------------------------------------------------------------------------- connect and CLI
def default_service_mode():
    """The program's own way into service mode, as `fn(adb)`, or None where it is not there (a test, the Mac).

    On Windows it is shramko_goggles_link.reach_service_mode: the same DUML enable the picture path sends, which
    lasts until the goggles are switched off. Its Fatal comes back as AnalogMenuError with the same text."""
    try:
        import shramko_goggles_link as sl
    except Exception:  # noqa: BLE001 - no program around this module: no service-mode path
        return None
    reach = getattr(sl, 'reach_service_mode', None)
    fatal = getattr(sl, 'Fatal', None)
    if reach is None or fatal is None:
        return None

    def go(adb):
        try:
            reach(adb)
        except fatal as e:
            raise AnalogMenuError(str(e)) from None
    return go


def connect(adb_path=None, serial=None, log=print, enable_service_mode=None):
    """An Adb pinned to the Goggles 3. When tinkerglass' USB mode is on, adb is there without a DUML enable and the
    plain adb is used; the service-mode path is never called then. Otherwise `enable_service_mode(adb)` (the
    program's own service-mode path, default_service_mode()) is called once when adb sees nothing."""
    try:
        a = deploy_goggles3.Adb(deploy_goggles3.find_adb(adb_path, log=log), serial)
        if serial is None and not a.find_goggles() and not tinkerglass_guard.present(log=log):
            if enable_service_mode is not None:
                enable_service_mode(a)
                a.find_goggles()
        if not a.serial and serial is None:
            raise AnalogMenuError('adb does not see the goggles: switch them on, connect the USB cable and try again')
        return a
    except AnalogMenuError:
        raise
    except SystemExit as e:         # no adb, or the named one does not run: before anything was changed
        raise Refusal(str(e.code)) from None


COMMANDS = ('route', 'status', 'backup', 'install', 'try', 'uninstall', 'boot-off', 'boot-on', 'boot-never', 'usb-off',
            'usb-on', 'pause', 'resume')
NEEDS_RISK = ('backup', 'install', 'try', 'uninstall', 'boot-off', 'boot-on', 'boot-never', 'usb-off', 'usb-on', 'pause',
              'resume')
RC_REFUSED, RC_POWER_CYCLE = 3, 5       # analog_cli.py reads these: refused (nothing changed), needs a power-off and on


def build_parser():
    ap = argparse.ArgumentParser(prog='python -m orchestrator.analog_menu', description=__doc__.split('\n')[0])
    ap.add_argument('command', choices=COMMANDS)
    ap.add_argument('--zip', help='the pinned tinkerglass bundle (default: the one that came with the program)')
    ap.add_argument('--backup-dir', help='where the backup of the goggles state goes on this PC')
    ap.add_argument('--serial')
    ap.add_argument('--transport', type=int, help='adb transport id: with two goggles connected, whose serials are equal')
    ap.add_argument('--adb')
    ap.add_argument('--accept-risk', action='store_true',
                    help='you have read docs/analog-menu.md: this writes to the goggles')
    return ap


def main(argv=None, connect_fn=None, out=print, err=None):
    """`err` gets the sentence of a failure instead of `out`: analog_cli.py says it only with the word to wait in front of it."""
    ap = build_parser()
    a = ap.parse_args(argv)
    if a.command in NEEDS_RISK and not a.accept_risk:
        ap.error('%s changes the goggles: add --accept-risk after reading docs/analog-menu.md' % a.command)
    try:
        if connect_fn is None:
            adb = connect(a.adb, a.serial, out, enable_service_mode=default_service_mode())
        else:
            adb = connect_fn(a.adb, a.serial, out)
        if a.transport is not None:     # every later command goes to this one device, whatever its serial is
            adb.transport = str(a.transport)
        c = a.command
        if c == 'route':
            res = route(adb)
        elif c == 'status':
            res = status(adb, a.zip)
        elif c == 'pause':
            res = pause(adb, out)
        elif c == 'resume':
            res = resume(adb, out)
        elif c == 'backup':
            res = backup(adb, a.backup_dir or default_backup_dir(), out)
        elif c == 'install':
            res = install(adb, a.zip, True, a.backup_dir, out)
        elif c == 'try':
            res = try_ram(adb, a.zip, out)
        elif c == 'uninstall':
            res = uninstall(adb, out, a.zip)
        elif c in ('usb-off', 'usb-on'):
            res = usb_mode(adb, c == 'usb-on', out)
        else:
            res = {'boot-off': boot_off, 'boot-on': boot_on, 'boot-never': boot_never}[c](adb, out)
    except AnalogMenuError as e:
        fields = dict(e.fields)
        if isinstance(e, Refusal):
            fields['code'] = e.code
        if fields:      # the line before the sentence: analog_cli.py puts these into its result
            out(json.dumps({'menu_fields': fields}, default=str))
        (err or out)(str(e))
        return RC_REFUSED if isinstance(e, Refusal) else RC_POWER_CYCLE if isinstance(e, NeedsPowerCycle) else 1
    out(json.dumps(res, indent=1, default=str))
    return 0


if __name__ == '__main__':
    sys.exit(main())
