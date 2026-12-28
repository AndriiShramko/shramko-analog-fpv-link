#!/usr/bin/env bash
# test_boot.sh — host tests for odji_ctl's `boot` verb and kill switch (migration step 0). No goggles: ODJI_ROOT is a
# temporary folder and a fake adb sits first on PATH. The boot verb must never call it — that is rule 2, asserted here.
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Usage: bash test_boot.sh
# The suite drives odji_ctl under sh, and under dash / bash too when those exist, so a bashism that mksh on the
# goggles would reject fails the test (spec section 2 and 13.1).
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
ODJI="$HERE/../odji_ctl"
PASS=0; FAIL=0

mkfake() { # mkfake <bindir> — a fake adb that only logs; step 0 has no radio path, so it is never called by `boot`
    mkdir -p "$1"
    printf '#!/usr/bin/env bash\necho "adb $*" >> "${FAKE_ADB_LOG:-/dev/null}"\n' > "$1/adb"
    chmod +x "$1/adb"
}
assert_eq()      { if [ "$2" = "$3" ]; then PASS=$((PASS+1)); else FAIL=$((FAIL+1)); printf 'FAIL [%s]: expected [%s] got [%s]\n' "$1" "$2" "$3"; fi; }
assert_file()    { if [ -e "$2" ]; then PASS=$((PASS+1)); else FAIL=$((FAIL+1)); printf 'FAIL [%s]: expected a file at %s\n' "$1" "$2"; fi; }
assert_nofile()  { if [ -e "$2" ]; then FAIL=$((FAIL+1)); printf 'FAIL [%s]: expected NO file at %s\n' "$1" "$2"; fi; }

suite() { # suite <shell> — run every assertion driving odji_ctl with <shell>
    SH="$1"
    command -v "$SH" >/dev/null 2>&1 || { printf '[%s] skipped (not available)\n' "$SH"; return 0; }
    W="$(mktemp -d)"; mkfake "$W/bin"; export FAKE_ADB_LOG="$W/adb.log"; : > "$FAKE_ADB_LOG"
    export PATH="$W/bin:$PATH"
    export ODJI_ROOT="$W/root" ODJI_BOOT_ID_FILE="$W/bootid"
    CTL="$ODJI_ROOT/ctl"
    bo() { echo "$1" > "$ODJI_BOOT_ID_FILE"; "$SH" "$ODJI" boot; }   # bo <boot_id>: one simulated power-on

    # rule 2 + rule 6: a fresh boot on untouched goggles lands on DIGITAL_STOCK and sends no radio command at all.
    bo BOOT-1
    assert_eq "[$SH] untouched boot -> DIGITAL_STOCK (rule 6)" "DIGITAL_STOCK" "$(cat "$CTL/state")"
    assert_eq "[$SH] untouched boot counts as one boot"        "1"             "$(cat "$CTL/boot_count")"
    assert_eq "[$SH] boot never touches the radio (rule 2)"    ""              "$(cat "$FAKE_ADB_LOG")"

    # two presses: the same boot_id a second time does nothing (once per boot, spec 8.3 step 1).
    bo BOOT-1
    assert_eq "[$SH] two presses: the counter does not move"   "1"             "$(cat "$CTL/boot_count")"

    # crash-loop guard (rule 3): three different unclean boots trip the kill switch, and it stays tripped.
    bo BOOT-2
    assert_eq   "[$SH] crash-loop: second unclean boot"        "2"             "$(cat "$CTL/boot_count")"
    bo BOOT-3
    assert_file "[$SH] crash-loop: DISABLED written at 3"      "$CTL/DISABLED"
    bo BOOT-4
    assert_file "[$SH] kill switch stays tripped on the 4th"   "$CTL/DISABLED"

    # enable is the inverse of the kill switch (spec 3): it clears DISABLED and resets the counter.
    "$SH" "$ODJI" enable
    assert_nofile "[$SH] enable removes DISABLED"     "$CTL/DISABLED"
    assert_eq     "[$SH] enable resets boot_count"    "0"             "$(cat "$CTL/boot_count")"

    # rule 6 / a dji_glasses restart or a battery pull: records left by another boot are stale, get cleared, and the
    # state returns to stock — with no radio command sent.
    echo STALE-BOOT > "$CTL/touched"
    mkdir -p "$CTL/lock"; echo STALE-BOOT > "$CTL/lock/boot_id"
    echo STALE-BOOT > "$CTL/stop.req"
    echo ANALOG > "$CTL/state"
    bo BOOT-5
    assert_nofile "[$SH] stale touched cleared"        "$CTL/touched"
    assert_nofile "[$SH] stale lock reclaimed"         "$CTL/lock"
    assert_nofile "[$SH] stale stop.req cleared"       "$CTL/stop.req"
    assert_eq     "[$SH] stale boot lands on stock (rule 6)" "DIGITAL_STOCK"   "$(cat "$CTL/state")"
    assert_eq     "[$SH] the stale-boot path sent no radio command (rule 2)" "" "$(cat "$FAKE_ADB_LOG")"

    rm -rf "$W"
}

for s in sh dash bash; do suite "$s"; done

printf '\n%d passed, %d failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]