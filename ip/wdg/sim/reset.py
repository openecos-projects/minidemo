#!/usr/bin/env python3
import argparse,json,subprocess,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'eval'))
from common import ROOT,IP,run,sha,tool
p=argparse.ArgumentParser();p.add_argument('--hold',type=int,default=16);p.add_argument('--fault',action='store_true');a=p.parse_args()
out=ROOT/'build/wdg/reset'/str(a.hold);out=out.with_name(out.name+('_fault' if a.fault else ''));out.mkdir(parents=True,exist_ok=True)
rtl=IP/'rtl/ecos_reset_ctrl.sv';inputs=[rtl,IP/'sim/reset.cpp',Path(__file__).resolve(),IP/'eval/common.py']
if a.fault:
 q=out/'mutant.sv';s=rtl.read_text();assert "remaining<=W'(HOLD_CYCLES);" in s
 s=s.replace("if(wdg_req||sw_req)begin remaining<=W'(HOLD_CYCLES);active<=1;end","if(wdg_req||sw_req)begin remaining<=1;active<=1;end")
 q.write_text(s);rtl=q;inputs.append(q)
hashes={str(p):sha(p) for p in inputs}
run([tool('verilator'),'--cc','--exe','--build','-j','4','--top-module','ecos_reset_ctrl','--assert','-Wno-fatal',f'-GHOLD_CYCLES={a.hold}','-CFLAGS',f'-std=c++17 -DHOLD={a.hold}','--Mdir',out/'obj',rtl,IP/'sim/reset.cpp'],out/'build.log')
p=subprocess.run([str(out/'obj/Vecos_reset_ctrl')],capture_output=True,text=True,timeout=30);log=p.stdout+p.stderr;(out/'test.log').write_text(log)
assert (p.returncode!=0 and 'RESET_FAIL scoreboard' in log) if a.fault else (p.returncode==0 and 'RESET_PASS' in log),log
assert hashes=={str(p):sha(p) for p in inputs}
(out/'results.json').write_text(json.dumps(dict(status='FAIL_EXPECTED' if a.fault else 'PASS',inputs=hashes,log_sha256=sha(out/'test.log'),binary_sha256=sha(out/'obj/Vecos_reset_ctrl')),indent=2)+'\n');print(log)
