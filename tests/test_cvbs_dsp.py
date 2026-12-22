# -*- coding: utf-8 -*-
"""Host contract for the vendored OpenN3Display CVBS decoder (demod/dsp/cvbs/, PR #242).

The decoder and its tests are carried UNMODIFIED from OpenN3Display (GPL-3.0-or-later, pin
v0.6.3). This harness builds the three upstream C tests with zig cc -- the x86 scalar fallback,
exactly the build demod/dsp/cvbs/README.md documents -- and runs them, so the contract is checked
under the repo's pytest runner (the C tests were previously a manual zig cc step):

  test_cvbs.c         -> "cvbs: ALL PASS"          generator + decoder contract
  test_cvbs_weak.c    -> "cvbs weak: ALL PASS"     lock on weak signals down to 6 dB
  test_cvbs_quality.c -> "cvbs quality: ALL PASS"  picture-quality bench + opt-in invariance

The three binaries are decoder-bound (each run decodes a batch of synthetic streams), so the
module fixture builds and runs them CONCURRENTLY -- on a many-core host the wall time is the
slowest single test, not the sum.

test_cvbs_quality carries the v0.6.3 golden hashes, which the test's own header says hold on any
compiler that does not contract FMA (its generator uses the decoder's libm-free cvbs_math.h). zig
cc's default native target enables FMA on AVX2 hosts, which moves the noisy cases and even the
field count, so on x86_64 Windows/Linux the harness builds that one test with the matching
baseline target (-target x86_64-windows-gnu / x86_64-linux-gnu): the golden check then runs
deterministically -- all 11 cases on Windows, the noiseless case 0 on other x86_64 (the test's own
platform gate). Elsewhere (macOS, aarch64) the golden block is not compiled or untested, so the
test keeps -DN3_NO_GOLDEN: the in-binary experiment invariance (the opt-in flags must not change
the default output) and the quality bench still run there.
"""

from __future__ import annotations

import os
import platform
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


def _quality_extra():
    """Build flags for test_cvbs_quality: the baseline x86_64 target on x86_64 Windows/Linux so the
    golden-hash check is deterministic (the goldens were made with gcc -O3 x86-64 baseline and the
    test's header says they hold without FMA contraction; zig cc's native target enables FMA on
    AVX2 hosts, which moves the noisy cases). Elsewhere keep -DN3_NO_GOLDEN (the golden block is
    not compiled on aarch64; on macOS the baseline target is untested) -- the in-binary opt-in
    invariance and the quality bench still run."""
    if platform.machine().lower() in ("amd64", "x86_64"):
        if sys.platform == "win32":
            return ("-target", "x86_64-windows-gnu")
        if sys.platform.startswith("linux"):
            return ("-target", "x86_64-linux-gnu")
    return ("-DN3_NO_GOLDEN",)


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
        "quality": (os.path.join(CVBS, "test_cvbs_quality.c"), (_SYNC,) + _DECODER, "-O3", _quality_extra()),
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