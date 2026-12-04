#!/usr/bin/env python3
import sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'eval'))
from common import ROOT,IP,sha,run,tool,sources,flags
out=ROOT/'build/gpio/legacy';out.mkdir(parents=True,exist_ok=True)
files=sources('legacy');inputs=files+list((IP/'vendor').rglob('*.svh'))+[IP/'sim/legacy.cpp',Path(__file__).resolve(),IP/'eval/common.py'];before={str(p):sha(p) for p in inputs}
run([tool('verilator'),'--cc','--exe','--build','-j','4','--top-module','ecos_gpio','--no-timing','-Wno-fatal',*flags('legacy'),'--Mdir',out/'obj',*files,IP/'sim/legacy.cpp'],out/'build.log')
log=run([out/'obj/Vecos_gpio'],out/'test.log');assert 'GPIO_LEGACY_REPRODUCED' in log
assert before=={str(p):sha(p) for p in inputs}
(out/'results.json').write_text(json.dumps(dict(status='EXPECTED_LIMITATION_REPRODUCED',inputs=before,result=log),indent=2)+'\n');print(log)
