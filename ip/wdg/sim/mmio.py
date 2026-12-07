#!/usr/bin/env python3
"""Exercise the actual SoC peripheral MMIO boundary with response backpressure."""
import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'eval'))
from common import ROOT,IP,sources,run,sha,tool
out=ROOT/'build/wdg/mmio';out.mkdir(parents=True,exist_ok=True)
rtl=[ROOT/'ip/timer/rtl/ecos_timer.sv',ROOT/'ip/pwm/rtl/ecos_pwm.sv',ROOT/'ip/plic/rtl/ecos_plic.sv',ROOT/'ip/gpio/rtl/ecos_gpio.sv']+sources('optimized')+sorted((ROOT/'ip/i2c/rtl').glob('*.sv'))+sorted((ROOT/'ip/uart/rtl').glob('*.v'))+[ROOT/'ip/spi_fast/rtl/spi_flash.v',ROOT/'rtl/rv32_mtime.sv',ROOT/'rtl/rv32_peripherals.sv']
inputs=rtl+[IP/'sim/mmio.cpp',ROOT/'ip/i2c/sim/i2c_bus.h',ROOT/'ip/i2c/rtl/i2c_define.svh']
runner_inputs={str(p.relative_to(ROOT)):sha(p) for p in [Path(__file__).resolve(),IP/'eval/common.py']}
before={str(p.relative_to(ROOT)):sha(p) for p in inputs}
run([tool('verilator'),'--cc','--exe','--build','-j','4','--top-module','rv32_peripherals','--assert','--no-timing',
    '--timescale-override','1ns/1ps','-Wno-fatal','-Iip/i2c/sim','-Irtl/include','-Iip/i2c/rtl','-Iip/uart/rtl',
    '--Mdir',out/'obj','-CFLAGS','-std=c++17',*rtl,IP/'sim/mmio.cpp'],out/'build.log')
log=run([out/'obj/Vrv32_peripherals'],out/'test.log');assert 'WDG_MMIO_PASS' in log
assert before=={str(p.relative_to(ROOT)):sha(p) for p in inputs}
(out/'results.json').write_text(json.dumps({'result':'PASS','sources':before,'runner_inputs':runner_inputs,'log':log},indent=2)+'\n');print(log)
