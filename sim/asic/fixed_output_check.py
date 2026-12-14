#!/usr/bin/env python3
"""Check fixed CDG output against previous CDG and original N55 in four states."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'build/cdg_fixed_output'


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    iv=os.environ.get('IVERILOG') or shutil.which('iverilog')
    vvp=os.environ.get('VVP') or shutil.which('vvp')
    if not iv or not vvp:raise SystemExit('Icarus and vvp are required')
    OUT.mkdir(parents=True,exist_ok=True)
    wrapper=ROOT/'lib/tc_io.sv';original=wrapper.read_text()
    start=original.index('module tc_io_out_pad (');end=original.index('endmodule',start)
    body=original[start:end]
    variants={'vendor':original,'adapter':original,
              'oe_disabled':original[:start]+body.replace(".OE(1'b1)",".OE(1'b0)")+original[end:],
              'data_inverted':original[:start]+body.replace('.A(c2p)','.A(~c2p)')+original[end:]}
    result=[];files={wrapper,ROOT/'sim/asic/fixed_output_tb.sv',ROOT/'lib/vendor/icsIOA_N55_3P3.v',Path(__file__)}
    for name,text in variants.items():
        positive=name in ['vendor','adapter']
        if not positive and text==original:raise ValueError('mutation did not apply')
        model=ROOT/('sim/asic/cdg_functional.v' if name=='adapter' else 'lib/vendor/IC055L_GPIO3P3V_CDG.v')
        files.add(model);source=OUT/(name+'.sv');source.write_text(text);executable=OUT/(name+'.vvp')
        commands=[[iv,'-g2012','-DPDK_CX55_CDG','-s','fixed_output_tb','-o',str(executable),str(source),str(model),
                   str(ROOT/'lib/vendor/icsIOA_N55_3P3.v'),str(ROOT/'sim/asic/fixed_output_tb.sv')],
                  [vvp,str(executable),'+bus_conflict_off']]
        build=subprocess.run(commands[0],text=True,capture_output=True);(OUT/(name+'.build.log')).write_text(build.stdout+build.stderr)
        if build.returncode:raise RuntimeError('compile failed: '+name)
        run=subprocess.run(commands[1],text=True,capture_output=True);(OUT/(name+'.log')).write_text(run.stdout+run.stderr)
        passed=run.returncode==0 and 'FIXED_OUTPUT_PASS checks=512' in run.stdout
        if passed!=positive or (not positive and 'FATAL' not in run.stdout):raise RuntimeError('unexpected result: '+name)
        result.append({'variant':name,'commands':commands,'exit_code':run.returncode,'expected_rejection':not positive})
    (OUT/'results.json').write_text(json.dumps({'result':'PASS','checks_per_positive_model':512,'positive_models':2,
        'negative_controls':2,'scope':'digital fixed-output behavior and selected mode pins; no analog/ESD acceptance',
        'inputs':{str(p.relative_to(ROOT)):sha(p) for p in sorted(files)},'runs':result},indent=2)+'\n')
    print('FIXED_CDG_OUTPUT_ACCEPTANCE_PASS 2 x 512 four-state checks; 2 negative controls')


if __name__=='__main__':main()
