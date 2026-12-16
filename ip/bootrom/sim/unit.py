#!/usr/bin/env python3
"""Exercise both ROM response pipelines against the compiled byte image."""
import argparse, json, subprocess, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
IP=ROOT/'ip/bootrom'
sys.path.insert(0,str(ROOT/'sim/rv32'))
from build import build, sha, validate_binary
sys.path.insert(0,str(ROOT/'tools'))
from project_env import tool

def main():
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,default=ROOT/'build/bootrom/unit')
    p.add_argument('--firmware',type=Path,default=ROOT/'build/bootrom/firmware/boot.bin')
    p.add_argument('--mapped',type=Path,help='PPA directory containing latency_1/2 netlists and cells.v')
    a=p.parse_args();out=a.out.resolve();out.mkdir(parents=True,exist_ok=True);rows=[]
    for latency in [1,2]:
        case=out/str(latency);case.mkdir(exist_ok=True);obj=case/'obj'
        sources=[IP/'rtl/ecos_bootrom.sv',IP/'rtl/ecos_bootrom_image.sv']
        flags=[f'-GREAD_LATENCY={latency}']
        if a.mapped:
            sources=[a.mapped.resolve()/f'latency_{latency}/mapped.v',a.mapped.resolve()/'cells.v'];flags=[]
        command=[tool('verilator'),'--cc','--exe','--build','-j','1','--top-module','ecos_bootrom','--assert','--no-timing','-Wno-fatal',*flags,'--Mdir',str(obj),'-CFLAGS','-std=c++17',*map(str,sources),str(IP/'sim/unit.cpp')]
        binary=obj/'Vecos_bootrom';build(binary,command,'rtl')
        r=subprocess.run([str(binary),str(a.firmware.resolve()),str(latency)],capture_output=True,text=True,timeout=120)
        log=case/'run.log';log.write_text(r.stdout+r.stderr)
        assert r.returncode==0 and 'BOOTROM_UNIT_PASS' in r.stdout,log.read_text()
        validate_binary(binary);print(r.stdout.strip(),flush=True)
        rows.append({'latency':latency,'log_sha256':sha(log),'manifest_sha256':sha(binary.with_name(binary.name+'.manifest.json'))})
    (out/'results.json').write_text(json.dumps({'status':'PASS','firmware_sha256':sha(a.firmware),'tests':rows},indent=2)+'\n')
if __name__=='__main__':main()
