set out [file normalize $::env(DRC_OUT)]
set plan $::env(DRC_PLAN)
read_db $::env(DRC_DB)
source $::env(DRC_SCRIPTS)/load_rows.tcl
write_db $out/routed.odb
write_def $out/routed.def
exit
