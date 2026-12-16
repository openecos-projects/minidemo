#!/usr/bin/env python3
"""Negative controls for the compilation cache; fixtures never edit design files."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import build


class BuildInputs(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.override = patch.object(build, 'ROOT', self.root)
        self.override.start()
        for name, text in {
            'Makefile': '# fixture\n', 'sim/rv32/Makefile': '# fixture\n',
            'sim/rv32/build.py': '# fixture\n',
            'rtl/top.f': '-f rtl/nested.f\n',
            'rtl/nested.f': '+incdir+rtl\nrtl/top.sv\n',
            'rtl/top.sv': '// `include "absent.vh"\n`include "model.vh"\n',
            'rtl/model.vh': '`include "leaf.vh"\n', 'rtl/leaf.vh': 'initial_value=0\n',
            'compile': '#!/usr/bin/env python3\nimport sys\nfrom pathlib import Path\n'
                       'if "reject" in Path("rtl/leaf.vh").read_text(): sys.exit(2)\n'
                       'Path(sys.argv[sys.argv.index("-o")+1]).write_text("compiled")\n'
        }.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        (self.root/'compile').chmod(0o755)
        self.binary = self.root/'build/firmware.elf'
        self.command = [str(self.root/'compile'), '-f', 'rtl/top.f', '-o', str(self.binary)]

    def tearDown(self):
        self.override.stop()
        self.directory.cleanup()

    def compile(self,runtime_inputs=()):
        return build.build(self.binary, self.command, 'firmware',runtime_inputs)

    def test_verilator_drivers(self):
        drivers = [self.root / name for name in ['compiler', 'linker']]
        for path in drivers:
            path.write_text('#!/bin/sh\nexit 0\n')
            path.chmod(0o755)
        cxx, link = map(str, drivers)
        with patch.dict(build.os.environ, CXX=cxx, LINK=''):
            command = [str(self.root/'compile'), '-f', 'rtl/top.f']
            default = build.snapshot(command, 'rtl')
            self.assertEqual(default['command'][-1], f'CXX={cxx} LINK={cxx}')
            command += ['-MAKEFLAGS', f'OPT_FAST=-O1 LINK={link}']
            before = build.snapshot(command, 'chip')
            self.assertEqual(before['command'][-1], f'OPT_FAST=-O1 CXX={cxx} LINK={link}')
            self.assertEqual(before, build.snapshot(before['command'], 'chip'))
            for path in drivers:
                self.assertIn(str(path), before['tools'])
                original = path.read_bytes()
                path.write_bytes(original + b'changed')
                self.assertNotEqual(before, build.snapshot(command, 'chip'))
                path.write_bytes(original)
            explicit = command + ['-MAKEFLAGS', f'CXX={link} LINK={cxx}']
            self.assertEqual(build.snapshot(explicit, 'vendor')['command'][-1],
                             f'OPT_FAST=-O1 CXX={link} LINK={cxx}')

    def test_complete_dependency_graph(self):
        sources = {str(p.relative_to(self.root)) for p in build.source_files(self.command)}
        self.assertTrue({'rtl/top.f', 'rtl/nested.f', 'rtl/top.sv', 'rtl/model.vh',
                         'rtl/leaf.vh', 'sim/rv32/Makefile', 'Makefile'} <= sources)

    def test_cache_and_independent_negative_controls(self):
        self.compile()
        stamp = build.manifest_path(self.binary)
        before = stamp.stat().st_mtime_ns
        self.compile()
        self.assertEqual(before, stamp.stat().st_mtime_ns)
        for name in ['rtl/model.vh', 'rtl/nested.f', 'sim/rv32/Makefile', 'compile']:
            path = self.root/name
            original = path.read_bytes()
            path.write_bytes(original+b'\n')
            with self.assertRaises(AssertionError, msg=name):
                build.validate_binary(self.binary)
            path.write_bytes(original)
            build.validate_binary(self.binary)
        for path in [self.binary, self.binary.with_name('firmware.elf.build.log')]:
            original = path.read_bytes()
            path.write_bytes(original+b'changed')
            with self.assertRaises(AssertionError):
                build.validate_binary(self.binary)
            path.write_bytes(original)
        self.command.append('-DNEW_PARAMETER=1')
        self.compile()
        self.assertNotEqual(before, stamp.stat().st_mtime_ns)
        self.assertIn('-DNEW_PARAMETER=1', json.loads(stamp.read_text())['inputs']['command'])

    def test_failure_invalidates_old_binary(self):
        self.compile()
        (self.root/'rtl/leaf.vh').write_text('reject\n')
        with self.assertRaises(RuntimeError):
            self.compile()
        self.assertFalse(build.manifest_path(self.binary).exists())
        with self.assertRaises(FileNotFoundError):
            build.validate_binary(self.binary)
        (self.root/'rtl/leaf.vh').write_text('recovered\n')
        self.compile()
        build.validate_binary(self.binary)

    def test_new_transitive_input(self):
        self.compile()
        (self.root/'rtl/new.vh').write_text('new dependency\n')
        with (self.root/'rtl/model.vh').open('a') as stream:
            stream.write('`include "new.vh"\n')
        with self.assertRaises(AssertionError):
            build.validate_binary(self.binary)
        self.compile()
        self.assertIn('rtl/new.vh', build.validate_binary(self.binary)['inputs']['sources'])

    def test_runtime_model_data_is_bound(self):
        image=self.root/'rtl/romcode';image.write_text('rom contents\n')
        self.compile([image])
        record=build.validate_binary(self.binary)
        self.assertIn('rtl/romcode',record['inputs']['sources'])
        image.write_text('changed ROM contents\n')
        with self.assertRaises(AssertionError):build.validate_binary(self.binary)


if __name__ == '__main__':
    unittest.main()
