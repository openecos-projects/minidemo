#!/usr/bin/env python3
"""Classify every pre-layout unconstrained endpoint against the mapped nets."""
import argparse
import json
import re
from run_layout import output_dir
from common import MEM_NAME, dump, sha


def classify(base):
    result=[]
    for boundary,top in [('soc','rv32_soc'),('chip','rv32_asic_top')]:
        path=base/'sta'/f'{boundary}.after.json'
        model=json.loads(path.read_text())['modules'][top]
        for corner in ['tt','ss125','ssm40','ff125','ffm40']:
            log=base/'sta'/f'{boundary}_{corner}'/'sta.log'
            text=log.read_text()
            warnings=[line for line in text.splitlines() if 'Warning:' in line]
            assert all('1 output port missing set_output_delay' in w or 'unconstrained endpoints.' in w for w in warnings),warnings
            block=text.split('CONSTRAINT_AUDIT\n')[1].split('SETUP_PATHS\n')[0]
            m=re.search(r'There are (\d+) unconstrained endpoints\.\n(.*)',block,re.S)
            assert m
            endpoints=[x.strip() for x in m[2].splitlines() if x.strip()]
            assert len(endpoints)==int(m[1])
            approved={}
            for endpoint in endpoints:
                if endpoint=='spi_sck':
                    approved[endpoint]='Related generated clock output';continue
                inst,pin=endpoint.rsplit('/',1);cell=model['cells'][inst]
                m=re.fullmatch(r'(\w+)\[(\d+)\]',pin)
                bits=cell['connections'][m[1]][int(m[2]):int(m[2])+1] if m else cell['connections'][pin]
                if bits in [['0'],['1']]:
                    approved[endpoint]='Constant cell input';continue
                short=inst.removeprefix('u_soc.')
                assert pin=='D' and (short=='uart_rx_meta' or short in ['i2c_scl_meta','i2c_sda_meta'] or re.fullmatch(r'gpio_[0-7]_meta',short)),endpoint
                assert cell['type'].startswith('DFF'),(endpoint,cell['type'])
                if boundary=='soc':
                    port='uart_rx' if short=='uart_rx_meta' else ('i2c_'+short[4:7]+'_i' if short.startswith('i2c_') else 'gpio_i')
                    expected=model['ports'][port]['bits']
                    if port=='gpio_i':expected=[expected[int(short[5])]]
                    assert bits==expected,endpoint
                else:
                    pads=[c for c in model['cells'].values() if c['type']=='PDBSDU' and c['connections'].get('C')==bits]
                    assert len(pads)==1 and pads[0]['connections']['IE']==['1'],endpoint
                approved[endpoint]='First asynchronous input synchronizer only'
            result.append({'boundary':boundary,'corner':corner,'log_sha256':sha(log),
                           'mapped_netlist_sha256':sha(path),'approved_endpoints':approved})
    return {'status':'PASS_EXPLICIT_ENDPOINT_AUDIT','views':result}


def audit(base):
    output = base/'sta/constraint_audit.json'
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    dump(output, classify(base))
    print('CONSTRAINT_AUDIT_PASS 10 views; all reported unconstrained endpoints classified')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run',required=True);a=p.parse_args()
    audit(output_dir(a.run))
