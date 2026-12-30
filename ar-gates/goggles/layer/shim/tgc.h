/*
 * tgc.h - the few calls of tinkerglass' common library that WhoopGates' display code makes, so that it is compiled as it is while
 * our program needs nothing of tinkerglass on the goggles.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
#ifndef FAR_TGC_H
#define FAR_TGC_H

#include <stdint.h>

int64_t tgc_mono_ms(void);
void tgc_sleep_ms(int ms);
/* One line. It never waits: when nobody takes it, it is lost. */
void tgc_log(char level, const char *who, const char *text, ...) __attribute__((format(printf, 3, 4)));
void tgc_log_to(int fd);

#endif
