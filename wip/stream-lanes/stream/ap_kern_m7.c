/*
 * ap_kern_m7.c -- the CMD_IQ_STREAM_PH chunk kernel as one external function, only to read its Cortex-M7 assembly
 * (zig cc -S) for the cycle estimate. Same header and flags as the hook. Not linked into anything.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 */
#define APK_USE_LDM 1
#include "ap_ph_kernel.h"

void apk_kernel_one(apk_t *k, const uint32_t *ring, uint32_t steps, uint32_t off, uint32_t n, uint32_t *stg,
                    int8_t *out, const int8_t *lut)
{
    apk_chunk(k, ring, steps, off, n, 0u, 1u, stg, out, lut);
}

void apk_fmk_one(fmk_state_t *st, const uint32_t *in, uint32_t n, int8_t *out, const int8_t *lut)
{
    fmk_one_block(st, in, n, 2u, out, lut);
}
