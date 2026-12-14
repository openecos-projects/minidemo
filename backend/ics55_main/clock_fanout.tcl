# Split overloaded clock-buffer outputs into balanced, non-inverting branches.
# CTS sink clustering limits leaf groups; it does not bound every internal node.
set clock_branch_count 0
set clock_fanout_limit 16
set clock_block [ord::get_db_block]
set clock_master [[ord::get_db] findMaster CLKBUFX4_9TSVT]
if {$clock_master eq "NULL"} {error "Clock branch cell is missing"}
foreach driver [$clock_block getInsts] {
 if {![string match CLKBUF* [[$driver getMaster] getName]]} {continue}
 set pin [$driver findITerm Y]
 if {$pin eq "NULL"} {error "Clock driver has no Y pin"}
 set net [$pin getNet]
 if {$net eq "NULL"} {continue}
 set loads {}
 foreach load [$net getITerms] {
  if {[$load getIoType] eq "INPUT"} {
   lassign [[$load getInst] getLocation] x y
   lappend loads [list $x $y $load]
  }
 }
 set count [llength $loads]
 if {$count<=$clock_fanout_limit} {continue}
 if {[llength [$net getBTerms]]} {error "Do not partition a package clock net"}
 set loads [lsort -integer -index 0 $loads]
 set groups [expr {($count+$clock_fanout_limit-1)/$clock_fanout_limit}]
 set size [expr {($count+$groups-1)/$groups}]
 for {set begin 0} {$begin<$count} {incr begin $size} {
  set group [lrange $loads $begin [expr {$begin+$size-1}]]
  set name pdk_clock_branch_$clock_branch_count
  if {[$clock_block findInst $name] ne "NULL"} {error "Duplicate clock repair name"}
  set instance [odb::dbInst_create $clock_block $clock_master $name]
  set leaf [odb::dbNet_create $clock_block ${name}_net]
  $leaf setSigType CLOCK
  [$instance findITerm A] connect $net
  [$instance findITerm Y] connect $leaf
  set sx 0;set sy 0
  foreach item $group {
   lassign $item x y load
   incr sx $x;incr sy $y
   $load connect $leaf
  }
  $instance setLocation [expr {$sx/[llength $group]}] [expr {$sy/[llength $group]}]
  $instance setPlacementStatus PLACED
  incr clock_branch_count
 }
 puts "CLOCK_FANOUT_SPLIT [$driver getName] loads=$count branches=$groups"
}
puts "CLOCK_BRANCHES_ADDED $clock_branch_count"
