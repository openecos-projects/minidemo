"""Negative controls for integration metadata, the live bridge and metric comparisons."""
import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import ip_contract
from ip_contract import ROOT, MAP, validate
from ip_check import check
from ip_metrics import BASELINE, compare_route, compare_standalone, compare_benchmark


class Integration(unittest.TestCase):
    def setUp(self):
        self.spec = json.loads(MAP.read_text())
        self.ports = self.spec['ports']
        self.firmware = (ROOT/'sw/rv32/main.c').read_text()

    def test_address_alias(self):
        self.ports['gpio']['size'] = 8192
        with self.assertRaisesRegex(ValueError, 'overlap'):
            validate(self.spec, self.firmware)

    def test_register_boundaries(self):
        for offset in ('0x00', '0x02', '0x40'):
            self.ports['gpio']['sparse'] = {offset:'PROBE:rw'}
            with self.assertRaises(ValueError):
                validate(self.spec, self.firmware)

    def test_reserved_and_duplicate_irqs(self):
        for line in (0, 1, 32):
            self.ports['gpio']['irq'] = line
            with self.assertRaisesRegex(ValueError, 'PLIC ID'):
                validate(self.spec, self.firmware)

    def test_firmware_address(self):
        with self.assertRaisesRegex(ValueError, 'Firmware pointer GPIO'):
            validate(self.spec, self.firmware.replace('0x10002000', '0x10002800'))

    def test_pin_conflict(self):
        self.spec['pins'][5]['alt1'] = 'pwm_out[0]'
        with self.assertRaisesRegex(ValueError, 'Pin'):
            validate(self.spec, self.firmware)

    def test_wrong_contract_fails_on_real_bridge(self):
        (ROOT/'build').mkdir(exist_ok=True)
        for name, key, value, marker in [('wdg', 'holes', 'ignore', 'response 10005008'),
                                          ('gpio', 'irq', 6, 'PLIC gpio_irq')]:
            spec = copy.deepcopy(self.spec)
            spec['ports'][name][key] = value
            with self.subTest(name=name), TemporaryDirectory(dir=ROOT/'build') as tmp:
                out = Path(tmp)
                fixture = out/'map.json'
                fixture.write_text(json.dumps(spec))
                with patch.object(ip_contract, 'MAP', fixture), self.assertRaisesRegex(ValueError, 'mmio failed'):
                    check(out, False)
                self.assertIn(marker, (out/'mmio.log').read_text())
                self.assertFalse((out/'results.json').exists())


class Performance(unittest.TestCase):
    def setUp(self):
        self.old = json.loads(BASELINE.read_text())
        self.new = copy.deepcopy(self.old)

    def test_route_deltas_include_failures(self):
        self.new['physical']['area_um2'] += 42
        self.new['post_route_sta'][0]['hold_ns'] = -0.1
        self.new['post_route_sta'][0]['violation_report_entries'] = 1
        r = compare_route(self.old, self.new)
        self.assertEqual(r['physical']['area_um2']['delta'], 42)
        self.assertEqual(r['views']['tt']['hold_ns']['candidate'], -0.1)
        self.assertEqual(r['views']['tt']['violations']['delta'], 1)
        self.assertEqual(len(r['views']), 5)

    def test_incompatible_inputs(self):
        for field in ('tool_sha256','pdk_commit','library_sha256'):
            with self.subTest(field=field), self.assertRaises(ValueError):
                compare_route(self.old, dict(self.new, **{field:'invalid'}))
        self.new['physical']['rc_model'] = 'changed'
        with self.assertRaisesRegex(ValueError, 'RC model'):
            compare_route(self.old, self.new)

    def test_duplicate_corner(self):
        self.new['post_route_sta'][1]['corner'] = 'tt'
        with self.assertRaisesRegex(ValueError, 'PVT'):
            compare_route(self.old, self.new)

    def test_standalone_constraints(self):
        a, b = self.new['standalone_table_ppa']
        config = dict(top='ip', pdk_commit='pdk', period_ns=10, library_sha256='libs',
                      tool_sha256='tools', constraints_sha256='clock')
        a['configuration'] = config
        b['configuration'] = dict(config)
        self.assertEqual(compare_standalone(a,b)['cells']['delta'], b['cells']-a['cells'])
        b['configuration']['period_ns'] = 8
        with self.assertRaisesRegex(ValueError, 'conditions'):
            compare_standalone(a, b)

    def test_benchmark_image(self):
        bench = self.old['benchmark_comparison']
        changed = dict(status='PASS_REFERENCE_RESULTS', sys_mhz=100, spi_mhz=50,
                       workloads=bench['identical_workloads'])
        with self.assertRaisesRegex(ValueError, 'image'):
            compare_benchmark(self.old, changed, MAP)


if __name__ == '__main__':
    unittest.main()
