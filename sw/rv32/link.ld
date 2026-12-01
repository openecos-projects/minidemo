OUTPUT_ARCH(riscv)
ENTRY(_start)
MEMORY {
    FLASH (rx) : ORIGIN = 0x30000000, LENGTH = 16M
    IRAM (rwx) : ORIGIN = 0x80000000, LENGTH = 32K
    DRAM (rw) : ORIGIN = 0x80008000, LENGTH = 32K
}
SECTIONS {
    .boot : { KEEP(*(.boot)) . = ALIGN(4); } > FLASH
    .text : {
        __text_start = .;
        KEEP(*(.text.start)) *(.text*) *(.rodata*) *(.srodata*)
        . = ALIGN(4); __text_end = .;
    } > IRAM AT> FLASH
    __text_load = LOADADDR(.text);
    .data : {
        __data_start = .; *(.data*) *(.sdata*)
        . = ALIGN(4); __data_end = .;
    } > DRAM AT> FLASH
    __data_load = LOADADDR(.data);
    .bss (NOLOAD) : {
        __bss_start = .; *(.bss*) *(.sbss*) *(COMMON)
        . = ALIGN(4); __bss_end = .;
    } > DRAM
    __stack_top = ORIGIN(DRAM) + LENGTH(DRAM);
    ASSERT(__bss_end + 4096 <= __stack_top, "Insufficient stack")
}
