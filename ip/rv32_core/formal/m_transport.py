#!/usr/bin/env python3
"""Prove actual M-engine requests and results through the unchanged full core."""
import concurrent.futures
import json
import os
from pathlib import Path
import subprocess
from register_flow import ROOT,RTL,RVFI,BASE,CHECKED,TOOLS,sha

OUT=ROOT/'build/rv32_core/formal_m_transport'
PROPERTIES=Path(__file__).with_suffix('.svh')
ENGINE_OBSERVE='\n    wire formal_accept=!reset && state==IDLE && start;\n    wire formal_active=state!=IDLE;\n'
TOP='''`define RISCV_FORMAL_NRET 1
`define RISCV_FORMAL_XLEN 32
`define RISCV_FORMAL_ILEN 32
`define RISCV_FORMAL_ALIGNED_MEM
`define RISCV_FORMAL_MEM_FAULT
`include "rvfi_macros.vh"
module transport_top(input clock);
    (* anyseq *) reg reset;
    `RVFI_WIRES
    rvfi_wrapper wrapper(.clock,.reset,`RVFI_CONN);
endmodule
'''
MUTATIONS={
    'negative_operand':('rv32_core.sv','.operation(x_insn[14:12]),.a(x_src1),.b(x_src2)',
                        '.operation(x_insn[14:12]),.a(x_src2),.b(x_src2)'),
    'negative_signed':('rv32_muldiv.sv','.signed_a(operation==1||operation==2)',
                       '.signed_a(operation==1)'),
    'negative_half':('rv32_muldiv.sv','op==0 ? product[31:0] : product[63:32]',
                     'op==0 ? product[63:32] : product[31:0]'),
    'negative_latch':('rv32_srt4.sv','operand_a<=a;operand_b<=b;','operand_a<=b;operand_b<=b;'),
    'negative_writeback':('rv32_core.sv','w_result<=m_value;','w_result<=m_value ^ 32\'b1;'),
    'negative_reset':('rv32_muldiv.sv','.clk(clk),.reset(reset),.start(start&&operation[2])',
                      '.clk(clk),.reset(1\'b0),.start(start&&operation[2])'),
}


def inputs():
    return [*sorted(RTL.glob('*.sv')),RVFI/'rv32_rvfi.sv',RVFI/'formal_wrapper.sv',CHECKED,
        BASE/'rvfi_macros.vh',PROPERTIES,Path(__file__).resolve(),Path(__file__).with_name('register_flow.py')]


def bindings():
    core='wrapper.u_core.u_core';md=core+'.muldiv_unit';mul=md+'.multiplier';div=md+'.divider'
    pairs=[('formal_mul_active',mul+'.formal_active'),('formal_div_active',div+'.formal_active'),
        ('formal_mul_accept',mul+'.formal_accept'),('formal_div_accept',div+'.formal_accept'),
        ('formal_unit_op',md+'.op'),('formal_product',mul+'.result'),('formal_division',div+'.result')]
    for prefix,instance in [('mul',mul),('div',div)]:
        pairs.extend(('formal_'+prefix+'_'+n,instance+'.'+n) for n in ['a','b','ready'])
    pairs.extend([('formal_mul_sa',mul+'.signed_a'),('formal_mul_sb',mul+'.signed_b'),
        ('formal_div_signed',div+'.is_signed'),('formal_div_remainder',div+'.want_remainder'),
        ('formal_latched_mul_a',mul+'.operand_a'),('formal_latched_mul_b',mul+'.operand_b'),
        ('formal_latched_div_a',div+'.operand_a'),('formal_latched_div_b',div+'.operand_b'),
        ('formal_latched_sa',mul+'.sa'),('formal_latched_sb',mul+'.sb'),
        ('formal_latched_na',div+'.a_negative'),('formal_latched_nb',div+'.b_negative'),
        ('formal_latched_rem',div+'.remainder_op')])
    return [(core+'.'+dest,src) for dest,src in pairs]


def tasks():
    return [dict(name='prove',mode='prove',depth=4,engine='smtbmc bitwuzla'),
        dict(name='covers',mode='cover',depth=60,engine='btor btormc')]+[
        dict(name=name,mode='bmc',depth=28,engine='btor btormc') for name in MUTATIONS]


def instrument(task):
    files={};names=['rv32_core.sv','rv32_booth_wallace.sv','rv32_srt4.sv']
    if task['name'] in MUTATIONS:
        target,before,after=MUTATIONS[task['name']]
        if target not in names:names.append(target)
    for name in names:
        original=(RTL/name).read_text()
        if task['name'] in MUTATIONS and name==target:
            assert original.count(before)==1;original=original.replace(before,after)
        extra=PROPERTIES.read_text()+'\n' if name=='rv32_core.sv' else (
            ENGINE_OBSERVE if name in ['rv32_booth_wallace.sv','rv32_srt4.sv'] else '')
        assert original.count('endmodule')==1
        files[name]=original.replace('endmodule',extra+'endmodule')
        if extra:assert files[name].replace(extra,'',1)==original
        else:assert files[name]==original
    files['top.sv']=TOP
    return files


def files(task):
    directory=OUT/(task['name']+'_input');observed=instrument(task)
    return [directory/'top.sv']+[directory/p.name if p.name in observed else p for p in sorted(RTL.glob('*.sv'))]+[
        RVFI/'rv32_rvfi.sv',RVFI/'formal_wrapper.sv',CHECKED]


def config(task):
    sources=files(task)
    script='read -formal -D SYNTHESIS '+' '.join(map(str,sources))+'\nhierarchy -top transport_top\nproc\nflatten\n'
    script+='write_json observe_before.json\ncd transport_top\n'
    script+=''.join(f'connect -nomap -set {dest} {source}\n' for dest,source in bindings())
    script+='cd ..\nwrite_json observe_after.json\nprep -top transport_top\n'
    return (f"[options]\nmode {task['mode']}\ndepth {task['depth']}\ntimeout 300\n\n[engines]\n{task['engine']}\n\n[script]\n"+
        script+'\n[files]\n'+'\n'.join(map(str,[*sources,BASE/'rvfi_macros.vh']))+'\n')


def main():
    OUT.mkdir(parents=True,exist_ok=True);initial={str(p):sha(p) for p in inputs()}
    env=dict(os.environ);env['PATH']=str(TOOLS)+':'+env['PATH']
    def run(task):
        directory=OUT/(task['name']+'_input');directory.mkdir(exist_ok=True)
        for name,text in instrument(task).items():(directory/name).write_text(text)
        cfg=OUT/(task['name']+'.sby');cfg.write_text(config(task));job=cfg.with_suffix('')
        with cfg.with_suffix('.run.log').open('w') as log:
            run=subprocess.run(['sby','-f',cfg],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        model=job/'model'/('design_smt2.smt2' if task['mode']=='prove' else 'design_btor.btor')
        row=dict(task,status=(job/'status').read_text().split()[0],returncode=run.returncode,
            config_sha256=sha(cfg),log_sha256=sha(job/'logfile.txt'),
            sources={str(p):sha(p) for p in directory.glob('*.sv')},
            netlists={p.name:sha(p) for p in sorted((job/'src').glob('*.json'))},
            witnesses={p.name:sha(p) for p in sorted((job/'engine_0').glob('trace*.wit'))})
        if model.exists():row['model_sha256']=sha(model)
        print('M_TRANSPORT',task['name'],row['status'],flush=True);return row
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:rows=list(pool.map(run,tasks()))
    assert initial=={str(p):sha(p) for p in inputs()}
    (OUT/'results.json').write_text(json.dumps(dict(sources=initial,checks=rows),indent=2)+'\n')
    assert all(r['status']==('FAIL' if r['name'] in MUTATIONS else 'PASS') for r in rows)


if __name__=='__main__':main()
