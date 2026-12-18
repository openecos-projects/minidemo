# Keep the detailed router from reusing a marked MET1 pin access.
# Neither the temporary MET2 obstructions nor any rule edits are exported.
proc avoid_marked_access {plan} {
 set block [ord::get_db_block]
 set tech [ord::get_db_tech]
 set layer [$tech findLayer MET2]
 set grid [$tech getManufacturingGrid]
 if {$layer eq "NULL" || $grid <= 0 || 5 % $grid} {error "Unexpected MET2 or manufacturing grid"}
 set previous [lsort [lmap obs [$block getObstructions] {$obs getId}]]
 set guards {}
 set f [open $plan r]
 while {[gets $f line] >= 0} {
  if {![regexp {^([0-9]+) ([0-9]+)$} $line -> x y] || $x % $grid || $y % $grid} {
   error "Invalid pin access $line"
  }
  set obs [odb::dbObstruction_create $block $layer [expr {$x-5}] [expr {$y-5}] \
    [expr {$x+5}] [expr {$y+5}]]
  if {$obs eq "NULL"} {error "Cannot avoid pin access $line"}
  lappend guards $obs
  puts "AVOID_ACCESS $line"
 }
 close $f
 return [list $previous $guards]
}

proc restore_access {state} {
 lassign $state previous guards
 foreach obs $guards {odb::dbObstruction_destroy $obs}
 set current [lsort [lmap obs [[ord::get_db_block] getObstructions] {$obs getId}]]
 if {$current ne $previous} {error "Changed routing obstructions"}
 puts "REMOVED_ACCESS_GUARDS [llength $guards]"
 check_placement -verbose
}
