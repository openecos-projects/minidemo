#!/usr/bin/env python3
"""Independent pin-only Flash oracle: exercise earliest and latest return data."""
import hashlib,json,re,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
OUT=ROOT/'build/spi_fast/unit'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    OUT.mkdir(parents=True,exist_ok=True);(OUT/'build').mkdir(exist_ok=True)
    sources=[ROOT/'ip/spi_fast/rtl/spi_flash.v',ROOT/'sim/spi_unit.cpp',ROOT/'sim/spi_flash_model.h',Path(__file__).resolve()]
    hashes={str(p):sha(p) for p in sources}
    cmd=['verilator','--cc','--exe','--build','-j','4','--assert','--top-module','spi_flash',
         '--timescale-override','1ns/1ps','--Mdir',str(OUT/'obj'),'-CFLAGS','-std=c++17',*map(str,sources[:2])]
    run=subprocess.run(cmd,cwd=ROOT,text=True,capture_output=True,timeout=300)
    (OUT/'compile.log').write_text(run.stdout+run.stderr);assert run.returncode==0,run.stderr[-2000:]
    binary=OUT/'obj/Vspi_flash';digest=sha(binary);rows=[]
    for half,delay in [(5000,1000),(5000,8100),(4167,8100),(3333,1000),(3333,8100),(3333,11500),(2778,8100),(2315,7000)]:
        result=subprocess.run([binary,str(half),str(delay)],cwd=OUT,text=True,capture_output=True,timeout=60)
        text=result.stdout+result.stderr;log=OUT/f'{half}_{delay}.log';log.write_text(text)
        assert result.returncode==0 and 'PASS SCK=' in text and 'words=520' in text,text
        assert 'sequential_cycles_per_word=66.000' in text and 'sequential_new_commands=0' in text,text
        assert not re.search(r'Warning|Error|FAIL|VIOLATION',text),text
        rows.append(dict(half_period_ps=half,flash_delay_ps=delay,log_sha256=sha(log),summary=text.strip()))
        print(text.strip(),flush=True)
    assert hashes=={str(p):sha(p) for p in sources} and digest==sha(binary)
    (OUT/'results.json').write_text(json.dumps(dict(status='PASS',sources=hashes,compile_command=cmd,
        binary_sha256=digest,tests=rows,scope='independent pin-only serial oracle; zero cell/pad delays'),indent=2)+'\n')
if __name__=='__main__':main()
