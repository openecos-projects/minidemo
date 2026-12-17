#!/usr/bin/env python3
"""Run and audit the ROM/9T/CDG mainline with distinct functional/backend evidence."""
import argparse,json,re,subprocess,sys,time
from pathlib import Path
from build import sha
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'backend/ics55_main'))
from common import libraries
from acceptance import compiled
from run_layout import backend_inputs, backend_links, link_files, output_dir

if not __debug__:
    raise SystemExit('Mainline validation requires Python assertions')

GATE_RECOVERY = ('valid_flash','strap','strap_43','strap_44','payload_crc',
                 'truncated_magic_2','framing_magic_0','framing_full_shift','queued_embedded')


# Independently require all recovery scenarios even if a driver drops a case.
FLASH_BOOT = {'valid_flash','strap_43'}
NO_RETRY = FLASH_BOOT | {'strap','strap_44','blank_flash','flash_header_crc','flash_payload_crc','idle_timeout'}
RTL_RECOVERY = NO_RETRY | {
    'oversize','entry','stack_bounds','header_crc','payload_crc','truncated_header',
    'truncated_payload','framing','framing_full','framing_full_shift','framing_gap_shift',
    'queued_prefix','queued_embedded','queued_delayed_tail',
    *(f'truncated_magic_{i}' for i in range(1,4)), *(f'framing_magic_{i}' for i in range(4))
}


def recovery_result(name, log):
    lines=log.read_text().splitlines()
    # Strip only known simulator diagnostics, so extra UART bytes fail review.
    lines=[s for s in lines if not re.fullmatch(
        r'Pre-Load data from file +\S+\.romcode|Flash image: .+\.bin \(\d+ bytes\)',s)]
    expected=[]
    if name not in FLASH_BOOT:
        expected=['ECOS ROM UART','READY']
        if name not in NO_RETRY:
            expected+=['ERR','READY']
        expected.append('OK')
    assert lines[:-1]==expected+['RECOVERY APP PASS'],f'Wrong UART transcript: {log}'
    pattern=(rf'BOOT_RECOVERY_PASS scenario={re.escape(name)} cycles=[1-9]\d* first_uart=[1-9]\d* '
             rf'attempts={expected.count("READY")} errors={expected.count("ERR")}')
    assert re.fullmatch(pattern,lines[-1]),log
    return lines[-1]


SPI_PORTS = {'spi_miso':'from','spi_mosi':'to','spi_cs_n':'to'}


def spi_margins(text):
    """Check the propagated SYS/SPI paths on an independently reloaded ODB."""
    assert 'STA-1062' not in text and '(VIOLATED)' not in text,'Open SPI timing'
    assert re.search(r'^SYS +10\.00 +0\.00 +5\.00$',text,re.M)
    assert re.search(r'^SPI_SCK +20\.00 +5\.00 +15\.00 \(generated\)$',text,re.M)
    blocks=text.split('CHECK ')[1:]
    required=[(port,mode) for port in SPI_PORTS for mode in ('max','min')]
    assert len(blocks)==len(required),'Missing or duplicate SPI timing paths'
    margins={}
    for block,(port,mode) in zip(blocks,required):
        label=f'{port} {mode}'
        assert block.startswith(label+'\n') and f'Path Type: {mode}\n' in block,label
        assert 'clk (in)' in block,label
        edges=re.findall(r'^ *(-?[\d.]+) +[-\d.]+ +clock (SYS|SPI_SCK) \((rise|fall) edge\)$',block,re.M)
        # Related-clock exceptions select the consumed MISO sample and the
        # active MOSI/CS launch. A different edge pair can also give MET.
        windows={'spi_miso':(20,0),'spi_mosi':(10,-10),'spi_cs_n':(15,-15)}
        assert len(edges)==2 and float(edges[1][0])-float(edges[0][0])==windows[port][mode=='min'],label
        uncertainty=re.findall(r'^ *(-?[\d.]+) +[-\d.]+ +clock uncertainty$',block,re.M)
        assert len(uncertainty)==1 and float(uncertainty[0])==(-0.2 if mode=='max' else 0.1),label
        if port=='spi_miso':
            assert 'Startpoint: spi_miso ' in block and 'Endpoint: spi_miso_capture ' in block
            assert edges[0][1:]==('SPI_SCK','fall') and edges[1][1:]==('SYS','fall'),label
            latency=re.search(r'^ *(-?[\d.]+) +[\d.]+ +clock network delay \(propagated\)',block,re.M)
            assert latency and float(latency[1])>0,'Missing propagated SPI launch'
            budget=8.1 if mode=='max' else -0.1
        else:
            assert f'Endpoint: {port} (output port clocked by SPI_SCK)' in block
            clock=block.split('clock SPI_SCK (rise edge)')[-1]
            assert edges[0][1:]==('SYS','fall' if port=='spi_mosi' else 'rise'),label
            assert edges[1][1:]==('SPI_SCK','rise'),label
            assert re.search(r'clk \(in\).*? (\S+)/CKN .*? \1/Q .*?spi_sck \(out\)',clock,re.S),label
            budget=-5.1 if mode=='max' else 5.1
        delay=re.search(r'^ *(-?[\d.]+) +[\d.-]+ +(?:[v^] )?(?:input|output) external delay$',block,re.M)
        assert delay and float(delay[1])==budget,label
        slack=re.findall(r'(-?[\d.]+) +slack \(MET\)',block)
        assert len(slack)==1 and float(slack[0])>=0,label
        margins[label]=float(slack[0])
    return margins


def spi_review(backend, out):
    from acceptance import CORNERS, PERIOD_NS
    from common import dump,manifest,run,tool,verify
    from timing import timing_libraries,timing_script
    post=backend/'post_route'
    report=json.loads((post/'results.json').read_text())
    assert report['target_period_ns']==PERIOD_NS
    out.mkdir()
    rows=[]
    for corner in CORNERS:
        case=out/corner
        case.mkdir()
        source=post/('sta_10.tcl' if corner=='tt' else f'sta_{corner}_10.tcl')
        canonical=timing_script(backend,corner,PERIOD_NS)
        assert source.read_text()==canonical,source
        script=case/'paths.tcl'
        commands=[canonical.split('report_worst_slack')[0].rstrip(),'report_clock_properties']
        for port,direction in SPI_PORTS.items():
            for mode in ('max','min'):
                commands.extend([f'puts "CHECK {port} {mode}"',
                    f'report_checks -{direction} [get_ports {port}] -path_delay {mode} -format full_clock_expanded -digits 4'])
        script.write_text('\n'.join([*commands,'exit','']))
        inputs=manifest(case,[Path(__file__),source,script,backend/'physical/routed.odb',
            post/'estimated.spef',ROOT/'backend/rv32/sta.sdc',*timing_libraries(corner),Path(tool('openroad'))])
        log=run([tool('openroad'),'-threads','2','-exit',script],case/'paths.log')
        verify(inputs)
        margins=spi_margins(log)
        rows.extend({'corner':corner,'path':key,'slack':value,'log_sha256':sha(case/'paths.log'),
                     'inputs_sha256':sha(case/'inputs.json')} for key,value in margins.items())
        print('SPI_CLOCK_PATHS_PASS',corner,flush=True)
    dump(out/'results.json',{'status':'PASS_GENERATED_PATHS','paths':rows})


def compare_recovery(base):
    def cases(directory,profile):
        record=json.loads((directory/'results.json').read_text())
        assert record['status']=='PASS' and record['profile']==profile
        tests={row['name']:row for row in record['tests']}
        required=RTL_RECOVERY if profile=='rtl' else set(GATE_RECOVERY)
        assert len(tests)==len(record['tests']) and tests.keys()==required
        results={}
        for name,row in tests.items():
            log=directory/f'{name}.log'
            assert sha(log)==row['log_sha256']
            for kind in ('flash','packet'):
                assert sha(directory/f'{name}_{kind}.bin')==row[kind+'_sha256']
            results[name]=(row['flash_sha256'],row['packet_sha256'],recovery_result(name,log))
        return results
    rtl=base/'functional/recovery'
    gate=base/'backend/gate_recovery'
    assert sha(rtl/'good.bin')==sha(gate/'good.bin')
    reference=cases(rtl,'rtl')
    mapped=cases(gate,'gate')
    for name in GATE_RECOVERY:
        assert reference[name]==mapped[name],f'RTL/gate recovery mismatch: {name}'


def trace_harness():
    """Observe the settled SoC ports at both clock edges, before timed SRAM events."""
    source = (ROOT/'sim/rv32/main.cpp').read_text()
    # Preserve the original model headers when compiling the copy inside build/.
    source = source.replace('#include "../../', f'#include "{ROOT}/')
    hooks = {
        'Dut dut{&context};': '''
        std::ofstream pins;
        pins.exceptions(std::ios::badbit | std::ios::failbit);
        pins.open(std::string(argv[0]) + "." + argv[2] + ".pins", std::ios::binary);''',
        '                dut.eval();\n#ifdef ECOS_TIMED_SRAM': '''
                const unsigned char sample[] = {
                    dut.gpio_i, dut.gpio_o, dut.gpio_oe,
                    static_cast<unsigned char>(dut.clk | dut.reset<<1 | dut.fault<<2 |
                        dut.uart_rx<<3 | dut.uart_tx<<4 | dut.spi_cs_n<<5 |
                        dut.spi_sck<<6 | dut.spi_mosi<<7),
                    static_cast<unsigned char>(dut.spi_miso | dut.i2c_scl_i<<1 |
                        dut.i2c_sda_i<<2 | dut.i2c_scl_release<<3 | dut.i2c_sda_release<<4)
                };
                pins.write(reinterpret_cast<const char*>(sample), sizeof(sample));''',
        'dut.final();': ' pins.close();',
    }
    for marker, code in hooks.items():
        assert source.count(marker) == 1, marker
        anchor = marker.split('\n')[0]
        source = source.replace(marker, anchor + code + marker[len(anchor):])
    return '#include <fstream>\n' + source


def compare_pins(paths, last_cycle):
    # Cycle numbering starts at zero. Each edge includes three GPIO bytes
    # followed by two bytes for clock, reset, fault, UART, SPI and I2C.
    assert len(paths) == 3
    reference = paths[0].read_bytes()
    assert len(reference) == 10 * (last_cycle + 1), paths[0]
    for phase in (0, 1):
        clocks = reference[3+5*phase::10].translate(bytes(i & 1 for i in range(256)))
        assert clocks == bytes([phase]) * (last_cycle+1), 'Missing phase transitions'
    for path in paths[1:]:
        data = path.read_bytes()
        assert len(data) == len(reference), path
        if data != reference:
            i = next(i for i, (a, b) in enumerate(zip(reference, data)) if a != b)
            raise AssertionError(f'{path}: cycle {i//10}, phase {i//5%2}, byte {i%5}: '
                                 f'{data[i]:02x} != RTL {reference[i]:02x}')
    return sha(paths[0])


def program_review(backend, out):
    """Replay the three original build manifests with only the port sampler added."""
    from concurrent.futures import ThreadPoolExecutor
    from build import build, validate_binary
    from common import ROM, dump, run
    verification = backend/'verification'
    sim = verification/'simulation'
    image = sim/'firmware.bin'
    record = json.loads((verification/'results.json').read_text())
    assert sha(image) == record['firmware_sha256']
    out.mkdir()
    harness = out/'main.cpp'
    harness.write_text(trace_harness())
    profiles = {'obj': sim/'obj', 'vendor': sim/'vendor', 'gate': verification/'gate'}
    binaries = {}
    for name, directory in profiles.items():
        binary = out/name/'Vrv32_soc'
        inputs = validate_binary(directory/binary.name)['inputs']
        command = inputs['command'].copy()
        command[command.index('--Mdir')+1] = str(binary.parent)
        command[command.index(str(ROOT/'sim/rv32/main.cpp'))] = str(harness)
        traced = build(binary, command, inputs['profile'], inputs['runtime_inputs'])['inputs']
        sources = inputs['sources'].copy()
        del sources['sim/rv32/main.cpp']
        sources[str(harness.relative_to(ROOT))] = sha(harness)
        assert traced == dict(inputs, sources=sources, command=command), name
        binaries[name] = binary

    def simulate(case):
        name, delay = case
        text = run([binaries[name], image, delay], out/f'{name}_{delay}.log',
                   cwd=ROM if name == 'gate' else ROOT, timeout=3600)
        assert 'Error_Message' not in text and 'Warning_Message' not in text
        expected = record['rtl_reference'][delay]
        assert re.findall(r'^SOC_RV32_PASS .*$', text, re.M) == [expected], case
        assert f' tclqv_ps={delay} half_period_ps=5000 ' in expected, case
        print('PROGRAM_REPLAY_PASS', name, delay, flush=True)

    delays = ('6000', '7000')
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(simulate, [(name, delay) for name in profiles for delay in delays]))
    rows = {}
    for delay in delays:
        last = int(re.search(r' cycles=(\d+) ', record['rtl_reference'][delay])[1])
        traces = [binary.with_suffix(f'.{delay}.pins') for binary in binaries.values()]
        rows[delay] = {'samples': 2*(last+1), 'pins_sha256': compare_pins(traces, last)}
    for binary in binaries.values():
        validate_binary(binary)
    assert sha(image) == record['firmware_sha256']
    dump(out/'results.json', {'status': 'PASS_PORT_TRACES', 'profiles': list(profiles),
         'harness_sha256': sha(harness), 'firmware_sha256': sha(image), 'delays_ps': rows})


def check_package(backend):
    """Check the pad count in the netlist read back by STA and replay the model controls."""
    from common import MEM_NAME, ROM_NAME
    chip = backend/'chip'
    record = json.loads((chip/'results.json').read_text())
    assert record['status'] == 'PASS_CDG_MAPPING' and record['pads'] == 19
    assert sha(chip/'chip.v') == record['netlist_sha256']
    assert sha(chip/'inputs.json') == record['source_manifest_sha256']
    model = json.loads((backend/'sta/chip.after.json').read_text())['modules']['rv32_asic_top']
    cells = list(model['cells'].values())
    for kind, count in [(MEM_NAME,32), (ROM_NAME,1), ('PDBSDU',19)]:
        assert sum(c['type']==kind for c in cells) == count, kind
    ports = [bit for port in model['ports'].values() for bit in port['bits']]
    pads = [c['connections']['PAD'][0] for c in cells if c['type']=='PDBSDU']
    assert len(set(ports)) == 19 and sorted(ports) == sorted(pads)
    verification = backend/'verification'
    for folder, key, positive, negative, expected in [
        ('cdg_io', 'case', {'positive'}, {'oe_inverted','receiver_disabled'}, 'CDG_PAD_PASS cases=528'),
        ('cdg_fixed_output', 'variant', {'vendor','adapter'}, {'oe_disabled','data_inverted'},
         'FIXED_OUTPUT_PASS checks=512')]:
        directory = verification/folder
        rows = json.loads((directory/'results.json').read_text())['runs']
        assert len(rows) == len(positive | negative) and {r[key] for r in rows} == positive | negative
        for row in rows:
            name = row[key]
            log = (directory/f'{name}.log').read_text()
            if name in positive:
                assert row['exit_code']==0 and expected in log.splitlines() and 'FATAL:' not in log, name
            else:
                assert row['exit_code']!=0 and 'FATAL:' in log and expected not in log, name
    print('CDG_REVIEW_PASS 19 pads, 4 negative controls', flush=True)


# Reports are outputs. The orchestration entry records commands and its own
# version separately; acceptance binds the invoked test/build scripts.
NON_INPUTS={'backend/ics55_main/results.json','sim/rv32/mainline.py','sim/rv32/mainline_test.py',
            'backend/ics55_main/repair_detail.py',
            'backend/ics55_main/pin_access.py'} # Bound by the physical-stage input manifest.
def design_inputs(values):
    return {name:digest for name,digest in values.items() if name not in NON_INPUTS}

def snapshot():
    names=subprocess.check_output(['git','ls-files','-z'],cwd=ROOT).decode().split('\0')
    return design_inputs({n:sha(ROOT/n) for n in sorted(names) if n and (ROOT/n).is_file() and
            Path(n).suffix not in ['.md'] and not n.startswith('.github/')})

def inventory(directory):
    return {str(p.relative_to(directory)):sha(p) for p in sorted(directory.rglob('*'))
            if p.is_file() and p!=directory/'results.json'}

def verify_stage(directory,record):
    assert record.get('artifacts'), 'Missing immutable child-artifact inventory'
    assert record['artifacts']==inventory(directory), f'Changed stage artifacts: {directory}'
    for path in directory.rglob('inputs.json'):
        for name,digest in json.loads(path.read_text())['inputs'].items():
            assert sha(name)==digest, f'Changed stage input: {name}'
    for path in directory.rglob('*.command.json'):
        row=json.loads(path.read_text())
        log=path.with_name(path.name.removesuffix('.command.json')+'.log')
        assert row['exit_code']==0 and sha(log)==row['log_sha256'],path
    if directory.name=='functional':
        for test,key in [('rom_macro','input_sha256'),('benchmark','evidence')]:
            for name,digest in json.loads((directory/test/'results.json').read_text())[key].items():
                assert sha(name)==digest, f'Changed {test} input: {name}'
        firmware=json.loads((directory/'rom_firmware/results.json').read_text())
        assert sha(firmware['objcopy'])==firmware['objcopy_sha256']
        assert sha(directory/'rom_firmware/boot.bin')==firmware['binary_sha256']
        assert sha(directory/'rom_firmware/boot.romcode')==firmware['romcode_sha256']==firmware['macro_romcode_sha256']
    for path in directory.rglob('*.manifest.json'):
        contents=json.loads(path.read_text())
        if contents.get('status')=='PASS_COMPILED_INPUTS':
            compiled(path.with_name(path.name.removesuffix('.manifest.json')))
        elif contents.get('status')=='PASS_PACKED_IMAGE':
            image=path.with_name(path.name.removesuffix('.manifest.json'))
            assert sha(image)==contents['image_sha256']
            for name,digest in contents['inputs'].items():assert sha(name)==digest

def execute(command,directory,label,record):
    command=list(map(str,command));log=directory/(label+'.log');begin=time.time()
    with log.open('w') as stream:
        r=subprocess.run(command,cwd=ROOT,stdout=stream,stderr=subprocess.STDOUT)
    row={'command':command,'exit_code':r.returncode,'seconds':time.time()-begin,'log':str(log),'log_sha256':sha(log)}
    record['commands'].append(row)
    (directory/'results.json').write_text(json.dumps(record,indent=2)+'\n')
    if r.returncode:raise SystemExit(f'FAILED: {label}; see {log}')
    print('MAINLINE_STAGE_PASS',label,flush=True)

def stage_commands(stage, out, backend, reuse_backend=False):
    """Use the same command list for execution and independent record checks."""
    def py(name,*args):return [sys.executable,ROOT/name,*args]
    commands = []
    def add(command, label):
        commands.append((label, list(map(str, command))))
    backend_name = backend.name
    if stage=='functional':
        add(py('tools/check_repository.py'),'repository')
        add(py('sim/rv32/build_test.py'),'build_negative')
        add(py('backend/ics55_main/audit_test.py'),'audit_negative')
        add(py('backend/ics55_main/acceptance_test.py'),'policy_negative')
        add(py('ip/bootrom/sim/image_build_test.py'),'image_build_negative')
        add(py('ip/bootrom/tools/build_rom.py','--check','--out',out/'rom_firmware'),'rom_reproducibility')
        add(py('ip/bootrom/sim/protocol_test.py'),'image_format')
        add(py('ip/bootrom/sim/unit.py','--out',out/'unit','--firmware',out/'rom_firmware/boot.bin'),'rom_unit')
        add(py('ip/bootrom/sim/ppa.py','--out',out/'ppa'),'rom_ppa')
        add(py('ip/bootrom/sim/unit.py','--mapped',out/'ppa','--out',out/'gate_unit','--firmware',out/'rom_firmware/boot.bin'),'rom_mapped_unit')
        add(py('ip/bootrom/sim/macro_test.py','--out',out/'rom_macro'),'rom_macro')
        add(['make','JOBS=2',f'RV32_OUT={out / "soc"}','rv32-lint','rv32-test'],'soc_rtl')
        add(py('ip/bootrom/sim/recovery_test.py','--out',out/'recovery','--jobs','8'),'recovery')
        add(py('ip/bootrom/sim/negative_bss.py','--recovery',out/'recovery','--out',out/'negative_bss'),'bss_negative')
        for mutation in [None,'owner','backpressure']:
            name='fabric_'+(mutation or 'good')
            command=py('sim/rv32/fabric_test.py','--out',out/name,'--rom-image',out/'rom_firmware/boot.bin')
            if mutation:command+=['--mutation',mutation]
            add(command,name)
        add(py('sim/rv32/benchmark.py','--out',out/'benchmark'),'benchmark')
    elif stage=='backend':
        if not reuse_backend:
            add(py('sim/rv32/soc_synth.py','--out',backend/'synthesis','--std-lib',libraries()[0],'--abc-driver','BUFX2_9TSVT'),'synthesis')
            for step in ['chip','sta']:
                add(py('backend/ics55_main/run.py','--run',backend_name,'--stage',step),step)
            add(py('backend/ics55_main/constraint_audit.py','--run',backend_name),'constraint_audit')
            for step in ['physical','post-route']:
                add(py('backend/ics55_main/run.py','--run',backend_name,'--stage',step),step)
            for step in ['gate','equivalence']:
                add(py('backend/ics55_main/verification.py','--run',backend_name,'--stage',step),step)
            add(py('backend/ics55_main/parasitic_audit.py','--run',backend_name),'estimated_rc_coverage')
        add(py('backend/ics55_main/summarize.py','--run',backend_name,'--require-clean','--out',out/'backend_audit.json'),'backend_audit')
        add(py('ip/bootrom/sim/recovery_test.py','--gate',backend/'verification','--out',out/'gate_recovery',
               '--jobs','8','--cases',*GATE_RECOVERY),'gate_recovery')
    else:
        raise ValueError(stage)
    return commands


def check_commands(stage, directory, backend, record):
    commands = record['commands']
    reuse = stage == 'backend' and len(commands) == 2
    expected = stage_commands(stage, directory, backend, reuse)
    assert len(commands) == len(expected), f'{stage}: incomplete or duplicate checks'
    for row, (label, command) in zip(commands, expected):
        log = directory/(label+'.log')
        assert row['command'] == command and row['log'] == str(log), f'Wrong command or log: {label}'
        assert row['exit_code'] == 0 and sha(log) == row['log_sha256'], log


def prepare_stage(base, backend, stage, reuse):
    out = base / stage
    if stage == 'backend':
        for link in backend_links(base, backend):
            if link.exists() or link.is_symlink():
                raise FileExistsError(f'Conflicting backend output: {link}')
        if reuse:
            if not (backend / 'verification/results.json').is_file():
                raise FileNotFoundError(f'Missing completed backend: {backend}')
        elif backend.exists():
            # The functional stage may have created the shared run directory.
            if base != backend or any(p.name != 'functional' for p in backend.iterdir()):
                raise FileExistsError(f'Preserve backend outputs: {backend}. Use a fresh run or --reuse-backend.')
    out.mkdir(parents=True)
    if stage == 'backend' and not reuse and backend != base:
        backend.mkdir(parents=True)
    return out


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',required=True)
    p.add_argument('--backend-run',help='Separately recorded physical run using the same logical design')
    p.add_argument('--stage',choices=['functional','backend','audit','all'],default='all')
    p.add_argument('--reuse-backend',action='store_true',help='Audit a completed, content-matching backend run and run gate recovery');a=p.parse_args()
    backend_name=a.backend_run or a.run
    base=output_dir(a.run)
    backend=backend_inputs(backend_name) if a.reuse_backend or a.stage=='audit' else output_dir(backend_name)
    python=sys.executable
    def py(name,*args):return [python,ROOT/name,*args]
    for stage in (['functional','backend','audit'] if a.stage=='all' else [a.stage]):
        out=prepare_stage(base,backend,stage,a.reuse_backend)
        record={'status':'RUNNING','sources':snapshot(),'backend_run':backend_name,'orchestrator_sha256':sha(Path(__file__)),'commands':[]}
        def run(command,label):execute(command,out,label,record)
        if stage in ('functional','backend'):
            for label, command in stage_commands(stage, out, backend, a.reuse_backend):
                run(command, label)
            if stage=='backend':
                link_files(backend_links(base,backend))
        else:
            record['prior_sha256'] = {name: sha(base/name/'results.json') for name in ('functional','backend')}
            record['audit_test_sha256'] = sha(ROOT/'sim/rv32/mainline_test.py')
            run(py('sim/rv32/mainline_test.py'),'input_classification')
            for link, source in backend_links(base, backend).items():
                assert link.is_symlink() and link.samefile(source), f'Wrong backend link: {link}'
            for name in ['functional','backend']:
                prior=json.loads((base/name/'results.json').read_text())
                if name=='backend':assert prior.get('backend_run',a.run)==backend_name,'Backend run selection mismatch'
                assert prior['status']=='PASS' and design_inputs(prior['sources'])==snapshot(),f'{name}: source mismatch or incomplete'
                check_commands(name, base/name, backend, prior)
                verify_stage(base/name, prior)
            compare_recovery(base)
            check_package(backend)
            spi_review(backend,out/'spi_clock')
            program_review(backend,out/'program')
            run(py('backend/ics55_main/summarize.py','--run',backend_name,'--require-clean','--previous-audit',base/'backend/backend_audit.json',
                   '--out',out/'backend_audit.json'),'backend_reaudit')
            for name, digest in record['prior_sha256'].items():
                prior = base/name/'results.json'
                assert sha(prior) == digest, f'{name}: stage record changed during audit'
                verify_stage(base/name, json.loads(prior.read_text()))
            assert record['audit_test_sha256'] == sha(ROOT/'sim/rv32/mainline_test.py')
        assert record['orchestrator_sha256'] == sha(Path(__file__)), 'Orchestrator changed during stage'
        assert record['sources']==snapshot(),'Source inputs changed during stage'
        record['artifacts']=inventory(out)
        verify_stage(out, record)
        record['status']='PASS'
        record['scope']='Functional regression and internal 100 MHz five-library-corner route checks with typical estimated RC. No IO/power ring, extraction or foundry signoff.'
        (out/'results.json').write_text(json.dumps(record,indent=2)+'\n')
        print('MAINLINE_PASS',stage,flush=True)
if __name__=='__main__':main()
