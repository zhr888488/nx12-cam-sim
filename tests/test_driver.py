"""Exercise the real driver and publication gate against a synthetic journal transport."""
from contextlib import ExitStack
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import program
from pruning import retained_build
from verify_receipt import verify_pruning


class Driver(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source = self.root/'source.prt'
        self.source.write_bytes(b'synthetic source')
        self.out = self.root/'out'
        self.target = self.out/'source_已编程_仿真待验_v3.prt'
        self.fail = None
        self.calls = []
        self.indexed = True
        steps = [dict(name='01_ROUGH',mode='ROUGH'),dict(name='02_IDX_120_D4',mode='INDEX'),
                 dict(name='03_REST',mode='REST',rest=True)]
        ops = [dict(name=s['name'],kind='CavityMilling',tool='T1',length=8,cutting_length=5,events=6,
                    shapes={'1':6},has_path=True,needs_regen=False,motion_sha256=s['name'],incoming_mm3=v)
               for s,v in zip(steps,[100,70,70])]
        self.trial = dict(plan=dict(steps=steps,stock=[0,0,0,5,5,4],design_mm3=55,targets=[1],origin=[0,0,4],machine='sim'),
                          operations=ops,tools={})
        self.prune = dict(unloaded=0,before=ops,after=ops[::2],removed=[steps[1]['name']])
        self.build = retained_build(self.trial,self.prune)
        stack = ExitStack();self.addCleanup(stack.close)
        for name,opts in [('program.subprocess.run',dict(side_effect=self.journal)),
                          ('program.validate_geometry',{}),('verify_receipt.validate_geometry',{}),
                          ('stock_compare.compare',dict(return_value={})),('stock_compare.bores',dict(return_value=[])),
                          ('program.screen',dict(side_effect=lambda r:['blocked'] if self.fail=='screen' else [])),
                          ('receipt.save',{})]:stack.enter_context(patch(name,**opts))

    def journal(self,cmd,cwd,env,**kwargs):
        phase=env['NX12_PHASE'];self.calls.append(phase)
        self.assertFalse(self.target.exists())
        if phase=='build':
            if self.fail in ('empty','twice','drift','dirty','saved','other') and (
                    self.calls.count('build')==1 or self.fail=='twice'):
                report=dict(error='No path',failed_op='03_REST',plan=deepcopy(self.trial['plan']))
                if self.fail!='other':report['failure']='empty_rest'
                if self.fail=='dirty':(cwd/'raw.prt').write_bytes(b'changed')
                if self.fail=='saved':(cwd/'candidate.prt').write_bytes(b'partial')
                if self.fail=='drift':report['plan']['steps'][2]['diameter']=2
                program.write(cwd/'build.json',report);return
            if self.indexed:
                (cwd/'trial.prt').write_bytes(b'with empty op')
                program.write(cwd/'trial.json',self.trial)
            else:
                (cwd/'candidate.prt').write_bytes(b'good')
                program.write(cwd/'build.json',self.build)
        elif phase=='snapshot':
            rows=deepcopy(self.trial['operations'])
            if self.fail=='snapshot':rows[1]['motion_sha256']='stale'
            program.write(cwd/'snapshot.json',dict(unloaded=0,operations=rows))
        elif phase=='prune':
            if self.fail=='save':
                program.write(cwd/'prune.json',dict(error='SaveAs failed'));return
            if self.fail=='trial':(cwd/'trial.prt').write_bytes(b'changed')
            (cwd/'candidate.prt').write_bytes(b'good')
            program.write(cwd/'prune.json',self.prune)
        elif phase=='check':
            report=deepcopy(self.build)
            report.update(as_opened=self.build['operations'],simulation=dict(target_mm3=55,final_mm3=55,facets=20))
            if self.fail=='unstable':report['operations'][1]['incoming_mm3']=64
            if self.fail=='changed':(cwd/'candidate.prt').write_bytes(b'changed')
            program.write(cwd/'check.json',report)
        else:raise AssertionError(phase)

    def generate(self):return program.run.__wrapped__(self.source,self.out,Path(sys.executable))

    def test_isolated_and_non_overwriting(self):
        self.assertEqual(self.generate(),self.target)
        self.assertEqual(self.calls,['build','snapshot','prune','check'])
        job,=self.out.glob('nx12-*')
        read=lambda name:json.loads((job/name).read_text(encoding='utf8'))
        self.assertEqual(verify_pruning(job,read('build.json'),read('summary.json')),'verified')
        self.assertEqual(self.target.read_bytes(),b'good')
        with self.assertRaisesRegex(ValueError,'overwrite'):self.generate()
        self.assertEqual(len(self.calls),4)

    def test_rest_rebuild_preserves_first_failure(self):
        self.fail='empty';self.generate()
        self.assertEqual(self.calls,['build','build','snapshot','prune','check'])
        dirs=list(self.out.glob('nx12-*'));self.assertEqual(len(dirs),2)
        record,=self.out.glob('nx12-*/summary.json')
        meta=json.loads(record.read_text('utf8'))['rest_rebuild']
        dirs.remove(record.parent)
        self.assertEqual(meta['operation'],'03_REST')
        for path in (dirs[0]/'build.json',record.parent/'empty_rest.json'):
            self.assertEqual(program.digest(path),meta['record_sha256'])

    def test_retry_receipt_checks_full_trial_then_rejects_tampering(self):
        from verify_receipt import verify
        self.fail='empty';self.generate()
        job,=self.out.glob('nx12-*/empty_rest.json')
        # Stop at validation: the synthetic transport does not produce STL.
        with patch('verify_receipt.validate',side_effect=RuntimeError('Reached checks')):
            with self.assertRaisesRegex(RuntimeError,'Reached checks'):verify(job.parent,self.target)
            with job.open('ab') as stream:stream.write(b' ')
            with self.assertRaisesRegex(ValueError,'Invalid REST recovery'):verify(job.parent,self.target)

    def test_rest_rebuild_bounded_and_fail_closed(self):
        for reason,attempts in [('twice',2),('drift',2),('dirty',1),('saved',1),('other',1)]:
            self.calls.clear();self.fail=reason
            with self.subTest(reason=reason),self.assertRaises((RuntimeError,ValueError)):self.generate()
            self.assertEqual(self.calls,['build']*attempts)
            self.assertFalse(self.target.exists())

    def test_changed_trial_aborts_before_deletion(self):
        self.fail='snapshot'
        with self.assertRaisesRegex(ValueError,'Trial changed'):self.generate()
        self.assertEqual(self.calls,['build','snapshot'])
        self.assertFalse(self.target.exists())

    def test_ordinary_two_process_path(self):
        self.indexed=False
        self.build.pop('pruning_version')
        for key in ('pruned_indexes','trial_inputs_mm3','trial_paths'):self.build['plan'].pop(key)
        for row in self.build['operations']:row.pop('ipw_source')
        self.generate();self.assertEqual(self.calls,['build','check'])
        self.assertEqual(self.target.read_bytes(),b'good')

    def test_no_publication_after_any_failure(self):
        for reason in ('save','trial','unstable','changed','screen'):
            self.calls.clear();self.fail=reason
            with self.subTest(reason=reason),self.assertRaises((ValueError,RuntimeError)):self.generate()
            self.assertFalse(self.target.exists())
            self.assertEqual(self.calls[-1],'prune' if reason in ('save','trial') else 'check')
            self.assertEqual(self.source.read_bytes(),b'synthetic source')


if __name__=='__main__':unittest.main()
