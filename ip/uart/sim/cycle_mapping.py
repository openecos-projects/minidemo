#!/usr/bin/env python3
"""Compare simulator RTL semantics with the actual Liberty-mapped receiver."""
import argparse,json,os,re,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];IP=ROOT/'ip/uart'
sys.path.insert(0,str(ROOT/'tools'));from project_env import tool
sys.path.insert(0,str(ROOT/'sim/rv32'));from build import build,sha

def run(command,log):
    with log.open('w') as stream:r=subprocess.run(list(map(str,command)),cwd=ROOT,stdout=stream,stderr=subprocess.STDOUT,timeout=300)
    assert r.returncode==0,log.read_text()[-2500:]

def main():
    p=argparse.ArgumentParser();p.add_argument('--std-lib',type=Path,required=True);p.add_argument('--out',type=Path,default=ROOT/'build/uart_cycle_mapping');p.add_argument('--negative',action='store_true');a=p.parse_args()
    out=a.out.resolve();out.mkdir(parents=True,exist_ok=True);lib=a.std_lib.resolve()
    source=IP/'rtl/uart_receiver.v';raw=source.read_text()
    marker='\t\t\t\t\trstate\t\t<= sr_rec_bit;\n'
    assert raw.count(marker)==1
    overlapping=raw.replace(marker,marker+"\t\t\t\t\trcounter16 <= 4'b1110;\n")
    # Direct RTL simulation, rather than a second synthesis frontend, checks
    # the effective last-assignment-wins behavior of this source pattern.
    reference=out/'reference.v';reference.write_text(overlapping.replace('module uart_opt_uart_receiver','module reference_receiver'))
    mapped_source=out/'mapping_source.v';mapped_source.write_text(overlapping if a.negative else raw)
    files=[mapped_source,IP/'rtl/uart_rfifo.v',IP/'rtl/raminfr.v']
    script=f'read_liberty -lib {lib}\nread_verilog -sv -I{IP}/rtl '+ ' '.join(map(str,files))+f'\nhierarchy -check -top uart_opt_uart_receiver\nsynth -top uart_opt_uart_receiver -flatten -noabc\ndfflibmap -liberty {lib}\nabc -liberty {lib}\nclean\ncheck -assert\nrename uart_opt_uart_receiver mapped_receiver\nwrite_verilog -noattr {out}/mapped.v\ndesign -reset\nread_liberty -ignore_miss_func {lib}\nwrite_verilog -noattr {out}/cells.v\n'
    (out/'synth.ys').write_text(script);yosys=tool('yosys')
    run([yosys,'-Q','-T','-s',out/'synth.ys'],out/'synth.log')
    declarations=[];instances=[]
    for variant,module in [('rtl','uart_opt_uart_receiver'),('gate','mapped_receiver'),('reference','reference_receiver')]:
        declarations.extend([f'output wire [3:0] {variant}_state',f'output wire {variant}_push,{variant}_error,{variant}_overrun',f'output wire [4:0] {variant}_count',f'output wire [10:0] {variant}_data',f'output wire [9:0] {variant}_timeout'])
        instances.append(f'{module} {variant}(.clk(clk),.wb_rst_i(reset),.lcr(lcr),.rf_pop(pop),.srx_pad_i(rx),.enable(enable),.counter_t({variant}_timeout),.rf_count({variant}_count),.rf_data_out({variant}_data),.rf_error_bit({variant}_error),.rf_overrun({variant}_overrun),.rx_reset(fifo_reset),.lsr_mask(mask),.rstate({variant}_state),.rf_push_pulse({variant}_push));')
    (out/'top.sv').write_text('module receiver_test(input wire clk,reset,rx,enable,pop,fifo_reset,mask,input wire [7:0] lcr,\n'+',\n'.join(declarations)+');\n'+'\n'.join(instances)+'\nendmodule\n')
    command=[os.environ.get('VERILATOR','verilator'),'--cc','--exe','--build','-j','2','--top-module','receiver_test','--assert','--no-timing','--timescale-override','1ns/1ps','-Wno-fatal','--Mdir',str(out/'obj'),'-I'+str(IP/'rtl'),'-CFLAGS','-std=c++17',str(out/'top.sv'),str(source),str(reference),*map(str,files[1:]),str(out/'mapped.v'),str(out/'cells.v'),str(IP/'sim/cycle_mapping.cpp')]
    inputs=[source,*files[1:],IP/'rtl/uart_defines.v',IP/'sim/cycle_mapping.cpp',Path(__file__),lib,Path(yosys)]
    before={str(p):sha(p) for p in inputs};binary=out/'obj/Vreceiver_test';build(binary,command,'rtl')
    r=subprocess.run([str(binary)],text=True,capture_output=True,timeout=120);log=out/'run.log';log.write_text(r.stdout+r.stderr)
    if a.negative:assert r.returncode and 'RX push cycle mismatch' in log.read_text(),log.read_text()
    else:assert not r.returncode and 'UART_CYCLE_MAPPING_PASS' in log.read_text(),log.read_text()
    assert before=={str(p):sha(p) for p in inputs}
    (out/'results.json').write_text(json.dumps({'status':'NEGATIVE_DETECTED' if a.negative else 'PASS','inputs':before,'evidence':{str(p):sha(p) for p in [out/'synth.ys',out/'synth.log',out/'mapped.v',out/'cells.v',log,binary.with_name(binary.name+'.manifest.json')]}},indent=2)+'\n')
    print(log.read_text())
if __name__=='__main__':main()
