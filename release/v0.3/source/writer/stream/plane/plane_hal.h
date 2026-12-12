/*
 * plane_hal.h -- the libduml_hal.so entry points sdr_plane_out uses, resolved with dlopen/dlsym at run time.
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Part of shramko-analog-fpv-link.
 * Portions Copyright (c) 2026 grom-labs (natartos, AGPL-3.0-or-later), from mods/eyepiece/bridge/{dispout.c,hwdec.c,
 * eyepiece_bridge.c} at commit f51ba1de3c288e4bd931928750f281b464577c9e: the HAL prototypes and the device table.
 *
 * Prototypes and struct layouts follow natartos (zuim) mods/eyepiece/bridge/dispout.c and hwdec.c
 * (AGPL-3.0-or-later), which recovered them by static analysis of the stock test tools. We never link against DJI
 * libraries: a missing symbol is reported, not fatal at load time. laneC_hello uses this same table to prove every
 * name resolves on the device, without calling any of them.
 */
#ifndef PLANE_HAL_H
#define PLANE_HAL_H

#include "bionic_min.h"

typedef struct { const char *name; void *attach, *detach, *rsv; } hal_dev_t;   /* duss_hal_initialize table */
typedef int (*pop_cb_t)(void *inst, int8_t plane, void *fb, void *user);

typedef struct {
    int (*initialize)(hal_dev_t *tbl);
    int (*device_open)(const char *name, void *cfg, void **h);
    int (*device_start)(void *h, void *cfg);
    int (*device_stop)(void *h);
    int (*device_close)(void *h);
    int (*mem_alloc)(void *ion, void **mem, uint32_t size, uint32_t align, uint32_t a5, uint32_t a6);
    int (*mem_map)(void *mem, void **va);
    int (*mem_sync)(void *mem, uint32_t dir);
    int (*mem_free)(void *mem);
    void *attach_ion, *detach_ion, *attach_disp, *detach_disp;
    int (*display_open)(void *dev, void **disp, uint8_t vop);
    int (*display_close)(void *disp);
    int (*aquire_plane)(void *disp, uint8_t mode, int8_t *plane);
    int (*release_plane)(void *disp, int8_t plane);
    int (*register_frame_cycle_callback)(void *disp, int8_t plane, pop_cb_t cb, void *user);
    int (*push_frame)(void *disp, int8_t plane, void *fb);
    int (*blending_set)(void *disp, int8_t plane, void *cfg);
    int (*qsync_set)(void *disp, void *cfg);                 /* optional, never used by default */
} plane_hal_t;

static const struct { const char *name; size_t off; int required; } PLANE_HAL_SYMS[] = {
    { "duss_hal_initialize",                             offsetof(plane_hal_t, initialize), 1 },
    { "duss_hal_device_open",                            offsetof(plane_hal_t, device_open), 1 },
    { "duss_hal_device_start",                           offsetof(plane_hal_t, device_start), 1 },
    { "duss_hal_device_stop",                            offsetof(plane_hal_t, device_stop), 1 },
    { "duss_hal_device_close",                           offsetof(plane_hal_t, device_close), 1 },
    { "duss_hal_mem_alloc",                              offsetof(plane_hal_t, mem_alloc), 1 },
    { "duss_hal_mem_map",                                offsetof(plane_hal_t, mem_map), 1 },
    { "duss_hal_mem_sync",                               offsetof(plane_hal_t, mem_sync), 1 },
    { "duss_hal_mem_free",                               offsetof(plane_hal_t, mem_free), 1 },
    { "duss_hal_attach_ion_mem",                         offsetof(plane_hal_t, attach_ion), 1 },
    { "duss_hal_detach_ion_mem",                         offsetof(plane_hal_t, detach_ion), 1 },
    { "duss_hal_attach_disp",                            offsetof(plane_hal_t, attach_disp), 1 },
    { "duss_hal_detach_disp",                            offsetof(plane_hal_t, detach_disp), 1 },
    { "duss_hal_display_open",                           offsetof(plane_hal_t, display_open), 1 },
    { "duss_hal_display_close",                          offsetof(plane_hal_t, display_close), 1 },
    { "duss_hal_display_aquire_plane",                   offsetof(plane_hal_t, aquire_plane), 1 },
    { "duss_hal_display_release_plane",                  offsetof(plane_hal_t, release_plane), 1 },
    { "duss_hal_display_register_frame_cycle_callback",  offsetof(plane_hal_t, register_frame_cycle_callback), 1 },
    { "duss_hal_display_push_frame",                     offsetof(plane_hal_t, push_frame), 1 },
    { "duss_hal_display_plane_blending_set",             offsetof(plane_hal_t, blending_set), 1 },
    { "duss_hal_display_qsync_set",                      offsetof(plane_hal_t, qsync_set), 0 },
};
#define PLANE_HAL_NSYMS ((int)(sizeof(PLANE_HAL_SYMS) / sizeof(PLANE_HAL_SYMS[0])))

/* Resolve every symbol (library handle first, then the global scope). Logs one line per symbol to log_fd (or
 * nothing if log_fd < 0). Returns the number of missing *required* symbols. Calls none of them. */
static int plane_hal_resolve(plane_hal_t *H, void *lib, int log_fd) {
    int missing = 0;
    for (int i = 0; i < PLANE_HAL_NSYMS; i++) {
        void *p = dlsym(lib, PLANE_HAL_SYMS[i].name);
        if (!p) p = dlsym(RTLD_DEFAULT, PLANE_HAL_SYMS[i].name);
        *(void **)((uint8_t *)H + PLANE_HAL_SYMS[i].off) = p;
        if (!p && PLANE_HAL_SYMS[i].required) missing++;
        if (log_fd >= 0)
            dprintf(log_fd, "  dlsym %-48s %s\n", PLANE_HAL_SYMS[i].name,
                    p ? "found" : (PLANE_HAL_SYMS[i].required ? "MISSING (required)" : "missing (optional)"));
    }
    return missing;
}

#endif
