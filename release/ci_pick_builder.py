#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pick the zip builder for the release-zip workflow (.github/workflows/release-zip.yml). Standard library only.

    python -X utf8 -I release/ci_pick_builder.py            (reads EVENT, REF_NAME, INPUT_PACKAGE from the environment)

A tag push v<X.Y.Z>[-suffix] builds with release/build_zip_v<X.Y.Z>.py. By hand (workflow_dispatch) the package is a
version X.Y.Z (same builder) or oneclick-v0.4 (release/oneclick-v0.4/build_zip.py, the 01.00.1400 one-click).
Anything else, or a builder that is not in the repository, stops the run before anything is built.
It writes builder=<path> and name=<artifact name> to $GITHUB_OUTPUT (or prints them when that is not set).
Idea and first version of the release workflow: #126 by yagiznartTR (issue #94).
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPECIAL = {'oneclick-v0.4': 'release/oneclick-v0.4/build_zip.py'}
TAG_RE = re.compile(r'v(\d{1,3}\.\d{1,3}\.\d{1,3})(?:-[A-Za-z0-9.]{1,32})?')
VERSION_RE = re.compile(r'\d{1,3}\.\d{1,3}\.\d{1,3}')


def pick(event, ref_name, package, root=ROOT):
    """(builder path relative to the repository, artifact name), or raise ValueError with the reason."""
    if event == 'push':
        m = TAG_RE.fullmatch(ref_name or '')
        if not m:
            raise ValueError('tag %r is not v<X.Y.Z>[-suffix]' % (ref_name or '')[:80])
        key = m.group(1)
    elif event == 'workflow_dispatch':
        key = (package or '').strip()
        if key not in SPECIAL and not VERSION_RE.fullmatch(key):
            raise ValueError('package %r is not X.Y.Z or one of %s' % (key[:80], ', '.join(sorted(SPECIAL))))
    else:
        raise ValueError('event %r does not build a release zip' % (event or '')[:40])
    builder = SPECIAL.get(key) or 'release/build_zip_v%s.py' % key
    if not os.path.isfile(os.path.join(root, *builder.split('/'))):
        raise ValueError('no builder %s in the repository' % builder)
    name = key if key in SPECIAL else 'v' + key
    return builder, name


def main():
    try:
        builder, name = pick(os.environ.get('EVENT'), os.environ.get('REF_NAME'), os.environ.get('INPUT_PACKAGE'))
    except ValueError as e:
        print('release-zip: %s' % e, file=sys.stderr)
        return 1
    lines = 'builder=%s\nname=%s\n' % (builder, name)
    out = os.environ.get('GITHUB_OUTPUT')
    if out:
        with open(out, 'a', encoding='utf-8') as f:
            f.write(lines)
    print(lines, end='')
    return 0


if __name__ == '__main__':
    sys.exit(main())
