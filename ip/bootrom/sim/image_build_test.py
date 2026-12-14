#!/usr/bin/env python3
"""Exercise the real Makefile image rule in an isolated checkout."""
import json,os,subprocess,sys,tempfile,unittest,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]

class ImageBuildTests(unittest.TestCase):
 def test_rom_with_path_only_toolchain(self):
  prefix=os.environ.get('CROSS_COMPILE','riscv64-unknown-elf-')
  env=os.environ.copy()
  env.pop('CROSS_COMPILE',None)
  with tempfile.TemporaryDirectory(dir=ROOT/'build') as d:
   root=Path(d)
   for name in ['gcc','objcopy']:
    (root/('riscv64-unknown-elf-'+name)).symlink_to(Path(shutil.which(prefix+name)).resolve())
   env['PATH']=str(root)+os.pathsep+env['PATH']
   subprocess.run([sys.executable,ROOT/'ip/bootrom/tools/build_rom.py','--check','--out',root],
                  cwd=ROOT,env=env,check=True,capture_output=True,timeout=120)
   result=json.loads((root/'results.json').read_text())
   self.assertEqual(Path(result['objcopy']),(root/'riscv64-unknown-elf-objcopy').resolve())

 def test_packer_and_corrupt_output_cannot_reuse_acceptance(self):
  with tempfile.TemporaryDirectory(dir=ROOT/'build') as d:
   root=Path(d)
   for name in ['Makefile','sim/rv32/Makefile','sim/rv32/build.py','tools/project_env.py','sw/rv32/start.S','sw/rv32/main.c','sw/rv32/link.ld','sim/rv32/muldiv_vectors.py','ip/bootrom/tools/image.py']:
    p=root/name;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/name,p)
   for name in subprocess.check_output(['git','ls-files'],cwd=ROOT,text=True).splitlines():
    if Path(name).name=='Makefile' or Path(name).suffix=='.mk':
     p=root/name;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/name,p)
   out=root/'build/app';image=out/'firmware.bin';stamp=out/'firmware.bin.manifest.json'
   command=['make',f'RV32_OUT={out}',str(image)]
   def run():return subprocess.run(command,cwd=root,text=True,capture_output=True,timeout=120)
   r=run();self.assertEqual(r.returncode,0,r.stdout+r.stderr);original=image.read_bytes();self.assertTrue(stamp.exists())
   image.write_bytes(b'corrupt');r=run();self.assertEqual(r.returncode,0,r.stdout+r.stderr);self.assertEqual(image.read_bytes(),original)
   p=root/'ip/bootrom/tools/image.py';content=p.read_text();p.write_text(content+'\nraise RuntimeError("PACKER_MUTATION")\n')
   r=run();self.assertNotEqual(r.returncode,0);self.assertIn('PACKER_MUTATION',r.stderr);self.assertFalse(stamp.exists())
   p.write_text(content);r=run();self.assertEqual(r.returncode,0,r.stdout+r.stderr);self.assertTrue(stamp.exists())
if __name__=='__main__':unittest.main()
