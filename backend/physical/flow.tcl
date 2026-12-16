# Internal rv32_soc implementation trial. Inputs are supplied by run.py.
source $::env(PHYSICAL_CONFIG)
set_thread_count 8
if {!$RESUME} {
 read_lef $TECH_LEF
 read_lef $STD_LEF
 read_lef $SRAM_LEF
 read_lef $ROM_LEF
}
read_liberty $STD_LIB
read_liberty $SRAM_LIB
read_liberty $ROM_LIB
if {$RESUME} {
 read_db $PLACED_DB
} else {
 read_verilog $NETLIST
 link_design rv32_soc
}
set block [ord::get_db_block]
set memories {}
set roms {}
foreach inst [$block getInsts] {
 if {[[$inst getMaster] getName] eq "ics55_ecos_rom_1024x32_m8_b1_vt1_ports"} {lappend roms $inst}
 if {[[$inst getMaster] getName] eq "ics55_ecos_sram_512x32_m4_vt2_ports"} {lappend memories [$inst getName]}
}
if {[llength $memories]!=32} {error "Expected 32 SRAM macros"}
if {[llength $roms]!=1} {error "Expected one generated Boot ROM macro"}
if {[llength [get_lib_cells */ics55_ecos_rom_1024x32_m8_b1_vt1_ports]]!=1} {error "Missing ROM timing model"}
set rom [lindex $roms 0]
puts "MEMORY_MACROS SRAM=[llength $memories] ROM=[llength $roms]"
set SYS_PERIOD_NS $PERIOD
source $SDC
unset_propagated_clock [all_clocks]
source $RC_TCL
if {!$RESUME} {
initialize_floorplan -die_area {0 0 1200 1200} -core_area {20 20 1180 1180} -site core7
make_tracks
$rom setOrient R0
$rom setLocation 40000 1100000
$rom setPlacementStatus LOCKED
set k 0
foreach name [lsort -dictionary $memories] {
 set inst [$block findInst $name]
 set x [expr {40+285*($k%4)}]
 set y [expr {50+135*($k/4)}]
 $inst setOrient R0
 $inst setLocation [expr {int($x*1000)}] [expr {int($y*1000)}]
 $inst setPlacementStatus LOCKED
 incr k
}
# Keep standard cells clear of memory pin access and macro power edges.
cut_rows -halo_width_x 5 -halo_width_y 5
set_routing_layers -signal MET2-T4M2 -clock MET3-T4M2
set_global_routing_layer_adjustment MET2-T4M2 0.3
place_pins -hor_layers MET3 -ver_layers MET4
set_wire_rc -signal -layer MET3
set_wire_rc -clock -layer MET4
write_db $OUT/floorplan.odb
write_def $OUT/floorplan.def
# Split logical constants into physical tie cells before placement.
repair_tie_fanout -separation 5 TIELOX1H7R/Y
repair_tie_fanout -separation 5 TIEHIX1H7R/Y
buffer_ports
global_placement -density $DENSITY -timing_driven -routability_driven -pad_left 2 -pad_right 2
estimate_parasitics -placement
repair_design -slew_margin 5 -cap_margin 5
detailed_placement
check_placement -verbose
}
set_routing_layers -signal MET2-T4M2 -clock MET3-T4M2
set_global_routing_layer_adjustment MET2-T4M2 0.3
set_wire_rc -signal -layer MET3
set_wire_rc -clock -layer MET4
estimate_parasitics -placement
write_db $OUT/placed.odb
write_def $OUT/placed.def
puts "PLACED_TIMING"
report_checks -path_delay min_max -group_count 5 -digits 4
report_worst_slack -max -digits 4
report_worst_slack -min -digits 4
clock_tree_synthesis -root_buf BUFX8H7R -buf_list {BUFX4H7R BUFX8H7R BUFX12H7R} -sink_clustering_enable -sink_clustering_size 15 -obstruction_aware
set_propagated_clock [all_clocks]
estimate_parasitics -placement
repair_design -slew_margin 5 -cap_margin 5
repair_timing -setup -max_passes 3
repair_timing -hold -hold_margin 0.05 -max_buffer_percent 50
detailed_placement
check_placement -verbose
estimate_parasitics -placement
write_db $OUT/cts.odb
write_def $OUT/cts.def
puts "CTS_TIMING"
report_checks -path_delay min_max -group_count 5 -digits 4
report_worst_slack -max -digits 4
report_worst_slack -min -digits 4
report_clock_skew
# Reserve one fanout slot per leaf for the CTS dummy load (SDC limit is 16).
report_check_types -max_fanout -max_slew -max_capacitance -violators -digits 4 > $OUT/cts_rules.rpt
set rules_file [open $OUT/cts_rules.rpt r]
set rules [read $rules_file]
close $rules_file
puts $rules
if {[string first "VIOLATED" $rules]>=0} {error "CTS electrical rules are not closed"}
global_route -guide_file $OUT/route.guide -congestion_report_file $OUT/congestion.rpt -congestion_iterations $ROUTE_ITERATIONS -verbose
# Repair using routed RC, then reroute only changed nets; keep all rules active.
for {set pass 0} {$pass<5} {incr pass} {
 estimate_parasitics -global_routing
 report_check_types -max_fanout -max_slew -max_capacitance -violators -digits 6 > $OUT/routed_rules_$pass.rpt
 set rule_file [open $OUT/routed_rules_$pass.rpt r]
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
   set buffer [odb::dbInst_create $block [[ord::get_db] findMaster BUFX8H7R] routed_cap_${pass}_${index}]
   set isolated [odb::dbNet_create $block routed_cap_net_${pass}_${index}]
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
 repair_design -slew_margin 10 -cap_margin 10
 repair_timing -setup -max_passes 3
 repair_timing -hold -hold_margin 0.05 -max_buffer_percent 50
 detailed_placement
 check_placement -verbose
 global_route -end_incremental -guide_file $OUT/route.guide -congestion_report_file $OUT/congestion.rpt -congestion_iterations $ROUTE_ITERATIONS -verbose
}
# Rebuild related-clock timing after resizer edits to the SCK output tree.
set SYS_PERIOD_NS $PERIOD
source $SDC
set_propagated_clock [all_clocks]
estimate_parasitics -global_routing -spef_file $OUT/global.spef
puts "GLOBAL_TIMING"
report_checks -path_delay min_max -group_count 10 -digits 4
report_worst_slack -max -digits 4
report_worst_slack -min -digits 4
report_check_types -max_delay -min_delay -recovery -removal -max_fanout -max_slew -max_capacitance -min_pulse_width -min_period -violators -digits 4
report_clock_skew
write_db $OUT/global.odb
write_def $OUT/global.def
write_verilog $OUT/global.v
write_sdc $OUT/global.sdc
puts "PHYSICAL_GLOBAL_COMPLETE"
if {$DETAIL} {
 detailed_route -bottom_routing_layer MET1 -top_routing_layer T4M2 -output_drc $OUT/route_drc.rpt -output_maze $OUT/maze.log -droute_end_iter 20 -verbose 1
 write_db $OUT/routed.odb
 write_def $OUT/routed.def
 write_verilog $OUT/routed.v
 puts "PHYSICAL_DETAIL_COMPLETE"
}
exit
