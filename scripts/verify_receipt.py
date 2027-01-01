"""Recompute the local checks on a completed job and its separately delivered PRT."""
import argparse
import json
from pathlib import Path
import sys

sys.dont_write_bytecode=True
from program import require,validate,validate_geometry,screen
from pruning import retained_build
from review import digest


def read(job,name):
    return json.loads((job/name).read_text(encoding='utf8'))


def verify_pruning(job,build,receipt):
    files = ('trial.prt','trial.json','snapshot.json','prune.json')
    existing = [(job/name).is_file() for name in files]
    if not (any(existing) or 'trial_sha256' in receipt or 'pruning_version' in build
            or 'trial_inputs_mm3' in build['plan']):
        # Historical reports with only a list of discarded names cannot attest to deletion.
        return 'legacy-unverified' if build['plan'].get('pruned_indexes') else 'not-needed'
    require(all(existing) and build.get('pruning_version') == 1, 'Incomplete isolated pruning evidence')
    require(digest(job/'trial.prt') == receipt.get('trial_sha256'), 'Trial PRT changed')
    trial = read(job,'trial.json')
    validate_geometry(trial,trial['plan'])
    snapshot=read(job,'snapshot.json');cleanup=read(job,'prune.json')
    require(snapshot['unloaded']==0 and snapshot['operations']==cleanup['before'],'Trial snapshot mismatch')
    require(retained_build(trial,cleanup) == build, 'Inconsistent retained build')
    return 'verified'


def verify(job,part):
    from stock_compare import compare,bores
    require(part.name.casefold()!='测试.prt' and part.resolve().name.casefold()!='测试.prt','Reserved blind test input')
    require(part.suffix.casefold()=='.prt','Expected a delivered PRT')
    job=job.resolve(strict=True)
    build=read(job,'build.json');check=read(job,'check.json');receipt=read(job,'summary.json')
    require(not receipt['blocking'] and not receipt['accepted'],'Not an offline candidate')
    require(digest(part)==receipt['candidate_sha256'],'Delivered PRT differs from saved candidate')
    for filename,key in [('candidate.prt','candidate_sha256'),('raw.prt','input_sha256')]:
        if (job/filename).is_file():
            require(digest(job/filename)==receipt[key],'Job copy changed: '+filename)
    pruning=verify_pruning(job,build,receipt)
    if 'rest_rebuild' in receipt or (job/'empty_rest.json').exists():
        from path_recovery import same_rest_plan
        retry=receipt['rest_rebuild'];old=read(job,'empty_rest.json')
        full=read(job,'trial.json') if pruning=='verified' else build
        require(old['failure']=='empty_rest' and old['failed_op']==retry['operation'] and
                digest(job/'empty_rest.json')==retry['record_sha256'] and
                same_rest_plan(old['plan'],full['plan']),
                'Invalid REST recovery evidence')
    result=validate(build,check)
    if 'live_frames' in receipt or (job/'display'/'ipw.tsv').exists():
        from foreground import check_frames
        require(check_frames(job,build,result['volumes_mm3'])==receipt.get('live_frames'),'Live frame evidence changed')
    for key in ('volumes_mm3','removed_mm3','net_mm3'):
        require(result[key]==receipt[key],'Inconsistent journal: '+key)
    plan=build['plan']
    # First archived box pilots (back before bores) used rounded bounds centers.
    pilot='pocket' in plan and [s['mode'] for s in plan['steps']]==['BOX','BOX','BOX','HELIX','BOX']
    result.update(mesh=compare(job,dense=receipt['mesh'].get('dense',False)),
                  bores=bores(job,plan,legacy_bounds=pilot),design_mm3=plan['design_mm3'],target_count=len(plan['targets']))
    require(result['design_mm3']==receipt['design_mm3'],'Design volume mismatch')
    for key in ('excess','missing','ipw_seams','target_seams','ipw_to_target','target_to_ipw'):
        require(result['mesh'][key]==receipt['mesh'][key],'Mesh evidence changed: '+key)
    if all('end_hits' in h for h in receipt['bores']):
        require(result['bores']==receipt['bores'],'Bore evidence changed')
    if 'pocket' in plan:
        from box_compare import probe_box
        local=probe_box(job,plan)
        if not pilot or any('tolerance' in s for s in plan['steps']) or 'local_box' in receipt:
            require(local==receipt.get('local_box'),'Local surface evidence changed')
    if plan.get('prism'):
        from prism_compare import probe_prism
        require(probe_prism(job,plan)==receipt.get('local_prism'),'Local prism evidence changed')
    issues=screen(result)
    require(not issues,'; '.join(issues))
    return dict(pruning=pruning,operations=len(check['operations']),bores=len(result['bores']),
                net_mm3=round(result['net_mm3'],6),accepted=False,
                status='Recorded paths, PRT hash and mesh checks agree. No live NX regeneration.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job',type=Path)
    parser.add_argument('part',type=Path)
    args=parser.parse_args()
    print(json.dumps(verify(args.job,args.part),indent=2))
