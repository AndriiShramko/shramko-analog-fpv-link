# -*- coding: utf-8 -*-
"""Host contract for the vendored OpenN3Display CVBS decoder (demod/dsp/cvbs/, PR #242).

The decoder and its tests are carried UNMODIFIED from OpenN3Display (GPL-3.0-or-later, pin
v0.6.1). This harness builds the three upstream C tests with zig cc -- the x86 scalar fallback,
exactly the build demod/dsp/cvbs/README.md documents -- and runs them, so the contract is checked
under the repo's pytest runner (the C tests were previously a manual zig cc step):

  test_cvbs.c         -> "cvbs: ALL PASS"          generator + decoder contract
  test_cvbs_weak.c    -> "cvbs weak: ALL PASS"     lock on weak signals down to 6 dB
  test_cvbs_quality.c -> "cvbs quality: ALL PASS"  picture-quality bench + opt-in invariance

The three binaries are decoder-bound (each run decodes a batch of synthetic streams), so the
module fixture builds and runs them CONCURRENTLY -- on a many-core host the wall time is the
slowest single test, not the sum.

test_cvbs_quality is built with -DN3_NO_GOLDEN on purpose. Its static golden hashes were made with
gcc -O3 x86-64 and cases 1..10 use libm Box-Muller noise whose 1-ULP rounding differs between the
Windows UCRT / Linux glibc / zig libcs (the test's own header says so, and on non-Windows it only
golden-checks the noiseless case 0 anyway). Case 0 is noiseless and byte-identical to the 2fa8927
golden on any compiler -- that is the cross-platform proof that the v0.6.x weak_adapt / chroma_smooth
filters stay opt-in and the default output did not drift from the pin. The in-binary experiment
invariance (the opt-in flags must not change the default output) is still checked with N3_NO_GOLDEN.
"""

from __future__ import annotations

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CVBS = os.path.join(REPO, "demod", "dsp", "cvbs")

# The decoder translation units; test_cvbs_weak.c pulls cvbs_sync.c in itself (static acq_smooth),
# so it is the one target that does not link a separate cvbs_sync.o.
_DECODER = ("cvbs.c", "cvbs_line.c", "cvbs_field.c", "cvbs_yuv.c")
_SYNC = "cvbs_sync.c"


def _src(names):
    return [os.path.join(CVBS, n) for n in names]


def _build_and_run(build_dir, name, entry, decoder, opt, extra=()):
    """Compile one upstream C test with zig cc and run it. Returns ((rc, stdout), None) or (None, err)."""
    out = os.path.join(build_dir, name)
    cmd = ([sys.executable, "-m", "ziglang", "cc", opt, "-I", CVBS, "-o", out, entry]
           + _src(decoder) + list(extra) + ["-lm"])
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=REPO)
    if r.returncode != 0:
        return None, r.stderr.strip()[:200]
    if not os.path.exists(out) and os.path.exists(out + ".exe"):
        out += ".exe"
    r2 = subprocess.run([out], capture_output=True, text=True, cwd=REPO)
    return (r2.returncode, r2.stdout), None


@pytest.fixture(scope="module")
def cvbs_contract(tmp_path_factory):
    build_dir = str(tmp_path_factory.mktemp("cvbs_build"))
    jobs = {
        "cvbs":    (os.path.join(CVBS, "test_cvbs.c"),         (_SYNC,) + _DECODER, "-O2", ()),
        "weak":    (os.path.join(CVBS, "test_cvbs_weak.c"),    _DECODER,            "-O3", ()),
        "quality": (os.path.join(CVBS, "test_cvbs_quality.c"), (_SYNC,) + _DECODER, "-O3", ("-DN3_NO_GOLDEN",)),
    }
    results = {}
    with ThreadPoolExecutor(max_workers=len(jobs)) as ex:
        futures = {k: ex.submit(_build_and_run, build_dir, k, *spec) for k, spec in jobs.items()}
        for k, fut in futures.items():
            results[k] = fut.result()
    return results


def _expect(results, key, marker):
    res, err = results[key]
    if res is None:
        pytest.skip("zig cc build failed (ziglang unavailable?): %s" % err)
    rc, out = res
    assert rc == 0 and marker in out, "%s failed (rc=%s): %s" % (key, rc, out[-400:])


def test_cvbs_decoder_contract(cvbs_contract):
    _expect(cvbs_contract, "cvbs", "cvbs: ALL PASS")


def test_cvbs_weak_signal_contract(cvbs_contract):
    _expect(cvbs_contract, "weak", "cvbs weak: ALL PASS")


def test_cvbs_quality_and_opt_in_invariance(cvbs_contract):
    _expect(cvbs_contract, "quality", "cvbs quality: ALL PASS")