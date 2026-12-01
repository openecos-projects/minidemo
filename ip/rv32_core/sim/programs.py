#!/usr/bin/env python3
"""Generate deterministic legal RV32I instruction streams for Spike differential tests."""
import argparse
import json
from pathlib import Path
import random
import struct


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
        manifest.append({"seed": seed, "image": name, "image_bytes": len(image)})
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    main()
