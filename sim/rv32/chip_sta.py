#!/usr/bin/env python3
"""Matched standard-cell/SRAM/N55-pad PVT evaluation at package pins."""
import hashlib
import json
from pathlib import Path
import re
from soc_synth import ROOT, NAME, MEM, LIBDIR, execute
from chip_synth import CHIP, IODIR
from soc_sta import PAIRS, STA

IOVIEWS={
    'typ_tt_1p2_25':'tt_1p2_3p3_25c',
    'ss_cworst_1p08_m40':'ss_1p08_2p97_m40c',
    'ss_rcworst_1p08_125':'ss_1p08_2p97_125c',
    'ff_rcbest_1p32_m40':'ff_1p32_3p63_m40c',
    'ff_cbest_1p32_125':'ff_1p32_3p63_125c',
}


def main():
    manifest=json.loads((CHIP/'manifest.json').read_text())
    assert manifest['netlist_sha256']==hashlib.sha256((CHIP/'chip.v').read_bytes()).hexdigest()
    for name,digest in manifest['soc_sta']['synthesis']['sources'].items():
        assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest
    assert all(hashlib.sha256(Path(n).read_bytes()).hexdigest()==v for n,v in manifest['inputs'].items())
    model=json.loads((CHIP/'buffered.json').read_text())['modules']['rv32_asic_top']
    approved={'spi_sck':'generated clock output','u_soc.uart_rx_meta/D':'first asynchronous UART synchronizer'}
    assert model['cells']['u_soc.uart_rx_meta']['connections']['D']==model['netnames']['core_uart_rx']['bits']
    for name,c in model['cells'].items():
        if c['type'].startswith('DFF') and c['connections']['D'] in [['0'],['1']]:approved[name+'/D']='constant D'
        if c['type']==NAME:
            assert c['connections']['MARE']==['0'] and c['connections']['MAR']==['0','0','0','1']
            for pin in ['MARE',*[f'MAR[{i}]' for i in range(4)]]:approved[name+'/'+pin]='constant SRAM margin control'
    # The asynchronous reset exception stops at the reset synchronizer set pins.
    for line in ('scl','sda'):
        name=f'u_soc.i2c_{line}_meta'
        assert model['cells'][name]['connections']['D']==model['netnames'][f'core_i2c_{line}']['bits']
        approved[name+'/D']='first asynchronous I2C synchronizer'
    reset_net=model['netnames']['pad_reset']['bits'][0]
    assert sum(c['type'].startswith('INV') and c['connections'].get('A')==[reset_net] for c in model['cells'].values())==2
    rows=[]
    for corner,memcorner in PAIRS.items():
        tcl=CHIP/(corner+'.tcl')
        tcl.write_text('\n'.join([
            f'read_liberty {{{LIBDIR/("ics55_LLSC_H7CR_"+corner+"_nldm.lib")}}}',
            f'read_liberty {{{MEM/(NAME+"_"+memcorner+".lib")}}}',
            f'read_liberty {{{IODIR/("ICSIOA_N55_3P3_"+IOVIEWS[corner]+".lib")}}}',
            f'read_verilog {{{CHIP/"chip.v"}}}','link_design rv32_asic_top',
            f'source {{{ROOT/"backend/rv32/chip_sta.sdc"}}}',
            'puts "CHECK_SETUP"','check_setup -verbose',
            'puts "SETUP"','report_checks -path_delay max -group_count 5 -digits 4',
            'puts "HOLD"','report_checks -path_delay min -group_count 5 -digits 4',
            'puts "RULES"','report_check_types -all_violators -digits 4',
            'puts "UNCONSTRAINED"','report_checks -unconstrained -group_count 5',
            'puts "HOLD_CANDIDATES"','report_checks -path_delay min -slack_max 0.03 -group_count 10000 -endpoint_count 1 -digits 4','exit'])+'\n')
        log=execute([STA,'-exit',tcl],tcl.with_suffix('.log'))
        row={'corner':corner,'period_ns':10.0}
        for key,end in [('SETUP','HOLD'),('HOLD','RULES')]:
            block=log.split(key+'\n')[-1].split(end+'\n')[0]
            values=[float(v) for v in re.findall(r'(-?\d+\.\d+)\s+slack \(',block)]
            assert values
            row[key.lower()+'_ns']=min(values)
        row['rule_violations']=log.split('RULES\n')[-1].split('UNCONSTRAINED\n')[0].count('(VIOLATED)')
        row['warnings']=[s for s in log.splitlines() if 'Warning:' in s]
        block=log.split('CHECK_SETUP\n')[-1].split('SETUP\n')[0]
        endpoints=[s.strip() for s in block.split('unconstrained endpoints.\n')[-1].strip().splitlines()]
        assert set(endpoints)==set(approved),(set(endpoints)-set(approved),set(approved)-set(endpoints))
        row['unconstrained_audited']=True
        candidates={}
        for path in log.split('HOLD_CANDIDATES\n')[-1].split('Startpoint:')[1:]:
            endpoint=re.search(r'Endpoint: (\S+)',path)[1]
            slack=float(re.search(r'(-?\d+\.\d+)\s+slack \(',path)[1])
            if slack<0.025:
                assert endpoint in model['cells'] and model['cells'][endpoint]['type'].startswith('DFF'),path
                candidates[endpoint]=slack
        row['hold_repair_candidates']=candidates
        rows.append(row);print('CHIP_STA',{**row,'hold_repair_candidates':len(candidates)},flush=True)
    assert manifest['netlist_sha256']==hashlib.sha256((CHIP/'chip.v').read_bytes()).hexdigest()
    (CHIP/'sta_results.json').write_text(json.dumps({'synthesis':manifest,'views':rows,'endpoint_audit':approved,
        'constraints_sha256':hashlib.sha256((ROOT/'backend/rv32/chip_sta.sdc').read_bytes()).hexdigest()},indent=2)+'\n')


if __name__=='__main__':main()
