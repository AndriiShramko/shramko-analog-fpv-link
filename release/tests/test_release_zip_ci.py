# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks of the release-zip workflow and its builder picker (no network, nothing is built).
Run: python -X utf8 -m pytest -q release/tests/test_release_zip_ci.py"""
import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / '.github' / 'workflows' / 'release-zip.yml'


def load_picker():
    spec = importlib.util.spec_from_file_location('ci_pick_builder', ROOT / 'release' / 'ci_pick_builder.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def wf():
    return WORKFLOW.read_text(encoding='utf-8')


def test_every_action_is_pinned_to_a_full_sha(wf):
    uses = re.findall(r'uses:\s*(\S+)', wf)
    assert uses, 'no actions found'
    for u in uses:
        assert re.fullmatch(r'[\w.-]+/[\w.-]+@[0-9a-f]{40}', u), u


def test_token_is_read_only_and_nothing_is_published(wf):
    code = '\n'.join(ln.split('#', 1)[0] for ln in wf.splitlines())     # comments may name what it does not do
    assert re.search(r'^permissions:\s*\n\s+contents:\s*read\s*$', code, re.M)
    assert code.count('permissions:') == 1                                # no job widens it
    for bad in ('write', 'gh release', 'softprops/', 'action-gh-release', 'pull_request', 'secrets.', 'id-token'):
        assert bad not in code, bad
    assert 'persist-credentials: false' in code


def test_untrusted_inputs_reach_the_shell_only_through_env(wf):
    for line in wf.splitlines():
        if line.strip().startswith('run:'):
            assert '${{' not in line, line
    run_blocks = re.findall(r'run: \|\n((?:\s{10}.*\n)+)', wf)
    for block in run_blocks:
        assert '${{' not in block, block


@pytest.mark.parametrize('event, ref, pkg, builder, name', [
    ('push', 'v0.5.4-alpha', None, 'release/build_zip_v0.5.4.py', 'v0.5.4'),
    ('push', 'v0.5.3', None, 'release/build_zip_v0.5.3.py', 'v0.5.3'),
    ('workflow_dispatch', 'main', '0.5.4', 'release/build_zip_v0.5.4.py', 'v0.5.4'),
    ('workflow_dispatch', 'main', 'oneclick-v0.4', 'release/oneclick-v0.4/build_zip.py', 'oneclick-v0.4'),
])
def test_picker_maps_tags_and_inputs_to_builders(event, ref, pkg, builder, name):
    assert load_picker().pick(event, ref, pkg) == (builder, name)


@pytest.mark.parametrize('event, ref, pkg', [
    ('push', 'v0.4.2-alpha', None),             # no build_zip_v0.4.2.py: the one-click is built by hand
    ('push', 'v0.5.4/../../x', None),
    ('push', 'oneclick-v0.4', None),            # only a version tag builds on push
    ('workflow_dispatch', 'main', '../build_zip_v0.5.4'),
    ('workflow_dispatch', 'main', '0.5.4; rm -rf /'),
    ('workflow_dispatch', 'main', '9.9.9'),
    ('pull_request', 'v0.5.4-alpha', None),
])
def test_picker_refuses_everything_else(event, ref, pkg):
    with pytest.raises(ValueError):
        load_picker().pick(event, ref, pkg)


def test_picker_writes_github_output(tmp_path, monkeypatch, capsys):
    out = tmp_path / 'out.txt'
    monkeypatch.setenv('GITHUB_OUTPUT', str(out))
    monkeypatch.setenv('EVENT', 'push')
    monkeypatch.setenv('REF_NAME', 'v0.5.4-alpha')
    monkeypatch.delenv('INPUT_PACKAGE', raising=False)
    assert load_picker().main() == 0
    assert out.read_text(encoding='utf-8') == 'builder=release/build_zip_v0.5.4.py\nname=v0.5.4\n'
    monkeypatch.setenv('REF_NAME', 'v0.0.0-x')
    assert load_picker().main() == 1
