#!/usr/bin/env python3
"""Build the immutable ROM image from its freestanding firmware."""
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
ROM_NAME='ics55_ecos_rom_1024x32_m8_b1_vt1_ports'
ROM_CODE=ROOT/'lib/rom'/ROM_NAME/(ROM_NAME+'.romcode')
sys.path.insert(0,str(ROOT/'tools'));from project_env import cross_prefix
sys.path.insert(0,str(ROOT/'sim/rv32'));from build import build,executable,sha
import subprocess

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--ip-dir',type=Path,default=ROOT/'ip/bootrom')
    parser.add_argument('--out',type=Path,default=ROOT/'build/bootrom/firmware');parser.add_argument('--sys-mhz',type=int,default=100)
    parser.add_argument('--check',action='store_true',help='Verify the RTL image and generated ROM macro contents');args=parser.parse_args()
    assert 1<=args.sys_mhz<=216
    hz=args.sys_mhz*1000000;divisor=round(hz/(16*115200));assert 1<=divisor<65536
    assert abs(hz/(16*divisor)/115200-1)<0.02,'UART baud error exceeds 2%'
    base=args.ip_dir.resolve();out=args.out.resolve();out.mkdir(parents=True,exist_ok=True)
    cc=cross_prefix();elf=out/'boot.elf'
    gcc=executable(cc+'gcc');objcopy=executable(cc+'objcopy')
    command=[str(gcc),'-march=rv32ic','-mabi=ilp32','-std=c11','-Os','-ffreestanding','-fno-builtin','-msmall-data-limit=0','-nostdlib','-nostartfiles',f'-DBOOT_SYS_HZ={hz}u',f'-DBOOT_UART_DIVISOR={divisor}u',f'-Wl,--no-relax,-T,{base}/sw/link.ld,-Map,{out}/boot.map',str(base/'sw/start.S'),str(base/'sw/boot.c'),'-o',str(elf)]
    build(elf,command,'firmware')
    binary=out/'boot.bin';objcopy_digest=sha(objcopy)
    subprocess.run([str(objcopy),'-O','binary',str(elf),str(binary)],check=True)
    assert sha(objcopy)==objcopy_digest,'objcopy changed while generating ROM'
    data=binary.read_bytes();assert len(data)<=4096 and len(data)%4==0
    rows=[f"32'd{i//4}: data=32'h{int.from_bytes(data[i:i+4],'little'):08x};" for i in range(0,len(data),4)]
    words=[int.from_bytes(data[i:i+4],'little') for i in range(0,len(data),4)]
    words.extend([0x13]*(1024-len(words)))
    romcode=''.join(f'{word:032b}\n' for word in words)
    output_romcode=out/'boot.romcode'
    output_romcode.write_text(romcode)
    generated=base/'rtl/ecos_bootrom_image.sv'
    contents='// Generated from the checked boot firmware; do not edit by hand.\nmodule ecos_bootrom_image(input wire [31:0] address,output reg [31:0] data);\nalways @* case(address)\n'+'\n'.join(rows)+"\ndefault:data=32'h00000013;\nendcase\nendmodule\n"
    if args.check:
        assert generated.read_text()==contents,'ROM table does not match firmware/compiler configuration'
        assert ROM_CODE.is_file() and ROM_CODE.read_text()==romcode,'Generated ROM macro does not contain the checked firmware'
        artifacts=json.loads((ROM_CODE.parent/'artifact_manifest.json').read_text())
        for name,digest in artifacts['files'].items():
            assert sha(ROM_CODE.parent/name)==digest,f'Generated ROM view changed: {name}'
        generation=json.loads((ROM_CODE.parent/'generation.json').read_text())
        assert generation['romContentSha256']==artifacts['macro_romcode_sha256']==sha(ROM_CODE),'Generated ROM provenance/content mismatch'
    else:generated.write_text(contents)
    record={'status':'BUILT','sys_hz':hz,'uart_divisor':divisor,'bytes':len(data),'binary_sha256':sha(binary),'rtl_sha256':sha(generated),'romcode_sha256':sha(output_romcode),'macro_romcode_sha256':sha(ROM_CODE) if ROM_CODE.exists() else None,'build_manifest_sha256':sha(elf.with_name(elf.name+'.manifest.json')),'objcopy':str(objcopy),'objcopy_sha256':objcopy_digest}
    (out/'results.json').write_text(json.dumps(record,indent=2)+'\n');print(json.dumps(record,indent=2))
if __name__=='__main__':main()
