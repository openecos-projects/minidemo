#!/usr/bin/env python3
"""Content binding must survive unavailable Git metadata and reject changed inputs."""
import tempfile
import json
import subprocess
import sys
import checkpoint
from physical import checkpoint_digest
from pathlib import Path
import unittest
from summarize import ROOT, sha, verify_input_record


class AuditInputs(unittest.TestCase):
    def test_checkpoint_precedes_detail_and_binds_each_input(self):
        flow=(ROOT/'backend/ics55_main/physical.tcl').read_text()
        self.assertLess(flow.index('estimate_parasitics -global_routing -spef_file'),flow.index('PRE_DETAIL_SHA256'))
        self.assertLess(flow.index('PRE_DETAIL_SHA256'),flow.index('detailed_route -'))
        with tempfile.TemporaryDirectory() as directory:
            stage=Path(directory)
            for name in checkpoint.FILES:
                (stage/name).write_text(name)
            (stage/'inputs.json').write_text(json.dumps({'inputs':{}}))
            digest=subprocess.check_output([sys.executable,checkpoint.__file__,stage],text=True).strip()
            marker=f'PRE_DETAIL_SHA256 {digest}\n'
            self.assertEqual(checkpoint_digest('GLOBAL_COMPLETE\n'+marker+'Error: routing'),digest)
            self.assertIsNone(checkpoint_digest('GLOBAL_COMPLETE'))
            self.assertIsNone(checkpoint_digest(marker*2))
            checkpoint.check(stage,digest)
            for name in (*checkpoint.FILES,checkpoint.STAMP):
                path=stage/name
                original=path.read_bytes()
                path.write_bytes(original+b'changed')
                with self.assertRaises(AssertionError,msg=name):
                    checkpoint.check(stage,digest)
                path.write_bytes(original)
            with self.assertRaises(AssertionError):
                checkpoint.seal(stage)
            (stage/'rc.tcl').unlink()
            with self.assertRaises(FileNotFoundError):
                checkpoint.check(stage,digest)

    def test_source_snapshot_and_negative_controls(self):
        with tempfile.TemporaryDirectory() as directory:
            snapshot=Path(directory)
            source=snapshot/'rtl/example.sv'
            source.parent.mkdir()
            source.write_text('module example; endmodule\n')
            record={'git_commit':'nonexistent-commit',
                    'inputs':{str(ROOT/'rtl/example.sv'):sha(source)}}
            verify_input_record(record,snapshot)
            (snapshot/'README.md').write_text('Documentation is not an RTL input.\n')
            verify_input_record(record,snapshot)
            source.write_text('module changed; endmodule\n')
            with self.assertRaises(AssertionError):verify_input_record(record,snapshot)
            source.unlink()
            with self.assertRaises(FileNotFoundError):verify_input_record(record,snapshot)


if __name__=='__main__':unittest.main()
