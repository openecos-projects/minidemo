"""Independent implementation policy and immutable compiled-artifact checks."""
import json
import math
import re
from pathlib import Path
from common import ROOT, sha, slacks, tool
from timing import timing_libraries, timing_script

CORNERS = ('tt','ss125','ssm40','ff125','ffm40')
PERIOD_NS = 10.0


def source_path(path, source_root=ROOT):
    path=Path(path).resolve()
    if path.is_relative_to(ROOT):
        rel=path.relative_to(ROOT)
        if rel.parts[0] not in ['build','out','.local']:
            return source_root/rel
    return path


def compiled(binary, source_root=ROOT):
    binary=Path(binary)
    record=json.loads(binary.with_name(binary.name+'.manifest.json').read_text())
    assert record['status']=='PASS_COMPILED_INPUTS'
    assert sha(binary)==record['binary_sha256'],f'Changed compiled binary: {binary}'
    assert sha(binary.with_name(binary.name+'.build.log'))==record['build_log_sha256']
    for name,digest in record['inputs']['sources'].items():
        assert sha(source_path(ROOT/name,source_root))==digest,f'Changed compiled source: {name}'
    for name,digest in record['inputs']['tools'].items():
        assert sha(name)==digest,f'Changed compiler/tool: {name}'
    return record


def mapping_artifacts(base, record, source_root=ROOT):
    out=base/'verification';sim=out/'simulation'
    assert record['rtl_vendor_gate_cycle_match'] is True
    assert sha(out/'gate/Vrv32_soc.manifest.json')==record['gate_manifest_sha256']
    assert sha(out/'gate/Vrv32_soc')==record['gate_binary_sha256']
    assert sha(sim/'firmware.bin')==record['firmware_sha256']
    for binary in [out/'gate/Vrv32_soc',sim/'obj/Vrv32_soc',sim/'vendor/Vrv32_soc',sim/'chip/Vrv32_asic_test',sim/'firmware.elf']:
        compiled(binary,source_root)
    # Gate models and generated netlist are required compiled sources.
    manifest=json.loads((out/'gate/Vrv32_soc.manifest.json').read_text())['inputs']['sources']
    for name in ['soc.v','cells.v']:
        path=(out/name).resolve()
        assert str(path.relative_to(ROOT)) in manifest,f'Model absent from compile manifest: {name}'
    for path in [out/'rom_model_verilator.v',ROOT/'ip/bootrom/sim/verilator_model.py']:
        assert str(path.resolve().relative_to(ROOT)) in manifest,f'ROM adapter absent from compile manifest: {path.name}'
    for path in [ROOT/'lib/rom/ics55_ecos_rom_1024x32_m8_b1_vt1_ports/ics55_ecos_rom_1024x32_m8_b1_vt1_ports.v',
                 ROOT/'lib/rom/ics55_ecos_rom_1024x32_m8_b1_vt1_ports/ics55_ecos_rom_1024x32_m8_b1_vt1_ports.romcode']:
        assert str(path.relative_to(ROOT)) in manifest,f'Generated ROM model/data absent from compile manifest: {path.name}'
    for delay in [6000,7000]:
        expected=record['rtl_reference'][str(delay)]
        for profile in ['obj','vendor','gate']:
            text=(out/f'{profile}_{delay}.log').read_text()
            match=re.search(r'SOC_RV32_PASS [^\n]+',text)
            assert match and match[0]==expected,(profile,delay)
    return True


def post_route(base, record, source_root=ROOT):
    out=base/'post_route'
    manifest=out/'inputs.json'
    assert record['inputs_sha256']==sha(manifest),'Changed post-route manifest'
    inputs=json.loads(manifest.read_text())['inputs']
    def bound(path):
        assert inputs.get(str(path.resolve()))==sha(source_path(path,source_root)),path

    openroad=Path(tool('openroad'))
    for path in [openroad,base/'physical/routed.odb',ROOT/'backend/rv32/sta.sdc',out/'estimated.spef']:
        bound(path)
    assert record['target_period_ns']==PERIOD_NS,'Changed required system period'
    assert len(record['required_corners'])==len(CORNERS) and set(record['required_corners'])==set(CORNERS),'Missing required library corner'
    views=record['views']
    required={(c,PERIOD_NS) for c in CORNERS}
    selected=[(v['corner'],v['period_ns']) for v in views if v['period_ns']==PERIOD_NS]
    assert len(selected)==len(required) and set(selected)==required,'Missing or duplicated required timing view'
    assert len({(v['corner'],v['period_ns']) for v in views})==len(views),'Duplicated timing view'
    for v in views:
        assert v['corner'] in CORNERS and math.isfinite(v['period_ns']) and v['period_ns']>0
        assert all(math.isfinite(v[k]) for k in ['setup_ns','hold_ns'])
        suffix=f"{v['period_ns']:g}" if v['corner']=='tt' else f"{v['corner']}_{v['period_ns']:g}"
        path=base/'post_route'/f'sta_{suffix}.log'
        measured=slacks(path.read_text())
        for k in ['setup_ns','hold_ns','violation_report_entries']:
            assert v[k]==measured[k],f'Report/log disagreement: {path} {k}'
        tcl=path.with_suffix('.tcl')
        bound(tcl)
        for lib in timing_libraries(v['corner']):
            bound(lib)
        assert tcl.read_text()==timing_script(base,v['corner'],v['period_ns']),f'Wrong timing inputs: {tcl}'
        command=tcl.with_suffix('.command.json')
        assert sha(command)==v['command_sha256'],command
        invocation=json.loads(command.read_text())
        assert invocation['command']==[str(openroad),'-threads','2','-exit',str(tcl)],command
        assert invocation['exit_code']==0 and invocation['log_sha256']==sha(path),path
    geometry=(base/'post_route/geometry.log').read_text()
    assert record['routed']==('ROUTED 1' in geometry)
    counts=re.search(r'NET_COUNTS (\d+) (\d+) (\d+)',geometry);assert counts
    assert [record[k] for k in ['wired_nets','unused_nets','missing_nets']]==list(map(int,counts.groups()))
    assert record['drc_count']==(base/'post_route/drc.rpt').read_text().count('violation type:')
    return True
