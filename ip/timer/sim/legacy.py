#!/usr/bin/env python3
import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'eval'))
from common import ROOT,IP,run,sha,sources,flags,tool
out=ROOT/'build/timer/legacy';out.mkdir(parents=True,exist_ok=True)
inputs=sources('legacy')+list((IP/'vendor').rglob('*.svh'))+[IP/'sim/legacy.cpp',Path(__file__).resolve(),IP/'eval/common.py'];before={str(f):sha(f) for f in inputs}
run([tool('verilator'),'--cc','--exe','--build','-j','4','--no-timing','--top-module','ecos_timer','-Wno-fatal',*flags('legacy'),'--Mdir',out/'obj',*sources('legacy'),IP/'sim/legacy.cpp'],out/'build.log')
log=run([out/'obj/Vecos_timer'],out/'test.log');assert 'TIMER_LEGACY_REPRODUCED' in log
assert before=={str(f):sha(f) for f in inputs}
(out/'results.json').write_text(json.dumps(dict(status='REPRODUCED',inputs=before,log=log,binary_sha256=sha(out/'obj/Vecos_timer')),indent=2)+'\n');print(log)
