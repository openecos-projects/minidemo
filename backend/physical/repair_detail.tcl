# Repair geometry found by the independent whole-design check after reload.
source $::env(DETAIL_CONFIG)
read_liberty $STD_LIB
read_liberty $SRAM_LIB
read_liberty $ROM_LIB
read_db $PARENT/routed.odb
if {$DRC_REPORT ne ""} {
 set input [open $DRC_REPORT r]
 set report [read $input]
 close $input
 set lookup {}
 foreach net [[ord::get_db_block] getNets] {
  dict set lookup [string map [list "\\" ""] [$net getName]] $net
 }
 set repair_nets {}
 foreach {full name} [regexp -all -inline {net:(\S+)} $report] {
  set key [string map [list "\\" ""] $name]
  if {![dict exists $lookup $key]} {error "DRC net not found: $name"}
  dict set repair_nets $key [dict get $lookup $key]
 }
 dict for {name net} $repair_nets {
  if {[$net isSpecial]} {error "Cannot rip up a special net"}
  set wire [$net getWire]
  if {$wire eq "NULL"} {error "DRC net has no wire: $name"}
  odb::dbWire_destroy $wire
  puts "DRC_RIPUP $name"
 }
 puts "DRC_RIPUP_COUNT [dict size $repair_nets]"
}
set SYS_PERIOD_NS $PERIOD
source $SDC
set_propagated_clock [all_clocks]
if {[info exists ACCESS_PLAN]} {
 source $ACCESS_SCRIPT
 set access_state [avoid_marked_access $ACCESS_PLAN]
}
detailed_route -bottom_routing_layer MET1 -top_routing_layer T4M2 -via_in_pin_bottom_layer MET1 -via_in_pin_top_layer MET1 \
 -clean_patches -output_drc $OUT/drc.rpt -output_maze $OUT/maze.log \
 -drc_report_iter_step 1 -droute_end_iter $ITERATIONS -verbose 1
if {[info exists ACCESS_PLAN]} {restore_access $access_state}
write_db $OUT/routed.odb
write_def $OUT/routed.def
write_verilog $OUT/routed.v
puts DETAIL_COMPLETE
exit
