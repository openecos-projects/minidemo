# 9TSVT internal SoC signal implementation; deliberately no parasitic extraction.
source $::env(PHYSICAL_CONFIG)
set_thread_count $THREADS
source $ELECTRICAL_REPAIR_TCL
define_corners {*}$CORNERS
foreach corner $CORNERS {
 read_liberty -corner $corner [set STD_LIB_$corner]
 read_liberty -corner $corner [set SRAM_LIB_$corner]
 read_liberty -corner $corner [set ROM_LIB_$corner]
}
if {[info exists RESUME_CTS]} {
 read_db $RESUME_CTS
 source $RC_TCL
 set_routing_layers -signal MET2-T4M2 -clock MET3-T4M2
 set_global_routing_layer_adjustment MET2-T4M2 0.3
 set_wire_rc -signal -layer MET3
 set_wire_rc -clock -layer MET4
} else {
read_lef $TECH_LEF
read_lef $STD_LEF
read_lef $SRAM_LEF
read_lef $ROM_LEF
read_verilog $NETLIST
link_design rv32_soc
set SYS_PERIOD_NS $PERIOD
source $SDC
unset_propagated_clock [all_clocks]
source $RC_TCL
initialize_floorplan -die_area {0 0 1200 1200} -core_area {20 20 1180 1180} -site SC9T_site
make_tracks
set block [ord::get_db_block]
set memories {}
foreach inst [$block getInsts] {
 if {[[$inst getMaster] getName] eq "ics55_ecos_sram_512x32_m4_vt2_ports"} {lappend memories [$inst getName]}
}
if {[llength $memories]!=32} {error "Expected 32 SRAM macros"}
# Fixed SRAM placement in database units. Match sorted bank names to locations.
set memory_locations {{35000 32000} {259000 32000} {483000 32000} {707000 32000} {249000 183000} {473000 183000} {697000 183000} {921000 183000} {35000 334000} {259000 334000} {483000 334000} {707000 334000} {931000 334000} {25000 485000} {249000 485000} {473000 485000} {697000 485000} {921000 485000} {35000 636000} {259000 636000} {483000 636000} {707000 636000} {931000 636000} {25000 787000} {249000 787000} {473000 787000} {697000 787000} {921000 787000} {35000 938000} {259000 938000} {707000 938000} {931000 938000}}
if {[llength $memory_locations] != [llength $memories]} {error "SRAM floorplan count mismatch"}
foreach name [lsort -dictionary $memories] location $memory_locations {
 set inst [$block findInst $name]
 $inst setOrient R0
 $inst setLocation {*}$location
 $inst setPlacementStatus LOCKED
}
set roms {}
foreach inst [$block getInsts] {
 if {[[$inst getMaster] getName] eq "ics55_ecos_rom_1024x32_m8_b1_vt1_ports"} {lappend roms [$inst getName]}
}
if {[llength $roms]!=1} {error "Expected one generated Boot ROM macro"}
set rom [$block findInst [lindex $roms 0]]
$rom setOrient R0
$rom setLocation 40000 1100000
$rom setPlacementStatus LOCKED
cut_rows -halo_width_x 5 -halo_width_y 5
set_routing_layers -signal MET2-T4M2 -clock MET3-T4M2
set_global_routing_layer_adjustment MET2-T4M2 0.3
place_pins -hor_layers MET3 -ver_layers MET4
set_wire_rc -signal -layer MET3
set_wire_rc -clock -layer MET4
# Every literal load receives its own physical tie cell before placement.
set ties 0
foreach {netname master} {one_ TIEHIX1_9TSVT zero_ TIELOX1_9TSVT} {
 set net [$block findNet $netname]
 if {$net eq "NULL"} {error "Missing constant net $netname"}
 foreach pin [$net getITerms] {
  if {[$pin getIoType] ne "INPUT"} {error "Unexpected constant driver"}
  set inst [odb::dbInst_create $block [[ord::get_db] findMaster $master] pdk_tie_$ties]
  set leaf [odb::dbNet_create $block pdk_tie_net_$ties]
  $pin connect $leaf
  [$inst findITerm Y] connect $leaf
  incr ties
 }
 $net setSpecial
}
puts "PHYSICAL_TIES $ties"
write_db $OUT/floorplan.odb
buffer_ports
global_placement -density $DENSITY -timing_driven -routability_driven -pad_left 2 -pad_right 2
estimate_parasitics -placement
repair_design -slew_margin 5 -cap_margin 5
detailed_placement
check_placement -verbose
write_db $OUT/placed.odb
clock_tree_synthesis -root_buf CLKBUFX8_9TSVT -buf_list {CLKBUFX4_9TSVT CLKBUFX8_9TSVT CLKBUFX12_9TSVT} -sink_clustering_enable -sink_clustering_size 15 -obstruction_aware
set_propagated_clock [all_clocks]
estimate_parasitics -placement
repair_design -slew_margin 5 -cap_margin 5
repair_timing -setup -max_passes 3
repair_timing -hold -hold_margin 0.05 -max_buffer_percent 50
detailed_placement
check_placement -verbose
estimate_parasitics -placement
write_db $OUT/cts.odb
}
# Resizer/CTS can invalidate the generated-clock propagation cache. Rebuild
# both related clocks before checking or repairing the saved clock tree.
set SYS_PERIOD_NS $PERIOD
source $SDC
set_propagated_clock [all_clocks]
# Keep a full TAPX1 site clear in the dense row above the SRAM array.
# The layout screen fills this slot when checking horizontal well coverage.
set tap_reserve [odb::dbBlockage_create [ord::get_db_block] 316200 887400 317200 889200]
if {$tap_reserve eq "NULL"} {error "Could not reserve the well tap site"}
source $CLOCK_FANOUT_TCL
estimate_parasitics -placement
repair_timing -setup -max_passes 3
repair_timing -hold -hold_margin 0.05 -max_buffer_percent 50
detailed_placement
check_placement -verbose
estimate_parasitics -placement
write_db $OUT/cts.odb
report_check_types -max_delay -min_delay -recovery -removal -max_fanout -max_slew -max_capacitance -min_pulse_width -min_period -violators -digits 4 > $OUT/cts_rules.rpt
global_route -guide_file $OUT/route.guide -congestion_report_file $OUT/congestion.rpt -congestion_iterations 50 -verbose
# Two extra passes let the resizer revisit slew changes introduced by rerouting.
for {set pass 0} {$pass<5} {incr pass} {
 estimate_parasitics -global_routing
 report_check_types -max_fanout -max_slew -max_capacitance -violators -digits 6 > $OUT/routed_rules_$pass.rpt
 set f [open $OUT/routed_rules_$pass.rpt r]; set rules [read $f]; close $f
 if {[string first "VIOLATED" $rules]<0} {break}
 global_route -start_incremental
 if {$pass>0} {
  repair_residual_electrical $OUT/routed_rules_$pass.rpt
  estimate_parasitics -placement
 }
 repair_design -slew_margin 10 -cap_margin 10
 repair_timing -setup -max_passes 3
 repair_timing -hold -hold_margin 0.05 -max_buffer_percent 50
 detailed_placement
 check_placement -verbose
 global_route -end_incremental -guide_file $OUT/route.guide -congestion_report_file $OUT/congestion.rpt -congestion_iterations 50 -verbose
}
set SYS_PERIOD_NS $PERIOD
source $SDC
set_propagated_clock [all_clocks]
estimate_parasitics -global_routing
report_check_types -max_delay -min_delay -recovery -removal -max_fanout -max_slew -max_capacitance -min_pulse_width -min_period -violators -digits 6 > $OUT/global_final_rules.rpt
set rules_file [open $OUT/global_final_rules.rpt r];set final_rules [read $rules_file];close $rules_file
if {[string first "VIOLATED" $final_rules]>=0} {error "Global-route timing/electrical checks remain open; preserve this checkpoint before detail routing"}
# Signal placement is final. Allow physical-only row cells in the reserved slot.
$tap_reserve setSoft
write_db $OUT/global.odb
write_verilog $OUT/global.v
puts "GLOBAL_COMPLETE"
# Pin-access via geometries from the published MET2_MET1 enclosure rule.
set tech [ord::get_db_tech]
foreach {name bottom top} {
 PDK_VIA1_HV {-85 -45 85 45} {-50 -85 50 85}
 PDK_VIA1_VV {-45 -85 45 85} {-50 -85 50 85}
 PDK_VIA1_HH {-85 -45 85 45} {-85 -50 85 50}
 PDK_VIA1_VH {-45 -85 45 85} {-85 -50 85 50}
} {
 set via [odb::dbTechVia_create $tech $name]
 odb::dbBox_create $via [$tech findLayer MET1] {*}$bottom
 odb::dbBox_create $via [$tech findLayer VIA1] -45 -45 45 45
 odb::dbBox_create $via [$tech findLayer MET2] {*}$top
 if {$name eq "PDK_VIA1_HV"} {$via setDefault}
}
write_db $OUT/pre_detail.odb
write_verilog $OUT/pre_detail.v
estimate_parasitics -global_routing -spef_file $OUT/route_estimate.spef
puts "PRE_DETAIL_SHA256 [exec $PYTHON $CHECKPOINT_SCRIPT $OUT]"
flush stdout
detailed_route -bottom_routing_layer MET1 -top_routing_layer T4M2 -via_in_pin_bottom_layer MET1 -via_in_pin_top_layer MET1 -output_drc $OUT/drc.rpt -output_maze $OUT/maze.log -drc_report_iter_step 1 -droute_end_iter $ITERATIONS -verbose 1
write_db $OUT/routed.odb
write_def $OUT/routed.def
write_verilog $OUT/routed.v
puts "DETAIL_COMPLETE"
exit
