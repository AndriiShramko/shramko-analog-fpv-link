# SPDX-License-Identifier: AGPL-3.0-or-later
"""The analog channel, contract 1: its rules in one place, for sign_channel.py, verify_channel.py and the tests.

The channel tells Shramko Goggles Link which analog versions exist for which goggles firmware. It is a signed JSON
file on the `channel` branch of this repository (docs/goggles-link-contract.md). Anything a program does with it starts
from verify_bytes(): the signature over the bytes as fetched, then the JSON, then every rule below. Standard library
only, except the Ed25519 check, which needs the `cryptography` package here (the program has its own).
"""
import datetime
import hashlib
import io
import json
import re
import struct
import zipfile

TYPE = 'shramko-analog-channel'
CONTRACT = 1
DOMAIN = b'shramko-analog-channel/1\n'     # signed: DOMAIN + the file's bytes (never the manifest's plain bytes)
REPO = 'AndriiShramko/shramko-analog-fpv-link'
ZIP_PREFIX = 'https://github.com/%s/releases/download/' % REPO
NOTES_PREFIX = 'https://github.com/%s/' % REPO
RAW_URL = 'https://raw.githubusercontent.com/%s/channel/analog-channel.json' % REPO
CDN_URL = 'https://cdn.jsdelivr.net/gh/%s@channel/analog-channel.json' % REPO
TRUSTED = {     # raw 32-byte Ed25519 public keys; one valid signature is enough. Another set means another contract.
    'mainpc-2026-12': 'e0ccf3d058580853d959675e989da6e4b1081f663fe6afdb6ba32a33be1a3071',
    'laptop-2026-12': 'a4e84f41879d8f2e76a616d1dd4efe615136be3a72c770658a84e0ff20b05400',
}
PERMANENT_KEYS = {'mainpc-2026-12'}     # a channel offering a Permanent version must be signed by one of these
STATUSES = ('recommended', 'test', 'old', 'withdrawn')
MODES = ('temporary', 'permanent')
ENTRIES = {('python', 'menu-cli/1'): 'analog_cli.py', ('powershell', 'oneclick/1'): '_oneclick/launcher.ps1'}
FIRMWARES = {'01.00.1400': '32055', '01.00.1600': '38460'}     # ro.build.version.incremental of each
MAX_FILE = 256 * 1024
TOP_KEYS = {'type', 'contract', 'serial', 'published', 'firmwares'}
TOP_OPTIONAL = {'models'}       # since serial 6 (v0.6.0): goggles other than Goggles 3; Goggles Link up to 1.8.0 ignores it
MODEL_KEYS = {'product', 'name', 'needs', 'firmwares'}
MODEL_NEEDS = ('root-adb', 'root-adb-openg2')
MODEL_VERSION_KEYS = {'tested_live'}    # every model version says whether we ran it on such goggles ourselves
MAX_SERIAL = 9999999999        # at most 10 digits: Shramko Goggles Link reads no longer serial
FW_KEYS = {'name', 'incremental', 'versions'}
VERSION_KEYS = {'version', 'status', 'modes', 'colour', 'zip_url', 'zip_size', 'zip_sha256', 'entry',
                'min_ggl_version', 'headline', 'status_text', 'limits', 'notes_url', 'adb_version', 'writes'}
VERSION_OPTIONAL = {'features'}     # since v0.5.2: what its CLI offers beyond contract 1 (a program may ignore it)
FEATURE_RE = r'[a-z][a-z0-9_]{0,31}'
ENTRY_KEYS = {'kind', 'path', 'protocol'}


class ChannelError(Exception):
    pass


def _need(cond, text):
    if not cond:
        raise ChannelError(text)


def _text(v, cap, where):
    # printable ASCII only: no line breaks, tabs, text-direction marks or lone surrogates a panel could be fooled by
    _need(isinstance(v, str) and 0 < len(v) <= cap and re.fullmatch(r'[\x20-\x7e]+', v) is not None,
          '%s: text of 1 to %d printable ASCII characters' % (where, cap))


WIN_DEVICES = {'con', 'prn', 'aux', 'nul', 'conin$', 'conout$'} | {'%s%d' % (d, i) for d in ('com', 'lpt')
                                                                   for i in range(10)}


def _safe_rel(path):
    """A relative path that unpacks inside its folder on Windows and Linux alike: no absolute path, drive, backslash,
    '.' or '..', no part ending in a dot or space (Windows drops them), no device name (CON, NUL, COM1, ...)."""
    # ASCII only (COM\u00b9 is a device on Windows too), no ~ (8.3 names such as ANALOG~1 alias another folder),
    # none of the characters Windows refuses in a name
    if not (isinstance(path, str) and path and path.isascii() and not path.startswith('/')
            and not re.search(r'[\\:<>"|?*~\x00-\x1f\x7f]', path)):
        return False
    for part in path.split('/'):
        if part in ('', '.', '..') or part[-1] in '. ' or part.split('.')[0].strip().lower() in WIN_DEVICES:
            return False
    return True


def _repo_url_ok(url, prefix):
    """A URL under one of our prefixes whose rest is a plain safe path (and for notes, an optional #anchor): nothing
    a browser or a downloader could resolve outside the repository."""
    if not (isinstance(url, str) and url.startswith(prefix) and len(url) <= 300):
        return False
    rest, _, anchor = url[len(prefix):].partition('#')
    return (_safe_rel(rest) and re.fullmatch(r'[A-Za-z0-9._/-]+', rest) is not None
            and re.fullmatch(r'[A-Za-z0-9._-]*', anchor) is not None)


def _goggles_path_ok(x):
    """An absolute path on the goggles: a folder (and all under it) ends with '/', anything else is one file."""
    if not isinstance(x, str) or len(x) > 200 or not re.fullmatch(r'/[A-Za-z0-9._/-]+', x):
        return False
    parts = x.strip('/').split('/')
    return all(p not in ('', '.', '..') for p in parts)


def validate(doc):
    """Every rule of contract 1 on a parsed channel. Raises ChannelError with the first broken rule (a value of the
    wrong type too, never another exception)."""
    try:
        _validate(doc)
    except (TypeError, KeyError, AttributeError, IndexError) as e:
        raise ChannelError('a value of the wrong type or shape: %s' % e) from None


def _validate(doc):
    _need(isinstance(doc, dict), 'the channel is not a JSON object')
    _need(TOP_KEYS <= set(doc) <= TOP_KEYS | TOP_OPTIONAL,
          'top-level keys must be exactly %s, and may have %s' % (sorted(TOP_KEYS), sorted(TOP_OPTIONAL)))
    _need(doc['type'] == TYPE, 'type must be %s' % TYPE)
    _need(doc['contract'] == CONTRACT and type(doc['contract']) is int, 'contract must be %d' % CONTRACT)
    _need(type(doc['serial']) is int and 1 <= doc['serial'] <= MAX_SERIAL,
          'serial must be a whole number from 1 to %d' % MAX_SERIAL)
    _need(isinstance(doc['published'], str) and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ', doc['published'])
          and _date_ok(doc['published']), 'published must be UTC like 2026-12-13T15:00:00Z')
    fws = doc['firmwares']
    _need(isinstance(fws, list) and fws, 'firmwares must be a non-empty list')
    seen_fw = set()
    for fw in fws:
        _need(isinstance(fw, dict) and set(fw) == FW_KEYS, 'each firmware has exactly %s' % sorted(FW_KEYS))
        name = fw['name']
        _need(FIRMWARES.get(name) == fw['incremental'], 'firmware %r: name and incremental must be one of %s'
              % (name, FIRMWARES))
        _need(name not in seen_fw, 'firmware %s is listed twice' % name)
        seen_fw.add(name)
        vs = fw['versions']
        _need(isinstance(vs, list) and vs, '%s: versions must be a non-empty list' % name)
        live = [v for v in vs if isinstance(v, dict) and v.get('status') != 'withdrawn']
        _need(not live or any(v.get('status') == 'recommended' for v in live),
              '%s: a firmware with versions that are not withdrawn needs a recommended one' % name)
        _check_versions(vs, name, VERSION_KEYS)
    if 'models' in doc:
        _check_models(doc['models'])
    return doc


def _check_versions(vs, name, keys):
    """The rules of one firmware's versions (`keys`: the keys each must have)."""
    seen_v = set()
    for v in vs:
        where = '%s %s' % (name, v.get('version') if isinstance(v, dict) else '?')
        _need(isinstance(v, dict) and keys <= set(v) <= keys | VERSION_OPTIONAL,
              '%s: each version has exactly %s, and may have %s' % (where, sorted(keys), sorted(VERSION_OPTIONAL)))
        _need(isinstance(v['version'], str) and re.fullmatch(r'v\d+\.\d+\.\d+(-[a-z0-9.]+)?', v['version']),
              '%s: version like v0.5.1-alpha' % where)
        _need(v['version'] not in seen_v, '%s: listed twice' % where)
        seen_v.add(v['version'])
        _need(v['status'] in STATUSES, '%s: status must be one of %s' % (where, STATUSES))
        m = v['modes']
        _need(isinstance(m, list) and m and len(set(m)) == len(m) and all(x in MODES for x in m),
              '%s: modes must be a list of %s' % (where, MODES))
        _need(type(v['colour']) is bool, '%s: colour must be true or false' % where)
        url = v['zip_url']
        _need(_repo_url_ok(url, ZIP_PREFIX) and '#' not in url and url.endswith('.zip')
              and url[len(ZIP_PREFIX):].count('/') == 1,
              '%s: zip_url must be %s<tag>/<file>.zip' % (where, ZIP_PREFIX))
        _need(type(v['zip_size']) is int and 0 < v['zip_size'] <= 512 * 1024 * 1024, '%s: zip_size' % where)
        _need(isinstance(v['zip_sha256'], str) and re.fullmatch(r'[0-9a-f]{64}', v['zip_sha256']),
              '%s: zip_sha256 must be 64 lowercase hex digits' % where)
        e = v['entry']
        _need(isinstance(e, dict) and set(e) == ENTRY_KEYS and (e.get('kind'), e.get('protocol')) in ENTRIES
              and _safe_rel(e['path'])
              and ('/' + e['path']).endswith('/' + ENTRIES[(e['kind'], e['protocol'])]),
              '%s: entry must be one of %s with a safe path to that file' % (where, ENTRIES))
        _need(isinstance(v['min_ggl_version'], str) and re.fullmatch(r'\d+\.\d+\.\d+', v['min_ggl_version']),
              '%s: min_ggl_version like 1.7.1' % where)
        _text(v['headline'], 120, where + ' headline')
        _text(v['status_text'], 300, where + ' status_text')
        lim = v['limits']
        _need(isinstance(lim, list) and len(lim) <= 6, '%s: limits is a list of up to 6 lines' % where)
        for i, line in enumerate(lim):
            _text(line, 200, '%s limits[%d]' % (where, i))
        _need(_repo_url_ok(v['notes_url'], NOTES_PREFIX),
              '%s: notes_url must be a plain path under %s' % (where, NOTES_PREFIX))
        _need(isinstance(v['adb_version'], str) and re.fullmatch(r'\d{1,3}\.\d{1,3}\.\d{1,3}-\d{1,12}', v['adb_version']),
              '%s: adb_version is what `adb version` printed, like 37.0.3-16887417' % where)
        if 'features' in v:
            f = v['features']
            _need(isinstance(f, list) and 1 <= len(f) <= 16 and len(set(f)) == len(f)
                  and all(isinstance(x, str) and re.fullmatch(FEATURE_RE, x) for x in f),
                  '%s: features is a list of 1 to 16 different words (a-z 0-9 _)' % where)
        w = v['writes']
        _need(isinstance(w, list) and 1 <= len(w) <= 32 and all(_goggles_path_ok(x) for x in w)
              and w == sorted(set(w)),
              '%s: writes is a sorted list of 1 to 32 absolute goggles paths (a folder ends with /)' % where)
        if 'tested_live' in keys:
            _need(type(v['tested_live']) is bool, '%s: tested_live must be true or false' % where)


def _check_models(models):
    """The optional models section: goggles other than Goggles 3, each with its own firmwares and versions. The same
    version rules as Goggles 3, plus tested_live."""
    _need(isinstance(models, list) and 1 <= len(models) <= 10, 'models must be a list of 1 to 10')
    seen = set()
    for m in models:
        _need(isinstance(m, dict) and set(m) == MODEL_KEYS, 'each model has exactly %s' % sorted(MODEL_KEYS))
        prod = m['product']
        _need(isinstance(prod, str) and re.fullmatch(r'e3t_zv\d{3}', prod) is not None and prod != 'e3t_zv902',
              'model product %r: like e3t_zv300, never e3t_zv902 (Goggles 3 is in firmwares)' % (prod,))
        _need(prod not in seen, 'model %s is listed twice' % prod)
        seen.add(prod)
        _text(m['name'], 40, prod + ' name')
        _need(m['needs'] in MODEL_NEEDS, '%s: needs must be one of %s' % (prod, MODEL_NEEDS))
        fws = m['firmwares']
        _need(isinstance(fws, list) and 1 <= len(fws) <= 20, '%s: firmwares must be a list of 1 to 20' % prod)
        seen_fw = set()
        for fw in fws:
            _need(isinstance(fw, dict) and set(fw) == FW_KEYS,
                  '%s: each firmware has exactly %s' % (prod, sorted(FW_KEYS)))
            _need(isinstance(fw['name'], str) and re.fullmatch(r'\d\d\.\d\d\.\d{4}', fw['name']) is not None,
                  '%s: firmware name like 01.00.0900' % prod)
            _need(isinstance(fw['incremental'], str)
                  and re.fullmatch(r'[0-9A-Za-z._-]{1,40}', fw['incremental']) is not None,
                  '%s %s: incremental is what ro.build.version.incremental says' % (prod, fw['name']))
            _need(fw['incremental'] not in seen_fw, '%s: firmware %s listed twice' % (prod, fw['incremental']))
            seen_fw.add(fw['incremental'])
            vs = fw['versions']
            _need(isinstance(vs, list) and vs, '%s %s: versions must be a non-empty list' % (prod, fw['name']))
            _check_versions(vs, '%s %s' % (prod, fw['name']), VERSION_KEYS | MODEL_VERSION_KEYS)


def all_versions(doc):
    """(label, version) for every version in the channel: Goggles 3 firmwares, then each model's."""
    for fw in doc['firmwares']:
        for v in fw['versions']:
            yield fw['name'], v
    for m in doc.get('models', []):
        for fw in m['firmwares']:
            for v in fw['versions']:
                yield '%s %s' % (m['product'], fw['name']), v


def _date_ok(s):
    try:
        datetime.datetime.strptime(s, '%Y-%m-%dT%H:%M:%SZ')
        return True
    except ValueError:
        return False


def dump(doc):
    """The exact bytes that are signed and published: ASCII, one-space indent, the keys in a fixed order."""
    return (json.dumps(doc, indent=1, ensure_ascii=True, sort_keys=True) + '\n').encode('ascii')


def verify_signature(data, sig, trusted=None):
    """The name of the key whose signature over DOMAIN + data is valid, or None."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    if not isinstance(sig, (bytes, bytearray)) or len(sig) != 64:
        return None
    for name, hexkey in sorted((trusted or TRUSTED).items()):
        try:
            Ed25519PublicKey.from_public_bytes(bytes.fromhex(hexkey)).verify(bytes(sig), DOMAIN + data)
            return name
        except InvalidSignature:
            continue
    return None


def verify_bytes(data, sig, trusted=None, min_serial=0, seen=None):
    """What a program does with a fetched channel: size, signature over the bytes as fetched, then parse, then rules,
    then the serial against the highest one it has seen. `seen` is (serial, sha256 of the bytes) it verified before:
    the same serial with other bytes is refused. Our own tools also insist on the canonical form (dump).
    Returns (doc, key name)."""
    _need(isinstance(data, (bytes, bytearray)) and 0 < len(data) <= MAX_FILE, 'channel file empty or too big')
    key = verify_signature(bytes(data), sig, trusted)
    _need(key is not None, 'no trusted key signed these bytes')
    try:
        doc = json.loads(bytes(data).decode('ascii'))
    except (UnicodeDecodeError, ValueError) as e:
        raise ChannelError('signed but not ASCII JSON: %s' % e) from None
    validate(doc)
    _need(key in PERMANENT_KEYS or not any('permanent' in v['modes'] and v['status'] != 'withdrawn'
                                           for _, v in all_versions(doc)),
          'signed by %s, which may not publish a Permanent version' % key)
    _need(dump(doc) == bytes(data), 'signed but not in the canonical form (keys sorted, one-space indent, ASCII)')
    if seen:
        min_serial = max(min_serial, seen[0])     # what was seen is the floor, whether or not the caller says so
        _need(doc['serial'] != seen[0] or hashlib.sha256(bytes(data)).hexdigest() == seen[1],
              'serial %d was seen before with other bytes' % doc['serial'])
    _need(doc['serial'] >= min_serial, 'serial %d is lower than %d seen before: an old channel' % (doc['serial'],
                                                                                                  min_serial))
    return doc, key


BAD_EXTRA = {0x7075, 0x6375}     # Info-ZIP unicode path and comment: another name some unzippers would use


def _extra_ids(extra):
    ids, i = set(), 0
    while i + 4 <= len(extra):
        hid, size = struct.unpack('<HH', extra[i:i + 4])
        ids.add(hid)
        i += 4 + size
    return ids


def check_zip(data, version):
    """A downloaded zip against its channel entry: size, sha256, every member safe and readable (that also compares
    each local header's name with the central directory's and checks the CRC), no two names that are one file on
    Windows, no second name in an extra field, the entry file there."""
    where = version['version']
    _need(len(data) == version['zip_size'], '%s: size %d, the channel says %d' % (where, len(data),
                                                                                version['zip_size']))
    got = hashlib.sha256(data).hexdigest()
    _need(got == version['zip_sha256'], '%s: sha256 %s, the channel says %s' % (where, got, version['zip_sha256']))
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names, folded = set(), set()
        for info in z.infolist():
            _need(_safe_rel(info.filename.rstrip('/')), '%s: unsafe member %r' % (where, info.filename))
            kind = (info.external_attr >> 16) & 0o170000
            _need(kind in (0, 0o100000, 0o040000), '%s: member %r is not a plain file or folder' % (where,
                                                                                                    info.filename))
            _need(not (_extra_ids(info.extra) & BAD_EXTRA), '%s: member %r carries a second name' % (where,
                                                                                                    info.filename))
            key = info.filename.rstrip('/').casefold()
            _need(key not in folded, '%s: member %r is listed twice (Windows ignores case)' % (where, info.filename))
            folded.add(key)
            try:
                with z.open(info) as f:
                    while f.read(1 << 20):
                        pass
            except (zipfile.BadZipFile, OSError, NotImplementedError) as e:
                raise ChannelError('%s: member %r cannot be read as listed: %s' % (where, info.filename, e)) from None
            names.add(info.filename)
        _need(version['entry']['path'] in names, '%s: entry %s is not in the zip' % (where, version['entry']['path']))
    return got
