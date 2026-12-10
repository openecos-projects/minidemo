"""Integrity and writeback checks for the separate large-artifact collector."""
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from bounded_evidence import bounded_ref


class BoundedEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root/'sample.spef'
        self.source.write_bytes(b'abcdef'*2000+b'end')

    def run_ref(self, **kw):
        return bounded_ref(self.source, root=self.root, **kw)

    def assert_clean(self):
        self.assertFalse(list((self.root/'build/ecc/evidence').glob('.bounded-snapshot-*')))

    def test_exact_content_and_reference(self):
        result = self.run_ref()
        self.assertEqual(result['observed_path'], 'sample.spef')
        self.assertEqual(result['sha256'], hashlib.sha256(self.source.read_bytes()).hexdigest())
        self.assertEqual((self.root/result['path']).read_bytes(), self.source.read_bytes())
        self.assert_clean()

    def test_existing_snapshot_is_verified_without_writing(self):
        result = self.run_ref()
        with patch('bounded_evidence.tempfile.NamedTemporaryFile', side_effect=AssertionError('No rewrite')):
            self.assertEqual(self.run_ref(), result)

    def test_existing_corruption_and_trailing_data_rejected(self):
        result = self.run_ref(); frozen = self.root/result['path']
        for data in [b'bad', self.source.read_bytes()+b'extra']:
            frozen.write_bytes(data)
            with self.assertRaises(ValueError):
                self.run_ref()
        self.assert_clean()

    def test_empty_file(self):
        self.source.write_bytes(b'')
        result = self.run_ref()
        self.assertEqual((self.root/result['path']).read_bytes(), b'')

    def test_sync_bounds_even_when_chunk_does_not_divide_budget(self):
        real_sync = os.fdatasync; positions = []
        def sync(fd):
            positions.append(os.lseek(fd, 0, os.SEEK_CUR))
            real_sync(fd)
        with patch('bounded_evidence.os.fdatasync', side_effect=sync):
            self.run_ref(chunk_bytes=1024, flush_bytes=2500)
        self.assertGreater(len(positions), 1)
        self.assertTrue(all(b-a <= 2500 for a,b in zip([0]+positions, positions)))
        self.assertEqual(positions[-1], self.source.stat().st_size)

    def test_copy_sync_failure_cleans_unpublished_temporary(self):
        with patch('bounded_evidence.os.fdatasync', side_effect=OSError('writeback failure')):
            with self.assertRaises(OSError):
                self.run_ref()
        self.assert_clean()
        self.assertFalse(list((self.root/'build/ecc/evidence').glob('*/sample.spef')))

    def test_source_change_between_hash_and_copy_rejected(self):
        real_temp = tempfile.NamedTemporaryFile
        def create(**kw):
            self.source.write_bytes(b'changed')
            return real_temp(**kw)
        with patch('bounded_evidence.tempfile.NamedTemporaryFile', side_effect=create):
            with self.assertRaises(ValueError):
                self.run_ref(chunk_bytes=1024)
        self.assert_clean()

    def test_atomic_path_replacement_preserves_open_source(self):
        original = self.source.read_bytes(); real_temp = tempfile.NamedTemporaryFile
        def create(**kw):
            replacement = self.source.with_suffix('.new')
            replacement.write_bytes(b'replacement'); replacement.replace(self.source)
            return real_temp(**kw)
        with patch('bounded_evidence.tempfile.NamedTemporaryFile', side_effect=create):
            result = self.run_ref()
        self.assertEqual((self.root/result['path']).read_bytes(), original)
        self.assertEqual(self.source.read_bytes(), b'replacement')

    def test_concurrent_publisher_verified(self):
        real_link = os.link
        def collision(source, target):
            real_link(source, target)
            raise FileExistsError()
        with patch('bounded_evidence.os.link', side_effect=collision):
            result = self.run_ref()
        self.assertEqual((self.root/result['path']).read_bytes(), self.source.read_bytes())
        self.assert_clean()

    def test_corrupt_concurrent_publisher_rejected(self):
        def collision(source, target):
            Path(target).write_bytes(b'corrupt')
            raise FileExistsError()
        with patch('bounded_evidence.os.link', side_effect=collision):
            with self.assertRaises(ValueError):
                self.run_ref()
        self.assert_clean()

    def test_invalid_budgets_rejected(self):
        for chunk, flush in [(0,1024),(1024,0),(2048,1024)]:
            with self.assertRaises(ValueError):
                self.run_ref(chunk_bytes=chunk, flush_bytes=flush)


if __name__ == '__main__':
    unittest.main()
