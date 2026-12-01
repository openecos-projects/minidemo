.section .text.start,"ax",@progbits
.global _start
_start:
    .irp n,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31
    addi x\n,zero,0
    .endr
    la sp,__stack_top
    la t0,__bss_start
    la t1,__bss_end
1:  bgeu t0,t1,2f
    sw zero,0(t0)
    addi t0,t0,4
    j 1b
2:  call main
    bnez a0,3f
    ebreak
3:  .word 0xffffffff
    j 3b
