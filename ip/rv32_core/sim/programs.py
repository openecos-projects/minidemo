#!/usr/bin/env python3
"""Generate deterministic legal RV32I instruction streams for Spike differential tests."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import cross_prefix

import argparse
import json
from pathlib import Path
import random
import struct
import os
import shutil
import subprocess
import zlib


def i(op, rd, f3, rs1, imm):
    return ((imm & 4095) << 20) | rs1 << 15 | f3 << 12 | rd << 7 | op


def r(rd, f3, rs1, rs2, f7=0):
    return f7 << 25 | rs2 << 20 | rs1 << 15 | f3 << 12 | rd << 7 | 0x33


def s(f3, rs1, rs2, imm):
    return ((imm & 4095) >> 5) << 25 | rs2 << 20 | rs1 << 15 | f3 << 12 | (imm & 31) << 7 | 0x23


def b(f3, rs1, rs2, imm):
    return ((imm >> 12) & 1) << 31 | ((imm >> 5) & 63) << 25 | rs2 << 20 | rs1 << 15 | f3 << 12 | ((imm >> 1) & 15) << 8 | ((imm >> 11) & 1) << 7 | 0x63


def j(rd, imm):
    return ((imm >> 20) & 1) << 31 | ((imm >> 1) & 1023) << 21 | ((imm >> 11) & 1) << 20 | ((imm >> 12) & 255) << 12 | rd << 7 | 0x6f


def li(code, rd, value):
    upper = (value + 0x800) >> 12
    code.extend([((upper & 0xfffff) << 12) | rd << 7 | 0x37, i(0x13, rd, 0, rd, value)])


def csr(f3,rd,rs1,address):
    return address<<20 | rs1<<15 | f3<<12 | rd<<7 | 0x73


def machine_program(seed):
    rng=random.Random(seed)
    code=[i(0x13,rd,0,0,0) for rd in range(1,32)]
    li(code,28,0x80030000)
    li(code,1,0x80002000)
    code.append(csr(1,0,1,0x305))
    # All six CSR operations, including x0 and immediate zero write suppression.
    for n in range(180):
        li(code,1,rng.getrandbits(32))
        code.append(csr(rng.choice([1,2,3,5,6,7]),rng.choice([0,2,3]),rng.choice([0,1,31]),0x340))
        code.append(csr(2,4,0,0x340))
    for address,values in [(0x300,[0,8,0x88,0x1800]),(0x304,[0,8,0x80,0x800,0x888]),
                           (0x341,[0x80000000,0x80000004]),(0x342,[0,2,0x80000007]),
                           (0x343,[0,0x12345678,0xffffffff])]:
        for value in values:
            li(code,1,value)
            code += [csr(1,2,1,address),csr(2,3,0,address)]
    # Counters are frozen before explicit values are checked, avoiding assumptions
    # about reference-model vs hardware cycle counts.
    code += [csr(5,0,5,0x320)]
    for address in [0xb00,0xb80,0xb02,0xb82]:
        code.append(csr(1,0,0,address))
        for value in [0,0xffffffff,0x12345678]:
            li(code,1,value)
            code += [csr(1,2,1,address),csr(2,3,0,address)]
    code += [csr(5,0,0,0x320)]
    # All unimplemented machine HPM event/counter CSRs are legal RAZ/WI.
    # Exercise both halves and all CSR update forms against independent Spike.
    li(code,1,0xffffffff)
    for address in [*range(0x323,0x340),*range(0xb03,0xb20),*range(0xb83,0xba0)]:
        code += [csr(f3,2,1,address) for f3 in [1,2,3,5,6,7]]
        code.append(csr(2,3,0,address))
    # Architectural exception handler advances mepc and counts recoveries in x26.
    code += [0x00000073,0xffffffff,i(3,4,2,28,1),s(2,28,5,2),i(3,4,2,0,0),
             s(2,0,5,0),csr(1,0,1,0xf14),csr(2,1,0,0x777)]
    # Neither Zicntr nor Zihpm is advertised: user aliases must trap.
    code += [csr(2,1,0,address) for address in [0xc00,0xc01,0xc02,0xc80,0xc81,0xc82,
              *range(0xc03,0xc20),*range(0xc83,0xca0)]]
    code += [0x00100073]
    assert len(code)*4 < 0x2000
    code += [0]*(0x2000//4-len(code))
    code += [csr(2,20,0,0x342),csr(2,21,0,0x343),csr(2,22,0,0x341),
             csr(2,23,0,0x300),i(0x13,22,0,22,4),csr(1,0,22,0x341),
             i(0x13,26,0,26,1),0x30200073]
    return b''.join(struct.pack('<I',v) for v in code)


def interrupt_program(vectored):
    code=[i(0x13,rd,0,0,0) for rd in range(1,32)]
    li(code,28,0x80030000)
    li(code,1,0x80002000+int(vectored));code.append(csr(1,0,1,0x305))
    li(code,1,0x888);code.append(csr(1,0,1,0x304))
    code.append(csr(6,0,8,0x300))
    li(code,29,2000)
    code += [i(0x13,5,0,5,1),s(2,28,5,0),i(3,6,2,28,0),i(0x13,29,0,29,-1),b(1,29,0,-16),0x00100073]
    code += [0]*(0x2000//4-len(code))
    # All vector slots jump to a common handler at +0x40.
    code += [j(0,0x40-4*n) for n in range(16)]
    code += [csr(2,20,0,0x342),csr(2,21,0,0x343),csr(2,22,0,0x341),
             csr(2,23,0,0x300),i(0x13,26,0,26,1),0x30200073]
    return b''.join(struct.pack('<I',v) for v in code)


def program(seed, length=4000):
    rng = random.Random(seed)
    code = [i(0x13, rd, 0, 0, 0) for rd in range(1, 32)]
    li(code, 28, 0x80030000)
    values = [0, 1, 0xffffffff, 0x80000000, 0x7fffffff, 0xaaaaaaaa, 0x55555555, 31, 32, 63]
    for rd in range(1, 28):
        li(code, rd, values[rd % len(values)])
    # Every R-type operation, shift extremes, and all immediate operations.
    for f3 in range(8):
        for f7 in ([0, 0x20] if f3 in [0, 5] else [0]):
            for rs1 in range(1, 11):
                for rs2 in range(1, 11):
                    code.append(r(27, f3, rs1, rs2, f7))
    for _ in range(length):
        rd, rs1, rs2 = [rng.randrange(28) for _ in range(3)]
        op = rng.randrange(10)
        if op <= 2:
            f3 = rng.randrange(8)
            f7 = rng.choice([0, 0x20]) if f3 in [0, 5] else 0
            code.append(r(rd, f3, rs1, rs2, f7))
        elif op <= 4:
            f3 = rng.randrange(8)
            imm = rng.randrange(-2048, 2048)
            if f3 == 1:
                imm = rng.randrange(32)
            if f3 == 5:
                imm = rng.randrange(32) | rng.choice([0, 0x400])
            code.append(i(0x13, rd, f3, rs1, imm))
        elif op in [5, 6]:
            f3 = rng.choice([0, 1, 2, 4, 5])
            offset = rng.randrange(1024) & ~((1 << (f3 & 3)) - 1)
            code.append(i(3, rd, f3, 28, offset) if op == 5 else s(f3 & 3, 28, rs2, offset))
        elif op == 7:
            code.extend([b(rng.choice([0, 1, 4, 5, 6, 7]), rs1, rs2, 8), s(2, 28, rs1, 1024)])
        elif op == 8:
            code.append((rng.randrange(1 << 20) << 12) | rd << 7 | rng.choice([0x37, 0x17]))
        else:
            # A call, return through odd JALR address, and skipped store.
            code.extend([j(31, 12), j(0, 20), s(2, 28, rs1, 1028),
                         i(0x13, 31, 0, 31, 1), i(0x13, rd, 0, rs1, 1), i(0x67, 0, 0, 31, 0)])
    # Backward branch loop exercises branch repair repeatedly.
    code += [i(0x13, 29, 0, 0, 97), i(0x13, 29, 0, 29, -1), b(1, 29, 0, -4)]
    # Modify a future instruction, then make it executable with FENCE.I.
    target = 0x80000000 + (len(code) + 7) * 4
    li(code, 30, target)
    li(code, 31, i(0x13, 5, 0, 0, 42))
    code += [s(2, 30, 31, 0), 0x0000100f, 0x0ff0000f, i(0x13, 5, 0, 0, 1), 0x00100073]
    return b"".join(struct.pack("<I", insn) for insn in code)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("build/rv32_core/programs"))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    manifest = []
    for seed in range(1, 17):
        image = program(seed)
        name = f"rv32i_{seed}.bin"
        (args.out / name).write_bytes(image)
        manifest.append({"seed": seed, "image": name, "image_bytes": len(image), "expected_trap": 3})
    cases=[]
    # Trap after older writes/loads, while younger stores must never reach the bus.
    for bad in [0xffffffff, 0x00000000, r(3,0,1,2,2), i(0x13,3,1,1,0x020)]:
        cases.append(("illegal",[bad],2))
    cases += [("ecall",[0x00000073],11), ("jal-halfword",[j(5,2)],3),
              ("branch-halfword",[b(0,0,0,2)],2),
              ("branch-untaken",[b(1,0,0,2),0x00100073],3),
              ("load-misaligned",[i(3,4,2,28,1)],4),
              ("half-load-misaligned",[i(3,4,1,28,1)],4),
              ("store-misaligned",[s(2,28,5,2)],6),
              ("half-store-misaligned",[s(1,28,5,1)],6),
              ("load-fault",[i(3,4,2,0,0)],5),
              ("store-fault",[s(2,0,5,0)],7),
              ("fetch-fault",[i(0x67,0,0,0,0)],1),
              ("jalr-halfword",[i(0x67,0,0,28,3)],2)]
    for number,(name,tail,cause) in enumerate(cases):
        code=[i(0x13,rd,0,0,0) for rd in range(1,32)]
        li(code,28,0x80030000)
        li(code,5,0x12345678)
        code += [s(2,28,5,0),i(3,6,2,28,0)] + tail + [s(2,28,0,0),0x00100073]
        image=b''.join(struct.pack('<I',v) for v in code)
        filename=f'trap_{number}_{name}.bin'
        (args.out/filename).write_bytes(image)
        manifest.append({'seed':number+100,'image':filename,'image_bytes':len(image),'expected_trap':cause})
    # Last halfword: a compressed breakpoint needs no following word; a 32-bit
    # instruction must fault at the next halfword with the original mepc.
    for low_half,cause in [(0x9002,3),(0x0013,1)]:
        code=[i(0x13,rd,0,0,0) for rd in range(1,32)]
        li(code,5,0x8003fffe);code += [i(0x67,0,0,5,0)]
        image=bytearray(256*1024)
        image[:len(code)*4]=b''.join(struct.pack('<I',v) for v in code)
        image[-2:]=struct.pack('<H',low_half)
        filename=f'fetch_end_{low_half:04x}.bin';(args.out/filename).write_bytes(image)
        manifest.append({'seed':180+cause,'image':filename,'image_bytes':len(image),'expected_trap':cause})
    for seed in range(4):
        image=machine_program(seed)
        filename=f'machine_{seed}.bin'
        (args.out/filename).write_bytes(image)
        manifest.append({'seed':seed+200,'image':filename,'image_bytes':len(image),'expected_trap':3,'continue_traps':True})
    for mode in [0,1]:
        image=interrupt_program(mode)
        filename=f'interrupt_{mode}.bin'
        (args.out/filename).write_bytes(image)
        manifest.append({'seed':mode+300,'image':filename,'image_bytes':len(image),
                         'expected_trap':3,'continue_traps':True,'irq_mode':True})
    for seed in range(4):
        rng=random.Random(seed)
        code=[i(0x13,rd,0,0,0) for rd in range(1,32)]
        values=[0,1,2,0xffffffff,0xfffffffe,0x80000000,0x7fffffff,0x80000001,0x10000,0xffff]
        for a in values:
            for bval in values:
                li(code,1,a);li(code,2,bval)
                for f3 in range(8):
                    code += [r(3,f3,1,2,1),i(0x13,4,0,3,17)]
        for n in range(500):
            li(code,1,rng.getrandbits(32));li(code,2,rng.getrandbits(32))
            code += [r(3,rng.randrange(8),1,2,1),r(4,rng.randrange(8),3,2,1)]
        code += [0x00100073]
        image=b''.join(struct.pack('<I',v) for v in code)
        filename=f'muldiv_{seed}.bin';(args.out/filename).write_bytes(image)
        manifest.append({'seed':seed+350,'image':filename,'image_bytes':len(image),'expected_trap':3})
    source=Path(__file__).resolve().parent
    prefix=os.environ.get('CROSS_COMPILE',cross_prefix())
    crc=zlib.crc32(b'hello ecos: rv32 pipeline and sram')
    state=0x12345678;values=[]
    for _ in range(64):
        state^=(state<<13)&0xffffffff;state^=state>>17;state^=(state<<5)&0xffffffff
        values.append(state)
    signature=crc^min(values)^max(values)
    for march,opt in [(march,opt) for march in ['rv32i','rv32imc'] for opt in ['O0','O2','Os']]:
        elf=args.out/f'c_{march}_{opt}.elf';image=args.out/f'c_{march}_{opt}.bin'
        subprocess.run([prefix+'gcc','-march='+march,'-mabi=ilp32','-'+opt,'-ffreestanding',
                        '-fno-builtin','-msmall-data-limit=0','-nostdlib','-nostartfiles',
                        '-Wl,--no-relax,-T,'+str(source/'c_program.ld'),
                        f'-DEXPECTED_CRC={crc}u',f'-DEXPECTED_SIGNATURE={signature}u',
                        str(source/'c_start.S'),str(source/'c_program.c'),'-lgcc','-o',str(elf)],check=True)
        subprocess.run([prefix+'objcopy','-O','binary',str(elf),str(image)],check=True)
        manifest.append({'seed':400+len(manifest),'image':image.name,'image_bytes':image.stat().st_size,
                         'expected_trap':3,'expected_crc':crc,'expected_signature':signature})
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    main()
