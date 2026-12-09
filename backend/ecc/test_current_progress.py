"""A clean result from another layout cannot qualify the selected workspace."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import summarize_results
from summarize_current_progress import original_drc_for_layout, read


class PhysicalEvidenceBindingTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        root_patch = patch.object(summarize_results, 'ROOT', self.root)
        root_patch.start()
        self.addCleanup(root_patch.stop)
        self.layout = self.root/'filled.def.gz'
        self.layout.write_bytes(b'exact selected physical artifact')
        self.result = self.root/'result.json'
        self.native = {
            'input_def_sha256': hashlib.sha256(self.layout.read_bytes()).hexdigest(),
            'macro_view_role': 'original', 'violation_count': 0,
            'macro_lef_sha256': 'original-macro',
            'original_macro_lef_sha256': 'original-macro',
            'native_binary_sha256': 'locked-native-binary',
            'calls': [{'name': 'def_init', 'result': True},
                      {'name': 'run_drc', 'result': True}],
        }

    def collect(self):
        self.result.write_text(json.dumps(self.native))
        return original_drc_for_layout(self.result, self.layout)

    def test_identical_layout_preserves_zero_and_binary(self):
        result = self.collect()
        self.assertEqual(result['status'], 'MATCHED_EXACT_FILLED_DEF')
        self.assertEqual(result['count'], 0)
        self.assertEqual(result['native_binary_sha256'], 'locked-native-binary')

    def test_different_layout_cannot_borrow_clean(self):
        self.layout.write_bytes(b'changed physical artifact')
        result = self.collect()
        self.assertEqual(result['status'], 'REJECTED_SCOPE_MISMATCH')
        self.assertIsNone(result['count'])

    def test_derived_view_cannot_claim_original_macro_check(self):
        self.native['macro_view_role'] = 'derived'
        self.assertEqual(self.collect()['status'], 'REJECTED_SCOPE_MISMATCH')

    def test_native_failure_missing_execution_or_wrong_view_cannot_pass(self):
        self.native['calls'][0]['result'] = False
        self.assertIsNone(self.collect()['count'])
        self.native['calls'] = []
        self.assertIsNone(self.collect()['count'])
        self.native['calls'] = [{'name': 'run_drc', 'result': True}]
        self.native['macro_lef_sha256'] = 'derived-macro'
        self.assertIsNone(self.collect()['count'])

    def test_missing_result_or_layout_is_not_zero(self):
        self.assertEqual(original_drc_for_layout(self.result, self.layout)['status'], 'MISSING')
        self.layout.unlink()
        result = self.collect()
        self.assertEqual(result['status'], 'NO_SELECTED_FILLED_LAYOUT')
        self.assertIsNone(result['count'])

    def test_large_json_is_rejected_before_parsing(self):
        with self.result.open('wb') as stream:
            stream.truncate(2*1024**2+1)
        with self.assertRaisesRegex(ValueError, 'Refuse unbounded JSON'):
            read(self.result)


if __name__ == '__main__':
    unittest.main()
