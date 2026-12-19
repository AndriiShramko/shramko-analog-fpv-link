/* SPDX-License-Identifier: AGPL-3.0-or-later */
/* Host test for the vendored sdr_gain.h (OpenN3Display, pin 2fa8927).
 *
 * sdr_gain.h is the gain-string parser shared by the daemon's command channel
 * and the persisted GUI gain: 0 = AUTO, 1..10 = fixed, and the named levels
 * (auto / low / med / high / max / boost) plus the explicit raw RFIC index
 * ("index N") all map onto the same 0..13 scale. The functions are static in
 * the header, so this test includes it and pins the mapping the two callers
 * rely on.
 *
 * Build (zig cc, from the repo root):
 *   python -m ziglang cc -O2 -I demod/dsp/sdr_gain -o build_test_sdr_gain.exe demod/dsp/sdr_gain/test_sdr_gain.c
 */
#include <stdio.h>
#include "sdr_gain.h"

static int fails;
#define CHECK(c, ...) do { if (!(c)) { fails++; printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

int main(void)
{
    int idx = -999;

    /* The named levels map onto the 0..13 RFIC scale. */
    CHECK(sdr_gain_parse("auto", &idx) == 1 && idx == -1, "auto -> -1 (automatic)");
    CHECK(sdr_gain_parse("low", &idx)  == 1 && idx == 4,  "low -> 4");
    CHECK(sdr_gain_parse("med", &idx)  == 1 && idx == 6,  "med -> 6");
    CHECK(sdr_gain_parse("high", &idx) == 1 && idx == 12, "high -> 12");
    CHECK(sdr_gain_parse("max", &idx)   == 1 && idx == 13, "max -> 13");
    CHECK(sdr_gain_parse("boost", &idx) == 1 && idx == 13, "boost -> 13");

    /* The explicit raw RFIC index is accepted verbatim, 0..13. */
    CHECK(sdr_gain_parse("index 0", &idx)  == 1 && idx == 0,  "index 0");
    CHECK(sdr_gain_parse("index 13", &idx) == 1 && idx == 13, "index 13");
    CHECK(sdr_gain_parse("index 14", &idx) == 0, "index 14 is out of range");

    /* A bare number 0..10 uses the same scale: 0 = auto (-1), else (level*13+5)/10. */
    CHECK(sdr_gain_parse("0", &idx)  == 1 && idx == -1,          "0 -> -1");
    CHECK(sdr_gain_parse("10", &idx) == 1 && idx == 13,          "10 -> 13");
    CHECK(sdr_gain_parse("5", &idx)  == 1 && idx == (5 * 13 + 5) / 10, "5 -> (5*13+5)/10");
    CHECK(sdr_gain_parse("11", &idx) == 0, "11 is out of range");

    /* Garbage and an empty string are rejected, and *index is left untouched. */
    idx = -999;
    CHECK(sdr_gain_parse("", &idx) == 0 && idx == -999, "empty rejected, index untouched");
    CHECK(sdr_gain_parse("xyz", &idx) == 0, "garbage rejected");
    CHECK(sdr_gain_parse("autox", &idx) == 0, "autox is not auto");

    /* The word helper: an exact word, optionally followed by whitespace. */
    CHECK(sdr_gain_word("auto", "auto") == 1, "word auto");
    CHECK(sdr_gain_word("auto ", "auto") == 1, "word auto with trailing space");
    CHECK(sdr_gain_word("auto\n", "auto") == 1, "word auto with trailing newline");
    CHECK(sdr_gain_word("aut", "auto") == 0, "a prefix of the word is not the word");
    CHECK(sdr_gain_word("auto", "aut") == 0, "the word must be a complete token (aut is followed by 'o')");

    /* The number helper: digits only, bounded by max, nothing trailing. */
    int n = -1;
    CHECK(sdr_gain_number("42", 100, &n) == 1 && n == 42, "number 42");
    CHECK(sdr_gain_number("42 ", 100, &n) == 1 && n == 42, "number 42 with trailing space");
    CHECK(sdr_gain_number("101", 100, &n) == 0, "number over max rejected");
    CHECK(sdr_gain_number("abc", 100, &n) == 0, "non-digit rejected");
    CHECK(sdr_gain_number("", 100, &n) == 0, "empty number rejected");

    printf(fails ? "sdr_gain: %d FAILED\n" : "sdr_gain: ALL PASS\n", fails);
    return fails != 0;
}