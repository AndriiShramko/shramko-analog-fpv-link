#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Does base_check.py see what it is for? A copy of base/ in a folder of its own, one thing broken at a time: each has to be found, by its own words, and the whole one has to pass.
usage: python -X utf8 tools/base_check_test.py      needs PyYAML and git; the network is not asked
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import base_check as b

SKILL, MARKET = 'base/skills/fpv-ar-gates/', '../.claude-plugin/marketplace.json'
bad = 0


def judge(name, ok, got=''):
    global bad
    bad += not ok
    print(('ok   ' if ok else 'RED  ') + name + ('' if ok else f': {got}'), flush=True)


def put(root, name, text):
    f = root / name
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, 'utf-8', newline='\n')


def swap(name, old, new):
    def do(root):
        text = (root / name).read_text('utf-8')
        assert old in text, (name, old)
        put(root, name, text.replace(old, new, 1))
    return do


def key(name, change):
    def do(root):
        d = json.loads((root / name).read_text('utf-8'))
        change(d)
        put(root, name, json.dumps(d))
    return do


def commit_of(root):
    return next(b.sources(root))[1]


CASES = [      # what is broken, how, the words that have to come
    ('a page that SKILL.md does not name', lambda r: put(r, SKILL + 'references/lost.md', '# Lost\n'), 'SKILL.md does not name it'),
    ('a page that is named and not there', lambda r: (r / SKILL / 'references/parts.md').unlink(), 'names the page references/parts.md, which does not exist'),
    ('a page names a rule that is not there', swap(SKILL + 'references/state.md', '`goggles.stop_measured`', '`goggles.stop_guessed`'), 'names the rule goggles.stop_guessed'),
    ('an answer names a rule that is not there', swap('base/answers.yaml', 'today.what_you_need', 'today.what_you_want'), 'names today.what_you_want'),
    ('a file that is not in the repository', swap(SKILL + 'references/code-map.md', '`tracker/tell.py`', '`tracker/told.py`'), 'names tracker/told.py, which is not in this folder'),
    ('a text without one language', swap('base/rules/work.yaml', '    pl: "Zmiana przynosi test', '    xx: "Zmiana przynosi test'), 'missing or too much'),
    ('a quotation with one other word', swap('base/rules/today.yaml', 'Nobody has flown with it, and nobody', 'Somebody has flown with it, and nobody'), 'its quotation does not stand in README.md'),
    ('two commits in the links', lambda r: swap('base/rules/work.yaml', commit_of(r), '0' * 40)(r), 'the links name 2 commits'),
    ('a commit that is not there', lambda r: swap('base/rules/work.yaml', commit_of(r), '0' * 40)(r), 'is not in commit 000000000000'),
    ('a branch in place of a commit', lambda r: swap('base/rules/work.yaml', commit_of(r), 'main')(r), 'main: not a whole commit id'),
    ('a hook in the plugin', key('base/.claude-plugin/plugin.json', lambda d: d.update(hooks={})), "the key 'hooks' may not stand here"),
    ('a server in the plugin', key('base/.claude-plugin/plugin.json', lambda d: d.update(mcpServers={'x': {'command': 'x'}})), "the key 'mcpServers' may not stand here"),
    ('another source of the plugin', key(MARKET, lambda d: d['plugins'][0].update(source='./tools')), "has to be './ar-gates/base'"),
    ('a second plugin', key(MARKET, lambda d: d['plugins'].append({})), '2 entries, not 1'),
    ('another file beside the marketplace', lambda r: put(r, '../.claude-plugin/hooks.json', '{}'), 'hooks.json: such a file may not lie here'),
    ('a file that starts something', lambda r: put(r, 'base/.mcp.json', '{}'), 'base/.mcp.json: such a file may not lie here'),
    ('a folder of hooks', lambda r: put(r, 'base/hooks/hooks.json', '{}'), 'base/hooks/hooks.json: such a file may not lie here'),
    ('a command that runs while a page loads', lambda r: put(r, SKILL + 'references/parts.md', '!`whoami`\n'), 'holds a command that runs'),
    ('a skill with rights of its own', swap(SKILL + 'SKILL.md', 'license: AGPL', 'allowed-tools: Bash\nlicense: AGPL'), "the key 'allowed-tools' may not stand at its head"),
    ('a topic without its file', lambda r: (r / 'base/rules/gates.yaml').unlink(), 'rules/gates.yaml: is missing'),
    ('a rule under a foreign topic', swap('base/rules/gates.yaml', '- id: gates.three_at_most', '- id: place.three_at_most'), 'does not begin with its topic'),
]


def fresh(into, name):
    """The files of the folder at its place in a repository, and in place of .git a line that leads to git's own store: the quotations are read from commits, nothing is written there.
    At the root the marketplace: the one of the repository, or one made up when it has none."""
    root = into / name / b.FOLDER
    listed = subprocess.run(['git', '-C', str(b.ROOT), 'ls-files', '-z', '--cached', '--others', '--exclude-standard'], capture_output=True, check=True).stdout.decode()
    for f in filter(None, listed.split('\0')):
        if (b.ROOT / f).is_file():
            (root / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(b.ROOT / f, root / f)
    put(root, '../.git', 'gitdir: ' + b.git(b.ROOT, 'rev-parse', '--absolute-git-dir').stdout.decode())
    real = b.ROOT.parent / '.claude-plugin/marketplace.json'
    made = {**b.MARKET, 'metadata': {'description': 'x'}, 'plugins': [{**b.MARKET['plugins'][0], 'description': 'x', 'keywords': ['x']}]}
    put(root, MARKET, real.read_text('utf-8') if real.is_file() else json.dumps(made))
    return root


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
    root = fresh(Path(t), 'whole')
    keep = Path(t) / 'keep'
    shutil.copytree(root / 'base', keep / 'base')
    shutil.copytree(root.parent / '.claude-plugin', keep / '.claude-plugin')
    got, said = b.check(root)
    judge('the whole one passes: ' + said, not got, got[:3])
    alone = [sys.executable, '-S', '-X', 'utf8', str(b.ROOT / 'tools/base_check.py'), '--plugin', '--root', str(root)]          # -S: no PyYAML there
    judge('--plugin: good without PyYAML', b'NUMBER base_plugin_bad 0' in subprocess.run(alone, capture_output=True).stdout)
    key(MARKET, lambda d: d['plugins'][0].update(hooks={}))(root)
    judge('--plugin: red with a hook beside the source', b"the key 'hooks' may not stand here" in subprocess.run(alone, capture_output=True).stdout)
    put(root, MARKET, (keep / MARKET[3:]).read_text('utf-8'))
    for name, do, words in CASES:
        do(root)
        got, _ = b.check(root)
        judge(name, any(words in g for g in got), got[:3] or 'nothing was found')
        for f, at in (('base', root), ('.claude-plugin', root.parent)):
            shutil.rmtree(at / f)
            shutil.copytree(keep / f, at / f)
    was = commit_of(root)
    first = subprocess.run(['git', '-C', str(root), 'rev-list', '--max-parents=0', was], capture_output=True, check=True).stdout.decode().split()[0]
    judge('--set-commit: a commit without the quotations is refused, and nothing is written', b.set_commit(root, first)[0] and commit_of(root) == was)
    judge('--set-commit: a commit that is not there is refused', b.set_commit(root, 'f' * 40)[0] == ['f' * 40 + ': no such commit here'])
    for f in (root / 'base/rules').glob('*.yaml'):
        put(root, f'base/rules/{f.name}', f.read_text('utf-8').replace(was, 'COMMIT'))
    judge('--set-commit: one command names it everywhere', not b.set_commit(root, was[:12])[0] and {c for _, c, _, _ in b.sources(root)} == {was} and not b.check(root)[0])
    top = b.git(b.ROOT, 'rev-parse', '--show-toplevel').stdout.decode().strip()
    got = b.online(root, top, 'HEAD')[0]
    judge('--online: good where a stranger gets the commit and the branch holds it', not got, got[:2])
    judge('--online: red when the branch does not hold it', any(' is not in ' in g for g in b.online(root, top, first)[0]))
    empty = Path(t) / 'empty'
    subprocess.run(['git', 'init', '-q', '--bare', str(empty)], check=True)
    judge('--online: red where he does not', any('a stranger cannot fetch it' in g for g in b.online(root, empty.as_posix())[0]))
    swap('base/rules/today.yaml', 'Nobody has flown with it, and nobody', 'Somebody has flown with it, and nobody')(root)
    judge('--online: red when what came does not hold the quotation', any('does not stand in README.md' in g for g in b.online(root, top, 'HEAD')[0]))
print(f'NUMBER base_check_bad {bad}')
sys.exit(bool(bad))
