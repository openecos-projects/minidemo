OUTPUT_ARCH(riscv)
ENTRY(_start)
MEMORY { FLASH (rx) : ORIGIN = 0x30000000, LENGTH = 16M }
SECTIONS {
    .text : { KEEP(*(.text.start)) *(.text*) } > FLASH
    .rodata : { *(.rodata*) } > FLASH
    ASSERT(. <= 0x30010000, "Console code/tables overlap demo pages")
    .console_data 0x30010000 : { KEEP(*(.console_data)) } > FLASH
    .data : { *(.data*) *(.sdata*) } > FLASH
    .bss : { *(.bss*) *(.sbss*) *(COMMON) } > FLASH
    ASSERT(SIZEOF(.data) == 0 && SIZEOF(.bss) == 0, "Console has no writable RAM")
    ASSERT(SIZEOF(.console_data) == 4096, "Expected sixteen 256-byte demo pages")
}
