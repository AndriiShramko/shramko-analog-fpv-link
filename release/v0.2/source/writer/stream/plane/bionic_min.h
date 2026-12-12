/*
 * bionic_min.h -- the few libc/libdl declarations lane C binaries use, with the bionic (Android, LP64 aarch64) ABI.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Part of shramko-analog-fpv-link.
 *
 * Built with zig and no NDK: we compile freestanding (only the compiler's stdint/stddef/stdarg) and link against stub
 * libc.so/libdl.so (stub_libc.c, stub_libdl.c), so every libc type and constant here must match bionic, never musl.
 * Kept deliberately small: no struct stat, no pthread types, no stdio FILE, no sigaction struct (signal() only).
 */
#ifndef BIONIC_MIN_H
#define BIONIC_MIN_H

#include <stdint.h>
#include <stddef.h>
#include <stdarg.h>

typedef long ssize_t;
typedef long off_t;
typedef int pid_t;
typedef long time_t;
typedef int clockid_t;
struct timespec { time_t tv_sec; long tv_nsec; };
typedef void (*sighandler_t)(int);

/* fcntl / mman / file (aarch64 Linux generic numbers, identical in bionic) */
#define O_RDONLY   0
#define O_WRONLY   1
#define O_RDWR     2
#define O_CREAT    0100
#define O_TRUNC    01000
#define O_APPEND   02000
#define O_CLOEXEC  02000000
#define PROT_READ  1
#define PROT_WRITE 2
#define MAP_SHARED 1
#define MAP_FAILED ((void *)-1)
#define LOCK_EX    2
#define LOCK_NB    4
#define LOCK_UN    8
#define F_OK       0
#define W_OK       2
#define R_OK       4
#define NR_getuid  174         /* aarch64 */
#define SEEK_SET   0
#define SEEK_END   2

/* signals */
#define SIGHUP   1
#define SIGINT   2
#define SIGILL   4
#define SIGTRAP  5             /* aarch64 brk / __builtin_trap */
#define SIGSYS   31
#define SIG_UNBLOCK 1
#define NR_rt_sigprocmask 135  /* aarch64; kernel sigset = 8 bytes */
#define SIGABRT  6
#define SIGBUS   7
#define SIGFPE   8
#define SIGUSR1  10
#define SIGSEGV  11
#define SIGPIPE  13
#define SIGALRM  14
#define SIGTERM  15
#define SIG_DFL  ((sighandler_t)0)
#define SIG_IGN  ((sighandler_t)1)
#define SIG_ERR  ((sighandler_t)-1)

#define CLOCK_MONOTONIC 1
#define NR_futex   98          /* aarch64 */
#define NR_prlimit64 261       /* aarch64; struct rlimit64 = { u64 cur, max } */
#define RLIMIT_CORE 4
#define FUTEX_WAIT 0           /* shared (not _PRIVATE): the writer is another process */
#define FUTEX_WAKE 1
#define EINTR      4
#define EAGAIN     11
#define ETIMEDOUT  110

/* dlfcn, bionic LP64 values */
#define RTLD_LAZY    1
#define RTLD_NOW     2
#define RTLD_LOCAL   0
#define RTLD_GLOBAL  0x00100
#define RTLD_NOLOAD  4
#define RTLD_DEFAULT ((void *)0)

/* libc.so */
void exit(int) __attribute__((noreturn));
void _exit(int) __attribute__((noreturn));
char *getenv(const char *);
long strtol(const char *, char **, int);
unsigned long strtoul(const char *, char **, int);
int atoi(const char *);
int strcmp(const char *, const char *);
int strncmp(const char *, const char *, size_t);
size_t strlen(const char *);
char *strerror(int);
void *memcpy(void *, const void *, size_t);
void *memset(void *, int, size_t);
int memcmp(const void *, const void *, size_t);
int snprintf(char *, size_t, const char *, ...) __attribute__((format(printf, 3, 4)));
int vsnprintf(char *, size_t, const char *, va_list);
int dprintf(int, const char *, ...) __attribute__((format(printf, 2, 3)));
ssize_t write(int, const void *, size_t);
ssize_t read(int, void *, size_t);
ssize_t pwrite(int, const void *, size_t, off_t);
int open(const char *, int, ...);
int close(int);
int unlink(const char *);
int access(const char *, int);
int ftruncate(int, off_t);
off_t lseek(int, off_t, int);
int flock(int, int);
void *mmap(void *, size_t, int, int, int, off_t);
int munmap(void *, size_t);
int clock_gettime(clockid_t, struct timespec *);
int nanosleep(const struct timespec *, struct timespec *);
int usleep(unsigned int);
pid_t getpid(void);
int gettid(void);
sighandler_t signal(int, sighandler_t);
int raise(int);
unsigned int alarm(unsigned int);
long syscall(long, ...);
int *__errno(void);
#define errno (*__errno())
void *calloc(size_t, size_t);
void *malloc(size_t);
void free(void *);
void qsort(void *, size_t, size_t, int (*)(const void *, const void *));
int __system_property_get(const char *, char *);

/* libdl.so */
void *dlopen(const char *, int);
void *dlsym(void *, const char *);
char *dlerror(void);
int dlclose(void *);

#endif
