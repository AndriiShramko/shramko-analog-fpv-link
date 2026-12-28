#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Build the tinkerglass bundles of v0.8.0-alpha from source, byte for byte the same on every run.

    python -X utf8 release/build_bundle_v0.8.0.py --mod-dir <analog mod tree> --ndk <ndk r27b> --node <node 24.24.0>
                                                 --out <folder> [--platform-repo <tinkerglass clone>] [--target zv902]

--mod-dir is a complete tree of the analog mod (its mod.json at the top): upstream v0.9.0 as it is, or the tree that
addon/port.py writes. Everything else is pinned here: the tinkerglass commit, the NDK, Node, the build time and the
version text. The build runs in a new clone inside a temporary folder, so nothing left from an earlier build is used.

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
MOD_VERSION = '0.9.0'
NDK_REVISION = '27.1.12297006'
NODE_VERSION = 'v24.24.0'
PNPM_VERSION = '12.23.0'
# network and screencast declare Goggles 3 only, so the Goggles N3 bundle has the analog mod and the core
TARGETS = {'zv902': ('analog', 'network', 'screencast'), 'zv300': ('analog',)}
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


def check_tools(ndk, node):
    props = (ndk / 'source.properties').read_text(encoding='utf-8')
    if 'Pkg.Revision = %s' % NDK_REVISION not in props:
        raise Stop('the NDK in %s is not r27b (%s)' % (ndk, NDK_REVISION))
    have = run([node, '--version']).strip()
    if have != NODE_VERSION:
        raise Stop('Node is %s, not %s' % (have, NODE_VERSION))


def prepare(work, platform_repo, mod_dir, node, store, log):
    """The platform at its commit with the mod tree in mods-external/analog. Returns (tree, environment)."""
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
    ext = src / 'mods-external' / 'analog'
    shutil.copytree(mod_dir, ext, ignore=shutil.ignore_patterns('.git'))
    manifest = ext / 'mod.json'
    man = json.loads(manifest.read_text(encoding='utf-8'))
    if man.get('id') != 'analog' or not str(man.get('version', '')).startswith(MOD_VERSION):
        raise Stop('--mod-dir is not the analog mod %s' % MOD_VERSION)
    man.pop('images', None)
    manifest.write_bytes((json.dumps(man, indent=2, ensure_ascii=False) + '\n').encode('utf-8'))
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
    ap.add_argument('--mod-dir', required=True, type=Path)
    ap.add_argument('--out', required=True, type=Path)
    ap.add_argument('--ndk', type=Path, default=os.environ.get('ANDROID_NDK_HOME'))
    ap.add_argument('--node', type=Path, default=shutil.which('node'))
    ap.add_argument('--platform-repo', default=PLATFORM_URL, help='a clone that has the pinned commit (default: GitHub)')
    ap.add_argument('--target', choices=sorted(TARGETS), action='append', help='default: both')
    ap.add_argument('--tag', default='shramko2', help='the end of the zip names')
    ap.add_argument('--store', type=Path, help='pnpm store to reuse (default: inside the temporary folder)')
    ap.add_argument('--work', type=Path, help='parent of the temporary build folder')
    a = ap.parse_args(argv)
    try:
        if not a.ndk or not a.node:
            raise Stop('--ndk and --node are needed')
        mod_dir, node, ndk = a.mod_dir.resolve(), Path(a.node).resolve(), Path(a.ndk).resolve()
        check_tools(ndk, node)
        a.out.mkdir(parents=True, exist_ok=True)
        log = a.out.resolve() / 'build.log'
        with tempfile.TemporaryDirectory(prefix='bundle-', dir=a.work, ignore_cleanup_errors=True) as t:
            work = Path(t).resolve()
            src, env = prepare(work, a.platform_repo, mod_dir, node, a.store.resolve() if a.store else work / 'store', log)
            env['ANDROID_NDK_HOME'] = str(ndk)
            print('platform %s, mod tree sha256 %s' % (PLATFORM_COMMIT, tree_sha(mod_dir)))
            for target in a.target or sorted(TARGETS, reverse=True):
                out = src / 'out'
                shutil.rmtree(out, ignore_errors=True)
                run([node, 'host/cli/src/main.ts', 'dev', 'build', '--no-cache', '--platform=%s' % target,
                     '--only=%s' % ','.join(TARGETS[target])], cwd=src, env=env, log=log)
                zips = sorted(out.glob('tinkerglass-*.zip'))
                if len(zips) != 1:
                    raise Stop('the build for %s wrote %d zips' % (target, len(zips)))
                meta, files, size = check_zip(zips[0], target)
                dst = a.out / ('tinkerglass-%s-%s-%s.zip' % (meta['version'], target, a.tag))
                shutil.copyfile(zips[0], dst)
                print('%s  %s  (%d bytes, %d files, %d bytes unpacked)' % (
                    hashlib.sha256(dst.read_bytes()).hexdigest(), dst.name, dst.stat().st_size, files, size))
    except (Stop, OSError) as e:
        print('STOPPED: %s' % e, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
