#!/usr/bin/env python3
"""Isolate native RC receiver-voltage behavior with a synthetic two-node wire.

The private nominal-voltage library copy is diagnostic only, never a signoff
substitute. Original PDK views and implementation workspaces remain unchanged.
Run with ECC bundled Python. All four controls use separate native processes.
"""
from pathlib import Path
import sys,os,json,re,hashlib,subprocess,argparse
ROOT=Path(__file__).resolve().parents[3]
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()

def worker(out,internal):
 conf=json.loads((out/'db.json').read_text());sys.path.insert(0,str(internal));os.environ['ECC_LOGGER_THROW_ON_ERROR']='1'
 from ecc_tools_bin import ecc_py as ecc
 rec={'native_binary_sha256':sha(ecc.__file__),'calls':[]}
 def call(name,*args,**kw):
  ret=getattr(ecc,name)(*args,**kw);rec['calls'].append({'name':name,'args':args,'kwargs':kw,'result':ret});(out/'calls.json').write_text(json.dumps(rec,indent=2)+'\n');assert ret is not False,name
 call('db_init',config_path=str(out/'db.json'),output_path=str(out),feature_path=str(out));call('tech_lef_init',conf['INPUT']['tech_lef_path']);call('lef_init',lef_paths=conf['INPUT']['lef_paths']);call('verilog_init',str(out/'probe.v'),'rc_voltage_probe');call('lib_init',lib_paths=conf['INPUT']['lib_path']);call('sdc_init',str(out/'constraints.sdc'))
 if conf['INPUT']['spef_path']:call('spef_init',conf['INPUT']['spef_path'])
 call('init_sta',config='',config_dict={'-temp_directory_path':str(out/'native'),'-output_timing_reports':'1','-output_timing_features':'1','-max_paths':'1000'},min_lib_paths=[]);call('run_sta');call('destroy_sta')

p=argparse.ArgumentParser();p.add_argument('--worker',action='store_true');p.add_argument('--reference-workspace',type=Path);p.add_argument('--output',type=Path,required=True);p.add_argument('--tool-internal',type=Path,required=True);args=p.parse_args();out=args.output.resolve();internal=args.tool_internal.resolve()
if args.worker:worker(out,internal);raise SystemExit(0)
if not args.reference_workspace:p.error('--reference-workspace is required outside worker mode')
out.mkdir(exist_ok=False);ws=args.reference_workspace.resolve();db=json.loads((ws/'config/db_ecc.json').read_text());sta=json.loads((ws/'config/sta_ecc.json').read_text());libs=[v for v in next(v['path'] for v in sta['liberty'] if v['corner']=='TYP') if '/IP/IO/liberty/' in v or '/ICsprout55_SC9T_BASIC_SVT/' in v];assert len(libs)==2
db['INPUT']['lef_paths']=[v for v in db['INPUT']['lef_paths'] if '/ICsprout55_SC9T_BASIC_SVT/' in v or v.endswith('/IC055L_GPIO3P3V_CDG_6M.lef')];assert len(db['INPUT']['lef_paths'])==2
io,=[Path(v) for v in libs if '/IP/IO/liberty/' in v];original=io.read_text();modified,n=re.subn(r'\bnom_voltage\s*:\s*3\.3\s*;','nom_voltage : 1.2;',original);assert n==1
copy=out/'diagnostic_only_nom_voltage_1p2.lib';copy.write_text(modified);assert modified.replace('nom_voltage : 1.2;','nom_voltage : 3.3;',1)==original
views=[Path(v) for v in [db['INPUT']['tech_lef_path'],*db['INPUT']['lef_paths'],*libs]];before={str(p):sha(p) for p in views}
manifest=ws.parent/'inputs.json';provenance=json.loads(manifest.read_text());assert all(provenance['view_sha256'].get(p)==h for p,h in before.items()),'changed or unfrozen PDK view'
record={'scope':'Minimal native RC voltage-domain diagnostic. Original PDK immutable. The nom_voltage-only private copy is deliberately diagnostic and cannot be used for signoff. Synthetic SPEF is a solver control, not extracted chip parasitics.','driver_sha256':sha(Path(__file__)),'reference_manifest_sha256':sha(manifest),'reference_pdk':provenance.get('pdk'),'reference_source_sha':provenance['source_sha'],'status':'RUNNING','views':before,'diagnostic_library':{'path':str(copy),'sha256':sha(copy),'only_change':'one library nom_voltage scalar3.3 to1.2; voltage_map, related_power_pin, PG names and tables unchanged'},'cases':{}}
def save():(out/'record.json').write_text(json.dumps(record,indent=2)+'\n')
save()
for name,load,modified_lib,rc in [('cdg_original_rc','cdg',False,True),('cdg_nom12_rc','cdg',True,True),('core_only_rc','core',False,True),('cdg_original_no_rc','cdg',False,False)]:
 case=out/name;case.mkdir();net='module rc_voltage_probe(input clk,input din,output dout);\nwire n,hi,lo;\nBUFX8_9TSVT driver(.A(din),.Y(n));\n'
 if load=='cdg':net+='TIEHIX1_9TSVT high_tie(.Y(hi)); TIELOX1_9TSVT low_tie(.Y(lo));\nPDBSDU load(.A(n),.PAD(dout),.C(),.IE(lo),.OE(hi),.PU(lo),.PD(lo),.ST(lo),.S0(hi),.S1(hi),.S2(lo));\n'
 else:net+='BUFX8_9TSVT load(.A(n),.Y(dout));\n'
 (case/'probe.v').write_text(net+'endmodule\n');sdc='create_clock -name SYS -period 20 [get_ports clk]\nset_input_delay 0 -max -clock SYS [get_ports din]\nset_input_delay 0 -min -clock SYS [get_ports din]\nset_output_delay 0 -max -clock SYS [get_ports dout]\nset_output_delay 0 -min -clock SYS [get_ports dout]\nset_input_transition 0.1 [get_ports din]\nset_load 0.05 [get_ports dout]\n';(case/'constraints.sdc').write_text(sdc)
 spef='''*SPEF "IEEE 1481-1998"
*DESIGN "rc_voltage_probe"
*DATE "diagnostic"
*VENDOR "minidemo"
*PROGRAM "controlled diagnostic"
*VERSION "1"
*DESIGN_FLOW "PIN_CAP NONE"
*DIVIDER /
*DELIMITER :
*BUS_DELIMITER []
*T_UNIT 1 NS
*C_UNIT 1 FF
*R_UNIT 1 OHM
*L_UNIT 1 HENRY
*D_NET n 10
*CONN
*I driver:Y O
*I load:A I
*CAP
1 driver:Y 5
2 load:A 5
*RES
1 driver:Y load:A 100
*END
''';(case/'probe.spef').write_text(spef)
 cfg=json.loads(json.dumps(db));cfg['INPUT'].update(lib_path=[str(copy) if modified_lib and Path(v)==io else v for v in libs],def_path='',verilog_path=str(case/'probe.v'),top_module='rc_voltage_probe',spef_path=str(case/'probe.spef') if rc else '',sdc_path=str(case/'constraints.sdc'));cfg['OUTPUT']['output_dir_path']=str(case);(case/'db.json').write_text(json.dumps(cfg,indent=2)+'\n')
 cmd=[sys.executable,str(Path(__file__).resolve()),'--worker','--tool-internal',str(internal),'--output',str(case)];entry={'load':load,'diagnostic_nom12':modified_lib,'with_spef':rc,'argv':cmd,'inputs':{str(p):sha(p) for p in case.iterdir() if p.is_file()}}
 with (case/'run.log').open('x') as f:ret=subprocess.run(cmd,cwd=case,stdout=f,stderr=subprocess.STDOUT,timeout=180)
 text=(case/'run.log').read_text(errors='replace');errors=[l for l in text.splitlines() if re.search(r'^Error:|^ValueError:|^RuntimeError:|^AssertionError:|\[ERROR\b',l)];entry.update(exit_code=ret.returncode,log_sha256=sha(case/'run.log'),errors=errors,rc_fallback_warnings=[re.sub(r'\x1b\[[0-9;]*m','',l) for l in text.splitlines() if 'nonbounding RC fallback' in l]);record['cases'][name]=entry;save();assert ret.returncode==0 and not errors,name
 timing=json.loads((case/'native/timing_reporter/timing_paths.json').read_text());entry['reported_paths']=[{'start':v['start_point'],'end':v['end_point'],'type':v['analysis_type'],'arrival_ns':v['arrival_ns']} for v in timing['paths'] if v['start_point']=='din' and v['end_point']=='dout'];assert {v['type'] for v in entry['reported_paths']}=={'setup','hold'};save();print(name,len(entry['rc_fallback_warnings']),entry['reported_paths'],flush=True)
assert all(sha(Path(p))==h for p,h in before.items());record['status']='COMPLETED_DIAGNOSTIC_NOT_SIGNOFF';save()
