#!/usr/bin/env python3
"""Negative controls for independent PVT policy and compiled artifacts."""
import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import acceptance as a
import timing
from common import sha

class AcceptanceTests(unittest.TestCase):
 def test_policy_rejects_missing_duplicate_and_modified_measurements(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);out=root/'post_route';out.mkdir()
   (root/'physical').mkdir()
   openroad=root/'openroad'
   fixed=[openroad,root/'physical/routed.odb',root/'backend/rv32/sta.sdc',out/'estimated.spef']
   for path in fixed:
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(path.name)
   def libs(corner):
    return [root/f'{corner}_{name}.lib' for name in ('std','sram','rom')]
   with patch.object(a,'ROOT',root),patch.object(a,'tool',return_value=str(openroad)), \
        patch.object(timing,'ROOT',root),patch.object(timing,'timing_libraries',libs), \
        patch.object(a,'timing_libraries',libs):
    record={'target_period_ns':10.,'required_corners':list(a.CORNERS),'routed':True,'wired_nets':3,'unused_nets':1,'missing_nets':0,'drc_count':0,'views':[]}
    (out/'geometry.log').write_text('ROUTED 1\nNET_COUNTS 3 1 0\n');(out/'drc.rpt').write_text('')
    for corner in a.CORNERS:
     for lib in libs(corner):
      lib.write_text(lib.name)
     suffix='10' if corner=='tt' else corner+'_10'
     log=out/f'sta_{suffix}.log'
     log.write_text('worst slack 1.0000\nworst slack 0.1000\n')
     tcl=log.with_suffix('.tcl')
     tcl.write_text(timing.timing_script(root,corner,10.))
     fixed.extend([*libs(corner),tcl])
     cmd=log.with_suffix('.command.json')
     cmd.write_text(json.dumps({'command':[str(openroad),'-threads','2','-exit',str(tcl)],
                                'exit_code':0,'log_sha256':sha(log)}))
     record['views'].append({'corner':corner,'period_ns':10.,'setup_ns':1.,'hold_ns':.1,
                             'violation_report_entries':0,'command_sha256':sha(cmd)})
    def bind():
     manifest=out/'inputs.json'
     manifest.write_text(json.dumps({'inputs':{str(path):sha(path) for path in fixed}}))
     record['inputs_sha256']=sha(manifest)
    bind()
    self.assertTrue(a.post_route(root,record,root))
    for name in ['drop','duplicate','period','slack','drc','count']:
     bad=copy.deepcopy(record)
     if name=='drop':bad['required_corners']=['tt'];bad['views']=bad['views'][:1]
     if name=='duplicate':bad['views'].append(bad['views'][0])
     if name=='period':bad['target_period_ns']=20.
     if name=='slack':bad['views'][0]['hold_ns']=.5
     if name=='drc':bad['drc_count']=1
     if name=='count':bad['wired_nets']=4
     with self.assertRaises(AssertionError,msg=name):a.post_route(root,bad,root)
    for path in [*fixed,out/'sta_10.command.json',out/'sta_10.log',out/'inputs.json']:
     original=path.read_bytes()
     path.write_bytes(original+b' ')
     with self.assertRaises(AssertionError,msg=str(path)):a.post_route(root,record,root)
     path.write_bytes(original)
    tcl=out/'sta_ss125_10.tcl'
    original=tcl.read_text()
    for lib,wrong in zip(libs('ss125'),libs('tt')):
     tcl.write_text(original.replace(str(lib),str(wrong)))
     bind()
     with self.assertRaisesRegex(AssertionError,'Wrong timing inputs'):a.post_route(root,record,root)
    tcl.write_text(original);bind()
    self.assertTrue(a.post_route(root,record,root))

 def test_prelayout_view_identity_and_replay(self):
  import prelayout as pre
  from common import dump
  with tempfile.TemporaryDirectory() as d:
   base=Path(d).resolve()
   out=base/'sta';out.mkdir()
   sta=base/'sta_tool';sta.write_text('tool')
   def libs(corner):
    return [base/f'{corner}_{name}.lib' for name in ('std','sram','io')]
   def internal(corner):
    return libs(corner)[:2]+[base/f'{corner}_rom.lib']
   with patch.object(pre,'libraries',libs),patch.object(pre,'timing_libraries',internal),patch.object(pre,'tool',return_value=str(sta)):
    record={'status':'RECORDED','views':[]}
    for boundary,top in pre.TOPS.items():
     net,sdc=pre.sources(base,boundary)
     net.parent.mkdir()
     net.write_text('  wire signed [3:0] net;\n')
     (out/f'{boundary}.v').write_text('  wire [3:0] net;\n')
     model={'cells':{'reset_ff':{'type':'DFF'}}}
     dump(out/f'{boundary}.after.json',{'modules':{top:model}})
     (out/f'{boundary}.sdc').write_text(pre.constraints(out,boundary,sdc))
     for corner in pre.CORNERS:
      case=out/f'{boundary}_{corner}';case.mkdir()
      tcl=case/'run.tcl';tcl.write_text(pre.script(out,boundary,corner))
      for lib in pre.views(boundary,corner):lib.write_text(lib.name)
      files=pre.inputs(base,boundary,corner)
      dump(case/'inputs.json',{'inputs':{str(p.resolve()):sha(p) for p in files},'pdk_commit':pre.PDK_SHA})
      log=case/'sta.log'
      log.write_text('CONSTRAINT_AUDIT\nWarning: There are 1 unconstrained endpoints.\n  spi_sck\n'
                     'SETUP_PATHS\n2.0000 slack (MET)\nHOLD_PATHS\n-0.0120 slack (VIOLATED)\nELECTRICAL_RULES\n')
      dump(case/'sta.command.json',{'command':[str(sta),'-exit',str(tcl)],'exit_code':0,
                                    'cwd':str(pre.ROOT),'log_sha256':sha(log)})
      row=pre.measure(case,boundary,corner)
      dump(case/'results.json',row)
      record['views'].append(row)
    endpoint=out/'constraint_audit.json'
    dump(endpoint,pre.classify(base))
    pre.audit(base,record)
    for kind in ['drop','duplicate','slack','period','violations']:
     bad=copy.deepcopy(record)
     rows=bad['views']
     if kind=='drop':rows.pop()
     if kind=='duplicate':rows[-1]=rows[0]
     if kind=='slack':rows[0]['hold_ns']=.001
     if kind=='period':rows[0]['period_ns']=11.
     if kind=='violations':rows[0]['violation_report_entries']=0
     with self.assertRaises(AssertionError,msg=kind):pre.audit(base,bad)
    case=out/'chip_ss125'
    for path,old,new in [(case/'run.tcl','ss125_rom.lib','tt_rom.lib'),
                         (case/'sta.command.json','-exit','-help'),(case/'sta.log','-0.0120','+1.0120'),
                         (out/'soc.sdc','SYS_PERIOD_NS','OVERRIDE'),(out/'chip.v','net','net2'),
                         (endpoint,'Related generated clock output','other'),(libs('ss125')[2],'io','modified')]:
     original=path.read_text()
     self.assertIn(old,original)
     path.write_text(original.replace(old,new))
     with self.assertRaises(AssertionError,msg=str(path)):pre.audit(base,record)
     path.write_text(original)
    pre.audit(base,record)

 def test_previous_audit(self):
  from summarize import check_previous_audit
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);prior=root/'audit.json'
   evidence={'post_route/sta_10.tcl':'abc'}
   prior.write_text(json.dumps({'run':root.name,'evidence_sha256':evidence}))
   check_previous_audit(root,prior,evidence)
   with self.assertRaises(AssertionError):check_previous_audit(root,prior,{})
   with self.assertRaises(AssertionError):check_previous_audit(root/'other',prior,evidence)

 def test_compiled_binary_models_and_logs_are_bound(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);src=root/'model.v';src.write_text('module model; endmodule\n')
   binary=root/'sim';binary.write_bytes(b'compiled binary');log=root/'sim.build.log';log.write_text('compile passed\n')
   tool=root/'compiler';tool.write_text('compiler\n')
   r={'status':'PASS_COMPILED_INPUTS','binary_sha256':sha(binary),'build_log_sha256':sha(log),'inputs':{'sources':{'model.v':sha(src)},'tools':{str(tool):sha(tool)}}}
   (root/'sim.manifest.json').write_text(json.dumps(r))
   with patch.object(a,'ROOT',root):
    self.assertTrue(a.compiled(binary,root))
    for p in [src,binary,log,tool]:
     original=p.read_bytes();p.write_bytes(b'changed')
     with self.assertRaises(AssertionError,msg=str(p)):a.compiled(binary,root)
     p.write_bytes(original)
if __name__=='__main__':unittest.main()
