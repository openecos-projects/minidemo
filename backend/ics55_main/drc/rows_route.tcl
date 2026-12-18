# Route the exact logic placement, adding physical-only fillers and taps.
set run_dir [file normalize $::env(DRC_OUT)]
set seed [file normalize $::env(DRC_DB)]
source $::env(DRC_CONFIG)
read_liberty $STD_LIB
read_liberty $SRAM_LIB
read_liberty $ROM_LIB
read_db $seed
if {[info exists ::env(DRC_PLAN)]} {
 set plan $::env(DRC_PLAN)
 source $::env(DRC_SCRIPTS)/load_rows.tcl
}
set block [ord::get_db_block]
set tech [ord::get_db_tech]
foreach name {VIA1 VIA2 VIA3 VIA4} {
 set l [$tech findLayer $name]
 if {[$l getSpacing] ni {110 130}} {error "unexpected $name spacing"}
 $l setSpacing 130
 foreach r [$l getV54SpacingRules] {
  if {[$r isUnconditional]} {$r setSpacing 130}
  puts "CUTSPACING $name [$l getSpacing] [$r getSpacing]"
 }
}
if {[info exists ::env(DRC_RIPUP)]} {
 set f [open $::env(DRC_RIPUP) r]
 set wires {}
 foreach net [$block getNets] {
  set key [string map [list "\\" ""] [$net getName]]
  if {[dict exists $wires $key]} {error "Ambiguous net $key"}
  dict set wires $key $net
 }
 set n 0
 while {[gets $f line]>=0} {
  set key [string map [list "\\" ""] $line]
  set net [dict get $wires $key]
  if {[$net isSpecial] || [$net getWire] eq "NULL"} {error "Bad ripup $line"}
  odb::dbWire_destroy [$net getWire]
  incr n
 }
 close $f
 puts "RIPUP_COUNT $n"
}
set SYS_PERIOD_NS $PERIOD
source $SDC
set_propagated_clock [all_clocks]
set_routing_layers -signal MET2-T4M2 -clock MET3-T4M2
write_db $run_dir/strict.odb
if {[info exists ::env(DRC_ACCESS)]} {
 if {![info exists ::env(DRC_RIPUP)]} {error "Missing access repair net list"}
 source $::env(DRC_SCRIPTS)/access.tcl
 set access_state [avoid_marked_access $::env(DRC_ACCESS)]
}
detailed_route -bottom_routing_layer MET1 -top_routing_layer T4M2 \
 -via_in_pin_bottom_layer MET1 -via_in_pin_top_layer MET1 \
 -output_drc $run_dir/drc.rpt -output_maze $run_dir/maze.log \
 -drc_report_iter_step 1 -droute_end_iter 12 -verbose 1
if {[info exists ::env(DRC_ACCESS)]} {restore_access $access_state}
write_db $run_dir/routed.odb
write_def $run_dir/routed.def
write_verilog $run_dir/routed.v
puts "ROUTED [design_is_routed -verbose]"
exit
