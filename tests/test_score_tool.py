"""score.py must save the comparison next to the first picture, named after that picture (issue #299),
and must print a usage line with exit code 2 when given fewer than two files."""
import os
import subprocess
import sys

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(REPO, "demod", "cvbs_snap", "tools", "score.py")


def _write_pgm(path, seed):
    w, h = 640, 40
    img = np.random.default_rng(seed).integers(0, 256, size=(h, w), dtype=np.uint8)
    path.write_bytes(b"P5\n%d %d\n255\n" % (w, h) + img.tobytes())
    return path


def _run(*files):
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-I", TOOL, *map(str, files)],
        capture_output=True, text=True, encoding="utf-8", timeout=120,
    )


# Stand-in for the Pillow calls the tool makes (fromarray, resize, save). It only checks where the tool
# writes the PNG; it does not render one. Pillow is not needed to test the path and name logic.
_PIL_STUB = '''
class _Img:
    def __init__(self, a):
        self.a = a
    def resize(self, size, resample=None):
        return self
    def save(self, path):
        with open(path, "wb") as f:
            f.write(b"stub")

NEAREST = 0

def fromarray(a):
    return _Img(a)
'''


def _run_with_pil_stub(stub_root, *files):
    pil = stub_root / "PIL"
    pil.mkdir(parents=True)
    (pil / "__init__.py").write_text("", encoding="utf-8")
    (pil / "Image.py").write_text(_PIL_STUB, encoding="utf-8")
    code = (
        "import sys, runpy\n"
        "sys.path.insert(0, %r)\n"
        "sys.argv = [%r] + sys.argv[1:]\n"
        "runpy.run_path(%r, run_name='__main__')\n" % (str(stub_root), TOOL, TOOL)
    )
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-I", "-c", code, *map(str, files)],
        capture_output=True, text=True, encoding="utf-8", timeout=120,
    )


def test_compare_next_to_first_picture(tmp_path):
    runs = tmp_path / "my_runs"
    runs.mkdir()
    ref = _write_pgm(tmp_path / "ref.pgm", 1)
    first = _write_pgm(runs / "first.pgm", 2)
    second = _write_pgm(runs / "second.pgm", 3)
    r = _run_with_pil_stub(tmp_path / "stub", ref, first, second)
    assert r.returncode == 0, r.stderr
    expected = runs / "first_compare.png"
    assert expected.is_file(), "comparison not saved next to the first picture as first_compare.png"
    assert not (tmp_path / "my_compare.png").exists(), "comparison cut at the last '_' of the folder name"


def test_no_files():
    r = _run()
    assert r.returncode == 2, "expected exit code 2, got %d" % r.returncode
    assert r.stdout == ""
    assert r.stderr.startswith("usage: ")
    assert len(r.stderr.splitlines()) == 1


def test_only_reference(tmp_path):
    ref = _write_pgm(tmp_path / "ref.pgm", 1)
    r = _run(ref)
    assert r.returncode == 2, "expected exit code 2, got %d" % r.returncode
    assert r.stderr.startswith("usage: ")
    assert "Traceback" not in r.stderr
