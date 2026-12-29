#!/usr/bin/env bash
# Portable host-tool tests for release/next/ (issue #86: macOS stock tools + Windows Git Bash + Linux).
# Runs with --dry only (no goggles or adb needed).
export MSYS_NO_PATHCONV=1
set -u
export ADB_SERVER_SOCKET=tcp:192.0.2.1:5037      # no real goggles from here, see release/tests/no_goggles.py

HERE=$(cd "$(dirname "$0")" && pwd)
R=$(cd "$HERE/next" && { pwd -W 2>/dev/null || pwd; })
R31=$(cd "$HERE/v0.3.1" && { pwd -W 2>/dev/null || pwd; })
W=${1:-$(mktemp -d)}
mkdir -p "$W"
W_HOST=$(cd "$W" && { pwd -W 2>/dev/null || pwd; })
PASS=0; FAIL=0

ok() {
  if eval "$2"; then PASS=$((PASS + 1)); echo "PASS $1"
  else FAIL=$((FAIL + 1)); echo "FAIL $1"; fi
}
has() { grep -qF -- "$2" "$1"; }

REAL_PY3=""
for _py in python3 python; do
  if command -v "$_py" >/dev/null 2>&1 && "$_py" -c 'import sys' >/dev/null 2>&1; then
    REAL_PY3=$(command -v "$_py")
    break
  fi
done
[ -n "$REAL_PY3" ] || { echo "FAIL no working python found"; exit 1; }
REAL_PY3_HOST=$(cygpath -m "$REAL_PY3" 2>/dev/null || echo "$REAL_PY3")

# 1. Syntax checks + v0.3.1 untouched
for s in analog_common.sh analog_start.sh analog_stop.sh; do
  ok "bash -n next/$s" "bash -n '$R/$s'"
done

c_v031_clean() {
  "$REAL_PY3" -X utf8 -c '
import hashlib, os, sys
root = sys.argv[1]
with open(os.path.join(root, "SHA256SUMS.txt"), encoding="utf-8") as f:
    for line in f:
        h, rel = line.rstrip("\r\n").split(None, 1)
        rel = rel.lstrip(" *")
        d = hashlib.sha256()
        with open(os.path.join(root, rel), "rb") as fh:
            for b in iter(lambda: fh.read(1 << 20), b""): d.update(b)
        assert d.hexdigest() == h, (rel, d.hexdigest(), h)
' "$R31"
}
ok "release/v0.3.1 stays untouched (all files match v0.3.1/SHA256SUMS.txt)" c_v031_clean

# 2. Default dry run (start + stop)
rm -rf "$W/start0"
ANALOG_OUT=$W/start0 ANALOG_LOCK=$W/start0.lock bash "$R/analog_start.sh" --dry --channel R1 > "$W/start0.log" 2>&1
RC=$?
ok "next/analog_start.sh --dry ends RESTORED (rc 130)" "[ $RC = 130 ] && has '$W/start0/summary.txt' 'RESTORED:'"

rm -rf "$W/stop0"
ANALOG_OUT=$W/stop0 ANALOG_LOCK=$W/stop0.lock bash "$R/analog_stop.sh" --dry > "$W/stop0.log" 2>&1
RC=$?
ok "next/analog_stop.sh --dry ends RESTORED (rc 0)" "[ $RC = 0 ] && has '$W/stop0/summary.txt' 'RESTORED:'"

# 3. Tampered-file negative tests (default host)
rm -rf "$W/tamp1" "$W/tamp1_out" "$W/tamp1.lock"
cp -r "$R" "$W/tamp1"
printf 'x' >> "$W/tamp1/bringup/hooks/s2_ap_hook_g3_r13.bin"
ANALOG_OUT=$W/tamp1_out ANALOG_LOCK=$W/tamp1.lock bash "$W/tamp1/analog_start.sh" --dry > "$W/tamp1.log" 2>&1
RC=$?
ok "negative test: tampered hook r13 refused (rc 3)" "[ $RC = 3 ] && grep -q 'REFUSED: release files differ' '$W/tamp1.log' && grep -q 's2_ap_hook_g3_r13.bin: FAILED' '$W/tamp1.log'"

rm -rf "$W/tamp2" "$W/tamp2_out" "$W/tamp2.lock"
cp -r "$R" "$W/tamp2"
printf '\n# edited\n' >> "$W/tamp2/rx_gain.py"
ANALOG_OUT=$W/tamp2_out ANALOG_LOCK=$W/tamp2.lock bash "$W/tamp2/analog_start.sh" --dry > "$W/tamp2.log" 2>&1
RC=$?
ok "negative test: tampered rx_gain.py refused (rc 3)" "[ $RC = 3 ] && grep -q 'REFUSED: release files differ' '$W/tamp2.log' && grep -q 'rx_gain.py: FAILED' '$W/tamp2.log'"

# 4. Build an isolated PATH simulating stock macOS 15:
# - has bash, core POSIX tools, python3, perl (optional), shasum (working Perl-free or real), NO python, NO timeout
# - has a macOS-like /sbin/sha256sum that prints "sha256sum (Darwin) 1.0" (exit 0) for --version and rejects -c without '-'
SIM=$W/sim_mac
rm -rf "$SIM"; mkdir -p "$SIM"
for cmd in awk basename cat cp cut date dirname env grep head kill mkdir mktemp printf rm rmdir sed seq sh sleep sort tail tee tr uname wc bash; do
  p=$(command -v "$cmd" 2>/dev/null || true)
  if [ -n "$p" ]; then
    printf '#!/bin/sh\nexec "%s" "$@"\n' "$p" > "$SIM/$cmd"
    chmod +x "$SIM/$cmd"
  fi
done
# Stock macOS has python3, NO python
printf '#!/bin/sh\nexec "%s" "$@"\n' "$REAL_PY3" > "$SIM/python3"
chmod +x "$SIM/python3"

# Simulate macOS 15 /sbin/sha256sum: exits 0 on --version with Darwin banner, refuses -c without '-'
cat > "$SIM/sha256sum" << 'SHIM'
#!/bin/sh
for a in "$@"; do
  if [ "$a" = "--version" ]; then
    echo "sha256sum (Darwin) 1.0"
    exit 0
  fi
done
if [ "${1:-}" = "-c" ] && [ $# -eq 1 ]; then
  echo "usage: sha256sum [-bctwz] [files ...]" >&2
  exit 1
fi
exec "$REAL_PY3_PATH" -c '
import hashlib, sys
def dig(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()
args = sys.argv[1:]
if "-c" in args:
    rc = 0
    for line in sys.stdin:
        line = line.rstrip("\r\n")
        if not line: continue
        w, n = line.split(None, 1)
        n = n.lstrip(" *")
        try: ok = (dig(n).lower() == w.lower())
        except OSError: ok = False
        st = "OK" if ok else "FAILED"
        print(f"{n}: {st}")
        if not ok: rc = 1
    sys.exit(rc)
for p in args:
    if p != "-": print(f"{dig(p)}  {p}")
' "$@"
SHIM
sed -i.bak "s|\$REAL_PY3_PATH|$REAL_PY3|g" "$SIM/sha256sum" && rm -f "$SIM/sha256sum.bak"
chmod +x "$SIM/sha256sum"

# Simulate df failing in --dry mode (verifies --dry never runs/stalls on df)
printf '#!/bin/sh\necho "df should not block dry" >&2; exit 1\n' > "$SIM/df"
chmod +x "$SIM/df"

# 4a. macOS simulation with BSD sha256sum (-c -) + python3 (no python, no timeout, no shasum)
rm -rf "$W/mac1"
env -i ${SYSTEMROOT:+SYSTEMROOT="$SYSTEMROOT"} ${WINDIR:+WINDIR="$WINDIR"} ${COMSPEC:+COMSPEC="$COMSPEC"} PATH="$SIM" HOME="${HOME:-$W}" ANALOG_OUT="$W/mac1" ANALOG_LOCK="$W/mac1.lock" bash "$R/analog_start.sh" --dry --channel R1 > "$W/mac1.log" 2>&1
RC=$?
ok "sim macOS (no python, no timeout, BSD sha256sum): dry run finds python3 and ends RESTORED" "
  [ $RC = 130 ] && grep -q 'python: Python 3' '$W/mac1.log' && has '$W/mac1/summary.txt' 'RESTORED:' && has '$W/mac1/summary.txt' 'RX gain: index 0'
"

rm -rf "$W/mac1_tamp_out" "$W/mac1_tamp.lock"
env -i ${SYSTEMROOT:+SYSTEMROOT="$SYSTEMROOT"} ${WINDIR:+WINDIR="$WINDIR"} ${COMSPEC:+COMSPEC="$COMSPEC"} PATH="$SIM" HOME="${HOME:-$W}" ANALOG_OUT="$W/mac1_tamp_out" ANALOG_LOCK="$W/mac1_tamp.lock" bash "$W/tamp2/analog_start.sh" --dry > "$W/mac1_tamp.log" 2>&1
RC=$?
ok "sim macOS (BSD sha256sum): tampered rx_gain.py refused (rc 3)" "
  [ $RC = 3 ] && grep -q 'REFUSED: release files differ' '$W/mac1_tamp.log' && grep -q 'rx_gain.py: FAILED' '$W/mac1_tamp.log'
"

# 4b. macOS simulation with shasum -a 256 fallback (no sha256sum at all)
SIM_SHASUM=$W/sim_shasum
cp -r "$SIM" "$SIM_SHASUM"
rm -f "$SIM_SHASUM/sha256sum"
cat > "$SIM_SHASUM/shasum" << 'SHIM'
#!/bin/sh
if [ "${1:-}" = "--version" ]; then echo "6.02"; exit 0; fi
if [ "${1:-}" = "-a" ] && [ "${2:-}" = "256" ]; then shift 2; fi
exec "$REAL_PY3_PATH" -c '
import hashlib, sys
def dig(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()
args = sys.argv[1:]
if "-c" in args:
    rc = 0
    for line in sys.stdin:
        line = line.rstrip("\r\n")
        if not line: continue
        w, n = line.split(None, 1)
        n = n.lstrip(" *")
        try: ok = (dig(n).lower() == w.lower())
        except OSError: ok = False
        st = "OK" if ok else "FAILED"
        print(f"{n}: {st}")
        if not ok: rc = 1
    sys.exit(rc)
for p in args:
    if p != "-": print(f"{dig(p)}  {p}")
' "$@"
SHIM
sed -i.bak "s|\$REAL_PY3_PATH|$REAL_PY3|g" "$SIM_SHASUM/shasum" && rm -f "$SIM_SHASUM/shasum.bak"
chmod +x "$SIM_SHASUM/shasum"

rm -rf "$W/mac2"
env -i ${SYSTEMROOT:+SYSTEMROOT="$SYSTEMROOT"} ${WINDIR:+WINDIR="$WINDIR"} ${COMSPEC:+COMSPEC="$COMSPEC"} PATH="$SIM_SHASUM" HOME="${HOME:-$W}" ANALOG_OUT="$W/mac2" ANALOG_LOCK="$W/mac2.lock" bash "$R/analog_start.sh" --dry --channel R1 > "$W/mac2.log" 2>&1
RC=$?
ok "sim macOS (no sha256sum, shasum -a 256 fallback): dry run ends RESTORED" "[ $RC = 130 ] && has '$W/mac2/summary.txt' 'RESTORED:'"

# 4c. Pure Python hashlib fallback (no sha256sum, no shasum)
SIM_PYONLY=$W/sim_pyonly
cp -r "$SIM" "$SIM_PYONLY"
rm -f "$SIM_PYONLY/sha256sum" "$SIM_PYONLY/shasum"
rm -rf "$W/mac3"
env -i ${SYSTEMROOT:+SYSTEMROOT="$SYSTEMROOT"} ${WINDIR:+WINDIR="$WINDIR"} ${COMSPEC:+COMSPEC="$COMSPEC"} PATH="$SIM_PYONLY" HOME="${HOME:-$W}" ANALOG_OUT="$W/mac3" ANALOG_LOCK="$W/mac3.lock" bash "$R/analog_start.sh" --dry --channel R1 > "$W/mac3.log" 2>&1
RC=$?
ok "sim minimal host (Python hashlib fallback): dry run ends RESTORED" "[ $RC = 130 ] && has '$W/mac3/summary.txt' 'RESTORED:'"

rm -rf "$W/mac3_tamp_out" "$W/mac3_tamp.lock"
env -i ${SYSTEMROOT:+SYSTEMROOT="$SYSTEMROOT"} ${WINDIR:+WINDIR="$WINDIR"} ${COMSPEC:+COMSPEC="$COMSPEC"} PATH="$SIM_PYONLY" HOME="${HOME:-$W}" ANALOG_OUT="$W/mac3_tamp_out" ANALOG_LOCK="$W/mac3_tamp.lock" bash "$W/tamp2/analog_start.sh" --dry > "$W/mac3_tamp.log" 2>&1
RC=$?
ok "sim minimal host (Python hashlib fallback): tampered file refused (rc 3)" "[ $RC = 3 ] && grep -q 'REFUSED: release files differ' '$W/mac3_tamp.log'"

# 5. ANALOG_PYTHON precedence (must beat PATH python and python3)
cat > "$W/custom_py.sh" << 'SHIM'
#!/bin/sh
if [ "${1:-}" = "--version" ]; then echo "Python 3.99.0-custom-analog-python"; exit 0; fi
exec "$REAL_PY3_PATH" "$@"
SHIM
sed -i.bak "s|\$REAL_PY3_PATH|$REAL_PY3|g" "$W/custom_py.sh" && rm -f "$W/custom_py.sh.bak"
chmod +x "$W/custom_py.sh"

rm -rf "$W/pywin"
ANALOG_PYTHON="$W/custom_py.sh" ANALOG_OUT="$W/pywin" ANALOG_LOCK="$W/pywin.lock" bash "$R/analog_start.sh" --dry --channel R1 > "$W/pywin.log" 2>&1
RC=$?
ok "ANALOG_PYTHON wins over default python/python3 lookup" "[ $RC = 130 ] && grep -q 'Python 3.99.0-custom-analog-python' '$W/pywin.log' && has '$W/pywin/summary.txt' 'RESTORED:'"

# 6. Helper unit tests: htimeout (perl & python fallback) + sha256_tool on sample file
printf 'sample-payload\n' > "$W/sample.txt"
SAMPLE_HASH=$("$REAL_PY3" -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$W_HOST/sample.txt")

ok "htimeout (Python fallback): returns 124 on timeout and preserves normal exit 42" "
  env -i ${SYSTEMROOT:+SYSTEMROOT="$SYSTEMROOT"} ${WINDIR:+WINDIR="$WINDIR"} ${COMSPEC:+COMSPEC="$COMSPEC"} PATH='$SIM_PYONLY' bash -c '
    . \"$R/analog_common.sh\"
    htimeout 0.2 \"$REAL_PY3_HOST\" -c \"import time; time.sleep(5)\"
    r1=\$?
    htimeout 5 \"$REAL_PY3_HOST\" -c \"import sys; sys.exit(42)\"
    r2=\$?
    [ \$r1 = 124 ] && [ \$r2 = 42 ]
  '
"

if command -v perl > /dev/null 2>&1; then
  SIM_PERL=$W/sim_perl
  cp -r "$SIM_PYONLY" "$SIM_PERL"
  printf '#!/bin/sh\nexec "%s" "$@"\n' "$(command -v perl)" > "$SIM_PERL/perl"
  chmod +x "$SIM_PERL/perl"
  ok "htimeout (perl fallback): returns 124 on timeout and preserves normal exit 42" "
    env -i ${SYSTEMROOT:+SYSTEMROOT="$SYSTEMROOT"} ${WINDIR:+WINDIR="$WINDIR"} ${COMSPEC:+COMSPEC="$COMSPEC"} PATH='$SIM_PERL' bash -c '
      . \"$R/analog_common.sh\"
      htimeout 0.2 \"$REAL_PY3_HOST\" -c \"import time; time.sleep(5)\"
      r1=\$?
      htimeout 5 \"$REAL_PY3_HOST\" -c \"import sys; sys.exit(42)\"
      r2=\$?
      [ \$r1 = 124 ] && [ \$r2 = 42 ]
    '
  "
fi

ok "sha256_tool on sample file (matches expected digest + detects mismatch)" "
  env -i ${SYSTEMROOT:+SYSTEMROOT="$SYSTEMROOT"} ${WINDIR:+WINDIR="$WINDIR"} ${COMSPEC:+COMSPEC="$COMSPEC"} PATH='$SIM_PYONLY' bash -c '
    . \"$R/analog_common.sh\"
    got=\$(sha256_tool \"$W_HOST/sample.txt\" | awk \"{ print \\\$1 }\")
    [ \"\$got\" = \"$SAMPLE_HASH\" ] &&
      printf \"%s  %s\n\" \"$SAMPLE_HASH\" \"$W_HOST/sample.txt\" | sha256_tool -c > /dev/null &&
      ! printf \"0000000000000000000000000000000000000000000000000000000000000000  %s\n\" \"$W_HOST/sample.txt\" | sha256_tool -c > /dev/null
  '
"

echo "=== SUMMARY: $PASS passed, $FAIL failed ==="
[ "$FAIL" = 0 ]
