/* Stackless RV32E-subset console. Only x0..x15 and the implemented
 * LUI/ADDI/ADD/LW/LBU/SB/JALR instructions are used.
 * gp=UART, ra=leaf return, sp=hex return (NOT a stack pointer),
 * a3=puts return, s0/s1/a4/a5=handler state. t0/t1 are dispatch scratch.
 */
    .option norvc
    .option norelax
    .macro address reg, symbol
    lui \reg, %hi(\symbol)
    addi \reg, \reg, %lo(\symbol)
    .endm
    .macro jump symbol
    address t0, \symbol
    jalr zero, 0(t0)
    .endm
    .macro invoke symbol
    address t0, \symbol
    jalr ra, 0(t0)
    .endm
    .macro dispatch table, index
    add t1, \index, \index
    add t1, t1, t1
    address t0, \table
    add t0, t0, t1
    lw t0, 0(t0)
    jalr zero, 0(t0)
    .endm
    .macro lookup dst, table, index
    address t0, \table
    add t0, t0, \index
    lbu \dst, 0(t0)
    .endm
    .macro message symbol
    address a0, \symbol
    invoke puts
    .endm
    .macro literal value
    addi a0, zero, \value
    invoke putchar
    .endm

    .section .text.start,"ax"
    .globl _start
_start:
    lui gp, 0x10000
    addi a0, zero, 0x80
    sb a0, 3(gp)
    li a0, (UART_CLKS_PER_BIT / 16) >> 8
    sb a0, 1(gp)
    li a0, (UART_CLKS_PER_BIT / 16) & 255
    sb a0, 0(gp)
    addi a0, zero, 3
    sb a0, 3(gp)
    sb zero, 1(gp)
    sb zero, 4(gp)
    addi a0, zero, 7
    sb a0, 2(gp)
    message banner
    message help_text
    jump prompt

    .section .text,"ax"
prompt:
    message prompt_text
command_wait:
    invoke getchar
    dispatch command_table, a0
command_help:
    message help_text
    jump prompt
command_info:
    message info_text
    jump prompt
command_unknown:
    message unknown_text
    jump prompt

command_quit:
    message quit_text
quit_drain:
    lbu t2, 5(gp)
    dispatch quit_drain_table, t2
quit_park:
    /* No OS or halt instruction: remain here until external reset. */
    jump quit_park

command_echo:
    message echo_text
echo_wait:
    invoke getchar
    dispatch echo_table, a0
echo_byte:
    invoke putchar
    jump echo_wait
echo_done:
    message echo_done_text
    jump prompt

command_dump:
    message page_prompt
page_wait:
    invoke getchar
    dispatch page_table, a0
page_invalid:
    message page_error
    jump command_dump
page_cancel:
    message newline
    jump prompt
page_valid:
    lookup a0, hex_value, a0
    add t1, a0, a0
    add t1, t1, t1
    address t0, page_addresses
    add t0, t0, t1
    lw s0, 0(t0)
    address t0, page_headers
    add t0, t0, t1
    lw a0, 0(t0)
    invoke puts
    addi a5, zero, 0
dump_row:
    add t1, a5, a5
    add t1, t1, t1
    address t0, row_headers
    add t0, t0, t1
    lw a0, 0(t0)
    invoke puts
    addi s1, s0, 0
    addi a4, zero, 0
dump_hex:
    lbu a0, 0(s0)
    invoke hexbyte
    literal 32
    addi s0, s0, 1
    dispatch hex_column_table, a4
dump_hex_next:
    addi a4, a4, 1
    jump dump_hex
dump_ascii_start:
    literal 124
    addi s0, s1, 0
    addi a4, zero, 0
dump_ascii:
    lbu a0, 0(s0)
    lookup a0, printable, a0
    invoke putchar
    addi s0, s0, 1
    dispatch ascii_column_table, a4
dump_ascii_next:
    addi a4, a4, 1
    jump dump_ascii
dump_row_done:
    message row_end
    dispatch row_next_table, a5
dump_next_row:
    addi a5, a5, 1
    jump dump_row

command_test:
    message test_start
    address a5, uart_fail
    addi s0, gp, 7
    .irp value, 0, 85, 170, 255
    addi a0, zero, \value
    sb a0, 7(gp)
    addi a2, zero, -\value
    invoke check_byte
    .endr
    sb zero, 7(gp)
    invoke drain
    addi a0, zero, 2
    sb a0, 2(gp)
    addi a0, zero, 16
    sb a0, 4(gp)
    addi a0, zero, 165
    sb a0, 0(gp)
    addi a4, zero, 0
loopback_wait:
    lbu a0, 5(gp)
    dispatch loopback_status_table, a0
loopback_retry:
    dispatch loopback_count_table, a4
loopback_next:
    addi a4, a4, 1
    jump loopback_wait
loopback_ready:
    addi s0, gp, 0
    addi a2, zero, -165
    invoke check_byte
    invoke drain
    sb zero, 4(gp)
    message uart_pass
    address a5, flash_fail
    address s1, flash_checks
    addi a4, zero, 0
flash_check:
    lw s0, 0(s1)
    lw a2, 4(s1)
    invoke check_byte
    addi s1, s1, 8
    dispatch flash_count_table, a4
flash_check_next:
    addi a4, a4, 1
    jump flash_check
test_pass:
    message flash_pass
    message all_pass
    jump prompt
test_fail:
    sb zero, 4(gp)
    addi a0, zero, 7
    sb a0, 2(gp)
    addi a0, a5, 0
    invoke puts
    jump prompt
check_byte:
    lbu a0, 0(s0)
    add a0, a0, a2
    addi a0, a0, 255
    dispatch equal_table, a0
check_ok:
    jalr zero, 0(ra)

/* Every LSR read checks sticky RX errors before they are cleared. */
putchar:
    lbu t2, 5(gp)
    dispatch tx_status_table, t2
putchar_ready:
    sb a0, 0(gp)
    jalr zero, 0(ra)
getchar:
    lbu a0, 5(gp)
    dispatch rx_status_table, a0
getchar_ready:
    lbu a0, 0(gp)
    jalr zero, 0(ra)
drain:
    lbu t2, 5(gp)
    dispatch drain_table, t2
drain_ready:
    jalr zero, 0(ra)
rx_error:
    sb zero, 4(gp)
    addi a0, zero, 7
    sb a0, 2(gp)
    /* Clear sticky line status before starting the error message. */
    lbu t2, 5(gp)
    message rx_error_text
    jump prompt
puts:
    addi a3, ra, 0
    addi a1, a0, 0
puts_next:
    lbu a0, 0(a1)
    dispatch string_table, a0
puts_byte:
    invoke putchar
    addi a1, a1, 1
    jump puts_next
puts_done:
    jalr zero, 0(a3)
hexbyte:
    addi sp, ra, 0
    addi a2, a0, 0
    lookup a0, hex_high, a2
    invoke putchar
    lookup a0, hex_low, a2
    invoke putchar
    jalr zero, 0(sp)

/* Tables share this translation unit so branch targets remain local symbols. */
#include "console_tables.inc"
