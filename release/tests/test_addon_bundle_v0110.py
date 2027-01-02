# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks of the v0.11.0 bundle with our add-on in it (no goggles, no network): the build takes only the tree that
addon/ makes, only the files our layer explains differ from the bundle of the untouched mod, and the texts of the package
say what is in the bundle.
Run: python -X utf8 -m pytest -q release/tests/test_addon_bundle_v0110.py"""
import importlib.util
import json
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

RELEASE = Path(__file__).resolve().parents[1]
PKG = RELEASE / 'v0.11.0'
DIST = PKG / 'menu/goggles-mods/dist-tinkerglass'


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


b = load(RELEASE / 'build_bundle_v0.11.0.py', 'build_bundle_v0110_addon')
PIN = b.read_pin()

# ------------------------------------------------------------------------------------------------ the tree
# A stand-in for addon/port.py: the same inputs (upstream.json, borrowed/, src/), the same options, the same receipt.
PORT = '''import argparse, json, pathlib
here = pathlib.Path(__file__).parent
ap = argparse.ArgumentParser()
for o in ('--quiet', '--pristine'):
    ap.add_argument(o, action='store_true')
ap.add_argument('--out', type=pathlib.Path)
a = ap.parse_args()
up = json.loads((here / 'upstream.json').read_text())['receiver']
a.out.mkdir(parents=True)
(a.out / 'view.c').write_bytes(b'int lines;\\n')
if not a.pristine:
    (a.out / 'view.c').write_bytes(b'int lines;\\n' + b''.join(p.read_bytes() for p in sorted((here / 'borrowed').iterdir())))
    (a.out / 'tap.c').write_bytes((here / 'src/tap.c').read_bytes())
    (a.out / 'shramko-addon.json').write_text(json.dumps({'upstream': up}))
'''


@pytest.fixture
def addon(tmp_path):
    folder = tmp_path / 'repo' / 'addon'
    for name, text in (('port.py', PORT), ('borrowed/0001-a.patch', 'int borrowed;\n'), ('src/tap.c', 'int tap;\n'),
                       ('upstream.json', json.dumps({'receiver': {'commit': 'c' * 40, 'tree': 'e' * 40}}))):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(text.encode())
    return folder


def test_a_tree_of_the_addon_is_taken_and_names_upstreams_commit(addon, tmp_path):
    mod = b.port(addon, tmp_path / 'mod')
    assert b.mod_commit(mod, addon, tmp_path) == 'c' * 40
    b.check_mod(mod, {'MOD_COMMIT': 'c' * 40, 'MOD_TREE_SHA256': b.tree_sha(mod)}, addon, tmp_path)
    with pytest.raises(b.Stop, match='is at commit'):
        b.check_mod(mod, {'MOD_COMMIT': 'd' * 40, 'MOD_TREE_SHA256': b.tree_sha(mod)}, addon, tmp_path)
    with pytest.raises(b.Stop, match='SHA-256'):
        b.check_mod(mod, {'MOD_COMMIT': 'c' * 40, 'MOD_TREE_SHA256': '0' * 64}, addon, tmp_path)


@pytest.mark.parametrize('where, name, text, word', [
    ('mod', 'view.c', 'int lines, more;\n', 'view.c'),                          # a changed file of theirs
    ('mod', 'tap.c', 'int tap, more;\n', 'tap.c'),                              # a changed file of ours
    ('mod', 'evil.c', 'int more;\n', 'evil.c'),                                 # one more file
    ('mod', 'shramko-addon.json', '{"upstream": {"commit": "x"}}', 'was made from commit x'),
    ('mod', 'shramko-addon.json', 'nothing', 'cannot be read'),
    ('addon', 'src/tap.c', 'int tap, more;\n', 'tap.c'),                        # the add-on went on after the tree was made
    ('addon', 'borrowed/0001-a.patch', 'int borrowed, more;\n', 'view.c'),
    ('addon', 'borrowed/0002-b.patch', 'int two;\n', 'view.c'),
    ('addon', 'upstream.json', '{"receiver": {"commit": "%s", "tree": "%s"}}' % ('d' * 40, 'e' * 40), 'names ' + 'd' * 40),
])
def test_a_changed_tree_is_refused_with_and_without_a_new_pin(addon, tmp_path, where, name, text, word):
    mod = b.port(addon, tmp_path / 'mod')
    ((mod if where == 'mod' else addon) / name).write_bytes(text.encode())
    with pytest.raises(b.Stop, match=re.escape(word)):              # what --new-pin asks
        b.mod_commit(mod, addon, tmp_path)
    with pytest.raises(b.Stop, match=re.escape(word)):              # and a pin somebody made to fit does not help
        b.check_mod(mod, {'MOD_COMMIT': 'c' * 40, 'MOD_TREE_SHA256': b.tree_sha(mod)}, addon, tmp_path)


def test_a_missing_file_is_refused(addon, tmp_path):
    mod = b.port(addon, tmp_path / 'mod')
    (mod / 'tap.c').unlink()
    with pytest.raises(b.Stop, match='1 files differ: tap.c'):
        b.mod_commit(mod, addon, tmp_path)


def test_a_pin_names_only_a_committed_addon(addon):
    root = addon.parent
    git = ['git', '-C', str(root), '-c', 'user.name=x', '-c', 'user.email=x@example.invalid', '-c', 'core.hooksPath=',
           '-c', 'core.autocrlf=false', '-c', 'commit.gpgsign=false']
    subprocess.run(['git', 'init', '-q', str(root)], check=True)
    subprocess.run(git + ['add', '.'], check=True)
    subprocess.run(git + ['commit', '-q', '-m', 'addon'], check=True)
    head = subprocess.run(git + ['rev-parse', 'HEAD'], check=True, capture_output=True, text=True).stdout.strip()
    assert b.addon_commit(addon) == head
    (addon / 'src/tap.c').write_bytes(b'int tap, more;\n')
    with pytest.raises(b.Stop, match='not committed'):
        b.addon_commit(addon)


def test_the_patch_in_the_package_has_to_give_the_built_tree(addon, tmp_path):
    mod, untouched = b.port(addon, tmp_path / 'mod'), b.port(addon, tmp_path / 'untouched', '--pristine')
    patch = tmp_path / 'x.patch'
    b.write_patch(untouched, mod, patch, tmp_path)
    b.check_patch(untouched, patch, mod, tmp_path)
    (mod / 'tap.c').write_bytes(b'int other;\n')
    with pytest.raises(b.Stop, match='does not turn'):
        b.check_patch(untouched, patch, mod, tmp_path)


# ------------------------------------------------------------------------------------------------ against the untouched mod
def bundle(path, change=None, caps=('a', 'b'), text='Analog'):
    """A small bundle. change: {name: content} on top."""
    files = {n: b'theirs' for n in ('files/bin/tgd', *b.EXPLAINED) if not n.endswith('.json')}
    files.update(change or {})
    listed = [{'path': n, 'size': len(d), 'sha256': str(hash(d))} for n, d in sorted(files.items())]
    mod = {'manifest': {'id': 'analog', 'name': text, 'capabilities': list(caps)}, 'files': listed}
    files['files/mods/analog/release.json'] = json.dumps(mod).encode()
    files['bundle.json'] = json.dumps({'mods': [mod]}).encode()
    with zipfile.ZipFile(path, 'w') as z:
        for n in sorted(files):
            z.writestr(zipfile.ZipInfo(n, (1980, 1, 1, 0, 0, 0)), files[n])
    return path


OURS = {'files/mods/analog/bin/analog_view': b'with the tap'}


def test_only_explained_files_may_differ(tmp_path):
    plain = bundle(tmp_path / 'plain.zip')
    assert b.compare(plain, bundle(tmp_path / 'same.zip')) == ([], [])
    other, more = b.compare(plain, bundle(tmp_path / 'ours.zip', OURS))
    assert other == ['bundle.json', 'files/mods/analog/bin/analog_view', 'files/mods/analog/release.json'] and more == []
    assert b.compare(plain, bundle(tmp_path / 'said.zip', OURS, caps=('a', 'b', 'tap')))[1] == ['tap']


@pytest.mark.parametrize('kind', [dict(change={'files/bin/tgd': b'changed'}), dict(change={'files/bin/new': b'x'}),
                                  dict(text='Another name'), dict(caps=('a',)), dict(caps=('b', 'a')), dict(caps=('tap', 'a', 'b'))])
def test_any_other_difference_stops_the_build(tmp_path, kind):
    kind = dict(kind, change=dict(OURS, **kind.get('change', {})))
    with pytest.raises(b.Stop, match='untouched mod'):
        b.compare(bundle(tmp_path / 'plain.zip'), bundle(tmp_path / 'ours.zip', **kind))


# ------------------------------------------------------------------------------------------------ the package
def flat(name):
    return ' '.join((PKG / name).read_text(encoding='utf-8').split())


def test_the_texts_say_what_is_in_the_bundle():
    with zipfile.ZipFile(DIST / PIN['ZIP']) as z:
        assert b'Searching: OK works when it ends' in z.read('files/mods/analog/bin/channels')
        assert b'shramko-fpv-ar-tap' in z.read('files/mods/analog/bin/analog_view')
    readme, dist = flat('README.md'), flat('menu/goggles-mods/dist-tinkerglass/README.md')
    notices = flat('NOTICE.md'), flat('menu/goggles-mods/dist-tinkerglass/NOTICE.tinkerglass')
    credits = (RELEASE.parent / 'CREDITS.md').read_text(encoding='utf-8')
    for text in (readme, dist, *notices):
        assert not re.search(r'no program (in it )?is changed', text, re.I) and 'is not in this build' not in text
    assert 'built from their source without a change' not in credits
    for text in (dist, *notices):
        assert re.search(r'modified by Andrii Shramko between 2026-12-28 and 2026-12-31', text, re.I)
    for text in (readme, dist):
        assert '`shramko-fpv-ar-tap`' in text and 'local socket' in text
    for text in (dist, notices[0], credits):
        assert 'https://github.com/MacieGx' in text and 'https://github.com/MangoLambda' in text
    for n in b.EXPLAINED:
        assert n.replace('files/', '', 1).rsplit('/', 1)[-1] in dist
    with zipfile.ZipFile(DIST / PIN['ZIP']) as z:
        mods = [m['manifest'] for m in json.loads(z.read('bundle.json'))['mods']]
    told = any('local socket' in c for m in mods if m['id'] == 'analog' for c in m['capabilities'])
    assert ('does not name the local socket yet' in dist) is not told


def test_the_readme_does_not_lend_v0110_the_checks_of_older_versions():
    text = flat('README.md')
    head, checked = text.split('## Checked on real goggles')
    assert '**How this version was checked.** On one pair of DJI Goggles 3, firmware 01.00.1600, 31 December 2026 to 2 January 2027:' in head
    assert 'The rest of this package is checked on a PC.' in head
    assert text.count('**Permanent with this version,** on the same goggles, 2 January 2027: `install` took 51 s') == 1
    assert checked.strip().startswith('**These are checks of earlier versions.**')
    assert 'the files in this zip' not in checked and 'is the same that was checked above' not in checked


def test_package_and_source_are_one_commit():
    """addon/ here is the one the bundle was built from: nobody can change it without a new bundle."""
    def git(*args):
        return subprocess.run(['git', '-C', str(RELEASE.parent), *args], capture_output=True, text=True)
    pinned = git('rev-parse', '--verify', '--quiet', PIN['ADDON_COMMIT'] + ':addon')
    if pinned.returncode:
        pytest.skip('the commit of the pin is not in this clone')
    assert git('rev-parse', 'HEAD:addon').stdout == pinned.stdout
    assert git('status', '--porcelain', '--', 'addon').stdout == ''


def test_the_package_carries_the_source_of_what_we_changed():
    text = (DIST / b.PATCH.name).read_text(encoding='utf-8')
    assert [p.name for p in DIST.glob('*.patch')] == [b.PATCH.name] and b.PATCH.name in flat('NOTICE.md')
    changed = set(re.findall(r'^\+\+\+ b/(.+)$', text, re.M))
    assert {'view/shramko_tap.c', 'view/far_tap.h', 'view/shramko_menu.h', 'view/shramko_record.h', 'shramko-addon.json'} <= changed
    assert PIN['MOD_COMMIT'] in text and re.fullmatch('[0-9a-f]{40}', PIN['ADDON_COMMIT'])
    git = shutil.which('git')
    names = subprocess.run([git, 'apply', '--numstat', str(DIST / b.PATCH.name)], capture_output=True, text=True,
                           cwd=DIST.anchor, check=True).stdout.split()[2::3]
    assert set(names) == changed
