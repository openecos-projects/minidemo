#!/usr/bin/env python3
"""Independent protocol scoreboard plus original/optimized cycle lockstep."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'eval'))
from common import ROOT,IP,sources,flags,run,snapshot,sha,tool,std_lib_dir


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--fault',type=int,choices=[0,1,2,3],default=0)
    p.add_argument('--gate',action='store_true')
    a=p.parse_args();out=ROOT/'build/i2c'/('gate' if a.gate else 'sim');out.mkdir(parents=True,exist_ok=True)
    before={v:snapshot(v) for v in ['original','optimized']}
    harness_inputs={str(p.relative_to(ROOT)):sha(p) for p in [Path(__file__).resolve(),IP/'eval/common.py',IP/'sim/main.cpp',IP/'sim/i2c_bus.h']}
    wrapper='''module i2c_test_top(input wire clk,resetn,psel,penable,pwrite,
input wire [31:0] paddr,pwdata,input wire [3:0] pstrb,input wire [2:0] pprot,
input wire scl_i,sda_i,output wire scl_o,sda_o,scl_release,sda_release,irq,
output wire pready,pslverr,output wire [31:0] prdata);
wire [31:0] reference_data;wire reference_ready,reference_error,reference_scl,reference_sda,reference_scl_release,reference_sda_release,reference_irq;
'''
    inputs={'apb4_pclk':'clk','apb4_presetn':'resetn','apb4_paddr':'paddr','apb4_pwdata':'pwdata','apb4_pstrb':'pstrb','apb4_pprot':'pprot',
        'apb4_psel':'psel','apb4_penable':'penable','apb4_pwrite':'pwrite','i2c_scl_i':'scl_i','i2c_sda_i':'sda_i'}
    outputs={'apb4_prdata':'prdata','apb4_pready':'pready','apb4_pslverr':'pslverr','i2c_scl_o':'scl_o','i2c_sda_o':'sda_o',
        'i2c_scl_dir_o':'scl_release','i2c_sda_dir_o':'sda_release','i2c_irq_o':'irq'}
    ref=['reference_data','reference_ready','reference_error','reference_scl','reference_sda','reference_scl_release','reference_sda_release','reference_irq']
    for module,name,wires in [('ecos_i2c','dut',list(outputs.values())),('apb4_i2c','reference',ref)]:
        con=[f'.{port}({signal})' for port,signal in inputs.items()]+[f'.{port}({signal})' for port,signal in zip(outputs,wires)]
        wrapper+=module+' '+name+'('+','.join(con)+');\n'
    wrapper+='always @(negedge clk) if(resetn) begin\n'
    for l,r in zip(outputs.values(),ref):wrapper+=f'  assert({l}=={r}) else $fatal(1,"original mismatch: {l}");\n'
    wrapper+='end\nendmodule\n';(out/'top.sv').write_text(wrapper)
    implementation=sources('optimized')
    if a.gate:
        tt=std_lib_dir()/'ics55_LLSC_H7CR_typ_tt_1p2_25_nldm.lib'
        net=ROOT/'build/i2c/eval/optimized_closed/mapped.v'
        report=json.loads(net.with_name('results.json').read_text())
        assert report['sources']==before['optimized'] and report['netlist_sha256']==sha(net)
        run([tool('yosys'),'-Q','-T','-p',f'read_liberty -ignore_miss_func {tt}; write_verilog -noattr {out}/cells.v'],out/'cells.log')
        implementation=[net,out/'cells.v']
    command=[tool('verilator'),'--cc','--exe','--build','-j','4','--top-module','i2c_test_top','--assert',
        '--no-timing','--timescale-override','1ns/1ps','-Wno-fatal','-DSYNTHESIS',*flags('original'),*flags('optimized'),
        '--Mdir',out/'obj','-CFLAGS','-std=c++17',out/'top.sv',*sources('original'),*implementation,IP/'sim/main.cpp']
    run(command,out/'build.log')
    binary=out/'obj/Vi2c_test_top'
    import subprocess
    proc=subprocess.run([str(binary),str(a.fault)],cwd=ROOT,capture_output=True,text=True,timeout=240)
    log=proc.stdout+proc.stderr;(out/f'test_{a.fault}.log').write_text(log)
    if a.fault:
        detector={1:'I2C_FAIL read scoreboard mismatch',2:'I2C_FAIL ACK/NACK result mismatch',3:'I2C_FAIL I2C SCL low time too short'}[a.fault]
        assert proc.returncode!=0 and detector in log,log
    else:assert proc.returncode==0 and 'I2C_PASS' in log,log[-3000:]
    assert before=={v:snapshot(v) for v in before}
    assert all(sha(ROOT/p)==h for p,h in harness_inputs.items())
    (out/f'results_{a.fault}.json').write_text(json.dumps({'sources':before,'result':log.strip(),'fault':a.fault,
        'expected_failure':bool(a.fault),'test_sha256':sha(IP/'sim/main.cpp'),'model_sha256':sha(IP/'sim/i2c_bus.h'),
        'harness_inputs':harness_inputs,'wrapper_sha256':sha(out/'top.sv'),'log_sha256':sha(out/f'test_{a.fault}.log'),
        'binary_sha256':sha(binary),'implementation':{str(p.relative_to(ROOT)):sha(p) for p in implementation},'gate':a.gate},indent=2)+'\n')
    print(log.strip())


if __name__=='__main__':main()
