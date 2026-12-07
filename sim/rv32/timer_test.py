#!/usr/bin/env python3
"""Cycle-check actual timer MMIO, errors, backpressure, reset and IRQs."""
import argparse,hashlib,json,subprocess
from pathlib import Path
from soc_synth import TT,execute
ROOT=Path(__file__).resolve().parents[2]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--gate',action='store_true')
    args=parser.parse_args()
    OUT=ROOT/'build/rv32_soc'/('timer_gate' if args.gate else 'timer_test')
    OUT.mkdir(parents=True,exist_ok=True)
    rtl=[ROOT/'ip/wdg/rtl/ecos_wdg.sv',ROOT/'rtl/rv32_mtime.sv',ROOT/'rtl/rv32_peripherals.sv',ROOT/'ip/spi_fast/rtl/spi_flash.v']
    rtl+=[ROOT/'ip/plic/rtl/ecos_plic.sv',ROOT/'ip/gpio/rtl/ecos_gpio.sv',ROOT/'ip/timer/rtl/ecos_timer.sv',ROOT/'ip/pwm/rtl/ecos_pwm.sv']
    rtl+=sorted((ROOT/'ip/uart/rtl').glob('*.v'))+sorted((ROOT/'ip/i2c/rtl').glob('*.sv'))
    test=ROOT/'sim/rv32/timer_test.cpp'
    inputs=rtl+[test,Path(__file__).resolve(),ROOT/'sim/vendor.vlt',ROOT/'sim/local.vlt']
    if args.gate:inputs.append(TT)
    hashes={str(p):sha(p) for p in inputs}
    models=rtl
    if args.gate:
        synth=OUT/'synth.ys'
        synth.write_text('\n'.join([
            'read_verilog -sv -Irtl/include -Iip/uart/rtl -Iip/i2c/rtl '+' '.join(map(str,rtl)),
            'hierarchy -check -top rv32_peripherals','synth -top rv32_peripherals -flatten -noabc',
            'check -assert','select -assert-none t:$dlatch t:$adlatch t:$_DLATCH_*',
            f'dfflibmap -liberty {TT}',f'abc -liberty {TT}','clean',
            f'read_liberty -lib -ignore_miss_func {TT}','check -assert',
            'splitnets rv32_peripherals','clean -purge',
            f'write_verilog -noattr {OUT/"netlist.v"}'])+'\n')
        execute(['yosys','-Q','-T','-s',synth],OUT/'synth.log')
        execute(['yosys','-Q','-T','-p',f'read_liberty -ignore_miss_func {TT}; write_verilog -noattr {OUT/"cells.v"}'],OUT/'models.log')
        models=[OUT/'netlist.v',OUT/'cells.v']
    flags=['verilator','--cc','--exe','--build','-j','4','--top-module','rv32_peripherals',
           '--timescale-override','1ns/1ps','--no-timing','--assert','-Wall','-Wno-DECLFILENAME',
           '-Wno-UNUSEDSIGNAL','-Wno-UNUSEDPARAM','-Wno-EOFNEWLINE','-Wno-SYNCASYNCNET',
           '-Wno-PINMISSING','-Irtl/include','-Iip/uart/rtl','-Iip/i2c/rtl',ROOT/'sim/vendor.vlt',ROOT/'sim/local.vlt',
           '--Mdir',OUT/'obj','-CFLAGS','-std=c++17',*models,test]
    with (OUT/'build.log').open('w') as log:subprocess.run(list(map(str,flags)),cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True)
    binary=OUT/'obj/Vrv32_peripherals'
    run=subprocess.run([str(binary)],cwd=ROOT,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    (OUT/'test.log').write_text(run.stdout);print(run.stdout,flush=True)
    assert run.returncode==0 and 'TIMER_BUS_PASS' in run.stdout
    assert hashes=={str(p):sha(p) for p in inputs}
    (OUT/'results.json').write_text(json.dumps({'sources':hashes,'binary_sha256':sha(binary),
        'models':{str(p):sha(p) for p in models},'gate':args.gate,'result':run.stdout.strip()},indent=2)+'\n')


if __name__=='__main__':main()
