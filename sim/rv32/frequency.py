#!/usr/bin/env python3
"""Check SoC clock configurations with independently timed 115200-baud UART traffic.

Build firmware with the nearest UART divisor. Host bit length is independently
rounded from the requested clock and nominal baud, not copied from that divisor.
Mapped standard cells and pad adapters are functional; timing closure is separate.
"""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[2] / "tools"))
from project_env import cross_prefix

import argparse,concurrent.futures,hashlib,json,re,shutil,subprocess,sys
from pathlib import Path
from build import validate_binary
ROOT=Path(__file__).resolve().parents[2]
BASE=ROOT/'build/rv32_soc';OUT=BASE/'frequency'


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def run(command,log,expected_failure=None,timeout=3600):
    process=subprocess.run(list(map(str,command)),cwd=ROOT,text=True,errors='replace',capture_output=True,timeout=timeout)
    text=process.stdout+process.stderr;log.write_text(text)
    if expected_failure:
        assert process.returncode!=0 and re.search(expected_failure,text),(log,text[-2000:])
    else:
        assert process.returncode==0 and not re.search(r'Error_Message|Warning_Message|(^|\n)%Error',text),(log,text[-2000:])
    return text


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profiles',nargs='+',choices=['rtl','vendor','chip','gate'],default=['rtl','vendor','chip'])
    parser.add_argument('--half-periods',type=int,nargs='+',default=[5000,4167,4000,3333])
    parser.add_argument('--delays',type=int,nargs='+',default=[7000,8100])
    parser.add_argument('--jobs',type=int,default=4)
    args=parser.parse_args();assert args.jobs>0 and all(1000<=p<=100000 for p in args.half_periods)
    assert all(0<=d<=20000 for d in args.delays)
    OUT.mkdir(parents=True,exist_ok=True)
    inputs=[Path(__file__).resolve(),ROOT/'sim/rv32/Makefile',ROOT/'Makefile',ROOT/'sw/rv32/main.c',ROOT/'sw/rv32/start.S',ROOT/'sw/rv32/link.ld',
            ROOT/'sim/rv32/main.cpp',ROOT/'sim/spi_flash_model.h',ROOT/'sim/rv32/muldiv_vectors.py',ROOT/'ip/i2c/sim/i2c_bus.h',ROOT/'ip/i2c/rtl/i2c_define.svh',ROOT/'sim/rv32/chip_test_top.sv']
    def filelist(path):
        inputs.append(path)
        for line in path.read_text().splitlines():
            line=line.split('//',1)[0].strip()
            if line.startswith('-f '):filelist(ROOT/line[3:])
            elif line and not line.startswith(('+','#')):inputs.append(ROOT/line)
    filelist(ROOT/'rtl/rv32_chip.f')
    inputs += [ROOT/'ip/sram/sim/cx55_sram_model.sv',ROOT/'sim/asic/cdg_functional.v',ROOT/'rtl/include/soc_define.sv',ROOT/'ip/uart/rtl/uart_defines.v',
        ROOT/'lib/sram/ics55_ecos_sram_512x32_m4_vt2_ports/ics55_ecos_sram_512x32_m4_vt2_ports.v']
    inputs += list((ROOT/'sim').glob('*.vlt'))+list((ROOT/'sim/rv32').glob('*.vlt'))+[ROOT/'sim/asic/lint.vlt']
    binaries={'rtl':BASE/'obj/Vrv32_soc','vendor':BASE/'vendor/Vrv32_soc','chip':BASE/'chip/Vrv32_asic_test','gate':BASE/'gate/obj/Vrv32_soc'}
    for profile in args.profiles:
        (OUT/profile).mkdir(exist_ok=True)
        if profile!='gate':
            run(['make',binaries[profile]],OUT/profile/'build.log')
            validate_binary(binaries[profile])
            inputs.append(binaries[profile].with_name(binaries[profile].name+'.manifest.json'))
        else:
            prior=json.loads((BASE/'gate/build_manifest.json').read_text())
            for name,digest in prior['sources'].items():assert sha(ROOT/name)==digest,name
            assert sha(BASE/'eval/soc.v')==prior['sta_manifest']['netlist_sha256']
            assert sha(binaries['gate'])==prior['binary_sha256']
            inputs += [BASE/'gate/build_manifest.json',BASE/'gate/soc.v',BASE/'gate/cells.v']
        inputs.append(binaries[profile])
    snapshots={str(p):sha(p) for p in inputs}
    compiler=cross_prefix() + 'gcc'
    packer=ROOT/'ip/bootrom/tools/image.py';firmware={}
    compiler_version=subprocess.check_output([compiler,'--version'],text=True).splitlines()[0]
    firmware_inputs={str(p):sha(p) for p in [Path(__file__).resolve(),ROOT/'sw/rv32/main.c',ROOT/'sw/rv32/start.S',ROOT/'sw/rv32/link.ld',ROOT/'sim/rv32/muldiv_vectors.py',Path(compiler),packer]}
    for half in args.half_periods:
        directory=OUT/f'firmware_{half}';directory.mkdir(exist_ok=True)
        cache=directory/'manifest.json'
        if cache.exists():
            cached=json.loads(cache.read_text());assert cached['inputs']==firmware_inputs, 'firmware inputs changed; archive the frequency output and rebuild'
            config=cached['configuration']
            for name,key in [('firmware.bin','image_sha256'),('firmware.elf','elf_sha256'),('muldiv_vectors.h','vectors_sha256')]:
                assert sha(directory/name)==config[key],name
            assert config['half_period_ps']==half
            firmware[half]=config
            continue
        uart_divisor=round(1e12/(2*half*16*115200));host_bit_cycles=round(1e12/(2*half*115200))
        assert 1<=uart_divisor<=255 and abs(1e12/(2*half*16*uart_divisor)/115200-1)<0.02
        run([sys.executable,ROOT/'sim/rv32/muldiv_vectors.py',directory/'muldiv_vectors.h'],directory/'vectors.log')
        run([compiler,'-march=rv32imc','-mabi=ilp32','-O2','-ffreestanding','-fno-builtin','-I'+str(directory),f'-DUART_DLL={uart_divisor}',
             '-msmall-data-limit=0','-nostdlib','-nostartfiles','-Wl,--no-relax,-T,sw/rv32/link.ld',
             ROOT/'sw/rv32/start.S',ROOT/'sw/rv32/main.c','-lgcc','-o',directory/'firmware.elf'],directory/'compile.log')
        run([sys.executable,packer,'pack-elf',directory/'firmware.elf','--out',directory/'firmware.bin'],directory/'image.log')
        firmware[half]={'half_period_ps':half,'sys_mhz':500000/half,'spi_mhz':250000/half,'uart_divisor':uart_divisor,
                        'host_uart_bit_cycles':host_bit_cycles,'actual_uart_baud':1e12/(2*half*16*uart_divisor),
                        'image':str(directory/'firmware.bin'),'image_sha256':sha(directory/'firmware.bin'),
                        'vectors_sha256':sha(directory/'muldiv_vectors.h'),'elf_sha256':sha(directory/'firmware.elf')}
        cache.write_text(json.dumps({'inputs':firmware_inputs,'compiler':compiler_version,'configuration':firmware[half]},indent=2)+'\n')
    def test(case):
        profile,half,delay=case;config=firmware[half]
        log=OUT/profile/f'{half}_{delay}.log'
        command=[binaries[profile],config['image'],delay,half,config['host_uart_bit_cycles']]
        text=run(command,log);match=re.search(r'SOC_RV32_PASS .*',text);assert match,log
        counters={k:int(v) for k,v in re.findall(r'(\w+)=(\d+)',match[0])}
        assert counters['half_period_ps']==half and counters['tclqv_ps']==delay
        assert counters['uart_bit_cycles']==config['host_uart_bit_cycles']
        assert 0<counters['first_uart_cycle']<counters['cycles']
        row={'profile':profile,'configuration':config,'flash_input_delay_ps':delay,'result':match[0],'counters':counters,
             'first_uart_ns':counters['first_uart_cycle']*2*half/1000,'log_sha256':sha(log),'command':list(map(str,command))}
        print('FREQUENCY_PASS',profile,half,delay,match[0],flush=True);return row
    cases=[(p,h,d) for p in args.profiles for h in args.half_periods for d in args.delays]
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:rows=list(pool.map(test,cases))
    negative=[]
    if 'rtl' in args.profiles and 5000 in firmware:
        image=firmware[5000]['image']
        for name,delay,half,bits,detector in [
                ('overclock',7000,2200,864,'SCK exceeds N25Q'),
                ('wrong_uart_clock',7000,4000,1085,'bad UART|unexpected UART'),
                ('late_flash',25000,5000,868,'CPU exception fault|unexpected UART|timeout')]:
            command=[binaries['rtl'],image,delay,half,bits]
            log=OUT/'rtl'/(name+'.log');text=run(command,log,detector)
            negative.append({'name':name,'command':list(map(str,command)),'log_sha256':sha(log),'detector':detector,'diagnostic':text[-500:]})
            print('FREQUENCY_NEGATIVE_PASS',name,flush=True)
    assert snapshots=={str(p):sha(p) for p in inputs}, 'simulation inputs changed'
    for config in firmware.values():assert sha(Path(config['image']))==config['image_sha256']
    for profile in args.profiles:
        record={'profile':profile,'sources':snapshots,'binary_sha256':sha(binaries[profile]),'tests':[r for r in rows if r['profile']==profile],
                'negative_controls':negative if profile=='rtl' else [],'status':'PASS',
                'verilator':subprocess.check_output(['verilator','--version'],text=True).strip(),
                'compiler':subprocess.check_output([compiler,'--version'],text=True).splitlines()[0],
                'scope':'external protocol/function regression; pad/standard-cell delays not annotated; SRAM vendor timing in vendor/gate profiles; no frequency signoff'}
        (OUT/profile/'results.json').write_text(json.dumps(record,indent=2)+'\n')


if __name__=='__main__':main()
