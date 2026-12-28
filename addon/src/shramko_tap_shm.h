// SPDX-License-Identifier: AGPL-3.0-or-later
/* shramko_tap_shm.h: the decoded analog picture in shared memory, for another program on the same goggles.
 *
 * This header is all a reader needs. SHRAMKO_TAP_VERSION changes when the layout does; a reader refuses another one.
 *
 * How a reader gets it
 *   1. connect() to the unix socket (SOCK_SEQPACKET) SHRAMKO_TAP_SOCKET in the receiver's run folder: $TG_RUN_ROOT when
 *      that is set, else /data/tinkerglass/run. The receiver takes only a reader with its own uid.
 *   2. recvmsg() one struct shramko_tap_hello with one descriptor (SCM_RIGHTS). Check magic, version and size.
 *   3. mmap(NULL, size, PROT_READ, MAP_SHARED, descriptor, 0). The descriptor is read-only and the size is sealed.
 *   4. Keep the socket open and send nothing: while a reader is connected the receiver copies, otherwise it does not.
 *      The socket closes when the receiver ends (another channel is another receiver: connect again).
 *
 * What is in it
 *   `field[number % SHRAMKO_TAP_FIELDS]`: a field from its first line on. `lines` grows while it comes in, so a reader
 *   need not wait for the end. Numbers go up by one for every field the decoder ended, whether the panel showed it or not.
 *   `text[number % SHRAMKO_TAP_FIELDS]`: the blocks with the flight controller's text in the field of that number. They
 *   are found by another thread and come some milliseconds after the field's last line. No record comes for a field the
 *   panel did not show (the scaler was busy), so never wait for one.
 *   `vsync_us`: when the panel's last refresh began.
 *   A record lives for three fields (50 ms NTSC, 60 ms PAL). After connecting wait for a new number: what is there first
 *   may be from an earlier reader.
 *
 * The writer never waits. So a reader looks at `valid` before and at `begun` after it took what it needs:
 *   shramko_tap_there(), copy, shramko_tap_kept(). When the second says 0 the copy is torn: throw it away.
 *
 * All times are CLOCK_MONOTONIC in microseconds, the receiver's own clock.
 */
#ifndef SHRAMKO_TAP_SHM_H
#define SHRAMKO_TAP_SHM_H
#include <stdint.h>

#define SHRAMKO_TAP_SOCKET  "shramko-tap.sock"
#define SHRAMKO_TAP_MAGIC   0x50415453u     /* "STAP" */
#define SHRAMKO_TAP_VERSION 1u
#define SHRAMKO_TAP_FIELDS  3               /* records in each ring */
#define SHRAMKO_TAP_WIDTH   640             /* pixels a line */
#define SHRAMKO_TAP_HEIGHT  288             /* lines at most: PAL. NTSC has 240 */
#define SHRAMKO_TAP_COLS    120             /* text blocks a line at most */

/* The one message on the socket */
struct shramko_tap_hello {
    uint32_t magic, version;
    uint32_t size;                          /* bytes to map */
    uint32_t spare;                         /* 0 */
};

#define SHRAMKO_TAP_ENDED 1u                /* state: the field is complete */
#define SHRAMKO_TAP_CLEAR 2u                /* and it is a picture, not noise (the receiver's own judgement, view/video.h) */

struct shramko_tap_field {
    _Alignas(64) uint32_t begun;            /* number + 1; written before anything else of the record changes */
    uint32_t valid;                         /* number + 1; written when height and lower are right */
    uint32_t height;                        /* 240 or 288 */
    uint32_t lower;                         /* 1: its lines lie half a line below those of the other half picture */
    uint32_t lines;                         /* ready so far, from the top */
    uint32_t state;                         /* SHRAMKO_TAP_ENDED, SHRAMKO_TAP_CLEAR; 0 while it comes in */
    int64_t line_us;                        /* when the last of `lines` was complete on the air, but for the radio's constant delay */
    int64_t end_us;                         /* with SHRAMKO_TAP_ENDED: when the field's last samples arrived */
    _Alignas(64) uint8_t y[SHRAMKO_TAP_HEIGHT][SHRAMKO_TAP_WIDTH];   /* grey, 16 black to 235 white */
};

struct shramko_tap_text {
    _Alignas(64) uint32_t begun, valid;     /* as above */
    uint32_t height;                        /* lines in map */
    uint32_t cols;                          /* blocks a line: block b covers pixels b * 640 / cols to (b + 1) * 640 / cols */
    _Alignas(64) uint8_t map[SHRAMKO_TAP_HEIGHT][SHRAMKO_TAP_COLS];      /* by field line and block: 1 hard white next to black, as text is */
};

struct shramko_tap {
    uint32_t magic, version, size, spare;
    _Alignas(64) uint32_t newest;           /* number + 1 of the last field that began, 0: none yet */
    uint32_t newest_text;                   /* number + 1 of the last text record, 0: none yet */
    _Alignas(64) int64_t vsync_us;          /* the panel's last refresh; 0 or old while the panel does not follow the camera */
    struct shramko_tap_field field[SHRAMKO_TAP_FIELDS];
    struct shramko_tap_text text[SHRAMKO_TAP_FIELDS];
};

/* ---- for readers: r is a field or a text record ---- */
/* Is it the record of `number`, ready to be read? For a field: then `lines` lines are there, and more may come. */
#define shramko_tap_there(r, number) (__atomic_load_n(&(r)->valid, __ATOMIC_ACQUIRE) == (uint32_t)(number) + 1u)
/* After the copy: was it that record all the time? */
#define shramko_tap_kept(r, number) (__atomic_thread_fence(__ATOMIC_ACQUIRE), __atomic_load_n(&(r)->begun, __ATOMIC_RELAXED) == (uint32_t)(number) + 1u)
/* What grows or comes late in a record */
#define shramko_tap_now(p) __atomic_load_n(p, __ATOMIC_ACQUIRE)
#endif
