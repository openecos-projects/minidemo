#!/usr/bin/env python3
"""Make explicitly selected scalar NAME_MAP entries unambiguous to OpenSTA.

This is an isolated reader compatibility diagnostic, not a change to ECC RC
extraction. Only brackets of escaped scalar Verilog wires may be changed.
All SPEF topology and numeric parasitics remain byte-for-byte identical.
"""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def escape_scalars(spef, netlist, names, output):
    if output.exists() or output.resolve() in {spef.resolve(), netlist.resolve()}:
        raise ValueError('output must be a new isolated file')
    if not names or len(names) != len(set(names)):
        raise ValueError('select distinct scalar names explicitly')
    verilog = (gzip.open(netlist, 'rt').read() if netlist.suffix == '.gz'
               else netlist.read_text())
    for name in names:
        if not re.search(r'\[\d+\]', name) or any(c.isspace() for c in name):
            raise ValueError('expected a literal bracketed scalar name: '+name)
        if not re.search(r'^\s*wire\s+\\'+re.escape(name)+r'\s*;', verilog, re.M):
            raise ValueError('not an explicitly declared escaped scalar wire: '+name)
    original = spef.read_bytes()
    text = original.decode('utf-8')
    if not re.search(r'^\*BUS_DELIMITER\s+\[\]\s*$', text, re.M):
        raise ValueError('expected square-bracket SPEF bus delimiters')
    parts = re.split(r'(?m)^(\*NAME_MAP\s*\n)', text, maxsplit=1)
    if len(parts) != 3:
        raise ValueError('missing NAME_MAP')
    end = re.search(r'(?m)^\*(?:PORTS|D_NET)\b', parts[2])
    if end is None:
        raise ValueError('missing end of NAME_MAP')
    mapping, remainder = parts[2][:end.start()], parts[2][end.start():]
    changes = []

    def replace(match):
        value = match[3]
        name = re.sub(r'\\(.)', r'\1', value)
        if name not in names:
            return match[0]
        escaped = re.sub(r'(?<!\\)([\[\]])', r'\\\1', value)
        if escaped == value:
            raise ValueError('selected name is already escaped: '+name)
        changes.append({'id': match[1], 'net': name, 'before': value, 'after': escaped})
        return match[1]+match[2]+escaped

    modified_map = re.sub(r'(?m)^(\*\d+)([ \t]+)(\S+)$', replace, mapping)
    if sorted(v['net'] for v in changes) != sorted(names):
        raise ValueError('selected names do not occur exactly once in NAME_MAP')
    restored_map = modified_map
    for change in changes:
        restored_map = re.sub(r'(?m)^'+re.escape(change['id'])+r'([ \t]+)'+re.escape(change['after'])+r'$',
                              lambda m: change['id']+m[1]+change['before'], restored_map)
    if restored_map != mapping:
        raise ValueError('unexpected change outside selected name entries')
    modified = (parts[0]+parts[1]+modified_map+remainder).encode('utf-8')
    output.write_bytes(modified)
    return {'scope': __doc__.strip(), 'script_sha256': sha(Path(__file__)),
            'original_spef': {'path': str(spef), 'sha256': sha(spef)},
            'netlist': {'path': str(netlist), 'sha256': sha(netlist)},
            'derived_spef': {'path': str(output), 'sha256': sha(output)},
            'changes': changes, 'unchanged_numeric_parasitics_and_topology': True}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('spef', type=Path)
    p.add_argument('--netlist', type=Path, required=True)
    p.add_argument('--scalar', action='append', required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    record = escape_scalars(args.spef.resolve(), args.netlist.resolve(), args.scalar, args.output.resolve())
    args.output.with_suffix(args.output.suffix+'.audit.json').write_text(json.dumps(record, indent=2)+'\n')


if __name__ == '__main__':
    main()
