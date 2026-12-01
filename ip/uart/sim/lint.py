#!/usr/bin/env python3
import hashlib,json,pathlib,subprocess
P=pathlib.Path(__file__).resolve().parents[1];O=P/'build';O.mkdir(exist_ok=True)
files=[*sorted((P/'rtl').glob('*')),P/'files.f',pathlib.Path(__file__)]
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();snapshot={str(p):sha(p) for p in files}
cmd=['verilator','--lint-only','-Wall','-Wno-DECLFILENAME','-Wno-UNUSEDSIGNAL','-Wno-UNUSEDPARAM','-Wno-CASEX','--top-module','uart_ip','-f','files.f']
r=subprocess.run(cmd,cwd=P,capture_output=True,text=True);log=r.stdout+r.stderr;(O/'lint.log').write_text(log)
assert not r.returncode and '%Warning' not in log and '%Error' not in log,log
assert snapshot=={str(p):sha(p) for p in files}
(O/'lint.json').write_text(json.dumps({'files':snapshot,'result':'PASS','command':cmd},indent=2)+'\n');print('LINT_PASS documented legacy style/unused-port waivers only')
