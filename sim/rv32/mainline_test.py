#!/usr/bin/env python3
"""Check input classification against actual Git-tracked file changes."""
import json,subprocess,tempfile,unittest
from pathlib import Path
import mainline

class InputTests(unittest.TestCase):
    def test_reports_and_drivers_have_distinct_roles(self):
        original=mainline.ROOT
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            files=['rtl/soc.sv','sim/rv32/build.py','sim/rv32/main.cpp','model.h','cells.lib','Makefile',
                   'backend/ics55_main/results.json','sim/rv32/mainline.py','README.md']
            for name in files:
                p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('original\n')
            subprocess.run(['git','init','-q',directory],check=True)
            subprocess.run(['git','add','.'],cwd=root,check=True)
            mainline.ROOT=root
            try:
                accepted=mainline.snapshot()
                for name in ['README.md','backend/ics55_main/results.json','sim/rv32/mainline.py']:
                    (root/name).write_text('updated output or orchestration\n')
                self.assertEqual(mainline.snapshot(),accepted)
                for name in files[:6]:
                    p=root/name;p.write_text('modified design input\n')
                    self.assertNotEqual(mainline.snapshot(),accepted,name)
                    p.write_text('original\n')
                (root/'model.h').unlink()
                self.assertNotEqual(mainline.snapshot(),accepted)
            finally:mainline.ROOT=original

    def test_recovery_requires_same_scenarios_packets_and_cycles(self):
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory)
            def populate(folder,profile,change=''):
                out=base/folder
                out.mkdir(parents=True,exist_ok=True)
                (out/'good.bin').write_bytes(b'good')
                rows=[]
                for name in mainline.GATE_RECOVERY:
                    row={'name':name}
                    for kind in ('flash','packet'):
                        path=out/f'{name}_{kind}.bin'
                        path.write_text('modified' if change==kind else name)
                        row[kind+'_sha256']=mainline.sha(path)
                    log=out/f'{name}.log'
                    tag='wrong' if change=='name' else name
                    cycles=43 if change=='cycles' else 44
                    log.write_text(f'BOOT_RECOVERY_PASS scenario={tag} cycles={cycles}\n')
                    row['log_sha256']=mainline.sha(log)
                    rows.append(row)
                if change=='missing':rows.pop()
                if change=='duplicate':rows.append(rows[-1])
                (out/'results.json').write_text(json.dumps({'status':'PASS','profile':profile,'tests':rows}))
            populate('functional/recovery','rtl')
            populate('backend/gate_recovery','gate')
            mainline.compare_recovery(base)
            for change in ('missing','duplicate','flash','packet','name','cycles'):
                populate('backend/gate_recovery','gate',change)
                with self.assertRaises(AssertionError,msg=change):
                    mainline.compare_recovery(base)

    def test_child_artifact_mutations_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);child=root/'gate';child.mkdir()
            (root/'results.json').write_text('outer record')
            p=child/'model.v';p.write_text('original')
            r={'artifacts':mainline.inventory(root)}
            mainline.verify_stage(root,r)
            p.write_text('changed')
            with self.assertRaises(AssertionError):mainline.verify_stage(root,r)
            p.write_text('original');p.unlink()
            with self.assertRaises(AssertionError):mainline.verify_stage(root,r)

if __name__=='__main__':unittest.main()
