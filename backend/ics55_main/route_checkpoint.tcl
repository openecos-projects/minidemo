source $::env(DETAIL_CONFIG)
set_thread_count 8
define_corners {*}$CORNERS
foreach corner $CORNERS {
 read_liberty -corner $corner [set STD_LIB_$corner]
 read_liberty -corner $corner [set SRAM_LIB_$corner]
 read_liberty -corner $corner [set ROM_LIB_$corner]
}
read_db $CHECKPOINT
source $RC_TCL
set SYS_PERIOD_NS $PERIOD
source $SDC
set_propagated_clock [all_clocks]
set_routing_layers -signal MET2-T4M2 -clock MET3-T4M2
detailed_route -bottom_routing_layer MET1 -top_routing_layer T4M2 -via_in_pin_bottom_layer MET1 -via_in_pin_top_layer MET1 -output_drc $OUT/drc.rpt -output_maze $OUT/maze.log -drc_report_iter_step 1 -droute_end_iter $ITERATIONS -verbose 1
write_db $OUT/routed.odb
write_def $OUT/routed.def
write_verilog $OUT/routed.v
puts "DETAIL_COMPLETE"
exit
