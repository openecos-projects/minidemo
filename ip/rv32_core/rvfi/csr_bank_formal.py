#!/usr/bin/env python3
"""Independently prove every observed CSR value and the native bank interface."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import formal_bin

import concurrent.futures
import json
import os
from pathlib import Path
import subprocess
from csr_generate import ROOT,OUT,RTL,CSRS,generate_csr,sha,write

BASE=OUT/'bank_formal'
TOOLS=Path(str(formal_bin()))


def harness():
    # Only specification functions are shared with the independent retirement
    # checker, never the DUT's CSR read/write expressions.
    template=Path(__file__).with_name('csr_check.sv.in').read_text()
    functions=template[template.index('    function automatic'):template.index('    wire csr_instruction')]
    text='''module csr_bank_contract(input clk);
    (* anyseq *) reg reset,access_write,write_enable,retired,trap_enter,return_enter;
    (* anyseq *) reg irq_external,irq_timer,irq_software;
    (* anyseq *) reg [11:0] read_addr,write_addr;
    (* anyseq *) reg [31:0] write_data,trap_pc,trap_cause,trap_value;
    wire [31:0] read_data,irq_cause,trap_vector,return_pc;
    wire illegal,irq_pending;
'''
    text+=''.join(f'    wire [{width-1}:0] observe_{name};\n' for name,_,width in CSRS)
    text+='    rv32_csr_observed dut(.*);\n'+functions
    text+=f'    localparam COUNT={len(CSRS)};\n'
    text+='''    reg [63:0] reference[COUNT];
    wire [11:0] address[COUNT];
    wire [63:0] observed[COUNT];
    wire [COUNT-1:0] wide;
    reg initialized=0;
    reg [31:0] expected_read;
    integer k;
'''
    indexes={n:i for i,(n,_,_) in enumerate(CSRS)}
    for index,(name,address,width) in enumerate(CSRS):
        text+=f"    assign address[{index}]=12'h{address:03x};\n    assign wide[{index}]={int(width==64)};\n"
        value=f'observe_{name}' if width==64 else "{32'b0,observe_"+name+'}'
        text+=f'    assign observed[{index}]={value};\n'
    text+='''    always @*begin
        expected_read=0;
        for(integer n=0;n<COUNT;n=n+1)begin
            if(read_addr==address[n])expected_read=reference[n][31:0];
            if(wide[n] && read_addr==address[n]+12'h080)expected_read=reference[n][63:32];
        end
    end
    wire [31:0] irq_bits={20'b0,irq_external,3'b0,irq_timer,3'b0,irq_software,3'b0};
'''
    text+=f"    wire [31:0] enabled=irq_bits&reference[{indexes['mie']}][31:0];\n"
    text+='''    always @(posedge clk)begin
        initialized<=1;
        if(!initialized)assume(reset);
        if(reset)begin
'''
    for i,(_,addr,_) in enumerate(CSRS):
        value={0x300:0x1800,0x301:0x40001104,0xf13:1}.get(addr,0)
        text+=f"            reference[{i}]<=64'h{value:016x};\n"
    text+='''        end else begin
            for(k=0;k<COUNT;k=k+1)begin
                if(write_enable && write_addr==address[k])
                    reference[k][31:0]<=legalize(write_addr,write_data,reference[k][31:0]);
                if(write_enable && wide[k] && write_addr==address[k]+12'h080)
                    reference[k][63:32]<=legalize(write_addr,write_data,reference[k][63:32]);
            end
'''
    for name,bit,increment in [('mcycle',0,"1'b1"),('minstret',2,'retired')]:
        i=indexes[name]
        text+=f'''            if(!(write_enable && (write_addr==address[{i}] || write_addr==address[{i}]+12'h080)) &&
                {increment} && !reference[{indexes['mcountinhibit']}][{bit}])reference[{i}]<=reference[{i}]+64'd1;
'''
    s=indexes['mstatus']
    text+=f'''            if(trap_enter)begin
                reference[{indexes['mepc']}]<={{32'b0,trap_pc&32'hfffffffe}};
                reference[{indexes['mcause']}]<={{32'b0,trap_cause}};
                reference[{indexes['mtval']}]<={{32'b0,trap_value}};
                reference[{s}]<=(reference[{s}]&~64'h88)|((reference[{s}]&8)<<4);
            end else if(return_enter)reference[{s}]<=(reference[{s}]&~64'h88)|64'h80|((reference[{s}]&64'h80)>>4);
'''
    text+='''        end
        if(initialized)begin
            for(k=0;k<COUNT;k=k+1)begin
'''
    text+=f"                if(k!={indexes['mip']})assert(observed[k]==reference[k]);\n"
    text+='''            end
'''
    # mip is an external input view, not a clocked reference register.
    text+=f'''            assert(observe_mip==irq_bits);
            assert(read_data==(read_addr==12'h344 ? irq_bits : expected_read));
            assert(illegal==(!implemented(read_addr) || (read_addr[11:10]==3 && access_write)));
            assert(irq_pending==(reference[{s}][3] && (|enabled)));
            assert(irq_cause==(enabled[11] ? 32'h8000000b : enabled[3] ? 32'h80000003 : 32'h80000007));
            assert(trap_vector==reference[{indexes['mtvec']}][31:0]);
            assert(return_pc==reference[{indexes['mepc']}][31:0]);
            cover(trap_enter && return_enter && write_enable && write_addr==12'h300);
            cover(return_enter && reference[{s}][7] && !trap_enter);
            cover(irq_pending && irq_external && irq_timer && irq_software);
            cover(write_enable && write_addr==12'hb80 && observe_mcycle[31:0]==32'hffffffff);
            cover(write_enable && write_addr==12'hb00 && observe_mcycle[63:32]==32'hffffffff);
            cover(observe_mcycle==0 && $past(observe_mcycle)==64'hffffffffffffffff && !$past(reset));
            cover(retired && write_enable && write_addr==12'hb02 && !reference[{indexes['mcountinhibit']}][2]);
            cover(reset && observe_mscratch!=0);
        end
    end
endmodule
'''
    return text


def main():
    generate_csr();BASE.mkdir(parents=True,exist_ok=True)
    top=BASE/'contract.sv';write(top,harness())
    bank=OUT/'rv32_csr_observed.sv';counter=RTL/'rv32_counter64.sv'
    bad=BASE/'bad_counter_view.sv';old='assign observe_mcycle=mcycle;'
    assert bank.read_text().count(old)==1
    write(bad,bank.read_text().replace(old,'assign observe_mcycle={mcycle[31:0],mcycle[63:32]};'))
    sourcefiles=[bank,counter,top,Path(__file__).resolve(),Path(__file__).with_name('csr_generate.py'),
                 Path(__file__).with_name('csr_check.sv.in'),RTL/'rv32_csr.sv']
    initial={str(p):sha(p) for p in sourcefiles}
    env=dict(os.environ);env['PATH']=str(TOOLS)+':'+env['PATH']
    def run(name):
        mode='bmc' if name=='negative' else name
        files=[bad if name=='negative' else bank,counter,top]
        engine='smtbmc bitwuzla' if name=='prove' else 'btor btormc'
        job=BASE/(name+'.sby')
        text=f'[options]\nmode {mode}\ndepth {4 if name=="prove" else 12}\ntimeout 180\n\n[engines]\n{engine}\n\n[script]\n'
        text+='read -formal '+' '.join(map(str,files))+'\nprep -top csr_bank_contract\n\n[files]\n'+'\n'.join(map(str,files))+'\n'
        write(job,text)
        with job.with_suffix('.run.log').open('w') as log:
            result=subprocess.run(['sby','-f',job],env=env,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
        base=job.with_suffix('');status=(base/'status').read_text().split()[0]
        row=dict(name=name,status=status,returncode=result.returncode,config_sha256=sha(job),files={str(p):sha(p) for p in files})
        print('CSR_BANK',name,status,flush=True)
        for p in files:assert sha(p)==sha(base/'src'/p.name)
        expected='FAIL' if name=='negative' else 'PASS'
        if status==expected:
            if name=='prove':
                model=base/'model/design_smt2.smt2';log=(base/'logfile.txt').read_text()
                assert 'returned pass for basecase' in log and 'returned pass for induction' in log
            else:
                model=base/'model/design_btor.btor';witnesses=sorted((base/'engine_0').glob('trace*.wit'))
                assert len(witnesses)==(8 if name=='cover' else 1)
                for witness in witnesses:
                    replay=subprocess.run([TOOLS/'btorsim','-c',model,witness],capture_output=True,text=True,timeout=60)
                    assert replay.returncode==0,(witness,replay.stderr)
                row['witnesses']={p.name:sha(p) for p in witnesses}
                if name=='cover':assert {p.read_text().splitlines()[1] for p in witnesses}=={f'b{k}' for k in range(8)}
            row['model_sha256']=sha(model)
        return row
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:checks=list(pool.map(run,['prove','cover','negative']))
    assert initial=={str(p):sha(p) for p in sourcefiles}
    (BASE/'results.json').write_text(json.dumps(dict(sources=initial,checks=checks,
        scope='Unbounded bank interface and all CSR observation values against independent state semantics; '
              'arbitrary inputs after initial reset, including counters, IRQ, simultaneous write/trap/return'),indent=2)+'\n')
    assert all(row['status']==('FAIL' if row['name']=='negative' else 'PASS') and
        row['returncode']==(2 if row['name']=='negative' else 0) for row in checks)


if __name__=='__main__':main()
