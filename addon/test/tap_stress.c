// SPDX-License-Identifier: AGPL-3.0-or-later
/* tap_stress.c: the tap (shramko_tap.c) in a process of its own, without the receiver around it.
 *
 *   tap_stress run SECONDS   2000 fields a second, NTSC and PAL mixed, while readers in other processes come, read, hang, talk, come
 *                            twice and are killed: no torn field, no descriptor left, and off when the last one is gone
 *   tap_stress late          a reader that reads nothing until its line is full, and then goes on, is kept
 *   tap_stress leaves        a reader leaves: the decoder stops writing
 *   tap_stress spin          no descriptors left and somebody at the door: the thread rests, and lets them in when there are some again
 *   tap_stress fds           every descriptor of the tap is closed in a child process that starts another program
 *   tap_stress taken         another program has the name at the start: the tap is there once that is gone
 *
 * Exit code 0: as it has to be. The tap's own lines go to stderr. */
#include "../view/shramko_tap.c"
#include <dirent.h>
#include <stdlib.h>
#include <sys/resource.h>
#include <sys/wait.h>

static uint8_t out_y[SHRAMKO_TAP_LINES * SHRAMKO_TAP_WIDTH];
static uint32_t number;
static int fails;
#define CHECK(c, ...) do { if (!(c)) { fails++; printf("FAIL %s: ", #c); printf(__VA_ARGS__); puts(""); } } while (0)

static int64_t ms(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (int64_t)t.tv_sec * 1000 + t.tv_nsec / 1000000; }

static void field(void)
{
    number++;
    memset(out_y, (uint8_t)(number * 31), sizeof out_y);        /* every line tells its field */
    shramko_tap_begin(number / 7 % 2 ? 288 : 240, number & 1);
    shramko_tap_field(out_y, number, number, 1);
}

static void fields_for(int n) { for (const int64_t end = ms() + n; ms() < end; usleep(400)) field(); }

static int listed(int *fd, int n)
{
    int k = 0;
    DIR *d = opendir("/proc/self/fd");
    for (struct dirent *e; (e = readdir(d));) if (e->d_name[0] != '.' && atoi(e->d_name) != dirfd(d) && k < n) fd[k++] = atoi(e->d_name);
    closedir(d);
    return k;
}

static int count(void) { int fd[256]; return listed(fd, 256); }

static struct sockaddr_un address(socklen_t *n)
{
    struct sockaddr_un a = { .sun_family = AF_UNIX };
    memcpy(a.sun_path + 1, SHRAMKO_TAP_NAME, sizeof SHRAMKO_TAP_NAME - 1);
    *n = (socklen_t)(offsetof(struct sockaddr_un, sun_path) + sizeof SHRAMKO_TAP_NAME);
    return a;
}

/* A line to the tap, -1 if nobody listens */
static int knock(void)
{
    socklen_t n;
    const struct sockaddr_un a = address(&n);
    const int s = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0);
    if (connect(s, (const struct sockaddr *)&a, n) == 0) return s;
    close(s);
    return -1;
}

/* The hello: the memory, or NULL when the tap sent us away */
static const uint8_t *hello(int s, int wait_ms)
{
    far_tap_hello h;
    struct iovec v = { &h, sizeof h };
    union { struct cmsghdr al; char b[CMSG_SPACE(sizeof(int))]; } c;
    struct msghdr m = { .msg_iov = &v, .msg_iovlen = 1, .msg_control = c.b, .msg_controllen = sizeof c.b };
    struct pollfd p = { s, POLLIN, 0 };
    int fd;
    if (poll(&p, 1, wait_ms) != 1 || recvmsg(s, &m, MSG_CMSG_CLOEXEC) != (ssize_t)sizeof h || !CMSG_FIRSTHDR(&m)) return NULL;
    memcpy(&fd, CMSG_DATA(CMSG_FIRSTHDR(&m)), sizeof fd);
    const uint8_t *p8 = mmap(NULL, h.bytes, PROT_READ, MAP_SHARED, fd, 0);
    close(fd);
    return p8 == MAP_FAILED ? NULL : p8;
}

enum { FINE, SENT_AWAY = 2, TORN, BAD_HEAD, OTHER };

/* A visitor: what it does is `how`, for n fields */
static int visit(int how, int n)
{
    static uint8_t copy[SHRAMKO_TAP_LINES * SHRAMKO_TAP_WIDTH];
    srand((unsigned)getpid());
    const int s = knock();
    const uint8_t *p = s < 0 ? NULL : hello(s, 2000);
    if (!p) return SENT_AWAY;
    const far_tap_head *head = (const far_tap_head *)(const void *)p;
    if (head->magic != FAR_TAP_MAGIC || head->slots != 3) return BAD_HEAD;
    if (how == 1) { send(s, "x", 1, MSG_NOSIGNAL); usleep(3000); return FINE; }
    if (how == 2) { usleep(50000); return FINE; }
    if (how == 3) raise(SIGKILL);
    uint32_t last = 0;
    for (int i = 0; i < n;) {
        char x;
        if (recv(s, &x, 1, 0) != 1) return FINE;
        const uint32_t k = __atomic_load_n(&head->newest, __ATOMIC_ACQUIRE);
        if (k == 0xffffffffu || k == last) continue;
        const far_tap_slot *sl = (const far_tap_slot *)(const void *)(p + head->head_bytes + (size_t)(k % 3) * head->slot_bytes);
        if (how >= 4) usleep((useconds_t)(rand() % 1600));      /* so late that the slot is being written again */
        const uint32_t turn = __atomic_load_n(&sl->turn, __ATOMIC_ACQUIRE);
        if (turn & 1) continue;
        const uint32_t its = sl->number, lines = sl->lines;
        const uint8_t lower = sl->lower;
        memcpy(copy, sl + 1, (size_t)(lines <= 288 ? lines : 288) * 640);
        __atomic_thread_fence(__ATOMIC_ACQUIRE);
        if (__atomic_load_n(&sl->turn, __ATOMIC_RELAXED) != turn) continue;
        if (lines != (its / 7 % 2 ? 288u : 240u) || lower != (its & 1)) return TORN;
        for (uint32_t j = 0; j < lines * 640; j += 97) if (copy[j] != (uint8_t)(its * 31)) return TORN;
        last = k;
        i++;
    }
    return FINE;
}

/* The visitors' process: the "receiver" itself must not fork while it runs */
static int visitors(int n_ms)
{
    pid_t pid[4] = { 0 };
    int got[6] = { 0 }, killed = 0, came = 0, st;
    srand(7);
    for (const int64_t end = ms() + n_ms; ms() < end; usleep(1500)) {
        for (int i = 0; i < 4; i++) {
            if (pid[i] && waitpid(pid[i], &st, WNOHANG) == pid[i]) {
                pid[i] = 0;
                if (WIFSIGNALED(st)) killed++;
                else got[WEXITSTATUS(st) <= BAD_HEAD ? WEXITSTATUS(st) : OTHER]++;
            }
            const int how = rand() % 6, n = 1 + rand() % 40;
            if (!pid[i]) { came++; if (!(pid[i] = fork())) _exit(visit(how, n)); }
            else if (rand() % 40 == 0) kill(pid[i], SIGKILL);
        }
    }
    for (int i = 0; i < 4; i++) if (pid[i]) { kill(pid[i], SIGKILL); waitpid(pid[i], NULL, 0); }
    printf("readers %d: fine %d, sent away %d, torn %d, bad head %d, other %d, killed %d\n", came, got[FINE], got[SENT_AWAY], got[TORN], got[BAD_HEAD], got[OTHER], killed);
    return got[TORN] || got[BAD_HEAD] || got[OTHER] || got[FINE] < 20;
}

static void run(int secs)
{
    fflush(NULL);
    const pid_t boss = fork();
    int st = -1;
    if (!boss) { usleep(300000); const int r = visitors(secs * 1000 - 600); fflush(NULL); _exit(r); }
    shramko_tap_start();
    usleep(100000);
    const int before = count();
    fields_for(secs * 1000);
    waitpid(boss, &st, 0);
    usleep(200000);
    CHECK(WIFEXITED(st) && WEXITSTATUS(st) == 0, "a reader found what must not be there");
    CHECK(count() <= before, "%d descriptors before the readers, %d after them", before, count());      /* one less: the one that can write is closed */
    CHECK(!__atomic_load_n(&T.on, __ATOMIC_ACQUIRE), "nobody is there, and the decoder still writes");
    printf("%u fields\n", number);
}

static void late(void)
{
    char x;
    int queued = 0;
    const int s = knock();
    const uint8_t *p = hello(s, 2000);
    CHECK(p, "not let in");
    if (!p) return;
    const uint32_t first = number;
    fields_for(1500);
    while (recv(s, &x, 1, MSG_DONTWAIT) == 1) queued++;
    CHECK(errno == EAGAIN, "its line was cut while it was late");
    CHECK(queued > 10 && (uint32_t)queued < number - first, "%d of %u bytes were waiting: the line was never full, so this says nothing", queued, number - first);
    fields_for(50);
    CHECK(recv(s, &x, 1, MSG_DONTWAIT) == 1 && ((const far_tap_head *)(const void *)p)->newest == number, "it gets no more fields");
}

static void leaves(void)
{
    const int s = knock();
    const uint8_t *p = hello(s, 2000);
    CHECK(p, "not let in");
    if (!p) return;
    const far_tap_head *head = (const far_tap_head *)(const void *)p;
    fields_for(50);
    CHECK(head->newest == number, "it gets no fields");
    close(s);
    usleep(200000);
    const uint32_t then = head->newest;
    fields_for(50);
    CHECK(head->newest == then && !__atomic_load_n(&T.on, __ATOMIC_ACQUIRE), "the decoder still writes for nobody");
}

static void spin(void)
{
    struct rlimit all, none;
    struct rusage a, b;
    getrlimit(RLIMIT_NOFILE, &all);
    none = (struct rlimit){ 3, all.rlim_max };
    const int s = knock();                      /* let in: from now on its line has to be served too */
    CHECK(hello(s, 2000), "not let in");
    close(s);
    usleep(100000);
    int far[2];
    CHECK(pipe2(far, O_CLOEXEC) == 0, "no pipe");
    fflush(NULL);
    const pid_t c = fork();
    if (!c) { char x; if (read(far[0], &x, 1) != 1) _exit(1); const int t = knock(); _exit(t >= 0 && hello(t, 6000) ? 0 : 1); }
    setrlimit(RLIMIT_NOFILE, &none);
    CHECK(write(far[1], "", 1) == 1, "no pipe");
    usleep(300000);
    getrusage(RUSAGE_SELF, &a);
    sleep(1);
    getrusage(RUSAGE_SELF, &b);
    const long cpu = (b.ru_utime.tv_sec - a.ru_utime.tv_sec + b.ru_stime.tv_sec - a.ru_stime.tv_sec) * 1000 + (b.ru_utime.tv_usec - a.ru_utime.tv_usec + b.ru_stime.tv_usec - a.ru_stime.tv_usec) / 1000;
    setrlimit(RLIMIT_NOFILE, &all);
    CHECK(cpu < 200, "%ld ms of CPU in one second, for a door that cannot be opened", cpu);
    int st = -1;
    waitpid(c, &st, 0);
    CHECK(WIFEXITED(st) && WEXITSTATUS(st) == 0, "who waited at the door was not let in when there were descriptors again");
    printf("%ld ms of CPU in one second\n", cpu);
}

static void fds(const int *old, int n_old)
{
    int fd[256], ours = 0;
    const int s = knock();
    for (int round = 0; round < 2; round++) {   /* before and after a reader is in */
        const int n = listed(fd, 256);
        for (int i = 0; i < n; i++) {
            int known = fd[i] == s;
            for (int j = 0; j < n_old; j++) known |= fd[i] == old[j];
            if (known) continue;
            char self[40], what[80] = "";
            snprintf(self, sizeof self, "/proc/self/fd/%d", fd[i]);
            if (readlink(self, what, sizeof what - 1) < 0) continue;    /* closed since */
            const int flags = fcntl(fd[i], F_GETFD);
            CHECK(flags < 0 || flags & FD_CLOEXEC, "%s stays open in another program", what);
            ours++;
        }
        if (!round) CHECK(hello(s, 2000), "not let in");
    }
    CHECK(ours >= 7, "only %d descriptors of the tap were seen", ours);         /* the bell, the door, the memory, then the reader too */
}

int main(int argc, char **argv)
{
    const char *what = argc > 1 ? argv[1] : "";
    int old[256], other = -1;
    if (!strcmp(what, "run") && argc > 2) run(atoi(argv[2]));
    else if (!strcmp(what, "taken")) {
        socklen_t n;
        const struct sockaddr_un a = address(&n);
        other = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0);
        CHECK(bind(other, (const struct sockaddr *)&a, n) == 0, "the name is not free");
        shramko_tap_start();
        usleep(300000);
        CHECK(knock() < 0, "somebody listens");
        close(other);
        usleep(100000 + 2 * SHRAMKO_TAP_AGAIN_MS * 1000);
        const int s = knock();
        CHECK(s >= 0 && hello(s, 2000), "the tap is not there after the name was free");
    } else {
        const int n_old = listed(old, 256);
        shramko_tap_start();
        usleep(200000);
        if (!strcmp(what, "late")) late();
        else if (!strcmp(what, "leaves")) leaves();
        else if (!strcmp(what, "spin")) spin();
        else if (!strcmp(what, "fds")) fds(old, n_old);
        else return 2;
    }
    printf("%s: %d failures\n", fails ? "FAILED" : "ok", fails);
    fflush(NULL);
    _exit(fails != 0);                          /* the tap's thread has no end */
}
