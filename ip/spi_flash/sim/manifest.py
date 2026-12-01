#!/usr/bin/env python3
"""Bind final verification outputs to RTL, model, image and CX55 hashes."""
import hashlib,json,os,pathlib
P=pathlib.Path(__file__).resolve().parents[1];ROOT=P.parents[1];OUT=P/'build'
def sha(path):
    h=hashlib.sha256()
    with pathlib.Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()
results=json.loads((OUT/'results.json').read_text());equiv=json.loads((OUT/'equivalence/result.json').read_text())
model=pathlib.Path(os.environ.get('N25Q_MODEL',ROOT/'sim/vendor/n25q'))
image=pathlib.Path(os.environ.get('FLASH_IMAGE',ROOT/'build/vendor_flash/data.vmf'))
cells=pathlib.Path(os.environ.get('CX55_CELLS',ROOT/'build/vendor_flash/cx55_functional.v'))
for line in (model/'SHA256SUMS').read_text().splitlines():
    digest,name=line.split(None,1);name=name.strip().split('sim/vendor/n25q/',1)[-1]
    assert sha(model/name)==digest,(name,'Micron model digest mismatch')
assert image.stat().st_size==3*(1<<24),'expected complete three-byte 16 MiB oracle image'
assert results['mapped_netlist_sha256']==sha(OUT/'synth/mapped.v')
assert equiv['files'][str((OUT/'synth/mapped.v').resolve())]==sha(OUT/'synth/mapped.v')
for name,digest in results['files'].items():assert sha(P/name)==digest,name
for name,digest in equiv['files'].items():assert sha(name)==digest,name
boundaries=json.loads((OUT/'boundaries.json').read_text())
for name,digest in boundaries['files'].items():assert sha(P/name)==digest,name
reset_boundaries=json.loads((OUT/'reset_boundaries.json').read_text())
for name,digest in reset_boundaries['files'].items():assert sha(P/name)==digest,name
assert len(reset_boundaries['results'])==2
assert all('RESET_BOUNDARY_PASS resets=40' in r['summary'] for r in reset_boundaries['results'])
performance=json.loads((OUT/'performance/results.json').read_text())
for name,digest in performance['files'].items():assert sha(P/name)==digest,name
synthesis=json.loads((OUT/'synth/inputs.json').read_text())
core_limit=json.loads((OUT/'core_limit/results.json').read_text())
for name,digest in core_limit['files'].items():assert sha(name)==digest,name
assert synthesis['netlist_sha256']==sha(OUT/'synth/mapped.v')
assert synthesis['script_sha256']==sha(P/'sim/synth.py')
assert synthesis['sdc_sha256']==sha(P/'constraints/core.sdc')
for name,digest in synthesis['rtl'].items():assert sha(P/name)==digest,name
for name,digest in synthesis['liberties'].items():assert sha(name)==digest,name
required={'generic','relocated','single_cs','gate','max_cs','n25q','n25q_125','n25q_200','n25q_216','gate_n25q_200',
          'negative_miso','negative_mosi','negative_speed','negative_flash_rate'}
assert {r['name'] for r in results['results']}==required,'Incomplete acceptance run'
for row in results['results']:
    if not row['name'].startswith('negative_'):
        assert row.get('summary','').startswith('IP_PASS '),row
    else:assert row.get('expected_failure'),row
runtime=[P/'rtl/spi_flash_ip.sv',P/'rtl/spi_flash_command.sv',P/'rtl/spi_flash_reader.sv',
         P/'sw/spi_flash_ip.c',P/'sw/spi_flash_ip.h',P/'sim/ip_tb.sv',P/'sim/run.py',P/'sim/driver_tb.cpp',
         P/'sim/boundaries.py',P/'sim/synth.py',P/'sim/equivalence.py',P/'constraints/core.sdc',P/'Makefile']
runtime += [P/'sim/manifest.py',P/'README.md',P/'VALIDATION.md',P/'DESIGN.md',P/'sim/driver_test.py',P/'sim/driver_hooks.h',P/'sim/performance.py']
runtime += [P/'sim/report.py',P/'baseline_v1/stats.json',P/'baseline_v1/timing.json']
runtime += [P/'sim/reset_boundaries.py',P/'sim/core_limit.py']
runtime += [P/'files.f']
manifest={
 'rtl_and_verification_sources':{str(p.relative_to(P)):sha(p) for p in runtime},
 'preserved_fast_reader_sha256':sha(ROOT/'rtl/spi_fast/spi_flash.v'),
 'preserved_old_ip_sha256':{p.name:sha(p) for p in sorted((ROOT/'rtl/vendor/old_ip/spi/rtl').glob('*.v'))},
 'n25q_model_manifest_sha256':sha(model/'SHA256SUMS'),
 'n25q_model_sha256':sha(model/'code/N25Qxxx.v'),
 'full_flash_oracle_image':{'sha256':sha(image),'bytes':image.stat().st_size},
 'cx55_functional_model_sha256':sha(cells),
 'cx55_typical_synthesis':json.loads((OUT/'synth/stats.json').read_text())['modules']['\\spi_flash_ip'],
 'sta':json.loads((OUT/'synth/timing.json').read_text()),
 'hold_buffer_proof':json.loads((OUT/'synth/hold_proof.json').read_text()),
 'synthesis_inputs':synthesis,
 'core_limit':core_limit,
 'equivalence':equiv,
 'simulation':results,
 'performance':performance,
 'boundaries_sha256':sha(OUT/'boundaries.json'),
 'reset_boundaries':reset_boundaries,
}
(OUT/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
print('MANIFEST_PASS source files',len(runtime),'N25Q files verified by original SHA256SUMS')
