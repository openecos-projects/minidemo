"""Fixed ICS55 main inputs; machine locations are environment-only."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time

ROOT = Path(__file__).resolve().parents[2]
PDK_SHA = 'daa0e7a246a81aac8c7cdc4eeb2bd4eacac7452e'
MEM_NAME = 'ics55_ecos_sram_512x32_m4_vt2_ports'
MEM = ROOT / 'lib/sram' / MEM_NAME
ROM_NAME = 'ics55_ecos_rom_1024x32_m8_b1_vt1_ports'
ROM = ROOT / 'lib/rom' / ROM_NAME


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        while block := stream.read(1024 * 1024):
            h.update(block)
    return h.hexdigest()


def dump(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def tool(name):
    variable = {'sta': 'OPENSTA'}.get(name, name.upper())
    value = os.environ.get(variable) or shutil.which(name)
    if not value or not Path(value).is_file():
        raise RuntimeError(f'Set {variable} to the required executable')
    return str(Path(value).resolve())


def pdk():
    root = Path(os.environ['ICS55_PDK_ROOT']).resolve()
    commit = subprocess.check_output(['git', '-C', str(root), 'rev-parse', 'HEAD'], text=True).strip()
    assert commit == PDK_SHA, 'Use the recorded PDK commit'
    return root


def libraries(corner='tt'):
    std, mem, io = {
        'tt': ('tt_v1p2_25c', 'tt1p2v25cctyp', 'tt_v1p20_v3p30_25c'),
        'ss125': ('ss_v1p08_125c', 'ss1p08v125ccmax', 'ss_v1p08_v2p97_125c'),
        'ssm40': ('ss_v1p08_-40c', 'ss1p08vm40ccmax', 'ss_v1p08_v2p97_m40c'),
        'ff125': ('ff_v1p32_125c', 'ff1p32v125ccmin', 'ff_v1p32_v3p63_125c'),
        'ffm40': ('ff_v1p32_-40c', 'ff1p32vm40ccmin', 'ff_v1p32_v3p63_m40c'),
    }[corner]
    base = pdk()
    files = [base/'IP/STD_cell/ICsprout55_SC9T_BASIC_SVT/liberty'/f'ICsprout55_9TSVT_{std}_basic_nldm.lib',
             MEM/f'{MEM_NAME}_{mem}.lib', base/'IP/IO/liberty'/f'ic055l_gpio3p3v_cdg_{io}_nldm.lib']
    assert all(p.is_file() for p in files), files
    return files


def rom_library(corner='tt'):
    suffix = {
        'tt': 'tt1p2v25cctyp',
        'ss125': 'ss1p08v125ccmax',
        'ssm40': 'ss1p08vm40ccmax',
        'ff125': 'ff1p32v125ccmin',
        'ffm40': 'ff1p32vm40ccmin',
    }[corner]
    path = ROM / f'{ROM_NAME}_{suffix}.lib'
    assert path.is_file(), path
    return path


def run(command, log, timeout=1800, env=None, cwd=ROOT):
    command = list(map(str, command))
    log = Path(log)
    start = time.monotonic()
    with log.open('w') as stream:
        process = subprocess.run(['/usr/bin/time', '-v', '-o', str(log.with_suffix('.resources.txt')), *command],
                                 cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT, timeout=timeout)
    record = {'command': command,'cwd':str(Path(cwd).resolve()), 'exit_code': process.returncode, 'elapsed_seconds': time.monotonic()-start,
              'log_sha256': sha(log)}
    dump(log.with_suffix('.command.json'), record)
    text = log.read_text()
    if process.returncode or re.search(r'(^|\n)(?:Error:|\[ERROR )', text):
        raise RuntimeError(f'{log}:\n{text[-2500:]}')
    return text


def manifest(out, files):
    files = sorted(set(map(Path, files)))
    record = {'pdk_commit': PDK_SHA, 'git_commit': subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
              'inputs': {str(f.resolve()): sha(f) for f in files}}
    dump(Path(out)/'inputs.json', record)
    return record


def verify(record):
    for path, digest in record['inputs'].items():
        assert sha(path) == digest, f'Input changed: {path}'


def slacks(text):
    values = re.findall(r'^worst slack\s+(-?[\d.]+)', text, re.M)
    assert len(values) == 2, 'Missing setup/hold result'
    return {'setup_ns': float(values[0]), 'hold_ns': float(values[1]),
            'violation_report_entries': text.count('(VIOLATED)'),
            'warnings': [s for s in text.splitlines() if 'Warning:' in s or '[WARNING ' in s]}


def structural_netlist(source, destination):
    """Remove internal wire signed qualifiers unsupported by old STA parsers.

    Independently reparse both netlists and compare every port and cell bit
    connection, including assignment-induced aliases and constant extension.
    """
    source, destination = Path(source), Path(destination)
    text, count = re.subn(r'(?m)^(\s*wire) signed ', r'\1 ', source.read_text())
    destination.write_text(text)
    before=destination.with_suffix('.before.json');after=destination.with_suffix('.after.json')
    script=f'read_verilog {source}; write_json {before}; design -reset; read_verilog {destination}; write_json {after}'
    run([tool('yosys'),'-Q','-T','-p',script],destination.with_suffix('.normalize.log'))
    def connections(path):
        modules=json.loads(path.read_text())['modules']
        return {name:{'ports':mod['ports'],
            'cells':{n:{k:c[k] for k in ['type','parameters','connections']} for n,c in mod['cells'].items()},
            'nets':{n:v['bits'] for n,v in mod['netnames'].items()}} for name,mod in modules.items()}
    assert connections(before)==connections(after),'Netlist normalization changed connections'
    dump(destination.with_suffix('.normalization.json'),{'status':'PASS_ALL_BIT_CONNECTIONS',
         'signed_wire_declarations_removed':count,'source_sha256':sha(source),'output_sha256':sha(destination)})
    return destination
