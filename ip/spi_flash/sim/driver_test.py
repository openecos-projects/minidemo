#!/usr/bin/env python3
import pathlib,subprocess,os
P=pathlib.Path(__file__).resolve().parents[1];OUT=P/'build/driver';OUT.mkdir(exist_ok=True)
def run(cmd,name):
    r=subprocess.run(cmd,capture_output=True,text=True);(OUT/(name+'.log')).write_text(r.stdout+r.stderr)
    assert r.returncode==0,(r.stdout+r.stderr)[-3000:]
    return r.stdout
run(['cc','-std=c11','-Wall','-Wextra','-Werror','-include',str(P/'sim/driver_hooks.h'),'-c',str(P/'sw/spi_flash_ip.c'),'-o',str(OUT/'driver.o')],'cc')
run([os.environ.get('VERILATOR','verilator'),'--cc','--exe','--build','-j','4','--top-module','spi_flash_ip','--Mdir',str(OUT),*map(str,sorted((P/'rtl').glob('*.sv'))),str(P/'sim/driver_tb.cpp'),str(OUT/'driver.o')],'build')
print(run([str(OUT/'Vspi_flash_ip')],'run'))
