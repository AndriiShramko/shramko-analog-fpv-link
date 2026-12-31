#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Build the tinkerglass bundles of v0.11.0-alpha from source, byte for byte the same on every run.

    python -X utf8 release/build_bundle_v0.11.0.py --ndk <ndk r27b> --node <node 24.24.0> --out <folder>
        [--mod-dir <analog mod tree>] [--addon <addon folder>] [--platform-repo <tinkerglass clone>] [--target zv902]

The analog mod is the one addon/port.py makes: upstream's version (addon/upstream.json), the borrowed fixes and our own
sources. Without --mod-dir the script makes that tree itself; a tree given with --mod-dir is made a second time from --addon
and has to be the same, file for file. So a tree that anybody changed afterwards is refused, with --new-pin too. A git checkout
of the mod can be given as well; then its commit counts.

The tree also has to be the one named in v0.11.0/menu/orchestrator/bundle_pin.py (upstream's commit, and one SHA-256 over all
files), and the finished zip for Goggles 3 has to have the name and the SHA-256 written there; else nothing is put into --out.
With --new-pin neither is compared: the script prints the lines a new bundle needs in that file (another --tag with it). The
tinkerglass commit, the NDK, Node, the build time and the version text are pinned here. The build runs in a new clone inside a
temporary folder, so nothing left from an earlier build is used.

With our add-on in the tree, the same bundle is built once more from upstream's untouched mod and the two are compared: only
the files in EXPLAINED may differ. Else the script stops. What the add-on changes in the sources is in the package as one
patch, next to the bundle: put on upstream's mod it has to give the tree that was built. --new-pin writes that patch to --out.

What this script changes in the sources before the build, and nothing else:
  1. host/cli/src/build.ts writes SOURCE_DATE_EPOCH instead of the clock into bundle.json ("built").
  2. mod.json of the analog mod loses its "images" (6.5 MB of screenshots for the catalogue). A mod installed from
     upstream's catalogue does not carry them to the goggles either; a local build would.
Packages of the build tool are installed from upstream's lock file (pnpm checks each one's hash) with their install
scripts switched off.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

PLATFORM_URL = 'https://github.com/tinkerglass-org/tinkerglass'
PLATFORM_COMMIT = '0274146026e1a9c7ed356454fd2ff2709ceb27d8'      # SDK 1.6.0; the commit upstream built mod v0.9.0 with
VERSION_SUFFIX = 'dev-0274146'
SOURCE_DATE_EPOCH = '1797808452'                                  # commit time of PLATFORM_COMMIT
MOD_VERSION = '0.11.0'
NDK_REVISION = '27.1.12297006'
NODE_VERSION = 'v24.24.0'
PNPM_VERSION = '12.23.0'
# network and screencast declare Goggles 3 only, so the Goggles N3 bundle has the analog mod and the core
TARGETS = {'zv902': ('analog', 'network', 'screencast'), 'zv300': ('analog',)}
PIN_FILE = Path(__file__).resolve().parent / 'v0.11.0' / 'menu' / 'orchestrator' / 'bundle_pin.py'
ADDON = Path(__file__).resolve().parents[1] / 'addon'
PATCH = PIN_FILE.parents[1] / 'goggles-mods' / 'dist-tinkerglass' / ('tinkerglass-mod-analog-%s-shramko.patch' % MOD_VERSION)
RECEIPT = 'shramko-addon.json'                                    # addon/port.py writes it into a tree it made
# The only files that may differ from the bundle of the untouched mod, and what changes them. Seen by building the mod with
# the borrowed fixes alone and with our features alone; with neither, the bundle is the plain one, byte for byte.
EXPLAINED = {
    'files/mods/analog/analog.so': 'borrowed 0001-0004 (analog waits for the aircraft type), 0006, 0007 (recorder); our `record`',
    'files/mods/analog/assets/radio_hook.bin': 'borrowed 0005 (bounds of packed radio frames)',
    'files/mods/analog/bin/analog_view': 'borrowed 0005; our `tap`',
    'files/mods/analog/bin/channels': 'our `menu`',
    'files/mods/analog/release.json': 'lists the files with their sizes and SHA-256',
    'bundle.json': 'lists the files with their sizes and SHA-256',
}
PIN_TARGET = 'zv902'                                              # the one bundle the package carries
CLOCK_LINE = '    built: new Date().toISOString(),\n'
CLOCK_FIXED = '    built: new Date(Number(process.env.SOURCE_DATE_EPOCH) * 1000).toISOString(),\n'
# a path of the PC that built it, in any file of the bundle
LOCAL_PATH = re.compile(rb'(?<![A-Za-z0-9])[A-Za-z]:[\\/](?:Users|dev|Temp|tmp|work|src)[\\/]|/(?:home|Users)/[a-z]', re.I)


class Stop(Exception):
    pass


def run(cmd, cwd=None, env=None, log=None):
    r = subprocess.run([str(c) for c in cmd], cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    text = r.stdout.decode('utf-8', 'replace')
    if log is not None:
        with open(log, 'a', encoding='utf-8') as f:
            f.write('$ %s\n%s\n' % (' '.join(str(c) for c in cmd), text))
    if r.returncode != 0:
        raise Stop('%s failed (exit %d):\n%s' % (Path(str(cmd[0])).name, r.returncode, text[-3000:]))
    return text


def tree_sha(folder):
    """One SHA-256 for a source tree: the sorted lines `<sha256>  <path>` of its files, .git left out."""
    lines = []
    for p in sorted(folder.rglob('*'), key=lambda q: q.relative_to(folder).as_posix()):
        rel = p.relative_to(folder).as_posix()
        if p.is_file() and rel.split('/')[0] != '.git':
            lines.append('%s  %s\n' % (hashlib.sha256(p.read_bytes()).hexdigest(), rel))
    return hashlib.sha256(''.join(lines).encode('utf-8')).hexdigest()


def read_pin(path=PIN_FILE):
    """The NAME = 'value' lines of bundle_pin.py."""
    return dict(re.findall(r"^([A-Z][A-Z0-9_]*) = '([^'\\\n]*)'$", path.read_text(encoding='utf-8'), re.M))


def port(addon, out, *more):
    """The mod tree that the add-on folder makes now."""
    if not (addon / 'port.py').is_file():
        raise Stop('no port.py in %s: --addon has to name the add-on folder of the repository' % addon)
    run([sys.executable, '-X', 'utf8', addon / 'port.py', '--quiet', *more, '--out', out])
    return out


def content(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob('*') if p.is_file()}


def check_ported(mod_dir, addon, work):
    """Upstream's commit under a tree of addon/port.py. The receipt in the tree is not believed: the tree is made again from
    upstream.json, the borrowed patches and our sources, and every file has to be the same."""
    want = json.loads((addon / 'upstream.json').read_text(encoding='utf-8'))['receiver']
    try:
        said = json.loads((mod_dir / RECEIPT).read_text(encoding='utf-8'))['upstream']
    except (ValueError, KeyError, TypeError):
        raise Stop('--mod-dir: %s cannot be read' % RECEIPT)
    if (said.get('commit'), said.get('tree')) != (want['commit'], want['tree']):
        raise Stop('--mod-dir was made from commit %s, %s names %s' % (said.get('commit'), addon / 'upstream.json',
                                                                       want['commit']))
    with tempfile.TemporaryDirectory(prefix='again-', dir=work, ignore_cleanup_errors=True) as t:
        again, have = content(port(addon, Path(t) / 'mod')), content(mod_dir)
    other = sorted(n for n in set(again) | set(have) if again.get(n) != have.get(n))
    if other:
        raise Stop('--mod-dir is not what %s makes now, %d files differ: %s' % (addon, len(other), ', '.join(other[:8])))
    return want['commit']


def mod_commit(mod_dir, addon=ADDON, work=None):
    """The commit of upstream's mod under this tree: a git checkout says it, a tree of addon/port.py is checked; else None."""
    if (mod_dir / RECEIPT).exists():
        return check_ported(mod_dir, addon, work)
    return run(['git', '-C', mod_dir, 'rev-parse', 'HEAD']).strip() if (mod_dir / '.git').exists() else None


def git(folder, *args):
    return run(['git', '-C', folder, '-c', 'core.autocrlf=false', '-c', 'core.hooksPath=' + os.devnull, '-c', 'user.name=x',
                '-c', 'user.email=x@example.invalid', '-c', 'commit.gpgsign=false', *args])


def write_patch(untouched, mod_dir, path, work):
    """What addon/ changes in upstream's mod, in git's format."""
    with tempfile.TemporaryDirectory(prefix='patch-', dir=work, ignore_cleanup_errors=True) as t:
        t = Path(t)
        for folder, step in ((untouched, ('commit', '-q', '-m', 'x')), (mod_dir, None)):
            for p in t.iterdir() if step is None else ():
                if p.name != '.git':
                    shutil.rmtree(p) if p.is_dir() else p.unlink()
            shutil.copytree(folder, t, dirs_exist_ok=True, ignore=shutil.ignore_patterns('.git'))
            if step:
                git(t, 'init', '-q', '.')
            git(t, 'add', '-A', '-f', '.')
            if step:
                git(t, *step)
        git(t, 'diff', '--cached', '--full-index', '--no-renames', '--no-ext-diff', '--no-color', '--src-prefix=a/',
            '--dst-prefix=b/', '--output=%s' % path.resolve(), 'HEAD')


def check_patch(untouched, path, mod_dir, work):
    """Stop unless the patch in the package turns upstream's mod into the tree the bundle is built from."""
    with tempfile.TemporaryDirectory(prefix='apply-', dir=work, ignore_cleanup_errors=True) as t:
        tree = Path(t) / 'mod'
        shutil.copytree(untouched, tree)
        git(tree, 'init', '-q', '.')
        git(tree, 'apply', '--whitespace=nowarn', path.resolve())
        shutil.rmtree(tree / '.git', onerror=lambda f, p, _: (os.chmod(p, 0o700), f(p)))
        if content(tree) != content(mod_dir):
            raise Stop('%s does not turn the untouched mod into the tree of this bundle' % path.name)


def addon_commit(addon):
    """The last commit that changed the add-on folder. A pin names it, so what is not committed cannot be pinned."""
    if run(['git', '-C', addon, 'status', '--porcelain', '--', '.']).strip():
        raise Stop('%s has changes that are not committed: a pin has to name the commit its source is in' % addon)
    return run(['git', '-C', addon, 'log', '-1', '--format=%H', '--', '.']).strip()


def check_mod(mod_dir, pin, addon=ADDON, work=None):
    """Stop unless the mod tree is the pinned one."""
    commit, sha = mod_commit(mod_dir, addon, work), tree_sha(mod_dir)
    if commit is not None and commit != pin['MOD_COMMIT']:
        raise Stop('--mod-dir is at commit %s, bundle_pin.py names %s' % (commit, pin['MOD_COMMIT']))
    if sha != pin['MOD_TREE_SHA256']:
        raise Stop('the files in --mod-dir have SHA-256 %s, bundle_pin.py names %s: another version, a changed file or '
                   'changed line endings' % (sha, pin['MOD_TREE_SHA256']))


def check_pin(name, sha, pin):
    """Stop unless the finished zip is the pinned one."""
    if (name, sha) != (pin['ZIP'], pin['SHA256']):
        raise Stop('built %s with SHA-256 %s, bundle_pin.py names %s with %s' % (name, sha, pin['ZIP'], pin['SHA256']))


def check_tools(ndk, node):
    props = (ndk / 'source.properties').read_text(encoding='utf-8')
    if 'Pkg.Revision = %s' % NDK_REVISION not in props:
        raise Stop('the NDK in %s is not r27b (%s)' % (ndk, NDK_REVISION))
    have = run([node, '--version']).strip()
    if have != NODE_VERSION:
        raise Stop('Node is %s, not %s' % (have, NODE_VERSION))


def place_mod(src, mod_dir):
    """The mod tree in mods-external/analog of the platform, without the screenshots."""
    ext = src / 'mods-external' / 'analog'
    if ext.exists():
        shutil.rmtree(ext)
    shutil.copytree(mod_dir, ext, ignore=shutil.ignore_patterns('.git'))
    manifest = ext / 'mod.json'
    man = json.loads(manifest.read_text(encoding='utf-8'))
    if man.get('id') != 'analog' or not str(man.get('version', '')).startswith(MOD_VERSION):
        raise Stop('--mod-dir is not the analog mod %s' % MOD_VERSION)
    man.pop('images', None)
    manifest.write_bytes((json.dumps(man, indent=2, ensure_ascii=False) + '\n').encode('utf-8'))


def prepare(work, platform_repo, node, store, log):
    """The platform at its commit, ready to build. Returns (tree, environment)."""
    src = work / 'tinkerglass'
    run(['git', '-c', 'core.autocrlf=false', 'clone', '--quiet', '--no-checkout', platform_repo, src], log=log)
    run(['git', '-C', src, 'config', 'core.autocrlf', 'false'], log=log)
    run(['git', '-C', src, 'config', 'core.abbrev', '7'], log=log)      # bundle.json "git": the same length everywhere
    run(['git', '-C', src, 'checkout', '--quiet', '--detach', PLATFORM_COMMIT], log=log)
    build_ts = src / 'host' / 'cli' / 'src' / 'build.ts'
    text = build_ts.read_bytes().decode('utf-8')
    if text.count(CLOCK_LINE) != 1:
        raise Stop('build.ts of the platform is not the one this script knows')
    build_ts.write_bytes(text.replace(CLOCK_LINE, CLOCK_FIXED).encode('utf-8'))
    env = {k: v for k, v in os.environ.items() if not k.startswith(('TG_', 'npm_', 'NODE_', 'ANDROID_'))}
    env.update(SOURCE_DATE_EPOCH=SOURCE_DATE_EPOCH, TG_VERSION_SUFFIX=VERSION_SUFFIX, CI='1',
               COREPACK_ENABLE_DOWNLOAD_PROMPT='0', PATH=str(node.parent) + os.pathsep + os.environ['PATH'])
    corepack = next((p for p in (node.parent / 'node_modules' / 'corepack' / 'dist' / 'corepack.js',
                                 node.parent.parent / 'lib' / 'node_modules' / 'corepack' / 'dist' / 'corepack.js')
                     if p.is_file()), None)
    if corepack is None:
        raise Stop('no corepack next to %s' % node)
    pnpm = [node, corepack, 'pnpm']
    if run(pnpm + ['--version'], cwd=src, env=env).split()[-1] != PNPM_VERSION:
        raise Stop('pnpm is not %s' % PNPM_VERSION)
    run(pnpm + ['install', '--frozen-lockfile', '--ignore-scripts', '--store-dir', store], cwd=src, env=env, log=log)
    return src, env


def build(src, env, node, mod_dir, target, log):
    """The zip that the platform builds with this mod tree."""
    place_mod(src, mod_dir)
    out = src / 'out'
    shutil.rmtree(out, ignore_errors=True)
    run([node, 'host/cli/src/main.ts', 'dev', 'build', '--no-cache', '--platform=%s' % target,
         '--only=%s' % ','.join(TARGETS[target])], cwd=src, env=env, log=log)
    zips = sorted(out.glob('tinkerglass-*.zip'))
    if len(zips) != 1:
        raise Stop('the build for %s wrote %d zips' % (target, len(zips)))
    return zips[0]


def bare(value, said):
    """bundle.json or release.json without the sizes and sums of files. The lists of capabilities go into `said`."""
    if isinstance(value, dict):
        said += [value['capabilities']] if 'capabilities' in value else []
        return {k: bare(v, said) for k, v in value.items() if k not in ('sha256', 'size', 'capabilities')}
    return [bare(v, said) for v in value] if isinstance(value, list) else value


def compare(plain, ours):
    """(files that differ from the bundle of the untouched mod, capabilities ours has besides). Stop at any difference that
    EXPLAINED does not name, and at another text in the two lists than one more capability at the end."""
    with zipfile.ZipFile(plain) as a, zipfile.ZipFile(ours) as b:
        one, two = ({n: z.read(n) for n in z.namelist()} for z in (a, b))
    other = sorted(n for n in set(one) | set(two) if one.get(n) != two.get(n))
    odd = [n for n in other if n not in EXPLAINED or n not in one or n not in two]
    if odd:
        raise Stop('differs from the bundle of the untouched mod, and nothing explains it: %s' % ', '.join(odd))
    more = []
    for n in (n for n in other if n.endswith('.json')):
        was, now = [], []
        if bare(json.loads(one[n]), was) != bare(json.loads(two[n]), now) or \
                any(y[:len(x)] != x for x, y in zip(was, now)) or len(was) != len(now):
            raise Stop('%s: more than sizes and sums differs from the bundle of the untouched mod' % n)
        more += [line for x, y in zip(was, now) for line in y[len(x):] if line not in more]
    return other, more


def check_zip(path, target):
    """bundle.json is what we asked for, every file has its listed hash, and none names a path of this PC."""
    with zipfile.ZipFile(path) as z:
        meta = json.loads(z.read('bundle.json').decode('utf-8'))
        have = [m['manifest']['id'] for m in meta['mods'] if not m['manifest']['id'].startswith('core.')]
        if meta.get('platform', 'zv902') != target or sorted(have) != sorted(TARGETS[target]):
            raise Stop('%s: platform %s with %s' % (path.name, meta.get('platform'), have))
        listed = meta['runtime']['files'] + [f for m in meta['mods'] for f in m['files']]
        for f in listed:
            data = z.read('files/' + f['path'])
            if hashlib.sha256(data).hexdigest() != f['sha256'] or len(data) != f['size']:
                raise Stop('%s: %s is not what bundle.json says' % (path.name, f['path']))
            hit = LOCAL_PATH.search(data)
            if hit:
                raise Stop('%s: %s names a path of this PC (%r)' % (path.name, f['path'], hit.group(0)[:40]))
        return meta, len(listed), sum(f['size'] for f in listed)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--mod-dir', type=Path, help='a tree of addon/port.py, or a checkout of the mod (default: made from --addon)')
    ap.add_argument('--addon', type=Path, default=ADDON, help='the add-on folder (default: addon/ of this repository)')
    ap.add_argument('--out', required=True, type=Path)
    ap.add_argument('--ndk', type=Path, default=os.environ.get('ANDROID_NDK_HOME'))
    ap.add_argument('--node', type=Path, default=shutil.which('node'))
    ap.add_argument('--platform-repo', default=PLATFORM_URL, help='a clone that has the pinned commit (default: GitHub)')
    ap.add_argument('--target', choices=sorted(TARGETS), action='append', help='default: both')
    ap.add_argument('--tag', help='the end of the zip names (default: TAG in bundle_pin.py)')
    ap.add_argument('--new-pin', action='store_true', help='compare nothing, print the lines for bundle_pin.py')
    ap.add_argument('--store', type=Path, help='pnpm store to reuse (default: inside the temporary folder)')
    ap.add_argument('--work', type=Path, help='parent of the temporary build folder')
    a = ap.parse_args(argv)
    try:
        if not a.ndk or not a.node:
            raise Stop('--ndk and --node are needed')
        node, ndk, addon = Path(a.node).resolve(), Path(a.ndk).resolve(), a.addon.resolve()
        check_tools(ndk, node)
        pin = read_pin()
        a.out.mkdir(parents=True, exist_ok=True)
        log = a.out.resolve() / 'build.log'
        with tempfile.TemporaryDirectory(prefix='bundle-', dir=a.work, ignore_cleanup_errors=True) as t:
            work = Path(t).resolve()
            mod_dir = a.mod_dir.resolve() if a.mod_dir else port(addon, work / 'mod')
            if a.new_pin:
                commit = mod_commit(mod_dir, addon, work)
                if commit is None:
                    raise Stop('--mod-dir is neither a git checkout nor a tree of addon/port.py: nothing says which version it is')
            else:
                check_mod(mod_dir, pin, addon, work)
            ported = (mod_dir / RECEIPT).exists()
            source = addon_commit(addon) if ported and a.new_pin else ''
            if ported:
                untouched, patch = port(addon, work / 'untouched', '--pristine'), a.out.resolve() / PATCH.name if a.new_pin else PATCH
                if a.new_pin:
                    write_patch(untouched, mod_dir, patch, work)
                check_patch(untouched, patch, mod_dir, work)
            src, env = prepare(work, a.platform_repo, node, a.store.resolve() if a.store else work / 'store', log)
            env['ANDROID_NDK_HOME'] = str(ndk)
            print('platform %s, mod tree sha256 %s' % (PLATFORM_COMMIT, tree_sha(mod_dir)))
            for target in a.target or sorted(TARGETS, reverse=True):
                made = work / ('%s.zip' % target)
                shutil.copyfile(build(src, env, node, mod_dir, target, log), made)
                meta, files, size = check_zip(made, target)
                tag = a.tag or pin['TAG']
                name = 'tinkerglass-%s-%s-%s.zip' % (meta['version'], target, tag)
                sha = hashlib.sha256(made.read_bytes()).hexdigest()
                if target == PIN_TARGET and not a.new_pin:
                    check_pin(name, sha, pin)
                if ported:
                    other, more = compare(build(src, env, node, untouched, target, log), made)
                shutil.copyfile(made, a.out / name)
                print('%s  %s  (%d bytes, %d files, %d bytes unpacked)' % (sha, name, made.stat().st_size, files, size))
                if ported:
                    print('against the untouched mod, %d of %d files differ:' % (len(other), files + 1))
                    print('\n'.join(['  %s: %s' % (n, EXPLAINED[n]) for n in other]
                                    + ['  its capabilities also say: %s' % m for m in more]))
                if target == PIN_TARGET and a.new_pin:
                    print('\n'.join("%s = '%s'" % kv for kv in (
                        ('VERSION', meta['version']), ('TAG', tag), ('ZIP', name), ('SHA256', sha),
                        ('MOD_COMMIT', commit), ('MOD_TREE_SHA256', tree_sha(mod_dir)), ('ADDON_COMMIT', source))))
    except (Stop, OSError) as e:
        print('STOPPED: %s' % e, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
