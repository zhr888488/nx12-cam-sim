# -*- coding: utf-8 -*-
"""Run only inside isolated NX12. Build from scratch or audit without saving."""
import os, sys, json, traceback, math
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import NXOpen, NXOpen.CAM as cam, NXOpen.UF, NXOpen.Features, NXOpen.GeometricUtilities
from path_recovery import generate, EmptyRest, bind_rest_geometry
from stock_display import show_stock, check_stock
from inspect_cam import V, box, replace, findings, inspect, path_info
from pruning import empty_indexes, match_paths, retained_build
from planner import layout, strategy, sizes, merge_vertical_halves, cutting_settings

base = os.environ['NX12_JOB_DIR']
phase = os.environ['NX12_PHASE']
live=phase=='build' and os.environ.get('NX12_LIVE_ACTIVE')==base
log = open(os.path.join(base,phase+'.log'),'a' if live else 'x',encoding='utf-8')


def note(*args):
    print(*args,file=log,flush=True)


def volume(part,bodies):
    units=[part.UnitCollection.GetBase(k) for k in ('Area','Volume','Mass','Length','Force')]
    obj=part.MeasureManager.NewMassProperties(units,0.999999,bodies)
    try: return obj.Volume
    finally: obj.Dispose()


def geometry(p,uf,preview=False):
    bodies=[b for b in p.Bodies if b.IsSolidBody]
    records=[]; faces=[]; objects=[]
    for i,body in enumerate(bodies):
        bounds=box(body,uf)
        types=[]; sig=[]; planes=[]
        for face in body.GetFaces():
            t,pt,ax,bb,r,_,sense=uf.AskFaceData(face.Tag)[:7]
            types.append(t)
            if t==22:planes.append(tuple(round(abs(x),6) for x in ax))
            edges=list(face.GetEdges()); adj=[]
            if t==16 and len(edges)==2:
                adj=sorted(uf.AskFaceData(f.Tag)[0] for e in edges for f in e.GetFaces() if f.Tag!=face.Tag)
            seams=[]
            if t==16 and sense<0 and abs(ax[2])>.9999999 and len(edges)==4:
                seams=sorted(int(e.Tag) for e in edges if any(f.Tag!=face.Tag and
                             uf.AskFaceData(f.Tag)[0]==16 for f in e.GetFaces()))
            rings=[]
            if t==16 and sense<0 and abs(ax[2])<1e-7:
                for e in edges:
                    for neighbor in e.GetFaces():
                        if neighbor.Tag==face.Tag:continue
                        nt,q,norm,_,_,angle,_=uf.AskFaceData(neighbor.Tag)[:7]
                        if nt not in (17,22) or abs(sum(x*y for x,y in zip(norm,ax)))<.999999:continue
                        if min(abs(e.GetLength()-math.pi*r*mult) for mult in (1,2))>.0001:continue
                        if nt==22:
                            h=sum((q[k]-pt[k])*ax[k] for k in range(3))
                        else:
                            # A circular boundary gives the true cylinder/cone intersection.
                            v=e.GetVertices()[0]
                            h=sum((z-pt[k])*ax[k] for k,z in enumerate((v.X,v.Y,v.Z)))
                        rings.append(dict(type=nt,angle=math.degrees(angle),edges=len(neighbor.GetEdges()),
                                          center=[pt[k]+h*ax[k] for k in range(3)]))
            sig.append((t,round(r,5),tuple(round(bb[k]-bounds[k%3],4) for k in range(6))))
            faces.append(dict(id=len(objects),index=i,body=bounds,type=t,sense=sense,axis=list(ax),
                              radius=r,rings=rings,seams=seams,pt=list(pt),bounds=[round(x,5) for x in bb],edges=len(edges),adjacent=adj))
            objects.append(face)
        v=volume(p,[body]); x,y,z=sizes(bounds)
        block=(len(types)==6 and sorted(planes)==[(0,0,1)]*2+[(0,1,0)]*2+[(1,0,0)]*2
               and abs(v-x*y*z)<max(0.001,v*1e-6))
        records.append(dict(bounds=bounds,types=sorted(types),volume=v,signature=sorted(sig),
                            hidden=body.IsBlanked,block=block))
    from box_indexed import recognize
    from prism import recognize as prism_plan
    plan=recognize(records,faces) or prism_plan(records,faces)
    if plan is None:
        plan=layout(records)
        chosen=merge_vertical_halves([f for f in faces if f['index'] in plan['target_ids']])
        if any(f['type']==16 and max(map(abs,f['axis']))<.9999999 for f in chosen):
            from indexed import station_plan
            station_plan(plan,chosen)
        else:strategy(plan,chosen)
    bind_rest_geometry(plan,faces)
    cutting_settings(plan)
    note('plan',plan)
    if preview:return plan
    parts=[bodies[i] for i in plan['target_ids']]
    if plan['stock_id'] is None:
        from bounded import bound
        blank=bound(p,parts,plan.get('offsets',[3.,3.,0.,3.,3.,2.]))
        actual=box(blank,uf)
        if any(abs(x-y)>0.0001 for x,y in zip(actual,plan['stock'])):
            raise ValueError('Unexpected native bounding body: '+str(actual))
    else: blank=bodies[plan['stock_id']]
    for body in bodies:
        if body not in parts: body.Blank()
    blank.Blank()
    return plan,parts,blank,objects


def configure(p,setup,u,plan,parts,blank):
    ref=plan['machine']
    u.Mct.ReplaceMachine(ref,0,NXOpen.UF.LibNcmctSetupReplaceMode.NCMCT_SETUP_REPLACE_NONE)
    root=p.ComponentAssembly.RootComponent
    children=list(root.GetChildren()) if root else []
    if len(children)!=1 or children[0].DisplayName!=ref.split('_fanuc')[0]:
        raise ValueError('Unexpected simulation machine component')
    # An otherwise standalone PRT must not depend on local kinematic assemblies.
    p.ComponentAssembly.RemoveComponent(children[0])
    if p.ComponentAssembly.RootComponent or setup.GetMachineLibref()!=ref:
        raise ValueError('Machine assignment failed')
    g=setup.CAMGroupCollection
    groups={n.Name:n for n in g}; wp=groups['WORKPIECE']
    mb=g.CreateMillOrientGeomBuilder(wp.GetParent())
    try:
        opt=NXOpen.SmartObject.UpdateOption.WithinModeling
        x=p.Xforms.CreateXform(NXOpen.Point3d(*plan['origin']),NXOpen.Vector3d(1.,0.,0.),NXOpen.Vector3d(0.,1.,0.),opt,1.)
        mb.Mcs=p.CoordinateSystems.CreateCoordinateSystem(x,opt)
        mb.FixtureOffsetBuilder.Value=1
        mb.Commit()
    finally: mb.Destroy()
    wb=g.CreateMillGeomBuilder(wp)
    try:
        replace(wb.PartGeometry,parts); replace(wb.BlankGeometry,[blank]); wb.Commit()
    finally: wb.Destroy()
    return groups


def tool(setup,s,height):
    g=setup.CAMGroupCollection; drill=s['mode']=='DRILL'
    template,kind=('hole_making','STD_DRILL') if drill else ('mill_planar','MILL')
    d=s['diameter']; n=s['number']
    name='T%02d_D%s%s'%(n,('%g'%d).replace('.','P'),'_DRILL' if drill else '_BALL' if s['corner']==d/2 else '_R04' if s['corner'] else '')
    obj=g.CreateTool(setup.GetRoot(V.MachineTool),template,kind,cam.NCGroupCollection.UseDefaultName.FalseValue,name)
    b=g.CreateDrillStdToolBuilder(obj) if drill else g.CreateMillToolBuilder(obj)
    try:
        b.TlNumberBuilder.Value=n
        b.TlDiameterBuilder.Value=float(d)
        flute=max(6*d,12.) if drill else max(height,2*d,12.)
        b.TlHeightBuilder.Value=float(max(flute+20,50))
        b.TlFluteLnBuilder.Value=float(flute)
        if not drill:
            b.TlNumFlutesBuilder.Value=3
            b.TlCor1RadBuilder.Value=float(s['corner'])
        b.Commit()
    finally: b.Destroy()
    return obj


def build(p,setup,u,plan,parts,blank,faces):
    groups=configure(p,setup,u,plan,parts,blank)
    ops=setup.CAMOperationCollection; tools={}
    for step in plan['steps']:
        name=step['name']; n=step['number']; drill=step['mode']=='DRILL'
        if n not in tools: tools[n]=tool(setup,step,step.get('flute',sizes(plan['stock'])[2]))
        method=groups['DRILL_METHOD'] if drill else setup.GetRoot(V.MachineMethod)
        template,kind=('hole_making','DRILLING') if drill else ('mill_contour','CAVITY_MILL')
        helix=step['mode']=='HELIX'
        if helix:template,kind='hole_making','HOLE_MILLING'
        op=ops.Create(groups['PROGRAM'],method,tools[n],groups['WORKPIECE'],template,kind,
                      cam.OperationCollection.UseDefaultName.FalseValue,name)
        b=ops.CreateHoleDrillingBuilder(op) if drill else ops.CreateCylinderMillingBuilder(op) if helix else ops.CreateCavityMillingBuilder(op)
        try:
            if helix:
                fg=b.GetFeatureGeometry(); holes=step['bore_features']
                features=fg.CreateFeatures([faces[h['id']] for h in holes],'STEP1HOLE')
                if len(features)!=len(holes):raise ValueError('Incomplete milling features')
                fg.UseModelDepth=True
                b.DepthPerRevolution=b.DepthPerRevolutionTypes.Distance
                b.AxialDistance.Intent=cam.ParamValueIntent.PartUnits
                b.AxialDistance.Value=step['pitch']
                b.FeedsBuilder.FeedCutBuilder.Value=step['feed']
                b.FeedsBuilder.SpindleRpmBuilder.Value=step['rpm']
            elif drill:
                fg=b.GetFeatureGeometry(); holes=step['holes']
                features=fg.CreateFeatures([faces[h['id']] for h in holes],'STEP1HOLE')
                if len(features)!=len(holes): raise ValueError('Incomplete hole features')
                for i,h in enumerate(holes):
                    if h['flip']: fg.GetFeatureSet(i).GetFeature().FlipDirection()
                fg.UseModelDepth=True
            else:
                if 'vec' in step:
                    ax=b.ToolAxisFix;ax.ToolAxisType=ax.Types.Fixed
                    ax.Vector=p.Directions.CreateDirection(NXOpen.Point3d(0.,0.,0.),NXOpen.Vector3d(*step['vec']),NXOpen.SmartObject.UpdateOption.WithinModeling)
                # Local Part/Blank overrides sever NX's in-process stock chain.
                replace(b.CutAreaGeometry,[faces[i] for i in step['area']])
                b.CutLevel.GlobalDepthPerCut.DistanceBuilder.Value=step['step']
                b.BndStepover.StepoverType=cam.StepoverBuilder.StepoverTypes.PercentToolFlat
                b.BndStepover.PercentToolFlatBuilder.Value=step['stepover_pct']
                b.CutParameters.PartStock.Value=step['allowance']
                b.CutParameters.Tolerances.Value0=step.get('tolerance',.005)
                b.CutParameters.Tolerances.Value1=step.get('tolerance',.005)
                if step['rest']: b.CutParameters.IpwType=cam.CutParametersIpwTypes.ThreeDimension
                b.FeedsBuilder.FeedCutBuilder.Value=step['feed']
                b.FeedsBuilder.SpindleRpmBuilder.Value=step['rpm']
            b.Commit()
        finally: b.Destroy()
        note('defined',name)
    # Complete the program tree before NX starts building IPW and motion caches.
    ordered=sequence(setup)
    if [op.Name for op in ordered]!=[step['name'] for step in plan['steps']]:
        raise ValueError('Unexpected new program order')
    if live:return
    for i,op in enumerate(ordered):
        name=op.Name
        note('generating',name)
        step=plan['steps'][i]
        try:
            if generate(setup,op,ordered[i-1] if i else None,step['mode'],note):
                plan.setdefault('rest_retries',[]).append(name)
        except EmptyRest as error:
            error.plan=plan
            raise


def sequence(setup):
    group=next(g for g in setup.CAMGroupCollection if g.Name=='PROGRAM')
    ops=list(group.GetMembers())
    if not ops or set(o.Tag for o in ops)!=set(o.Tag for o in setup.CAMOperationCollection):
        raise ValueError('Incomplete program order')
    return ops


def save_new(part,filename):
    if os.path.exists(filename):raise ValueError('Output already exists')
    if live and part.SaveOptions.DrawingCgmData:
        # Do not request embedded previews of hidden drafting sheets on a
        # new simulation copy. The source is never saved or edited.
        part.SaveOptions.DrawingCgmData=False
        note('No CGM preview generation on simulation copy')
    status=part.SaveAs(filename)
    try:
        if status.NumberUnsavedParts:raise RuntimeError('Unsaved parts: '+str(status.NumberUnsavedParts))
    finally:status.Dispose()


def prune_indexes(session,part,candidate):
    # Never materialize an IPW in a session that deletes operations. NX12 can
    # invalidate tags on SaveAs even if the regenerated toolpaths look valid.
    with open(os.path.join(base,'trial.json'),encoding='utf8') as f:trial=json.load(f)
    setup=part.CAMSetup; ops=sequence(setup)
    discard=empty_indexes(trial)
    if not discard:raise ValueError('No verified zero-removal index')
    # NX12 590010: asking for GetPath on a soon-to-be-deleted operation
    # in this session can leave a dangling Tool Path Entity at SaveAs.
    # The complete path audit runs in a separate read-only process instead.
    with open(os.path.join(base,'snapshot.json'),encoding='utf8') as f:snapshot=json.load(f)
    before=snapshot['operations']
    match_paths(trial['operations'],before)
    if [op.Name for op in ops]!=[row['name'] for row in before]:
        raise ValueError('Trial order changed before pruning')
    removed=[ops[i].Name for i in discard];note('zero-removal trials',removed)
    mark=session.SetUndoMark(session.MarkVisibility.Invisible,'Discard empty simulated indexes')
    for i in discard:
        if session.UpdateManager.AddToDeleteList(ops[i]):raise ValueError('Failed to queue trial operation')
    if session.UpdateManager.DoUpdate(mark):raise ValueError('Failed to remove trial operation')
    ops=sequence(setup)
    if [o.Name for o in ops]!=[r['name'] for i,r in enumerate(before) if i not in discard]:
        raise ValueError('Program changed during index pruning')
    for op in ops[min(discard):]:
        setup.GenerateToolPath([op]);note('regenerated',op.Name,op.GetToolpathLength())
    report=dict(unloaded=0,removed=removed,before=before,after=[path_info(op) for op in ops])
    retained_build(trial,report)
    save_new(part,candidate);note('saved candidate')
    return report


def export(session,items,name):
    b=session.DexManager.CreateStlCreator()
    try:
        b.OutputFile=os.path.join(base,name+'.stl'); b.ChordalTol=0.005
        b.AdjacencyTol=0.005; b.AngularTol=5.; b.ErrorMessageDisplay=False
        if not b.ExportSelectionBlock.Add(items):raise ValueError('STL selection failed')
        b.Commit()
    finally: b.Destroy()


def measure_inputs(setup,ops):
    # Sample a contiguous, unmodified CAM sequence before creating any builders
    # for inspection or running GougeCheck. Never estimate a missing volume.
    values={}
    for index,op in enumerate(ops):
        note('reading IPW',op.Name)
        try:body=op.GetInputIpw()
        except SystemError as error:
            if not index or 'returned NULL' not in str(error):raise
            note('refresh previous IPW, retry once',op.Name)
            setup.Show3dWorkpiece([ops[index-1]])
            body=op.GetInputIpw()
        volume=body.Volume
        if not math.isfinite(volume) or volume<=0:raise ValueError('Invalid IPW: '+op.Name)
        values[op.Name]=volume;note('measured IPW',op.Name,volume)
    return values


def simulate(session,p,setup,ops,report):
    # Read last output as the next operation's input. Never save this probe.
    first,last=ops[0],ops[-1]; coll=setup.CAMOperationCollection
    wb=setup.CAMGroupCollection.CreateMillGeomBuilder(last.GetParent(V.Geometry))
    try: parts=[o for st in wb.PartGeometry.GeometryList.GetContents() for o in st.GetItems()]
    finally: wb.Destroy()
    export(session,parts,'target')
    tmp=coll.Create(last.GetParent(V.ProgramOrder),first.GetParent(V.MachineMethod),first.GetParent(V.MachineTool),
                    last.GetParent(V.Geometry),'mill_contour','CAVITY_MILL',cam.OperationCollection.UseDefaultName.FalseValue,'IPW_TEMP')
    b=coll.CreateCavityMillingBuilder(tmp)
    try:
        b.CutParameters.IpwType=cam.CutParametersIpwTypes.ThreeDimension; b.Commit()
    finally: b.Destroy()
    setup.Show3dWorkpiece([last]); v=tmp.GetInputIpw()
    report['simulation']=dict(final_mm3=v.Volume,target_mm3=volume(p,parts),facets=v.GetNumberOfFacets(0))
    note('final',report['simulation']); export(session,[v],'ipw')


def main():
    if phase not in ('plan','build','snapshot','prune','check'): raise ValueError('Unknown phase')
    candidate=os.path.join(base,'candidate.prt'); create=phase!='check'
    if create and os.path.exists(candidate):raise ValueError('Candidate exists')
    trial_file=os.path.join(base,'trial.prt')
    s=NXOpen.Session.GetSession(); u=NXOpen.UF.UFSession.GetUFSession()
    source=trial_file if phase in ('snapshot','prune') else (os.path.join(base,'raw.prt') if create else candidate)
    if live:
        p=s.Parts.Work; missing=0
        if p!=s.Parts.Display or os.path.normcase(p.FullPath)!=os.path.normcase(source):raise ValueError('Unexpected foreground part')
    else:
        p,st=s.Parts.OpenBaseDisplay(source)
        missing=st.NumberUnloadedParts; st.Dispose()
    if missing or p.ComponentAssembly.RootComponent or p.PartUnits!=NXOpen.BasePart.Units.Millimeters:
        raise ValueError('Only standalone fully loaded millimetre parts are supported')
    if not s.IsCamSessionInitialized():s.CreateCamSession()
    if phase=='snapshot':
        paths=[path_info(op) for op in sequence(p.CAMSetup)]
        note('read-only trial snapshot',len(paths))
        return dict(unloaded=missing,operations=paths)
    if phase=='prune':return prune_indexes(s,p,candidate)
    if create:
        try: existing=p.CAMSetup
        except NXOpen.NXException as e:
            if e.ErrorCode!=1345023: raise
        else: raise ValueError('Existing CAM setup: review instead of programming')
        if phase=='plan':return dict(plan=geometry(p,u.Modeling,preview=True),unloaded=missing)
        plan,parts,blank,faces=geometry(p,u.Modeling)
        setup=p.CreateCamSetup('mill_planar')
        build(p,setup,u,plan,parts,blank,faces)
        ops=sequence(setup)
        if live:
            show_stock(s,p,parts,blank,plan.get('pocket') or plan.get('side_slot'))
            with open(os.path.join(base,'live-plan.json'),'x',encoding='utf8') as stream:json.dump(plan,stream)
            with open(os.path.join(base,'display','axes.txt'),'x',encoding='ascii') as stream:
                for step in plan['steps']:
                    vec=step['holes'][0]['axis'] if step['mode']=='DRILL' else step.get('vec',[0,0,1])
                    print(' '.join(str(x) for x in vec),file=stream)
            with open(os.path.join(base,'display','modes.txt'),'x',encoding='ascii') as stream:
                for step in plan['steps']:print(step['mode'],file=stream)
            return 'prepared'
    else:
        setup=p.CAMSetup;ops=sequence(setup)
        display=check_stock(p,setup,u)
        before=[path_info(op) for op in ops]
        for op in ops:
            setup.GenerateToolPath([op]);note('regenerated',op.Name,op.GetToolpathLength())
    return finish(s,p,u,setup,ops,missing,plan if create else None,display if not create else None,before if not create else None)


def finish(s,p,u,setup,ops,missing,plan,display,before):
    create=plan is not None
    trial_file=os.path.join(base,'trial.prt');candidate=os.path.join(base,'candidate.prt')
    measured=measure_inputs(setup,ops)
    report=inspect(p,setup,u.Modeling);report['unloaded']=missing
    rows={row['name']:row for row in report['operations']}
    report['operations']=[rows[op.Name] for op in ops]
    for op in ops:
        row=rows[op.Name]
        if not row['has_path'] or row['needs_regen'] or row['cutting_length']<=0:raise ValueError('Unusable path: '+op.Name)
        row['nx_findings']=findings(setup,op)
        row['incoming_mm3']=measured[op.Name]
        note(op.Name,row['nx_findings'],row['incoming_mm3'])
    if create:
        from stock_display import workpiece_bodies
        parts,blank=workpiece_bodies(setup)
        show_stock(s,p,parts,blank,plan.get('pocket') or plan.get('side_slot'))
        report['stock_display']=check_stock(p,setup,u)
        report['plan']=plan
        destination=trial_file if empty_indexes(report) else candidate
        save_new(p,destination);note('saved',os.path.basename(destination))
    else:
        report['stock_display']=display
        report['as_opened']=before
        simulate(s,p,setup,ops,report)
    return report


def record_result(out):
    record='trial' if phase=='build' and 'error' not in out and os.path.isfile(os.path.join(base,'trial.prt')) else phase
    with open(os.path.join(base,record+'.json'),'x',encoding='utf8') as f:
        json.dump(out,f,indent=2,ensure_ascii=False,allow_nan=False)


def live_step():
    global log
    if log.closed:log=open(os.path.join(base,phase+'.log'),'a',encoding='utf-8')
    if not live:raise ValueError('Only the independent display session can advance the build')
    try:
        if not os.path.isfile(os.path.join(base,'live-plan.json')):return main()
        s=NXOpen.Session.GetSession();p=s.Parts.Work;u=NXOpen.UF.UFSession.GetUFSession()
        if p!=s.Parts.Display or os.path.normcase(p.FullPath)!=os.path.normcase(os.path.join(base,'raw.prt')):raise ValueError('Part changed')
        with open(os.path.join(base,'live-plan.json'),encoding='utf8') as stream:plan=json.load(stream)
        ops=sequence(p.CAMSetup)
        if [o.Name for o in ops]!=[step['name'] for step in plan['steps']]:raise ValueError('Program changed')
        retries=os.path.join(base,'display','retries.txt')
        if os.path.isfile(retries):
            with open(retries,encoding='utf-8-sig') as stream:plan['rest_retries']=stream.read().splitlines()
        record_result(finish(s,p,u,p.CAMSetup,ops,0,plan,None,None))
        return 'saved'
    except Exception:
        note(traceback.format_exc());return 'failed'
    finally:log.close()


if not live:
    try: out=main()
    except EmptyRest as error:
        out={'error':traceback.format_exc(),'failed_op':error.name,'failure':'empty_rest','plan':error.plan}
        note(out['error'])
    except Exception:
        out={'error':traceback.format_exc()}; note(out['error'])
    record_result(out)
    log.close()
