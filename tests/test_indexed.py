"""Check oblique horizontal axes, split cylinders and rejection of unsupported drill tips."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from indexed import station_plan


def feature():
    return dict(type=16,axis=[-.6,-.8,0.],radius=2.5,sense=-1,edges=4,id=12,
                pt=[9.,12.,5.],rings=[dict(center=[12.,16.,5.],type=22,edges=3,angle=0),
                                       dict(center=[6.,8.,5.],type=17,edges=1,angle=59)])


def plan():return dict(targets=[[-20,-20,0,20,20,10]])


class Indexed(unittest.TestCase):
    def test_split_cylinder(self):
        p=station_plan(plan(),[feature(),dict(feature(),id=13)])
        self.assertTrue(p['indexed'])
        step=p['steps'][-1]
        self.assertEqual(step['mode'],'DRILL')
        self.assertEqual(len(step['holes']),1)
        h=step['holes'][0]
        self.assertEqual(h['axis'],[.6,.8,0]);self.assertEqual(h['entry'],[12,16,5])
        self.assertEqual(h['depth'],10);self.assertFalse(h['flip'])

    def test_tip_and_oblique_z(self):
        f=feature();f['rings'][1]['angle']=60
        with self.assertRaises(ValueError):station_plan(plan(),[f])
        with self.assertRaises(ValueError):station_plan(plan(),[dict(feature(),axis=[.8,0,.6])])

    def test_flat_bottom_milled_not_drilled(self):
        f=feature();f['rings'][1].update(type=22,angle=0)
        p=station_plan(plan(),[f]);self.assertEqual(len(p['milled_bores']),1)
        self.assertNotIn('DRILL',[k['mode'] for k in p['steps']])

    def test_axis_from_adjacent_plane(self):
        f=dict(type=22,axis=[1,0,0],radius=0)
        p=station_plan(plan(),[feature(),f])
        self.assertTrue(any(step.get('vec')==[1.,0.,0.] for step in p['steps']))


if __name__=='__main__':unittest.main()
