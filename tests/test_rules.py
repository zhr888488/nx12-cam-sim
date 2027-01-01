"""Synthetic geometry and tamper tests. No NX or private fixture files needed."""
import sys
import unittest
from pathlib import Path
from copy import deepcopy

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from planner import layout, strategy, merge_vertical_halves, cutting_settings
from program import screen, valid_source, validate, validate_pruning, validate_geometry, verify_milling_profile


def body(x=10,y=20,w=30,hidden=False):
    return dict(bounds=[x,y,7,x+w,y+20,17],volume=w*170,types=[16,22],
                signature=[w,20,10],block=hidden,hidden=hidden)


def bore(left=True):
    x=10 if left else 35
    return dict(type=16,sense=-1,axis=[1.,0.,0.],bounds=[x,26,10,x+5,30,14],
                edges=2,radius=2.,body=body()['bounds'],adjacent=[22,22],id=int(left))


class Plan(unittest.TestCase):
    def test_box_and_translation(self):
        for dx in (0,-100,2.5):
            result=strategy(layout([body(x=10+dx)]),[])
            self.assertEqual(result['stock'],[7+dx,17,7,43+dx,43,19])
            self.assertEqual(result['origin'],[25+dx,30,19])
            self.assertIn('3ax',result['machine'])

    def test_station_variants_independent_of_input_order(self):
        blank=body(hidden=True);blank['bounds']=[0,10,7,60,125,22]
        data=[body(),body(8,w=34),body(y=60),body(y=100),blank]
        a=layout(data);b=layout(data[::-1])
        self.assertEqual(a['targets'],b['targets'])
        self.assertEqual(a['excluded'],[body()['bounds']])
        self.assertEqual(len(a['targets']),3)
        with self.assertRaises(ValueError):layout(data[:2]+[blank])

    def test_ambiguous(self):
        for bodies in ([],[body(),body()],[body(hidden=True)],[body(),body(x=100,hidden=True)]):
            with self.assertRaises(ValueError):layout(bodies)

    def test_sides_reverse_only_left(self):
        plan=strategy(layout([body()]),[bore(False),bore()])
        self.assertIn('5ax',plan['machine'])
        l,r=plan['steps'][-2:]
        self.assertEqual(l['number'],r['number'])
        self.assertEqual(l['holes'][0]['entry'],[10,28,12])
        self.assertEqual(r['holes'][0]['entry'],[40,28,12])
        self.assertTrue(l['holes'][0]['flip']);self.assertFalse(r['holes'][0]['flip'])

    def test_compound_and_ambiguous_bores(self):
        for change in (dict(axis=[.6,.8,0]),dict(adjacent=[17,22]),dict(bounds=[10,26,10,40,30,14])):
            with self.assertRaises(ValueError):strategy(layout([body()]),[dict(bore(),**change)])

    def test_vertical_flat_bottom(self):
        f=dict(bore(),axis=[0,0,-1],bounds=[10,26,10,14,30,17]);plan=strategy(layout([body()]),[f])
        self.assertEqual(len(plan['vertical_bores']),1)
        self.assertLess(plan['steps'][-1]['diameter'],4)
        self.assertTrue(plan['steps'][-1]['rest'])

    def test_split_vertical_bore(self):
        a=dict(bore(),id=11,index=0,edges=4,seams=[1,2],axis=[0,0,1],pt=[20,30,7],bounds=[18,28,7,22,30,15])
        b=dict(a,id=12,bounds=[18,30,7,22,32,15])
        merged=merge_vertical_halves([a,b]);self.assertEqual(len(merged),1)
        self.assertEqual(merged[0]['bounds'],[18,28,7,22,32,15])
        self.assertEqual(len(merge_vertical_halves([a,dict(b,seams=[3,4])])),2)
        self.assertEqual(len(merge_vertical_halves([a,dict(b,index=1)])),2)

    def test_staged_finish_uses_same_tool_and_rest_stock(self):
        a=body();a['bounds']=[0,0,0,150,130,30]
        h=dict(bore(),axis=[0,0,1],bounds=[2,2,5,17,17,30],radius=7.5,body=a['bounds'])
        p=strategy(layout([a]),[h]);cutting_settings(p);verify_milling_profile(p)
        rough,finish,rest=p['steps']
        self.assertEqual([s['mode'] for s in p['steps']],['ROUGH','FINISH','REST'])
        self.assertEqual([s['allowance'] for s in p['steps']],[.4,0,0])
        self.assertEqual([s['rest'] for s in p['steps']],[False,True,True])
        self.assertEqual(rough['number'],finish['number']);self.assertLess(rest['diameter'],rough['diameter'])
        self.assertGreater(rough['stepover_pct'],finish['stepover_pct'])
        for index,wrong in [(0,dict(allowance=0)),(0,dict(allowance=.6)),(0,dict(rpm=0)),
                            (1,dict(rest=False)),(1,dict(allowance=.2)),(1,dict(area=[3])),(1,dict(number=2))]:
            trial=deepcopy(p);trial['steps'][index].update(wrong)
            with self.assertRaises(ValueError):verify_milling_profile(trial)
        del p['steps'][1]
        with self.assertRaises(ValueError):verify_milling_profile(p)

    def test_no_staged_finish_for_other_setups(self):
        a=body();a['bounds']=[10,20,7,160,150,37]
        b=dict(a,bounds=[170,20,7,320,150,37]);stock=dict(a,hidden=True,block=True,bounds=[0,0,7,180,180,45])
        for data,faces in [([a],[bore()]),([a,b],[]),([a,stock],[]),([a],[dict(bore(),type=17,axis=[0,0,1])])]:
            p=strategy(layout(data),faces);cutting_settings(p);verify_milling_profile(p)
            self.assertNotIn('FINISH',[s['mode'] for s in p['steps']])
            self.assertEqual(p['steps'][0]['allowance'],0)

    def test_reserved_names(self):
        for n in ('已编程.PRT','测试.PRT','part.stl'):
            with self.assertRaises(ValueError):valid_source(Path('not-a-real-input')/n)


class Gates(unittest.TestCase):
    def setUp(self):
        plan=strategy(layout([body()]),[])
        wp=dict(PartGeometry=[[7]],BlankGeometry=[[8]],origin=plan['origin'],matrix=[1,0,0,0,1,0,0,0,1],fixture=1,from_geometry=True)
        row=dict(name=plan['steps'][0]['name'],kind='CavityMilling',tool='mill',tool_axes=[[0,0,1]],
                 geometry_parent='WORKPIECE',nx_findings=dict(Gouge=0,Collision=0),min_cut_endpoint_z=7,
                 uses_3d_ipw=False,depth_per_cut=1,part_stock=0,tolerances=[.005,.005],
                 bindings=dict(wp,CutAreaGeometry=[]),has_path=True,needs_regen=False,events=99,length=55,
                 cutting_length=48,shapes={'1':55},motion_sha256='abc',incoming_mm3=36*26*12)
        self.b=dict(plan=plan,operations=[row],workpieces={'WORKPIECE':wp},machine_ref=plan['machine'],
                    solids=[dict(tag=7,bounds=plan['targets'][0]),dict(tag=8,bounds=plan['stock'])],
                    tools=dict(mill=dict(number=1,diameter=6,length=50,flute=20,corner=0)),
                    unsupported=[],same_linear_moves=[],unloaded=0)
        self.c=deepcopy(self.b);self.c.update(as_opened=[deepcopy(row)],simulation=dict(final_mm3=5100,target_mm3=5100,facets=12))

    def test_same_motion_with_different_feeds_and_no_linear_digest(self):
        row=self.b['operations'][0];row.update(feed=1000,rpm=8000,shapes={'2':50})
        self.b['operations'].append(dict(row,name='OTHER',feed=800,rpm=9000))
        self.b['plan']['steps'].append(dict(self.b['plan']['steps'][0],name='OTHER'))
        with self.assertRaisesRegex(ValueError,'Duplicate complete motion'):
            validate_geometry(self.b,self.b['plan'])

    def test_prism_axis_reach_and_stock(self):
        p=self.b['plan'];p.update(prism=True,offsets=[3.]*6)
        p['steps'][0].update(mode='PRISM',vec=[-1,0,0],flute=20)
        self.b['operations'][0].update(program_group='PROGRAM',tool_axes=[[-1,0,0]],projection=[-24,-9])
        self.b['stock_display']=dict(visible=True,visible_facets=0,face_count=6,translucency=75,color=50,
            shaded_edges=True,box=dict(feature='ToolingBox',offsets=[3]*6,linked_parts=1))
        validate_geometry(self.b,p)
        for mutation in (dict(tool_axes=[[1,0,0]]),dict(projection=[-32,-9]),dict(projection=[-24,1])):
            record=deepcopy(self.b);record['operations'][0].update(mutation)
            with self.assertRaises(ValueError):validate_geometry(record,p)
        self.b['stock_display']['box']['offsets'][2]=0
        with self.assertRaisesRegex(ValueError,'bounding body'):validate_geometry(self.b,p)

    def test_milling_and_box_readback(self):
        p=self.b['plan'];cutting_settings(p)
        self.b['stock_display']=dict(visible=True,visible_facets=0,face_count=6,translucency=75,color=50,
            shaded_edges=True,box=dict(feature='ToolingBox',offsets=[3,3,0,3,3,2],linked_parts=1))
        self.b['operations'][0].update(feed=1000,rpm=8000,percent_flat=True,stepover_pct=50,program_group='PROGRAM')
        validate_geometry(self.b,p)
        for mutation in (dict(feed=800),dict(rpm=0),dict(percent_flat=False),dict(stepover_pct=60),
                         dict(program_group='OTHER'),dict(part_stock=.1)):
            r=deepcopy(self.b);r['operations'][0].update(mutation)
            with self.assertRaises(ValueError):validate_geometry(r,p)
        for mutation in (dict(box=None),dict(visible_facets=1),dict(translucency=0)):
            r=deepcopy(self.b);r['stock_display'].update(mutation)
            with self.assertRaises(ValueError):validate_geometry(r,p)

    def test_regeneration_mismatch(self):
        self.assertEqual(validate(self.b,self.c)['net_mm3'],0)
        for mutation in (dict(motion_sha256='changed'),dict(needs_regen=True),dict(tool_axes=[[0,1,0]]),
                         dict(nx_findings=dict(Gouge=1,Collision=0)),dict(incoming_mm3=5100)):
            c=deepcopy(self.c);c['operations'][0].update(mutation)
            with self.assertRaises(ValueError):validate(self.b,c)

    def test_pruned_trial_never_hides_changed_path_or_removal(self):
        first=self.b['operations'][0];name=first['name']
        first['ipw_source']='before_index_pruning'
        self.b['operations'].append(dict(first,name='03_DRILL',incoming_mm3=5100))
        plan=self.b['plan']
        plan.update(pruned_indexes=['02_IDX_300_D4'],trial_inputs_mm3=[
            [name,first['incoming_mm3']],['02_IDX_300_D4',5100],['03_DRILL',5100]],
            trial_paths={name:'abc','03_DRILL':'abc','02_IDX_300_D4':'unused'})
        validate_pruning(self.b)
        plan['trial_inputs_mm3'][1][1]=5200
        with self.assertRaises(ValueError):validate_pruning(self.b)
        plan['trial_inputs_mm3'][1][1]=5100
        plan['trial_paths'][name]='different'
        with self.assertRaises(ValueError):validate_pruning(self.b)

    def test_mesh_not_just_net_volume(self):
        seams=dict(unresolved_edges=0,unclassified_edges=0,max_gap_height_mm=0,oriented_unmatched=0)
        mesh=dict(target_boundary_or_nonmanifold_edges=0,ipw_boundary_or_nonmanifold_edges=0,
                  ipw_seams=seams,target_seams=seams,ipw_to_target=dict(max_mm=0),target_to_ipw=dict(max_mm=0),
                  missing=dict(outside_cells=0),excess=dict(outside_cells=0))
        mesh['ipw_topology']=dict(unexplained=False,paired_sheets=0,volume_regions=1)
        mesh['target_topology']=mesh['ipw_topology'].copy()
        r=dict(bores=[],mesh=mesh,net_mm3=0,design_mm3=1000,target_count=1)
        mesh['ipw_topology']['volume_regions']=2;self.assertTrue(screen(r))
        mesh['ipw_topology']['volume_regions']=1
        self.assertFalse(screen(r))
        mesh['missing']['outside_cells']=1;self.assertTrue(screen(r))
        mesh['missing']['outside_cells']=0;seams['unclassified_edges']=1;self.assertTrue(screen(r))
        seams['unclassified_edges']=0;r['bores']=[dict(axis_blocked=True,entry=[0,0,0])];self.assertTrue(screen(r))


if __name__=='__main__':unittest.main()
