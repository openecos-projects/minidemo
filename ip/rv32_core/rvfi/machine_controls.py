#!/usr/bin/env python3
"""Reach machine-control cases and replay counterexamples to actual RTL faults."""
import concurrent.futures,json,os,subprocess
from pathlib import Path
import machine
from csr_pipeline import TOOLS
from csr_generate import ROOT,sha,write

OUT=machine.OUT/'controls'
MUTATIONS={
    'negative_ifault':('rv32_core_csr_observed.sv',
        'if (x_ifault) begin x_cause=1; x_tval=x_fault_addr; end',
        'if (x_ifault) begin x_cause=2; x_tval=x_fault_addr; end'),
    'negative_ecall':('rv32_core_csr_observed.sv',
        'else if (x_ecall) begin x_cause=11; end',
        'else if (x_ecall) begin x_cause=8; end'),
    'negative_access':('rv32_core_csr_observed.sv',
        "(m_store ? 32'd7 : 32'd5) : m_cause", "(m_store ? 32'd5 : 32'd7) : m_cause"),
    'negative_irq_priority':('rv32_csr_observed.sv',
        "enabled[11] ? 32'h8000000b : enabled[3] ? 32'h80000003 : 32'h80000007",
        "enabled[3] ? 32'h80000003 : enabled[11] ? 32'h8000000b : 32'h80000007"),
    'negative_vector':('rv32_core_csr_observed.sv',
        "{26'b0,irq_cause[3:0],2'b0}", "{27'b0,irq_cause[3:0],1'b0}"),
    'negative_fencei':('rv32_core_csr_observed.sv',
        '(taken || x_fencei || x_mret)', '(taken || x_mret)'),
}


def covers():
    predicates=[]
    for cause in [1,2,3,4,5,6,7,11]:
        predicates.append(f'trace_valid && !trace_interrupt && trace_trap && trace_cause==32\'d{cause}')
    for mode in [0,1]:
        for cause in [3,7,11]:
            predicates.append(f'irq_fire && csr_live_mtvec[0]==1\'b{mode} && irq_cause==32\'h{0x80000000+cause:08x}')
    for insn in ['0000000f','0000100f','10500073','30200073','00009002']:
        predicates.append(f'trace_valid && !trace_interrupt && trace_insn==32\'h{insn}'+
                          (' && trace_trap' if insn=='00009002' else ' && !trace_trap'))
    predicates += [
        'x_valid && x_ifault && (!machine_encoding || machine_csr_bad)',
        'x_valid && machine_fence && m_valid && m_memory && !m_done',
        'machine_reset_after_retirement && trace_valid && !trace_trap',
        'irq_fire && (&{machine_pending_bits[11],machine_pending_bits[7],machine_pending_bits[3]})',
    ]
    body='''    reg machine_saw_retirement=0,machine_reset_after_retirement=0;
    always @(posedge clk)begin
        if(trace_valid)machine_saw_retirement<=1;
        if(reset && machine_saw_retirement)machine_reset_after_retirement<=1;
        if(formal_initialized && !reset)begin
'''
    body+=''.join('            cover('+p+');\n' for p in predicates)
    return body+'        end\n    end\n',len(predicates)


def prepared(name,base):
    folder=OUT/(name+'_input');folder.mkdir(parents=True,exist_ok=True);files=[]
    for p in base:
        text=p.read_text();original=text
        if name in MUTATIONS and p.name==MUTATIONS[name][0]:
            _,old,new=MUTATIONS[name];assert text.count(old)==1,(name,p);text=text.replace(old,new)
        if name=='covers' and p.name=='rv32_core_csr_observed.sv':
            text=text.replace('endmodule',covers()[0]+'endmodule')
        if p.name=='top.sv':text='\n'.join(l for l in text.splitlines() if 'cover(' not in l)+'\n'
        if text!=original:
            target=folder/p.name;write(target,text);files.append(target)
        else:files.append(p)
    return files


def configuration(name,files,macros):
    mode='cover' if name=='covers' else 'bmc'
    depth=40 if name=='covers' else 24
    return (f'[options]\nmode {mode}\ndepth {depth}\ntimeout 240\n[engines]\nbtor btormc\n[script]\n'
        'read -formal -D SYNTHESIS -D ECOS_RVFI_CHECK '+' '.join(map(str,files))+
        '\nprep -top csr_core_formal\n[files]\n'+'\n'.join(map(str,[*files,macros]))+'\n')


def main():
    base,macros=machine.inputs();OUT.mkdir(parents=True,exist_ok=True)
    sources={str(p):sha(p) for p in [*base,macros,machine.PROPERTIES,Path(machine.__file__),Path(__file__)]}
    env=dict(os.environ,PATH=str(TOOLS)+':'+os.environ['PATH'])
    def run(name):
        files=prepared(name,base);cfg=OUT/(name+'.sby');write(cfg,configuration(name,files,macros))
        with cfg.with_suffix('.run.log').open('w') as log:
            proc=subprocess.run(['sby','-f',cfg],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        job=cfg.with_suffix('');status=(job/'status').read_text().split()[0]
        row=dict(name=name,status=status,returncode=proc.returncode,config_sha256=sha(cfg),
            log_sha256=sha(job/'logfile.txt'),sources={str(p):sha(p) for p in [*files,macros]})
        model=job/'model/design_btor.btor'
        if model.exists():row['model_sha256']=sha(model)
        witnesses=sorted((job/'engine_0').glob('trace*.wit'));row['witnesses']={p.name:sha(p) for p in witnesses}
        if status==('PASS' if name=='covers' else 'FAIL'):
            assert proc.returncode==(0 if name=='covers' else 2)
            assert len(witnesses)==(covers()[1] if name=='covers' else 1),(name,len(witnesses))
            for wit in witnesses:
                replay=subprocess.run([TOOLS/'btorsim','-c',model,wit],capture_output=True,text=True,timeout=60)
                assert replay.returncode==0,(wit,replay.stderr)
        print('MACHINE_CONTROL_WITNESS',name,status,flush=True)
        return row
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        rows=list(pool.map(run,['covers',*MUTATIONS]))
    assert sources=={n:sha(Path(n)) for n in sources}
    (OUT/'results.json').write_text(json.dumps(dict(sources=sources,checks=rows),indent=2)+'\n')
    assert all(r['status']==('PASS' if r['name']=='covers' else 'FAIL') for r in rows)


if __name__=='__main__':main()
