#!/usr/bin/env python3
"""Audit CDG ring instances and same-layer PG abutment using LEF/DEF.

This checks the abstract physical interface. It does not establish GDS LVS,
ESD robustness, current capacity, or the correctness of a bonding-pad overlay.
"""
import argparse
from collections import Counter, defaultdict
from decimal import Decimal as D
import gzip
import hashlib
import json
from pathlib import Path
import re

NETS = ("VDD", "VSS", "VDDD", "VSSD", "POC")


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def lef_cells(path):
    cells, cell, pin, layer = {}, None, None, None
    for line in path.read_text().splitlines():
        words = line.strip().split()
        if not words:
            continue
        if words[0] == "MACRO":
            cell = words[1]; cells[cell] = {"pins": defaultdict(list)}
        elif cell and words[0] == "SIZE":
            cells[cell]["size"] = D(words[1]), D(words[3])
        elif cell and words[0] == "PIN":
            pin = words[1]; layer = None
        elif cell and pin and words[0] == "LAYER":
            layer = words[1]
        elif cell and pin and words[0] == "RECT":
            cells[cell]["pins"][pin].append((layer, tuple(map(D, words[1:5]))))
        elif words[0] == "END" and len(words) == 2:
            if words[1] == pin:
                pin = None
            elif words[1] == cell:
                cell = None
    return cells


def transform(rect, size, placement):
    w, h = size; x, y, orientation = placement
    funcs = {"N": lambda a,b:(a,b), "S": lambda a,b:(w-a,h-b),
             "W": lambda a,b:(h-b,a), "E": lambda a,b:(b,w-a)}
    f = funcs[orientation]
    corners = [f(a,b) for a in (rect[0],rect[2]) for b in (rect[1],rect[3])]
    return (x + min(a for a,b in corners), y + min(b for a,b in corners),
            x + max(a for a,b in corners), y + max(b for a,b in corners))


def touch(a, b):
    dx, dy = min(a[2],b[2])-max(a[0],b[0]), min(a[3],b[3])-max(a[1],b[1])
    return dx >= 0 and dy >= 0 and dx + dy > 0


def audit(project, def_file):
    inputs = json.loads((project / "inputs.json").read_text())
    lef = next(Path(p) for p in inputs["view_sha256"] if p.endswith("IC055L_GPIO3P3V_CDG_6M.lef"))
    if sha(lef) != inputs["view_sha256"][str(lef)]:
        raise ValueError("IO LEF changed")
    cells = lef_cells(lef)
    text = gzip.open(def_file,"rt").read() if def_file.suffix == ".gz" else def_file.read_text()
    units = D(re.search(r"UNITS DISTANCE MICRONS (\d+)",text)[1])
    section = re.search(r"COMPONENTS \d+\s*;(.*?)END COMPONENTS",text,re.S)[1]
    ring, counts, side_power = [], Counter(), defaultdict(Counter)
    bonding = []
    for name, master, body in re.findall(r"^\s*-\s+(\S+)\s+(\S+)(.*?);",section,re.S|re.M):
        if master.startswith("PAD_"):
            bonding.append(name)
        if master not in cells:
            continue
        pos = re.search(r"\+ FIXED\s+\(\s*(\d+)\s+(\d+)\s*\)\s+(\S+)",body)
        if pos is None:
            raise ValueError(f"IO is not fixed: {name}")
        placement = (D(pos[1])/units,D(pos[2])/units,pos[3])
        data = cells[master]; w,h = data["size"]
        bbox = transform((D(0),D(0),w,h),data["size"],placement)
        pins = {net:[(layer,transform(rect,data["size"],placement)) for layer,rect in data["pins"].get(net,[])] for net in NETS}
        ring.append({"name":name,"master":master,"bbox":bbox,"pins":pins})
        counts[master] += 1
        if master in ["PVDD1","PVSS1","PVDD2","PVSS2"]:
            side_power[{"N":"bottom","W":"right","S":"top","E":"left"}[pos[3]]][master] += 1
    components, disconnected = {}, {}
    for net in NETS:
        nodes = [i for i,c in enumerate(ring) if c["pins"][net]]
        parent = {i:i for i in nodes}
        neighbors = {i:set() for i in nodes}
        def root(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]; i = parent[i]
            return i
        for offset, i in enumerate(nodes):
            for j in nodes[offset+1:]:
                if not touch(ring[i]["bbox"],ring[j]["bbox"]):
                    continue
                if any(la == lb and touch(ra,rb) for la,ra in ring[i]["pins"][net] for lb,rb in ring[j]["pins"][net]):
                    parent[root(i)] = root(j)
                    neighbors[i].add(j); neighbors[j].add(i)
        groups = defaultdict(list)
        for i in nodes:
            groups[root(i)].append(ring[i]["name"])
        exposed = [ring[i]["name"] for i in nodes if len(neighbors[i]) < 2]
        components[net] = {"instances":len(nodes),"connected_components":len(groups),"exposed_ring_ends":exposed}
        if len(groups) != 1:
            disconnected[net] = list(groups.values())
    special = re.search(r"SPECIALNETS \d+\s*;(.*?)END SPECIALNETS",text,re.S)[1]
    bindings = {}
    for net, body in re.findall(r"^\s*-\s+(\S+)(.*?);",special,re.S|re.M):
        bindings[net] = re.findall(r"\(\s*(\S+)\s+(\S+)\s*\)",body.split("+")[0])
    errors = []
    if counts['PDBSDU'] != inputs['io_count_expected']: errors.append("signal IO count")
    if counts['PCORNER'] != 4: errors.append("corner count")
    if counts['PVDDPOC'] != 1: errors.append("POC driver count")
    for side in ['bottom','right','top','left']:
        if any(side_power[side][m] < 2 for m in ['PVDD1','PVSS1','PVDD2','PVSS2']):
            errors.append(f"power pairs {side}")
    for net in NETS:
        if ('*',net) not in bindings.get(net,[]): errors.append(f"missing global binding {net}")
        if any(pin == net for other,pairs in bindings.items() if other != net for inst,pin in pairs):
            errors.append(f"crossed global binding {net}")
    if disconnected: errors.append("abstract ring abutment discontinuity")
    if any(c['exposed_ring_ends'] for c in components.values()): errors.append("ring has an open end")
    return {"schema":1,"scope":"CDG LEF/DEF instance counts, global PG bindings, same-layer pin abutment",
            "def_sha256":sha(def_file),"io_lef_sha256":sha(lef),"script_sha256":sha(Path(__file__)),
            "io_masters":dict(counts),"power_by_side":{k:dict(v) for k,v in side_power.items()},
            "ring_connectivity":components,"disconnected_components":disconnected,"binding_errors":errors,
            "bonding_pad_count":len(bonding),"abstract_checks":"PASS" if not errors else "FAIL",
            "signoff":"NOT_ESTABLISHED", "open_items":["bonding PADs must be present before routing", "GDS connectivity, ESD and reliability require separate checks"]}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('project',type=Path);p.add_argument('def_file',type=Path);p.add_argument('--output',type=Path,required=True)
    args=p.parse_args(); result=audit(args.project,args.def_file)
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:result[k] for k in ['abstract_checks','ring_connectivity','binding_errors','bonding_pad_count']}))


if __name__ == '__main__':
    main()
