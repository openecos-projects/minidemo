# A max-strength logic gate can still exceed its load limit. Isolate that
# output with a non-inverting buffer after the ordinary resizer has converged.
set pdk_signal_buffers 0
proc repair_residual_electrical {report} {
 global pdk_signal_buffers
 set stream [open $report r];set text [read $stream];close $stream
 set candidates {}
 foreach line [split $text "\n"] {
  if {[string first "VIOLATED" $line]<0} {continue}
  if {[regexp {^([^ ]+)/([^ /]+) +} $line -> instance terminal]} {
   dict set candidates [list $instance $terminal] 1
  }
 }
 set block [ord::get_db_block]
 set master [[ord::get_db] findMaster BUFX12_9TSVT]
 if {$master eq "NULL"} {error "Electrical repair buffer is missing"}
 foreach candidate [dict keys $candidates] {
  lassign $candidate name terminal
  set driver [$block findInst $name]
  if {$driver eq "NULL"} {error "Unknown reported instance $name"}
  set pin [$driver findITerm $terminal]
  if {$pin eq "NULL" || [$pin getIoType] ne "OUTPUT"} {continue}
  set net [$pin getNet]
  if {$net eq "NULL"} {error "Unconnected reported output $name/$terminal"}
  if {[$net getSigType] eq "CLOCK" || [string match CLKBUF* [[$driver getMaster] getName]]} {
   error "Clock electrical violation requires clock-tree repair: $name/$terminal"
  }
  if {[string match pdk_signal_buffer_* $name]} {error "Electrical buffer did not close $name/$terminal"}
  set loads {}
  foreach load [$net getITerms] {
   if {$load eq $pin} {continue}
   if {[$load getIoType] ne "INPUT"} {error "Multiple drivers on [$net getName]"}
   lappend loads $load
  }
  set ports [$net getBTerms]
  foreach port $ports {if {[$port getIoType] ne "OUTPUT"} {error "Unexpected input port on driven net"}}
  if {![llength $loads] && ![llength $ports]} {error "Electrical violation without loads"}
  set new_name pdk_signal_buffer_$pdk_signal_buffers
  if {[$block findInst $new_name] ne "NULL"} {error "Duplicate electrical repair name"}
  set instance [odb::dbInst_create $block $master $new_name]
  set leaf [odb::dbNet_create $block ${new_name}_net]
  [$instance findITerm A] connect $net
  [$instance findITerm Y] connect $leaf
  foreach load $loads {$load connect $leaf}
  foreach port $ports {$port connect $leaf}
  lassign [$driver getLocation] x y
  $instance setLocation $x $y
  $instance setPlacementStatus PLACED
  incr pdk_signal_buffers
  puts "ELECTRICAL_OUTPUT_BUFFER $name/$terminal loads=[llength $loads] cell=BUFX12_9TSVT"
 }
}
