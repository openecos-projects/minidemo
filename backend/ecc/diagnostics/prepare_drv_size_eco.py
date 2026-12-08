#!/usr/bin/env python3
"""Review a routed Sizer proposal and replay only master swaps before routing.

Requires unchanged instance inventory and electrical endpoints. Missing SPEF
messages are classified only for unrouted, single-driver, unloaded DEF nets.
The resulting candidate still requires legalization and all downstream checks.
"""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def read(p):
    return gzip.open(p, 'rt').read() if p.suffix == '.gz' else p.read_text()


def normalized(name):
    return re.sub(r'\\+(?=[\[\]])', '', name)


def components(text):
    section = re.search(r'(?ms)^\s*COMPONENTS\s+(\d+)\s*;(.*?)^\s*END COMPONENTS', text)
    entries = re.findall(r'^\s*-\s+(\S+)\s+(\S+)(.*?);', section[2], re.S | re.M)
    result = {normalized(a): (b, c) for a, b, c in entries}
    if len(result) != int(section[1]):
        raise ValueError('incomplete or duplicate component inventory')
    return result


def nets(text):
    section = re.search(r'(?ms)^\s*NETS\s+(\d+)\s*;(.*?)^\s*END NETS', text)
    result = {}
    for name, body in re.findall(r'^\s*-\s+(\S+)(.*?);', section[2], re.S | re.M):
        head = body.split('+', 1)[0]
        result[normalized(name)] = (sorted(tuple(normalized(v) for v in pair)
                                          for pair in re.findall(r'\(\s*(\S+)\s+(\S+)\s*\)', head)), body)
    if len(result) != int(section[1]):
        raise ValueError('incomplete or duplicate net inventory')
    return result


def review(record_path, pre_def, pre_verilog):
    record = json.loads(record_path.read_text())
    if record.get('exit_code') != 0 or not record.get('original_inputs_unchanged'):
        raise ValueError('Sizer did not produce a completed, isolated proposal')
    for name, digest in {**record['inputs'], **record['outputs']}.items():
        if sha(Path(name)) != digest:
            raise ValueError('recorded artifact changed: '+name)
    defs = [Path(f) for f in record['inputs'] if f.endswith('_filler.def.gz')]
    candidates = [Path(f) for f in record['outputs'] if f.endswith('candidate.def')]
    if len(defs) != 1 or len(candidates) != 1:
        raise ValueError('ambiguous routed layout')
    before, after, pre = read(defs[0]), read(candidates[0]), read(pre_def)
    a, b, c = components(before), components(after), components(pre)
    an, bn = nets(before), nets(after)
    pin_directions = {}
    for name in record['inputs']:
        if not name.endswith('.lef'):
            continue
        parts = re.split(r'(?m)^\s*MACRO\s+(\S+)\s*$', Path(name).read_text())
        for master, body in zip(parts[1::2], parts[2::2]):
            body = re.split(r'(?m)^\s*END\s+'+re.escape(master)+r'\s*$', body, maxsplit=1)[0]
            pins = re.split(r'(?m)^\s*PIN\s+(\S+)\s*$', body)
            for pin, pin_body in zip(pins[1::2], pins[2::2]):
                direction = re.search(r'\bDIRECTION\s+(\S+)\s*;', pin_body)
                if direction:
                    pin_directions[(master, pin)] = direction[1]
    if {k:v[0] for k,v in an.items()} != {k:v[0] for k,v in bn.items()} or a.keys() != b.keys():
        raise ValueError('proposal changes connectivity or instance inventory')
    classified = []
    for message in record['errors']:
        m = re.fullmatch("Error: pin (.+) has no spef pin, pin's net name is (.+)", message)
        if not m:
            raise ValueError('unclassified Sizer error: '+message)
        pin, net = map(normalized, m.groups())
        endpoints, body = an[net]
        if len(endpoints) != 1 or '/'.join(endpoints[0]) != pin or re.search(r'\+\s+(ROUTED|FIXED|COVER)\b', body):
            raise ValueError('missing parasitics on a loaded or routed net: '+net)
        instance, port = endpoints[0]
        if instance not in a or pin_directions.get((a[instance][0], port)) != 'OUTPUT':
            raise ValueError('unloaded net endpoint is not a verified LEF output: '+net)
        classified.append({'net':net, 'pin':pin, 'reason':'single driver, no load, no routed wire'})
    changes = []
    for instance in sorted(a):
        old, new = a[instance][0], b[instance][0]
        if old != new:
            if c.get(instance, (None,))[0] != old:
                raise ValueError('pre-route instance differs: '+instance)
            changes.append({'instance':instance, 'before':old, 'after':new})
    if not changes:
        raise ValueError('proposal has no master swaps')
    change_map = {v['instance']:v for v in changes}
    applied = set()
    def change_def(m):
        instance = normalized(m[2])
        if instance not in change_map:
            return m[0]
        v = change_map[instance]
        if m[4] != v['before'] or instance in applied:
            raise ValueError('ambiguous DEF replacement')
        applied.add(instance)
        return m[1]+m[2]+m[3]+v['after']
    new_def = re.sub(r'(?m)^(\s*-\s+)(\S+)(\s+)(\S+)', change_def, pre)
    if applied != change_map.keys():
        raise ValueError('not all DEF swaps applied')
    verilog = read(pre_verilog)
    for v in changes:
        # Mapped Verilog uses escaped instance identifiers for these flat names.
        pattern = r'(?m)^(\s*)'+re.escape(v['before'])+r'(\s+\\?'+re.escape(v['instance'])+r'\s+\()'
        verilog, n = re.subn(pattern, lambda m:m[1]+v['after']+m[2], verilog)
        if n != 1:
            raise ValueError('ambiguous Verilog swap: '+v['instance'])
    return new_def, verilog, changes, classified


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('record', type=Path)
    p.add_argument('--pre-def', type=Path, required=True)
    p.add_argument('--pre-verilog', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    d, v, changes, classified = review(args.record, args.pre_def, args.pre_verilog)
    args.output.mkdir(parents=True, exist_ok=False)
    paths = [args.output/'candidate.def', args.output/'candidate.v']
    paths[0].write_text(d); paths[1].write_text(v)
    result = {'scope':__doc__.strip(), 'script_sha256':sha(Path(__file__)),
              'inputs':{str(f.resolve()):sha(f) for f in [args.record,args.pre_def,args.pre_verilog]},
              'changes':changes, 'classified_messages':classified,
              'outputs':{str(f.resolve()):sha(f) for f in paths},
              'status':'MASTER_SWAPS_ONLY_PROPOSAL_REQUIRES_LEGALIZATION_ROUTING_LEC_STA_DRC_LVS'}
    (args.output/'record.json').write_text(json.dumps(result,indent=2)+'\n')
    print(len(changes), 'master swaps;', len(classified), 'unloaded unrouted nets classified')


if __name__ == '__main__':
    main()
