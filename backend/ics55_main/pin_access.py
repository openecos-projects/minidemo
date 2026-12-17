#!/usr/bin/env python3
"""Relocate one pin-access via in a new run, with geometry and identity guards."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
from run_layout import backend_inputs, output_dir
from common import ROOT, dump, manifest, run, sha, tool, verify


def inherited_inputs(stage):
    """Flatten ancestor manifests so later audits also bind their leaf inputs."""
    paths = set()
    def visit(path):
        path = Path(path).resolve()
        if path in paths:
            return
        paths.add(path)
        if path.name == 'inputs.json':
            record = json.loads(path.read_text())
            verify(record)
            for name in record['inputs']:
                visit(name)
    visit(stage / 'inputs.json')
    return paths


GUARD = r'''
set tech [ord::get_db_tech]
set block [ord::get_db_block]
set net [$block findNet $NET]
if {$net eq "NULL" || [$net isSpecial]} {error "Expected a regular signal net"}
set inst [$block findInst $INST]
if {$inst eq "NULL" || [$inst getOrient] ne "R0"} {error "Only explicitly selected R0 pins are supported"}
set pin [$inst findITerm $PIN]
if {$pin eq "NULL" || [$pin getNet] ne $net} {error "Selected pin is not on the reported net"}
set via [$tech findVia $VIA]
if {$via eq "NULL"} {error "Unknown technology via"}
set bottom {}
foreach box [$via getBoxes] {
 if {[[$box getTechLayer] getName] eq "MET1"} {
  lappend bottom [list [$box xMin] [$box yMin] [$box xMax] [$box yMax]]
 }
}
if {[llength $bottom]!=1} {error "Require exactly one MET1 via rectangle"}
lassign [lindex $bottom 0] bx0 by0 bx1 by1
set grid [$tech getManufacturingGrid]
set limit [expr {min($bx1-$bx0,$by1-$by0)/8}]
lassign [$inst getLocation] ix iy
set containers {}
foreach mpin [[$pin getMTerm] getMPins] {
 foreach box [$mpin getGeometry] {
  if {[[$box getTechLayer] getName] ne "MET1"} {continue}
  lappend containers [list [expr {$ix+[$box xMin]}] [expr {$iy+[$box yMin]}] [expr {$ix+[$box xMax]}] [expr {$iy+[$box yMax]}]]
 }
}
proc validate_access {x y dx dy} {
 global grid limit bx0 by0 bx1 by1 containers
 if {$grid<=0 || $x%$grid || $y%$grid || $dx%$grid || $dy%$grid} {error "Off manufacturing grid"}
 if {(($dx==0)==($dy==0)) || abs($dx)+abs($dy)>$limit} {error "Require a small single-axis displacement"}
 foreach rect $containers {
  lassign $rect x0 y0 x1 y1
  if {$x+min(0,$dx)+$bx0 >= $x0 && $y+min(0,$dy)+$by0 >= $y0 &&
      $x+max(0,$dx)+$bx1 <= $x1 && $y+max(0,$dy)+$by1 <= $y1} {return $rect}
 }
 error "Both original and relocated MET1 via shapes must fit the same pin rectangle"
}
puts "PIN_CONTAINER [validate_access $X $Y $DX $DY]"
# Exercise the actual placed-pin guard before modifying any design object.
foreach {label command} [list oversized [list validate_access $X $Y [expr {($limit+1)*$grid}] 0] \
 outside_pin [list validate_access [expr {$X+100000*$grid}] $Y $DX $DY] \
 two_axes [list validate_access $X $Y $grid $grid]] {
 if {![catch $command]} {error "Guard failed to reject $label"}
 puts "NEGATIVE_DETECTED $label"
}
# Preserve all technology-via geometries when reconstructing the DEF database.
set f [open $OUT/vias.tcl w]
puts $f {set tech [ord::get_db_tech]}
foreach via [$tech getVias] {
 set boxes {}
 foreach box [$via getBoxes] {
  lappend boxes [list [[$box getTechLayer] getName] [$box xMin] [$box yMin] [$box xMax] [$box yMax]]
 }
 puts $f [list set via_name [$via getName]]
 puts $f [list set via_boxes [lsort $boxes]]
 puts $f {
  set via [$tech findVia $via_name]
  if {$via eq "NULL"} {
   set via [odb::dbTechVia_create $tech $via_name]
   foreach spec $via_boxes {lassign $spec layer x0 y0 x1 y1; odb::dbBox_create $via [$tech findLayer $layer] $x0 $y0 $x1 $y1}
  } else {
   set existing {}
   foreach box [$via getBoxes] {lappend existing [list [[$box getTechLayer] getName] [$box xMin] [$box yMin] [$box xMax] [$box yMax]]}
   if {[lsort $existing] ne $via_boxes} {error "Technology via mismatch: $via_name"}
  }
 }
}
close $f
'''


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ['parent', 'run', 'net', 'instance', 'pin', 'via']:
        p.add_argument('--' + name, required=True)
    for name in ['x', 'y', 'dx', 'dy']:
        p.add_argument('--' + name, type=int, required=True, help='Database units')
    a = p.parse_args()
    assert all(re.fullmatch(r'[A-Za-z0-9_-]+', getattr(a, k)) for k in ['net','instance','pin','via'])
    assert a.parent != a.run
    parent = backend_inputs(a.parent)
    base = output_dir(a.run)
    stage = parent/'physical'
    prior = json.loads((stage/'results.json').read_text())
    assert prior['completed']
    inherited = inherited_inputs(stage)
    for name, digest in prior['artifacts'].items():
        assert sha(stage/name) == digest, name
    report = parent/'post_route/drc.rpt'
    markers = report.read_text()
    assert markers.count('violation type:') == 1 and 'violation type: Metal Spacing' in markers
    assert re.findall(r'net:(\S+)', markers) == [a.net] and 'on Layer MET1' in markers
    original = (stage/'routed.def').read_text()
    net = re.search(r'^\s*- '+re.escape(a.net)+r'\s.*?;', original, re.M|re.S)
    assert net, 'Missing DEF net'
    before = f'NEW MET1 ( {a.x} {a.y} ) {a.via}'
    after = f'NEW MET1 ( {a.x+a.dx} {a.y+a.dy} ) {a.via}'
    assert net[0].count(before) == 1 and original.count(before) == 1
    modified = original[:net.start()] + net[0].replace(before, after) + original[net.end():]
    base.mkdir(parents=True); out = base/'physical'; out.mkdir()
    for name in ['synthesis','chip','sta','verification']:
        (base/name).symlink_to(parent/name, target_is_directory=True)
    copied = [stage/'input.v', stage/'pre_detail.odb', *sorted(stage.glob('route_estimate*.spef'))]
    for path in copied:
        shutil.copy2(path, out/path.name)
    files = [*inherited, *copied, stage/'routed.odb', stage/'routed.def', stage/'config.tcl',
             stage/'results.json', report, Path(__file__), ROOT/'backend/ics55_main/common.py', Path(tool('openroad'))]
    inputs = manifest(out, files)
    config = out/'config.tcl'
    config.write_text(f'source {{{stage}/config.tcl}}\nset OUT {{{out}}}\n' + ''.join(
        f'set {key} {{{value}}}\n' for key,value in dict(NET=a.net,INST=a.instance,PIN=a.pin,VIA=a.via,X=a.x,Y=a.y,DX=a.dx,DY=a.dy).items()))
    prefix = f'source {{{config}}}\nread_liberty $STD_LIB\nread_liberty $SRAM_LIB\n'
    guard = out/'guard.tcl'
    guard.write_text(prefix+f'read_db {{{stage}/routed.odb}}\n'+GUARD+'\nexit\n')
    text = run([tool('openroad'),'-exit',guard],out/'guard.log')
    assert text.count('NEGATIVE_DETECTED') == 3
    (out/'relocated.def').write_text(modified)
    flow = out/'executed_flow.tcl'
    flow.write_text(prefix+'''read_lef $TECH_LEF
read_lef $STD_LEF
read_lef $SRAM_LEF
source $OUT/vias.tcl
read_def $OUT/relocated.def
if {![design_is_routed -verbose]} {error "Relocation disconnected the design"}
write_db $OUT/routed.odb
write_def $OUT/routed.def
write_verilog $OUT/routed.v
drt::check_drc -output_file $OUT/drc.rpt
puts DETAIL_COMPLETE
exit
''')
    text = run([tool('openroad'),'-threads','8','-exit',flow],out/'flow.log')
    assert 'DETAIL_COMPLETE' in text
    assert (out/'routed.def').read_text() == modified, 'DEF roundtrip changed more than the selected via'
    verify(inputs)
    count = (out/'drc.rpt').read_text().count('violation type:')
    dump(out/'results.json', {'status':'ROUTED_REQUIRES_INDEPENDENT_CHECK','completed':True,
        'router_drc_count':count,'parent_run':a.parent,'relocation':vars(a),'guard_negatives':3,
        'pdk_inputs_sha256':sha(out/'inputs.json'),
        'artifacts':{p.name:sha(p) for p in out.iterdir() if p.is_file() and p.name not in ['results.json','inputs.json']},
        'scope':'One pin-access via relocation; exact DEF identity elsewhere. Unchanged cells/connectivity. Retained typical estimated RC; requires independent DRC, timing and equivalence.'})
    print('PIN_ACCESS_ROUTED', count, flush=True)


if __name__ == '__main__':
    main()
