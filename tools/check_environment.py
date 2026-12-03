#!/usr/bin/env python3
"""Check the tools and optional PDK inputs needed by this checkout."""
import argparse
from pathlib import Path
import shutil
from project_env import cross_prefix, formal_bin, io_lib, std_lib, tool


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--backend', action='store_true')
    parser.add_argument('--formal', action='store_true')
    args = parser.parse_args()
    checks = {name: tool(name) for name in ('python3', 'make', 'g++', 'verilator', 'iverilog', 'vvp')}
    checks.update({name: cross_prefix() + name for name in ('gcc', 'objcopy', 'objdump')})
    if args.backend:
        checks.update(yosys=tool('yosys'), sta=tool('sta', 'OPENSTA'))
    if args.formal:
        checks.update({'formal_' + name: str(formal_bin() / name)
                       for name in ('yosys', 'sby', 'boolector', 'btormc', 'btorsim', 'z3')})
    failures = []
    for label, executable in checks.items():
        ok = shutil.which(executable) is not None
        print(('OK   ' if ok else 'MISS ') + label + ': ' + executable)
        if not ok:
            failures.append(label)
    if args.backend:
        for label, path in (('CX55_STD_LIB', std_lib()), ('CX55_IO_LIB', io_lib())):
            ok = Path(path).is_file()
            print(('OK   ' if ok else 'MISS ') + label + ': ' + str(path))
            if not ok:
                failures.append(label)
    if failures:
        parser.exit(1, 'Configure the missing inputs using docs/SETUP.md: ' + ', '.join(failures) + '\n')


if __name__ == '__main__':
    main()
