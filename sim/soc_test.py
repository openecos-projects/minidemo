#!/usr/bin/env python3
"""Run the established CPU/MMIO pin regression on the default SoC sources."""
import argparse
import importlib.util
import json
from pathlib import Path
import runpy
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
HARNESS = ROOT / 'eval/soc_compare'
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--gate', action='store_true')
args = parser.parse_args()

spec = importlib.util.spec_from_file_location('common', HARNESS / 'common.py')
config = importlib.util.module_from_spec(spec)
spec.loader.exec_module(config)
sys.modules['common'] = config
config.BUILD = ROOT / 'build/default_soc'
config.BUILD.mkdir(parents=True, exist_ok=True)

rtl = [ROOT / 'rtl/vendor/ysyx_25010028.v', ROOT / 'rtl/spi_fast/spi_flash.v',
       *sorted(p for p in (ROOT / 'ip/uart/rtl').glob('*.v')
               if p.name != 'uart_defines.v'), ROOT / 'rtl/minidemo.sv']
config.sources = lambda variant: rtl
config.includes = lambda variant: [ROOT / 'rtl/include', ROOT / 'ip/uart/rtl']
config.defines = lambda variant: []
inputs = [*rtl, ROOT / 'ip/uart/rtl/uart_defines.v',
          ROOT / 'rtl/include/soc_define.sv', Path(__file__)]
config.source_hashes = lambda variant: {str(p): config.sha(p) for p in inputs}
snapshot = config.source_hashes('uart_opt')
if args.gate:
    netlist = ROOT / 'backend/out/repaired/minidemo.v'
    manifest = json.loads((ROOT / 'backend/out/synth/manifest.json').read_text())
    for name, digest in manifest['sources'].items():
        assert config.sha(ROOT / name) == digest, ('Stale gate input', name)
    repair = json.loads((ROOT / 'backend/out/repaired/repair_check.json').read_text())
    assert config.sha(netlist) == repair['repaired_netlist_sha256']
    copied = config.BUILD / 'uart_opt/repaired/minidemo.v'
    copied.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(netlist, copied)
    snapshot[str(netlist)] = config.sha(netlist)

sys.argv = [str(HARNESS / 'simulate.py'), 'uart_opt', *(['--gate'] if args.gate else [])]
runpy.run_path(str(HARNESS / 'simulate.py'), run_name='__main__')
assert all(config.sha(Path(p)) == digest for p, digest in snapshot.items())
result_path = config.BUILD / 'uart_opt' / ('gate' if args.gate else 'rtl') / 'results.json'
result = json.loads(result_path.read_text())
result['configuration'] = 'default: uart_opt_uart_apb + spi_fast'
result['files'].update(snapshot)
result_path.write_text(json.dumps(result, indent=2) + '\n')
print('DEFAULT_SOC_PASS', result['kind'], len(result['rows']))
