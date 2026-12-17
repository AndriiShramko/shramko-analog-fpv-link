/*
 * Sparrow2 AP ITCM volatile hook linker script (N3 fw 01.00.0900).
 * - Code + rodata live in unused AP ITCM (0x00051000..0x00056fff), mapped RX (AP=6, XN=0) by MPU R0.
 * - Writable .bss lives in former LK SRAM from 0x61180000, already mapped full RW (AP=3, XN=1) by stock AP MPU R4
 *   (0x61000000..0x61200000). HOOK_RAM below allows 256 KiB (0x61180000..0x611bffff, STREAM-SPEC budget).
 *   Known unused: 0x61180000..0x6118ffff (the original hook; its .bss ended at 0x61191004).
 *   The F8 (lane B) build ends .bss at ~0x6119de54 (see stream/ap_out/build.log, __bss_end). The range
 *   0x61191004..__bss_end is NOT yet shown unused by stock firmware: before loading this hook the lead reads it
 *   twice, seconds apart, on the running old hook (s2_usb3_ctl read, see stream/ap_STATUS.md); it must be all
 *   zero or unchanged. The hook zeroes all of .bss at entry.
 * - No DTCM section (round 4): 0x200c0000 is past the 640 KiB of physical DTCM (writes dropped, reads 0; see
 *   stream/ap_fast.h). The hook's zero-wait region is chosen at run time (CMD_AP_FAST) after a write-readback check.
 */
ENTRY(odji_omc_hook)

MEMORY
{
    HOOK_ITCM (rx) : ORIGIN = 0x00051000, LENGTH = 24K
    HOOK_RAM  (rw) : ORIGIN = 0x61180000, LENGTH = 256K
}

SECTIONS
{
    .text : {
        KEEP(*(.text.entry))
        *(.text .text.*)
        *(.rodata .rodata.*)
    } > HOOK_ITCM

    .bss (NOLOAD) : {
        __bss_start = .;
        *(.bss .bss.*)
        *(COMMON)
        __bss_end = .;
    } > HOOK_RAM

    /DISCARD/ : {
        *(.ARM.exidx*)
        *(.ARM.extab*)
        *(.comment)
        *(.note*)
    }
}
