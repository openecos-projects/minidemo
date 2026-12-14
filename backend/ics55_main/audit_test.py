#!/usr/bin/env python3
"""Content binding must survive unavailable Git metadata and reject changed inputs."""
import tempfile
from pathlib import Path
import unittest
from summarize import ROOT, sha, verify_input_record


class AuditInputs(unittest.TestCase):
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
