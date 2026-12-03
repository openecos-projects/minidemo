/* This core has 16 GPRs and a small instruction subset. No stack or RAM.
 * All instruction fetches AND string loads go through the SPI flash pins.
 * The original 16550 UART has a 16-byte FIFO; this demo enqueues 11 bytes.
 */
    .option norvc
    .option norelax
    .section .text.start, "ax"
    .globl _start
_start:
    lui a0, 0x10000
    /* Original old_ip UART: byte register offsets, 16x baud prescaler. */
    addi a2, zero, 0x80
    sb a2, 3(a0)            /* LCR: DLAB=1 */
    li a2, (UART_CLKS_PER_BIT / 16) >> 8
    sb a2, 1(a0)            /* DLM */
    li a2, (UART_CLKS_PER_BIT / 16) & 0xff
    sb a2, 0(a0)            /* DLL: 27 at the default 432 clocks/bit */
    addi a2, zero, 3
    sb a2, 3(a0)            /* LCR: 8N1, DLAB=0 */
    addi a2, zero, 7
    sb a2, 2(a0)            /* FCR: clear TX/RX FIFOs */
    lui a1, %hi(message)
    addi a1, a1, %lo(message)

    .macro putchar offset
    lbu a2, \offset(a1)
    sb a2, 0(a0)
    .endm

    putchar 0
    putchar 1
    putchar 2
    putchar 3
    putchar 4
    putchar 5
    putchar 6
    putchar 7
    putchar 8
    putchar 9
    putchar 10

    /* JALR is supported; conditional branches and JAL are not. */
    lui a3, %hi(park)
    addi a3, a3, %lo(park)
park:
    jalr zero, 0(a3)

    .section .rodata, "a"
    .balign 4
message:
    .ascii "hello ecos\n"
