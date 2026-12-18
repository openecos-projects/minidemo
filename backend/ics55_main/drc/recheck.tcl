# Reload using a fresh OpenROAD process. Signal nets and PG terminals have separate checks.
set check_dir [file normalize $::env(DRC_OUT)]
set check_db [file normalize $::env(DRC_DB)]
source $::env(DRC_CONFIG)
read_liberty $STD_LIB
read_liberty $SRAM_LIB
read_liberty $ROM_LIB
read_db $check_db
set block [ord::get_db_block]
foreach layer {VIA1 VIA2 VIA3 VIA4} {
 set l [[ord::get_db_tech] findLayer $layer]
 set rules [$l getV54SpacingRules]
 if {[llength $rules]!=1 || [$l getSpacing]!=130 || [[lindex $rules 0] getSpacing]!=130} {
  error "Unexpected cut spacing on $layer"
 }
}
check_placement -verbose
set missing 0
set unused 0
set wired 0
foreach net [$block getNets] {
 if {[$net isSpecial]} {
  puts "SPECIAL [$net getName] [llength [$net getITerms]]"
  if {[$net getName] ni {VDD VSS one_ zero_}} {error "Unknown special net"}
  continue
 }
 if {[$net getWire] eq "NULL"} {
  if {[expr {[llength [$net getITerms]]+[llength [$net getBTerms]]}]>1} {
   puts "MISSING [$net getName]"
   incr missing
  } else {incr unused}
 } else {incr wired}
}
puts "NET_COUNTS $wired $unused $missing"
puts "INSTANCES [llength [$block getInsts]]"
puts "ROUTED [design_is_routed -verbose]"
drt::check_drc -output_file $check_dir/drc.rpt
puts RELOAD_COMPLETE
exit
