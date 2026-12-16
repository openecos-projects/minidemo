OUTPUT_ARCH(riscv)
ENTRY(_start)
MEMORY { ROM (rx) : ORIGIN = 0x00010000, LENGTH = 4K }
SECTIONS {
    .text : { KEEP(*(.text.start)) *(.text*) *(.rodata*) *(.srodata*) . = ALIGN(4); } > ROM
    .data : { *(.data*) *(.sdata*) } > ROM
    .bss : { *(.bss*) *(.sbss*) *(COMMON) } > ROM
    ASSERT(SIZEOF(.data)==0 && SIZEOF(.bss)==0,"Boot ROM must not require mutable globals")
    /DISCARD/ : { *(.comment*) *(.eh_frame*) *(.riscv.attributes) }
}
