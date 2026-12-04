#!/usr/bin/env python3
"""Wrap the verified mapped SoC with real N55 pads and reset synchronizer."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[2] / "tools"))
from project_env import io_lib_dir

import hashlib
import json
from pathlib import Path
from soc_synth import ROOT, OUT, TT, MTT, NAME, execute

IODIR=Path(str(io_lib_dir()))
IOTT=IODIR/'ICSIOA_N55_3P3_tt_1p2_3p3_25c.lib'
CHIP=ROOT/'build/rv32_chip/eval'


def main():
    CHIP.mkdir(parents=True,exist_ok=True)
    prior=json.loads((OUT/'sta_manifest.json').read_text())
    assert prior['netlist_sha256']==hashlib.sha256((OUT/'soc.v').read_bytes()).hexdigest()
    for name,digest in prior['synthesis']['sources'].items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest
    inputs=[OUT/'soc.v',ROOT/'rtl/rv32_asic_top.sv',ROOT/'lib/tc_io.sv',ROOT/'rtl/i2c_pad.sv',ROOT/'rtl/gpio_pad.sv',TT,MTT,IOTT]
    hashes={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs}
    wrapper=(ROOT/'rtl/rv32_asic_top.sv').read_text()
    # Mapping has already resolved SRAM_SIM_MODEL=0; the netlist has no params.
    old='rv32_soc #(.SRAM_SIM_MODEL(SRAM_SIM_MODEL)) u_soc'
    assert wrapper.count(old)==1
    (CHIP/'wrapper.sv').write_text(wrapper.replace(old,'rv32_soc u_soc'))
    (CHIP/'synth.ys').write_text('\n'.join([
        f'read_liberty -lib -ignore_miss_func {TT}',f'read_liberty -lib -ignore_miss_func {MTT}',
        f'read_liberty -lib -ignore_miss_func {IOTT}',f'read_verilog {OUT/"soc.v"}',
        f'read_verilog -sv -DPDK_CX55 lib/tc_io.sv rtl/i2c_pad.sv rtl/gpio_pad.sv {CHIP/"wrapper.sv"}',
        'hierarchy -check -top rv32_asic_top','synth -top rv32_asic_top -flatten -noabc',
        f'dfflibmap -liberty {TT}',f'abc -liberty {TT}','clean','check -assert',
        f'select -assert-count 32 t:{NAME}','select -assert-count 19 t:P65_1233_PBMUX',
        'select -assert-none t:$dlatch t:$adlatch t:$_DLATCH_*',
        f'write_verilog -noattr -simple-lhs {CHIP/"chip.v"}',f'write_json {CHIP/"chip.json"}',
        f'tee -o {CHIP/"stats.json"} stat -json -liberty {TT} -liberty {MTT} -liberty {IOTT}'])+'\n')
    execute(['yosys','-Q','-T','-s',CHIP/'synth.ys'],CHIP/'synth.log')
    d=json.loads((CHIP/'chip.json').read_text())['modules']['rv32_asic_top']
    pads={n:c for n,c in d['cells'].items() if c['type']=='P65_1233_PBMUX'}
    for port in d['ports']:
        if port=='gpio':
            assert len(d['ports'][port]['bits'])==8
            for bit in d['ports'][port]['bits']:
                matched=[c for c in pads.values() if c['connections']['PAD']==[bit]]
                assert len(matched)==1
                pins=matched[0]['connections']
                assert pins['IE']==['1'] and pins['OD']==['0'] and pins['CS']==['1']
                assert isinstance(pins['OE'][0],int) and isinstance(pins['I'][0],int)
                assert pins['PU']==['0'] and pins['PD']==['0'] and pins['DS0']==['0'] and pins['DS1']==['1']
            continue
        matched=[(n,c) for n,c in pads.items() if c['connections']['PAD']==d['ports'][port]['bits']]
        assert len(matched)==1,(port,matched)
        n,c=matched[0];pins=c['connections'];is_input=port in ['clk','reset','uart_rx','spi_miso']
        if port in ('i2c_scl','i2c_sda'):
            assert pins['IE']==['1'] and pins['OE']==['1'] and pins['OD']==['1'] and isinstance(pins['I'][0],int)
        else:
            assert pins['OE']==[str(int(not is_input))] and pins['IE']==[str(int(is_input))]
        assert pins['PU']==['0'] and pins['PD']==['0'] and pins['DS0']==['0'] and pins['DS1']==['1']
        assert pins['CS']==['0' if port in ('reset','i2c_scl','i2c_sda') else '1']
    assert hashes=={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs}
    (CHIP/'manifest.json').write_text(json.dumps({'soc_sta':prior,'inputs':hashes,
        'netlist_sha256':hashlib.sha256((CHIP/'chip.v').read_bytes()).hexdigest(),
        'io_count':len(pads),'sram_count':32,'pad_configuration_audited':True},indent=2)+'\n')
    print('CHIP_SYNTH_PASS 19 N55 pads, 32 SRAM macros',flush=True)


if __name__=='__main__':main()
