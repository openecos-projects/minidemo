#!/usr/bin/env python3
"""Reject instructions/registers unsupported by the unmodified demo CPU."""
import collections
import hashlib
import json
from pathlib import Path
import struct
import sys

elf_path, bin_path = map(Path, sys.argv[1:])
elf = elf_path.read_bytes()
assert elf[:6] == b'\x7fELF\x01\x01', 'Expected ELF32 little endian'
assert struct.unpack_from('<H', elf, 18)[0] == 243, 'Expected RISC-V ELF'
shoff = struct.unpack_from('<I', elf, 32)[0]
shsize, count, names_index = struct.unpack_from('<HHH', elf, 46)
sections = [struct.unpack_from('<10I', elf, shoff+i*shsize) for i in range(count)]
names = sections[names_index]
strings = elf[names[4]:names[4]+names[5]]
counts = collections.Counter()
for section in sections:
    name = strings[section[0]:].split(b'\0')[0].decode()
    if name in ('.data', '.bss', '.sdata', '.sbss'):
        assert section[5] == 0, ('Writable section', name)
    if not section[2] & 4:
        continue
    assert section[5] % 4 == 0
    for pos in range(section[4], section[4]+section[5], 4):
        word = struct.unpack_from('<I', elf, pos)[0]
        opcode, func = word & 127, (word >> 12) & 7
        rd, rs1, rs2 = (word >> 7) & 31, (word >> 15) & 31, (word >> 20) & 31
        if opcode == 0x37: op, regs = 'lui', [rd]
        elif opcode == 0x13 and func == 0: op, regs = 'addi', [rd, rs1]
        elif opcode == 0x33 and func == 0 and word >> 25 == 0: op, regs = 'add', [rd, rs1, rs2]
        elif opcode == 0x03 and func in (2, 4): op, regs = ('lw' if func == 2 else 'lbu'), [rd, rs1]
        elif opcode == 0x23 and func == 0: op, regs = 'sb', [rs1, rs2]
        elif opcode == 0x67 and func == 0: op, regs = 'jalr', [rd, rs1]
        else: raise AssertionError(('Unsupported instruction', hex(section[3]+pos-section[4]), hex(word)))
        assert max(regs) < 16, ('Register exceeds RV32E', regs)
        counts[op] += 1
assert counts and len(bin_path.read_bytes()) == 0x11000
report = {'result': 'PASS', 'instructions': dict(counts), 'instruction_count': sum(counts.values()),
          'image_bytes': bin_path.stat().st_size,
          'files': {str(p.resolve()): hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in (elf_path, bin_path, Path(__file__))}}
elf_path.with_suffix('.isa.json').write_text(json.dumps(report, indent=2)+'\n')
print('CONSOLE_ISA_PASS', report['instruction_count'], 'instructions;', report['image_bytes'], 'image bytes')
