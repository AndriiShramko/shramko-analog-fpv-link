/*
 * plane_host_prelude.h -- host build of sdr_plane_out.c for test_plane_sig.c ONLY (x86_64 Linux, static musl, run in
 * WSL). Real libc headers instead of bionic_min.h, and dlopen/dlsym routed to the test's fake libduml_hal table, so
 * the unchanged exit paths (signals, watchdogs, cleanup, GUI-hide lease) run against a HAL that can hang or crash.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Part of shramko-analog-fpv-link.
 */
#ifndef PLANE_HOST_PRELUDE_H
#define PLANE_HOST_PRELUDE_H
#define _GNU_SOURCE
#include <stdint.h>
#include <stddef.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <signal.h>
#include <time.h>
#include <errno.h>
#include <dlfcn.h>
#include <sys/mman.h>
#include <sys/file.h>
#include <sys/syscall.h>

#define NR_futex           SYS_futex
#define NR_rt_sigprocmask  SYS_rt_sigprocmask
#ifndef FUTEX_WAIT
#define FUTEX_WAIT 0
#define FUTEX_WAKE 1
#endif
#define BIONIC_MIN_H 1          /* plane_hal.h / plane_core.h: the headers above stand in for bionic_min.h */

static void *host_dlopen(const char *name, int flags);
static void *host_dlsym(void *lib, const char *name);
#define dlopen(n, f) host_dlopen(n, f)
#define dlsym(l, n)  host_dlsym(l, n)

#endif
