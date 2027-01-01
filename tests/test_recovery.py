"""No NX installation or customer part required."""
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from path_recovery import generate, EmptyRest


class Recovery(TestCase):
    def setUp(self):
        self.setup=Mock();self.op=Mock(Name='rest');self.prev=Mock()
        self.prev.GetToolpathLength.return_value=100.
        self.op.GetInputIpw.return_value=SimpleNamespace(Volume=18.)

    def run_step(self,mode,lengths):
        self.op.GetToolpathLength.side_effect=lengths
        return generate(self.setup,self.op,self.prev,mode,Mock())

    def test_normal(self):
        self.assertFalse(self.run_step('REST',[1.]))
        self.op.GetInputIpw.assert_not_called()

    def test_retry_only_current(self):
        self.assertTrue(self.run_step('REST',[0.,10.]))
        self.assertEqual(self.setup.GenerateToolPath.call_count,2)
        self.op.GetInputIpw.assert_called_once_with()
        for call in self.setup.GenerateToolPath.call_args_list:self.assertEqual(call.args,([self.op],))

    def test_still_empty(self):
        with self.assertRaises(EmptyRest):self.run_step('BLEND',[0.,0.])
        self.assertEqual(self.setup.GenerateToolPath.call_count,2)

    def test_other_failures_do_not_retry(self):
        for mode,value in [('ROUGH',0.),('DRILL',0.),('BALL',0.),('REST',-1.),('REST',float('nan'))]:
            with self.assertRaisesRegex(ValueError,'No path:'):self.run_step(mode,[value])
        self.op.GetInputIpw.assert_not_called()

    def test_no_previous_or_invalid_ipw(self):
        self.prev.AskPathExists.return_value=False
        with self.assertRaisesRegex(ValueError,'No path:'):self.run_step('REST',[0])
        self.prev.AskPathExists.return_value=True
        self.op.GetInputIpw.return_value.Volume=0.
        with self.assertRaisesRegex(ValueError,'Invalid REST'):self.run_step('REST',[0])

class PlanIdentity(TestCase):
    def plan(self, index):
        from path_recovery import bind_rest_geometry
        faces=[dict(id=index,body=[0,0,0,1,1,1],type=16,bounds=[0,0,0,1,1,1],
                    sense=1,edges=4,radius=1.,axis=[1,0,0])]
        plan=dict(targets=[[0,0,0,1,1,1]],stock=[0,0,0,2,2,2],origin=[1,1,2],
                  machine='sim',design_mm3=1.,steps=[dict(mode='BALL',area=[index]),
                  dict(mode='REST',diameter=2),dict(mode='DRILL',holes=[
                  dict(id=index+1,entry=[0,0,0],axis=[1,0,0],depth=1)])])
        bind_rest_geometry(plan,faces)
        return plan

    def test_ids_are_session_local(self):
        from path_recovery import same_rest_plan
        self.assertTrue(same_rest_plan(self.plan(3),self.plan(19)))

    def test_changed_geometry_or_parameters_rejected(self):
        from path_recovery import same_rest_plan
        for key,value in [('entry',[0,0,1]),('axis',[-1,0,0]),('depth',.5)]:
            b=self.plan(22);b['steps'][2]['holes'][0][key]=value
            self.assertFalse(same_rest_plan(self.plan(3),b))
        b=self.plan(22);b['steps'][1]['diameter']=3
        self.assertFalse(same_rest_plan(self.plan(3),b))
        b=self.plan(22);b['steps'][0]['area_geometry'][0][2][0]=.5
        self.assertFalse(same_rest_plan(self.plan(3),b))
        del b['steps'][0]['area_geometry']
        with self.assertRaisesRegex(ValueError,'Unresolved'):same_rest_plan(self.plan(3),b)
