// SPDX-License-Identifier: AGPL-3.0-or-later
/* tap_reader.c: a reader of the tap, for the tests and as an example. It needs far_tap.h and nothing else.
 *
 *   tap_reader NAME read N [FILE]   N fields; what it found as `name value` lines (make_recording.c's numbers are checked).
 *                                   FILE: a line `number hash` for each field
 *   tap_reader NAME attack          tries to write to the memory and to cut it; the errno of each try
 *   tap_reader NAME cut             only cuts it
 *   tap_reader NAME rubbish SECONDS writes rubbish over the whole memory, again and again; exit code 3 if it is not allowed to
 *   tap_reader NAME hold            connects, says "in", and does nothing for ever
 *   tap_reader NAME hello           connects; exit code 0 if it is let in, 4 if not
 *   tap_reader NAME talk            sends a byte; exit code 0 if the receiver closes the connection */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>
#include "../view/far_tap.h"

static int64_t now_ns(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (int64_t)t.tv_sec * 1000000000 + t.tv_nsec; }

static int enter(const char *name, far_tap_hello *hello, int *mem)
{
    struct sockaddr_un a = { .sun_family = AF_UNIX };
    snprintf(a.sun_path + 1, sizeof a.sun_path - 1, "%s", name);
    const int s = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0);
    if (s < 0 || connect(s, (struct sockaddr *)&a, (socklen_t)(offsetof(struct sockaddr_un, sun_path) + 1 + strlen(name))) < 0) { perror("connect"); return -1; }
    struct iovec v = { hello, sizeof *hello };
    union { struct cmsghdr align; char b[CMSG_SPACE(sizeof(int))]; } c;
    struct msghdr m = { .msg_iov = &v, .msg_iovlen = 1, .msg_control = c.b, .msg_controllen = sizeof c.b };
    if (recvmsg(s, &m, MSG_CMSG_CLOEXEC) != (ssize_t)sizeof *hello) return -1;
    struct cmsghdr *h = CMSG_FIRSTHDR(&m);
    if (!h || h->cmsg_type != SCM_RIGHTS || hello->magic != FAR_TAP_MAGIC || hello->version != FAR_TAP_VERSION || hello->bytes < sizeof(far_tap_head)) return -1;
    memcpy(mem, CMSG_DATA(h), sizeof *mem);
    return s;
}

/* The number in one line's bars (make_recording.c), -1: none to be seen. The two standards show the line from another
 * place on: a cell is 20 pixels from 14 on, or 19.7 from 6 on. */
static int number_in(const uint8_t *y, int lines)
{
    int cell[12], n = 0;
    for (int c = 0; c < 12; c++) {
        const int at = lines == 288 ? 13 + c * 197 / 10 : 21 + c * 20;
        cell[c] = 0;
        for (int x = at; x < at + 8; x++) cell[c] += y[x];
    }
    if (cell[0] - cell[1] < 8 * 40) return -1;
    for (int c = 2; c < 12; c++) n = n << 1 | (cell[c] > (cell[0] + cell[1]) / 2);
    return n;
}

/* The field after `last` if it is still there, else the oldest that is, copied out. 0: there is none, or it was written over
 * meanwhile. (Who only wants the picture of now takes `newest`; the tests want every field.) */
static int copy(const uint8_t *m, const far_tap_head *h, uint32_t last, far_tap_slot *s, uint8_t *grey, int *torn)
{
    uint32_t newest = __atomic_load_n(&((const far_tap_head *)(const void *)m)->newest, __ATOMIC_ACQUIRE);
    if (newest == 0xffffffffu || newest == last) return 0;
    if (last != 0xffffffffu) newest = newest - last < h->slots ? last + 1 : newest - h->slots + 2;
    const uint8_t *at = m + h->head_bytes + (size_t)(newest % h->slots) * h->slot_bytes;
    const uint32_t *turn = &((const far_tap_slot *)(const void *)at)->turn, t = __atomic_load_n(turn, __ATOMIC_ACQUIRE);
    if (!(t & 1)) {
        memcpy(s, at, sizeof *s);
        if (s->lines <= h->lines_max) memcpy(grey, at + h->slot_head_bytes, (size_t)s->lines * h->width);
        __atomic_thread_fence(__ATOMIC_ACQUIRE);
        if (__atomic_load_n(turn, __ATOMIC_RELAXED) == t && s->number == newest && s->lines <= h->lines_max) return 1;
    }
    ++*torn;
    return 0;
}

static int read_fields(int line, const uint8_t *m, uint32_t bytes, int want, const char *to)
{
    static uint8_t y[640 * 288];
    far_tap_head h;
    far_tap_slot s;
    memcpy(&h, m, sizeof h);
    if (h.magic != FAR_TAP_MAGIC || h.version != FAR_TAP_VERSION || h.width != 640 || h.lines_max != 288 || h.slots < 3 || h.slots > 16 ||
        h.head_bytes < 64 || h.slot_head_bytes < 64 || h.slot_bytes % 64 || h.slot_bytes < h.slot_head_bytes + sizeof y ||
        (uint64_t)h.head_bytes + (uint64_t)h.slots * h.slot_bytes > bytes) { puts("a wrong head"); return 1; }
    FILE *f = to ? fopen(to, "w") : NULL;
    int got = 0, torn = 0, missed = 0, clear = 0, noisy = 0, mixed = 0, unread = 0, steps_wrong = 0, lower = 0, same_half = 0, lines_wrong = 0, late = 0, order = 0;
    int seen = -1, half = -1;
    uint32_t last = 0xffffffffu, seen_at = 0;
    int64_t before = 0, age_max = 0;
    const int64_t stop = now_ns() + 20000000000;
    while (got < want && now_ns() < stop) {
        char bell[8];
        struct pollfd p = { line, POLLIN, 0 };
        if (poll(&p, 1, 1000) < 1) continue;
        const ssize_t r = recv(line, bell, sizeof bell, 0);     /* one for each field */
        if (r <= 0) { puts("the receiver went"); break; }
        if (r != 1) { printf("a message of %zd bytes\n", r); return 1; }
        if (!copy(m, &h, last, &s, y, &torn)) continue;
        const int64_t age = now_ns() - s.ns;
        got++;
        if (last != 0xffffffffu) missed += (int)(s.number - last - 1);
        last = s.number;
        lines_wrong += s.lines != 240 && s.lines != 288;
        late += age < 0 || age > 200000000;                     /* what the format's own reader does not take */
        if (age > age_max) age_max = age;
        order += s.ns <= before;
        before = s.ns;
        lower += s.lower == 1;
        same_half += s.lower == half;
        half = s.lower;
        if (f) {
            unsigned long long k = 14695981039346656037ull;
            for (int i = 0; i < s.lines * 640; i++) k = (k ^ y[i]) * 1099511628211ull;
            fprintf(f, "%u %016llx\n", s.number, k);
        }
        if (!s.clear) { noisy++; continue; }
        clear++;
        const int n = number_in(y + 60 * 640, s.lines);
        int same = n >= 0;
        for (int l = 30; l < s.lines - 10; l++) same = same && number_in(y + l * 640, s.lines) == n;
        if (n < 0) unread++;
        else if (!same) mixed++;
        else {
            if (seen >= 0 && (uint32_t)((n - seen) & 1023) != ((s.number - seen_at) & 1023u)) steps_wrong++;
            seen = n;
            seen_at = s.number;
        }
    }
    printf("fields %d\nmissed %d\ntorn %d\nclear %d\nnoisy %d\nmixed %d\nunread %d\nsteps_wrong %d\nlower %d\nsame_half %d\nlines %d\nlines_wrong %d\norder_wrong %d\nlate %d\nage_max_us %lld\n",
           got, missed, torn, clear, noisy, mixed, unread, steps_wrong, lower, same_half, s.lines, lines_wrong, order, late, (long long)(age_max / 1000));
    return f && fclose(f) ? 1 : 0;
}

#define TRY(name, what) do { errno = 0; const long r = (long)(what); printf("%s %s\n", name, r == -1 ? strerrorname_np(errno) : "DONE"); } while (0)

static int again(int mem)               /* our own uid may open it again */
{
    char self[40];
    snprintf(self, sizeof self, "/proc/self/fd/%d", mem);
    return open(self, O_RDWR | O_CLOEXEC);
}

static void attack(int mem, void *map, size_t size)
{
    TRY("write", pwrite(mem, "x", 1, 0));
    TRY("map_to_write", mmap(NULL, size, PROT_READ | PROT_WRITE, MAP_SHARED, mem, 0));
    TRY("mprotect", mprotect(map, size, PROT_READ | PROT_WRITE));
    TRY("cut", ftruncate(mem, 0));
    TRY("fewer_seals", fcntl(mem, F_ADD_SEALS, 0));
    const int rw = again(mem);
    printf("open_again %s\n", rw < 0 ? strerrorname_np(errno) : "DONE");
    if (rw < 0) return;
    TRY("again_write", pwrite(rw, "x", 1, 0));
    TRY("again_map_to_write", mmap(NULL, size, PROT_READ | PROT_WRITE, MAP_SHARED, rw, 0));
    TRY("again_cut", ftruncate(rw, 0));
    TRY("again_grow", ftruncate(rw, (off_t)size * 2));
    TRY("again_punch", fallocate(rw, FALLOC_FL_PUNCH_HOLE | FALLOC_FL_KEEP_SIZE, 0, (off_t)size));
}

static int rubbish(int mem, size_t size, double seconds)
{
    const int rw = again(mem);
    uint64_t *m = rw < 0 ? MAP_FAILED : mmap(NULL, size, PROT_READ | PROT_WRITE, MAP_SHARED, rw, 0), x = 88172645463325252u;
    if (m == MAP_FAILED) return 3;
    long rounds = 0;
    for (const int64_t stop = now_ns() + (int64_t)(seconds * 1e9); now_ns() < stop; rounds++)
        for (size_t i = 0; i < size / 8; i++) { x ^= x << 13; x ^= x >> 7; x ^= x << 17; m[i] = x; }
    printf("rounds %ld\n", rounds);
    return 0;
}

int main(int argc, char **argv)
{
    far_tap_hello hello;
    int mem = -1;
    if (argc < 3) return 2;
    const int s = enter(argv[1], &hello, &mem);
    if (s < 0) { puts("not let in"); return 4; }
    if (!strcmp(argv[2], "hello")) return 0;
    if (!strcmp(argv[2], "talk")) {
        char c;
        ssize_t r;
        if (send(s, "x", 1, 0) != 1) return 1;
        while ((r = recv(s, &c, 1, 0)) > 0) {}
        return 0;                       /* the end, or ECONNRESET */
    }
    if (!strcmp(argv[2], "cut")) {      /* and stays, so that the receiver goes on writing */
        char c;
        TRY("cut", ftruncate(mem, 0));
        while (recv(s, &c, 1, 0) > 0) {}
        return 0;
    }
    if (!strcmp(argv[2], "rubbish") && argc == 4) return rubbish(mem, hello.bytes, atof(argv[3]));
    void *map = mmap(NULL, hello.bytes, PROT_READ, MAP_SHARED, mem, 0);
    if (map == MAP_FAILED) { perror("mmap"); return 1; }
    if (!strcmp(argv[2], "hold")) { puts("in"); fflush(stdout); for (;;) pause(); }
    if (!strcmp(argv[2], "attack")) { attack(mem, map, hello.bytes); return 0; }
    if (!strcmp(argv[2], "read") && argc >= 4) return read_fields(s, map, hello.bytes, atoi(argv[3]), argc > 4 ? argv[4] : NULL);
    return 2;
}
