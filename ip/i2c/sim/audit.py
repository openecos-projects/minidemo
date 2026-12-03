#!/usr/bin/env python3
"""Reject stale or incomplete I2C simulation, equivalence and timing evidence."""
import json,re,subprocess,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'eval'))
from common import ROOT,IP,sha,snapshot,std_lib_dir

def main():
    reports={}
    def current(values):
        for name,digest in values.items():assert sha(ROOT/name)==digest,name
    def report(name):
        p=ROOT/'build/i2c'/name;reports[str(p.relative_to(ROOT))]=sha(p)
        d=json.loads(p.read_text())
        for key in ['runner_inputs','harness_inputs','inputs']:
            if key in d:current(d[key])
        if 'sources' in d:
            if 'optimized' in d['sources']:
                assert d['sources']=={v:snapshot(v) for v in ['original','optimized']}
            else:current(d['sources'])
        return d
    subprocess.run(['sha256sum','-c','ip/i2c/vendor/SHA256SUMS'],cwd=ROOT,check=True,stdout=subprocess.DEVNULL)
    model=report('model_test/results.json');assert model['status']=='PASS'
    assert sha(ROOT/'build/i2c/model_test/test')==model['binary_sha256']
    assert sha(ROOT/'build/i2c/model_test/test.log')==model['log_sha256']
    assert model['negative_control']=='FAIL_EXPECTED';current(model['negative_artifacts'])
    results=[]
    for directory in ['sim','gate']:
        d=report(directory+'/results_0.json');current(d['implementation'])
        assert sha(IP/'sim/main.cpp')==d['test_sha256'] and sha(IP/'sim/i2c_bus.h')==d['model_sha256']
        out=ROOT/'build/i2c'/directory
        assert sha(out/'obj/Vi2c_test_top')==d['binary_sha256']
        assert sha(out/'top.sv')==d['wrapper_sha256'] and sha(out/'test_0.log')==d['log_sha256']
        match=re.search(r'I2C_PASS .*',d['result']);assert match
        counts={k:int(v) for k,v in re.findall(r'(\w+)=(\d+)',match[0])}
        assert counts['cycles']>2_000_000 and counts['resets']>=144 and counts['stretches']>=100
        results.append(match[0])
    assert results[0]==results[1]
    for fault,detector in [(1,'read scoreboard mismatch'),(2,'ACK/NACK result mismatch'),(3,'I2C SCL low time too short')]:
        d=report(f'sim/results_{fault}.json')
        assert d['fault']==fault and d['expected_failure'] and ('I2C_FAIL '+detector) in d['result']
        assert sha(ROOT/'build/i2c/sim'/f'test_{fault}.log')==d['log_sha256']
        assert d['binary_sha256']==report('sim/results_0.json')['binary_sha256']
    eq=report('equivalence/results.json');assert eq['result']=='PASS'
    for directory,script,log in [('equivalence','equiv.ys','equiv.log'),('mapped_equivalence','prove.ys','prove.log')]:
        d=report(directory+'/results.json');out=ROOT/'build/i2c'/directory
        assert d['result']=='PASS' and sha(out/script)==d['script_sha256'] and sha(out/log)==d['log_sha256']
        assert 'Equivalence successfully proven!' in (out/log).read_text()
    mapped=report('mapped_equivalence/results.json')
    assert mapped['netlist_sha256']==sha(ROOT/'build/i2c/eval/optimized_closed/mapped.v')
    assert mapped['lib_sha256']==sha(std_lib_dir()/'ics55_LLSC_H7CR_typ_tt_1p2_25_nldm.lib')
    for name in ['vendor']:
        d=report(name+'/results.json');assert d['result']=='PASS'
        if name=='vendor':assert len(d['rows'])==2 and all('I2C_VENDOR_PASS bytes=8' in r for r in d['rows'])
        else:
            assert d['log']==(ROOT/'build/i2c'/name/'test.log').read_text()
            assert ('I2C_PAD_EQUIVALENCE_PASS 256' if name=='pads' else 'I2C_MMIO_PASS requests=24681') in d['log']
    ppa={}
    for variant in ['original','optimized']:
        base='eval/'+variant+'_closed/';d=report(base+'results.json')
        assert d['sources']==snapshot(variant)
        assert d['script_sha256']==sha(IP/'eval/evaluate.py') and d['sdc_sha256']==sha(IP/'constraints/core.sdc')
        assert d['netlist_sha256']==sha(ROOT/'build/i2c'/base/'mapped.v')
        for name,digest in d['libs'].items():assert sha(std_lib_dir()/name)==digest
        assert len(d['corners'])==7 and all(r['setup_ns']>=0 and r['hold_ns']>=0.025 and not r['rule_violations'] for r in d['corners'])
        assert report(base+'buffer_audit.json')['result']=='PASS'
        ppa[variant]={k:d[k] for k in ['area_um2','cells','estimated_setup_period_ns']}
    sweep=report('frequency/results.json');assert len(sweep['views'])==56
    for row in sweep['views']:
        p=ROOT/row['config'];assert sha(p)==row['config_sha256'] and sha(p.with_suffix('.log'))==row['log_sha256']
    result=dict(status='PASS_I2C',reports=reports,ppa=ppa,rtl_gate_result=results[0],validator_sha256=sha(Path(__file__)),
        scope='Original sequential equivalence, independent pin protocol and digital timing checks, mapped equivalence/function, seven-corner pre-layout STA; SoC MMIO and pads are added at integration.',
        exclusions=['full multi-controller interoperability certification','analog RC/electrical signoff','standard-cell/interconnect SDF','physical CTS/SPEF/OCV'])
    (ROOT/'build/i2c/acceptance.json').write_text(json.dumps(result,indent=2)+'\n')
    print('I2C_ACCEPTANCE_PASS',json.dumps(ppa))

if __name__=='__main__':main()
