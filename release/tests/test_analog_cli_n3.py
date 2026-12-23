# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks of release/v0.6.0/models/n3/analog_cli_n3.py (no goggles). Every way out prints one JSON line;
a refusal writes nothing to the goggles. A stateful fake adb (a python script behind a .cmd) stands in for the N3:
it tracks which paths exist, whether our daemon / preloaded UI / radio hook are live, and any foreign /vendor
install, so pause/resume/end and the "ours is live" detection can be exercised.

The N3 module ships a volatile Try plus pause/resume; permanent (reboot-surviving) Analog is NOT shipped
(install/remove/boot-off/boot-on refuse and change nothing). The destructive /blackbox log cleaner that upstream
AnalG3N shipped is removed from the payload (see test_no_log_cleaner_in_payload).

Run: python -X utf8 -m pytest -q release/tests/test_analog_cli_n3.py
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[1] / 'v0.6.0' / 'models' / 'n3'
CLI = PKG / 'analog_cli_n3.py'
MENU_DIR = PKG / 'source' / 'mods' / 'mods' / 'analog-menu'

# Stateful fake adb. Device state lives in $FAKE_ADB_STATE: present.txt (one path per line) plus pseudo-markers
# __daemon__ and __ui__. $FAKE_PRESET seeds present.txt once; $FAKE_FOREIGN lists /vendor markers that "exist".
FAKE_ADB = r'''
import os, sys

state = os.environ.get('FAKE_ADB_STATE', '.')
pf = os.path.join(state, 'present.txt')
present = set()
if os.path.exists(pf):
    present = set(x for x in open(pf, encoding='utf-8').read().split('\n') if x)
elif os.environ.get('FAKE_PRESET'):
    present = set(x for x in os.environ['FAKE_PRESET'].split(',') if x)
if not os.path.exists(pf):                        # persist the seed now, so every later invocation shares it
    open(pf, 'w', encoding='utf-8').write('\n'.join(sorted(present)))
foreign = set(x for x in (os.environ.get('FAKE_FOREIGN') or '').split(',') if x)

def save():
    open(pf, 'w', encoding='utf-8').write('\n'.join(sorted(present)))

log = os.environ.get('FAKE_ADB_LOG')
a = sys.argv[1:]
if log:
    open(log, 'a', encoding='utf-8').write(' '.join(a) + '\n')

if a[:1] == ['devices']:
    print('List of devices attached')
    if not os.environ.get('FAKE_ADB_EMPTY'):
        for i in range(int(os.environ.get('FAKE_ADB_NDEV', '1'))):
            print('FAKE%d\tdevice' % (i + 1))
    sys.exit(0)
if a[:1] == ['-s'] and len(a) >= 3 and a[2] == 'push':
    present.add(a[4]); save(); sys.exit(0)
if a[:1] == ['-s'] and len(a) >= 4 and a[2] == 'shell':
    c = a[3]
    if 'getprop ro.build.product' in c:
        print(os.environ.get('FAKE_PRODUCT_BUILD', 'e3t_zv300')); sys.exit(0)
    if 'getprop ro.product.device' in c:
        print(os.environ.get('FAKE_PRODUCT_DEVICE', 'zv300')); sys.exit(0)
    if c.strip().endswith('getprop'):
        print('[ro.build.version.incremental]: [%s]' % os.environ.get('FAKE_FW', '01.00.0900')); sys.exit(0)
    if c.strip().endswith(' id') or c.strip() == 'id':
        uid = os.environ.get('FAKE_UID', '0')
        print('uid=%s(x) gid=%s(x) context=u:r:su:s0' % (uid, uid)); sys.exit(0)
    if '__UI__' in c and '/proc' in c:                       # detect_ours: our preloaded dji_glasses
        if '__ui__' in present:
            print('__UI__')
        sys.exit(0)
    if 'ps -A' in c:                                         # detect_ours: the SDR daemon (grep uses [s]2_sdr_daemon)
        if '__daemon__' in present:
            print('u0_a0 1234 1 0 0 0 S s2_sdr_daemon')
        sys.exit(0)
    if '[ -e ' in c and 'echo __Y__' in c:                   # path_exists
        path = c.split('[ -e ', 1)[1].split(' ]', 1)[0].strip()
        print('__Y__' if (path in present or path in foreign) else '__N__')
        sys.exit(0)
    # --- mutations ---
    if 's2_sdr_daemon --daemon' in c:                        # start_engine: daemon up + radio marker written
        present.add('__daemon__'); present.add('/data/local/tmp/odji/analog-on'); save(); sys.exit(0)
    if 'dji_glasses -g -f' in c and 'LD_PRELOAD=' in c:      # start_engine: our UI preloaded
        present.add('__ui__'); save(); sys.exit(0)
    if 'pkill -x s2_sdr_daemon' in c:                        # stop: daemon down
        present.discard('__daemon__')
    if 's2_rf_switch.sh' in c and 'revert' in c:             # radio reverted to stock
        present.discard('/data/local/tmp/odji/analog-on')
    if 'pkill -x dji_glasses' in c and 'dji_glasses -g -f' not in c:   # stock UI restored
        present.discard('__ui__')
    if 'rm -f /data/local/tmp/odji/analog-on' in c:
        present.discard('/data/local/tmp/odji/analog-on')
    if 'rm -rf /data/local/tmp/odji' in c:                   # remove_try_payload: whole staged tree gone
        for p in list(present):
            if p.startswith('/data/local/tmp/odji') or p.startswith('/data/local/tmp/o'):
                present.discard(p)
    if 'rm -f /data/local/tmp/s2_usb3_ctl' in c:
        for p in ('/data/local/tmp/s2_usb3_ctl', '/data/local/tmp/s2_sdr_daemon', '/data/local/tmp/die_probe'):
            present.discard(p)
    if 'touch /data/local/tmp/odji/menu-inject-on' in c:
        present.add('/data/local/tmp/odji/menu-inject-on')
    save(); sys.exit(0)
sys.exit(0)
'''


@pytest.fixture
def adb(tmp_path):
    py = tmp_path / 'fake_adb.py'
    py.write_text(FAKE_ADB, encoding='utf-8')
    cmd = tmp_path / 'adb.cmd'
    cmd.write_text('@"%s" -X utf8 -I "%s" %%*\n' % (sys.executable, py), encoding='ascii')
    return cmd


def _source_only(tmp):
    """A copy of the module without the shipped bin/ (and without its SHA256SUMS lines): the package as an owner who
    builds it from source starts with. Most tests run on it, so they see payload_not_built where no payload is made."""
    mod = tmp / 'n3src'
    if not mod.is_dir():
        shutil.copytree(PKG, mod, ignore=shutil.ignore_patterns('runs', '__pycache__', 'bin'))
        sums = mod / 'SHA256SUMS.txt'
        keep = [ln for ln in sums.read_bytes().decode('utf-8').splitlines(True) if ' *bin/' not in ln]
        sums.write_bytes(''.join(keep).encode('utf-8'))
    return mod


def _run(args, adb, tmp, env_extra=None):
    return _run_mod(_source_only(tmp), args, adb, tmp, env_extra)


def _run_mod(mod, args, adb, tmp, env_extra=None):
    env = dict(os.environ)
    env['FAKE_ADB_LOG'] = str(tmp / 'adb.log')
    env['FAKE_ADB_STATE'] = str(tmp)
    if env_extra:
        env.update(env_extra)
    r = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(mod / 'analog_cli_n3.py'), *args,
                        '--adb', str(adb), '--lock', str(tmp / 'lock'), '--out', str(tmp / 'run'), '--json'],
                       capture_output=True, text=True, timeout=90, env=env)
    return r.returncode, json.loads(r.stdout.strip().splitlines()[-1])


def log_lines(tmp_path):
    p = tmp_path / 'adb.log'
    return p.read_text(encoding='utf-8').splitlines() if p.exists() else []


def clear_log(tmp_path):
    p = tmp_path / 'adb.log'
    if p.exists():
        p.unlink()


def writes_in(lines):
    """Any on-device write command in the adb log (push, mkdir, chmod, daemon start, setprop, pkill, revert, rm)."""
    bad = ('push', 'mkdir -p /data', 'chmod', 'nohup', 'setprop', 'pkill', 'killall', 's2_rf_switch.sh revert',
           'touch', 'rm -f', 'rm -rf')
    return [ln for ln in lines if any(w in ln for w in bad)]


# Device paths that, once present, make staged_on_device() true (matches DEVICE_STAGE in the module).
STAGED = ('/data/local/tmp/s2_sdr_daemon', '/data/local/tmp/odji/s2_rf_switch.sh',
          '/data/local/tmp/odji/libodji_loader.so', '/data/local/tmp/odji/mods/mod_display_hook.so')


def _make_built(tmp_path):
    """A fake built payload under a copied module's bin/, so try/status see a complete payload to push. Every bin/
    file is pinned in the copy's SHA256SUMS.txt (a real release ships bin/ pinned; unpinned_bin() refuses otherwise)."""
    import hashlib
    mod = tmp_path / 'n3built'
    shutil.copytree(PKG, mod, ignore=shutil.ignore_patterns('runs', '__pycache__', 'bin'))
    sums0 = mod / 'SHA256SUMS.txt'                   # drop the shipped bin/ lines; the fakes are pinned below
    sums0.write_bytes(''.join(ln for ln in sums0.read_bytes().decode('utf-8').splitlines(True)
                              if ' *bin/' not in ln).encode('utf-8'))
    b = mod / 'bin'
    (b / 'mods').mkdir(parents=True)
    for n in ('s2_usb3_ctl', 's2_sdr_daemon', 'die_probe', 's2_rf_switch.sh',
              's2_ap_hook_g3.bin', 's2_ap_hook.bin', 'libodji_loader.so'):
        (b / n).write_bytes(b'\x7fELF fake %s' % n.encode())
    for m in ('mod_display_hook.so', 'mod_input_guard.so', 'mod_switch_aircraft.so', 'mod_analog_menu.so',
              'mod_sdr_view.so', 'mod_sounds.so', 'mod_background.so', 'mod_cal_hide.so', 'mod_menu_inject.so'):
        (b / 'mods' / m).write_bytes(b'fake so')
    extra = ''.join('%s *%s\n' % (hashlib.sha256(p.read_bytes()).hexdigest(), p.relative_to(mod).as_posix())
                    for p in sorted(b.rglob('*')) if p.is_file())
    sums = mod / 'SHA256SUMS.txt'
    with sums.open('ab') as f:                       # append bin/ lines, LF, so unpinned_bin() sees them pinned
        f.write(extra.encode())
    return mod


# --- fix 1: the destructive /blackbox log cleaner is gone from the N3 payload ------------------------

def test_no_log_cleaner_in_payload():
    """The payload's menu source must have no path that deletes DJI /blackbox logs (survives power-off = BLOCK)."""
    menu = (MENU_DIR / 'analog_menu.c').read_text(encoding='utf-8')
    header = (MENU_DIR / 'log_cleaner.h').read_text(encoding='utf-8')
    for needle in ('lc_clean_dirs', 'R_CLEAN_LOGS', 'AM_RES_CLEAN_LOGS', 'CLEAN INTERNAL LOGS'):
        live = [ln for ln in menu.splitlines()
                if needle in ln and 'removed' not in ln.lower() and not ln.lstrip().startswith(('*', '/*'))]
        assert not live, 'analog_menu.c still references %s: %r' % (needle, live[:2])
    assert 'void lc_clean_dirs' not in header       # the destructive function definition is gone
    assert 'unlink(path)' not in header             # the walk no longer deletes anything
    code = [ln for ln in header.splitlines() if 'lc_clean_dirs' in ln and not ln.lstrip().startswith('*')]
    assert code == [], 'lc_clean_dirs still used as code in log_cleaner.h: %r' % code


# --- refusals that never touch adb ----------------------------------------------------------------

@pytest.mark.parametrize('verb', ['install', 'remove', 'boot-off', 'boot-on'])
def test_permanent_verbs_refused(adb, tmp_path, verb):
    rc, o = _run([verb, '--accept-risk'], adb, tmp_path)
    assert rc == 3 and o['code'] == 'refused' and o['n3']['reason'] == 'perm_not_shipped'
    assert 'not shipped' in o['text'] and '/issues/73' in o['text']
    assert log_lines(tmp_path) == []


@pytest.mark.parametrize('verb', ['usb-off', 'usb-on'])
def test_usb_verbs_refused(adb, tmp_path, verb):
    rc, o = _run([verb, '--accept-risk'], adb, tmp_path)
    assert rc == 3 and o['code'] == 'refused' and o['n3']['reason'] == 'verb_not_in_n3_v0_6_0'
    assert log_lines(tmp_path) == []


def test_unknown_verb_refuses_json(adb, tmp_path):
    rc, o = _run(['frobnicate', '--accept-risk'], adb, tmp_path)
    assert rc == 3 and o['code'] == 'refused' and o['n3']['reason'] == 'verb_not_in_n3_v0_6_0'
    assert o['ok'] is False and log_lines(tmp_path) == []


def test_bad_argument_refuses_json(adb, tmp_path):
    rc, o = _run(['status', '--expect-incremental', 'notanumber'], adb, tmp_path)
    assert rc == 3 and o['code'] == 'refused' and o['n3']['reason'] == 'bad_arguments'
    assert log_lines(tmp_path) == []


def test_missing_verb_refuses_json(adb, tmp_path):
    rc, o = _run([], adb, tmp_path)
    assert rc == 3 and o['code'] == 'refused' and o['n3']['reason'] == 'bad_arguments'


def test_help_is_json_not_argparse(adb, tmp_path):
    rc, o = _run(['--help'], adb, tmp_path)
    assert rc == 0 and o['ok'] is True and o['verb'] == 'help' and o['protocol'] == 'menu-cli/1'
    assert log_lines(tmp_path) == []


@pytest.mark.parametrize('verb', ['try', 'end', 'pause', 'resume'])
def test_write_needs_risk(adb, tmp_path, verb):
    rc, o = _run([verb], adb, tmp_path)
    assert rc == 2 and o['code'] == 'needs_risk' and o['ok'] is False
    assert log_lines(tmp_path) == []


def test_tampered_file_refuses(adb, tmp_path):
    mod = tmp_path / 'n3pkg'
    shutil.copytree(PKG, mod, ignore=shutil.ignore_patterns('runs', '__pycache__'))
    (mod / 'README.md').write_text('changed', encoding='utf-8')
    rc, o = _run_mod(mod, ['status'], adb, tmp_path)
    assert rc == 3 and o['code'] == 'tampered' and 'README.md' in o['text']


def test_busy_lock(adb, tmp_path):
    lock = tmp_path / 'lock'
    lock.mkdir()
    (lock / 'owner').write_text('someone else', encoding='utf-8')
    rc, o = _run(['status'], adb, tmp_path)
    assert rc == 3 and o['code'] == 'busy' and 'someone else' in o['text']


def test_no_adb_binary_refuses(adb, tmp_path):
    rc, o = _run(['status'], tmp_path / 'no-adb.exe', tmp_path)
    assert rc == 3 and o['code'] == 'refused' and 'adb does not run' in o['text']


# --- device gates (write nothing) ------------------------------------------------------------------

def test_no_device_needs_service_mode(adb, tmp_path):
    rc, o = _run(['status', '--no-service-mode'], adb, tmp_path, {'FAKE_ADB_EMPTY': '1'})
    assert rc == 3 and o['code'] == 'needs_service_mode' and o['n3']['reason'] == 'no_device'
    assert writes_in(log_lines(tmp_path)) == []


def test_more_than_one_device(adb, tmp_path):
    rc, o = _run(['status'], adb, tmp_path, {'FAKE_ADB_NDEV': '2'})
    assert rc == 3 and o['n3']['reason'] == 'more_than_one_device'


def test_not_n3_refuses(adb, tmp_path):
    rc, o = _run(['status'], adb, tmp_path,
                 {'FAKE_PRODUCT_BUILD': 'e3t_zv902', 'FAKE_PRODUCT_DEVICE': 'zv902'})
    assert rc == 3 and o['code'] == 'not_goggles3' and o['n3']['reason'] == 'not_n3'


def test_wrong_firmware_refuses(adb, tmp_path):
    rc, o = _run(['try', '--accept-risk'], adb, tmp_path, {'FAKE_FW': '01.00.1300'})
    assert rc == 3 and o['n3']['reason'] == 'wrong_firmware' and '01.00.1300' in o['text']
    assert writes_in(log_lines(tmp_path)) == []


def test_not_root_refuses(adb, tmp_path):
    rc, o = _run(['try', '--accept-risk'], adb, tmp_path, {'FAKE_UID': '2000'})
    assert rc == 3 and o['n3']['reason'] == 'needs_root_adb'
    assert writes_in(log_lines(tmp_path)) == []


def test_expect_device_mismatch(adb, tmp_path):
    rc, o = _run(['try', '--accept-risk', '--expect-device', 'OTHER'], adb, tmp_path)
    assert rc == 3 and o['code'] == 'wrong_device'
    assert writes_in(log_lines(tmp_path)) == []


def test_expect_incremental_mismatch(adb, tmp_path):
    rc, o = _run(['try', '--accept-risk', '--expect-incremental', '32055'], adb, tmp_path)
    assert rc == 3 and o['code'] == 'wrong_device'
    assert writes_in(log_lines(tmp_path)) == []


# --- fix 2: try/resume refuse when a foreign /vendor install is present ----------------------------

def test_status_reports_foreign_and_try_refuses_not_ours(adb, tmp_path):
    mod = _make_built(tmp_path)
    rc, o = _run_mod(mod, ['status'], adb, tmp_path, {'FAKE_FOREIGN': '/vendor/die_probe,/vendor/s2_usb3_ctl'})
    assert rc == 0 and o['state'] == 'foreign_permanent_present'
    assert '/vendor/die_probe' in o['foreign']
    assert writes_in(log_lines(tmp_path)) == []
    clear_log(tmp_path)
    rc2, o2 = _run_mod(mod, ['try', '--accept-risk'], adb, tmp_path, {'FAKE_FOREIGN': '/vendor/die_probe'})
    assert rc2 == 3 and o2['code'] == 'refused' and o2['n3']['reason'] == 'not_ours'
    assert writes_in(log_lines(tmp_path)) == []          # refused before any change


def test_resume_refuses_not_ours_when_foreign_present(adb, tmp_path):
    rc, o = _run(['resume', '--accept-risk'], adb, tmp_path,
                 {'FAKE_FOREIGN': '/vendor/odji', 'FAKE_PRESET': ','.join(STAGED)})
    assert rc == 3 and o['n3']['reason'] == 'not_ours'
    assert writes_in(log_lines(tmp_path)) == []


# --- status / try ----------------------------------------------------------------------------------

def test_status_payload_absent(adb, tmp_path):
    rc, o = _run(['status'], adb, tmp_path)
    assert rc == 0 and o['ok'] is True and o['code'] == 'done'
    assert o['n3']['ready'] is False and o['n3']['reason'] == 'payload_not_built'
    assert o['state'] == 'not_installed' and o['stock_now'] is True and o['firmware'] == '01.00.0900'
    assert writes_in(log_lines(tmp_path)) == []


def test_status_payload_present(adb, tmp_path):
    mod = _make_built(tmp_path)
    rc, o = _run_mod(mod, ['status'], adb, tmp_path)
    assert rc == 0 and o['n3']['ready'] is True and o['n3']['reason'] == 'ok'
    assert 'try' in o['text'] and 'not shipped' in o['text']
    assert o['features'] == ['session', 'pause', 'resume']
    assert writes_in(log_lines(tmp_path)) == []


def test_try_payload_absent_writes_nothing(adb, tmp_path):
    rc, o = _run(['try', '--accept-risk'], adb, tmp_path)
    assert rc == 1 and o['code'] == 'failed' and o['n3']['reason'] == 'payload_not_built'
    assert 'source/build.sh' in o['text']
    assert writes_in(log_lines(tmp_path)) == []


def test_try_brings_up_daemon_and_ui(adb, tmp_path):
    mod = _make_built(tmp_path)
    rc, o = _run_mod(mod, ['try', '--accept-risk'], adb, tmp_path)
    assert rc == 0 and o['ok'] is True and o['code'] == 'done'
    assert o['state'] == 'temporary_until_power_off' and o['needs_power_cycle'] is True
    assert o['n3']['ui_preloaded'] is True and o['ours']['daemon'] is True and o['ours']['ui'] is True
    assert any('push' in ln and 's2_sdr_daemon' in ln for ln in log_lines(tmp_path)), 'try pushes the daemon'


# --- fix 3 + fix 4: pause / resume / end -----------------------------------------------------------

def test_try_then_end_roundtrip(adb, tmp_path):
    mod = _make_built(tmp_path)
    rc, o = _run_mod(mod, ['try', '--accept-risk'], adb, tmp_path)
    assert rc == 0 and o['ok'] is True
    clear_log(tmp_path)
    rc2, o2 = _run_mod(mod, ['end', '--accept-risk'], adb, tmp_path)
    assert rc2 == 0 and o2['ok'] is True and o2['was_running'] is True
    assert o2['state'] == 'not_installed' and o2['stock_now'] is True
    end_log = log_lines(tmp_path)
    assert any('s2_rf_switch.sh revert' in ln for ln in end_log)              # radio reverted
    assert any('rm -rf /data/local/tmp/odji' in ln for ln in end_log)        # payload deleted
    assert any('rm -f' in ln and '/data/local/tmp/s2_sdr_daemon' in ln for ln in end_log)


def test_end_when_nothing_running_still_cleans(adb, tmp_path):
    mod = _make_built(tmp_path)
    rc, o = _run_mod(mod, ['end', '--accept-risk'], adb, tmp_path)
    assert rc == 0 and o['ok'] is True and o['was_running'] is False
    assert any('rm -rf /data/local/tmp/odji' in ln for ln in log_lines(tmp_path))


def test_pause_stops_but_keeps_payload(adb, tmp_path):
    mod = _make_built(tmp_path)
    rc, _o = _run_mod(mod, ['try', '--accept-risk'], adb, tmp_path)
    assert rc == 0
    clear_log(tmp_path)
    rc1, o1 = _run_mod(mod, ['pause', '--accept-risk'], adb, tmp_path)
    assert rc1 == 0 and o1['ok'] is True and o1['was_running'] is True and o1['mode_kept'] is True
    assert 'contract_note' in o1['n3']
    pause_log = log_lines(tmp_path)
    assert any('s2_rf_switch.sh revert' in ln for ln in pause_log)            # radio handed back
    assert not any('rm -rf /data/local/tmp/odji' in ln for ln in pause_log)   # payload kept for resume


def test_pause_nothing_staged_refuses(adb, tmp_path):
    rc, o = _run(['pause', '--accept-risk'], adb, tmp_path)         # clean device, nothing staged
    assert rc == 3 and o['code'] == 'refused' and o['n3']['reason'] == 'nothing_staged'
    assert writes_in(log_lines(tmp_path)) == []


def test_pause_reverts_even_if_only_ui_and_radio_live(adb, tmp_path):
    """fix 4: the daemon crashed but our LD_PRELOADed UI and the hooked radio are still up -> pause must revert."""
    preset = ','.join(STAGED) + ',__ui__,/data/local/tmp/odji/analog-on'   # note: no __daemon__
    rc, o = _run(['pause', '--accept-risk'], adb, tmp_path, {'FAKE_PRESET': preset})
    assert rc == 0 and o['ok'] is True and o['was_running'] is True         # "ours" is live via ui/radio, not daemon
    assert o['stock_now'] is True
    assert any('s2_rf_switch.sh revert' in ln for ln in log_lines(tmp_path))  # reverted despite the dead daemon


def test_resume_from_staged_does_not_repush(adb, tmp_path):
    """fix 3: resume starts the engine from the payload already on the goggles; it must not push from the PC."""
    rc, o = _run(['resume', '--accept-risk'], adb, tmp_path, {'FAKE_PRESET': ','.join(STAGED)})
    assert rc == 0 and o['ok'] is True and o['state'] == 'temporary_until_power_off'
    lines = log_lines(tmp_path)
    assert any('s2_sdr_daemon --daemon' in ln for ln in lines)               # engine started
    assert not any(ln.startswith('-s') and ' push ' in ln for ln in lines)   # nothing pushed from the PC


def test_resume_after_end_refuses_nothing_staged(adb, tmp_path):
    """fix 3 (scenario C): end deletes the payload, so a following resume refuses - a fresh try is needed."""
    mod = _make_built(tmp_path)
    _run_mod(mod, ['try', '--accept-risk'], adb, tmp_path)
    _run_mod(mod, ['end', '--accept-risk'], adb, tmp_path)
    clear_log(tmp_path)
    rc, o = _run_mod(mod, ['resume', '--accept-risk'], adb, tmp_path)
    assert rc == 3 and o['code'] == 'refused' and o['n3']['reason'] == 'nothing_staged'
    assert writes_in(log_lines(tmp_path)) == []


def test_dispatcher_lock_held_and_unknown_args(adb, tmp_path):
    rc, o = _run(['status', '--channel', 'R1', '--some-future-flag'], adb, tmp_path, {'ANALOG_LOCK_HELD': '1'})
    assert rc == 0 and o['ok'] is True
    assert o['message'] == o['text'] and o['model'] == 'e3t_zv300'
    assert not (tmp_path / 'lock').exists()                                  # our lock was not taken


# --- fix 5: the whole run is bounded by a deadline -------------------------------------------------

def test_deadline_raises_without_spawning(adb, tmp_path):
    """adb_cmd must refuse to run once the whole-run budget is gone, instead of leaning on the dispatcher's kill."""
    import importlib.util
    import time as _t
    spec = importlib.util.spec_from_file_location('acn3', CLI)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m._DEADLINE = _t.monotonic() - 1            # budget already spent
    with pytest.raises(m.Deadline):
        m.adb_cmd(str(adb), 'devices')          # must raise before launching anything


# --- integrity of the committed package ------------------------------------------------------------

def test_sums_cover_every_committed_file():
    listed = {ln.split()[1].lstrip('*') for ln in (PKG / 'SHA256SUMS.txt').read_text(encoding='utf-8').splitlines()
              if ln.strip()}
    files = {str(p.relative_to(PKG)).replace('\\', '/') for p in PKG.rglob('*') if p.is_file()
             and p.name not in ('SHA256SUMS.txt', '.gitattributes') and 'runs' not in p.parts
             and '__pycache__' not in p.parts}                 # bin/ ships in v0.6.0 and is pinned too
    assert files == listed


# --- the payload this release ships ---------------------------------------------------------------------
def test_shipped_bin_is_pinned_and_complete():
    """v0.6.0 ships bin/ built by source/build.sh (NDK r26d + Arm GNU Toolchain 15.2.rel1, twice, byte-identical).
    Every payload file is there, pinned in SHA256SUMS.txt with its real SHA-256, and nothing else is in bin/."""
    import hashlib
    pinned = {}
    for ln in (PKG / 'SHA256SUMS.txt').read_text(encoding='utf-8').splitlines():
        h, n = ln.split()
        if n.lstrip('*').startswith('bin/'):
            pinned[n.lstrip('*')] = h
    want = {'bin/' + n for n in ('s2_usb3_ctl', 's2_sdr_daemon', 'die_probe', 's2_rf_switch.sh',
                                 's2_ap_hook_g3.bin', 's2_ap_hook.bin', 'libodji_loader.so')}
    want |= {'bin/mods/' + m for m in ('mod_menu_inject.so', 'mod_display_hook.so',
                                       'mod_input_guard.so', 'mod_switch_aircraft.so', 'mod_analog_menu.so',
                                       'mod_sdr_view.so', 'mod_sounds.so', 'mod_background.so', 'mod_cal_hide.so')}
    have = {p.relative_to(PKG).as_posix() for p in (PKG / 'bin').rglob('*') if p.is_file()}
    assert set(pinned) == want == have
    for n, h in pinned.items():
        assert hashlib.sha256((PKG / n).read_bytes()).hexdigest() == h, n


def test_shipped_package_status_ready(adb, tmp_path):
    """The real package (with its shipped bin/) passes its own SHA-256 check and reports the payload ready."""
    mod = tmp_path / 'n3real'
    shutil.copytree(PKG, mod, ignore=shutil.ignore_patterns('runs', '__pycache__'))
    rc, o = _run_mod(mod, ['status'], adb, tmp_path)
    assert rc == 0 and o['code'] == 'done' and o['n3']['ready'] is True and o['n3']['reason'] == 'ok'
    assert writes_in(log_lines(tmp_path)) == []


def test_shipped_package_refuses_a_changed_binary(adb, tmp_path):
    mod = tmp_path / 'n3real'
    shutil.copytree(PKG, mod, ignore=shutil.ignore_patterns('runs', '__pycache__'))
    p = mod / 'bin' / 's2_sdr_daemon'
    p.write_bytes(p.read_bytes() + b'x')
    rc, o = _run_mod(mod, ['status'], adb, tmp_path)
    assert o['code'] == 'tampered' and 'bin/s2_sdr_daemon' in o['text']
    assert writes_in(log_lines(tmp_path)) == []
