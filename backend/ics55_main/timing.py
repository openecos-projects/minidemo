"""Canonical post-route OpenROAD inputs for one library corner and period."""
from common import ROOT, libraries, rom_library


def timing_libraries(corner):
    return libraries(corner)[:2] + [rom_library(corner)]


def timing_script(base, corner, period):
    libs = ''.join(f'read_liberty {{{lib}}}\n' for lib in timing_libraries(corner))
    return libs + f'''read_db {{{base}/physical/routed.odb}}
set SYS_PERIOD_NS {period}
source {{{ROOT}/backend/rv32/sta.sdc}}
set_propagated_clock [all_clocks]
read_spef {{{base}/post_route/estimated.spef}}
report_worst_slack -max -digits 4
report_worst_slack -min -digits 4
report_checks -path_delay min_max -group_count 5 -digits 4
report_check_types -max_delay -min_delay -recovery -removal -max_fanout -max_slew -max_capacitance -min_pulse_width -min_period -violators -digits 4
exit
'''
