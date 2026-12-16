.section .text.start,"ax",@progbits
.balign 4
.global _start
_start:
    li sp,0x80010000
    csrw mie,zero
    csrci mstatus,8
    la t0,boot_trap
    csrw mtvec,t0
    call boot_main
1:  j 1b
.balign 4
boot_trap:
    li sp,0x80010000
    csrw mie,zero
    csrci mstatus,8
    call boot_recovery
1:  j 1b
