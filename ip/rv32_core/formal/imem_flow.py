#!/usr/bin/env python3
"""Prove the unchanged RVFI instruction bus/data-fault checks by induction."""
import concurrent.futures
import json
import os
from pathlib import Path
import subprocess
from register_flow import ROOT,RTL,RVFI,BASE,CHECKED,TOOLS,CUT,sha

OUT=ROOT/'build/rv32_core/formal_imem_flow'
PROPERTIES=Path(__file__).parent
CONFIGS=ROOT/'build/rv32_core/rvfi_formal/cores/ecos/checks'
PARTS=[('rv32_fetch.sv','fetch','wrapper.u_core.u_core.fetch'),
    ('rv32_align.sv','align','wrapper.u_core.u_core.aligner'),
    ('rv32_core.sv','core','wrapper.u_core.u_core'),
    ('formal_wrapper.sv','bus','wrapper')]
MUTATIONS={
    'negative_fetch':(False,'rv32_fetch.sv','queue_data[entry]<=rsp_data;',"queue_data[entry]<=rsp_data ^ 32'b1;"),
    'negative_cross':(False,'rv32_align.sv','{words[1][15:0],first_half}','{words[0][15:0],first_half}'),
    'negative_fault':(True,'rv32_align.sv','errors[0] || (crossing && errors[1])','errors[0]'),
    'negative_retire':(False,'rv32_core.sv','trace_insn<=m_raw;',"trace_insn<=m_raw ^ 32'b1;"),
    'negative_adapter':(True,'rv32_rvfi.sv',"instruction_fault ? 32'b0 : trace_insn",'trace_insn'),
}


def canonical(fault):return 'bus_imem_fault_ch0' if fault else 'bus_imem_ch0'
def source(name):return (RTL if name not in ['formal_wrapper.sv','rv32_rvfi.sv'] else RVFI)/name
def inputs():
    return [*sorted(RTL.glob('*.sv')),RVFI/'rv32_rvfi.sv',RVFI/'formal_wrapper.sv',CHECKED,
        *[BASE/n for n in ['rvfi_macros.vh','rvfi_channel.sv','rvfi_testbench.sv',
            'rvfi_bus_imem_check.sv','rvfi_bus_imem_fault_check.sv']],
        *[CONFIGS/(canonical(f)+'.sby') for f in [False,True]],
        *[PROPERTIES/('imem_flow_'+p+'.svh') for p in ['common','fetch','align','core','bus','adapter']],
        Path(__file__).resolve(),PROPERTIES/'register_flow.py']


def tasks():
    return [dict(name=name+suffix,fault=fault,mode=mode,depth=8 if mode=='prove' else 32,
        engine='smtbmc bitwuzla' if mode=='prove' else 'btor btormc')
        for name,fault in [('data',False),('fault',True)] for suffix,mode in [('_prove','prove'),('_covers','cover')]]+[
        dict(name=name,fault=values[0],mode='bmc',depth=28,engine='btor btormc') for name,values in MUTATIONS.items()]


def bindings(fault):
    pairs=[]
    for _,_,prefix in PARTS:
        pairs.append((prefix+'.formal_addr','checker_inst.imem_addr'))
        pairs.append((prefix+('.formal_prev32' if fault else '.formal_data'),
                      'checker_inst.'+('imem_prev_32bit' if fault else 'imem_data')))
    return pairs+[
        ('wrapper.formal_fetch_pending','wrapper.u_core.u_core.fetch.pending'),
        ('wrapper.formal_fetch_pc','wrapper.u_core.u_core.fetch.pending_pc'),
        ('wrapper.u_core.u_core.fetch.formal_expected','wrapper.u_core.u_core.aligner.formal_next_word'),
        ('wrapper.u_core.u_core.aligner.formal_word_pc','wrapper.u_core.u_core.word_pc')]


def instrument(task):
    fault=task['fault'];files={}
    common=(PROPERTIES/'imem_flow_common.svh').read_text()
    common=common.replace('FORMAL_DATA_DECL',"wire [15:0] formal_data=0;" if fault else 'wire [15:0] formal_data;')
    common=common.replace('FORMAL_PREV_DECL','wire formal_prev32;' if fault else 'wire formal_prev32=0;')
    for filename,part,_ in PARTS:
        original=source(filename).read_text()
        if task['name'] in MUTATIONS:
            _,target,before,after=MUTATIONS[task['name']]
            if filename==target:
                assert original.count(before)==1;original=original.replace(before,after)
        extra=f"    localparam FORMAL_FAULT={int(fault)};\n"+common+(PROPERTIES/('imem_flow_'+part+'.svh')).read_text()+'\n'
        assert original.count('endmodule')==1
        files[filename]=original.replace('endmodule',extra+'endmodule')
        assert files[filename].replace(extra,'',1)==original
    adapter=source('rv32_rvfi.sv').read_text()
    if task['name']=='negative_adapter':
        _,name,before,after=MUTATIONS[task['name']];assert adapter.count(before)==1
        adapter=adapter.replace(before,after)
    extra=(PROPERTIES/'imem_flow_adapter.svh').read_text()+'\n'
    assert adapter.count('endmodule')==1
    files['rv32_rvfi.sv']=adapter.replace('endmodule',extra+'endmodule')
    assert files['rv32_rvfi.sv'].replace(extra,'',1)==adapter
    return files


def config(task):
    directory=OUT/(task['name']+'_input');original=(CONFIGS/(canonical(task['fault'])+'.sby')).read_text()
    # Keep the stock files, checker, all assumptions, RESET_CYCLES=1 and
    # CHECK_CYCLE=24. The induction depth is unrelated to that check point.
    text=original.replace('mode bmc',f"mode {task['mode']}").replace('depth 25',f"depth {task['depth']}")
    text=text.replace('expect pass\n','').replace('btor btormc\n',task['engine']+'\n')
    for name in instrument(task):text=text.replace(str(source(name)),str(directory/name))
    connect='hierarchy -top rvfi_testbench\nproc\nflatten\nwrite_json observe_before.json\ncd rvfi_testbench\n'
    connect+=''.join(f'connect -nomap -set {dest} {src}\n' for dest,src in bindings(task['fault']))
    connect+='cd ..\nwrite_json observe_after.json\n'
    text=text.replace('prep -flatten',connect+'prep -flatten')
    text=text.replace('chformal -early\n','chformal -early\nwrite_json original.json\n'
        +f'select -assert-count 1 rvfi_testbench/w:{CUT}\ncutpoint rvfi_testbench/w:{CUT}\nwrite_json abstract.json\n')
    # Copy every source into SBY's snapshot, including files named by absolute
    # read paths. This makes the audit independent of later working-tree edits.
    files=[directory/p.name if p.name in instrument(task) else p for p in sorted(RTL.glob('*.sv'))]
    files+=[directory/p.name if p.name in instrument(task) else p for p in [RVFI/'rv32_rvfi.sv',CHECKED,RVFI/'formal_wrapper.sv']]
    text=text.replace('[files]\n','[files]\n'+'\n'.join(map(str,files))+'\n')
    return text


def main():
    OUT.mkdir(parents=True,exist_ok=True);initial={str(p):sha(p) for p in inputs()}
    env=dict(os.environ);env['PATH']=str(TOOLS)+':'+env['PATH']
    def run(task):
        directory=OUT/(task['name']+'_input');directory.mkdir(exist_ok=True)
        for name,text in instrument(task).items():(directory/name).write_text(text)
        cfg=OUT/(task['name']+'.sby');cfg.write_text(config(task));job=cfg.with_suffix('')
        with cfg.with_suffix('.run.log').open('w') as log:
            run=subprocess.run(['sby','-f',cfg],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        row=dict(task,status=(job/'status').read_text().split()[0],returncode=run.returncode,
            config_sha256=sha(cfg),log_sha256=sha(job/'logfile.txt'),
            sources={str(p):sha(p) for p in directory.glob('*.sv')},
            netlists={p.name:sha(p) for p in sorted((job/'src').glob('*.json'))},
            witnesses={p.name:sha(p) for p in sorted((job/'engine_0').glob('trace*.wit'))})
        model=job/'model'/('design_smt2.smt2' if task['mode']=='prove' else 'design_btor.btor')
        if model.exists():row['model_sha256']=sha(model)
        print('IMEM_FLOW',task['name'],row['status'],flush=True);return row
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:rows=list(pool.map(run,tasks()))
    assert initial=={str(p):sha(p) for p in inputs()}
    (OUT/'results.json').write_text(json.dumps(dict(sources=initial,checks=rows),indent=2)+'\n')
    # One stock fault cover describes an instruction access on the data-only
    # channel. Keep it intact; imem_audit proves its BTOR term constant false
    # and requires raw witnesses for every remaining cover before acceptance.
    assert all(r['status']==('FAIL' if r['name'] in MUTATIONS or r['name']=='fault_covers' else 'PASS') for r in rows)


if __name__=='__main__':main()
