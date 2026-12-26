# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks of the analog channel (contract 1): signature with domain separation, every rule, zip checks and
the signer end to end with a throwaway key. Run: python -X utf8 -m pytest -q release/tests/test_channel.py"""
import copy
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

CH = Path(__file__).resolve().parents[1] / 'channel'
sys.path.insert(0, str(CH))
import sign_channel  # noqa: E402

cl = sign_channel.cl     # the very module the signer uses (it loads channel_lib by path)
MAIN_KEYS = set(cl.PERMANENT_KEYS)     # as shipped, before any test patches it


def make_zip(members):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        for name, data in members.items():
            z.writestr(zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0)), data)    # fixed time: the same bytes every call
    return buf.getvalue()


def base_doc():
    src = json.loads((CH / 'channel-source.json').read_text(encoding='utf-8'))
    src.pop('_note')
    return dict(src, type=cl.TYPE, contract=1, serial=5, published='2026-12-13T15:00:00Z')


@pytest.fixture
def key(monkeypatch):
    k = Ed25519PrivateKey.generate()
    pub = k.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    monkeypatch.setattr(cl, 'TRUSTED', {'test-key': pub})
    return k


@pytest.fixture(autouse=True)
def test_key_may_publish_permanent(monkeypatch):
    monkeypatch.setattr(cl, 'PERMANENT_KEYS', {'test-key'})


def test_permanent_needs_the_main_key(key, monkeypatch):
    monkeypatch.setattr(cl, 'PERMANENT_KEYS', {'mainpc-2026-12'})
    body = cl.dump(base_doc())
    with pytest.raises(cl.ChannelError, match='may not publish a Permanent'):
        cl.verify_bytes(body, key.sign(cl.DOMAIN + body))
    d = base_doc()
    for v in d['firmwares'][0]['versions']:     # only Temporary left: another trusted key may sign it
        v['status'] = 'withdrawn'
    body = cl.dump(d)
    cl.verify_bytes(body, key.sign(cl.DOMAIN + body))


def test_main_key_is_trusted():
    assert MAIN_KEYS == {'mainpc-2026-12'} and MAIN_KEYS <= set(cl.TRUSTED)


def test_source_is_valid():
    cl.validate(base_doc())


def test_trusted_keys_are_the_agreed_ones():
    assert cl.TRUSTED == {
        'mainpc-2026-12': 'e0ccf3d058580853d959675e989da6e4b1081f663fe6afdb6ba32a33be1a3071',
        'laptop-2026-12': 'a4e84f41879d8f2e76a616d1dd4efe615136be3a72c770658a84e0ff20b05400'}


def test_roundtrip_and_tamper(key):
    body = cl.dump(base_doc())
    sig = key.sign(cl.DOMAIN + body)
    doc, name = cl.verify_bytes(body, sig)
    assert name == 'test-key' and doc['serial'] == 5
    bad = body.replace(b'"recommended"', b'"recommendeD"', 1)
    with pytest.raises(cl.ChannelError, match='no trusted key'):
        cl.verify_bytes(bad, sig)


def test_no_domain_no_trust(key):
    body = cl.dump(base_doc())
    with pytest.raises(cl.ChannelError, match='no trusted key'):
        cl.verify_bytes(body, key.sign(body))       # a manifest-style signature over the plain bytes


def test_untrusted_key_refused(key):
    body = cl.dump(base_doc())
    other = Ed25519PrivateKey.generate()
    with pytest.raises(cl.ChannelError, match='no trusted key'):
        cl.verify_bytes(body, other.sign(cl.DOMAIN + body))


def test_not_canonical_refused(key):
    body = json.dumps(base_doc()).encode()
    with pytest.raises(cl.ChannelError, match='canonical'):
        cl.verify_bytes(body, key.sign(cl.DOMAIN + body))


def test_same_serial_other_bytes_refused(key):
    a = cl.dump(base_doc())
    d = base_doc()
    v16(d)['status_text'] = 'changed'
    b = cl.dump(d)
    seen = (5, hashlib.sha256(a).hexdigest())
    cl.verify_bytes(a, key.sign(cl.DOMAIN + a), seen=seen)
    with pytest.raises(cl.ChannelError, match='other bytes'):
        cl.verify_bytes(b, key.sign(cl.DOMAIN + b), seen=seen)


def test_all_withdrawn_firmware_allowed():
    d = base_doc()
    for v in d['firmwares'][0]['versions']:
        v['status'] = 'withdrawn'
    cl.validate(d)


def test_seen_serial_is_the_floor(key):
    """A caller that passes what it saw but forgets min_serial still never goes back to an older channel."""
    body = cl.dump(base_doc())
    with pytest.raises(cl.ChannelError, match='lower'):
        cl.verify_bytes(body, key.sign(cl.DOMAIN + body), seen=(base_doc()['serial'] + 1, '0' * 64))


def test_lower_serial_refused(key):
    body = cl.dump(base_doc())
    with pytest.raises(cl.ChannelError, match='lower'):
        cl.verify_bytes(body, key.sign(cl.DOMAIN + body), min_serial=6)


def v16(doc):
    return doc['firmwares'][0]['versions'][0]


@pytest.mark.parametrize('change, match', [
    (lambda d: v16(d).update(zip_url='https://evil.example/x.zip'), 'zip_url'),
    (lambda d: v16(d).update(zip_url=cl.ZIP_PREFIX + 'v1/../../x.zip'), 'zip_url'),
    (lambda d: v16(d).update(notes_url='https://github.com/someone/else'), 'notes_url'),
    (lambda d: v16(d).update(notes_url=cl.NOTES_PREFIX + '../../attacker/x/releases/download/t/setup.exe'),
     'notes_url'),
    (lambda d: v16(d).update(notes_url=cl.NOTES_PREFIX + 'releases/tag/v1?x=1'), 'notes_url'),
    (lambda d: v16(d).update(zip_url=cl.ZIP_PREFIX + 'v1/sub/x.zip'), 'zip_url'),
    (lambda d: v16(d)['entry'].update(path='pkg/other.py'), 'entry'),
    (lambda d: v16(d)['entry'].update(kind='powershell'), 'entry'),
    (lambda d: d.update(published='2026-99-99T99:99:99Z'), 'published'),
    (lambda d: v16(d).update(headline='x' * 121), 'headline'),
    (lambda d: v16(d).update(status_text='a\x1bb'), 'status_text'),
    (lambda d: v16(d).update(limits=['x'] * 7), 'limits'),
    (lambda d: d['firmwares'][1]['versions'][1].update(status='great'), 'status must be'),
    (lambda d: v16(d).update(modes=['permanent', 'permanent']), 'modes'),
    (lambda d: v16(d).update(extra=1), 'exactly'),
    (lambda d: v16(d).update(features=[]), 'features'),
    (lambda d: v16(d).update(features=['pause', 'pause']), 'features'),
    (lambda d: v16(d).update(features=['Pause']), 'features'),
    (lambda d: v16(d).update(features='pause'), 'features'),
    (lambda d: v16(d).update(features=['x'] * 17), 'features'),
    (lambda d: v16(d).update(features=[1]), 'features'),
    (lambda d: v16(d)['entry'].update(path='../x.py'), 'entry'),
    (lambda d: v16(d)['entry'].update(kind='exe'), 'entry'),
    (lambda d: v16(d).update(zip_sha256='A' * 64), 'zip_sha256'),
    (lambda d: [v.update(status='old') for v in d['firmwares'][0]['versions'] if v['status'] == 'recommended'], 'recommended'),
    (lambda d: d['firmwares'][0].update(incremental='32055'), 'incremental'),
    (lambda d: d.update(type='other'), 'type'),
    (lambda d: d.update(serial=0), 'serial'),
    (lambda d: d.update(serial=True), 'serial'),
    (lambda d: d.update(serial=10 ** 10), 'serial'),
    (lambda d: v16(d).update(adb_version='latest'), 'adb_version'),
    (lambda d: v16(d).update(writes=[]), 'writes'),
    (lambda d: v16(d).update(writes=['/data/tinkerglass/', '/data/../system/']), 'writes'),
    (lambda d: v16(d).update(writes=['data/tinkerglass/']), 'writes'),
    (lambda d: v16(d).update(writes=['/vendor/tinkerglass/', '/data/tinkerglass/']), 'writes'),
    (lambda d: v16(d).update(writes=['/data//x']), 'writes'),
    (lambda d: v16(d).update(headline='a\u202eb'), 'headline'),          # text-direction mark
    (lambda d: v16(d).update(status_text='a\nb'), 'status_text'),
    (lambda d: v16(d).update(limits=['a\tb']), 'limits'),
    (lambda d: v16(d).update(headline='a\ud800'), 'headline'),           # lone surrogate
    (lambda d: v16(d).update(headline='a\x85b'), 'headline'),            # C1 control
    (lambda d: v16(d).update(modes=[{'x': 1}]), 'wrong type'),
    (lambda d: v16(d)['entry'].update(kind=['python']), 'wrong type'),
    (lambda d: d['firmwares'][0].update(name=['x']), 'name|wrong type'),
    (lambda d: v16(d)['entry'].update(path='ANALOG~1/x.py'), 'entry'),
])
def test_rules(change, match):
    d = copy.deepcopy(base_doc())
    change(d)
    with pytest.raises(cl.ChannelError, match=match):
        cl.validate(d)


def version_for(data, entry='pkg/run.py'):
    return {'version': 'v9.9.9', 'zip_size': len(data), 'zip_sha256': hashlib.sha256(data).hexdigest(),
            'entry': {'kind': 'python', 'path': entry, 'protocol': 'menu-cli/1'}}


def test_zip_ok():
    data = make_zip({'pkg/run.py': 'print(1)', 'pkg/README.md': 'x'})
    cl.check_zip(data, version_for(data))


@pytest.mark.parametrize('members, entry, match', [
    ({'pkg/../evil.py': 'x', 'pkg/run.py': 'x'}, 'pkg/run.py', 'unsafe'),
    ({'/abs.py': 'x', 'pkg/run.py': 'x'}, 'pkg/run.py', 'unsafe'),
    ({'pkg/other.py': 'x'}, 'pkg/run.py', 'not in the zip'),
    ({'pkg/CON': 'x', 'pkg/run.py': 'x'}, 'pkg/run.py', 'unsafe'),
    ({'pkg/nul.txt': 'x', 'pkg/run.py': 'x'}, 'pkg/run.py', 'unsafe'),
    ({'pkg/x./y.txt': 'x', 'pkg/run.py': 'x'}, 'pkg/run.py', 'unsafe'),
    ({'pkg/RUN.py': 'x', 'pkg/run.py': 'x'}, 'pkg/run.py', 'twice'),
    ({'PKG~1/run.py': 'x', 'pkg/run.py': 'x'}, 'pkg/run.py', 'unsafe'),        # 8.3 alias of another folder
    ({'pkg/COM\u00b9.txt': 'x', 'pkg/run.py': 'x'}, 'pkg/run.py', 'unsafe'),   # a device on Windows
    ({'pkg/a<b': 'x', 'pkg/run.py': 'x'}, 'pkg/run.py', 'unsafe'),
])
def test_zip_bad(members, entry, match):
    data = make_zip(members)
    with pytest.raises(cl.ChannelError, match=match):
        cl.check_zip(data, version_for(data, entry))


def test_zip_symlink_refused():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('pkg/run.py', 'x')
        info = zipfile.ZipInfo('pkg/link')
        info.external_attr = (0o120777 << 16)
        z.writestr(info, '/etc/passwd')
    data = buf.getvalue()
    with pytest.raises(cl.ChannelError, match='plain file'):
        cl.check_zip(data, version_for(data))


def test_zip_duplicate_name_refused():
    import warnings
    buf = io.BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        with zipfile.ZipFile(buf, 'w') as z:
            z.writestr('pkg/run.py', 'a')
            z.writestr('pkg/run.py', 'b')
    data = buf.getvalue()
    with pytest.raises(cl.ChannelError, match='twice'):
        cl.check_zip(data, version_for(data))


def test_zip_unicode_path_extra_refused():
    import struct
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('pkg/run.py', 'x')
        info = zipfile.ZipInfo('pkg/a.txt')
        name = b'../../evil.dll'
        info.extra = struct.pack('<HHB', 0x7075, 5 + len(name), 1) + b'\0\0\0\0' + name
        z.writestr(info, 'x')
    data = buf.getvalue()
    with pytest.raises(cl.ChannelError, match='second name'):
        cl.check_zip(data, version_for(data))


def test_zip_local_name_mismatch_refused():
    data = bytearray(make_zip({'pkg/run.py': 'x', 'pkg/aaa.txt': 'x'}))
    j = data.index(b'pkg/aaa.txt')                       # first occurrence is the local header's name
    data[j:j + 11] = b'../aaa.txt\0'[:11]
    data = bytes(data)
    with pytest.raises(cl.ChannelError, match='cannot be read|unsafe'):
        cl.check_zip(data, version_for(bytes(data)))


def test_zip_wrong_hash():
    data = make_zip({'pkg/run.py': 'x'})
    v = version_for(data)
    v['zip_sha256'] = '0' * 64
    with pytest.raises(cl.ChannelError, match='sha256'):
        cl.check_zip(data, v)


def test_signer_end_to_end(key, tmp_path, monkeypatch):
    zips = tmp_path / 'zips'
    zips.mkdir()
    src = base_doc()
    for k in ('type', 'contract', 'serial', 'published'):
        src.pop(k)
    # One stub per unique zip, and every version (firmwares AND models) gets the size and sha of its
    # own zip: a zip shared by two versions (the N3 model reuses the Goggles 3 package) must agree, or
    # the signer refuses it. Iterate the signer's own all_versions, and take the numbers from the stub
    # we build, never a hard-coded size, so adding a version to the source cannot leave this stale.
    probe = dict(src, type=cl.TYPE, contract=cl.CONTRACT, serial=7, published='x')
    built = {}
    for _label, v in cl.all_versions(probe):
        name = v['zip_url'].rsplit('/', 1)[1]
        if name not in built:
            data = make_zip({v['entry']['path']: 'x'})
            (zips / name).write_bytes(data)
            built[name] = (len(data), hashlib.sha256(data).hexdigest())
        v['zip_size'], v['zip_sha256'] = built[name]
    (tmp_path / 'src.json').write_text(json.dumps(src), encoding='utf-8')
    seed = key.private_bytes_raw() if hasattr(key, 'private_bytes_raw') else None
    if seed is None:
        from cryptography.hazmat.primitives.serialization import NoEncryption, PrivateFormat
        seed = key.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    (tmp_path / 'seed').write_bytes(seed)
    out = tmp_path / 'out'
    rc = sign_channel.main([str(tmp_path / 'src.json'), '--out', str(out), '--key', str(tmp_path / 'seed'),
                            '--serial', '7', '--zips', str(zips), '--published', '2026-12-13T15:00:00Z',
                            '--offline'])
    assert rc == 0
    doc, name = cl.verify_bytes((out / 'analog-channel.json').read_bytes(),
                                (out / 'analog-channel.json.sig').read_bytes(), min_serial=7)
    assert doc['serial'] == 7 and name == 'test-key'
    # a zip that changed after the source was written: nothing is signed
    first = src['firmwares'][0]['versions'][0]
    (zips / first['zip_url'].rsplit('/', 1)[1]).write_bytes(make_zip({first['entry']['path']: 'changed'}))
    out2 = tmp_path / 'out2'
    rc = sign_channel.main([str(tmp_path / 'src.json'), '--out', str(out2), '--key', str(tmp_path / 'seed'),
                            '--serial', '8', '--zips', str(zips), '--offline'])
    assert rc == 1 and not out2.exists()
    # a serial not above what is published: nothing is signed
    (zips / first['zip_url'].rsplit('/', 1)[1]).write_bytes(make_zip({first['entry']['path']: 'x'}))
    monkeypatch.setattr(sign_channel, 'published_serial', lambda: 9)
    out3 = tmp_path / 'out3'
    rc = sign_channel.main([str(tmp_path / 'src.json'), '--out', str(out3), '--key', str(tmp_path / 'seed'),
                            '--serial', '9', '--zips', str(zips)])
    assert rc == 1 and not out3.exists()
    rc = sign_channel.main([str(tmp_path / 'src.json'), '--out', str(out3), '--key', str(tmp_path / 'seed'),
                            '--zips', str(zips)])
    assert rc == 0
    assert cl.verify_bytes((out3 / 'analog-channel.json').read_bytes(),
                           (out3 / 'analog-channel.json.sig').read_bytes())[0]['serial'] == 10


def test_signer_refuses_untrusted_key(tmp_path, monkeypatch):
    monkeypatch.setattr(cl, 'TRUSTED', {'someone': '00' * 32})
    (tmp_path / 'seed').write_bytes(b'\x01' * 32)
    rc = sign_channel.main([str(CH / 'channel-source.json'), '--out', str(tmp_path / 'o'), '--key',
                            str(tmp_path / 'seed'), '--serial', '1', '--offline'])
    assert rc == 1 and not (tmp_path / 'o').exists()


def test_features_are_optional():
    """v0.5.2 names what its CLI offers beyond contract 1; a version without the key stays valid (older ones)."""
    doc = base_doc()
    with_f = [v for fw in doc['firmwares'] for v in fw['versions'] if 'features' in v]
    assert with_f and all(v['features'] == ['ours', 'session', 'pause', 'resume'] for v in with_f)
    assert any('features' not in v for fw in doc['firmwares'] for v in fw['versions'])
    cl.validate(doc)


# ------------------------------------------------------------------ since serial 6: the models section (N3, Goggles 2)
def with_models(**over):
    d = base_doc()
    v = copy.deepcopy(d['firmwares'][0]['versions'][0])
    v['tested_live'] = False
    m = {'product': 'e3t_zv300', 'name': 'DJI Goggles N3', 'needs': 'root-adb',
         'firmwares': [{'name': '01.00.0900', 'incremental': '12345', 'versions': [v]}]}
    m.update(over)
    d['models'] = [m]
    return d


def test_models_section_valid_and_signed(key):
    d = with_models()
    cl.validate(d)
    body = cl.dump(d)
    got, _ = cl.verify_bytes(body, key.sign(cl.DOMAIN + body))
    assert got['models'][0]['product'] == 'e3t_zv300'
    assert [label for label, _ in cl.all_versions(got)][-1] == 'e3t_zv300 01.00.0900'


@pytest.mark.parametrize('over, match', [
    ({'product': 'e3t_zv902'}, 'never e3t_zv902'),
    ({'product': 'zv300'}, 'like e3t_zv300'),
    ({'needs': 'nothing'}, 'needs must be one of'),
    ({'name': 'N3\n'}, 'printable ASCII'),
    ({'firmwares': []}, 'list of 1 to 20'),
    ({'extra': 1}, 'each model has exactly'),
])
def test_models_rules(over, match):
    with pytest.raises(cl.ChannelError, match=match):
        cl.validate(with_models(**over))


def test_model_version_needs_tested_live():
    d = with_models()
    del d['models'][0]['firmwares'][0]['versions'][0]['tested_live']
    with pytest.raises(cl.ChannelError, match='each version has exactly'):
        cl.validate(d)
    d = with_models()
    d['models'][0]['firmwares'][0]['versions'][0]['tested_live'] = 'no'
    with pytest.raises(cl.ChannelError, match='tested_live must be true or false'):
        cl.validate(d)


def test_goggles3_version_may_not_carry_tested_live():
    d = base_doc()
    d['firmwares'][0]['versions'][0]['tested_live'] = True
    with pytest.raises(cl.ChannelError, match='each version has exactly'):
        cl.validate(d)


def test_model_permanent_needs_the_main_key(key, monkeypatch):
    monkeypatch.setattr(cl, 'PERMANENT_KEYS', {'mainpc-2026-12'})
    d = with_models()
    for v in d['firmwares'][0]['versions']:     # Goggles 3 only Temporary: the model's Permanent alone must refuse
        v['status'] = 'withdrawn'
    body = cl.dump(d)
    with pytest.raises(cl.ChannelError, match='may not publish a Permanent'):
        cl.verify_bytes(body, key.sign(cl.DOMAIN + body))


def test_unknown_top_level_key_still_refused():
    d = base_doc()
    d['other'] = []
    with pytest.raises(cl.ChannelError, match='top-level keys'):
        cl.validate(d)
