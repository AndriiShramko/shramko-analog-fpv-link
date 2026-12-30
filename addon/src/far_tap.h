/*
 * tap.h - how an analog receiver hands its fields to another program on the same goggles, and all that the two know of each other.
 * This file needs nothing but stdint.h and names nothing of any receiver: a receiver that is changed inside goes on working as long as
 * it fills this. The receiver writes and never waits; readers only read.
 *
 * Meeting: the receiver listens on the abstract unix socket FAR_TAP_NAME (SOCK_SEQPACKET). To who connects it sends one far_tap_hello
 * with one file descriptor (SCM_RIGHTS): a memfd of hello.bytes, sealed against shrinking, opened read-only. While somebody is
 * connected it writes each field into the memory, then sends one byte on the same socket, without waiting (a full socket is no error:
 * the reader is late and will take the newest). Nobody connected: nothing is copied. The line closed: the other one is gone.
 *
 * Memory: far_tap_head, then at head_bytes the slots, slot_bytes each. A slot: far_tap_slot, then at slot_head_bytes the grey lines,
 * width bytes each, lines of them. Field number n is in slot n % slots.
 *
 * Writing field n into its slot: turn = turn + 1 (odd: it is being written), a release fence, the content, a release fence, turn + 1
 * (even), then head.newest = n (release). Reading: newest (acquire), turn (acquire, odd: try again), copy, an acquire fence, turn
 * again: another one than before means the copy is worthless.
 *
 * Changes: a new field of these structures goes to the end or into a reserved place, with the sizes grown and the version kept; a reader
 * goes by the sizes. Whatever changes the meaning of what is here gets the next version, and a reader refuses a version it does not know.
 *
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
#ifndef FAR_TAP_H
#define FAR_TAP_H

#include <stdint.h>

#define FAR_TAP_NAME "shramko-fpv-ar-tap"       /* after a zero byte: abstract, no file */
#define FAR_TAP_MAGIC 0x50415446u               /* "FTAP" */
#define FAR_TAP_VERSION 1u

typedef struct { uint32_t magic, version, bytes, zero; } far_tap_hello;

typedef struct {
    uint32_t magic, version;
    uint32_t head_bytes;        /* where the first slot begins, 64 or more */
    uint32_t slots;             /* 3 to 16 */
    uint32_t slot_bytes;        /* from one slot to the next, a multiple of 64 */
    uint32_t slot_head_bytes;   /* from a slot's begin to its lines, 64 or more */
    uint32_t width, lines_max;  /* 640, 288 */
    uint32_t newest;            /* the number of the newest whole field; before the first one 0xffffffff */
    uint32_t reserved[7];
} far_tap_head;

typedef struct {
    uint32_t turn;              /* odd: being written */
    uint32_t number;            /* the receiver counts its fields, lost ones too, one up each time; begins anew only with the receiver */
    int64_t ns;                 /* CLOCK_MONOTONIC when the field's last samples had come */
    uint16_t lines;             /* 240 or 288 */
    uint8_t lower;              /* 1: its lines lie half a line below those of the other field */
    uint8_t clear;              /* 1: the receiver could follow the picture; 0: snow */
    uint32_t reserved[11];
} far_tap_slot;

_Static_assert(sizeof(far_tap_hello) == 16 && sizeof(far_tap_head) == 64 && sizeof(far_tap_slot) == 64, "the tap's format");

#endif
