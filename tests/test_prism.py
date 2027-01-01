"""Construct virtual planar and cylindrical features, not workstation models."""
import math
from pathlib import Path
import sys
from unittest import TestCase
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from prism import recognize


def fixture(angle, x, y, z):
    faces=[]
    def point(n, d, h, u=0):
        return [x+n[0]*d-n[1]*u,y+n[1]*d+n[0]*u,z+h]
    def plane(n,d,lo,hi,edges,u=0):
        faces.append(dict(axis=n,pt=point(n,d,lo,u),type=22,id=len(faces),edges=edges,
                          bounds=[x-48,y-48,z+lo,x+48,y+48,z+hi]))
    axes=[[math.cos(angle+i*math.pi/3),math.sin(angle+i*math.pi/3),0.] for i in range(6)]
    vertical=[0,0,1]
    for h,k in [(0,6),(12,12),(60,6),(76,12)]:plane(vertical,0,h,h,k)
    for n in axes:
        for d,l,h in [(40,12,76),(15,0,12),(16,60,76)]:plane(n,d,l,h,6)
    n=axes[0];t=[-n[1],n[0],0]
    plane(n,32,30,53,4)
    for u in (-9,9):plane(t,u,30,53,4,-36)
    for h in (30,53):plane(vertical,0,h,h,4)
    for i,n in enumerate(axes[1:5]):
        sign=1 if i<2 else -1
        plane(n,40+7*sign,32,54,1)
        faces.append(dict(id=len(faces),type=16,axis=n,pt=point(n,40,43),edges=2,adjacent=[22,22],
                          radius=11,sense=sign,rings=[dict(center=point(n,d,43)) for d in (40,40+7*sign)]))
    volume=2*math.sqrt(3)*(40**2*64+15**2*12-16**2*16)-18*23*8
    return [dict(hidden=False,bounds=[x-48,y-48,z,x+48,y+48,z+76],volume=volume)],faces


class PrismTests(TestCase):
    def test_rotated_shifted(self):
        for angle in (.1,1.21,-2.4):
            records,faces=fixture(angle,83,-142,25)
            plan=recognize(records,list(reversed(faces)))
            self.assertEqual(plan['side_slot']['depth'],8)
            self.assertEqual(plan['hexagon']['center'],[83,-142,69])
            self.assertEqual(len(plan['milled_bores']),2)
            self.assertEqual(plan['offsets'],[3]*6)
            self.assertAlmostEqual(plan['steps'][-1]['vec'][0],math.cos(angle))

    def test_volume_reject(self):
        records,faces=fixture(.2,5,9,0);records[0]['volume']+=10
        with self.assertRaisesRegex(ValueError,'volume'):recognize(records,faces)

    def test_non_radial_axis(self):
        records,faces=fixture(.2,5,9,0);faces[-1]['axis']=[1.,0.,0.]
        with self.assertRaisesRegex(ValueError,'nonradial'):recognize(records,faces)

    def test_rays_reject_excess_stock(self):
        from unittest.mock import patch
        from prism_compare import probe_prism
        class Locator:
            def __init__(self,error):self.error=error
            def SetDataSet(self,data):pass
            def BuildLocator(self):pass
            def IntersectWithLine(self,start,end,tol,t,x,*args):
                x[:]=((start+end)*.5+self.error*(end-start)*.5).tolist()
                return 1
        plan=recognize(*fixture(.23,0,0,0))
        with patch('prism_compare.read_mesh',return_value=[None]),patch('prism_compare.vtkCellLocator',
                side_effect=[Locator(0),Locator(.075)]):
            with self.assertRaisesRegex(ValueError,'Prism local mismatch'):probe_prism(Path('.'),plan)
