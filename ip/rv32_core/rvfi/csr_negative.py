#!/usr/bin/env python3
"""Require independent CSR monitor failures for four broken observation paths."""
import concurrent.futures
import json
from pathlib import Path
import resource
import subprocess
from csr_generate import ROOT,OUT,sha,write
from csr_run import inputs

MUTATIONS={
    'late_counter_read':('csr_pre_mcycle<=csr_select_mcycle ? csr_ex_mcycle : csr_live_mcycle;',
                         'csr_pre_mcycle<=csr_live_mcycle;'),
    'wrong_half_mask':("csr_select_mcycle && csr_explicit_write) ? (m_insn[27] ? 64'hffffffff00000000 : 64'h00000000ffffffff)",
                        "csr_select_mcycle && csr_explicit_write) ? (m_insn[27] ? 64'h00000000ffffffff : 64'hffffffff00000000)"),
    'missing_trap_write':("csr_mask_mstatus<=(trap_fire || (m_fire && m_mret && !m_exception))",
                           "csr_mask_mstatus<=((m_fire && m_mret && !m_exception))"),
    'wrong_warl_value':('assign rvfi_csr_mtvec_wdata=(csr_live_mtvec&csr_mask_mtvec) | (csr_pre_mtvec&~csr_mask_mtvec);',
                        "assign rvfi_csr_mtvec_wdata=((csr_live_mtvec&csr_mask_mtvec) | (csr_pre_mtvec&~csr_mask_mtvec)) ^ (csr_mask_mtvec & 32'h2);")}


def main():
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    initial=inputs();manifest=json.loads((OUT/'arch/build_manifest.json').read_text())
    assert manifest['inputs']==initial
    original=OUT/'rv32_core_csr_observed.sv';text=original.read_text()
    stress=OUT/'stress';reference=json.loads((stress/'results.json').read_text())
    assert reference['inputs']==initial
    symbols=subprocess.check_output([ROOT/'build/gcc15/bin/riscv-none-elf-nm',stress/'stress.elf'],text=True)
    tohost=next(int(line.split()[0],16) for line in symbols.splitlines() if line.endswith(' tohost'))
    def run(item):
        name,(before,after)=item;assert text.count(before)==1
        base=OUT/'negative'/name;base.mkdir(parents=True,exist_ok=True)
        source=base/original.name;write(source,text.replace(before,after))
        command=manifest['command'].copy()
        command[command.index(str(original))]=str(source)
        command[command.index('--Mdir')+1]=str(base)
        with (base/'build.log').open('w') as log:
            result=subprocess.run(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
        assert result.returncode==0,(base/'build.log').read_text()[-5000:]
        execute=[base/'Vrv32_core',stress/'stress.bin',hex(tohost),'614861','0']
        result=subprocess.run(execute,cwd=ROOT,text=True,capture_output=True,timeout=60)
        log=result.stdout+result.stderr;write(base/'test.log',log)
        assert result.returncode!=0 and 'Assertion failed' in log and 'rv32_csr_check.sv' in log,log[-4000:]
        assert 'ACT_PASS' not in log
        print('CSR_NEGATIVE_CAUGHT',name,flush=True)
        return dict(name=name,returncode=result.returncode,source_sha256=sha(source),
            binary_sha256=sha(base/'Vrv32_core'),log_sha256=sha(base/'test.log'),command=command)
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:checks=list(pool.map(run,MUTATIONS.items()))
    assert initial==inputs()
    report=dict(status='PASS',inputs=initial,script_sha256=sha(Path(__file__)),checks=checks,
        stress_report_sha256=sha(stress/'results.json'),scope='Four isolated observation errors; actual production core/bank unchanged')
    (OUT/'negative/results.json').write_text(json.dumps(report,indent=2)+'\n')


if __name__=='__main__':main()
