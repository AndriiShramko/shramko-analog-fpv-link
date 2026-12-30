// SPDX-License-Identifier: AGPL-3.0-or-later
/* shramko_tap.c: the decoded picture for another program on the goggles. The format is far_tap.h, which belongs to the
 * reader (Shramko FPV AR); this is the side that writes.
 *
 * The live picture comes first:
 *  - the decoder's thread copies one field, stores a few numbers and rings an eventfd: no lock of ours, no allocation, no
 *    log, nothing that waits. With nobody connected it reads one number a field and returns. Whatever may take its time
 *    (accept, the hello, the byte for each field) is done by a thread of normal priority.
 *  - turn, sizes and places are kept in our own memory and never read back from the shared one: a reader that writes
 *    into it can spoil its own picture and nothing else.
 *  - a reader gets a read-only descriptor of memory whose size is sealed. Without the seal it could cut the memory
 *    short, and our next write would end the receiver with SIGBUS, and the pilot's picture with it. So no seal, no tap.
 *  - the memory stays mapped once it is there: the decoder can never meet it gone.
 * If anything of this cannot be had, one line is logged, the tap stays off and the video runs. Only a name that another
 * program has (an old receiver that is still ending) is waited for. */
#include "shramko_config.h"
#ifdef SHRAMKO_TAP
#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <pthread.h>
#include <sched.h>
#include <signal.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <sys/eventfd.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/syscall.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>
#include "far_tap.h"
#include "shramko_tap.h"

/* bionic before API 30 has neither the function nor, in some versions, the names */
#ifndef MFD_CLOEXEC
#define MFD_CLOEXEC 1u
#endif
#ifndef MFD_ALLOW_SEALING
#define MFD_ALLOW_SEALING 2u
#endif
#ifndef F_ADD_SEALS
#define F_ADD_SEALS (1024 + 9)
#endif
#ifndef F_SEAL_SEAL
#define F_SEAL_SEAL   1
#define F_SEAL_SHRINK 2
#define F_SEAL_GROW   4
#endif
#ifndef F_SEAL_FUTURE_WRITE
#define F_SEAL_FUTURE_WRITE 16
#endif
/* What the tests change: kernels that lack something, and a name of their own */
#ifndef SHRAMKO_TAP_MEMFD
#define SHRAMKO_TAP_MEMFD SYS_memfd_create
#endif
#ifndef SHRAMKO_TAP_SEAL
#define SHRAMKO_TAP_SEAL F_ADD_SEALS
#endif
#ifndef SHRAMKO_TAP_NO_WRITE
#define SHRAMKO_TAP_NO_WRITE F_SEAL_FUTURE_WRITE
#endif
#ifndef SHRAMKO_TAP_AGAIN_MS
#define SHRAMKO_TAP_AGAIN_MS 3000       /* between two tries to get the name */
#endif
#ifndef SHRAMKO_TAP_NAME
#define SHRAMKO_TAP_NAME FAR_TAP_NAME
#endif

enum {
    SLOTS = 3, SLOT_BYTES = (int)sizeof(far_tap_slot) + SHRAMKO_TAP_WIDTH * SHRAMKO_TAP_LINES,
    BYTES = (int)sizeof(far_tap_head) + SLOTS * SLOT_BYTES
};
_Static_assert(SLOT_BYTES % 64 == 0, "the format wants slots in steps of 64 bytes");

static struct {
    uint8_t *m;                         /* written once, before `on` is ever 1 */
    int on;                             /* atomic: a reader is there */
    int bell;                           /* an eventfd: a field was written */
    /* the decoder's alone */
    int lines, lower;                   /* of the field that comes in; 0 lines: none began yet */
    uint32_t turn[SLOTS];
} T = { .bell = -1 };

/* ---- the time a field takes, for the tests ---- */
#ifdef SHRAMKO_TAP_TIMING
unsigned long long shramko_tap_ns, shramko_tap_n;
static unsigned long long ns(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (unsigned long long)t.tv_sec * 1000000000u + (unsigned long long)t.tv_nsec; }
#define TIMED(what) do { const unsigned long long t0 = ns(); what; shramko_tap_ns += ns() - t0; shramko_tap_n++; } while (0)
#else
#define TIMED(what) do { what; } while (0)
#endif

/* ---- the decoder's thread ---- */
void shramko_tap_begin(int out_h, int lower)
{
    T.lines = out_h == SHRAMKO_TAP_LINES ? SHRAMKO_TAP_LINES : 240;
    T.lower = lower != 0;
}

static void put_field(const uint8_t *out_y, uint32_t number, uint64_t t_us, int clear)
{
    const uint32_t i = number % SLOTS;
    far_tap_slot *s = (far_tap_slot *)(void *)(T.m + sizeof(far_tap_head) + (size_t)i * SLOT_BYTES);
    const uint64_t one = 1;
    __atomic_store_n(&s->turn, ++T.turn[i], __ATOMIC_RELAXED);      /* odd: being written */
    __atomic_thread_fence(__ATOMIC_RELEASE);
    s->number = number;
    s->ns = (int64_t)t_us * 1000;
    s->lines = (uint16_t)T.lines;
    s->lower = (uint8_t)T.lower;
    s->clear = clear != 0;
    memcpy(s + 1, out_y, (size_t)T.lines * SHRAMKO_TAP_WIDTH);
    __atomic_store_n(&s->turn, ++T.turn[i], __ATOMIC_RELEASE);
    __atomic_store_n(&((far_tap_head *)(void *)T.m)->newest, number, __ATOMIC_RELEASE);
    /* adds one to a number in the kernel; it cannot wait (EFD_NONBLOCK), and nothing hangs on whether it worked */
    if (write(T.bell, &one, sizeof one) < 0) return;
}

void shramko_tap_field(const uint8_t *out_y, uint32_t number, uint64_t t_us, int clear)
{
    if (!__atomic_load_n(&T.on, __ATOMIC_ACQUIRE) || !T.lines) return;
    TIMED(put_field(out_y, number, t_us, clear));
}

/* ---- the thread that keeps the door, at normal priority ---- */
enum { TAKEN = -2, FAILED = -2, REST_MS = 1000 };

static int64_t now_ms(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (int64_t)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

/* The memory, still without its pages: a descriptor that can write (*rw) and one that cannot, or -1 with the reason */
static int memory(int *rw, const char **why)
{
    char self[40];
    void *m = MAP_FAILED;
    int ro = -1;
    const int fd = (int)syscall(SHRAMKO_TAP_MEMFD, "shramko-tap", MFD_CLOEXEC | MFD_ALLOW_SEALING);
    if (fd < 0) { *why = "this kernel has no memfd_create"; return -1; }
    *why = "no memory";
    if (ftruncate(fd, BYTES) < 0) goto out;
    m = mmap(NULL, BYTES, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (m == MAP_FAILED) goto out;
    *why = "this kernel cannot seal the memory's size";
    /* Writing through a descriptor that is opened again is forbidden too where the kernel knows how (5.1, Android's 4.14
     * and 4.19). Where it does not, a reader with our uid can spoil what it reads itself, see above. */
    if (fcntl(fd, SHRAMKO_TAP_SEAL, F_SEAL_SHRINK | F_SEAL_GROW) < 0) goto out;
    fcntl(fd, SHRAMKO_TAP_SEAL, SHRAMKO_TAP_NO_WRITE);
    if (fcntl(fd, SHRAMKO_TAP_SEAL, F_SEAL_SEAL) < 0) goto out;
    *why = "the memory cannot be opened read-only";
    snprintf(self, sizeof self, "/proc/self/fd/%d", fd);
    ro = open(self, O_RDONLY | O_CLOEXEC);
out:
    if (ro < 0) {
        close(fd);
        if (m != MAP_FAILED) munmap(m, BYTES);
        return -1;
    }
    T.m = m;
    *rw = fd;
    return ro;
}

/* The pages, when the first reader is there: asked for here, where a failure is an answer. The decoder would get SIGBUS. */
static int pages(int *rw)
{
    if (*rw < 0) return 0;
    if (fallocate(*rw, 0, 0, BYTES) < 0) return -1;
    memset(T.m, 0, BYTES);
    if (mlock(T.m, BYTES) < 0) fprintf(stderr, "tap: the memory is not locked: %s\n", strerror(errno));
    close(*rw);                         /* the only descriptor that could write */
    *rw = -1;
    return 0;
}

/* The socket readers come to, -1 with the reason, or TAKEN */
static int door(const char **why)
{
    struct sockaddr_un a = { .sun_family = AF_UNIX };
    const size_t n = sizeof SHRAMKO_TAP_NAME - 1;
    _Static_assert(sizeof SHRAMKO_TAP_NAME < sizeof a.sun_path, "the name is too long");
    memcpy(a.sun_path + 1, SHRAMKO_TAP_NAME, n);        /* after a zero byte: no file */
    const int s = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    if (s >= 0 && bind(s, (struct sockaddr *)&a, (socklen_t)(offsetof(struct sockaddr_un, sun_path) + 1 + n)) == 0 && listen(s, 4) == 0) return s;
    const int e = errno;
    *why = strerror(e);
    if (s >= 0) close(s);
    return e == EADDRINUSE ? TAKEN : -1;
}

static int greet(int s, int ro)
{
    /* written anew for every reader: the one before may have spoiled it */
    *(far_tap_head *)(void *)T.m = (far_tap_head){ FAR_TAP_MAGIC, FAR_TAP_VERSION, sizeof(far_tap_head), SLOTS, SLOT_BYTES, sizeof(far_tap_slot),
                                                   SHRAMKO_TAP_WIDTH, SHRAMKO_TAP_LINES, 0xffffffffu, { 0 } };
    far_tap_hello hello = { FAR_TAP_MAGIC, FAR_TAP_VERSION, BYTES, 0 };
    struct iovec v = { &hello, sizeof hello };
    union { struct cmsghdr align; char b[CMSG_SPACE(sizeof(int))]; } c;
    memset(&c, 0, sizeof c);
    struct msghdr m = { .msg_iov = &v, .msg_iovlen = 1, .msg_control = c.b, .msg_controllen = sizeof c.b };
    struct cmsghdr *h = CMSG_FIRSTHDR(&m);
    h->cmsg_level = SOL_SOCKET; h->cmsg_type = SCM_RIGHTS; h->cmsg_len = CMSG_LEN(sizeof(int));
    memcpy(CMSG_DATA(h), &ro, sizeof ro);
    return sendmsg(s, &m, MSG_DONTWAIT | MSG_NOSIGNAL) == (ssize_t)sizeof hello ? 0 : -1;
}

/* Somebody at the door: the line to the new reader, -1 when it was sent away, FAILED when it still stands there */
static int let_in(int listener, int taken, int ro, int *rw)
{
    static int told, failed;
    struct ucred who = { 0, (uid_t)-1, (gid_t)-1 };
    socklen_t n = sizeof who;
    const int s = accept4(listener, NULL, NULL, SOCK_CLOEXEC | SOCK_NONBLOCK);
    if (s < 0) {
        if (!failed++) fprintf(stderr, "tap: a reader cannot be let in now: %s (said once)\n", strerror(errno));
        return FAILED;
    }
    if (getsockopt(s, SOL_SOCKET, SO_PEERCRED, &who, &n) < 0 || who.uid != geteuid()) {
        if (!told++) fprintf(stderr, "tap: a reader of uid %d is refused (said once)\n", (int)who.uid);
    } else if (!taken && pages(rw) < 0) fprintf(stderr, "tap: no memory for a reader: %s\n", strerror(errno));
    else if (!taken && greet(s, ro) == 0) return s;
    close(s);
    return -1;
}

static void *keeper(void *arg)
{
    (void)arg;
    const char *why = "";
    int rw = -1, listener = -1, waited = 0;
    const int ro = memory(&rw, &why);
    if (ro >= 0) {
        T.bell = eventfd(0, EFD_NONBLOCK | EFD_CLOEXEC);
        if (T.bell < 0) why = "no eventfd";
        else while ((listener = door(&why)) == TAKEN) {
            if (!waited++) fprintf(stderr, "tap: another program has its name, waiting until it is free; the video is not affected\n");
            poll(NULL, 0, SHRAMKO_TAP_AGAIN_MS);
        }
    }
    if (listener < 0) {
        fprintf(stderr, "tap: off, %s; the video is not affected\n", why);
        if (rw >= 0) close(rw);
        if (ro >= 0) close(ro);
        return NULL;                    /* nothing was ever `on`: the decoder does not look at the rest */
    }
    if (waited) fprintf(stderr, "tap: on, its name is free now\n");
    struct pollfd p[3] = { { listener, POLLIN, 0 }, { T.bell, POLLIN, 0 }, { -1, POLLIN, 0 } };     /* p[2]: the reader, -1: none */
    int64_t shut = 0;                   /* p[0].fd is -1 until then: who cannot be let in would wake us without end */
    for (;;) {
        if (p[0].fd < 0 && now_ms() >= shut) p[0].fd = listener;
        if (poll(p, 3, p[0].fd < 0 ? REST_MS : -1) < 0) { if (errno == EINTR) continue; break; }
        if (p[0].revents & ~POLLIN) break;
        int gone = p[2].fd >= 0 && p[2].revents;        /* nothing is expected from a reader: gone or talking, it is let go */
        if (p[1].revents) {
            uint64_t n;
            if (read(T.bell, &n, sizeof n) == (ssize_t)sizeof n && p[2].fd >= 0 && !gone && send(p[2].fd, "", 1, MSG_DONTWAIT | MSG_NOSIGNAL) < 0)
                gone = errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR;       /* a full line is no error: the reader is late */
        }
        if (gone) {
            __atomic_store_n(&T.on, 0, __ATOMIC_RELEASE);
            close(p[2].fd);
            p[2].fd = -1;
        }
        if (p[0].revents & POLLIN) {
            const int s = let_in(listener, p[2].fd >= 0, ro, &rw);
            if (s >= 0) { p[2].fd = s; __atomic_store_n(&T.on, 1, __ATOMIC_RELEASE); }
            else if (s == FAILED) { p[0].fd = -1; shut = now_ms() + REST_MS; }
        }
    }
    __atomic_store_n(&T.on, 0, __ATOMIC_RELEASE);
    if (p[2].fd >= 0) close(p[2].fd);
    close(listener);
    fprintf(stderr, "tap: off, its socket failed; the video is not affected\n");
    return NULL;
}

void shramko_tap_start(void)
{
    pthread_t t;
    pthread_attr_t a;
    sigset_t all, old;
    const struct sched_param normal = { .sched_priority = 0 };
    pthread_attr_init(&a);
    pthread_attr_setdetachstate(&a, PTHREAD_CREATE_DETACHED);
    pthread_attr_setinheritsched(&a, PTHREAD_EXPLICIT_SCHED);
    pthread_attr_setschedpolicy(&a, SCHED_OTHER);
    pthread_attr_setschedparam(&a, &normal);
    sigfillset(&all);                   /* the receiver's signals stay with its own threads */
    pthread_sigmask(SIG_BLOCK, &all, &old);
    if (pthread_create(&t, &a, keeper, NULL) != 0) fprintf(stderr, "tap: off, no thread; the video is not affected\n");
    else pthread_setname_np(t, "shramko-tap");
    pthread_sigmask(SIG_SETMASK, &old, NULL);
    pthread_attr_destroy(&a);
}
#endif
