#!/usr/bin/env python3
"""Exercise every CSR address, instruction form, trap and counter half."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
from csr_generate import ROOT,OUT,CSRS,sha
from csr_run import coverage,inputs


def implemented(address):
    return address in {0x300,0x301,0x304,0x305,0x306,0x310,0x320,0x340,0x341,0x342,0x343,
        0x344,0xb00,0xb80,0xb02,0xb82,0xf11,0xf12,0xf13,0xf14,0xf15} or \
        0x323<=address<=0x33f or 0xb03<=address<=0xb1f or 0xb83<=address<=0xb9f


def program():
    text=['.option norvc','.option norelax','.section .text.init',' .globl _start','_start:',
          'la x19,handler','csrw mtvec,x19','li x22,0','li x23,0','li x6,0xa5a555aa']
    matrix=[]
    # Each request validates its trap count and cause. Reserved CSR reads must
    # trap; writes to the five read-only identification CSRs must also trap.
    for form in ['read','write']:
        for address in range(4096):
            traps=not implemented(address) or (form=='write' and address>>10==3)
            label=f'{form}_{address:03x}'
            text += [f'la x20,{label}',f'li x21,{int(traps)}',f'{label}:',
                     f"{'csrrs x5' if form=='read' else 'csrrw x5'},0x{address:03x},{'x0' if form=='read' else 'x6'}",
                     'csrw mtvec,x19','bne x22,x21,fail','li x22,0']
            matrix.append(dict(form=form,address=address,expected_trap=traps))
    # All six forms, zero source (write suppression), rd=x0, and writable WARL
    # fields. Restore mtvec after each operation so unrelated failures remain visible.
    for name,address,width in CSRS:
        if address>>10==3:continue
        for actual in [address]+([address+0x80] if width==64 else []):
            for form,source in [('csrrw','x6'),('csrrs','x6'),('csrrc','x6'),
                                ('csrrwi','31'),('csrrsi','31'),('csrrci','31'),
                                ('csrrs','x0'),('csrrc','x0'),('csrrsi','0'),('csrrci','0')]:
                for rd in ['x5','x0']:
                    text += [f'{form} {rd},0x{actual:03x},{source}','csrw mtvec,x19']
    # Explicit counter rollover and half-write combinations, with both enables
    # inhibited while preparing the 64-bit boundary.
    for inhibit in range(4):
        value=(inhibit&1)|((inhibit>>1)<<2)
        for bit in [0,7,8,15,16,23,24,31,32,39,40,47,48,55,56,63]:
            boundary=(1<<bit)-1
            text+=['csrwi mcountinhibit,5']
            for lo,hi in [(0xb00,0xb80),(0xb02,0xb82)]:
                text += [f'li x6,0x{boundary>>32:08x}',f'csrw 0x{hi:03x},x6',
                         f'li x6,0x{boundary&0xffffffff:08x}',f'csrw 0x{lo:03x},x6']
            text += [f'csrwi mcountinhibit,{value}','.rept 10','nop','.endr',
                     'csrr x5,mcycle','csrr x5,mcycleh','csrr x5,minstret','csrr x5,minstreth']
    text+=['la x7,success','j print','fail:','la x7,failure','print:','li x8,0x10000000',
           '1: lbu x9,0(x7)','beqz x9,2f','sb x9,0(x8)','addi x7,x7,1','j 1b',
           '2: la x8,tohost','la x9,success','li x10,1','bltu x7,x9,3f','j 4f',
           '3: li x10,3','4: sw x10,0(x8)','j .',
           '.balign 4','handler:',
           'csrr x28,mcause','li x29,2','bne x28,x29,fail','csrr x28,mepc','bne x28,x20,fail',
           'addi x28,x28,4','csrw mepc,x28','addi x22,x22,1','addi x23,x23,1','mret',
           '.section .rodata','failure: .asciz "TEST FAILED\\n"','success: .asciz "TEST PASSED\\n"',
           '.section .data',' .balign 8','tohost: .dword 0']
    return '\n'.join(text)+'\n',matrix


def main():
    out=OUT/'stress';out.mkdir(parents=True,exist_ok=True)
    initial=inputs();binary=OUT/'arch/Vrv32_core'
    build=json.loads((OUT/'arch/build_manifest.json').read_text())
    assert initial==build['inputs'] and sha(binary)==build['binary_sha256']
    source,matrix=program();assembly=out/'stress.S';assembly.write_text(source)
    linker=out/'link.ld';linker.write_text('ENTRY(_start)\nSECTIONS { . = 0x80000000; .text : { *(.text.init) *(.text*) } .rodata : { *(.rodata*) } .data : { *(.data*) } }\n')
    prefix=ROOT/'build/gcc15/bin/riscv-none-elf-'
    elf=out/'stress.elf';image=out/'stress.bin'
    subprocess.run([str(prefix)+'gcc','-march=rv32imc_zicsr_zifencei','-mabi=ilp32','-nostdlib','-nostartfiles',
        '-Wl,--no-relax','-T',linker,assembly,'-o',elf],check=True,capture_output=True,text=True)
    subprocess.run([str(prefix)+'objcopy','-O','binary',elf,image],check=True)
    symbols=subprocess.check_output([str(prefix)+'nm',elf],text=True)
    tohost=int(re.search(r'^([0-9a-f]+)\s+\w\s+tohost$',symbols,re.M)[1],16)
    rows=[]
    for waits in [0,1]:
        run=subprocess.run([binary,image,hex(tohost),'614861',str(waits)],cwd=ROOT,text=True,capture_output=True,timeout=180)
        log=run.stdout+run.stderr;path=out/f'waits_{waits}.log';path.write_text(log)
        assert run.returncode==0 and 'ACT_PASS' in log and 'TEST PASSED' in log,log[-8000:]
        seen=coverage(log)
        assert seen['traps']==sum(row['expected_trap'] for row in matrix)
        assert seen['forms']==63 and seen['reads']==(1<<len(CSRS))-1
        expected_writes=sum(1<<i for i,(_,address,_) in enumerate(CSRS) if address>>10!=3)
        assert seen['writes']==expected_writes
        rows.append(dict(waits=waits,coverage=seen,log_sha256=sha(path),
                         result=next(line for line in log.splitlines() if line.startswith('ACT_PASS'))))
        print('CSR_STRESS_PASS',waits,json.dumps(seen),flush=True)
    assert inputs()==initial
    report=dict(status='PASS',inputs=initial,script_sha256=sha(Path(__file__)),binary_sha256=sha(binary),
        program_sha256=sha(assembly),image_sha256=sha(image),matrix=matrix,tests=rows)
    (out/'results.json').write_text(json.dumps(report,indent=2)+'\n')


if __name__=='__main__':main()
