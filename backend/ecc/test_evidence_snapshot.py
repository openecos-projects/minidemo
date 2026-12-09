"""Integrity and bounded-memory checks for content-addressed ECC evidence."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
from pathlib import Path
import tempfile
import tracemalloc
import unittest
from unittest.mock import patch

import summarize_results


class EvidenceSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.patch = patch.object(summarize_results, 'ROOT', self.root)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.source = self.root/'report.bin'

    def assert_no_temporary_files(self):
        self.assertEqual(list((self.root/'build/ecc/evidence').glob('.snapshot-*')), [])

    def test_exact_snapshot_survives_source_replacement(self):
        original = bytes(range(256)) * 8193
        self.source.write_bytes(original)
        result = summarize_results.ref(self.source)
        self.source.write_bytes(b'replaced')
        self.assertEqual(result['sha256'], hashlib.sha256(original).hexdigest())
        self.assertEqual((self.root/result['path']).read_bytes(), original)
        self.assertEqual(result['observed_path'], 'report.bin')
        self.assert_no_temporary_files()

    def test_supplied_bytes_override_current_source(self):
        self.source.write_bytes(b'new live bytes')
        result = summarize_results.ref(self.source, b'captured earlier')
        self.assertEqual((self.root/result['path']).read_bytes(), b'captured earlier')
        self.assertEqual(self.source.read_bytes(), b'new live bytes')

    def test_existing_snapshot_never_creates_a_payload_copy(self):
        original = b'existing large snapshot\n' * 100000
        self.source.write_bytes(original)
        first = summarize_results.ref(self.source)
        with patch.object(summarize_results.tempfile, 'NamedTemporaryFile',
                          side_effect=AssertionError('unnecessary payload copy')):
            self.assertEqual(summarize_results.ref(self.source), first)
            self.assertEqual(summarize_results.ref(self.source, original), first)
        self.assert_no_temporary_files()

    def test_in_place_source_change_before_copy_is_rejected(self):
        self.source.write_bytes(b'original bytes')
        original_temporary = summarize_results.tempfile.NamedTemporaryFile

        def change_source(*args, **kwargs):
            self.source.write_bytes(b'changed! bytes')
            return original_temporary(*args, **kwargs)

        with patch.object(summarize_results.tempfile, 'NamedTemporaryFile', change_source):
            with self.assertRaisesRegex(ValueError, 'source changed while copying evidence'):
                summarize_results.ref(self.source)
        self.assert_no_temporary_files()
        self.assertEqual(list((self.root/'build/ecc/evidence').rglob(self.source.name)), [])

    def test_atomic_source_replacement_keeps_the_open_snapshot_consistent(self):
        original = b'captured original descriptor'
        self.source.write_bytes(original)
        original_temporary = summarize_results.tempfile.NamedTemporaryFile

        def replace_source(*args, **kwargs):
            replacement = self.root/'replacement.bin'
            replacement.write_bytes(b'new live inode')
            replacement.replace(self.source)
            return original_temporary(*args, **kwargs)

        with patch.object(summarize_results.tempfile, 'NamedTemporaryFile', replace_source):
            result = summarize_results.ref(self.source)
        self.assertEqual((self.root/result['path']).read_bytes(), original)
        self.assertEqual(result['sha256'], hashlib.sha256(original).hexdigest())
        self.assertEqual(self.source.read_bytes(), b'new live inode')
        self.assert_no_temporary_files()

    def test_in_place_source_change_before_reuse_is_rejected(self):
        self.source.write_bytes(b'original bytes')
        result = summarize_results.ref(self.source)
        frozen = self.root/result['path']
        original_open = Path.open
        changed = False

        def change_before_verify(path, *args, **kwargs):
            nonlocal changed
            if path == frozen and not changed:
                changed = True
                self.source.write_bytes(b'changed! bytes')
            return original_open(path, *args, **kwargs)

        with patch.object(Path, 'open', change_before_verify):
            with self.assertRaisesRegex(ValueError, 'corrupted evidence snapshot or changed source'):
                summarize_results.ref(self.source)
        self.assertTrue(changed)
        self.assertEqual(frozen.read_bytes(), b'original bytes')
        self.assert_no_temporary_files()

    def test_conflicting_concurrent_publisher_is_rejected(self):
        self.source.write_bytes(b'original bytes')

        def conflicting_publish(temporary, frozen):
            Path(frozen).write_bytes(b'conflicting publisher')
            raise FileExistsError(str(frozen))

        with patch.object(summarize_results.os, 'link', conflicting_publish):
            with self.assertRaisesRegex(ValueError, 'corrupted evidence snapshot'):
                summarize_results.ref(self.source)
        self.assert_no_temporary_files()

    def test_mutable_payload_cannot_change_between_hashing_and_writing(self):
        original = b'captured value'
        payload = bytearray(original)
        original_temporary = summarize_results.tempfile.NamedTemporaryFile

        class MutatingWriter:
            def __init__(self, wrapped):
                self.wrapped = wrapped
                self.name = wrapped.name

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return self.wrapped.__exit__(*args)

            def write(self, chunk):
                payload[:] = b'changed! value'
                return self.wrapped.write(chunk)

        def temporary(*args, **kwargs):
            return MutatingWriter(original_temporary(*args, **kwargs))

        with patch.object(summarize_results.tempfile, 'NamedTemporaryFile', temporary):
            result = summarize_results.ref(self.source, payload)
        self.assertEqual(payload, b'changed! value')
        self.assertEqual((self.root/result['path']).read_bytes(), original)
        self.assertEqual(result['sha256'], hashlib.sha256(original).hexdigest())
        self.assert_no_temporary_files()

    def test_concurrent_and_empty_snapshots(self):
        for payload in [b'', b'concurrent snapshot' * 10000]:
            self.source.write_bytes(payload)
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(lambda _: summarize_results.ref(self.source), range(8)))
            self.assertTrue(all(r == results[0] for r in results))
            self.assertEqual((self.root/results[0]['path']).read_bytes(), payload)
            self.assert_no_temporary_files()

    def test_corrupted_existing_snapshot_is_rejected(self):
        self.source.write_bytes(b'original')
        result = summarize_results.ref(self.source)
        frozen = self.root/result['path']
        for corrupted in [b'changed!', b'origina', b'original extra']:
            frozen.write_bytes(corrupted)
            with self.assertRaisesRegex(ValueError, 'corrupted evidence snapshot'):
                summarize_results.ref(self.source)
            self.assertEqual(frozen.read_bytes(), corrupted)
            self.assert_no_temporary_files()

    def test_missing_source_cleans_temporary_file(self):
        with self.assertRaises(FileNotFoundError):
            summarize_results.ref(self.source)
        self.assert_no_temporary_files()

    def test_large_file_and_existing_snapshot_use_bounded_memory(self):
        block = b'0123456789abcdef' * 65536
        expected = hashlib.sha256()
        with self.source.open('wb') as stream:
            for _ in range(64):
                stream.write(block)
                expected.update(block)
        tracemalloc.start()
        try:
            first = summarize_results.ref(self.source)
            second = summarize_results.ref(self.source)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertEqual(first, second)
        self.assertEqual(first['sha256'], expected.hexdigest())
        self.assertLess(peak, 8 * 1024**2)
        self.assert_no_temporary_files()


if __name__ == '__main__':
    unittest.main()
