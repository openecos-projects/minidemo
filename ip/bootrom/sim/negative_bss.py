import os,sys,subprocess,shutil,json
from pathlib import Path
root=Path(__file__).resolve().parents[3];base=root/'ip/bootrom'
import argparse
p=argparse.ArgumentParser();p.add_argument('--recovery',type=Path,default=root/'build/bootrom/recovery');p.add_argument('--out',type=Path,default=root/'build/bootrom/negative_bss');a=p.parse_args();out=a.out.resolve();out.mkdir(parents=True,exist_ok=True)
sys.path.insert(0,str(root/'sim/rv32'));from build import build,source_files,sha
for directory in ['rtl','sw']:shutil.copytree(base/directory,out/directory,dirs_exist_ok=True)
p=out/'sw/boot.c';text=p.read_text();old='for(unsigned i=h->data/4;i<(h->data+h->bss)/4;i++)DRAM[i]=0;';assert text.count(old)==1;p.write_text(text.replace(old,'/* negative control: omit BSS clear */'))
subprocess.run(['python3',str(base/'tools/build_rom.py'),'--ip-dir',str(out),'--out',str(out)],check=True)
p=out/'host.cpp';s=(base/'sim/recovery.cpp').read_text().replace('"../../../sim/spi_flash_model.h"','"'+str(root/'sim/spi_flash_model.h')+'"')
s=s.replace('output+=char(byte);','output+=char(byte);if(output.find("BSS FAIL\\n")!=std::string::npos)throw std::runtime_error("BSS initialization missing");');p.write_text(s)
command=json.loads((a.recovery/'obj/Vrv32_soc.manifest.json').read_text())['inputs']['command']
index=command.index('-f');command[index:index+2]=['-Irtl/include','-Iip/uart/rtl','-Iip/i2c/rtl',*[str(f) for f in source_files(['verilator','-f','rtl/rv32_soc.f']) if f.suffix in ['.sv','.v']]]
command=[str(out/'rtl/ecos_bootrom_image.sv') if name==str(base/'rtl/ecos_bootrom_image.sv') else str(p) if name==str(base/'sim/recovery.cpp') else name for name in command]
command[command.index('--Mdir')+1]=str(out/'obj');binary=out/'obj/Vrv32_soc';build(binary,command,'rtl')
image=a.recovery/'good.bin';r=subprocess.run([str(binary),str(image),str(image),str(image),'valid_flash','0'],text=True,capture_output=True,timeout=120)
(out/'run.log').write_text(r.stdout+r.stderr);assert r.returncode and 'BSS initialization missing' in r.stderr,r.stdout+r.stderr
(out/'results.json').write_text(json.dumps({'status':'NEGATIVE_DETECTED','log_sha256':sha(out/'run.log'),'binary_manifest_sha256':sha(binary.with_name(binary.name+'.manifest.json')),'driver_sha256':sha(Path(__file__))},indent=2)+'\n')
print('BOOT_BSS_NEGATIVE_DETECTED')
