"""Construct and independently replay the two-boundary OpenSTA evidence."""
import json
import re
from pathlib import Path

from acceptance import CORNERS, PERIOD_NS, source_path
from common import ROOT, PDK_SHA, libraries, sha, tool
from constraint_audit import classify
from timing import timing_libraries

TOPS = {'soc': 'rv32_soc', 'chip': 'rv32_asic_top'}


def sources(base, boundary):
    if boundary == 'soc':
        return base/'synthesis/soc.v', ROOT/'backend/rv32/sta.sdc'
    return base/'chip/chip.v', ROOT/'backend/rv32/chip_sta.sdc'


def constraints(out, boundary, source_sdc):
    # Preserve interface budgets and exceptions. Resolve the wrapper cell
    # names from this mapping rather than relying on old reset FF names.
    text=source_sdc.read_text().replace('H7CR','9TSVT').replace('N55','CDG')
    if boundary=='chip':
        # write_verilog assigns short names to internal $ cells. Inspect
        # the re-read exported netlist, whose names STA actually sees.
        mapped=out/'chip.after.json'
        model=json.loads(mapped.read_text())['modules'][TOPS[boundary]]
        wrappers=[name for name,cell in model['cells'].items()
                  if cell['type'] not in ('PDBSDU','$scopeinfo') and not name.startswith('u_soc.')]
        assert wrappers and all(re.fullmatch(r'[A-Za-z0-9_]+',name) for name in wrappers)
        old='{u_soc.*/* chip_buf_*/* reset_sync_*/*}'
        assert text.count(old)==1
        text=text.replace(old,'{u_soc.*/* '+' '.join(name+'/*' for name in wrappers)+'}')
        text=text.replace('limits (5 ns),','limits,')
        text=text.replace('Native open-drain I2C: data control stays timed;',
                          'CDG open-drain I2C: output-enable control stays timed;')
        text=text.replace('Dynamic output-enable characterization supports up to 0.5 pF external load.',
                          'Board-level GPIO load assumption is 0.5 pF; use actual pad Liberty limits.')
    return text


def views(boundary, corner):
    return timing_libraries(corner) + (libraries(corner)[2:3] if boundary == 'chip' else [])


def script(out, boundary, corner):
    return '\n'.join([
        *(f'read_liberty {{{lib}}}' for lib in views(boundary,corner)),
        f'read_verilog {{{out}/{boundary}.v}}', f'link_design {TOPS[boundary]}',
        f'set SYS_PERIOD_NS {PERIOD_NS}', f'source {{{out}/{boundary}.sdc}}',
        'puts "CONSTRAINT_AUDIT"', 'check_setup -verbose',
        'puts "SETUP_PATHS"', 'report_checks -path_delay max -group_count 5 -digits 4',
        'puts "HOLD_PATHS"', 'report_checks -path_delay min -group_count 5 -digits 4',
        'puts "ELECTRICAL_RULES"', 'report_check_types -all_violators -digits 4', 'exit'])+'\n'


def inputs(base, boundary, corner):
    out = base/'sta'
    drivers = ['common.py','run.py','prelayout.py','timing.py','acceptance.py','constraint_audit.py']
    return [*sources(base,boundary), out/f'{boundary}.v', out/f'{boundary}.after.json',
            out/f'{boundary}.sdc', out/f'{boundary}_{corner}/run.tcl',
            *views(boundary,corner), Path(tool('sta')), Path(tool('yosys')),
            *(ROOT/'backend/ics55_main'/name for name in drivers)]


def measure(case, boundary, corner):
    log = (case/'sta.log').read_text()
    assert not re.search(r'^(?:Error:|\[ERROR )',log,re.M), case
    marks = ['CONSTRAINT_AUDIT','SETUP_PATHS','HOLD_PATHS','ELECTRICAL_RULES']
    assert re.findall('^('+'|'.join(marks)+')$',log,re.M) == marks, case
    values = {}
    for key,start,end in [('setup_ns','SETUP_PATHS','HOLD_PATHS'),('hold_ns','HOLD_PATHS','ELECTRICAL_RULES')]:
        block = log.split(start+'\n')[1].split(end+'\n')[0]
        margins = [float(v) for v in re.findall(r'(-?\d+\.\d+)\s+slack \(',block)]
        assert margins, f'Missing paths in {case}'
        values[key] = min(margins)
    return {'boundary':boundary, 'corner':corner, 'period_ns':PERIOD_NS, **values,
            'violation_report_entries':log.count('(VIOLATED)'),
            'warnings':[s for s in log.splitlines() if 'Warning:' in s],
            'inputs_sha256':sha(case/'inputs.json'), 'command_sha256':sha(case/'sta.command.json')}


def audit(base, record, source_root=ROOT):
    # A geometry-only repair may share the original logical stage directories.
    out = (base/'sta').resolve()
    required = {(b,c) for b in TOPS for c in CORNERS}
    reported = [(v['boundary'],v['corner']) for v in record['views']]
    assert record['status']=='RECORDED' and len(reported)==len(required) and set(reported)==required, 'Incomplete or duplicate prelayout views'
    for boundary in TOPS:
        net,sdc = sources(base,boundary)
        normalized = re.sub(r'(?m)^(\s*wire) signed ',r'\1 ',net.read_text())
        assert (out/f'{boundary}.v').read_text()==normalized, 'Changed normalized netlist'
        expected = constraints(out,boundary,source_path(sdc,source_root))
        assert (out/f'{boundary}.sdc').read_text()==expected, 'Changed timing constraints'
    for row in record['views']:
        boundary,corner = row['boundary'],row['corner']
        case = out/f'{boundary}_{corner}'
        tcl = case/'run.tcl'
        assert tcl.read_text()==script(out,boundary,corner), f'Wrong timing inputs: {tcl}'
        bound = json.loads((case/'inputs.json').read_text())
        expected = {str(p.resolve()):sha(source_path(p,source_root)) for p in inputs(base,boundary,corner)}
        assert bound['pdk_commit']==PDK_SHA and bound['inputs']==expected, f'Prelayout inputs changed: {case}'
        invocation = json.loads((case/'sta.command.json').read_text())
        assert invocation['command']==[tool('sta'),'-exit',str(tcl)] and invocation['cwd']==str(ROOT), case
        assert invocation['exit_code']==0 and invocation['log_sha256']==sha(case/'sta.log'), case
        assert row==json.loads((case/'results.json').read_text())==measure(case,boundary,corner), f'Prelayout result mismatch: {case}'
    assert json.loads((out/'constraint_audit.json').read_text())==classify(base), 'Endpoint audit mismatch'
