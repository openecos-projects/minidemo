#!/usr/bin/env python3
"""Source-bound acceptance for GPIO/PINMUX and its SoC/chip integration."""
import hashlib,json,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'tools'))

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def current(mapping):
    for name,digest in mapping.items():
        path=Path(name);path=path if path.is_absolute() else ROOT/path
        assert sha(path)==digest,name

def main():
    reports={}
    def report(name):
        path=ROOT/name;reports[name]=sha(path);return json.loads(path.read_text())
    subprocess.run([sys.executable,'ip/gpio/sim/audit.py'],cwd=ROOT,check=True)
    gpio=report('build/gpio/acceptance.json');assert gpio['status']=='PASS_GPIO'
    ppa=gpio['ppa'];assert ppa['optimized']['estimated_setup_period_ns']<ppa['legacy']['estimated_setup_period_ns']
    for block in ['mmio','pads']:
        d=report(f'build/gpio/{block}/results.json');current(d['sources']);current(d['runner_inputs'])
        assert d['result']=='PASS'
    assert 'GPIO_MMIO_PASS requests=36021' in report('build/gpio/mmio/results.json')['log']
    assert 'GPIO_PAD_EQUIVALENCE_PASS 32' in report('build/gpio/pads/results.json')['log']

    for ip,expected in [('plic','PLIC_MMIO_PASS requests=40009'),('i2c','I2C_MMIO_PASS requests=24681')]:
        d=report(f'build/{ip}/mmio/results.json');current(d['sources']);current(d['runner_inputs'])
        assert d['result']=='PASS' and expected in d['log']
    for ip in ['plic','i2c']:
        subprocess.run([sys.executable,f'ip/{ip}/sim/audit.py'],cwd=ROOT,check=True)
        assert report(f'build/{ip}/acceptance.json')['status'] in (f'PASS_{ip.upper()}',f'PASS')

    soc_manifest=report('build/rv32_soc/eval/sta_manifest.json')
    current(soc_manifest['synthesis']['sources'])
    assert sha(ROOT/'build/rv32_soc/eval/soc.v')==soc_manifest['netlist_sha256']
    assert sha(ROOT/'backend/rv32/sta.sdc')==soc_manifest['constraints_sha256']
    soc_rows=report('build/rv32_soc/eval/sta_results.json')
    assert len(soc_rows)==15 and all(r['setup_ns']>=0 and r['hold_ns']>=0.025 and
        r['rule_violations']==0 and r['unconstrained_audited'] for r in soc_rows)

    chip=report('build/rv32_chip/eval/manifest.json')
    assert chip['soc_sta']==soc_manifest and chip['io_count']==19 and chip['sram_count']==32
    current(chip['inputs']);assert chip['pad_configuration_audited']
    assert sha(ROOT/'build/rv32_chip/eval/chip.v')==chip['netlist_sha256']
    chip_sta=report('build/rv32_chip/eval/sta_results.json')
    assert len(chip_sta['views'])==5 and chip_sta['synthesis']==chip
    assert chip_sta['runner_sha256']==sha(ROOT/'sim/rv32/chip_sta.py')
    assert sha(ROOT/'backend/rv32/chip_sta.sdc')==chip_sta['constraints_sha256']
    for row in chip_sta['views']:
        assert row['setup_ns']>=0 and row['hold_ns']>=0.025 and row['unconstrained_audited']
        assert row['rule_violations']==0 and row['rule_violations_raw']==8
        assert {v['pin'] for v in row['gpio_pad_slew_exceptions']}=={
            f'gpio_pads[{pin}].u_gpio_pad.u_pad/PAD' for pin in range(8)}
        assert all(v['limit_ns']==5.0 and v['transition_ns']<=250.0 for v in row['gpio_pad_slew_exceptions'])

    sweep=report('build/rv32_chip/frequency/results.json');current(sweep['inputs'])
    assert len(sweep['views'])==20
    for row in sweep['views']:
        prefix=ROOT/'build/rv32_chip/frequency'/f"{row['corner']}_{row['period_ns']:g}"
        assert sha(Path(str(prefix)+'.tcl'))==row['config_sha256']
        assert sha(Path(str(prefix)+'.log'))==row['log_sha256']
        assert row['closed'] and row['setup_ns']>=0 and row['hold_ns']>=0
        assert row['rule_violations']==0 and row['rule_violations_raw']==8
        assert max(v['transition_ns'] for v in row['gpio_pad_slew_exceptions'])<=250.0

    gate=report('build/rv32_soc/gate/build_manifest.json');current(gate['sources'])
    assert gate['sta_manifest']==soc_manifest
    assert sha(ROOT/'build/rv32_soc/gate/obj/Vrv32_soc')==gate['binary_sha256']
    for profile in ['rtl','vendor','chip','gate']:
        d=report(f'build/rv32_soc/frequency/{profile}/results.json');current(d['sources'])
        assert d['status']=='PASS' and len(d['tests'])==(2 if profile=='gate' else 8)
        assert all('GPIO and IRQ PASS' in (ROOT/'build/rv32_soc/frequency'/profile/
            f"{r['configuration']['half_period_ps']}_{r['flash_input_delay_ps']}.log").read_text() for r in d['tests'])
    subprocess.run([sys.executable,'sim/rv32/frequency_audit.py'],cwd=ROOT,check=True)
    assert report('build/rv32_soc/frequency/acceptance.json')['status']=='PASS'

    subprocess.run([sys.executable,'sim/rv32/peripheral_audit.py'],cwd=ROOT,check=True)
    periph=report('build/rv32_soc/peripheral_acceptance.json');assert periph['status']=='PASS'
    for profile in ['timer_test','timer_gate']:
        d=report(f'build/rv32_soc/{profile}/results.json');current(d['sources']);current(d['models'])
        assert 'TIMER_BUS_PASS' in d['result']
    formal=report('build/rv32_soc/peripheral_formal/results.json');current(formal['sources']);current(formal['generated'])
    assert {r['status'] for r in formal['checks']}=={'PASS'}

    binary=ROOT/'build/rv32_soc/gate/obj/Vrv32_soc'
    gate_logs=[]
    for delay in (6000,7000):
        path=ROOT/f'build/gpio/gate_{delay}.log'
        subprocess.run([str(binary),str(ROOT/'build/rv32_soc/firmware.bin'),str(delay)],cwd=ROOT,
                       check=True,stdout=path.open('w'),stderr=subprocess.STDOUT)
        assert 'GPIO PINMUX PASS' in path.read_text() and 'SOC_RV32_PASS' in path.read_text()
        gate_logs.append(path)
    reports.update({str(p.relative_to(ROOT)):sha(p) for p in gate_logs})
    result={'status':'PASS_GPIO_SOC','reports':reports,'gpio_ppa':ppa,
        'soc_views':len(soc_rows),'chip_views':len(chip_sta['views']),'chip_frequency_views':len(sweep['views']),
        'gpio_package_slew':{'library_limit_ns':5.0,'allowed_software_timed_settle_ns':250.0,
                             'max_observed_ns':max(v['transition_ns'] for r in chip_sta['views'] for v in r['gpio_pad_slew_exceptions']),
                             'external_load_pf':0.5,'eight_explicit_io_exceptions':True},
        'io_count':19,'sram_macros':32,'validator_sha256':sha(__file__),
        'scope':'GPIO/PINMUX behavior, pad model, PLIC/I2C/GPIO MMIO, SoC RTL/SRAM/gate regressions and five-corner pre-layout STA; no routed CTS/SPEF/SDF signoff'}
    out=ROOT/'build/gpio/soc_acceptance.json';out.write_text(json.dumps(result,indent=2)+'\n')
    print('GPIO_SOC_ACCEPTANCE_PASS',json.dumps({k:result[k] for k in ['gpio_ppa','soc_views','chip_views','chip_frequency_views','gpio_package_slew']}))

if __name__=='__main__':main()
