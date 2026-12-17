# SPDX-License-Identifier: AGPL-3.0-or-later
"""Analog in the goggles' own menu: installs, manages and removes tinkerglass' analog mod on DJI Goggles 3
with firmware 01.00.1600 (ANALOG becomes one more aircraft in the stock Select Aircraft menu).

tinkerglass (https://github.com/tinkerglass-org/tinkerglass, AGPL-3.0-or-later, by Zuim; the analog mod by MacieGx;
based on toolya https://toolya.dev and natartos by grom-labs) is installed from the unmodified bundle pinned in
goggles-mods/dist-tinkerglass/. This module ports the host side of upstream's install (host/core/src/plan.ts,
install.ts, tgd.ts, bundle.ts at commit f5042f0); every write on the goggles goes through tinkerglass' own `tgd`
(it writes /vendor/tinkerglass, /data/tinkerglass and the two trigger files in /cache/upgrade_test), plus our backup
dir and the copy of tgd in /data/local/tmp. It never writes /system, never touches this program's own receiver in
/vendor, never reboots and never sets a property itself. Every adb shell string starts with `ulimit -c 0; `.

Firmware routes: 10.00.67.17 / 38460 (01.00.1600) -> 'menu'; incremental 32055 (01.00.1400) -> 'pc' (the analog is run
from this PC; not this module's job); anything else 'unsupported'. install, try and boot-on need 'menu'; status,
uninstall, boot-off and boot-never work on any Goggles 3 firmware (the way out is never gated). install runs only on
goggles with nothing of tinkerglass on them. Public functions raise AnalogMenuError with one plain sentence and
nothing else.

    python -m orchestrator.analog_menu {route,status,backup,install,try,uninstall,boot-off,boot-on,boot-never} ...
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

import deploy_goggles3  # noqa: E402
import tinkerglass_guard  # noqa: E402
from _paths import resource_path  # noqa: E402

PINNED_ZIP = 'tinkerglass-0.3.0-dev-f5042f0.zip'
PINNED_SHA256 = 'd1f2f30648288a326166c221151be9229c0285ba0a90d32162fd8094b274b454'
MENU_FW = ('10.00.67.17', '38460')            # ro.dji.build.version, ro.build.version.incremental of 01.00.1600
PC_FW = {'32055': '01.00.1400'}               # incremental -> firmware where the analog is run from the PC
FIRMWARE_MENU = '01.00.1600'
RELEASES_URL = 'https://github.com/AndriiShramko/shramko-analog-fpv-link/releases'

# contract/device.json of the pinned tinkerglass
PLATFORM = 'zv902'
SDK = '1.1.0'
INDEX_FORMAT = 1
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
OUR_DIR = LOCAL_TMP + '/shramko-analog-menu'
HEALTH_S = 35
CORE_ORDER = ['core.display', 'core.menu']
NO_TGD = 'TG_NO_TGD'

ULIMIT = 'ulimit -c 0; '
SLEEP = time.sleep
CLOCK = time.monotonic


class AnalogMenuError(Exception):
    """One plain sentence for the user."""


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
    except Exception as e:  # noqa: BLE001
        raise AnalogMenuError('%s: %s' % (type(e).__name__, e)) from None


# ----------------------------------------------------------------------------------------------- route
def route(adb):
    """{'route': 'menu'|'pc'|'unsupported', 'firmware', 'build', 'incremental'}; Goggles 3 only (else AnalogMenuError)."""
    model = _prop(adb, 'ro.product.device')
    if model != deploy_goggles3.GOGGLES3_PRODUCT:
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


def plan(bundle, mods=('analog',), firmware=FIRMWARE_MENU, boot_start=True):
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


def plan_full(bundle, mods=('analog',), firmware=FIRMWARE_MENU, boot_start=True):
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


def tgd(adb, args, binary=TGD, timeout=90):
    """`<binary> <args>`; the one JSON line it prints. {'ok': False, 'error': ...} when there is none."""
    out = sh(adb, '%s %s 2>&1' % (binary, args), timeout=timeout)
    j = _json_line(out)
    name = args.split(' ')[0]
    if j is None:
        return {'ok': False, 'error': 'tgd %s: no answer (%s)' % (name, out.strip()[-200:] or 'empty')}
    return j


def tgd_ok(adb, args, binary=TGD, timeout=90):
    r = tgd(adb, args, binary, timeout)
    if not r.get('ok'):
        raise AnalogMenuError(str(r.get('error', 'tgd failed')))
    return r


def tgd_status(adb):
    """The tgd status JSON, or None when tinkerglass is not installed."""
    out = sh(adb, 'if [ -x %s ]; then %s status 2>&1; else echo %s; fi' % (shq(TGD), shq(TGD), NO_TGD))
    if NO_TGD in out:
        return None
    j = _json_line(out)
    if j is None or not j.get('ok'):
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
    roots = (VENDOR_ROOT, DATA_ROOT, LEGACY_DATA_ROOT)
    out = sh(adb, 'for p in %s; do [ -e "$p" ] && echo "$p"; done' % ' '.join(shq(r) for r in roots))
    left = [ln.strip() for ln in out.splitlines() if ln.strip() in roots]
    return left + ['%s/%s' % (CACHE_DIR, n) for n in (trigger_marks(adb) or [])]


def _status(adb):
    try:
        st = tgd_status(adb)
    except AnalogMenuError as e:      # its tgd answers nothing usable: Remove still works, with the bundle's own tgd
        return {'state': 'unknown', 'tgd': None, 'left': [], 'error': str(e)}
    left = [] if st else leftovers(adb)
    return {'state': 'leftovers' if left else state_word(st), 'tgd': st, 'left': left}


def status(adb):
    """{'state': plain word, 'tgd': raw JSON or None, 'left': [paths]}; read-only, on any Goggles 3 firmware.
    'leftovers': nothing runs or starts, but folders or a start line of an earlier tinkerglass are there (Remove
    clears them); 'unknown': its tgd gave no usable status (Remove clears it with the bundle's tgd)."""
    return _guard_exit(_status, adb)


# ----------------------------------------------------------------------------------------------- SELinux (existing helpers)
def _permissive(adb, log):
    def note(line):     # the picture path's words for a state it would set back; here it stays until power-off
        if 'set back to enforcing when this run ends' in str(line):
            line = '      SELinux is already permissive (switched since the goggles were powered on).'
        if log:
            log(line)
    ok = deploy_goggles3.selinux_permissive(adb, log=note)
    if not ok:
        raise AnalogMenuError('SELinux could not be switched to permissive on these goggles; nothing was changed')


def _restore(adb, log):
    """No write: like tinkerglass' own host, SELinux stays permissive until the goggles are switched off (the picture
    path's restore_enforcing expects its watchdog and would print its RECOVERY text here, which does not apply)."""
    _say(log, 'SELinux stays permissive until the goggles are switched off; switching them off and on sets it back.')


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
    gdir = OUR_DIR + '/backup'
    sh(adb, 'mkdir -p %s' % shq(gdir))
    state = ['## ls -la %s' % CACHE_DIR, sh(adb, 'ls -la %s 2>&1' % CACHE_DIR),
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
    return str(Path(resource_path('goggles-mods/dist-tinkerglass')) / PINNED_ZIP)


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
    bundle = verify_bundle(zip_path or default_zip())
    p = _plan(bundle, ('analog',), FIRMWARE_MENU, arm)
    _permissive(adb, log)
    before = tgd_status(adb)
    if before is not None:      # a RAM try, an install of ours or the user's own tinkerglass (review M1)
        raise AnalogMenuError('tinkerglass is already on these goggles (%s): End or Remove it first; nothing was changed'
                              % state_word(before))
    left = leftovers(adb)
    if left:
        raise AnalogMenuError('an earlier tinkerglass left %s on these goggles: Remove clears it; nothing was changed'
                              % ', '.join(left))
    pc_dir = backup_dir or default_backup_dir()
    backup(adb, pc_dir, log)
    notes = ['A copy of the two start files is on this PC in %s.' % pc_dir]
    stage = '%s/%s' % (UPLOADS, uuid.uuid4())
    root, uploads = shq(DATA_ROOT), shq(UPLOADS)
    _make_stage(adb, root, uploads, stage)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            _say(log, 'Uploading %d files...' % len(p['files']))
            _upload(adb, stage, p, tmp)
        _say(log, 'Installing (atomic swap)...')
        commit = tgd_ok(adb, 'commit %s' % shq(stage), binary='%s/files/bin/tgd' % stage)
    except BaseException:
        sh(adb, '[ ! -L %s ] && [ ! -L %s ] && rm -rf %s' % (root, uploads, shq(stage)))
        raise
    iid = commit.get('install_id')
    if not isinstance(iid, str) or not re.fullmatch(r'[0-9a-f]{32}', iid):
        raise AnalogMenuError('tinkerglass was committed but returned no install id; it was not started')
    receipt = '%s %s' % (shq(p['dir']), shq(iid))
    _say(log, 'Starting...')
    tgd_ok(adb, 'start --detach', binary='runcon %s %s' % (SESSION_DOMAIN, TGD))
    st = _wait_healthy(adb, log)
    if is_healthy(st):
        r = tgd(adb, 'settle %s %s' % (receipt, 'arm' if arm else 'disarm'))
        want = 'armed' if arm else 'off'
        if not r.get('ok') or r.get('boot') != want:
            raise AnalogMenuError('tinkerglass started well but was not settled: %s' % (r.get('error') or 'boot setting not confirmed'))
        # tinkerglass' USB mode is on by default; with it on, any program on the PC may write or delete files on the
        # goggles through its link (WriteFile: all but /system and /vendor, no pairing), /cache/upgrade_test included.
        # Off until the user asks for it with usb-on. A boot start is the only thing that enters it, so this power-on
        # never had it.
        u = tgd(adb, 'usb off')
        if not u.get('ok'):
            why = u.get('error') or 'no answer'
            if arm:     # the mode comes only with a start at power-on: without that start the link stays closed
                try:
                    tgd_ok(adb, 'disarm')
                except Exception as e:  # noqa: BLE001 - one sentence either way
                    raise AnalogMenuError("installed and running, but tinkerglass' own USB mode could not be turned "
                                          'off (%s), nor its start at power-on (%s): run usb-off before the next '
                                          'power-on' % (why, e)) from None
                raise AnalogMenuError("installed and running, but tinkerglass' own USB mode could not be turned off "
                                      '(%s), so it no longer starts at power-on: run usb-off, then boot-on' % why)
            raise AnalogMenuError("installed and running, but tinkerglass' own USB mode could not be turned off (%s): "
                                  'run usb-off before boot-on' % why)
        _say(log, 'Installed and running; it %s at power-on; its own USB mode is off.'
             % ('starts' if arm else 'does not start'))
        return {'ok': True, 'dir': p['dir'], 'state': state_word(tgd_status(adb)), 'backup': pc_dir, 'notes': notes}
    _say(log, 'It did not become healthy; taking it back...')
    try:
        _uninstall(adb, log)        # the same removal as Remove, with its checks (only clean goggles get here)
    except AnalogMenuError as e:
        raise AnalogMenuError('the analog menu did not start healthy, and taking it back failed (%s): press Check, then '
                              'Remove' % e) from None
    raise AnalogMenuError('the analog menu did not start healthy on the goggles and was taken back; they run stock')


def try_ram(adb, zip_path=None, log=None):
    """Temporary on 01.00.1600: tinkerglass with analog in a RAM disk (tmpfs) over /vendor/tinkerglass, started from
    this PC. No boot start: after power-off nothing of it runs again. Returns {'ok': True, 'dir', 'state'}."""
    return _guard_exit(_try, adb, zip_path, log)


def _try(adb, zip_path, log):
    _need_menu(adb)
    bundle = verify_bundle(zip_path or default_zip())
    p = _plan(bundle, ('analog',), FIRMWARE_MENU, False)
    _permissive(adb, log)
    before = tgd_status(adb)
    if before and not before.get('ram'):
        raise AnalogMenuError('Permanent is installed on these goggles: use it, or Remove it first; nothing was changed')
    if before is None:
        marks = trigger_marks(adb)
        if marks:
            raise AnalogMenuError('%s still holds a tinkerglass start: Remove it first; nothing was changed' % ', '.join(marks))
        if tinkerglass_guard.present():     # a removed one whose USB mode still runs until power-off
            raise AnalogMenuError("tinkerglass' USB mode still runs on these goggles: switch them off and on first; "
                                  'nothing was changed')
    if before and (before.get('session') or {}).get('running'):
        _say(log, 'Stopping the running tinkerglass session...')
        tgd_ok(adb, 'stop')
    stage = '%s/%s' % (UPLOADS, uuid.uuid4())
    root, uploads = shq(DATA_ROOT), shq(UPLOADS)
    _make_stage(adb, root, uploads, stage)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            _say(log, 'Uploading %d files...' % len(p['files']))
            _upload(adb, stage, p, tmp)
        _say(log, "Loading it into the goggles' memory...")
        commit = tgd_ok(adb, 'commit %s --ram' % shq(stage), binary='%s/files/bin/tgd' % stage)
    except BaseException:
        sh(adb, '[ ! -L %s ] && [ ! -L %s ] && rm -rf %s' % (root, uploads, shq(stage)))
        raise
    if not commit.get('ram'):
        _uninstall(adb, log)
        raise AnalogMenuError('tinkerglass did not confirm the RAM install; it was not started and was taken back')
    _say(log, 'Starting...')
    tgd_ok(adb, 'start --detach', binary='runcon %s %s' % (SESSION_DOMAIN, TGD))
    st = _wait_healthy(adb, log)
    if is_healthy(st):
        _say(log, 'Running until the goggles are switched off: pick ANALOG in Status > Switch.')
        return {'ok': True, 'dir': p['dir'], 'state': state_word(tgd_status(adb))}
    _say(log, 'It did not become healthy; ending it...')
    _uninstall(adb, log)
    raise AnalogMenuError('the temporary analog did not start healthy and was ended; the goggles run stock')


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
def uninstall(adb, log=None):
    """Remove tinkerglass with its own tgd, run from a copy outside /vendor; verify; set SELinux back."""
    return _guard_exit(_uninstall, adb, log)


def _read_manifest(adb):
    out = sh(adb, 'cat %s/backup/manifest.json 2>/dev/null' % shq(OUR_DIR))
    try:
        return json.loads(out)
    except ValueError:
        return None


def _uninstall(adb, log):
    route(adb)          # any Goggles 3 firmware: the way out is never gated (review M5)
    _permissive(adb, log)
    notes = []
    try:
        st, broken = tgd_status(adb), False
    except AnalogMenuError:
        st, broken = None, True     # its tgd answers nothing usable: the pinned bundle's tgd removes it
    src = None
    if st:
        src = TGD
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
        copy = '%s/tinkerglass-tgd.%s' % (LOCAL_TMP, uuid.uuid4().hex[:16])
        try:
            if src is None:     # its tgd is gone (RAM disk) or broken: the pinned bundle's tgd clears what is left,
                # its start lines in the trigger files too (tgd uninstall always runs boot_trigger_remove)
                _say(log, 'Clearing what is left: %s' % ', '.join(left))
                with tempfile.TemporaryDirectory() as tmp:
                    local = Path(tmp) / 'tgd'
                    local.write_bytes(verify_bundle(default_zip())['files']['bin/tgd'])
                    adb.push(str(local), copy)
                sh(adb, 'chmod 755 %s' % shq(copy))
                src = copy
            else:
                sh(adb, 'cp %s %s && chmod 755 %s' % (shq(src), shq(copy), shq(copy)))
            _say(log, 'Removing tinkerglass...')
            r = tgd_ok(adb, 'uninstall --purge', binary=shq(copy))     # settings too: back to the backup state
        finally:
            sh(adb, 'rm -f %s/tinkerglass-tgd.*' % LOCAL_TMP)      # only this module's copies of tgd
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
    man = _read_manifest(adb)
    kept = {os.path.basename(e['path']): e['sha256_goggles'] for e in (man or {}).get('files', [])}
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
            problems.append('%s from the backup is missing' % name)
    for n in notes:
        _say(log, n)
    if problems:
        raise AnalogMenuError('after the removal: ' + '; '.join(problems) + '. Switch the goggles off and on, then '
                              'press Check, then End or Remove again. The copy of the two start files is on this PC in '
                              'ShramkoGogglesLink/analog-menu-backup.')
    _restore(adb, log)
    return {'ok': True, 'state': 'not_installed', 'compared_with_backup': man is not None, 'notes': notes}


def _boot(adb, log, fn, menu_only=False):
    if menu_only:
        _need_menu(adb)
    else:
        route(adb)      # turning the start off is never gated by the firmware (review M5)
    _permissive(adb, log)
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
    """Start at power-on again."""
    def go():
        st = tgd_status(adb)
        if st and st.get('ram'):
            raise AnalogMenuError('a RAM try is running: switch the goggles off and on first')
        was = bool(st and st.get('disabled'))
        if was:
            tgd_ok(adb, 'safe off')
        try:
            tgd_ok(adb, 'arm')
        except AnalogMenuError:
            if was:
                tgd(adb, 'safe on')
            raise
    return _guard_exit(_boot, adb, log, go, True)


def usb_mode(adb, on, log=None):
    """tinkerglass' own USB mode, from the next power-on (`tgd usb on|off`). With it on, a power-on start switches the
    goggles' USB to tinkerglass' layout (bcdDevice 0x0540, its control and video interfaces next to ADB), which its web
    app and PC Display use and Shramko Goggles Link stops on; through it any program on the PC may also write files on
    the goggles. Install leaves it off. With it off, USB stays as DJI sets it; ANALOG stays in
    Select Aircraft either way. The USB of this power-on does not change."""
    def go():
        tgd_ok(adb, 'usb %s' % ('on' if on else 'off'))
    return _guard_exit(_boot, adb, log, go, on)


def usb_summary(st):
    """{'now', 'at_power_on'} of tinkerglass' USB mode from a tgd status (None: not installed or unknown)."""
    if not st:
        return {'now': None, 'at_power_on': False}
    usb = st.get('usb') or {}
    return {'now': bool(usb.get('active')),
            'at_power_on': bool(usb.get('enabled')) and bool(st.get('armed')) and not st.get('disabled')
            and not st.get('ram')}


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
    except SystemExit as e:
        raise AnalogMenuError(str(e.code)) from None


COMMANDS = ('route', 'status', 'backup', 'install', 'try', 'uninstall', 'boot-off', 'boot-on', 'boot-never', 'usb-off',
            'usb-on')
NEEDS_RISK = ('backup', 'install', 'try', 'uninstall', 'boot-off', 'boot-on', 'boot-never', 'usb-off', 'usb-on')


def build_parser():
    ap = argparse.ArgumentParser(prog='python -m orchestrator.analog_menu', description=__doc__.split('\n')[0])
    ap.add_argument('command', choices=COMMANDS)
    ap.add_argument('--zip', help='the pinned tinkerglass bundle (default: the one that came with the program)')
    ap.add_argument('--backup-dir', help='where the backup of the goggles state goes on this PC')
    ap.add_argument('--serial')
    ap.add_argument('--adb')
    ap.add_argument('--accept-risk', action='store_true',
                    help='you have read docs/analog-menu.md: this writes to the goggles')
    return ap


def main(argv=None, connect_fn=None, out=print):
    ap = build_parser()
    a = ap.parse_args(argv)
    if a.command in NEEDS_RISK and not a.accept_risk:
        ap.error('%s changes the goggles: add --accept-risk after reading docs/analog-menu.md' % a.command)
    try:
        if connect_fn is None:
            adb = connect(a.adb, a.serial, out, enable_service_mode=default_service_mode())
        else:
            adb = connect_fn(a.adb, a.serial, out)
        c = a.command
        if c == 'route':
            res = route(adb)
        elif c == 'status':
            res = status(adb)
        elif c == 'backup':
            res = backup(adb, a.backup_dir or default_backup_dir(), out)
        elif c == 'install':
            res = install(adb, a.zip, True, a.backup_dir, out)
        elif c == 'try':
            res = try_ram(adb, a.zip, out)
        elif c == 'uninstall':
            res = uninstall(adb, out)
        elif c in ('usb-off', 'usb-on'):
            res = usb_mode(adb, c == 'usb-on', out)
        else:
            res = {'boot-off': boot_off, 'boot-on': boot_on, 'boot-never': boot_never}[c](adb, out)
    except AnalogMenuError as e:
        out(str(e))
        return 1
    out(json.dumps(res, indent=1, default=str))
    return 0


if __name__ == '__main__':
    sys.exit(main())
