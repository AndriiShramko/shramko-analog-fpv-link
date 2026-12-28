// SPDX-License-Identifier: AGPL-3.0-or-later
/* shramko_tap.c: the decoded picture for another program on the goggles (layout and rules: shramko_tap_shm.h).
 *
 * The live picture comes first:
 *  - the decoder, scaler and pacing threads only copy and store numbers. No lock, no allocation, no system call, no log.
 *    With no reader connected they load one number a field and return.
 *  - what they need to know is in T, in our own memory. Nothing is ever read back from the shared memory, so whatever a
 *    reader might do to it cannot lead the receiver astray.
 *  - a reader gets a read-only descriptor of memory whose size is sealed. Without the seal it could cut the memory
 *    short, and our next write would end the receiver with SIGBUS, and the pilot's picture with it. So no seal, no tap:
 *    on a kernel without memfd_create or sealing the first reader is sent away, one line is logged and the thread ends.
 *  - the memory is made when the first reader comes and is never given back: a writer can never meet it unmapped. */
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
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>
#include "tg_contract.h"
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
#ifndef SHRAMKO_TAP_MEMFD               /* the tests put a number here that no kernel knows */
#define SHRAMKO_TAP_MEMFD SYS_memfd_create
#endif

#define READERS 4
#define SLOTS   8                       /* the scaler's places for fields: 3 in view.c */

static struct {
    struct shramko_tap *m;              /* written once, before `readers` is ever more than 0 */
    int readers;                        /* atomic */
    /* the decoder's */
    struct shramko_tap_field *f;        /* the field that comes in; NULL: nobody reads */
    int h, lines;
    /* written by the decoder when a field begins, read by the scaler after it ended: view.c's lock lies between */
    struct { unsigned field; int on; } slot[SLOTS];
} T;

/* ---- the time the hooks take, for the tests ---- */
#ifdef SHRAMKO_TAP_TIMING
unsigned long long shramko_tap_ns, shramko_tap_text_ns;
static unsigned long long ns(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (unsigned long long)t.tv_sec * 1000000000u + (unsigned long long)t.tv_nsec; }
#define TIMED(sum, what) do { const unsigned long long t0 = ns(); what; sum += ns() - t0; } while (0)
#else
#define TIMED(sum, what) do { what; } while (0)
#endif

/* ---- the writers ---- */
/* A record changes its owner: from here on a reader of the old number knows that its copy is torn */
static void taken(uint32_t *begun, uint32_t number)
{
    __atomic_store_n(begun, number + 1u, __ATOMIC_RELAXED);
    __atomic_thread_fence(__ATOMIC_RELEASE);
}

void shramko_tap_begin(unsigned field, int out_h, int lower, int slot)
{
    const int on = __atomic_load_n(&T.readers, __ATOMIC_ACQUIRE) > 0;
    if (slot >= 0 && slot < SLOTS) { T.slot[slot].field = field; T.slot[slot].on = on; }
    T.f = NULL;
    if (!on) return;
    struct shramko_tap_field *f = &T.m->field[field % SHRAMKO_TAP_FIELDS];
    T.h = out_h == SHRAMKO_TAP_HEIGHT ? SHRAMKO_TAP_HEIGHT : 240;
    T.lines = 0;
    taken(&f->begun, field);
    __atomic_store_n(&f->lines, 0u, __ATOMIC_RELAXED);
    __atomic_store_n(&f->state, 0u, __ATOMIC_RELAXED);
    __atomic_store_n(&f->line_us, 0, __ATOMIC_RELAXED);
    __atomic_store_n(&f->end_us, 0, __ATOMIC_RELAXED);
    f->height = (uint32_t)T.h;
    f->lower = lower != 0;
    __atomic_store_n(&f->valid, field + 1u, __ATOMIC_RELEASE);
    __atomic_store_n(&T.m->newest, field + 1u, __ATOMIC_RELEASE);
    T.f = f;
}

static void lines_copy(const uint8_t *out_y, int lines, double sent)
{
    if (lines > T.h) lines = T.h;
    if (lines <= T.lines) return;
    memcpy(T.f->y[T.lines], out_y + (size_t)T.lines * SHRAMKO_TAP_WIDTH, (size_t)(lines - T.lines) * SHRAMKO_TAP_WIDTH);
    T.lines = lines;
    __atomic_store_n(&T.f->line_us, (int64_t)sent, __ATOMIC_RELAXED);
    __atomic_store_n(&T.f->lines, (uint32_t)lines, __ATOMIC_RELEASE);
}

void shramko_tap_lines(const uint8_t *out_y, int lines, double sent)
{
    if (!T.f) return;
    TIMED(shramko_tap_ns, lines_copy(out_y, lines, sent));
}

void shramko_tap_end(const uint8_t *out_y, uint64_t t_us, double sent, int clear)
{
    if (!T.f) return;
    TIMED(shramko_tap_ns, lines_copy(out_y, T.h, sent));
    __atomic_store_n(&T.f->end_us, (int64_t)t_us, __ATOMIC_RELAXED);
    __atomic_store_n(&T.f->state, SHRAMKO_TAP_ENDED | (clear ? SHRAMKO_TAP_CLEAR : 0u), __ATOMIC_RELEASE);
    T.f = NULL;
}

static void text_copy(unsigned field, const uint8_t *text, int h, int width)
{
    struct shramko_tap_text *r = &T.m->text[field % SHRAMKO_TAP_FIELDS];
    taken(&r->begun, field);
    r->height = (uint32_t)h;
    r->cols = (uint32_t)(width / OSD_BLOCK);
    memcpy(r->map, text, (size_t)h * SHRAMKO_TAP_COLS);
    __atomic_store_n(&r->valid, field + 1u, __ATOMIC_RELEASE);
    __atomic_store_n(&T.m->newest_text, field + 1u, __ATOMIC_RELEASE);
}

void shramko_tap_text(int shown, unsigned slot, const uint8_t *text, int h, int width)
{
    if (!shown || slot >= SLOTS || !T.slot[slot].on || h < 1 || h > SHRAMKO_TAP_HEIGHT || width / OSD_BLOCK > SHRAMKO_TAP_COLS) return;
    TIMED(shramko_tap_text_ns, text_copy(T.slot[slot].field, text, h, width));
}

void shramko_tap_vsync(double t_us)
{
    if (__atomic_load_n(&T.readers, __ATOMIC_ACQUIRE) > 0) __atomic_store_n(&T.m->vsync_us, (int64_t)t_us, __ATOMIC_RELAXED);
}

/* ---- the thread that waits for readers, at normal priority ---- */
/* The memory: the read-only descriptor for the readers, or -1 with the reason */
static int memory(const char **why)
{
    char self[40];
    void *m = MAP_FAILED;
    int ro = -1;
    const int fd = (int)syscall(SHRAMKO_TAP_MEMFD, "shramko-tap", MFD_CLOEXEC | MFD_ALLOW_SEALING);
    if (fd < 0) { *why = "this kernel has no memfd_create"; return -1; }
    *why = "no memory";
    if (ftruncate(fd, sizeof(struct shramko_tap)) < 0) goto out;
    m = mmap(NULL, sizeof(struct shramko_tap), PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (m == MAP_FAILED) goto out;
    memset(m, 0, sizeof(struct shramko_tap));       /* every page is there before the decoder writes */
    if (mlock(m, sizeof(struct shramko_tap)) < 0) fprintf(stderr, "tap: the memory is not locked: %s\n", strerror(errno));
    *why = "this kernel cannot seal the memory's size";
    /* Writing through a descriptor opened again is forbidden too where the kernel knows how (5.1, Android's 4.14 and
     * 4.19). Where it does not, a reader with our uid could spoil the picture other readers get, but not ours. */
    if (fcntl(fd, F_ADD_SEALS, F_SEAL_SHRINK | F_SEAL_GROW) < 0) goto out;
    fcntl(fd, F_ADD_SEALS, F_SEAL_FUTURE_WRITE);
    if (fcntl(fd, F_ADD_SEALS, F_SEAL_SEAL) < 0) goto out;
    *why = "the memory cannot be opened read-only";
    snprintf(self, sizeof self, "/proc/self/fd/%d", fd);
    ro = open(self, O_RDONLY | O_CLOEXEC);
out:
    close(fd);                          /* the only descriptor that could write */
    if (ro < 0) { if (m != MAP_FAILED) munmap(m, sizeof(struct shramko_tap)); return -1; }
    T.m = m;
    T.m->magic = SHRAMKO_TAP_MAGIC; T.m->version = SHRAMKO_TAP_VERSION; T.m->size = sizeof(struct shramko_tap);
    return ro;
}

static int greet(int s, int ro)
{
    struct shramko_tap_hello hello = { SHRAMKO_TAP_MAGIC, SHRAMKO_TAP_VERSION, sizeof(struct shramko_tap), 0 };
    struct iovec v = { &hello, sizeof hello };
    union { char b[CMSG_SPACE(sizeof(int))]; struct cmsghdr align; } c;
    memset(&c, 0, sizeof c);
    struct msghdr m = { .msg_iov = &v, .msg_iovlen = 1, .msg_control = c.b, .msg_controllen = sizeof c.b };
    struct cmsghdr *h = CMSG_FIRSTHDR(&m);
    h->cmsg_level = SOL_SOCKET; h->cmsg_type = SCM_RIGHTS; h->cmsg_len = CMSG_LEN(sizeof(int));
    memcpy(CMSG_DATA(h), &ro, sizeof ro);
    return sendmsg(s, &m, MSG_DONTWAIT | MSG_NOSIGNAL) == (ssize_t)sizeof hello ? 0 : -1;
}

static int door(void)
{
    struct sockaddr_un a = { .sun_family = AF_UNIX };
    struct stat st;
    const char *root = getenv("TG_RUN_ROOT");       /* as screen.c and hud.c find the folder */
    if (!root || !*root) root = TG_PATH_RUN;
    if (snprintf(a.sun_path, sizeof a.sun_path, "%s/%s", root, SHRAMKO_TAP_SOCKET) >= (int)sizeof a.sun_path) return -1;
    if (lstat(a.sun_path, &st) == 0 && S_ISSOCK(st.st_mode)) unlink(a.sun_path);        /* of a receiver that is gone */
    const int s = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    if (s < 0) return -1;
    if (fchmod(s, 0600) < 0 || bind(s, (struct sockaddr *)&a, sizeof a) < 0 || chmod(a.sun_path, 0600) < 0 || listen(s, READERS) < 0) {
        const int e = errno;
        close(s);
        errno = e;
        return -1;
    }
    return s;
}

/* A new reader: its socket, or -1. -2: there will be no tap in this run. */
static int let_in(int listener, int full, int *ro)
{
    struct ucred who = { 0, (uid_t)-1, (gid_t)-1 };
    socklen_t n = sizeof who;
    const char *why = "";
    const int s = accept4(listener, NULL, NULL, SOCK_CLOEXEC | SOCK_NONBLOCK);
    if (s < 0) return -1;
    if (getsockopt(s, SOL_SOCKET, SO_PEERCRED, &who, &n) < 0 || who.uid != geteuid()) {
        fprintf(stderr, "tap: a reader of uid %d is refused\n", (int)who.uid);
        close(s);
        return -1;
    }
    if (full) { close(s); return -1; }
    if (*ro < 0 && (*ro = memory(&why)) < 0) {
        fprintf(stderr, "tap: off, %s; the picture is not affected\n", why);
        close(s);
        return -2;
    }
    if (greet(s, *ro) < 0) { close(s); return -1; }
    return s;
}

static void *listener(void *arg)
{
    (void)arg;
    struct pollfd p[1 + READERS];
    int n = 0, ro = -1;                 /* readers in p[1..n] */
    p[0] = (struct pollfd){ .fd = door(), .events = POLLIN };
    if (p[0].fd < 0) { fprintf(stderr, "tap: off, no socket: %s\n", strerror(errno)); return NULL; }
    for (;;) {
        if (poll(p, (nfds_t)n + 1, -1) < 0) { if (errno == EINTR) continue; break; }
        /* Nothing is expected from a reader: gone or talking, it is let go */
        for (int i = n; i > 0; i--) if (p[i].revents) {
            __atomic_sub_fetch(&T.readers, 1, __ATOMIC_ACQ_REL);
            close(p[i].fd);
            p[i] = p[n--];
        }
        if (p[0].revents & ~POLLIN) break;
        if (p[0].revents) {
            const int s = let_in(p[0].fd, n == READERS, &ro);
            if (s == -2) break;
            if (s >= 0) {
                p[++n] = (struct pollfd){ .fd = s, .events = POLLIN };
                __atomic_add_fetch(&T.readers, 1, __ATOMIC_ACQ_REL);
            }
        }
    }
    __atomic_store_n(&T.readers, 0, __ATOMIC_RELEASE);
    for (int i = 0; i <= n; i++) close(p[i].fd);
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
    if (pthread_create(&t, &a, listener, NULL) != 0) fprintf(stderr, "tap: off, no thread\n");
    pthread_sigmask(SIG_SETMASK, &old, NULL);
    pthread_attr_destroy(&a);
}
#endif
