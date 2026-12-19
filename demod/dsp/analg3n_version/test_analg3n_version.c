/* SPDX-License-Identifier: AGPL-3.0-or-later */
/* Host test for the vendored analg3n_version.h (OpenN3Display, pin 2fa8927).
 *
 * analg3n_version.h is the single source of truth for the AnalG3N release
 * version, consumed by the analog menu, the sdr-view / display-hook mods, the
 * daemon (--version, analog.status) and the installer. The test pins that the
 * vendored header carries the version it was pinned at, so a future edit that
 * changes it fails this test, not only a build.
 *
 * Build (zig cc, from the repo root):
 *   python -m ziglang cc -O2 -I demod/dsp/analg3n_version -o build_test_analg3n_version.exe demod/dsp/analg3n_version/test_analg3n_version.c
 */
#include <stdio.h>
#include <string.h>
#include "analg3n_version.h"

static int fails;
#define CHECK(c, ...) do { if (!(c)) { fails++; printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

int main(void)
{
    /* The vendored header is the single source of truth for the version. */
    CHECK(strcmp(ANALG3N_VERSION, "9.2.0") == 0, "ANALG3N_VERSION is the pinned 9.2.0");

    /* It is a string literal, usable at compile time and by the consumers. */
    const char *v = ANALG3N_VERSION;
    CHECK(v != NULL && v[0] == '9' && v[1] == '.', "version looks like 9.x");
    CHECK(strlen(ANALG3N_VERSION) == strlen("9.2.0"), "version length");

    printf(fails ? "analg3n_version: %d FAILED\n" : "analg3n_version: ALL PASS\n", fails);
    return fails != 0;
}