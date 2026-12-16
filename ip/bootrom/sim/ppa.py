import os,sys,json,re
from pathlib import Path
root=Path(__file__).resolve().parents[3];sys.path.insert(0,str(root/'backend/ics55_main'))
from common import libraries,tool,run,sha,dump,structural_netlist,manifest,verify
base=root/'ip/bootrom'
import argparse
p=argparse.ArgumentParser();p.add_argument('--out',type=Path,default=root/'build/bootrom/ppa');a=p.parse_args();a.out=a.out.resolve();a.out.mkdir(parents=True)
run([tool('yosys'),'-Q','-T','-p',f'read_liberty -ignore_miss_func {libraries()[0]}; write_verilog -noattr {a.out}/cells.v'],a.out/'cells.log')
for latency in [1,2]:
    out=a.out/f'latency_{latency}';out.mkdir()
    tt=libraries()[0];files=[base/'rtl/ecos_bootrom.sv',base/'rtl/ecos_bootrom_image.sv']
    inp=manifest(out,[*files,*[libraries(c)[0] for c in ['tt','ss125','ssm40','ff125','ffm40']],Path(__file__),Path(tool('yosys')),Path(tool('sta'))])
    (out/'abc.constr').write_text('set_driving_cell BUFX2_9TSVT\nset_load 15\n')
    script='\n'.join([f'read_liberty -lib {tt}',f'read_verilog -sv {files[0]} {files[1]}',f'chparam -set READ_LATENCY {latency} ecos_bootrom','hierarchy -check -top ecos_bootrom','synth -top ecos_bootrom -flatten -noabc',f'dfflibmap -liberty {tt}',f'abc -liberty {tt} -constr {out}/abc.constr -D 10000','clean','check -assert','select -assert-none t:$dlatch t:$adlatch t:$_DLATCH_*',f'write_verilog -noattr -simple-lhs {out}/mapped.v',f'tee -o {out}/stats.json stat -json -liberty {tt}'])
    (out/'synth.ys').write_text(script+'\n');run([tool('yosys'),'-Q','-T','-s',out/'synth.ys'],out/'synth.log')
    net=structural_netlist(out/'mapped.v',out/'sta.v')
    views=[]
    for corner in ['tt','ss125','ssm40','ff125','ffm40']:
        lib=libraries(corner)[0];tcl=out/f'{corner}.tcl'
        tcl.write_text(f'''read_liberty {{{lib}}}
read_verilog {{{net}}}
link_design ecos_bootrom
create_clock -name SYS -period 10 [get_ports clk]
set_clock_uncertainty -setup 0.2 [get_clocks SYS]
set_clock_uncertainty -hold 0.1 [get_clocks SYS]
set_clock_transition 0.1 [get_clocks SYS]
set_input_delay 0.5 -max -clock SYS [get_ports {{reset req_valid req_addr* req_write rsp_ready}}]
set_input_delay 0.1 -min -clock SYS [get_ports {{reset req_valid req_addr* req_write rsp_ready}}]
set_input_transition 0.1 [all_inputs]
set_output_delay 0.5 -max -clock SYS [all_outputs]
set_output_delay 0.0 -min -clock SYS [all_outputs]
set_load 0.05 [all_outputs]
set_max_transition 0.75 [current_design]
puts "MAX_PATHS"
report_checks -path_delay max -group_count 3 -digits 4
puts "MIN_PATHS"
report_checks -path_delay min -group_count 3 -digits 4
puts "ELECTRICAL"
report_check_types -all_violators -digits 4
exit
''')
        text=run([tool('sta'),'-exit',tcl],out/f'{corner}.log');slack=[min(map(float,re.findall(r'(-?[\d.]+)\s+slack \(',text.split(start+'\n')[1].split(end+'\n')[0]))) for start,end in [('MAX_PATHS','MIN_PATHS'),('MIN_PATHS','ELECTRICAL')]]
        views.append({'corner':corner,'setup_ns':slack[0],'hold_ns':slack[1],'violations':text.count('VIOLATED')})
    stats=json.loads((out/'stats.json').read_text())['modules']['\\ecos_bootrom'];verify(inp)
    row={'latency':latency,'area_um2':stats['area'],'cells':stats['num_cells']-stats['num_cells_by_type'].get('$scopeinfo',0),'views':views,'scope':'Standalone prelayout library timing; no CTS or estimated routing RC.'}
    dump(out/'results.json',row);print(json.dumps(row),flush=True)
