import unittest
from queue_liveness import terminal_observation


class QueueLivenessTest(unittest.TestCase):
    def observe(self, **changes):
        args = dict(properties={'LoadState': 'not-found', 'ActiveState': 'inactive',
                                'MainPID': '0', 'Result': 'success', 'ExecMainStatus': '0'},
                    query_succeeded=True, admission_verified=True, cgroup_exists=False)
        args.update(changes)
        return terminal_observation(**args)

    def test_collected_unit_has_unknown_exit_result(self):
        value = self.observe()
        self.assertEqual(value['classification'], 'TERMINAL_MISSING_UNIT_AND_CGROUP')
        self.assertEqual(value['properties']['Result'], 'UNAVAILABLE_UNIT_GARBAGE_COLLECTED')
        self.assertEqual(value['properties']['ExecMainStatus'], 'UNAVAILABLE_UNIT_GARBAGE_COLLECTED')

    def test_query_error_cannot_release_slot(self):
        self.assertIsNone(self.observe(query_succeeded=False))

    def test_never_launched_missing_unit_is_not_completion(self):
        self.assertIsNone(self.observe(admission_verified=False))

    def test_retained_cgroup_cannot_release_slot(self):
        self.assertIsNone(self.observe(cgroup_exists=True))

    def test_live_process_wins_over_inactive_label(self):
        self.assertIsNone(self.observe(properties={'LoadState': 'loaded', 'ActiveState': 'inactive', 'MainPID': '123'}))

    def test_active_or_deactivating_unit_cannot_release_slot(self):
        for state in ['active', 'activating', 'deactivating', 'reloading']:
            with self.subTest(state=state):
                self.assertIsNone(self.observe(properties={'LoadState': 'loaded', 'ActiveState': state, 'MainPID': '0'}))

    def test_failed_execution_is_terminal_but_stays_failed(self):
        value = self.observe(properties={'LoadState': 'loaded', 'ActiveState': 'failed',
                                        'MainPID': '0', 'Result': 'signal', 'ExecMainStatus': '9'})
        self.assertEqual(value['properties']['Result'], 'signal')
        self.assertEqual(value['properties']['ExecMainStatus'], '9')

    def test_incomplete_observation_cannot_release_slot(self):
        self.assertIsNone(self.observe(properties={}))


if __name__ == '__main__':
    unittest.main()
