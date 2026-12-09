"""Do not mislabel live native ECC recovery as an interrupted workspace."""
from pathlib import Path
import unittest

from campaign_status import workspace_processes


class WorkspaceProcessTests(unittest.TestCase):
    def setUp(self):
        self.project = Path('/example/project')
        self.workspace = self.project/'recovery'

    def match(self, argv, workspace=None):
        return workspace_processes(self.project, workspace or self.workspace,
            [{'pid': 123, 'start_ticks': 456, 'argv': argv}])

    def test_native_single_step(self):
        self.assertEqual(self.match(['/tools/ecc', 'run', '--project', str(self.project),
            '--workspace', 'recovery', '--only', 'sta']), [{'pid': 123, 'start_ticks': 456}])

    def test_native_equals_options(self):
        self.assertTrue(self.match(['/tools/ecc', 'run', '--project='+str(self.project),
            '--workspace=recovery', '--only=sta']))

    def test_wrong_workspace_or_project_is_not_live_evidence(self):
        self.assertFalse(self.match(['/tools/ecc', 'run', '--project', str(self.project),
            '--workspace', 'different']))
        self.assertFalse(self.match(['/tools/ecc', 'run', '--project', '/different/project',
            '--workspace', 'recovery']))

    def test_read_only_commands_do_not_establish_run_liveness(self):
        for command in ['status', 'report', 'signoff']:
            self.assertFalse(self.match(['/tools/ecc', command, '--project', str(self.project),
                '--workspace', 'recovery']))

    def test_python_runners_preserve_scope(self):
        self.assertTrue(self.match(['/python', '/repo/run_case.py', str(self.project),
            '--workspace', 'recovery']))
        self.assertFalse(self.match(['/python', '/repo/run_case.py', str(self.project)]))
        self.assertTrue(self.match(['/python', '/repo/run_case.py', str(self.project)], self.project/'full'))
        self.assertFalse(self.match(['/python', '/repo/run_bonded_case.py', str(self.project)]))
        self.assertTrue(self.match(['/python', '/repo/run_bonded_case.py', str(self.project)], self.project/'bonded'))

    def test_direct_worker_request_path(self):
        self.assertTrue(self.match(['/python', '/tools/worker.py', str(self.workspace/'19_sta_ecc/req.json')]))
        self.assertFalse(self.match(['/python', '/tools/worker.py', str(self.project/'other/19_sta_ecc/req.json')]))


if __name__ == '__main__':
    unittest.main()
