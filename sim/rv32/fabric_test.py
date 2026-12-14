#!/usr/bin/env python3
"""Exercise the unchanged SoC interconnect with a CPU bus driver and real IP."""
import argparse,json,os,re,subprocess
from pathlib import Path
from build import build,sha,source_files
ROOT=Path(__file__).resolve().parents[2]

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--out',type=Path,default=ROOT/'build/rv32_soc/fabric')
    parser.add_argument('--mutation',choices=['owner','backpressure'])
    parser.add_argument('--rom-image',type=Path,default=ROOT/'build/bootrom/firmware/boot.bin');args=parser.parse_args()
    out=args.out.resolve();out.mkdir(parents=True,exist_ok=True)
    core=(ROOT/'ip/rv32_core/rtl/rv32_core.sv').read_text().split(');',1)[0]+');\n'
    ports=[]
    for direction,width,names in re.findall(r'(input|output) logic\s*(\[[^\]]+\])?\s*([^\n]+)',core):
        for name in names.rstrip(',').split(','):
            ports.append((direction,width,name.strip()))
    bus=[p for p in ports if p[2].startswith(('i_req_','i_rsp_','d_req_','d_rsp_'))]
    core+='\n'.join('assign '+n+' = '+('$root.fabric_test.'+n if n.startswith(('i_','d_')) else "'0")+';' for d,w,n in ports if d=='output')+'\nendmodule\n'
    (out/'driver.sv').write_text(core)
    external='''input wire clk,reset,uart_rx,spi_miso,i2c_scl_i,i2c_sda_i,
input wire [7:0] gpio_i,
output wire uart_tx,spi_cs_n,spi_sck,spi_mosi,i2c_scl_release,i2c_sda_release,
output wire [7:0] gpio_o,gpio_oe,
output wire fault,system_reset,external_irq,
output wire [2:0] reset_cause'''
    declarations=[('input' if d=='output' else 'output')+' wire '+w+' '+n for d,w,n in bus]
    wrapper='module fabric_test(\n'+external+',\n'+',\n'.join(declarations)+');\nrv32_soc #(.SRAM_SIM_MODEL(1)) dut(.*);\n'
    wrapper+='\n'.join('assign '+n+' = dut.'+n+';' for d,w,n in bus if d=='input')
    wrapper+='\nassign system_reset=dut.system_reset;\nassign reset_cause=dut.reset_cause;\nassign external_irq=dut.external_irq;\nendmodule\n'
    (out/'top.sv').write_text(wrapper)
    inputs=source_files(['verilator','-f','rtl/rv32_soc.f'])
    files=[p for p in inputs if p.suffix in ['.sv','.v'] and 'ip/rv32_core/' not in str(p)]
    if args.mutation:
        name='rtl/rv32_bus_arb.sv' if args.mutation=='owner' else 'ip/sram/rtl/cx55_sram.sv'
        source=ROOT/name;text=source.read_text()
        old,new=('rsp_valid && owner_d','rsp_valid && !owner_d') if args.mutation=='owner' else ('(!rsp_valid || rsp_ready)',"1'b1")
        assert text.count(old)==1
        mutant=out/'mutant.sv';mutant.write_text(text.replace(old,new));files=[mutant if p==source else p for p in files]
    model=(ROOT/'sim/spi_flash_model.h').read_text()
    model=model.replace('uint64_t reads = 0;', 'bool reset_abort=false; unsigned aborts=0; uint64_t reads = 0;')
    old='if (edges < data_start + 32 || ((edges - data_start) % 32) != 0)'
    assert model.count(old)==1
    model=model.replace(old, 'if (reset_abort && (edges < data_start + 32 || ((edges - data_start) % 32) != 0)) ++aborts;\n            if (!reset_abort && (edges < data_start + 32 || ((edges - data_start) % 32) != 0))')
    (out/'reset_flash.h').write_text(model)
    image=out/'flash.bin';image.write_bytes(bytes((i*29+11)&255 for i in range(65536)))
    command=[os.environ.get('VERILATOR','verilator'),'--cc','--exe','--build','-j','2','--top-module','fabric_test','--assert','--no-timing','--timescale-override','1ns/1ps','-Wno-fatal','-Irtl/include','-Iip/uart/rtl','-Iip/i2c/rtl','--Mdir',str(out/'obj'),'-CFLAGS','-std=c++17 -I'+str(out),*map(str,files),str(out/'driver.sv'),str(out/'top.sv'),str(ROOT/'ip/sram/sim/cx55_sram_model.sv'),str(ROOT/'sim/rv32/fabric_test.cpp')]
    rom_image=args.rom_image.resolve()
    hashes={str(p.relative_to(ROOT)):sha(p) for p in [*inputs,Path(__file__),ROOT/'sim/rv32/fabric_test.cpp',ROOT/'sim/spi_flash_model.h',ROOT/'ip/i2c/sim/i2c_bus.h',rom_image]}
    binary=out/'obj/Vfabric_test';record=build(binary,command,'rtl')
    rows=[]
    for seed in ([1] if args.mutation else [1,73,2026]):
        result=subprocess.run([str(binary),str(image),str(seed),str(rom_image)],cwd=ROOT,capture_output=True,text=True,timeout=120)
        log=out/f'seed_{seed}.log';log.write_text(result.stdout+result.stderr)
        if args.mutation:
            assert result.returncode and 'FABRIC_FAIL' in log.read_text(),log.read_text()
        else:assert result.returncode==0 and 'FABRIC_PASS' in log.read_text(),log.read_text()
        rows.append({'seed':seed,'exit_code':result.returncode,'log_sha256':sha(log)})
        print(log.read_text().strip(),flush=True)
    assert hashes=={name:sha(ROOT/name) for name in hashes}
    (out/'results.json').write_text(json.dumps({'status':'NEGATIVE_DETECTED' if args.mutation else 'PASS','mutation':args.mutation,'sources':hashes,'compile_manifest_sha256':sha(binary.with_name(binary.name+'.manifest.json')),'tests':rows},indent=2)+'\n')
if __name__=='__main__':main()
