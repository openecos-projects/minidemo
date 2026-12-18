set db [ord::get_db]
set block [ord::get_db_block]
set masters {FILL1_9TSVT FILL2_9TSVT FILL4_9TSVT FILL8_9TSVT FILL16_9TSVT FILL32_9TSVT TAPX1_9TSVT}
foreach name $masters {
 set m [$db findMaster $name]
 if {$m eq "NULL"} {error "Missing $name"}
 if {[string match TAP* $name]} {$m setType CORE_WELLTAP} else {$m setType CORE_SPACER}
 puts "PHYSICAL_MASTER $name [$m getType]"
}
set fh [open $plan r]
set i 0
while {[gets $fh line]>=0} {
 lassign $line name x y orient
 set m [$db findMaster $name]
 set inst [odb::dbInst_create $block $m PV_ROW_[incr i] 1]
 if {$inst eq "NULL"} {error "Cannot create $i"}
 $inst setOrient $orient
 $inst setLocation $x $y
 $inst setPlacementStatus LOCKED
}
close $fh
puts "NEW_CELLS $i"
foreach {name type pat} {VDD -power {^(VDD|VNW)$} VSS -ground {^(VSS|VPW)$}} {
 add_global_connection -net $name -pin_pattern $pat $type
}
global_connect
foreach n {VDD VSS} {
 set net [$block findNet $n]
 puts "SPECIAL $n [$net isSpecial] [$net getSigType] [llength [$net getITerms]]"
}
puts "INSTANCES [llength [$block getInsts]]"
check_placement -verbose
puts ROWS_PASS
