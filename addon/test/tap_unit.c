// SPDX-License-Identifier: AGPL-3.0-or-later
/* tap_unit.c: the tap's writer alone, without threads: every byte that arrives is the byte that was decoded, a slot changes
 * hands in the right order, nothing is believed that stands in the shared memory, and nothing happens without a reader. */
#include "../view/shramko_tap.c"
#include <stdlib.h>

static int fails;
#define CHECK(c) do { if (!(c)) { fails++; printf("FAIL line %d: %s\n", __LINE__, #c); } } while (0)

static uint8_t out_y[SHRAMKO_TAP_LINES * SHRAMKO_TAP_WIDTH];
static far_tap_head *head(void) { return (far_tap_head *)(void *)T.m; }
static far_tap_slot *slot(uint32_t n) { return (far_tap_slot *)(void *)(T.m + 64 + (size_t)(n % 3) * (64 + 640 * 288)); }

static void field(uint32_t n, int out_h, int lower, int clear)
{
    const int h = out_h == 288 ? 288 : 240;
    const uint32_t turn = T.turn[n % 3];
    uint64_t rung = 0;
    for (size_t i = 0; i < sizeof out_y; i++) out_y[i] = (uint8_t)rand();
    memset(slot(n) + 1, 0xAA, 640 * 288);
    shramko_tap_begin(out_h, lower);
    CHECK(head()->newest != n);                         /* nothing is told before the field is whole */
    shramko_tap_field(out_y, n, 5000000000ull + n, clear);
    const far_tap_slot *s = slot(n);
    CHECK(head()->newest == n && s->number == n && s->turn == turn + 2 && !(s->turn & 1));
    CHECK(s->ns == (5000000000ll + n) * 1000 && s->lines == h && s->lower == (lower != 0) && s->clear == (clear != 0));
    CHECK(!memcmp(s + 1, out_y, (size_t)h * 640));
    CHECK(h == 288 || ((const uint8_t *)(s + 1))[240 * 640] == 0xAA);                   /* and no line more */
    CHECK(read(T.bell, &rung, sizeof rung) == 8 && rung == 1);
}

int main(void)
{
    const char *why = "";
    int rw = -1;
    /* no reader: nothing is touched, there is not even memory yet */
    shramko_tap_begin(240, 0);
    shramko_tap_field(out_y, 1, 1, 1);
    CHECK(T.m == NULL);
    T.lines = 0;
    const int ro = memory(&rw, &why);
    if (ro < 0) { printf("no memory: %s\n", why); return 1; }
    T.bell = eventfd(0, EFD_NONBLOCK | EFD_CLOEXEC);
    CHECK(pages(&rw) == 0 && rw == -1);
    int pair[2];
    CHECK(socketpair(AF_UNIX, SOCK_SEQPACKET, 0, pair) == 0 && greet(pair[0], ro) == 0);
    CHECK(head()->magic == 0x50415446u && head()->version == 1 && head()->head_bytes == 64 && head()->slots == 3 && head()->slot_bytes == 64 + 640 * 288);
    CHECK(head()->slot_head_bytes == 64 && head()->width == 640 && head()->lines_max == 288 && head()->newest == 0xffffffffu);
    T.on = 1;
    shramko_tap_field(out_y, 1, 1, 1);                  /* the end of a field whose beginning nobody saw */
    CHECK(head()->newest == 0xffffffffu);
    for (uint32_t n = 1; n < 9; n++) field(n, n < 5 ? 240 : 288, n & 1, n != 5);
    CHECK(slot(8)->number == 8 && slot(7)->number == 7 && slot(6)->number == 6);        /* the last three are there */
    /* rubbish in the shared memory: the next field goes to its place all the same, with the right turn */
    memset(T.m, 0xEE, BYTES);
    field(9, 240, 1, 1);
    /* a new reader gets a clean head */
    CHECK(greet(pair[0], ro) == 0 && head()->slots == 3 && head()->slot_bytes == 64 + 640 * 288 && head()->newest == 0xffffffffu);
    field(0xfffffffeu, 288, 1, 1);
    /* the reader goes: nothing more is written */
    T.on = 0;
    shramko_tap_field(out_y, 77, 1, 1);
    CHECK(head()->newest == 0xfffffffeu);
    printf("%s: %d failures\n", fails ? "FAILED" : "ok", fails);
    return fails != 0;
}
