#!/usr/bin/env python3
"""Evaluate real macro paths and SPI external timings for the RV32 SoC."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[2] / "tools"))
from project_env import tool

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
from soc_synth import ROOT, OUT, LIBDIR, NAME, MEM

PAIRS={
    'typ_tt_1p2_25':'tt1p2v25cctyp',
    'ss_cworst_1p08_m40':'ss1p08vm40ccmax',
    'ss_rcworst_1p08_125':'ss1p08v125ccmax',
    'ff_rcbest_1p32_m40':'ff1p32vm40ccmin',
    'ff_cbest_1p32_125':'ff1p32v125ccmin',
}
STA=tool('sta', 'OPENSTA')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--periods',type=float,nargs='+',default=[10.,8.,6.666667])
    args=parser.parse_args()
    manifest=json.loads((OUT/'manifest.json').read_text())
    assert all(hashlib.sha256((ROOT/n).read_bytes()).hexdigest()==v for n,v in manifest['sources'].items())
    netlist_hash=hashlib.sha256((OUT/'soc.v').read_bytes()).hexdigest()
    model=json.loads((OUT/'repaired.json').read_text())['modules']['rv32_soc']
    approved={'spi_sck':'generated clock output','uart_rx_meta/D':'first asynchronous RX synchronizer input'}
    assert model['cells']['uart_rx_meta']['connections']['D']==model['ports']['uart_rx']['bits']
    for name,cell in model['cells'].items():
        if cell['type'].startswith('DFF') and cell['connections']['D'] in [['0'],['1']]:
            approved[name+'/D']='constant flip-flop input'
        if cell['type']==NAME:
            assert cell['connections']['MARE']==['0'] and cell['connections']['MAR']==['0','0','0','1']
            for pin in ['MARE',*[f'MAR[{i}]' for i in range(4)]]:approved[name+'/'+pin]='constant SRAM margin control'
    for line in ('scl','sda'):
        name=f'i2c_{line}_meta'
        assert model['cells'][name]['connections']['D']==model['ports'][f'i2c_{line}_i']['bits']
        approved[name+'/D']='first asynchronous I2C synchronizer input'
    for pin in range(8):
        name=f'gpio_{pin}_meta'
        assert model['cells'][name]['connections']['D']==[model['ports']['gpio_i']['bits'][pin]]
        approved[name+'/D']='first asynchronous GPIO synchronizer input'
    buffer_inputs={c['connections']['Y'][0]:c['connections']['A'][0] for c in model['cells'].values() if c['type'].startswith('BUFX')}
    def unbuffer(bit):
        while bit in buffer_inputs:bit=buffer_inputs[bit]
        return bit
    for line,pin in [('ext',6),('cap',7)]:
        meta=model['cells']['gptimer_'+line+'_meta']
        sync=model['cells']['gptimer_'+line+'_sync']
        assert unbuffer(sync['connections']['D'][0])==unbuffer(meta['connections']['Q'][0])
        # PINMUX gates the raw pin; only its package origin is false-pathed.
        assert isinstance(meta['connections']['D'][0],int)
    meta=model['cells']['wdg_rtc_meta']
    sync=model['cells']['wdg_rtc_sync']
    assert unbuffer(sync['connections']['D'][0])==unbuffer(meta['connections']['Q'][0])
    assert isinstance(meta['connections']['D'][0],int)
    rows=[]
    for corner,memcorner in PAIRS.items():
        for period in args.periods:
            tag=f'{corner}_{period:g}';tcl=OUT/(tag+'.tcl')
            text=[f'read_liberty {{{LIBDIR/("ics55_LLSC_H7CR_"+corner+"_nldm.lib")}}}',
                  f'read_liberty {{{MEM/(NAME+"_"+memcorner+".lib")}}}',
                  f'read_verilog {{{OUT/"soc.v"}}}','link_design rv32_soc',
                  f'set SYS_PERIOD_NS {period}',f'source {{{ROOT/"backend/rv32/sta.sdc"}}}',
                  'puts "CHECK_SETUP"','check_setup -verbose',
                  'puts "SETUP"','report_checks -path_delay max -group_count 8 -digits 4',
                  'puts "HOLD"','report_checks -path_delay min -group_count 8 -digits 4',
                  'puts "PERIOD"','report_check_types -min_period -verbose -digits 4',
                  'puts "RULES"','report_check_types -all_violators -digits 4',
                  'puts "UNCONSTRAINED"','report_checks -unconstrained -group_count 5',
                  'puts "HOLD_CANDIDATES"','report_checks -path_delay min -slack_max 0.04 -group_count 10000 -endpoint_count 1 -digits 4','exit']
            tcl.write_text('\n'.join(text)+'\n')
            r=subprocess.run([STA,'-exit',str(tcl)],cwd=ROOT,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=240)
            log=r.stdout;(OUT/(tag+'.log')).write_text(log)
            if r.returncode or re.search(r'(^|\n)Error:',log):raise RuntimeError(log[-2000:])
            row={'corner':corner,'period_ns':period}
            for key,end in [('SETUP','HOLD'),('HOLD','PERIOD')]:
                block=log.split(key+'\n')[-1].split(end+'\n')[0]
                vals=[float(v) for v in re.findall(r'(-?\d+\.\d+)\s+slack \(',block)]
                if not vals:raise RuntimeError('missing paths')
                row[key.lower()+'_ns']=min(vals)
            row['rule_violations']=log.split('RULES\n')[-1].split('UNCONSTRAINED\n')[0].count('(VIOLATED)')
            row['warnings']=[s for s in log.splitlines() if 'Warning:' in s]
            block=log.split('CHECK_SETUP\n')[-1].split('SETUP\n')[0]
            endpoints=block.split('unconstrained endpoints.\n')[-1].strip().splitlines()
            endpoints=[s.strip() for s in endpoints]
            assert set(endpoints)==set(approved),(set(endpoints)-set(approved),set(approved)-set(endpoints))
            assert set(row['warnings'])=={'Warning: There is 1 output port missing set_output_delay.',
                                         f'Warning: There are {len(approved)} unconstrained endpoints.'}
            row['unconstrained_audited']=True
            candidates={}
            for path in log.split('HOLD_CANDIDATES\n')[-1].split('Startpoint:')[1:]:
                endpoint=re.search(r'Endpoint: (\S+)',path)[1]
                slack=float(re.search(r'(-?\d+\.\d+)\s+slack \(',path)[1])
                if slack<0.025:
                    assert endpoint in model['cells'] and model['cells'][endpoint]['type'].startswith('DFF'),path
                    candidates[endpoint]=slack
            row['hold_repair_candidates']=candidates
            rows.append(row)
            print('SOC_STA',{**row,'hold_repair_candidates':len(candidates)},flush=True)
    (OUT/'sta_results.json').write_text(json.dumps(rows,indent=2)+'\n')
    assert netlist_hash==hashlib.sha256((OUT/'soc.v').read_bytes()).hexdigest()
    assert all(hashlib.sha256((ROOT/n).read_bytes()).hexdigest()==v for n,v in manifest['sources'].items())
    (OUT/'sta_manifest.json').write_text(json.dumps({'synthesis':manifest,'netlist_sha256':netlist_hash,
        'constraints_sha256':hashlib.sha256((ROOT/'backend/rv32/sta.sdc').read_bytes()).hexdigest(),
        'unconstrained_endpoint_audit':approved},indent=2)+'\n')


if __name__=='__main__':main()
