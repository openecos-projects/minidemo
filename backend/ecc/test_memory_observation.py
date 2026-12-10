"""Memory sampling must survive unavailable optional cgroup controllers."""
import tempfile
import unittest
from pathlib import Path

from memory_observation import REQUIRED_FILES, read_memory_cgroup


class MemoryObservationTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name)
        for name in REQUIRED_FILES:
            (self.path / name).write_text('0\n')
        (self.path / 'memory.current').write_text('4096\n')
        (self.path / 'memory.max').write_text('51539607552\n')
        (self.path / 'memory.stat').write_text('anon 1024\nfile 3072\n')

    def test_missing_io_controller_retains_memory(self):
        (self.path / 'cpu.stat').write_text('usage_usec 12\n')
        result = read_memory_cgroup(self.path)
        self.assertEqual(result['memory.current'], '4096')
        self.assertEqual(result['memory.max'], '51539607552')
        self.assertEqual(result['memory.stat'], {'anon': 1024, 'file': 3072})
        self.assertEqual(result['cpu.stat'], 'usage_usec 12')
        self.assertNotIn('io.stat', result)
        self.assertEqual(result['optional_unavailable'], {
            'io.stat': {'error': 'FileNotFoundError', 'errno': 2},
        })

    def test_no_optional_controllers_retains_memory(self):
        result = read_memory_cgroup(self.path)
        self.assertEqual(set(result['optional_unavailable']), {'cpu.stat', 'io.stat'})
        self.assertEqual(result['memory.stat']['anon'], 1024)

    def test_available_optional_statistics_are_retained(self):
        for name in ['cpu.stat', 'io.stat']:
            (self.path / name).write_text('available\n')
        result = read_memory_cgroup(self.path)
        self.assertNotIn('optional_unavailable', result)
        self.assertEqual(result['io.stat'], 'available')

    def test_missing_required_file_invalidates_sample(self):
        (self.path / 'memory.current').unlink()
        with self.assertRaises(FileNotFoundError):
            read_memory_cgroup(self.path)

    def test_malformed_required_statistics_invalidate_sample(self):
        for content in ['anon bad\nfile 0\n', 'anon 0\nanon 1\nfile 0\n', 'anon 0\n']:
            with self.subTest(content=content):
                (self.path / 'memory.stat').write_text(content)
                with self.assertRaises(ValueError):
                    read_memory_cgroup(self.path)

    def test_unbounded_accounting_file_is_rejected(self):
        (self.path / 'memory.stat').write_text('x' * 65537)
        with self.assertRaises(ValueError):
            read_memory_cgroup(self.path)

    def test_malformed_current_is_not_reported_as_zero(self):
        for value in ['bad', '-1', 'max']:
            with self.subTest(value=value):
                (self.path / 'memory.current').write_text(value)
                with self.assertRaises(ValueError):
                    read_memory_cgroup(self.path)

    def test_oversized_optional_file_does_not_discard_memory(self):
        (self.path / 'io.stat').write_text('x' * 65537)
        result = read_memory_cgroup(self.path)
        self.assertEqual(result['memory.current'], '4096')
        self.assertEqual(result['optional_unavailable']['io.stat']['error'], 'ValueError')


if __name__ == '__main__':
    unittest.main()
