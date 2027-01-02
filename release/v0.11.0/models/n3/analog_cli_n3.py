#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""analog_cli_n3.py - Shramko Analog FPV Link v0.6.0-alpha, DJI Goggles N3 module (firmware 01.00.0900).

Analog 5.8 GHz in the N3's own Sparrow2 radio, no external receiver. This package ships a volatile Try plus
pause/resume so the Shramko Goggles Link dispatcher can hand the radio and screen back to the PC-screen path and take
them again. The Try writes only under /data/local/tmp - it never touches /vendor or /system, and switching the
goggles off always returns the radio and screen to 100% stock DJI O4. The payload FILES stay on /data (which is
flash, not RAM) until `end` deletes them, but they are inert: nothing starts them at boot (see README.md).

PERMANENT (reboot-surviving) Analog is NOT shipped for the N3 in v0.6.0. The mechanism exists upstream (analog-n3,
GPL-3.0-or-later: a 14-byte hook in the goggles' own /vendor/lib64/gps.default.so), but no independent N3 owner has
confirmed it works on firmware 01.00.0900 - and the public reports on 0900 show the permanent/boot path failing
(e.g. OpenN3Display #6 "menu gone after reboot", #9 "Failed to flash permanent root", #7 "never arms until a full
power cycle"). We do not write an unverified boot change to other people's goggles. install/remove/boot-off/boot-on
therefore REFUSE and change nothing; Permanent N3 is a task for owners in issue #73 with the requirements to enable
it (independent confirmation on 0900 + the same backup/SHA-256/restore discipline as the Goggles 3 permanent path).

This is the entry the dispatcher runs for the N3 (docs/goggles-link-contract.md, protocol menu-cli/1). It is called
as  models/n3/analog_cli_n3.py <verb> [options]  with ANALOG_LOCK_HELD=1 and prints the same JSON object the Goggles
3 entry prints (it also carries `message` and `model` for the dispatcher, and an extra read-only `n3` field).

    python analog_cli_n3.py status [--json]              read-only: what of ours is on the N3, and if it is ready
    python analog_cli_n3.py try    --accept-risk [--json] Temporary: ANALOG until the goggles are switched off
    python analog_cli_n3.py end    --accept-risk [--json] stop the Temporary, revert the radio, delete the payload
    python analog_cli_n3.py pause  --accept-risk [--json] stop a running Analog now (radio+screen back to DJI/PC), keep
                                                          the staged payload; does not touch boot or any install
    python analog_cli_n3.py resume --accept-risk [--json] start Analog again from the payload already staged on the N3

NOTE on pause/resume: the menu-cli/1 contract documents pause/resume as Permanent-only (refused in Temporary mode).
The N3 ships them for the Temporary session instead, so Goggles Link can free and reclaim the radio/screen; the
result carries an n3.contract_note saying so. usb-off/usb-on are not implemented for the N3 in v0.6.0;
install/remove/boot-off/boot-on refuse (see above). Every verb but status needs --accept-risk. An unknown verb or bad
arguments print a JSON `refused` object and change nothing. try/resume refuse (not_ours) when a /vendor install this
module did not create is present, so they never run someone else's root helpers or radio hook.

Entry onto the N3: the N3's adb is not root by default and v0.6.0 brings NO new exploit. It uses a root adb already
open on firmware 01.00.0900 (opened by the owner, e.g. with Shramko Goggles Link's experimental N3 path). When adb
does not see a rooted N3 on 01.00.0900, every verb refuses and writes nothing.

NOT VERIFIED ON N3 HARDWARE by us. There is no N3 on the maintainer's bench. The on-goggles binaries in bin/ are built from
source/ by source/build.sh (twice, byte-identical) and pinned in SHA256SUMS.txt; owners verify on real hardware
(issue #73). When the built payload (bin/) is absent, try refuses with payload_not_built and changes nothing.

Options: --adb PATH (default: adb on PATH, or $ANALOG_ADB - a program path, never a device directory), --out DIR (run
folder), --lock DIR (ignored when ANALOG_LOCK_HELD=1, i.e. the dispatcher already holds the goggles lock), --serial
SERIAL, --expect-device SERIAL, --expect-incremental N (firmware build; refuse before any change when the one adb
device is another one), --label TEXT, --no-service-mode and --ggl-setup (accepted for contract parity, ignored on
the N3). Unknown options are accepted and ignored. Every device path this module touches is a constant in the code,
never taken from the environment. The whole run is bounded by a 780 s deadline (under the dispatcher's 900 s); if it
runs out, the module answers JSON with needs_power_cycle. With --json the last line of standard output is one JSON
object (contract menu-cli/1); the log goes to standard error. Exit codes: 0 done, 1 failed, 2 the risk was not
accepted, 3 refused (nothing was changed).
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
PROTOCOL = 'menu-cli/1'
MODEL = 'DJI Goggles N3'
# How the N3 names itself. The dispatcher routes by ro.build.product; we also accept ro.product.device.
PRODUCT_BUILD = 'e3t_zv300'
PRODUCT_DEVICE = 'zv300'
FIRMWARE_WANT = '01.00.0900'          # the only firmware the experimental N3 work is built and tested on (issue #7)
FIRMWARE_NAMES = (FIRMWARE_WANT, '01.00.09.00')    # the second: how an owner's N3 writes the same one (issue #73)
BUILD_WANT = '29024'                   # and its ro.build.version.incremental there
FEATURES = ['session', 'pause', 'resume']   # what a reader of the result may rely on (no permanent install on N3)
HERE = Path(__file__).resolve().parent
BIN_DIR = HERE / 'bin'                 # built payload (source/build.sh writes here); shipped and pinned in v0.6.0
ISSUE_N3 = 'https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/73'
REPORT_URL = 'https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/57'
AGENT_URL = 'https://github.com/AndriiShramko/shramko-analog-fpv-link#with-your-ai-agent'      # as in analog_cli.py
HELP = 'Your own AI agent can find out why: %s (or report it: %s)' % (AGENT_URL, REPORT_URL)

PIPELINE_TIMEOUT = 780                 # whole-run budget, under the dispatcher's 900 s (matches the Goggles 2 module)
STATE_DIR = '/data/local/tmp/odji/odji'     # the Try lives entirely under /data/local/tmp
# A /vendor install this module did not create. try/resume refuse (not_ours) when any of these is present, so our Try
# never runs someone else's root helpers or radio hook (analog-n3's N3 layout is flat /vendor files).
FOREIGN_MARKERS = ('/vendor/odji', '/vendor/die_probe', '/vendor/s2_usb3_ctl', '/vendor/s2_rf_switch.sh')
# What "our Try is staged on the N3" means for resume: the daemon binary, the radio switch, the loader and a mod.
DEVICE_STAGE = ('/data/local/tmp/odji/s2_sdr_daemon', '/data/local/tmp/odji/s2_rf_switch.sh',
                '/data/local/tmp/odji/libodji_loader.so', '/data/local/tmp/odji/mods/mod_display_hook.so')
RADIO_ON_MARKER = '/data/local/tmp/odji/analog-on'   # the daemon writes it; revert removes it

# The Try payload: file in bin/ -> (destination on the goggles, make executable). Mirrors source/sdr/
# odji_analog_start.sh exactly (zero /vendor or /system writes). The mod .so set is pushed into odji/mods/.
PAYLOAD_BINS = (
    ('s2_usb3_ctl', '/data/local/tmp/odji/s2_usb3_ctl', True),
    ('s2_sdr_daemon', '/data/local/tmp/odji/s2_sdr_daemon', True),
    ('die_probe', '/data/local/tmp/odji/die_probe', True),
    ('s2_rf_switch.sh', '/data/local/tmp/odji/s2_rf_switch.sh', True),
    ('s2_ap_hook_g3.bin', '/data/local/tmp/odji/s2_ap_hook_g3.bin', False),
    ('s2_ap_hook.bin', '/data/local/tmp/odji/s2_ap_hook.bin', False),
    ('libodji_loader.so', '/data/local/tmp/odji/libodji_loader.so', False),
)
PAYLOAD_MODS = (
    'mod_display_hook.so', 'mod_input_guard.so', 'mod_switch_aircraft.so', 'mod_analog_menu.so',
    'mod_sdr_view.so', 'mod_sounds.so', 'mod_background.so', 'mod_cal_hide.so',
)
PAYLOAD_MOD_N3 = 'mod_menu_inject.so'          # N3-only: uses 01.00.0900 libew_gls offsets
# The LD_PRELOAD the volatile dji_glasses runs with (same order as odji_analog_start.sh).
PRELOAD = (':'.join('/data/local/tmp/odji/mods/' + m for m in
                    ('mod_display_hook.so', 'mod_input_guard.so', 'mod_sounds.so', 'mod_background.so'))
           + ':/data/local/tmp/odji/libodji_loader.so')

# install/remove/boot-off/boot-on: Permanent mode is NOT shipped for the N3 (see the module docstring). They refuse
# with reason perm_not_shipped and change nothing. usb-off/usb-on are not part of the N3 module in v0.6.0.
PERM_NOT_SHIPPED = (
    'Permanent (reboot-surviving) Analog is not shipped for the DJI Goggles N3 in v0.6.0: no independent N3 owner '
    'has confirmed a boot install works on firmware %s, and the public reports on 0900 show the permanent/boot path '
    'failing. This package ships Try only - run `try` for a one-off session (gone at power-off), or `pause`/`resume`. '
    'Permanent N3 is tracked for owners in %s with the requirements to enable it; the upstream mechanism is analog-n3 '
    '(GPL-3.0-or-later). Nothing was changed.' % (FIRMWARE_WANT, ISSUE_N3)
)
VERBS_REFUSED = {
    'install': (PERM_NOT_SHIPPED, 'perm_not_shipped'),
    'remove': (PERM_NOT_SHIPPED, 'perm_not_shipped'),
    'boot-off': (PERM_NOT_SHIPPED, 'perm_not_shipped'),
    'boot-on': (PERM_NOT_SHIPPED, 'perm_not_shipped'),
    'usb-off': ("The N3 module does not change the goggles' USB mode in v0.6.0.", 'verb_not_in_n3_v0_6_0'),
    'usb-on': ("The N3 module does not change the goggles' USB mode in v0.6.0.", 'verb_not_in_n3_v0_6_0'),
}
VERBS_REAL = ['status', 'try', 'end', 'pause', 'resume']
ALL_VERBS = VERBS_REAL + sorted(VERBS_REFUSED)
CONTRACT_NOTE = ('menu-cli/1 documents pause/resume as Permanent-only; the N3 ships them for the Temporary (RAM) '
                 'session so Goggles Link can free and reclaim the radio/screen. See PR #209.')

SERIAL_RE = re.compile(r'[A-Za-z0-9._:][A-Za-z0-9._:-]{0,63}')     # an adb serial we pass on; never starts with '-'
INCREMENTAL_RE = re.compile(r'[0-9]{1,12}')
LABEL_RE = re.compile(r'[A-Za-z0-9._-]{1,40}')
CODE_SUFFIXES = {'.py', '.pyc', '.pyo', '.pyd', '.pth', '.dll', '.so', '.exe', '.ps1', '.cmd', '.bat'}

_DEADLINE = None                       # time.monotonic() past which the whole run must stop (set in main)


class Refused(Exception):
    """Stopped before anything on the goggles was changed. `code` is the contract machine word."""

    def __init__(self, text, code='refused', reason=None):
        super().__init__(text)
        self.code = code
        self.reason = reason            # the N3 machine word for the extra `n3` field


class Deadline(Exception):
    """The whole-run time budget ran out. The module answers JSON itself instead of letting the dispatcher kill it."""


class _ArgError(Exception):
    """A bad command line: argparse would exit; we turn it into a JSON refused instead."""


class _Parser(argparse.ArgumentParser):
    def error(self, message):           # noqa: D401 - argparse hook
        raise _ArgError(message)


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


def unlisted_code(folder):
    """Files on the PC side that Python could import or that could be dropped next to ours to hijack a run, that
    SHA256SUMS.txt does not list. runs/ holds only our own logs. bin/ (the device payload, shipped in v0.6.0)
    is checked separately: every file in it must be pinned too - unpinned_bin() enforces that."""
    sums = folder / 'SHA256SUMS.txt'
    listed = {ln.split()[1].lstrip('*') for ln in sums.read_text(encoding='utf-8').splitlines()
              if len(ln.split()) == 2} if sums.is_file() else set()
    out = []
    for p in folder.rglob('*'):
        rel = p.relative_to(folder).as_posix()
        parts = rel.split('/')
        if (p.suffix.lower() in CODE_SUFFIXES and parts[0] not in ('runs', 'bin') and '__pycache__' not in parts
                and rel not in listed and p.is_file()):
            out.append(rel)
    return sorted(out)


def unpinned_bin(folder):
    """If bin/ exists (a release that ships the built payload), every file under it must be in SHA256SUMS.txt. The
    binaries are pushed to the goggles, so an unpinned one is a supply-chain hole. v0.6.0 ships bin/ pinned, so this is
    empty; it refuses a file dropped into bin/ that the release did not pin."""
    binp = folder / 'bin'
    if not binp.is_dir():
        return []
    sums = folder / 'SHA256SUMS.txt'
    listed = {ln.split()[1].lstrip('*') for ln in sums.read_text(encoding='utf-8').splitlines()
              if len(ln.split()) == 2} if sums.is_file() else set()
    return sorted(p.relative_to(folder).as_posix() for p in binp.rglob('*')
                  if p.is_file() and p.relative_to(folder).as_posix() not in listed)


def _kill_tree(proc):
    """Best-effort kill of an adb child and its descendants (adb may fork an adb server)."""
    try:
        if os.name == 'nt':
            subprocess.run(['taskkill', '/F', '/T', '/PID', str(proc.pid)], capture_output=True, timeout=10)
        else:
            proc.kill()
    except Exception:       # noqa: BLE001 - cleanup must never raise
        pass


def adb_cmd(adb, *args, timeout=120):
    """One adb invocation, bounded by both its own timeout and the whole-run deadline. On timeout the process tree is
    killed; when the whole-run budget is gone, Deadline is raised so the module answers JSON itself."""
    global _DEADLINE
    if _DEADLINE is not None:
        remaining = _DEADLINE - time.monotonic()
        if remaining <= 0:
            raise Deadline('the N3 pipeline ran past its %d s budget' % PIPELINE_TIMEOUT)
        timeout = max(1, min(timeout, int(remaining)))
    try:
        proc = subprocess.Popen([adb, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                encoding='utf-8', errors='replace')
    except OSError as e:
        return -1, '', str(e)
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        try:
            proc.communicate(timeout=5)
        except Exception:   # noqa: BLE001
            pass
        if _DEADLINE is not None and time.monotonic() >= _DEADLINE:
            raise Deadline('the N3 pipeline ran past its %d s budget' % PIPELINE_TIMEOUT)
        return -1, '', 'adb timed out after %d s' % timeout
    except (OSError, subprocess.SubprocessError) as e:
        return -1, '', str(e)
    return proc.returncode, (out or '').replace('\r', ''), (err or '').replace('\r', '')


def adb_devices(adb):
    rc, out, _ = adb_cmd(adb, 'devices')
    if rc != 0:
        return None
    return [ln.split('\t')[0] for ln in out.splitlines()[1:] if ln.endswith('\tdevice')]


def sh(adb, serial, cmd, timeout=120):
    """One adb shell command on the chosen device. 'ulimit -c 0;' first, as the skill's hardware rules require."""
    return adb_cmd(adb, '-s', serial, 'shell', 'ulimit -c 0; ' + cmd, timeout=timeout)


def read_firmware(adb, serial):
    """(firmware, build) of the N3 from getprop, '' for what is not there. On an owner's goggles (issue #73, 29.12.2026)
    dji.prop.external_version is 01.00.09.00 and ro.build.version.incremental is 29024. That property counts, whatever it
    says; only without it a [*version*]: [NN.NN.NNNN] line does (the scan of Goggles Link's N3 report)."""
    rc, out, _ = sh(adb, serial, 'getprop')
    if rc != 0:
        return '', ''
    props = {m.group(1): m.group(2).strip() for m in re.finditer(r'^\s*\[([^\]]*)\]:\s*\[([^\]]*)\]', out, re.M)}
    fw = props.get('dji.prop.external_version') or next(
        (v for k, v in props.items() if 'version' in k and re.fullmatch(r'\d{2}\.\d{2}\.\d{4}', v)), '')
    return fw[:40], props.get('ro.build.version.incremental', '')


def is_root(adb, serial):
    """True when the adb shell is uid 0 (the root adb the N3 needs). Reads `id`, as Goggles Link's N3 report."""
    rc, out, _ = sh(adb, serial, 'id')
    if rc != 0:
        return False
    m = re.search(r'\buid=(\d+)', out)
    return bool(m and m.group(1) == '0')


def payload_ready():
    """The names missing from bin/ for a Try, or [] when the whole payload is built and present. Checks that each
    file EXISTS (never an executable bit, which does not exist on Windows)."""
    if not BIN_DIR.is_dir():
        return ['bin/ (run source/build.sh)']
    miss = [n for n, _dest, _x in PAYLOAD_BINS if not (BIN_DIR / n).is_file()]
    miss += ['mods/' + m for m in PAYLOAD_MODS if not (BIN_DIR / 'mods' / m).is_file()]
    return miss


def daemon_running(adb, serial):
    rc, out, _ = sh(adb, serial, "ps -A 2>/dev/null | grep -E '[s]2_sdr_daemon' || true")
    return bool(out.strip()) if rc == 0 else False


def path_exists(adb, serial, path):
    rc, out, _ = sh(adb, serial, '[ -e %s ] && echo __Y__ || echo __N__' % path)
    return rc == 0 and '__Y__' in out


def detect_ours(adb, serial):
    """What of OURS is live on the N3 - not just the SDR daemon. The daemon can crash while our LD_PRELOADed
    dji_glasses and the hooked radio stay up; pause/end must still hand the radio and screen back then. Checks:
    the daemon process, a dji_glasses whose environ LD_PRELOAD points into our /data/local/tmp/odji/odji, and the
    radio live-analog marker the daemon writes (removed on revert)."""
    daemon = daemon_running(adb, serial)
    rc, out, _ = sh(adb, serial,
                    "for p in $(ls -1 /proc 2>/dev/null | grep -E '^[0-9]+$'); do "
                    "tr '\\0' '\\n' < /proc/$p/environ 2>/dev/null | "
                    "grep -q 'LD_PRELOAD=.*data/local/tmp/odji' && { echo __UI__; break; }; done")
    ui = '__UI__' in out
    radio = path_exists(adb, serial, RADIO_ON_MARKER)
    return {'daemon': daemon, 'ui': ui, 'radio': radio, 'any': daemon or ui or radio}


def foreign_present(adb, serial):
    """The /vendor markers of an install this module did not create that are present on the N3."""
    return [p for p in FOREIGN_MARKERS if path_exists(adb, serial, p)]


def staged_on_device(adb, serial):
    """True when our Try payload is already staged under /data/local/tmp (so resume can start it without a push)."""
    return all(path_exists(adb, serial, p) for p in DEVICE_STAGE)


def read_state(adb, serial):
    """Read-only picture of what of ours is on the N3. A Try lives only under /data/local/tmp; a /vendor marker means
    a permanent install this module did not create (we ship no permanent install), which we report but do not
    manage. `running` is true when ANY part of ours is live, not only the daemon (see detect_ours)."""
    ours = detect_ours(adb, serial)
    foreign = foreign_present(adb, serial)
    if ours['any']:
        state = 'temporary_until_power_off'
    elif foreign:
        state = 'foreign_permanent_present'
    else:
        state = 'not_installed'
    running = ours['any']
    return {'state': state, 'running': running, 'ours': ours, 'foreign': foreign,
            'session': {'running': running, 'healthy': ours['daemon'] and ours['ui'],
                        'mode': 'start' if running else None}}


def push_payload(run, adb, serial):
    """Push the Try payload to /data/local/tmp/odji/ (zero /vendor or /system writes). On ANY push failure, delete
    the partial payload and refuse, so a half-deployed state is never left on the goggles."""
    run.say('[1/4] deploying the SDR engine to /data/local/tmp/odji/ (zero /vendor or /system writes)')
    sh(adb, serial, 'mkdir -p /data/local/tmp/odji/mods /data/local/tmp/odji/themes /data/local/tmp/odji/bg')
    try:
        for name, dest, _make_x in PAYLOAD_BINS:
            rc, _o, err = adb_cmd(adb, '-s', serial, 'push', str(BIN_DIR / name), dest)
            if rc != 0:
                raise Refused('adb push failed for %s: %s' % (name, (err or '').strip()[:120]), code='failed')
        for m in PAYLOAD_MODS:
            rc, _o, err = adb_cmd(adb, '-s', serial, 'push', str(BIN_DIR / 'mods' / m),
                                  '/data/local/tmp/odji/mods/' + m)
            if rc != 0:
                raise Refused('adb push failed for mods/%s: %s' % (m, (err or '').strip()[:120]), code='failed')
        n3mod = BIN_DIR / 'mods' / PAYLOAD_MOD_N3
        if n3mod.is_file():
            adb_cmd(adb, '-s', serial, 'push', str(n3mod), '/data/local/tmp/odji/mods/' + PAYLOAD_MOD_N3)
            sh(adb, serial, 'touch /data/local/tmp/odji/menu-inject-on')
        else:
            sh(adb, serial,
               'rm -f /data/local/tmp/odji/mods/%s /data/local/tmp/odji/menu-inject-on' % PAYLOAD_MOD_N3)
        sh(adb, serial, 'chmod +x /data/local/tmp/odji/s2_usb3_ctl /data/local/tmp/odji/die_probe '
                        '/data/local/tmp/odji/s2_sdr_daemon /data/local/tmp/odji/s2_rf_switch.sh')
    except Refused:
        run.say('push failed mid-deploy; deleting the partial payload (the radio was not touched)')
        remove_try_payload(run, adb, serial)
        raise


def start_engine(run, adb, serial, out_dir):
    """Start the daemon and the overlayed UI from the payload already staged under /data/local/tmp. No push here."""
    run.say('[2/4] starting standalone s2_sdr_daemon')
    sh(adb, serial,
       "pkill -x s2_sdr_daemon 2>/dev/null || killall s2_sdr_daemon 2>/dev/null || true; "
       "rm -f /data/local/tmp/odji/DISABLED /data/local/tmp/odji/o/rfpu; mkdir -p /data/local/tmp/odji/o; "
       "chmod 777 /data/local/tmp/odji/o; sleep 0.2; "
       "nohup /data/local/tmp/odji/s2_sdr_daemon --daemon >/data/local/tmp/odji/sdr-daemon.log 2>&1 </dev/null &")
    run.say('[3/4] reloading dji_glasses with the Analog Source overlay')
    sh(adb, serial,
       "setprop dji.glasses_service 0; sleep 0.6; pkill -x dji_glasses 2>/dev/null || true; sleep 0.4; "
       "LD_PRELOAD=%s ODJI_MODS_DIR=/data/local/tmp/odji/mods ODJI_STATE_DIR=/data/local/tmp/odji "
       "nohup /system/bin/dji_glasses -g -f >/data/local/tmp/odji/ui.log 2>&1 </dev/null &" % PRELOAD)
    time.sleep(2)
    run.say('[4/4] started; the overlay appears under Switch Aircraft -> Analog FPV')
    if out_dir:
        rc, log, _ = sh(adb, serial, 'cat /data/local/tmp/odji/sdr-daemon.log 2>/dev/null || true')
        (out_dir / 'sdr-daemon.log').write_text(log, encoding='utf-8')


def deploy_and_start(run, adb, serial, out_dir):
    push_payload(run, adb, serial)
    start_engine(run, adb, serial, out_dir)


def stop_radio_ui(run, adb, serial):
    """Stop a running Analog now: stop the daemon, revert the Sparrow2 radio to stock DJI O4, restore the stock UI.
    Leaves the staged payload in place (so resume can start again). Mirrors source/sdr/odji_analog_start.sh
    --stop; harmless when nothing of ours is running. Does NOT touch any boot config or install."""
    run.say('[1/3] stopping s2_sdr_daemon and clearing the live analog state')
    sh(adb, serial, "pkill -x s2_sdr_daemon 2>/dev/null || killall s2_sdr_daemon 2>/dev/null || true; "
                    "rm -f /data/local/tmp/odji/analog-on /data/local/tmp/odji/o/canvas /data/local/tmp/odji/o/rfpu")
    run.say('[2/3] reverting Sparrow2 to stock DJI O4 digital RF')
    sh(adb, serial,
       'if [ -x /data/local/tmp/odji/s2_rf_switch.sh ]; then /system/bin/sh /data/local/tmp/odji/s2_rf_switch.sh '
       'revert; else setprop dji.sdrs_agent_service 0; sleep 0.3; setprop dji.sdrs_agent_service 1; fi')
    run.say('[3/3] restoring the stock dji_glasses UI')
    sh(adb, serial, "pkill -x dji_glasses 2>/dev/null || true; setprop dji.glasses_service 0; sleep 0.5; "
                    "setprop dji.glasses_service 1")


def remove_try_payload(run, adb, serial):
    """Delete everything the Try staged under /data/local/tmp (the three binaries, /data/local/tmp/odji and
    /data/local/tmp/odji/o). Only /data/local/tmp is touched; never /vendor or /system."""
    run.say('removing the Try payload from /data/local/tmp')
    sh(adb, serial, 'rm -f /data/local/tmp/odji/s2_usb3_ctl /data/local/tmp/odji/s2_sdr_daemon /data/local/tmp/odji/die_probe; '
                    'rm -rf /data/local/tmp/odji /data/local/tmp/odji/o')


def take_lock(lock):
    try:
        lock.mkdir(parents=False)
    except FileExistsError:
        try:
            owner = (lock / 'owner').read_text(encoding='utf-8', errors='replace')[:90].strip()
        except OSError:
            owner = '?'
        raise Refused('another analog session holds %s (%s); if none runs, delete that folder' % (lock, owner),
                      code='busy')
    (lock / 'owner').write_text('analog-n3 %s, pid %d, %s\n'
                                % (VERSION, os.getpid(), time.strftime('%Y-%m-%d %H:%M:%S')), encoding='utf-8')


def free_lock(lock):
    try:
        (lock / 'owner').unlink()
    except OSError:
        pass
    try:
        lock.rmdir()
    except OSError:
        pass


def new_result(verb, label=None):
    """The menu-cli/1 result skeleton, shared by the normal path and the early-refused (bad command line) path."""
    return {'contract': 1, 'protocol': PROTOCOL, 'version': VERSION, 'verb': verb, 'ok': False, 'code': 'failed',
            'text': '', 'message': '', 'model': None, 'state': None, 'run_dir': None, 'result': None,
            'tinkerglass_usb': None, 'stock_now': None, 'needs_power_cycle': None, 'needs_reboot': None,
            'firmware': None, 'pinned_bundle': None, 'label': label or None, 'ours': None, 'ours_reason': None,
            'foreign': None, 'session': None, 'was_running': None, 'mode_kept': None, 'writes': None, 'backup': None,
            'features': list(FEATURES),
            'n3': {'model': MODEL, 'ready': False, 'reason': None, 'firmware_want': FIRMWARE_WANT}}


def emit(result, as_json, rc):
    if as_json:
        print(json.dumps(result, default=str, ensure_ascii=False), flush=True)
    else:
        print(('DONE: ' if result['ok'] else 'STOPPED: ') + result['text'], flush=True)
    return rc


def main(argv=None):
    global _DEADLINE
    os.environ['NoDefaultCurrentDirectoryInExePath'] = '1'      # Windows: no adb.exe of the folder one stands in
    raw = list(sys.argv[1:] if argv is None else argv)
    as_json = '--json' in raw

    if '--help' in raw or '-h' in raw:          # the dispatcher never sends it; answer JSON anyway, never argparse
        r = new_result('help')
        r.update(ok=True, code='done', message=__doc__.split('\n')[0],
                 text='N3 module verbs: %s. install/remove/boot-off/boot-on refuse (Permanent not shipped). '
                      'See README.md.' % ', '.join(ALL_VERBS))
        return emit(r, as_json, 0)

    ap = _Parser(prog='analog_cli_n3.py', add_help=False, description=__doc__.split('\n')[0])
    ap.add_argument('verb')                           # validated against ALL_VERBS below (no argparse choices here,
    ap.add_argument('--accept-risk', action='store_true')   # so an unknown verb becomes a JSON refused, not exit 2)
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--adb', default=os.environ.get('ANALOG_ADB') or 'adb')   # a program path, never a device dir
    ap.add_argument('--ggl-setup', default=os.environ.get('ANALOG_GGL_SETUP'))   # accepted, ignored on the N3
    ap.add_argument('--out')
    ap.add_argument('--lock', default=os.environ.get('ANALOG_LOCK') or
                    os.path.join(os.environ.get('TMP') or os.environ.get('TEMP') or '/tmp',
                                 'shramko-analog-goggles.lock'))
    ap.add_argument('--serial')
    ap.add_argument('--expect-device')
    ap.add_argument('--expect-incremental')
    ap.add_argument('--label', default='')
    ap.add_argument('--no-service-mode', action='store_true')

    # Parse. A bad command line (argparse.error) or an unknown/invalid verb or option value becomes a JSON refused
    # object, exit 3 - never a bare argparse exit.
    def refuse_cli(verb, text, reason):
        r = new_result(verb)
        r.update(code='refused', text=text, message=text)
        r['n3']['reason'] = reason
        return emit(r, as_json, 3)

    try:
        a, _unknown = ap.parse_known_args(raw)        # unknown contract options are accepted and ignored
    except _ArgError as e:
        verb = next((t for t in raw if not t.startswith('-')), '?')
        return refuse_cli(verb, 'bad arguments: %s' % e, 'bad_arguments')

    if a.verb not in ALL_VERBS:
        return refuse_cli(a.verb, 'unknown verb %r; the N3 module knows: %s' % (a.verb, ', '.join(ALL_VERBS)),
                          'verb_not_in_n3_v0_6_0')
    if a.label and not LABEL_RE.fullmatch(a.label):
        return refuse_cli(a.verb, '--label: 1 to 40 of A-Z a-z 0-9 . _ -', 'bad_arguments')
    for name in ('serial', 'expect_device'):
        v = getattr(a, name)
        if v is not None and not SERIAL_RE.fullmatch(v):
            return refuse_cli(a.verb, '--%s: 1 to 64 of A-Z a-z 0-9 . _ : -, not starting with -'
                              % name.replace('_', '-'), 'bad_arguments')
    if a.expect_incremental is not None and not INCREMENTAL_RE.fullmatch(a.expect_incremental):
        return refuse_cli(a.verb, '--expect-incremental: 1 to 12 digits', 'bad_arguments')

    verb = a.verb
    result = new_result(verb, a.label)

    def finish(rc):
        result['message'] = result['text']        # the dispatcher reads `message`; `text` is the G3 contract field
        if run.dir:
            (run.dir / 'result.json').write_text(json.dumps(result, indent=1, default=str) + '\n', encoding='utf-8')
        return emit(result, a.json, rc)

    run = Run(a.json, None)

    if verb in VERBS_REFUSED:
        text, reason = VERBS_REFUSED[verb]
        result.update(code='refused', text=text)
        result['n3']['reason'] = reason
        return finish(3)
    if verb != 'status' and not a.accept_risk:
        result.update(code='needs_risk', text='%s changes the goggles: read README.md, then add --accept-risk' % verb)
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

    # The dispatcher already holds the goggles lock (its --lock) and sets ANALOG_LOCK_HELD=1; do not take
    # our own lock then (one USB owner). Standalone, we take it ourselves.
    lock_held = os.environ.get('ANALOG_LOCK_HELD') == '1'
    lock = Path(a.lock)
    have_lock = False
    _DEADLINE = time.monotonic() + PIPELINE_TIMEOUT      # whole-run budget starts now; adb_cmd enforces it
    try:
        bad = (check_sums(HERE)
               + ['%s (not in SHA256SUMS.txt)' % n for n in unlisted_code(HERE)]
               + ['%s (bin/ not pinned)' % n for n in unpinned_bin(HERE)])
        if bad:
            raise Refused('these files differ from the pinned SHA-256: %s; download the release again'
                          % ', '.join(bad[:5]), code='tampered')
        if not lock_held:
            take_lock(lock)
            have_lock = True
        run.say('Shramko Analog FPV Link %s, N3 module: %s (run folder %s)' % (VERSION, verb, out_dir))

        # --- find and identify the N3 ---
        devs = adb_devices(a.adb)
        if devs is None:
            raise Refused('adb does not run (%s): install Android platform-tools or pass --adb' % a.adb)
        if not devs:
            raise Refused('adb sees no device: open a root adb on the N3 (firmware %s) first; nothing was started. '
                          'v0.6.0 brings no new exploit for the N3.' % FIRMWARE_WANT,
                          code='needs_service_mode', reason='no_device')
        if len(devs) != 1:
            raise Refused('more than one adb device: leave only the DJI Goggles N3 connected',
                          reason='more_than_one_device')
        serial = devs[0]
        if not SERIAL_RE.fullmatch(serial):
            raise Refused('the adb device has a serial this program does not pass on: %r' % serial[:64],
                          code='not_goggles3', reason='not_n3')
        if a.serial and serial != a.serial:
            raise Refused('the adb device is %s, not %s' % (serial, a.serial), code='wrong_device')
        if a.expect_device and serial != a.expect_device:
            raise Refused('the adb device is %s, not the expected %s: nothing was changed' % (serial, a.expect_device),
                          code='wrong_device')
        rc, prod_build, _ = sh(a.adb, serial, 'getprop ro.build.product')
        rc2, prod_dev, _ = sh(a.adb, serial, 'getprop ro.product.device')
        pb, pd = prod_build.strip(), prod_dev.strip()
        if PRODUCT_BUILD not in pb and PRODUCT_DEVICE not in pd:
            raise Refused('the adb device is not a DJI Goggles N3 (ro.build.product=%r, ro.product.device=%r)'
                          % (pb[:40], pd[:40]), code='not_goggles3', reason='not_n3')
        result['model'] = pb or pd or PRODUCT_BUILD
        fw, build = read_firmware(a.adb, serial)
        result['firmware'] = fw or None
        if a.expect_incremental and build != a.expect_incremental:
            raise Refused('the goggles have firmware build %s, not the expected %s: nothing was changed'
                          % (build[:40] or '?', a.expect_incremental), code='wrong_device')
        if fw not in FIRMWARE_NAMES:
            raise Refused('the N3 firmware is %s, but the experimental N3 work is only for %s: nothing was changed'
                          % (fw or 'unknown', FIRMWARE_WANT), reason='wrong_firmware')
        if verb in ('try', 'resume') and build != BUILD_WANT:       # status and the ways out work on any build of it
            raise Refused('the N3 firmware build is %s, but %s starts analog only on build %s of %s: nothing was changed'
                          % (build[:40] or 'unknown', verb, BUILD_WANT, FIRMWARE_WANT), reason='wrong_firmware')
        # root adb is the entry; nothing of ours is written without it
        if not is_root(a.adb, serial):
            raise Refused('needs root ADB on %s: the N3 adb shell is not uid 0. Open a root adb first (v0.6.0 brings '
                          'no new exploit); nothing was written.' % FIRMWARE_WANT, reason='needs_root_adb')

        result['n3'].update(product=pb or pd)
        st = read_state(a.adb, serial)
        result.update(state=st['state'], session=st['session'], ours=st['ours'], foreign=st['foreign'],
                      stock_now=(st['state'] == 'not_installed'),
                      needs_power_cycle=(st['state'] == 'temporary_until_power_off'))

        # --- status: read-only ---
        if verb == 'status':
            miss = payload_ready()
            ready = not miss
            result['n3'].update(ready=ready, reason='ok' if ready else 'payload_not_built',
                                payload_missing=miss[:12])
            result.update(ok=True, code='done')
            if st['state'] == 'temporary_until_power_off':
                result['text'] = ('A Try session is live on the N3 (%s); switch the goggles off to stop, or run end '
                                  '(which also deletes the payload), or pause to free the radio/screen.'
                                  % ', '.join(k for k in ('daemon', 'ui', 'radio') if st['ours'][k]))
            elif st['state'] == 'foreign_permanent_present':
                result['text'] = ('A permanent Analog install this module did not create is present on this N3 (%s) - '
                                  'v0.6.0 ships Try only and does not manage it. A reboot returns the radio to stock; '
                                  'use that install\'s own uninstaller. try/resume refuse while it is present.'
                                  % ', '.join(st['foreign']))
            elif ready:
                result['text'] = ('The N3 is on %s with a root adb. Run try for a one-off Analog session (gone at '
                                  'power-off); use pause/resume to hand the radio and screen to the PC screen and back. '
                                  'Permanent Analog is not shipped for the N3 (not confirmed on 0900 by any owner; see '
                                  '%s). Not verified on N3 hardware by us.' % (FIRMWARE_WANT, ISSUE_N3))
            else:
                result['text'] = ('The N3 is on %s with a root adb, but this package ships the payload as source only: '
                                  'build it from source/ with source/build.sh (needs an aarch64 toolchain and, for the '
                                  'radio hooks, arm-none-eabi-gcc), then run try. Permanent Analog is not shipped for '
                                  'the N3 (see %s). Not verified on N3 hardware by us.' % (FIRMWARE_WANT, ISSUE_N3))
            return finish(0)

        # from here: try / end / pause / resume.
        # --- try: start a Try session ---
        if verb == 'try':
            if st['foreign']:
                raise Refused('a /vendor install this module did not create is present (%s); try is refused so it '
                              'never runs someone else\'s root helpers or radio hook. Remove that install first. '
                              'Nothing was changed.' % ', '.join(st['foreign']), reason='not_ours')
            miss = payload_ready()
            if miss:
                result['n3'].update(reason='payload_not_built', payload_missing=miss[:12])
                result.update(code='failed',
                              text='the N3 Try payload is not built into this package (v0.6.0 ships the N3 as source '
                                   'only): build it from source/ with source/build.sh (needs an aarch64 toolchain and, '
                                   'for the radio hooks, arm-none-eabi-gcc), then run try again. Not verified on N3 '
                                   'hardware by us yet (%s). Nothing was written to the goggles.' % ISSUE_N3)
                return finish(1)
            if st['running']:
                result.update(ok=True, code='done', was_running=True,
                              text='A Try session is already running on the N3.')
                result['n3'].update(ready=True, reason='ok')
                return finish(0)
            deploy_and_start(run, a.adb, serial, out_dir)
            st2 = read_state(a.adb, serial)
            daemon_up, ui_up = st2['ours']['daemon'], st2['ours']['ui']
            result.update(ok=daemon_up, code='done' if daemon_up else 'failed', state=st2['state'],
                          session=st2['session'], ours=st2['ours'], stock_now=False,
                          needs_power_cycle=st2['running'], was_running=False)
            result['n3'].update(ready=True, reason='ok' if daemon_up else 'daemon_not_up', ui_preloaded=ui_up)
            if daemon_up and ui_up:
                result['text'] = ('Analog is running: on the N3, open Switch Aircraft -> Analog FPV. Switch the '
                                  'goggles off, or run end, to return to 100%% stock DJI. Not verified on N3 hardware '
                                  'by us yet (%s).' % ISSUE_N3)
            elif daemon_up:
                result['text'] = ('The SDR daemon is up but the overlayed dji_glasses UI was not detected; reopen '
                                  'Switch Aircraft -> Analog FPV, or run end and try again. See the run log.')
            else:
                result['text'] = ('the daemon did not come up; see the run log. Switch the goggles off to be safe.')
            return finish(0 if daemon_up else 1)

        # --- resume: start again from the payload already staged on the N3 (no re-push) ---
        if verb == 'resume':
            if st['running']:
                result.update(ok=True, code='done', state=st['state'], session=st['session'], was_running=True,
                              needs_power_cycle=True)
                result['n3'].update(ready=True, reason='ok', contract_note=CONTRACT_NOTE)
                result['text'] = 'Analog is already running on the N3. ' + CONTRACT_NOTE
                return finish(0)
            if st['foreign']:
                raise Refused('a /vendor install this module did not create is present (%s); resume is refused so it '
                              'never runs someone else\'s root helpers or radio hook. Nothing was changed.'
                              % ', '.join(st['foreign']), reason='not_ours')
            if not staged_on_device(a.adb, serial):
                result['n3'].update(reason='nothing_staged', contract_note=CONTRACT_NOTE)
                result.update(code='refused',
                              text='nothing to resume: no Try payload is staged under /data/local/tmp on the N3 (it '
                                   'was deleted by end, or never started). Run try first. Nothing was changed. '
                                   + CONTRACT_NOTE)
                return finish(3)
            start_engine(run, a.adb, serial, out_dir)
            st2 = read_state(a.adb, serial)
            daemon_up, ui_up = st2['ours']['daemon'], st2['ours']['ui']
            result.update(ok=daemon_up, code='done' if daemon_up else 'failed', state=st2['state'],
                          session=st2['session'], ours=st2['ours'], stock_now=False,
                          needs_power_cycle=st2['running'], was_running=False)
            result['n3'].update(ready=True, reason='ok' if daemon_up else 'daemon_not_up', ui_preloaded=ui_up,
                                contract_note=CONTRACT_NOTE)
            result['text'] = (('Analog resumed from the staged payload: open Switch Aircraft -> Analog FPV. Switch the '
                               'goggles off, or run end, for 100%% stock DJI. ' + CONTRACT_NOTE) if daemon_up else
                              'the daemon did not come up on resume; see the run log. ' + CONTRACT_NOTE)
            return finish(0 if daemon_up else 1)

        # --- pause: stop a running Analog now, keep the staged payload, touch no boot/install ---
        if verb == 'pause':
            was = st['ours']['any']
            if not was and not staged_on_device(a.adb, serial):
                result['n3'].update(reason='nothing_staged', contract_note=CONTRACT_NOTE)
                result.update(code='refused',
                              text='nothing to pause: no Try is running and none is staged under /data/local/tmp on '
                                   'the N3. Run try first. Nothing was changed. ' + CONTRACT_NOTE)
                return finish(3)
            if was:
                stop_radio_ui(run, a.adb, serial)           # reverts even if only the UI/radio (not the daemon) is live
            st2 = read_state(a.adb, serial)
            result.update(ok=True, code='done', state=st2['state'], session=st2['session'], ours=st2['ours'],
                          was_running=was, mode_kept=True, stock_now=(not st2['ours']['any'] and not st2['foreign']),
                          needs_power_cycle=False)
            result['n3'].update(ready=not payload_ready(), reason='ok', contract_note=CONTRACT_NOTE)
            result['text'] = (('Paused: the radio is reverted to stock DJI O4 and the stock UI restored, so the PC '
                               'screen can use the goggles. The Try payload stays staged - run resume to start Analog '
                               'again. No boot setting or install was changed. ' + CONTRACT_NOTE) if was else
                              ('Nothing of ours was running; the radio and UI are stock. The payload is staged - run '
                               'resume to start Analog. ' + CONTRACT_NOTE))
            return finish(0)

        # --- end: stop the Temporary, revert the radio, delete the payload ---
        if verb == 'end':
            was = st['ours']['any']
            if was:
                stop_radio_ui(run, a.adb, serial)
            remove_try_payload(run, a.adb, serial)
            st2 = read_state(a.adb, serial)
            result.update(ok=True, code='done', state=st2['state'], session=st2['session'], ours=st2['ours'],
                          was_running=was, stock_now=(not st2['ours']['any'] and not st2['foreign']),
                          needs_power_cycle=(st2['state'] == 'temporary_until_power_off'))
            result['n3'].update(ready=not payload_ready(), reason='ok')
            result['text'] = ('Stopped: the radio is reverted to stock DJI O4, the stock UI restored, and the Try '
                              'payload deleted from /data/local/tmp. Switch the goggles off to be fully certain '
                              'nothing of ours is left.' if was else
                              'Nothing of ours was running; the Try payload under /data/local/tmp is deleted. The '
                              'radio and UI are stock.')
            return finish(0)
        raise Refused('unhandled verb %s' % verb)      # unreachable (ALL_VERBS guard)
    except Deadline as e:
        result.update(code='failed', text='%s; the goggles were left as they are - switch them off to be safe.' % e,
                      needs_power_cycle=True)
        result['n3']['reason'] = 'timed_out'
        run.say('DEADLINE: %s' % e)
        return finish(1)
    except Refused as e:
        result.update(code=e.code, text=str(e))
        if e.reason:
            result['n3']['reason'] = e.reason
        run.say('REFUSED: %s' % e)
        return finish(3 if e.code not in ('failed',) else 1)
    except Exception as e:  # noqa: BLE001 - the JSON line must still come out
        result.update(code='failed', text='%s: %s. %s' % (type(e).__name__, str(e).rstrip('. '), HELP))
        run.say('FAILED: %s' % result['text'])
        return finish(1)
    finally:
        _DEADLINE = None
        if have_lock:
            free_lock(lock)


if __name__ == '__main__':
    sys.exit(main())
