#!/usr/bin/env python3
"""Scope-limited acceptance for I2C integration; does not re-credit CPU proofs."""
import hashlib,json,re,subprocess,sys
from pathlib import Path
from chip_sta import IOVIEWS
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'tools'))
from project_env import formal_bin

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def current(values):
    for name,digest in values.items():assert sha(ROOT/name)==digest,name

def main():
    reports={}
    def report(name):
        p=ROOT/name;reports[name]=sha(p);return json.loads(p.read_text())
    subprocess.run([sys.executable,'ip/i2c/sim/audit.py'],cwd=ROOT,check=True)
    assert report('build/i2c/acceptance.json')['status']=='PASS_I2C'
    subprocess.run([sys.executable,'sim/rv32/peripheral_audit.py'],cwd=ROOT,check=True)
    assert report('build/rv32_soc/peripheral_acceptance.json')['status']=='PASS'
    soc=report('build/rv32_soc/eval/sta_manifest.json');current(soc['synthesis']['sources'])
    assert sha(ROOT/'build/rv32_soc/eval/soc.v')==soc['netlist_sha256']
    assert sha(ROOT/'backend/rv32/sta.sdc')==soc['constraints_sha256']
    views=report('build/rv32_soc/eval/sta_results.json')
    assert len(views)==15 and all(r['setup_ns']>=0 and r['hold_ns']>=0.025 and r['rule_violations']==0 and r['unconstrained_audited'] for r in views)
    chip=report('build/rv32_chip/eval/sta_results.json')
    assert chip['synthesis']['soc_sta']==soc;current(chip['synthesis']['inputs'])
    assert chip['synthesis']['io_count']==11 and chip['synthesis']['sram_count']==32
    assert sha(ROOT/'build/rv32_chip/eval/chip.v')==chip['synthesis']['netlist_sha256']
    assert sha(ROOT/'backend/rv32/chip_sta.sdc')==chip['constraints_sha256']
    sweep=report('build/rv32_chip/frequency/results.json');current(sweep['inputs'])
    assert len(sweep['views'])==4*len(IOVIEWS) and all(r['closed'] and r['unconstrained_audited'] for r in sweep['views'])
    for r in sweep['views']:
        p=ROOT/'build/rv32_chip/frequency'/f"{r['corner']}_{r['period_ns']:g}.tcl"
        assert sha(p)==r['config_sha256'] and sha(p.with_suffix('.log'))==r['log_sha256']
    gate=report('build/rv32_soc/gate/results.json');current(gate['sources']);assert gate['sta_manifest']==soc
    build=report('build/rv32_soc/gate/build_manifest.json')
    assert build['sta_manifest']==soc and build['sources']==gate['sources']
    assert sha(ROOT/'build/rv32_soc/gate/obj/Vrv32_soc')==build['binary_sha256']
    assert sha(ROOT/'build/rv32_soc/firmware.bin')==gate['firmware_sha256']
    assert len(gate['results'])==2 and all('I2C read/write and IRQ PASS' in r and 'SOC_RV32_PASS' in r for r in gate['results'])
    matrix={}
    for profile in ['rtl','vendor','chip','gate']:
        d=report(f'build/rv32_soc/frequency/{profile}/results.json');current(d['sources']);assert d['status']=='PASS'
        rows={(r['configuration']['half_period_ps'],r['flash_input_delay_ps']):r for r in d['tests']}
        assert {(h,t) for h in [5000,4000] for t in [7000,8100]}<=rows.keys()
        for key,row in rows.items():
            log=ROOT/'build/rv32_soc/frequency'/profile/f'{key[0]}_{key[1]}.log'
            assert sha(log)==row['log_sha256']
            text=log.read_text();assert 'I2C read/write and IRQ PASS' in text and 'SOC_RV32_PASS' in text
            assert not re.search('SOC_RV32_FAIL|Error_Message|Warning_Message',text)
            config=row['configuration'];assert sha(Path(config['image']))==config['image_sha256']
        if profile=='rtl':
            assert {n['name'] for n in d['negative_controls']}=={'overclock','wrong_uart_clock','late_flash'}
            for n in d['negative_controls']:
                p=ROOT/'build/rv32_soc/frequency/rtl'/(n['name']+'.log')
                assert sha(p)==n['log_sha256'] and re.search(n['detector'],p.read_text())
        matrix[profile]=rows
    for key in matrix['rtl']:
        if not all(key in m for m in matrix.values()):continue
        ref=matrix['rtl'][key]
        for profile in ['vendor','gate']:
            assert matrix[profile][key]['counters']==ref['counters']
            assert matrix[profile][key]['configuration']==ref['configuration']
        chip_counts=dict(matrix['chip'][key]['counters'])
        for n in ['cycles','first_uart_cycle']:chip_counts[n]-=2
        assert chip_counts==ref['counters']
    timer=report('build/rv32_soc/timer_test/results.json');current(timer['sources'])
    assert 'TIMER_BUS_PASS' in timer['result']
    timer_gate=report('build/rv32_soc/timer_gate/results.json');current(timer_gate['sources']);current(timer_gate['models'])
    assert timer_gate['result']==timer['result']
    for name,d in [('timer_test',timer),('timer_gate',timer_gate)]:
        assert sha(ROOT/'build/rv32_soc'/name/'obj/Vrv32_peripherals')==d['binary_sha256']
        assert (ROOT/'build/rv32_soc'/name/'test.log').read_text().strip()==d['result']
    formal=report('build/rv32_soc/peripheral_formal/results.json')
    current(formal['sources']);current(formal['generated'])
    assert {r['mode'] for r in formal['checks']}=={'prove','cover'}
    for row in formal['checks']:
        assert row['status']=='PASS' and row['returncode']==0
        base=ROOT/'build/rv32_soc/peripheral_formal'/row['mode']
        assert (base/'status').read_text().split()[0]=='PASS'
        assert sha(base.with_suffix('.sby'))==row['config_sha256']
        model=base/('model/design_smt2.smt2' if row['mode']=='prove' else 'model/design_btor.btor')
        assert sha(model)==row['model_sha256']
        if row['mode']=='prove':
            text=(base/'logfile.txt').read_text();assert 'returned pass for basecase' in text and 'returned pass for induction' in text
        else:
            witnesses=list((base/'engine_0').glob('trace*.wit'))
            assert len(witnesses)==len(row['witnesses'])==4
            assert {sha(p) for p in witnesses}=={w['sha256'] for w in row['witnesses']}
            for p in witnesses:
                subprocess.run([str(Path(formal_bin())/'btorsim'),'-c',str(model),str(p)],check=True,capture_output=True,timeout=60)
    statistics={}
    for name,relative in [('soc','build/rv32_soc/eval/repaired_stats.json'),('chip','build/rv32_chip/eval/buffered_stats.json')]:
        d=report(relative)['design'];statistics[name]=dict(area_um2=d['area'],cells=d['num_cells']-d['num_cells_by_type'].get('$scopeinfo',0))
    result=dict(status='PASS_I2C_SOC',reports=reports,validator_sha256=sha(Path(__file__)),statistics=statistics,
        scope='I2C IP, MMIO, peripheral control, 100/125 MHz four-model system regression and multi-corner pre-layout STA.',
        exclusions=['CPU complete historical formal chain not rerun','physical timing/electrical signoff','SDF for standard cells and IO'])
    (ROOT/'build/i2c/soc_acceptance.json').write_text(json.dumps(result,indent=2)+'\n')
    print('I2C_SOC_ACCEPTANCE_PASS',json.dumps(statistics))

if __name__=='__main__':main()
