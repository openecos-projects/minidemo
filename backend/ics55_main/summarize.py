#!/usr/bin/env python3
"""Bind the recorded evaluation to immutable evidence and current inputs."""
import argparse
import prelayout
import json
from pathlib import Path
import re
from run_layout import backend_inputs, run_dir
from common import ROOT, PDK_SHA, ROM_NAME, ROM, dump, sha
from acceptance import CORNERS, PERIOD_NS, mapping_artifacts, post_route


def input_path(path, source_root=ROOT):
    path=Path(path).resolve()
    if path.is_relative_to(ROOT):
        relative=path.relative_to(ROOT)
        if relative.parts[0] not in ['build','out','.local']:
            return source_root/relative
    return path


def verify_input_record(record, source_root=ROOT):
    for path,digest in record['inputs'].items():
        assert sha(input_path(path,source_root))==digest,f'Input changed: {path}'


def check_previous_audit(base, prior, evidence):
    previous=json.loads(Path(prior).read_text())
    assert previous['run']==base.name,'Audit refers to another run'
    assert previous['evidence_sha256']==evidence,'Evidence changed since the previous audit'


def summarize(base, output=None, source_root=ROOT, previous_audit=None):
    def checked_sha(path):return sha(input_path(path,source_root))
    def verify(record):verify_input_record(record,source_root)
    def read(name):return json.loads((base/name).read_text())
    for name in ['chip','physical','verification','parasitic_audit']:
        verify(read(name+'/inputs.json'))
    sta=read('sta/results.json')
    prelayout.audit(base,sta,source_root)
    synthesis_record=read('synthesis/manifest.json')
    for name,digest in synthesis_record['sources'].items():
        assert checked_sha(ROOT/name)==digest,name
    if 'inputs' in synthesis_record:verify(synthesis_record)
    for name,digest in synthesis_record.get('artifacts',{}).items():
        assert sha(base/'synthesis'/name)==digest,name
    for name,digest in read('physical/results.json')['artifacts'].items():
        assert sha(base/'physical'/name)==digest,name
    eq=read('equivalence/results.json')
    for path,digest in eq['inputs'].items():assert checked_sha(path)==digest,path
    assert eq['status']=='PASS_COMPOSITIONAL_EQUIVALENCE'
    assert set(eq['negative_controls_detected'])=={'ff_data','ff_clock','ff_enable','sram_config','rom_address','tie_polarity','top_output'}
    verification=read('verification/results.json')
    assert verification['status']=='PASS_FUNCTIONAL_MAPPING'
    mapping_artifacts(base,verification,source_root)
    assert read('parasitic_audit/results.json')['status']=='PASS_REQUIRED_CONNECTION_COVERAGE'
    for name in ['cdg_io','cdg_fixed_output']:
        record=read(f'verification/{name}/results.json')
        assert record['result']=='PASS'
        for path,digest in record['inputs'].items():assert checked_sha(ROOT/path)==digest,path
    original=read('run.json') if (base/'run.json').exists() else {
        'source_base_commit':read('physical/inputs.json')['git_commit'],
        'limits':{'source':'Run via limited.py to enforce the documented limits.'}}
    if 'yosys_libexec_path' in original:
        assert sha(original['yosys_libexec_path'])==original['yosys_libexec_sha256']
    physical=read('post_route/results.json')
    post_route(base,physical,source_root)
    target_period=PERIOD_NS
    required_corners=set(CORNERS)
    target_views=[v for v in physical['views'] if v['period_ns']==target_period]
    assert {v.get('corner','tt') for v in target_views}==required_corners,'Missing required library corner'
    verify(read('post_route/inputs.json'))
    clean=(physical['routed'] and physical['missing_nets']==0 and physical['drc_count']==0
           and all(v['setup_ns']>=0 and v['hold_ns']>=0 and v['violation_report_entries']==0
                   for v in target_views))
    stats={}
    for stage,top in [('synthesis','rv32_soc'),('chip','rv32_asic_top')]:
        mod=read(stage+'/stats.json')['modules']['\\'+top]
        pseudo=sum(n for t,n in mod['num_cells_by_type'].items() if t.startswith('$'))
        assert all(t=='$scopeinfo' for t in mod['num_cells_by_type'] if t.startswith('$'))
        cell_types=mod['num_cells_by_type']
        rom_count=cell_types.get(ROM_NAME,cell_types.get('\\'+ROM_NAME,0))
        assert rom_count==1,(top,cell_types)
        stats[top]={'instances':mod['num_cells']-pseudo,'area_um2':mod['area'],
                    'excluded_scope_metadata':pseudo,'sram_macros':32,'rom_macros':rom_count}
    evidence=[]
    for stage in ['synthesis','chip','sta','physical','post_route','verification','equivalence','parasitic_audit']:
        for command in (base/stage).rglob('*.command.json'):
            record=json.loads(command.read_text())
            log=command.with_name(command.name.removesuffix('.command.json')+'.log')
            assert record['exit_code']==0 and sha(log)==record['log_sha256'],command
            evidence.append(command)
        evidence.extend(p for p in (base/stage).rglob('*')
                        if p.is_file() and (p.name in ['results.json','inputs.json','stats.json','manifest.json',
                            'constraint_audit.json','synth.ys','synth.log','executed_flow.tcl','config.tcl','rc.json',
                            'rtl_chip.log','gate_6000.log','gate_7000.log','drc.rpt']
                            or (stage in ['sta','post_route'] and p.suffix in ['.tcl','.sdc','.log'])))
    fingerprints={str(p.relative_to(source_root)):checked_sha(p) for p in sorted((source_root/'backend/ics55_main').glob('*'))
                  if p.suffix in ['.py','.tcl']}
    for name in ['sim/rv32/soc_synth.py','sim/rv32/main.cpp','backend/physical/equivalence.py']:
        fingerprints[name]=checked_sha(ROOT/name)
    resources={}
    for stage in ['chip','physical_cts_snapshot','physical','post_route','verification','equivalence']:
        for path in (base/stage).glob('*.resources.txt'):
            text=path.read_text()
            peak=re.search(r'Maximum resident set size \(kbytes\): (\d+)',text)
            elapsed=re.search(r'Elapsed \(wall clock\) time \(h:mm:ss or m:ss\): ([^\n]+)',text)
            if peak and elapsed:
                resources[str(path.relative_to(base))]={'peak_process_rss_kib':int(peak[1]),'wall_time':elapsed[1]}
    report={
        'status':('INTERNAL_MULTICORNER_ROUTE_CHECKS_CLEAN' if len(required_corners)>1 else 'INTERNAL_TT_ROUTE_CHECKS_CLEAN') if clean else 'NOT_CLOSED',
        'run':base.name,'source_base_commit':original['source_base_commit'],'pdk_commit':PDK_SHA,
        'limits':original['limits'],'synthesis':stats,
        'tool_identification':{
            'yosys':read('synthesis/stats.json')['creator'],
            'yosys_actual_executable_sha256':original.get('yosys_libexec_sha256'),
            'openroad':(base/'physical/flow.log').read_text().splitlines()[0],
            'opensta':(base/'sta/soc_tt/sta.log').read_text().splitlines()[0],
            'verilator':verification.get('verilator_version') or re.search(r'Verilator 5\.[^\n]+',(base/'verification/gate_build.log').read_text())[0]},
        'stage_resource_measurements':resources,
        'prelayout_sta':[{k:v for k,v in view.items() if k!='warnings'} for view in sta['views']],
        'constraint_audit':'PASS_EXPLICIT_ENDPOINT_AUDIT',
        'physical':{k:v for k,v in physical.items() if k not in ['views','geometry_warnings']},
        'physical_rule_warnings':physical['geometry_warnings'],
        'post_route_sta':[{k:v for k,v in view.items() if k!='warnings'} for view in physical['views']],
        'post_route_warning_counts':[len(view['warnings']) for view in physical['views']],
        'estimated_spef_coverage':read('parasitic_audit/results.json'),
        'functional_verification':verification['status'],
        'rtl_vendor_gate_cycle_match':verification.get('rtl_vendor_gate_cycle_match',False),
        'gate_program_runs':[re.search(r'SOC_RV32_PASS [^\n]+',run)[0] for run in verification['gate_runs']],
        'firmware_sha256':verification['firmware_sha256'],
        'gate_binary_sha256':verification['gate_binary_sha256'],
        'cdg_four_state_checks':{'bidirectional_cases':528,'fixed_output_checks_per_model':512,
                                 'fixed_output_models':2,'negative_controls':4},
        'physical_equivalence':{k:v for k,v in eq.items() if k!='inputs'},
        'source_tree':str(source_root),'source_fingerprints':fingerprints,
        'audit_script_sha256':sha(Path(__file__)),
        'source_binding':'Content digests; Git identifiers are informational.',
        'evidence_sha256':{str(p.relative_to(base)):sha(p) for p in sorted(set(evidence))},
        'scope':'Internal SoC signal route with typical global-route estimated RC; required library corners are listed in physical results. Full chip CDG mapping and five-corner prelayout STA. No extracted parasitics, IO/PG ring, foundry DRC/LVS or signoff claim.'}
    for prior in {base/'audit.json',base/'initial_audit.json',base/'documentation_audit.json'}:
        if prior.exists():
            check_previous_audit(base,prior,report['evidence_sha256'])
    if previous_audit:
        check_previous_audit(base,previous_audit,report['evidence_sha256'])
    output=output or base/'audit.json'
    assert not output.exists(),f'Preserve existing audit: {output}'
    dump(output,report)
    print(json.dumps({k:report[k] for k in ['status','synthesis','physical','post_route_sta']},indent=2))
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--run',required=True)
    parser.add_argument('--out',type=Path)
    parser.add_argument('--previous-audit',type=Path)
    parser.add_argument('--source-tree',type=Path,default=ROOT,help='Exact source snapshot for an archived run; defaults to current sources')
    parser.add_argument('--require-clean',action='store_true')
    args=parser.parse_args()
    output = args.out or run_dir(args.run)/'audit.json'
    report=summarize(backend_inputs(args.run),output,args.source_tree.resolve(),args.previous_audit)
    if args.require_clean and report['status']=='NOT_CLOSED':raise SystemExit('Required implementation checks remain open')
