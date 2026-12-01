#!/usr/bin/env python3

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import tool

import hashlib,json,pathlib,subprocess
P=pathlib.Path(__file__).resolve().parents[1];O=P/'build';iv=tool('iverilog', 'IVERILOG');vvp=iv.replace('iverilog','vvp')
rows=[];files=[P/'sim/fifo_tb.sv',pathlib.Path(__file__),*sorted((P/'rtl').glob('*')),*sorted((P/'baseline/rtl').glob('*'))]
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();snapshot={str(p):sha(p) for p in files}
for baseline,case in [(True,0),(True,1),(False,0)]:
 src=P/('baseline/rtl' if baseline else 'rtl');name=('fifo_original' if baseline else 'fifo_optimized')+str(case)
 tb=O/(name+'.sv');text=(P/'sim/fifo_tb.sv').read_text()
 if baseline:
  text=text.replace('uart_opt_','uart_ref_').replace('#0.002;err=0','#2;err=0')
 tb.write_text(text)
 r=subprocess.run([iv,'-g2012','-s','fifo_tb',f'-Pfifo_tb.CASE={case}','-I'+str(src),'-o',str(O/(name+'.vvp')),str(tb),*[str(src/f) for f in ('uart_tfifo.v','uart_rfifo.v','raminfr.v')]],capture_output=True,text=True)
 assert not r.returncode,r.stderr
 r=subprocess.run([vvp,str(O/(name+'.vvp'))],capture_output=True,text=True,timeout=60);log=r.stdout+r.stderr;(O/(name+'.log')).write_text(log)
 if baseline:assert r.returncode and ('FIFO_COUNT' if case==0 else 'FIFO_ERROR_FLAGS') in log,log
 else:assert not r.returncode and 'FIFO_PASS operations=5039' in log,log
 print(name,log.strip(),flush=True);rows.append({'name':name,'result':'EXPECTED_FAILURE' if baseline else 'PASS','log':log})
assert snapshot=={str(p):sha(p) for p in files}
(O/'fifo_results.json').write_text(json.dumps({'files':snapshot,'results':rows},indent=2)+'\n')
