#!/usr/bin/env python3
"""Cross-check frequency regressions and package STA without accepting timing failures."""
import hashlib,json,re,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
BASE=ROOT/'build/rv32_soc/frequency'


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def current(mapping):
    for name,digest in mapping.items():assert sha(Path(name))==digest,name


def main():
    subprocess.run([sys.executable,ROOT/'ip/spi_fast/sim/audit.py'],cwd=ROOT,check=True)
    flash=ROOT/'build/spi_fast/acceptance.json'
    assert json.loads(flash.read_text())['status']=='PASS'
    reports={str(flash):sha(flash)};tests={}
    for profile in ['rtl','vendor','chip','gate']:
        path=BASE/profile/'results.json';record=json.loads(path.read_text());current(record['sources'])
        assert record['profile']==profile and record['status']=='PASS'
        reports[str(path)]=sha(path);tests[profile]={}
        expected={(h,d) for h in [5000,4167,4000,3333] for d in [7000,8100]} if profile!='gate' else {(4000,8100),(3333,8100)}
        for row in record['tests']:
            config=row['configuration'];half=config['half_period_ps'];delay=row['flash_input_delay_ps'];key=(half,delay)
            assert key not in tests[profile] and key in expected
            image=Path(config['image']);assert sha(image)==config['image_sha256']
            cache=json.loads((image.parent/'manifest.json').read_text())
            current(cache['inputs']);assert cache['configuration']==config
            assert sha(image.with_suffix('.elf'))==config['elf_sha256']
            assert sha(image.parent/'muldiv_vectors.h')==config['vectors_sha256']
            assert config['uart_divisor']==round(1e12/(2*half*16*115200))
            assert config['host_uart_bit_cycles']==round(1e12/(2*half*115200))
            assert abs(config['actual_uart_baud']/115200-1)<0.02
            log=BASE/profile/f'{half}_{delay}.log';text=log.read_text();assert sha(log)==row['log_sha256']
            assert re.search(r'SOC_RV32_PASS .*',text)[0]==row['result']
            assert not re.search(r'SOC_RV32_FAIL|Error_Message|Warning_Message|(^|\n)%Error',text)
            counters={k:int(v) for k,v in re.findall(r'(\w+)=(\d+)',row['result'])}
            assert counters==row['counters']
            assert counters['half_period_ps']==half and counters['tclqv_ps']==delay
            assert counters['uart_bit_cycles']==config['host_uart_bit_cycles']
            assert counters['first_uart_cycle']>0 and counters['cycles']>counters['first_uart_cycle']
            tests[profile][key]=row
        assert set(tests[profile])==expected
        if profile=='rtl':
            assert {r['name'] for r in record['negative_controls']}=={'overclock','wrong_uart_clock','late_flash'}
            for row in record['negative_controls']:
                log=BASE/profile/(row['name']+'.log');assert sha(log)==row['log_sha256']
                assert 'SOC_RV32_FAIL' in log.read_text() and re.search(row['detector'],log.read_text())
                if row['name']=='late_flash':
                    delay,half,_=map(int,row['command'][-3:]);assert delay>4*half
    for profile,rows in tests.items():
        for key,row in rows.items():
            reference=tests['rtl'][key]
            assert row['configuration']==reference['configuration']
            actual=dict(row['counters'])
            if profile=='chip':
                # Chip reset release adds exactly two cycles; all bus traffic matches.
                actual['cycles']-=2;actual['first_uart_cycle']-=2
            assert actual==reference['counters'],(profile,key)
    sta_path=ROOT/'build/rv32_chip/frequency/results.json';sta=json.loads(sta_path.read_text())
    current(sta['inputs']);reports[str(sta_path)]=sha(sta_path)
    assert len(sta['views'])==20
    periods={10.:100.,8.333333:120.,8.:125.,6.666667:150.};summary=[]
    for period,mhz in periods.items():
        views=[r for r in sta['views'] if r['period_ns']==period];assert len(views)==5
        assert len({r['corner'] for r in views})==5
        for row in views:
            prefix=sta_path.parent/f'{row["corner"]}_{period:g}'
            assert sha(Path(str(prefix)+'.tcl'))==row['config_sha256']
            assert sha(Path(str(prefix)+'.log'))==row['log_sha256']
            assert row['flash_input_delay_ns']==8.1 and row['unconstrained_audited']
            assert row['rule_violations_raw']==8 and row['rule_violations']==0
            assert len(row['gpio_pad_slew_exceptions'])==8
            assert max(v['transition_ns'] for v in row['gpio_pad_slew_exceptions'])<=250.0
            assert row['closed']==(row['setup_ns']>=0 and row['hold_ns']>=0 and row['rule_violations']==0)
        summary.append({'sys_mhz':mhz,'spi_mhz':mhz/2,'setup_ns':min(r['setup_ns'] for r in views),
                        'hold_ns':min(r['hold_ns'] for r in views),'rule_violations':sum(r['rule_violations'] for r in views),
                        'gpio_pad_transition_limit_ns':5.0,
                        'gpio_pad_max_transition_ns':max(v['transition_ns'] for r in views for v in r['gpio_pad_slew_exceptions']),
                        'gpio_pad_transition_exceptions':8,
                        'prelayout_closed':all(r['closed'] for r in views)})
    assert [r['prelayout_closed'] for r in summary]==[True,True,True,True], 'frequency classification changed; review recommendation'
    record={'status':'PASS','reports':reports,'functional_tests':26,'negative_controls':3,
            'rtl_vendor_gate_equal':True,'chip_two_reset_cycles_only':True,'package_timing':summary,
            'recommended_sys_mhz':125,'exploration_sys_mhz':150,
            'gpio_pad_contract':{'external_load_pf':0.5,'software_settle_ns':250.0,
                                 'default_liberty_transition_limit_ns':5.0,
                                 'raw_gpio_pad_transition_exceptions':8},
            'validator_sha256':sha(Path(__file__)),
            'scope':'Matched function and package timing evidence; 125 MHz development target; 150 MHz has limited pre-layout margin; no physical signoff'}
    (BASE/'acceptance.json').write_text(json.dumps(record,indent=2)+'\n')
    print('FREQUENCY_ACCEPTANCE_PASS functional=26 negative=3 package_closed=100,120,125,150 recommended=125')


if __name__=='__main__':main()
