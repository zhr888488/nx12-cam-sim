# -*- coding: utf-8 -*-
"""Build and independently regenerate an editable standalone NX12 simulation PRT."""
import argparse
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
from review import digest
from job_lock import exclusive_cam
from nx_environment import nx_env
from planner import sizes
from pruning import empty_indexes, retained_build, match_paths


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def valid_source(path):
    for name in (path.name,path.resolve().name):
        require(name.casefold()!='测试.prt', 'Reserved blind test input')
        require(name.lower().endswith('.prt') and '已编程' not in name, 'Expected unprogrammed PRT, not a reference')
    return path.resolve(strict=True)


def verify_milling_profile(plan):
    require(plan['milling_profile']==1, 'Unsupported milling profile')
    steps=plan['steps']
    for i,s in enumerate(steps):
        if s['mode']=='DRILL':continue
        if s['mode']=='HELIX':
            require(s['bore_features']==plan['vertical_bores'] and 0<s['pitch']<=1 and s['feed']>0 and s['rpm']>0,'Invalid helix plan')
            continue
        require(0<s['stepover_pct']<=100 and s['feed']>0 and s['rpm']>0,'Invalid milling settings')
        if s['allowance']!=0:
            require(i==0 and s['mode']=='ROUGH' and 0<s['allowance']<=.5 and len(steps)>1
                    and steps[1]['mode']=='FINISH','Rough stock needs a finishing pass')
        if s['mode']=='FINISH':
            require(i==1 and steps[0]['allowance']>0 and s['rest'] and not s['area'] and
                    s['number']==steps[0]['number'] and s['allowance']==0,'Invalid finish plan')


def check_helix(step,op,tool):
    holes=step['bore_features'];paths=op.get('helices',[])
    require(op['kind']=='CylinderMilling' and op['tool_axes']==[[0,0,1]] and
            op['feature_sets']==len(paths)==len(holes)>0 and op['machining_area']=='FACES_CYLINDER_1',
            'Wrong hole milling features or axis')
    require(op['distance_mode'] and op['part_units'] and all(abs(step[k]-op[k])<1e-6 for k in ('pitch','feed','rpm')),
            'Wrong helical pitch or feeds')
    for h,m in zip(sorted(holes,key=lambda x:x['entry']),sorted(paths,key=lambda x:x['center'])):
        x,y,z=h['entry'];start=m['start'][2];end=m['end'][2]
        require(m['center'][:2]==[x,y] and abs(2*m['radius']+tool['diameter']-h['diameter'])<.0001
                and 0<m['radius']<tool['diameter']/2,'Helical center, radius or core')
        require(all(abs(math.hypot(q[0]-x,q[1]-y)-m['radius'])<.0001 for q in (m['start'],m['end'])),
                'Helical endpoints off circle')
        require(start>=z and abs(end-z+h['depth'])<.0001 and tool['flute']>=start-end and
                abs(start-end-m['turns']*step['pitch'])<.0001,'Helical depth, flute or turns')


def check_box_depth(step,op,tool,stock):
    k,=[i for i,v in enumerate(step['vec']) if abs(v)==1]
    pos=step['vec'][k]>0
    limit=op['cut_bounds'][k if pos else k+3]
    outer=stock[k+3 if pos else k]
    reach=(outer-limit)*step['vec'][k]
    require(abs(step['limit']-limit)<.0001 and 0<reach<=tool['flute']+.0001 and
            stock[k]-.0001<=limit<=stock[k+3]+.0001,'Wrong depth or flute: '+step['name'])


def validate_geometry(report,plan):
    require(report['unloaded']==0 and report['machine_ref']==plan['machine'],'Missing components or wrong machine')
    require(not report['unsupported'] and not report['same_linear_moves'],'Unknown or duplicate operations')
    signatures=[op['motion_sha256'] for op in report['operations']]
    require(len(signatures)==len(set(signatures)), 'Duplicate complete motion in program')
    if plan.get('milling_profile'):
        verify_milling_profile(plan)
    if plan.get('milling_profile') or plan.get('prism'):
        display=report['stock_display']
        require(display['visible'] and display['visible_facets']==0 and display['translucency']==75
                and display['color']==50 and display['face_count']==6 and display['shaded_edges'],
                'Stock obscured or style mismatch')
        if plan['stock_id'] is None:
            require(report['stock_display']['box']==dict(feature='ToolingBox',offsets=plan.get('offsets',[3,3,0,3,3,2]),
                    linked_parts=len(plan['targets'])), 'Missing or changed bounding body')
    wp=report['workpieces']['WORKPIECE']
    bounds={b['tag']:b['bounds'] for b in report['solids']}
    targets=sorted(bounds[i] for group in wp['PartGeometry'] for i in group)
    stock=[bounds[i] for group in wp['BlankGeometry'] for i in group]
    require(targets==plan['targets'] and stock==[plan['stock']] and wp['from_geometry'],'Wrong workpiece binding')
    require(wp['origin']==plan['origin'] and wp['matrix']==[1,0,0,0,1,0,0,0,1] and wp['fixture']==1,'Wrong MCS')
    require(len(report['operations'])==len(plan['steps'])>0,'Missing or extra operations')
    for op,step in zip(report['operations'],plan['steps']):
        name=step['name']; tool=report['tools'][op['tool']]
        require(op['name']==name and op['geometry_parent']=='WORKPIECE','Wrong sequence or parent: '+name)
        if plan.get('milling_profile') or plan.get('prism'):require(op['program_group']=='PROGRAM','Wrong program group: '+name)
        require(op['nx_findings']=={'Gouge':0,'Collision':0},'NX findings: '+name)
        require(tool['number']==step['number'] and abs(tool['diameter']-step['diameter'])<1e-5 and
                tool['corner']==step.get('corner') and tool['length']>tool['flute']>0,'Tool mismatch: '+name)
        if 'flute' in step and step['mode'] in ('HELIX','BOX','PRISM'):
            require(abs(step['flute']-tool['flute'])<1e-5,'Flute mismatch: '+name)
        if step['mode']=='HELIX':
            check_helix(step,op,tool)
        elif step['mode']=='DRILL':
            require(op['tool_axes']==[[round(x,5) for x in step['holes'][0]['axis']]],'Unexpected drilling axis: '+name)
            require(op['kind']=='HoleDrilling' and op['use_model_depth'],'Unexpected drilling strategy')
            require(tool['flute']>=max(h['depth'] for h in step['holes']),'Short drill')
            require(len(op['cycle_axes'])==len(op['cycle_entries']),'Cycle axis count')
            actual=sorted(zip(op['cycle_entries'],op['cycle_axes']))
            expected=sorted((h['entry'],[round(x,5) for x in h['axis']]) for h in step['holes'])
            require(actual==expected,'Wrong bore position or direction: '+name)
        else:
            require(op['tool_axes']==[[round(x,5) for x in step.get('vec',[0,0,1])]],'Unexpected mill axis: '+name)
            allowance=step['allowance'] if plan.get('milling_profile') else 0.
            require(op['kind']=='CavityMilling' and op['uses_3d_ipw']==step['rest'] and
                    abs(op['depth_per_cut']-step['step'])<1e-6 and abs(op['part_stock']-allowance)<1e-6 and
                    0<step.get('tolerance',.005)<=.005 and op['tolerances']==[step.get('tolerance',.005)]*2,'Milling parameters: '+name)
            if plan.get('milling_profile'):
                require(op['percent_flat'] and all(abs(op[k]-step[k])<1e-6 for k in ('feed','rpm','stepover_pct')),
                        'Changed feed, speed or stepover: '+name)
            if step['mode']=='PRISM':
                vec=step['vec'];stock=plan['stock']
                limits=[sum(v*stock[k+3*int((v>0)==positive)] for k,v in enumerate(vec)) for positive in (False,True)]
                low,high=op['projection']
                require(limits[0]-.001<=low<=high<=limits[1]+.001,'Path out of bounds: '+name)
                approach=step.get('entry_level',limits[1])
                require(0<approach-low<=tool['flute']+.001,'Insufficient projected reach: '+name+' '+str([low,high,approach]))
            elif step['mode']=='BOX':
                check_box_depth(step,op,tool,plan['stock'])
            elif step['mode']=='INDEX':
                require(op['min_cut_endpoint_z']>=plan['stock'][2]-tool['diameter']/2-0.01,'Indexed path below cutter envelope: '+name)
            else:
                require(op['min_cut_endpoint_z']>=plan['stock'][2]-0.0001,'Path below workpiece base: '+name)
                require(tool['flute']>=plan['stock'][5]-op['min_cut_endpoint_z']-0.0001,'Short mill: '+name)
            for key in ('PartGeometry','BlankGeometry'):
                require(op['bindings'][key]==wp[key],'Local override: '+name)
            require(sum(map(len,op['bindings']['CutAreaGeometry']))==len(step['area']),'Cut area mismatch: '+name)


def validate_pruning(build):
    plan=build['plan'];removed=plan.get('pruned_indexes',[])
    if build.get('pruning_version'):
        require(removed and 'trial_inputs_mm3' in plan,'Missing pruning evidence')
    if not removed or 'trial_inputs_mm3' not in plan:return
    inputs=plan['trial_inputs_mm3'];volumes=dict(inputs)
    require(len(inputs)==len(volumes)==len(build['operations'])+len(removed),'Ambiguous trial sequence')
    kept=[name for name,_ in inputs if name not in removed]
    require(kept==[op['name'] for op in build['operations']],'Trial order mismatch')
    for i,(name,v) in enumerate(inputs):
        if name in removed:
            require('_IDX_' in name and i+1<len(inputs) and abs(v-inputs[i+1][1])<1e-6,'Removed a cutting operation')
    for row in build['operations']:
        require(row.get('ipw_source')=='before_index_pruning' and volumes[row['name']]==row['incoming_mm3']
                and plan['trial_paths'][row['name']]==row['motion_sha256'],'Stale trial data')


def validate(build,check):
    plan=build['plan']
    validate_pruning(build)
    for report in (build,check): validate_geometry(report,plan)
    require(len(check['as_opened'])==len(plan['steps']) and check['tools']==build['tools'],'Reopen changed setup')
    for group in zip(build['operations'],check['as_opened'],check['operations']):
        for op in group:
            require(op['has_path'] and not op['needs_regen'] and op['cutting_length']>0 and
                    op.get('shapes') and 'unknown_motion' not in op,'Unusable path: '+op['name'])
        for k in ('name','kind','tool','events','length','cutting_length','motion_sha256'):
            require(len({op[k] for op in group})==1,'Reopen or regeneration changed '+group[0]['name']+' '+k)
        require(abs(group[0]['incoming_mm3']-group[2]['incoming_mm3'])<0.01,'Unstable input IPW')
    sim=check['simulation']; design=plan['design_mm3']
    require(design>0 and abs(sim['target_mm3']-design)<0.001 and sim['facets']>0,'Design geometry changed')
    volumes=[op['incoming_mm3'] for op in check['operations']]+[sim['final_mm3']]
    require(math.isclose(volumes[0],math.prod(sizes(plan['stock'])),rel_tol=1e-5),'IPW does not start from blank')
    removed=[]
    for step,start,end in zip(plan['steps'],volumes,volumes[1:]):
        require(start>end>0,'No measurable removal or IPW reset: '+step['name'])
        delta=start-end
        if step['mode']=='HELIX':
            expected=sum(math.pi*(h['diameter']/2)**2*h['depth'] for h in step['bore_features'])
            require(abs(delta-expected)<.01*expected,'Through hole volume mismatch')
        if step['mode']=='BOX' and not step['vec'][2]:
            expected=plan['pocket']['volume']
            require(abs(delta-expected)<.01*expected,'Side pocket volume mismatch')
        if step['mode']=='DRILL':
            expected=math.pi*(step['diameter']/2)**2*sum(h['depth'] for h in step['holes'])
            # Indexed milling may already have opened part of this hole. Limit
            # removal to cylinder + tip, then inspect all walls on the final IPW.
            if step.get('partial'):
                tip=math.pi*(step['diameter']/2)**3/(3*math.tan(math.radians(59)))
                expected+=sum(tip for h in step['holes'] if h.get('point'))
                require(delta<=1.02*expected,'Excess drilling removal: '+step['name'])
            else:require(abs(delta-expected)<0.02*expected,'Side bore removal mismatch: '+step['name'])
        removed.append(round(delta,5))
    return dict(volumes_mm3=volumes,removed_mm3=removed,net_mm3=sim['final_mm3']-design)


def screen(summary):
    # Conservative engineering triage, never an acceptance tolerance.
    mesh=summary['mesh']; issues=[]
    if mesh['target_boundary_or_nonmanifold_edges'] or mesh['target_seams']['unresolved_edges']:
        issues.append('Open design mesh')
    target=mesh['target_topology'];stock=mesh['ipw_topology']
    if (target['unexplained'] or stock['unexplained'] or target['paired_sheets'] or
            stock['volume_regions']!=target['volume_regions'] or target['volume_regions']!=summary['target_count']):
        issues.append('Unexpected connected material regions or overlapping facets')
    gaps=mesh['ipw_seams']
    if (gaps['unclassified_edges'] or gaps['max_gap_height_mm']>0.01 or
            mesh['ipw_boundary_or_nonmanifold_edges']!=gaps['oriented_unmatched']):
        issues.append('Unclassified IPW mesh defect or gap larger than 0.01 mm')
    for bore in summary['bores']:
        if (bore['axis_blocked'] or bore['missed_rays'] or bore['samples']!=96 or
                bore['end_mismatches'] or bore['max_end_delta_mm']>.05 or
                bore['min_radial_mm']<-.05 or bore['max_radial_mm']>.05):
            issues.append('Bore wall or depth check: '+str(bore['entry']))
    if abs(summary['net_mm3'])>0.002*summary['design_mm3']:issues.append('Net volume deviation over 0.2%')
    if max(mesh[k]['max_mm'] for k in ('ipw_to_target','target_to_ipw'))>0.20:
        issues.append('Surface sample over 0.20 mm')
    if any(mesh[k]['outside_cells'] for k in ('missing','excess')):issues.append('Difference beyond one voxel')
    return issues


def write(path,data):
    with path.open('x',encoding='utf8') as f:json.dump(data,f,ensure_ascii=False,indent=2,allow_nan=False)


@exclusive_cam()
def run(source,out,runner,plan_only=False,foreground=False):
    source=valid_source(source)
    require(runner.is_file(),'Check UGII_BASE_DIR')
    out.mkdir(parents=True,exist_ok=True)
    stem=source.stem.replace('未编程','').strip() or 'part'
    target=out/(stem+'_已编程_仿真待验_v3.prt')
    require(plan_only or not target.exists(),'Refusing to overwrite '+str(target))
    job=Path(tempfile.mkdtemp(prefix='nx12-',dir=str(out)))
    print('Review directory:',job,flush=True)
    raw=job/'raw.prt'; candidate=job/'candidate.prt'; original=digest(source)
    shutil.copyfile(source,raw)
    require(digest(raw)==original,'Input copy mismatch')
    results={}
    trial=None
    first_failure=None
    phases=['plan'] if plan_only else ['build','check']
    while phases:
        phase=phases.pop(0)
        env=nx_env(NX12_PHASE=phase,NX12_JOB_DIR=str(job))
        journal=Path(__file__).resolve().with_name('ear_journal.py')
        env.pop('NX12_LIVE_ACTIVE',None)
        if foreground and phase=='build':
            from foreground import display_build
            display_build(job,runner,journal,env)
        else:
            with (job/(phase+'.runner.log')).open('xb') as log:
                subprocess.run([str(runner),str(journal)],cwd=job,env=env,check=True,timeout=1200,
                           stdout=log,stderr=subprocess.STDOUT)
        record='trial' if phase=='build' and (job/'trial.json').is_file() else phase
        result_file=job/(record+'.json')
        require(result_file.is_file(),'NX did not finish '+phase+'; inspect runner log in '+str(job))
        report=json.loads(result_file.read_text(encoding='utf-8'))
        if 'error' in report:
            if (phase!='build' or foreground or first_failure is not None or record!='build'
                    or report.get('failure')!='empty_rest'):
                raise RuntimeError(report['error'])
            # Only after NX has exited without saving. Keep the failed directory
            # and start a clean session from a second hash-checked input copy.
            failed=report['failed_op'];prior=report['plan']
            require(any(x['name']==failed and x['mode'] in ('REST','BLEND') and x.get('rest')
                        for x in prior['steps'][1:]),'Not a recoverable REST failure')
            require(not any((job/n).exists() for n in ('candidate.prt','trial.prt','trial.json')) and
                    digest(raw)==digest(source)==original,'Cannot retry changed or saved job')
            first_failure=dict(operation=failed,record_sha256=digest(result_file))
            print('Empty REST after local retry:',failed,'; one isolated rebuild',flush=True)
            job=Path(tempfile.mkdtemp(prefix='nx12-',dir=str(out)))
            print('Review directory:',job,flush=True)
            shutil.copyfile(result_file,job/'empty_rest.json')
            require(digest(job/'empty_rest.json')==first_failure['record_sha256'],'Retry evidence changed')
            raw=job/'raw.prt';candidate=job/'candidate.prt'
            shutil.copyfile(source,raw)
            require(digest(raw)==original,'Retry copy mismatch')
            phases.insert(0,'build')
            continue
        if phase=='build' and first_failure:
            from path_recovery import same_rest_plan
            require(same_rest_plan(prior,report['plan']),
                    'Plan changed during isolated REST recovery')
        if phase=='plan':
            require(digest(raw)==digest(source)==original,'Unexpected input change')
            plan=report['plan']
            print('Plan only:',plan['machine'],'stock',plan['stock'],'targets',len(plan['targets']))
            print('Proposed steps:',', '.join(step['name'] for step in plan['steps']))
            print('No toolpaths or PRT generated.')
            return result_file
        if record=='trial':
            validate_geometry(report,report['plan'])
            require(empty_indexes(report) and not candidate.exists(),'Unexpected trial')
            trial=report; trial_hash=digest(job/'trial.prt')
            phases[:0]=['snapshot','prune']
            print('trial',len(trial['operations']),'operations; pruning in isolated NX',flush=True)
            continue
        if phase=='snapshot':
            require(report['unloaded']==0 and digest(job/'trial.prt')==trial_hash,'Invalid trial snapshot')
            match_paths(trial['operations'],report['operations'])
            snapshot=report['operations']
            continue
        if phase=='prune':
            require(snapshot==report['before'],'Trial snapshot changed')
            require(digest(job/'trial.prt')==trial_hash,'Trial file changed')
            report=retained_build(trial,report)
            write(job/'build.json',report)
            phase='build'
        results[phase]=report
        if phase=='build':
            candidate_hash=digest(candidate)
            validate_geometry(report,report['plan'])
        print(phase,len(report['operations']),'operations',flush=True)
    from stock_compare import compare,bores
    from receipt import save
    summary=validate(**results)
    if first_failure:summary['rest_rebuild']=first_failure
    if foreground:
        from foreground import check_frames
        summary['live_frames']=check_frames(job,results['build'],summary['volumes_mm3'])
    summary.update(input_sha256=original,candidate_sha256=candidate_hash,mesh=compare(job,dense=True),
                   bores=bores(job,results['build']['plan']),target_count=len(results['build']['plan']['targets']),
                   design_mm3=results['build']['plan']['design_mm3'],accepted=False,release='simulation only')
    if trial is not None:
        require(digest(job/'trial.prt')==trial_hash,'Trial changed during review')
        summary['trial_sha256']=trial_hash
    if 'pocket' in results['build']['plan']:
        from box_compare import probe_box
        summary['local_box']=probe_box(job,results['build']['plan'])
    if results['build']['plan'].get('prism'):
        from prism_compare import probe_prism
        summary['local_prism']=probe_prism(job,results['build']['plan'])
    summary['blocking']=screen(summary)
    write(job/'summary.json',summary)
    save(job)
    require(not summary['blocking'],'; '.join(summary['blocking']))
    require(digest(candidate)==candidate_hash and digest(raw)==digest(source)==original,'Unexpected file change')
    # On Windows rename within this filesystem is atomic and refuses an existing name.
    staged=job/'publish.tmp'
    with candidate.open('rb') as src,staged.open('xb') as dst:shutil.copyfileobj(src,dst)
    require(digest(staged)==candidate_hash,'Staging copy mismatch')
    staged.rename(target)
    require(digest(target)==candidate_hash,'Published copy mismatch')
    print(target)
    print('Offline candidate only; review IPW mesh, drawing tolerances, fixturing and machine kinematics.')
    return target


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('--output-dir',type=Path)
    parser.add_argument('--live',action='store_true',help='Run the build in a separate interactive NX window')
    parser.add_argument('--plan-only',action='store_true',help='Check geometry and proposed strategy without creating CAM')
    args=parser.parse_args()
    run(args.source,(args.output_dir or args.source.parent).resolve(),Path(os.environ['UGII_BASE_DIR'])/'NXBIN'/'run_journal.exe',args.plan_only,args.live)


if __name__=='__main__':main()
