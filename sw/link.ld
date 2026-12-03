OUTPUT_ARCH(riscv)
ENTRY(_start)
MEMORY { FLASH (rx) : ORIGIN = 0x30000000, LENGTH = 16M }
SECTIONS {
    .text : { KEEP(*(.text.start)) *(.text*) } > FLASH
    .rodata : { *(.rodata*) . = ALIGN(4); } > FLASH
    .data : { *(.data*) *(.sdata*) } > FLASH
    .bss : { *(.bss*) *(.sbss*) *(COMMON) } > FLASH
    ASSERT(SIZEOF(.data) == 0 && SIZEOF(.bss) == 0,
           "This minimal SoC has no writable RAM")
}
