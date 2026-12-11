/*
 * crt_bionic.c -- program entry for bionic executables built without the NDK (replaces crtbegin_dynamic.o).
 * SPDX-License-Identifier: AGPL-3.0-or-later
 * Part of shramko-analog-fpv-link.
 *
 * /system/bin/linker64 maps us, runs our DT_INIT_ARRAY (we have none) and jumps to _start with sp -> argc.
 * We hand the raw argument block to bionic's __libc_init(raw_args, onexit, main, structors), exactly the call
 * crtbegin makes; it sets up libc and calls exit(main(argc, argv, envp)). The structors block is all zero:
 * no preinit/init/fini arrays to run (the field layout of newer bionic adds three counts; zero is valid there too).
 * The .note.android.ident note declares API 28 (Android 9) like an NDK build would.
 */
#include "bionic_min.h"

typedef struct {
    void (**preinit_array)(void);
    void (**init_array)(void);
    void (**fini_array)(void);
    size_t preinit_array_count, init_array_count, fini_array_count;
} structors_array_t;

extern int main(int argc, char **argv, char **envp);
__attribute__((noreturn)) void __libc_init(void *raw_args, void (*onexit)(void),
                                           int (*slingshot)(int, char **, char **),
                                           const structors_array_t *structors);

static const structors_array_t g_structors = { 0, 0, 0, 0, 0, 0 };

__attribute__((used, noreturn, visibility("hidden"))) void lanec_start_main(void *raw_args) {
    __libc_init(raw_args, 0, &main, &g_structors);
}

__asm__(
    "  .text\n"
    "  .globl _start\n"
    "  .type _start, %function\n"
    "_start:\n"
    "  mov x29, #0\n"
    "  mov x30, #0\n"
    "  mov x0, sp\n"
    "  b lanec_start_main\n"
    "  .size _start, . - _start\n"
    /* ELF note: namesz 8 "Android\0", descsz 4 (API level), type 1 */
    "  .section .note.android.ident, \"a\", %note\n"
    "  .balign 4\n"
    "  .long 8\n"
    "  .long 4\n"
    "  .long 1\n"
    "  .asciz \"Android\"\n"
    "  .long 28\n"
    "  .text\n");
