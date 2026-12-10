"""Check exact configuration isolation and native thread-report parsing."""
import copy
from pathlib import Path
import tempfile
import unittest

from sta_thread_budget import configure, observed_threads


class StaThreadBudgetTests(unittest.TestCase):
    def test_only_thread_field_changes(self):
        original = {'max_parallel_corners': 1, 'liberty': [{'path': ['a.lib']}],
                    'signoff': [{'MAX': ['Cbest','Cworst']}], 'STA': {'-max_paths': '1000'}}
        frozen = copy.deepcopy(original)
        expected = copy.deepcopy(original); expected['STA']['-thread_number'] = '8'
        actual = configure(original, 8)
        self.assertEqual(actual, expected); self.assertEqual(original, frozen)
        actual['liberty'][0]['path'].append('changed')
        self.assertEqual(original, frozen)

    def test_absent_and_existing_thread_setting(self):
        original = {'max_parallel_corners': 1}
        self.assertEqual(configure(original, 4), {**original,'STA':{'-thread_number':'4'}})
        self.assertEqual(configure(configure(original, 16), 8),
                         {**original,'STA':{'-thread_number':'8'}})

    def test_invalid_or_parallel_settings_rejected(self):
        for n in [0,17,-1,True,1.5,'8']:
            with self.assertRaises(ValueError): configure({'max_parallel_corners':1}, n)
        for c in [{}, {'max_parallel_corners':2}, {'max_parallel_corners':1,'STA':[]}]:
            with self.assertRaises(ValueError): configure(c,8)

    def parse(self, body):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/'native.log';p.write_text(body)
            return observed_threads(p)

    def test_actual_report_shape_and_interleaved_diagnostic(self):
        body='[STA x DataManager.cpp:187 \x1b[1;34mInfo\x1b[0m printConfig]   thread_number\n'
        body+='ECC_CONSTRAINT_MATCH GPIO 8\n'
        body+='[STA x DataManager.cpp:188 Info printConfig]     128\n'
        body+='[STA x DataManager.cpp:187 Info printConfig]   thread_number\n'
        body+='[STA x DataManager.cpp:188 Info printConfig]     8\n'
        self.assertEqual(self.parse(body), [128,8])

    def test_absent_or_incomplete_report_is_not_success(self):
        self.assertEqual(self.parse('configured_workers=4\n'), [])
        for body in ['[STA printConfig] thread_number\n',
                     '[STA printConfig] thread_number\n[STA printConfig] path_report_number\n']:
            with self.assertRaises(ValueError): self.parse(body)


if __name__ == '__main__':
    unittest.main()
