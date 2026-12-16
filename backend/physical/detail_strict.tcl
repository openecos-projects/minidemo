# Continue from the accepted global-route database. No RC extraction.
source $::env(DETAIL_CONFIG)
read_liberty $STD_LIB
read_liberty $SRAM_LIB
read_liberty $ROM_LIB
read_db $PARENT/global.odb
# Connect each logical constant load to a real, local tie cell. OpenDB
# imports literal 0/1 as special one_/zero_ nets; these are not PG wiring.
set SYS_PERIOD_NS $PERIOD
source $SDC
set_propagated_clock [all_clocks]
source $RC_TCL
set block [ord::get_db_block]
# These two masters have no mutually legal access pattern in this PDK/DRT
# combination. X4 implements the same mux function and has routable pins.
set remapped 0
set access_map {MUX2X2H7R MUX2X4H7R MUX2X3H7R MUX2X4H7R DFFRQX1H7R DFFRQX2H7R AOI33X1P4H7R AOI33X2H7R NAND4X2H7R NAND4X3H7R NOR3BX0P5H7R NOR3BX0P7H7R OAI221X1H7R OAI221X1P4H7R}
foreach inst [$block getInsts] {
 set master [[$inst getMaster] getName]
 if {[dict exists $access_map $master]} {
  if {![$inst swapMaster [[ord::get_db] findMaster [dict get $access_map $master]]]} {error "Access remap failed"}
  incr remapped
 }
}
puts "ACCESS_MUX_REMAP $remapped"
set tie_count 0
foreach {name cell} {one_ TIEHIH7R zero_ TIELOH7R} {
 set net [$block findNet $name]
 if {$net eq "NULL"} {error "Missing literal net $name"}
 foreach pin [$net getITerms] {
  if {[$pin getIoType] ne "INPUT"} {error "Unexpected literal driver"}
  set inst [odb::dbInst_create $block [[ord::get_db] findMaster $cell] ecos_tie_$tie_count]
  set leaf [odb::dbNet_create $block ecos_tie_net_$tie_count]
  $pin connect $leaf
  [$inst findITerm Z] connect $leaf
  lassign [[$pin getInst] getLocation] x y
  $inst setLocation $x $y
  $inst setPlacementStatus PLACED
  incr tie_count
 }
 if {[llength [$net getITerms]] != 0 || [llength [$net getBTerms]] != 0} {error "Literal net still has loads"}
 $net setSpecial
}
puts "LOCAL_TIE_CELLS $tie_count"
detailed_placement
check_placement -verbose
# Regenerate guides for the added tie wires and legalized placement.
set_routing_layers -signal MET2-T4M2 -clock MET3-T4M2
set_global_routing_layer_adjustment MET2-T4M2 0.3
set_dont_use [dict keys $access_map]
global_route -congestion_iterations 50
# Repair using routed RC, then reroute only changed nets; keep all rules active.
for {set pass 0} {$pass<6} {incr pass} {
 estimate_parasitics -global_routing
 report_check_types -max_fanout -max_slew -max_capacitance -violators -digits 6 > $OUT/detail_rules_$pass.rpt
 set rule_file [open $OUT/detail_rules_$pass.rpt r]
 set rule_text [read $rule_file]
 close $rule_file
 if {[string first "VIOLATED" $rule_text]<0} {break}
 puts "ROUTED_REPAIR_PASS $pass"
 global_route -start_incremental
 # CX55 complex gates/FFs may already be at their largest drive. Isolate a
 # remaining overloaded output with a real non-inverting buffer, then legalize.
 if {$pass>0} {
  set block [ord::get_db_block]
  set drivers {}
  set instance_lookup {}
  foreach physical_inst [$block getInsts] {
   # STA report names omit Verilog escape markers retained by OpenDB.
   dict set instance_lookup [string map [list "\\" ""] [$physical_inst getName]] $physical_inst
  }
  foreach line [split $rule_text "\n"] {
   if {[regexp {^(\S+)/(\S+)\s+.*\(VIOLATED\)} $line -> instance pin]} {
    if {![dict exists $instance_lookup $instance]} {error "Reported instance not found: $instance"}
    set inst [dict get $instance_lookup $instance]
    set terminal [$inst findITerm $pin]
    if {$terminal ne "NULL" && [$terminal getIoType] eq "OUTPUT"} {dict set drivers $instance/$pin $terminal}
   }
  }
  set index 0
  dict for {name terminal} $drivers {
   set net [$terminal getNet]
   if {[$net getSigType] eq "CLOCK"} {error "Clock output requires CTS repair: $name"}
   set driver [$terminal getInst]
   set buffer [odb::dbInst_create $block [[ord::get_db] findMaster BUFX8H7R] detail_cap_${pass}_${index}]
   set isolated [odb::dbNet_create $block detail_cap_net_${pass}_${index}]
   $terminal disconnect
   $terminal connect $isolated
   [$buffer findITerm A] connect $isolated
   [$buffer findITerm Y] connect $net
   set xy [$driver getOrigin]
   $buffer setLocation [lindex $xy 0] [lindex $xy 1]
   $buffer setPlacementStatus PLACED
   incr index
  }
  puts "ROUTED_OUTPUT_BUFFERS $index"
 }
 repair_design -slew_margin 20 -cap_margin 20
 repair_timing -setup -max_passes 3
 repair_timing -hold -hold_margin 0.05 -max_buffer_percent 50
 detailed_placement
 check_placement -verbose
 global_route -end_incremental -guide_file $OUT/route.guide -congestion_report_file $OUT/congestion.rpt -congestion_iterations $ROUTE_ITERATIONS -verbose
}
# Legal pin-access vias generated from the foundry MET2_MET1 rule:
# cut 0.09 square; MET1 enclosures 0.04/0, MET2 enclosures 0.005/0.04.
# Existing fixed vias have >=0.10 MET1 height and cannot fit 0.09-high pins.
set tech [ord::get_db_tech]
set via [odb::dbTechVia_create $tech ECOS_VIA1_PIN]
$via setDefault
odb::dbBox_create $via [$tech findLayer MET1] -85 -45 85 45
odb::dbBox_create $via [$tech findLayer VIA1] -45 -45 45 45
odb::dbBox_create $via [$tech findLayer MET2] -50 -85 50 85
set via [odb::dbTechVia_create $tech ECOS_VIA1_PIN_V]
odb::dbBox_create $via [$tech findLayer MET1] -45 -85 45 85
odb::dbBox_create $via [$tech findLayer VIA1] -45 -45 45 45
odb::dbBox_create $via [$tech findLayer MET2] -50 -85 50 85
# Also allow horizontal top-metal enclosures for pin escape.
foreach {name bottom} {ECOS_VIA1_PIN_HH {-85 -45 85 45} ECOS_VIA1_PIN_VH {-45 -85 45 85}} {
 set via [odb::dbTechVia_create $tech $name]
 odb::dbBox_create $via [$tech findLayer MET1] {*}$bottom
 odb::dbBox_create $via [$tech findLayer VIA1] -45 -45 45 45
 odb::dbBox_create $via [$tech findLayer MET2] -85 -50 85 50
}
set SYS_PERIOD_NS $PERIOD
source $SDC
set_propagated_clock [all_clocks]
write_db $OUT/pre_detail.odb
write_verilog $OUT/pre_detail.v
estimate_parasitics -global_routing -spef_file $OUT/route_estimate.spef
detailed_route -bottom_routing_layer MET1 -top_routing_layer T4M2 -via_in_pin_bottom_layer MET1 -via_in_pin_top_layer MET1 -output_drc $OUT/drc.rpt -output_maze $OUT/maze.log -drc_report_iter_step 1 -droute_end_iter $ITERATIONS -verbose 1
write_db $OUT/routed.odb
write_def $OUT/routed.def
write_verilog $OUT/routed.v
puts "DETAIL_COMPLETE"
exit
