/*
 * stub_libc.c / stub libdl -- link-time stand-ins for bionic's libc.so and libdl.so (never shipped, never run).
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Part of shramko-analog-fpv-link.
 *
 * Only the names matter: the executable gets DT_NEEDED libc.so / libdl.so and unversioned undefined symbols, which
 * the device's /system/bin/linker64 binds to the real bionic exports (default version). Build twice:
 *   -DSTUB_LIBC -Wl,-soname,libc.so    and    -DSTUB_LIBDL -Wl,-soname,libdl.so
 * Every name used by bionic_min.h callers must be listed here; elfcheck.py fails on any undefined symbol that
 * neither stub exports.
 */
#define S(n) void n(void) {}

#ifdef STUB_LIBC
S(__libc_init) S(exit) S(_exit) S(getenv) S(strtol) S(strtoul) S(atoi) S(strcmp) S(strncmp) S(strlen) S(strerror)
S(memcpy) S(memset) S(memcmp) S(snprintf) S(vsnprintf) S(dprintf) S(write) S(read) S(pwrite) S(open) S(close)
S(unlink) S(access) S(ftruncate) S(lseek) S(flock) S(mmap) S(munmap) S(clock_gettime) S(nanosleep) S(usleep)
S(getpid) S(gettid) S(signal) S(raise) S(alarm) S(syscall) S(__errno) S(calloc) S(malloc) S(free) S(qsort)
S(__system_property_get)
#endif

#ifdef STUB_LIBDL
S(dlopen) S(dlsym) S(dlerror) S(dlclose)
#endif
