"""Internal SoC 9T placement/routing with estimated RC; no extraction."""
import collections
import json
import os
from pathlib import Path
import re
import sys
import checkpoint
from common import ROOT, MEM, MEM_NAME, ROM, ROM_NAME, dump, libraries, manifest, pdk, rom_library, run, sha, slacks, structural_netlist, tool, verify


def estimated_rc(tech, captable, out):
    """Reference-wire Cg+Cl+Cr from the published table, with coupling grounded.

    Table length is um and values are fF/um. This is a nominal reference-wire
    approximation, not geometry extraction or a bound on coupling effects.
    """
    tables={};current=None
    for line in captable.read_text().splitlines():
        if line.startswith(('P ','C ','F ')):
            current=None
            m=re.fullmatch(r'P (MET[1-5]|T4M2) SUBSTRATE - ([\d.]+)',line)
            if m:
                current=m[1];tables[current]={'width_um':float(m[2]),'points':[]}
        elif current:
            try:values=list(map(float,line.split()))
            except ValueError:continue
            if len(values)==5 and values[0]>0 and abs(values[0]-values[1])<1e-8:
                tables[current]['points'].append((values[0],sum(values[2:])))
    data={};tcl=[]
    for layer in ['MET1','MET2','MET3','MET4','MET5','T4M2']:
        block=re.search(r'^LAYER '+layer+r'\s*\n(.*?)^END '+layer+r'\s*$',tech,re.S|re.M)[1]
        width=float(re.search(r'\bWIDTH\s+([\d.]+)',block)[1])
        pitch=float(re.search(r'\bPITCH\s+([\d.]+)',block)[1]);spacing=pitch-width
        sheet=float(re.search(r'RESISTANCE RPERSQ\s+([\d.]+)',block)[1])
        ref=tables[layer];points=sorted(ref['points'])
        assert abs(width-ref['width_um'])<1e-6,(layer,width,ref['width_um'])
        assert points[0][0]<=spacing<=points[-1][0],(layer,spacing)
        cap=None
        for (x0,y0),(x1,y1) in zip(points,points[1:]):
            if x0<=spacing<=x1:
                cap=(y0+(y1-y0)*(spacing-x0)/(x1-x0))/1000;break
        assert cap and cap>0
        data[layer]={'width_um':width,'spacing_um':spacing,'resistance_ohm_um':sheet/width,
                     'capacitance_pf_um':cap,'capacitance_model':'substrate reference with both same-layer neighbors; grounded coupling'}
        tcl.append(f'set_layer_rc -layer {layer} -resistance {sheet/width/1000:.12g} -capacitance {cap:.12g}')
    (out/'rc.tcl').write_text('\n'.join(tcl)+'\n');dump(out/'rc.json',data)


def checkpoint_digest(log):
    matches=re.findall(r'^PRE_DETAIL_SHA256 ([0-9a-f]{64})$',log,re.M)
    return matches[0] if len(matches)==1 else None


def physical(base,resume_cts=None):
    out=base/'physical';out.mkdir()
    pd=pdk();std,memory,_=libraries()
    files={'TECH_LEF':pd/'prtech/techLEF/N551P6M.lef',
        'STD_LEF':pd/'IP/STD_cell/ICsprout55_SC9T_BASIC_SVT/lef/ICsprout55_9TSVT_basic.lef',
        'SRAM_LEF':MEM/(MEM_NAME+'.lef'),'STD_LIB':std,'SRAM_LIB':memory,
        'ROM_LEF':ROM/(ROM_NAME+'.lef'),'ROM_GDS':ROM/(ROM_NAME+'.gds'),'ROM_LIB':rom_library('tt'),
        'CAP_TABLE':pd/'techfile/ICsprout55_TYP.captab',
        'SDC':ROOT/'backend/rv32/sta.sdc','NETLIST':base/'synthesis/soc.v'}
    sources=json.loads((base/'synthesis/manifest.json').read_text())['sources']
    for path,digest in sources.items():assert sha(ROOT/path)==digest
    flow=ROOT/'backend/ics55_main/physical.tcl'
    if resume_cts:
        parent=Path(resume_cts)
        if not parent.is_absolute():parent=base/parent
        parent=parent.resolve()
        prior_artifacts=json.loads((parent/'results.json').read_text())['artifacts']
        for name in ['cts.odb','executed_flow.tcl']:
            assert sha(parent/name)==prior_artifacts[name],f'Changed checkpoint: {name}'
        previous=json.loads((parent/'inputs.json').read_text())
        for key,path in files.items():
            prior_path=parent.parent/'synthesis/soc.v' if key=='NETLIST' else path
            assert previous['inputs'][str(prior_path.resolve())]==sha(path),path
        files.update(RESUME_CTS=parent/'cts.odb',PARENT_INPUTS=parent/'inputs.json',PARENT_FLOW=parent/'executed_flow.tcl')
    corners=['tt','ss125','ssm40','ff125','ffm40']
    for corner in corners:
        std_corner,mem_corner,_=libraries(corner)
        files['STD_LIB_'+corner]=std_corner;files['SRAM_LIB_'+corner]=mem_corner;files['ROM_LIB_'+corner]=rom_library(corner)
    clock_repair=ROOT/'backend/ics55_main/clock_fanout.tcl'
    electrical_repair=ROOT/'backend/ics55_main/electrical_repair.tcl'
    files.update(PYTHON=Path(sys.executable),CHECKPOINT_SCRIPT=Path(checkpoint.__file__))
    tracked=[*files.values(),flow,clock_repair,electrical_repair,Path(__file__),
             ROOT/'backend/ics55_main/common.py',Path(tool('openroad')),Path(tool('yosys'))]
    tech=files['TECH_LEF'].read_text()
    # This unused NDR references MET1_POLY, absent from the released tech LEF.
    tech,count=re.subn(r'NONDEFAULTRULE DefaultTaper\n.*?END DefaultTaper\n','',tech,flags=re.S)
    assert count==1 and 'USEVIARULE MET1_POLY' not in tech
    (out/'tech.lef').write_text(tech)
    estimated_rc(tech,files['CAP_TABLE'],out)
    net=structural_netlist(files['NETLIST'],out/'input.v')
    config={**files,'NETLIST':net,'TECH_LEF':out/'tech.lef','OUT':out,'RC_TCL':out/'rc.tcl',
            'PERIOD':10.0,'DENSITY':0.35,'THREADS':8,'ITERATIONS':20,
            'CORNERS':' '.join(corners),'CLOCK_FANOUT_TCL':clock_repair,'ELECTRICAL_REPAIR_TCL':electrical_repair}
    (out/'config.tcl').write_text(''.join(f'set {k} {{{v}}}\n' for k,v in config.items()))
    (out/'executed_flow.tcl').write_bytes(flow.read_bytes())
    inputs=manifest(out,[*tracked,net,out/'config.tcl',out/'rc.tcl',out/'tech.lef',out/'executed_flow.tcl'])
    env=dict(os.environ,PHYSICAL_CONFIG=str(out/'config.tcl'),OMP_NUM_THREADS='8',OPENBLAS_NUM_THREADS='1')
    cpus=','.join(map(str,sorted(os.sched_getaffinity(0))[:8]))
    try:
        log=run(['taskset','-c',cpus,tool('openroad'),'-threads','8','-exit',out/'executed_flow.tcl'],out/'flow.log',timeout=3600,env=env)
        assert 'DETAIL_COMPLETE' in log
        checkpoint.check(out,checkpoint_digest(log))
    except Exception:
        log=(out/'flow.log').read_text()
        dump(out/'results.json',{'status':'FLOW_FAILED','completed':False,'log':'flow.log',
             'log_sha256':sha(out/'flow.log'),'checkpoint_sha256':checkpoint_digest(log)})
        raise
    verify(inputs)
    for path,digest in sources.items():assert sha(ROOT/path)==digest
    drc=(out/'drc.rpt').read_text()
    result={'status':'ROUTED_REQUIRES_INDEPENDENT_CHECK','completed':True,
            'checkpoint_sha256':checkpoint_digest(log),'log_sha256':sha(out/'flow.log'),
            'router_drc_count':drc.count('violation type:'),'pdk_inputs_sha256':sha(out/'inputs.json'),
            'scope':'Internal SoC signal route, five library corners, typical table-based estimated RC. No IO ring/PG/foundry signoff or parasitic extraction.',
            'artifacts':{f.name:sha(f) for f in out.iterdir() if f.suffix in ['.odb','.v','.def','.spef','.tcl','.json','.rpt'] and f.name!='results.json'}}
    dump(out/'results.json',result);print('PHYSICAL_ROUTED',result['router_drc_count'],flush=True)


def post_route(base):
    from timing import timing_libraries, timing_script
    parent=base/'physical';out=base/'post_route';out.mkdir()
    prior=json.loads((parent/'results.json').read_text());assert prior['completed']
    for f,digest in prior['artifacts'].items():assert sha(parent/f)==digest
    candidates=[parent/name for name in ['route_estimate_tt.spef','route_estimate_default.spef','route_estimate.spef']]
    original=next((path for path in candidates if path.exists()),None)
    assert original is not None,'Missing estimated RC output'
    raw=original.read_text();assert '*DELIMITER :' in raw
    raw,converted=re.subn(r'(?<=\S)/([A-Za-z_][\w]*(?:\[\d+\])?)(?=\s)',r':\1',raw)
    spef=out/'estimated.spef';spef.write_text(raw)
    common=f'source {{{parent}/config.tcl}}\nread_liberty $STD_LIB\nread_liberty $SRAM_LIB\nread_liberty $ROM_LIB\n'
    negative=out/'unrouted.tcl'
    negative.write_text(common+f'read_db {{{parent}/pre_detail.odb}}\nputs "UNROUTED [design_is_routed]"\nexit\n')
    log=run([tool('openroad'),'-exit',negative],out/'unrouted.log')
    assert 'UNROUTED 0' in log
    geometry=out/'geometry.tcl'
    geometry.write_text(common+f'''read_db {{{parent}/routed.odb}}
puts "ROUTED [design_is_routed -verbose]"
puts "INSTANCES [llength [[ord::get_db_block] getInsts]]"
report_design_area
set missing 0
set unused 0
set wired 0
foreach net [[ord::get_db_block] getNets] {{
 if {{[$net getWire] eq "NULL"}} {{
  set pins [expr {{[llength [$net getITerms]]+[llength [$net getBTerms]]}}]
  if {{$pins>1}} {{puts "MISSING [$net getName]"; incr missing}} else {{incr unused}}
 }} else {{incr wired}}
}}
puts "NET_COUNTS $wired $unused $missing"
drt::check_drc -output_file {{{out}/drc.rpt}}
exit
''')
    log=run([tool('openroad'),'-threads','8','-exit',geometry],out/'geometry.log')
    drc=(out/'drc.rpt').read_text();counts=re.search(r'NET_COUNTS (\d+) (\d+) (\d+)',log)
    assert counts
    result={'routed':'ROUTED 1' in log,'unrouted_negative_rejected':True,
        'wired_nets':int(counts[1]),'unused_nets':int(counts[2]),'missing_nets':int(counts[3]),
        'instances':int(re.search(r'INSTANCES (\d+)',log)[1]),
        'area_um2':float(re.search(r'Design area ([\d.]+) u\^2',log)[1]),
        'drc_count':drc.count('violation type:'),
        'drc_types':dict(collections.Counter(re.findall(r'violation type:\s*([^\n]+)',drc))),
        'geometry_warnings':[s for s in log.splitlines() if '[WARNING ' in s],
        'converted_spef_pin_delimiters':converted,'views':[],
        'scope':'Reloaded final internal SoC database. Pre-detail global-route RC estimate, no extraction; no IO/PG/OCV/foundry signoff.'}
    corners=['tt','ss125','ssm40','ff125','ffm40']
    audit_files=[parent/'routed.odb',parent/'config.tcl',parent/'results.json',original,
                 ROOT/'backend/rv32/sta.sdc',Path(__file__),ROOT/'backend/ics55_main/common.py',Path(tool('openroad'))]
    audit_files.extend([spef,negative,geometry,parent/'pre_detail.odb',ROOT/'backend/ics55_main/timing.py'])
    for corner in corners:
        audit_files.extend(timing_libraries(corner))
    scripts = {}
    for corner,period in [(c,10.) for c in corners]+[('tt',8.),('tt',6.666667)]:
        suffix=f'{period:g}' if corner=='tt' else f'{corner}_{period:g}'
        tcl=out/f'sta_{suffix}.tcl'
        tcl.write_text(timing_script(base,corner,period))
        scripts[corner,period]=tcl
    inputs=manifest(out,[*audit_files,*scripts.values()])
    result['inputs_sha256']=sha(out/'inputs.json')
    result['required_corners']=corners
    result['target_period_ns']=10.0
    result['rc_model']='Typical global-route estimated RC at all library corners; no extraction or OCV.'
    for (corner,period),tcl in scripts.items():
        text=run([tool('openroad'),'-threads','2','-exit',tcl],tcl.with_suffix('.log'))
        result['views'].append({'corner':corner,'period_ns':period,**slacks(text),
            'command_sha256':sha(tcl.with_suffix('.command.json'))})
    verify(inputs)
    result['status']='RECORDED_POST_ROUTE'
    dump(out/'results.json',result)
    print(json.dumps(result,ensure_ascii=False,indent=2),flush=True)
