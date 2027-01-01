"""Synthetic isolated cleanup tests: no Siemens installation or local models required."""
import json
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from pruning import empty_indexes, retained_build
from verify_receipt import verify_pruning
from review import digest


class Isolation(unittest.TestCase):
    def setUp(self):
        modes = ['ROUGH','INDEX','INDEX','DRILL','INDEX']
        steps = [dict(name='%02d_%s_D4' % (i, mode), mode=mode) for i,mode in enumerate(modes)]
        rows = [dict(name=step['name'], incoming_mm3=v, kind=step['mode'], tool='T1', events=22,
                     length=26, cutting_length=22, has_path=True, needs_regen=False, shapes={'1':5},
                     motion_sha256=step['name']+'-hash') for step,v in zip(steps,[100,60,60,60,40])]
        self.trial = dict(plan=dict(steps=steps), operations=rows)
        self.prune = dict(unloaded=0, removed=[r['name'] for r in rows[1:3]],
                          before=deepcopy(rows), after=deepcopy(rows[:1]+rows[3:]))

    def test_multiple_empty_indexes_and_unproven_last(self):
        original=deepcopy(self.trial)
        self.assertEqual(empty_indexes(self.trial),[1,2])
        result=retained_build(self.trial,self.prune)
        self.assertEqual(self.trial,original)
        self.assertEqual([s['mode'] for s in result['plan']['steps']],['ROUGH','DRILL','INDEX'])
        self.assertEqual([r['incoming_mm3'] for r in result['operations']],[100,60,40])

    def test_material_loss_or_wrong_mode_never_pruned(self):
        for v in [61,59,0,float('nan'),float('inf')]:
            trial=deepcopy(self.trial);trial['operations'][1]['incoming_mm3']=v
            with self.assertRaises(ValueError):retained_build(trial,self.prune)
        self.trial['plan']['steps'][1]['mode']='DRILL'
        with self.assertRaises(ValueError):retained_build(self.trial,self.prune)

    def test_reject_unstable_program(self):
        for stage in ('before','after'):
            for field,value in [('tool','T2'),('name','B'),('motion_sha256','wrong'),('events',5),
                                ('needs_regen',True),('shapes',{}),('has_path',False)]:
                p=deepcopy(self.prune);p[stage][-1][field]=value
                with self.assertRaises(ValueError):retained_build(self.trial,p)
            p=deepcopy(self.prune);p[stage].reverse()
            with self.assertRaises(ValueError):retained_build(self.trial,p)
        for change in [dict(unloaded=1),dict(removed=[]),dict(removed=self.prune['removed'][::-1])]:
            with self.assertRaises(ValueError):retained_build(self.trial,dict(self.prune,**change))

    def test_receipt_requires_all_evidence(self):
        build=retained_build(self.trial,self.prune)
        with tempfile.TemporaryDirectory() as folder:
            job=Path(folder);part=job/'trial.prt';part.write_bytes(b'synthetic')
            receipt={'trial_sha256':digest(part)}
            (job/'trial.json').write_text(json.dumps(self.trial),encoding='utf8')
            with self.assertRaises(ValueError):verify_pruning(job,build,receipt)
            (job/'prune.json').write_text(json.dumps(self.prune),encoding='utf8')
            with self.assertRaises(ValueError):verify_pruning(job,build,receipt)
            (job/'snapshot.json').write_text(json.dumps(dict(unloaded=0,operations=self.prune['before'])),encoding='utf8')
            with patch('verify_receipt.validate_geometry'):
                self.assertEqual(verify_pruning(job,build,receipt),'verified')
                with self.assertRaises(ValueError):verify_pruning(job,dict(build,operations=[]),receipt)
                part.write_bytes(b'altered')
                with self.assertRaises(ValueError):verify_pruning(job,build,receipt)


if __name__=='__main__':unittest.main()
