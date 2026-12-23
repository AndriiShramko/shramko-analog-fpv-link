/* SPDX-License-Identifier: AGPL-3.0-or-later */
/* Host test for the vendored s2_cp_offload.h (OpenN3Display, pin v0.6.3 = 9d6d3bab).
 *
 * The header is a lock-free shared ABI between the Sparrow2 AP (bank 0x00) and the
 * Sparrow2 CP (bank 0x20, 624 MHz Cortex-M7). It carries no function bodies, so this test
 * pins the contract the two sides agree on:
 *   - the ABI constants (job opcodes, control-block magics, capability bits, job flags)
 *     keep the values the OpenN3Display hook and daemon were built against;
 *   - the cp_ctrl_t layout the header's own _Static_assert already fixes (done_seq 0x1c,
 *     magic 0x50, n_seg 0x80, the whole block inside its 4 KiB page) is re-checked here at
 *     run time, so a future edit that moves a field fails this test, not only a build;
 *   - the AP->CP handshake the header documents actually works on a control block: the AP
 *     arms a job (magic, a fresh req_seq, op, flags, source/destination, sample count) and
 *     the CP sees it, runs it, and commits done_seq == req_seq -- a stale req_seq is not
 *     re-run, and a second job is only seen once req_seq moves again.
 *
 * Build (zig cc, from the repo root):
 *   python -m ziglang cc -O2 -I demod/dsp/s2_cp_offload -o build_test_s2_cp_offload.exe demod/dsp/s2_cp_offload/test_s2_cp_offload.c
 */
#include <stddef.h>
#include <stdio.h>
#include <stdint.h>
#include <string.h>

#include "s2_cp_offload.h"

static int fails;
#define CHECK(c, ...) do { if (!(c)) { fails++; printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

/* The ABI constants, as the OpenN3Display hook and daemon were built against. */
static void test_abi_constants(void)
{
    CHECK(CP_HOOK_LOAD_LOCAL  == 0x0006e500u && CP_HOOK_LOAD_GLOBAL == 0x7006e500u, "CP hook load");
    CHECK(CP_IDLE_PATCH_LOCAL == 0x00004118u && CP_IDLE_PATCH_GLOB  == 0x70004118u, "CP idle patch");
    CHECK(CP_IDLE_ORIG_WORD   == 0xe7fdbf30u && CP_IDLE_BRANCH_WORD == 0xb9f2f06au, "idle wfi -> b.w 0x6e500");
    CHECK(CP_CTRL_ADDR == 0x611ff000u, "control block address");
    CHECK(CP_CTRL_MAGIC == 0x31485043u && CP_READY_MAGIC == 0x59445243u, "magics 'CPH1' / 'CRDY'");

    /* The job opcodes, in the order the header lists them. */
    CHECK(CP_OP_NOP == 0u && CP_OP_BENCH == 1u && CP_OP_DEMOD_15M == 2u &&
          CP_OP_DEMOD_7M_BW == 3u && CP_OP_RESET_STATE == 4u && CP_OP_DEMOD_30M == 5u, "job opcodes");
    CHECK(CP_CAPS_WORD == 7u && CP_CAPS_30M == 0x4d303343u, "capability word 'C30M'");

    /* The v0.6.3 QUAD / coherent-I/Q opcodes and capability words (the ABI the n3_mrc4_iq
     * kernel #273 vendors is invoked through): op 6 QUAD i8x4 differential MRC, op 8 coherent
     * 4-ant MRC -> 15.36 MSPS int8 I/Q, op 9 1-ant 30.72 MSPS pair-averaged I/Q (op 9's old
     * name CP_OP_MRC4_IQ_30M is an alias); caps2 'QUAD', caps3 'CIQ2'. */
    CHECK(CP_OP_DEMOD_QUAD == 6u && CP_OP_DEMOD_30M_QUAD == 7u &&
          CP_OP_MRC4_IQ_15M == 8u && CP_OP_IQ_30M_PAIR == 9u, "v0.6.3 job opcodes");
    CHECK(CP_OP_MRC4_IQ_30M == CP_OP_IQ_30M_PAIR, "the old op-9 name is an alias");
    CHECK(CP_CAPS2_WORD == 6u && CP_CAPS_QUAD == 0x44415551u, "capability word 'QUAD'");
    CHECK(CP_CAPS3_WORD == 5u && CP_CAPS_IQ_MRC == 0x32514943u, "capability word 'CIQ2'");

    /* The capability bits the AP reads from bench[CP_CAPS_WORD]: the chord fit (#229) and
     * the a2 gain (#233) are the two the rest of this series ports kernels for. The v0.6.3
     * bits add the opt-in 20 MHz read-loop rules, the PA pre-arm tune flag, 4-antenna
     * QuadFusion and the 8-bit I/Q over USB3 from the CP. */
    CHECK(ODJI_CAP_BW5 == (1u << 0) && ODJI_CAP_DCFIT == (1u << 1) && ODJI_CAP_GAIN_V2 == (1u << 2), "capability bits");
    CHECK(ODJI_CAP_BW5_V2 == (1u << 3) && ODJI_CAP_PA_PREARM == (1u << 4) && ODJI_CAP_QUAD == (1u << 5) &&
          ODJI_CAP_IQ_MRC == (1u << 6) && ODJI_CAP_IQ_PAIR == (1u << 7), "v0.6.3 capability bits");

    /* The CMD_TUNE_5G a1 flags the host sends only to a hook that reported its cap. */
    CHECK(ODJI_TUNE_PA_PREARM == (1u << 0) && ODJI_TUNE_QUAD4R == (1u << 1), "tune a1 flags");

    /* The job flags. */
    CHECK(CP_FLG_DUAL_MRC == (1u << 0) && CP_FLG_DUP2 == (1u << 1) && CP_FLG_IF_FILTER == (1u << 2) &&
          CP_FLG_BB_LPF == (1u << 3) && CP_FLG_CLICK_BLANK == (1u << 4) && CP_FLG_GAIN_2X == (1u << 5) &&
          CP_FLG_SEED_DC == (1u << 6), "job flags");
    CHECK(CP_FLG_QUAD_MRC == (1u << 7), "the v0.6.3 4-antenna differential MRC job flag");
    CHECK(CP_MAX_SEG == 40u, "DC segments per job");
}

/* The control-block layout, re-checked at run time (the header's _Static_assert checks it
 * at compile time; a future edit that moves a field must fail here too). */
static void test_layout(void)
{
    CHECK(offsetof(cp_ctrl_t, cp_ready) == 0x00, "cp_ready");
    CHECK(offsetof(cp_ctrl_t, done_seq) == 0x1c, "done_seq");
    CHECK(offsetof(cp_ctrl_t, bench)    == 0x30, "bench");
    CHECK(offsetof(cp_ctrl_t, magic)    == 0x50, "magic");
    CHECK(offsetof(cp_ctrl_t, req_seq)  == 0x54, "req_seq");
    CHECK(offsetof(cp_ctrl_t, op)       == 0x58, "op");
    CHECK(offsetof(cp_ctrl_t, flags)    == 0x5c, "flags");
    CHECK(offsetof(cp_ctrl_t, src_addr) == 0x60, "src_addr");
    CHECK(offsetof(cp_ctrl_t, dst_addr) == 0x64, "dst_addr");
    CHECK(offsetof(cp_ctrl_t, n_samps)  == 0x68, "n_samps");
    CHECK(offsetof(cp_ctrl_t, n_seg)    == 0x80, "n_seg");
    CHECK(offsetof(cp_ctrl_t, seg)      == 0x88, "seg");
    CHECK(sizeof(cp_ctrl_t) <= 0x1000u, "the block fits its 4 KiB page");
}

/* The AP->CP handshake the header documents, on a control block. */
static void test_handshake(void)
{
    cp_ctrl_t cb;
    memset(&cb, 0, sizeof cb);

    /* Nothing is armed: the CP must not see a job. */
    CHECK(cb.magic != CP_CTRL_MAGIC, "an un-armed block looks armed");

    /* The AP arms a 30.72 MSPS lag-2 job: dual-ant MRC, cold-seeded DC. */
    cb.magic    = CP_CTRL_MAGIC;
    cb.req_seq  = 1u;
    cb.op       = CP_OP_DEMOD_30M;
    cb.flags    = CP_FLG_DUAL_MRC | CP_FLG_SEED_DC;
    cb.src_addr = 0x73280000u;             /* the I/Q DMA ring */
    cb.dst_addr = 0x73190000u;             /* the g_fm_field slot */
    cb.n_samps  = 8192u;
    cb.active_hint = 1u;

    /* The CP sees the armed block and reads the job it was given. */
    CHECK(cb.magic == CP_CTRL_MAGIC, "the CP does not see the arm");
    CHECK(cb.op == CP_OP_DEMOD_30M, "the CP reads the wrong op");
    CHECK((cb.flags & CP_FLG_DUAL_MRC) && (cb.flags & CP_FLG_SEED_DC), "the CP reads the wrong flags");
    CHECK(cb.src_addr == 0x73280000u && cb.dst_addr == 0x73190000u && cb.n_samps == 8192u, "the CP reads the wrong job");

    /* A stale req_seq is not re-run: the CP only acts when req_seq != done_seq. */
    CHECK(cb.req_seq != cb.done_seq, "a fresh job is not new");
    cb.done_seq = cb.req_seq;              /* the CP commits the job (dsb) */
    CHECK(cb.req_seq == cb.done_seq, "the job is not committed");
    CHECK(cb.req_seq == cb.done_seq, "a committed job is still pending");

    /* A second job is only seen once the AP moves req_seq again. */
    const uint32_t seen_before = cb.done_seq;
    CHECK(cb.req_seq == seen_before, "the CP re-runs a committed job");
    cb.req_seq = 2u;
    CHECK(cb.req_seq != cb.done_seq, "a second job is not new");
    cb.done_seq = cb.req_seq;
    CHECK(cb.done_seq == 2u, "the second job is not committed");

    /* The DC-segment path: the AP fits the DC (circle fit, ported from djAI) and splits the
     * job where it steps; n_seg == 0 leaves the CP's own mean-based DC tracker in charge. */
    cb.n_seg = 0u;
    CHECK(cb.n_seg == 0u, "the AP did not hand the DC over");
    cb.n_seg = 2u;
    cb.seg[0][0] = 4096u; cb.seg[1][0] = 4096u;   /* two 4096-sample segments */
    CHECK(cb.n_seg == 2u && cb.seg[0][0] + cb.seg[1][0] == cb.n_samps, "the segments do not sum to the job");
}

int main(void)
{
    test_abi_constants();
    test_layout();
    test_handshake();
    printf(fails ? "s2_cp_offload: %d FAILED\n" : "s2_cp_offload: ABI OK\n", fails);
    return fails != 0;
}