"""Synthetic block: one boss, one bore, one lateral rounded opening. No NX inputs."""
import sys,math,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from box_indexed import recognize
from planner import cutting_settings
from program import verify_milling_profile,check_helix,check_box_depth


def fixture(swap=False,mirror=False):
    def pt(x,y,z):
        a,b=(60-x if mirror else x),y
        return [100+(b if swap else a),-90+(a if swap else b),42+z]
    def bb(x,y,z,X,Y,Z):
        a,b=pt(x,y,z),pt(X,Y,Z)
        return list(map(min,a,b))+list(map(max,a,b))
    fs=[]
    def face(edges,bounds,r=0,sign=-1,axis=None):
        fs.append(dict(type=16 if r else 22,edges=edges,bounds=bounds,id=12+len(fs),
                       radius=r,sense=sign,axis=axis or [0,0,1],adjacent=[22,22],
                       pt=[(a+b)/2 for a,b in zip(bounds,bounds[3:])]))
    face(5,bb(0,0,36,60,40,36));face(6,bb(0,0,0,60,40,0))
    face(4,bb(0,0,0,60,0,36));face(4,bb(0,40,0,60,40,36))
    face(12,bb(0,0,0,0,40,36));face(4,bb(60,0,0,60,40,36))
    face(1,bb(20,14,-6,32,26,-6));face(2,bb(20,14,-6,32,26,0),6,1)
    face(2,bb(41,15,0,51,25,36),5)
    face(8,bb(10,10,11,10,30,25))
    for y in (10,30):face(4,bb(0,y,14,10,y,22))
    for z in (11,25):face(4,bb(0,13,z,10,27,z))
    for y in (10,27):
        for z in (11,22):face(4,bb(0,y,z,10,y+3,z+3),3,-1,[0,-1,0] if swap else [-1,0,0])
    v=60*40*36+math.pi*(36*6-25*36)-(20*14-(4-math.pi)*9)*10
    return [dict(bounds=bb(0,0,-6,60,40,36),volume=v,hidden=False)],fs


class BoxTests(unittest.TestCase):
    def test_orientation(self):
        for swap in (False,True):
            for mirror in (False,True):
                rec,fs=fixture(swap,mirror);plan=recognize(rec,fs[::-1]);cutting_settings(plan)
                verify_milling_profile(plan);steps=plan['steps'];self.assertEqual(len(steps),5)
                self.assertEqual(steps[-1]['vec'][int(swap)],1 if mirror else -1)
                self.assertEqual(steps[-1]['diameter'],6);self.assertEqual(steps[2]['diameter'],8)
                self.assertEqual(plan['vertical_bores'][0]['diameter'],10)
                self.assertEqual(steps[1]['limit'],32)
    def test_single_axis_group_before_back(self):
        plan=recognize(*fixture());steps=plan['steps']
        self.assertEqual([s['vec'] for s in steps],[[0,0,1]]*3+[[0,0,-1],[-1,0,0]])
        self.assertEqual(steps[2]['mode'],'HELIX')
        self.assertEqual(steps[3]['limit'],42)
        self.assertEqual(plan['stock'],[96,-94,32,164,-46,82])
        self.assertEqual(len(steps[4]['area']),9)

    def test_side_sign_and_reach(self):
        for mirror in (False,True):
            p=recognize(*fixture(mirror=mirror));s=p['steps'][-1]
            low,high=(150,160) if mirror else (100,110)
            op=dict(cut_bounds=[low,-70,55,high,-70,62])
            check_box_depth(s,op,dict(flute=14),p['stock'])
            with self.assertRaises(ValueError):check_box_depth(s,op,dict(flute=13),p['stock'])
            op['cut_bounds'][0 if mirror else 3]+=.01
            with self.assertRaises(ValueError):check_box_depth(s,op,dict(flute=14),p['stock'])

    def test_no_tool_for_deep_narrow_hole(self):
        rec,fs=fixture();h=fs[8];h['radius']=2.5
        h['bounds']=[143.5,-72.5,42,148.5,-67.5,78]
        rec[0]['volume']+=math.pi*(25-2.5**2)*36
        with self.assertRaisesRegex(ValueError,'no suitable simulated'):recognize(rec,fs)

    def test_incomplete(self):
        for index in (0,1,2,6,8,9,10,15):
            rec,fs=fixture();del fs[index]
            with self.assertRaises(ValueError):recognize(rec,fs)
    def test_wrong_radius_or_volume(self):
        rec,fs=fixture();rec[0]['volume']+=5
        with self.assertRaises(ValueError):recognize(rec,fs)
        rec,fs=fixture();fs[-1]['radius']=2.9
        with self.assertRaises(ValueError):recognize(rec,fs)
        self.assertIsNone(recognize(rec,[]))
    def test_back_reach(self):
        plan=recognize(*fixture());s=plan['steps'][3];op=dict(cut_bounds=[0,0,33,0,0,42])
        check_box_depth(s,op,dict(flute=20),plan['stock'])
        with self.assertRaises(ValueError):check_box_depth(s,op,dict(flute=9),plan['stock'])
        op['cut_bounds'][5]=41.9
        with self.assertRaises(ValueError):check_box_depth(s,op,dict(flute=20),plan['stock'])
    def test_helix_and_readback(self):
        s=recognize(*fixture())['steps'][2];tool=dict(flute=44,diameter=8)
        m=dict(start=[147,-70,81],end=[147,-70,42],center=[146,-70,42],radius=1,turns=65)
        op=dict(kind='CylinderMilling',tool_axes=[[0,0,1]],feature_sets=1,helices=[m],machining_area='FACES_CYLINDER_1',
                distance_mode=True,part_units=True,pitch=.6,feed=250,rpm=8000)
        check_helix(s,op,tool)
        for bad in (dict(radius=1.1),dict(turns=66),dict(center=[145,-70,42]),dict(end=[147,-70,43])):
            with self.assertRaises(ValueError):check_helix(s,dict(op,helices=[dict(m,**bad)]),tool)
        with self.assertRaises(ValueError):check_helix(s,dict(op,part_units=False),tool)
        with self.assertRaises(ValueError):check_helix(s,op,dict(tool,flute=35))
