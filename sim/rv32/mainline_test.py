#!/usr/bin/env python3
"""Check input classification against actual Git-tracked file changes."""
import json,subprocess,tempfile,unittest
from pathlib import Path
import mainline

class InputTests(unittest.TestCase):
    def test_package_requires_connected_pads_and_negative_controls(self):
        from common import MEM_NAME, ROM_NAME
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory)
            chip=base/'chip'
            chip.mkdir()
            (chip/'chip.v').write_text('test')
            (chip/'inputs.json').write_text('{}')
            (chip/'results.json').write_text(json.dumps(dict(status='PASS_CDG_MAPPING',pads=19,
                netlist_sha256=mainline.sha(chip/'chip.v'),source_manifest_sha256=mainline.sha(chip/'inputs.json'))))
            (base/'sta').mkdir()
            def netlist(bad):
                cells={i:dict(type='PDBSDU',connections={'PAD':[0 if bad and i==1 else i]}) for i in range(19)}
                cells.update({i:dict(type=MEM_NAME) for i in range(19,51)})
                cells[51]=dict(type=ROM_NAME)
                module=dict(cells=cells,ports={'pins':dict(bits=list(range(19)))})
                (base/'sta/chip.after.json').write_text(json.dumps({'modules':{'rv32_asic_top':module}}))
            for folder,key,names,negative,ok in [
                ('cdg_io','case',['positive'],['oe_inverted','receiver_disabled'],'CDG_PAD_PASS cases=528'),
                ('cdg_fixed_output','variant',['vendor','adapter'],['oe_disabled','data_inverted'],
                 'FIXED_OUTPUT_PASS checks=512')]:
                d=base/'verification'/folder
                d.mkdir(parents=True)
                rows=[]
                for name in names+negative:
                    (d/f'{name}.log').write_text('FATAL: mismatch' if name in negative else ok)
                    rows.append({key:name,'exit_code':int(name in negative)})
                (d/'results.json').write_text(json.dumps({'runs':rows}))
            netlist(False)
            mainline.check_package(base)
            netlist(True)
            with self.assertRaises(AssertionError):mainline.check_package(base)
            netlist(False)
            (d/'oe_disabled.log').write_text(ok)
            with self.assertRaises(AssertionError):mainline.check_package(base)

    def test_stage_command_replay(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory, patch.object(mainline,'libraries',return_value=['std.lib']):
            root=Path(directory)
            for stage,reuse,count in [('functional',False,18),('backend',False,11),('backend',True,2)]:
                commands=mainline.stage_commands(stage,root,root,reuse)
                self.assertEqual(len(commands),count)
                rows=[]
                for name,command in commands:
                    log=root/(name+'.log')
                    log.write_text(name)
                    rows.append(dict(log=str(log),log_sha256=mainline.sha(log),command=command,exit_code=0))
                def check(values):
                    mainline.check_commands(stage,root,root,{'commands':values})
                check(rows)
                for bad in [rows[:-1],rows+[rows[0]],rows[::-1],
                            [dict(rows[0],command=['true']),*rows[1:]],
                            [dict(rows[0],log=rows[1]['log']),*rows[1:]],
                            [dict(rows[0],exit_code=1),*rows[1:]]]:
                    with self.assertRaises(AssertionError):
                        check(bad)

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
                for name in (sorted(mainline.RTL_RECOVERY) if profile=='rtl' else mainline.GATE_RECOVERY):
                    row={'name':name}
                    for kind in ('flash','packet'):
                        path=out/f'{name}_{kind}.bin'
                        path.write_text('modified' if change==kind else name)
                        row[kind+'_sha256']=mainline.sha(path)
                    log=out/f'{name}.log'
                    tag='wrong' if change=='name' else name
                    cycles=43 if change=='cycles' else 44
                    lines=[]
                    if name not in mainline.FLASH_BOOT:
                        lines=['ECOS ROM UART','READY']
                        if name not in mainline.NO_RETRY:lines+=['ERR','READY']
                        lines+=['OK']
                    result=(f'BOOT_RECOVERY_PASS scenario={tag} cycles={cycles} first_uart=1 '
                            f'attempts={lines.count("READY")} errors={lines.count("ERR")}')
                    if change=='response':lines+=['ERR','READY']
                    log.write_text('\n'.join([*lines,'RECOVERY APP PASS',result,'']))
                    row['log_sha256']=mainline.sha(log)
                    rows.append(row)
                if change=='missing':rows.pop()
                if change=='duplicate':rows.append(rows[-1])
                (out/'results.json').write_text(json.dumps({'status':'PASS','profile':profile,'tests':rows}))
            populate('functional/recovery','rtl')
            populate('backend/gate_recovery','gate')
            mainline.compare_recovery(base)
            for change in ('missing','duplicate','flash','packet','name','cycles','response'):
                populate('backend/gate_recovery','gate',change)
                with self.assertRaises(AssertionError,msg=change):
                    mainline.compare_recovery(base)
            populate('backend/gate_recovery','gate')
            for change in ('missing','duplicate','response'):
                populate('functional/recovery','rtl',change)
                with self.assertRaises(AssertionError,msg=change):
                    mainline.compare_recovery(base)

    def test_half_cycle_port_trace(self):
        with tempfile.TemporaryDirectory() as directory:
            paths=[Path(directory)/name for name in ('rtl','vendor','gate')]
            good=bytes([0]*8+[1,0])*5
            for path in paths:path.write_bytes(good)
            self.assertEqual(mainline.compare_pins(paths,4),mainline.sha(paths[0]))
            for path in paths[1:]:
                path.write_bytes(good[:27]+b'\x20'+good[28:])
                with self.assertRaisesRegex(AssertionError,'cycle 2, phase 1, byte 2'):
                    mainline.compare_pins(paths,4)
                path.write_bytes(good[:-5])
                with self.assertRaises(AssertionError):
                    mainline.compare_pins(paths,4)
                path.write_bytes(good)
            for path in paths:path.write_bytes(bytes(len(good)))
            with self.assertRaisesRegex(AssertionError,'phase transitions'):
                mainline.compare_pins(paths,4)

    def test_generated_spi_clock_paths(self):
        blocks=['SYS 10.00 0.00 5.00','SPI_SCK 20.00 5.00 15.00 (generated)']
        for port in mainline.SPI_PORTS:
            for mode in ('max','min'):
                blocks.extend([f'CHECK {port} {mode}',f'Path Type: {mode}'])
                if port=='spi_miso':
                    blocks.extend(['Startpoint: spi_miso (input)','Endpoint: spi_miso_capture (FF)',
                                   '15 15 clock SPI_SCK (fall edge)','0.3 15.3 clock network delay (propagated)',
                                   ('8.1000' if mode=='max' else '-0.1000')+' 0.0 ^ input external delay',
                                   ('35 35' if mode=='max' else '15 15')+' clock SYS (fall edge)','clk (in)'])
                else:
                    if port=='spi_mosi':
                        launch='15 15' if mode=='max' else '5 5'
                        blocks.append(launch+' clock SYS (fall edge)')
                        capture='25 25' if mode=='max' else '-5 -5'
                    else:
                        launch='0 0' if mode=='max' else '10 10'
                        blocks.append(launch+' clock SYS (rise edge)')
                        capture='15 15' if mode=='max' else '-5 -5'
                    blocks.extend([f'Endpoint: {port} (output port clocked by SPI_SCK)',
                                   capture+' clock SPI_SCK (rise edge)','clk (in)','v ff/CKN (FF)','^ ff/Q (FF)','spi_sck (out)',
                                   ('-5.1000' if mode=='max' else '5.1000')+' 0.0 output external delay'])
                blocks.append(('-0.2000' if mode=='max' else '0.1000')+' 0.0 clock uncertainty')
                blocks.append('0.2000 slack (MET)')
        text='\n'.join(blocks)
        self.assertEqual(len(mainline.spi_margins(text)),6)
        for before,after in [('8.1000','7.1000'),('20.00','12.00'),('SPI_SCK','wrong'),('clk (in)','missing'),
                             ('0.3 15.3','0.0 15.0'),('spi_sck (out)','missing'),('CHECK spi_cs_n','CHECK spi_mosi'),
                             ('(MET)','(VIOLATED)'),('0.2000 slack','-0.2000 slack'),('SYS 10.00','STA-1062\nSYS 10.00'),
                             ('35 35','45 45'),('ff/Q','other/Q'),('0.1000 0.0 clock','0.0000 0.0 clock')]:
            with self.assertRaises(AssertionError,msg=before):
                mainline.spi_margins(text.replace(before,after))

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
