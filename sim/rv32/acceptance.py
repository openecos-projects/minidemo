#!/usr/bin/env python3
"""Reproducible development acceptance; physical/full-ISA signoff stays explicit."""
import argparse,hashlib,json,re,subprocess,sys
from pathlib import Path
from chip_sta import IOVIEWS
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'ip/rv32_core/sim'))
from build_manifest import validate

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text())
def current(mapping):
    for name,digest in mapping.items():assert sha(ROOT/name)==digest,name

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--allow-incomplete-rvfi',action='store_true',help='report unfinished formal obligations without treating them as passes')
    args=parser.parse_args();reports={}
    commands=[['ip/i2c/sim/audit.py'],['ip/rv32_core/formal/fetch_audit.py'],['ip/rv32_core/formal/csr_audit.py'],['ip/rv32_core/formal/datapath_audit.py'],
              ['ip/rv32_core/formal/booth_audit.py'],
              ['ip/rv32_core/formal/srt_audit.py'],
              ['ip/rv32_core/formal/m_transport_audit.py'],
              ['ip/rv32_core/formal/m_isa_boundary_audit.py'],
              ['ip/rv32_core/formal/booth_conservation.py'],
              ['ip/rv32_core/formal/audit.py'],['sim/rv32/peripheral_audit.py'],['sim/rv32/frequency_audit.py'],
              ['ip/rv32_core/archtest/privileged.py','audit'],
              ['ip/rv32_core/rvfi/machine_audit.py'],
              ['ip/rv32_core/rvfi/csr_audit.py']+(['--allow-incomplete'] if args.allow_incomplete_rvfi else []),
              ['ip/rv32_core/rvfi/audit.py']+(['--allow-incomplete'] if args.allow_incomplete_rvfi else [])]
    def report(relative):
        p=ROOT/relative;reports[str(p)]=sha(p);return read(p)
    for profile in ['core','arch','core_gate','arch_gate','core_rvfi','arch_rvfi']:validate(profile)
    core=report('build/rv32_core/results.json');gate=report('build/rv32_core/core_gate/results.json')
    current(core['sources']);current(gate['sources'])
    assert len(core['tests'])==len(gate['tests'])==100 and core['tests']==gate['tests']
    arch=report('build/rv32_core/arch/results.json');mapped=report('build/rv32_core/arch_gate/results.json')
    current(arch['sources']);current(mapped['sources'])
    assert len(arch['tests'])==len(mapped['tests'])==160
    for a,b in zip(arch['tests'],mapped['tests']):
        assert (a['test'],a['waits'],a['elf_sha256'])==(b['test'],b['waits'],b['elf_sha256'])
        assert a['result'].split(' cycles=')[1]==b['result'].split(' cycles=')[1]
    for task in ['protocol','sequence']:
        p=ROOT/'build/rv32_core'/('formal_fetch_'+task)
        assert (p/'status').read_text().split()[0]=='PASS'
        assert sha(p/'src/rv32_fetch.sv')==sha(ROOT/'ip/rv32_core/rtl/rv32_fetch.sv')
        assert sha(p/'src/fetch_formal.sv')==sha(ROOT/'ip/rv32_core/formal/fetch_formal.sv')
        reports[str(p/'logfile.txt')]=sha(p/'logfile.txt')
    arithmetic=report('build/rv32_core/muldiv_gate/manifest.json');current(arithmetic['inputs']);assert arithmetic['status']=='PASS'
    ppa=report('build/rv32_core/eval/results.json');current(ppa['sources'])
    assert len(ppa['views'])==7 and all(r['setup_ns']>=0 and r['hold_ns']>=0 and r['rule_violations']==0 and r['unconstrained_audited'] for r in ppa['views'])
    tuned=report('build/rv32_core/tuned/results.json');current(tuned['inputs'])
    assert tuned['reference']==ppa and tuned['boolean_equivalence']=='PASS' and tuned['all_cell_connections_unchanged']
    assert sha(ROOT/'build/rv32_core/tuned/accepted/netlist.v')==tuned['netlist_sha256']
    assert sha(ROOT/'build/rv32_core/tuned/cells_equal.sv')==tuned['proof_sha256']
    assert sha(ROOT/'build/rv32_core/tuned/cells_equal.log')==tuned['proof_log_sha256']
    assert 'SUCCESS' in (ROOT/'build/rv32_core/tuned/cells_equal.log').read_text()
    assert len(tuned['accepted']['views'])==7 and all(r['setup_ns']>=0 and r['hold_ns']>=0 and r['rule_violations']==0 for r in tuned['accepted']['views'])
    soc=report('build/rv32_soc/eval/sta_manifest.json');current(soc['synthesis']['sources'])
    assert sha(ROOT/'build/rv32_soc/eval/soc.v')==soc['netlist_sha256']
    assert sha(ROOT/'backend/rv32/sta.sdc')==soc['constraints_sha256']
    views=report('build/rv32_soc/eval/sta_results.json')
    assert len(views)==15 and all(r['setup_ns']>=0 and r['hold_ns']>=0 and r['rule_violations']==0 and r['unconstrained_audited'] for r in views)
    chip=report('build/rv32_chip/eval/sta_results.json');assert chip['synthesis']['soc_sta']==soc;current(chip['synthesis']['inputs'])
    assert sha(ROOT/'build/rv32_chip/eval/chip.v')==chip['synthesis']['netlist_sha256']
    assert sha(ROOT/'backend/rv32/chip_sta.sdc')==chip['constraints_sha256']
    assert len(chip['views'])==len(IOVIEWS) and all(r['setup_ns']>=0 and r['hold_ns']>=0 and r['rule_violations']==0 and r['unconstrained_audited'] for r in chip['views'])
    socgate=report('build/rv32_soc/gate/results.json');current(socgate['sources']);assert socgate['sta_manifest']==soc
    assert sha(ROOT/'build/rv32_soc/firmware.bin')==socgate['firmware_sha256']
    for delay,log in zip([6000,7000],socgate['results']):
        assert f'tclqv_ps={delay}' in log and 'SOC_RV32_PASS ' in log and 'RV32IMC PASS' in log
        assert not re.search(r'Error_Message|Warning_Message|SOC_RV32_FAIL',log)
    for command in commands:subprocess.run([sys.executable,*command],cwd=ROOT,check=True)
    rvfi=report('build/rv32_core/rvfi/acceptance.json');assert rvfi['simulation']=='PASS' and not rvfi['formal_failures']
    m_extension=report('build/rv32_core/m_extension_acceptance.json');assert m_extension['status']=='PASS_M_EXTENSION' and m_extension['full_core_m_closed']
    csr_rvfi=report('build/rv32_core/rvfi_csr/acceptance.json');assert csr_rvfi['status']=='PASS_DEVELOPMENT'
    privileged=report('build/rv32_core/privileged/acceptance.json');assert privileged['status']=='PASS'
    machine_control=report('build/rv32_core/machine_formal/acceptance.json');assert machine_control['status']=='PASS'
    for relative in ['build/rv32_core/fetch_acceptance.json','build/rv32_core/csr_acceptance.json','build/rv32_core/datapath_acceptance.json',
                     'build/rv32_core/booth_math_acceptance.json',
                     'build/rv32_core/srt_math_acceptance.json',
                     'build/rv32_core/m_transport_acceptance.json',
                     'build/rv32_core/m_isa_boundary_acceptance.json',
                     'build/rv32_core/formal_booth_conservation/results.json',
                     'build/rv32_core/register_flow_acceptance.json',
                     'build/rv32_core/imem_flow_acceptance.json',
                     'build/rv32_core/arithmetic_protocol_acceptance.json','build/rv32_soc/peripheral_acceptance.json',
                     'build/rv32_soc/frequency/acceptance.json','build/spi_fast/acceptance.json','build/i2c/acceptance.json']:
        report(relative)
    statistics={}
    for name,path in [('core','build/rv32_core/tuned/accepted/stats.json'),('soc','build/rv32_soc/eval/repaired_stats.json'),('chip','build/rv32_chip/eval/buffered_stats.json')]:
        d=report(path)['design'];statistics[name]=dict(area_um2=d['area'],physical_cells=d['num_cells']-d['num_cells_by_type'].get('$scopeinfo',0))
    result=dict(status='PASS_DEVELOPMENT',sources=core['sources'],reports=reports,validator_sha256=sha(Path(__file__)),
        spike_tests_per_layer=100,act4_tests_per_layer=160,privileged_tests_per_layer=80,
        privileged=privileged,machine_control=machine_control,rtl_gate_rvfi_results_identical=True,
        core_period_ns=tuned['accepted']['period_ns'],area=statistics,rvfi_summary=rvfi['formal_summary'],
        rvfi_incomplete=rvfi['formal_incomplete'],csr_rvfi=csr_rvfi,m_extension=m_extension,
        not_completed=(['complete CSR retirement formal proof'] if csr_rvfi['core_formal_pending'] else [])+['complete privileged ISA certification',
        'all-instruction full-core induction','physical P&R/CTS/SPEF/SDF/OCV signoff',
        'DFT/ATPG/SRAM MBIST','CDC/RDC signoff','PG/ESD/DRC/LVS/IR/EM'])
    (ROOT/'build/rv32_core/acceptance.json').write_text(json.dumps(result,indent=2)+'\n')
    print('RV32_DEVELOPMENT_ACCEPTANCE_PASS RVFI_UNFINISHED=',len(rvfi['formal_incomplete']),
          'CSR_FORMAL_UNFINISHED=',len(csr_rvfi['core_formal_pending']))
if __name__=='__main__':main()
