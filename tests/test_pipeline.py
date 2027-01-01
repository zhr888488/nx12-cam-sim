"""Exercise the non-agent workflow without NX or any model runtime."""
from pathlib import Path
import sys
from unittest import TestCase
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'bridge'))
from pipeline import run_pipeline


class PipelineTests(TestCase):
    def setUp(self):
        self.svc = Mock()
        self.svc.doctor.return_value = {'ready': True}
        self.svc.lookup.return_value = {'sha': 'source'}
        self.svc.submit.side_effect = lambda tool, arg, expected_sha: dict(job_id=tool+'-id',state='queued')
        self.svc.status.side_effect = lambda jid: dict(job_id=jid,state='done',result=dict(
            input_sha256='source',sha256='part',screen_passed=True,tool_id=jid))

    def run_flow(self):
        return run_pipeline(self.svc, 'demo.prt', lambda row: None, interval=0)

    def test_original_program_id_reused(self):
        self.assertEqual(self.run_flow()['tool_id'],'nx_export-id')
        calls = self.svc.submit.call_args_list
        self.assertEqual([c.args[0] for c in calls],['nx_plan','nx_program','nx_simulate','nx_verify','nx_export'])
        self.assertEqual(calls[1].kwargs['expected_sha'],'source')
        self.assertEqual([c.args[1] for c in calls[2:]],['nx_program-id']*3)

    def test_failed_simulation_blocks_export(self):
        ok = self.svc.status.side_effect
        self.svc.status.side_effect = lambda jid: dict(job_id=jid,state='failed') if jid=='nx_simulate-id' else ok(jid)
        with self.assertRaisesRegex(RuntimeError,'nx_simulate'):
            self.run_flow()
        self.assertEqual(self.svc.submit.call_count,3)

    def test_timeout_does_not_resubmit(self):
        with self.assertRaises(TimeoutError):
            run_pipeline(self.svc,'demo.prt',lambda row:None,timeout=0)
        self.svc.submit.assert_called_once()
