.section .boot,"ax",@progbits
.global _start
_start:
    la t0,__text_load
    la t1,__text_start
    la t2,__text_end
1:  bgeu t1,t2,2f
    lw t3,0(t0)
    sw t3,0(t1)
    addi t0,t0,4
    addi t1,t1,4
    j 1b
2:  la t0,__data_load
    la t1,__data_start
    la t2,__data_end
3:  bgeu t1,t2,4f
    lw t3,0(t0)
    sw t3,0(t1)
    addi t0,t0,4
    addi t1,t1,4
    j 3b
4:  la t0,__bss_start
    la t1,__bss_end
5:  bgeu t0,t1,6f
    sw zero,0(t0)
    addi t0,t0,4
    j 5b
6:  la sp,__stack_top
    fence.i
    la t0,ram_start
    jr t0

.section .text.start,"ax",@progbits
ram_start:
    la t0,trap_entry
    csrw mtvec,t0
    call main
1:  j 1b

.balign 4
trap_entry:
    addi sp,sp,-128
    sw ra,0(sp)
    sw gp,8(sp)
    sw tp,12(sp)
    sw t0,16(sp)
    sw t1,20(sp)
    sw t2,24(sp)
    sw s0,28(sp)
    sw s1,32(sp)
    sw a0,36(sp)
    sw a1,40(sp)
    sw a2,44(sp)
    sw a3,48(sp)
    sw a4,52(sp)
    sw a5,56(sp)
    sw a6,60(sp)
    sw a7,64(sp)
    sw s2,68(sp)
    sw s3,72(sp)
    sw s4,76(sp)
    sw s5,80(sp)
    sw s6,84(sp)
    sw s7,88(sp)
    sw s8,92(sp)
    sw s9,96(sp)
    sw s10,100(sp)
    sw s11,104(sp)
    sw t3,108(sp)
    sw t4,112(sp)
    sw t5,116(sp)
    sw t6,120(sp)
    csrr a0,mcause
    call trap_handler
    lw ra,0(sp)
    lw gp,8(sp)
    lw tp,12(sp)
    lw t0,16(sp)
    lw t1,20(sp)
    lw t2,24(sp)
    lw s0,28(sp)
    lw s1,32(sp)
    lw a0,36(sp)
    lw a1,40(sp)
    lw a2,44(sp)
    lw a3,48(sp)
    lw a4,52(sp)
    lw a5,56(sp)
    lw a6,60(sp)
    lw a7,64(sp)
    lw s2,68(sp)
    lw s3,72(sp)
    lw s4,76(sp)
    lw s5,80(sp)
    lw s6,84(sp)
    lw s7,88(sp)
    lw s8,92(sp)
    lw s9,96(sp)
    lw s10,100(sp)
    lw s11,104(sp)
    lw t3,108(sp)
    lw t4,112(sp)
    lw t5,116(sp)
    lw t6,120(sp)
    addi sp,sp,128
    mret
