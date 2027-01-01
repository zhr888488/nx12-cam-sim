# -*- coding: utf-8 -*-
"""NX12 run_journal: inspect a saved CAM part."""
import collections
import hashlib
import json
import math
import os
import traceback
import NXOpen
import NXOpen.CAM as cam
import NXOpen.UF

V = cam.CAMSetup.View
M = cam.CamPathMotionType


def xyz(p):
    return [round(v, 5) for v in (p.X, p.Y, p.Z)]


def box(body, uf):
    boxes = [uf.AskFaceData(f.Tag)[3] for f in body.GetFaces()]
    return [round((min if i < 3 else max)(b[i] for b in boxes), 5) for i in range(6)]


def bindings(builder):
    info = {}
    for field in ('PartGeometry', 'BlankGeometry', 'CheckGeometry', 'CutAreaGeometry'):
        geom = getattr(builder, field, None)
        if geom is None or not hasattr(geom, 'GeometryList'):
            continue
        groups = [list(st.GetItems()) for st in geom.GeometryList.GetContents()]
        info[field] = [[int(o.Tag) for o in group] for group in groups if group]
        if field == 'BlankGeometry' and hasattr(geom, 'BlankDefinitionType'):
            info['from_geometry'] = geom.BlankDefinitionType == geom.BlankDefinitionTypes.FromGeometry
    return info


def path_info(op):
    rec = dict(name=op.Name, kind=type(op).__name__, tool=op.GetParent(V.MachineTool).Name,
               status=str(op.GetStatus()), needs_regen=op.GetStatus() == cam.CAMObject.Status.Regen,
               has_path=op.AskPathExists(), length=round(op.GetToolpathLength(), 5),
               cutting_length=round(op.GetToolpathCuttingLength(), 5))
    if not rec['has_path']:
        return rec
    path = op.GetPath()
    n = path.NumberOfToolpathEvents
    rec['events'] = n
    linear, cycles, cuts, axes = [], [], [], []
    digest = hashlib.sha256()
    endpoints=[];previous=None
    shapes = collections.Counter()
    tool_axes = set()
    S = cam.CamPathMotionShapeType
    for j in range(1, n + 1):
        event = path.GetToolpathEvent(j)
        motion, kind, shape = path.IsToolpathEventAMotion(event)
        if not motion:
            continue
        shapes[str(shape)] += 1
        if shape == S.Linear:
            line = path.GetLinearMotion(event)
        elif shape == S.Circular:
            line = path.GetCircularMotion(event)
        elif shape == S.Helical:
            line = path.GetHelixMotion(event)
        else:
            rec['unknown_motion'] = str(shape)
            continue
        point, axis = xyz(line.EndPoint), xyz(line.ToolAxis)
        if kind in (M.Cut,M.FirstCut,M.SideCut):
            endpoints.append(point)
            if shape==S.Helical:
                rec.setdefault('helices',[]).append(dict(start=previous,end=point,center=xyz(line.ArcCenter),
                    radius=line.ArcRadius,turns=line.NumberOfRevolutions))
        previous=point
        tool_axes.add(tuple(axis))
        data = [str(shape), str(kind), point, axis]
        if shape == S.Linear:
            linear.append(data[1:])
            if kind == M.Cycle:
                cycles.append(point)
                axes.append(axis)
            if kind in (M.Cut, M.FirstCut, M.SideCut):
                cuts.append(point[2])
        else:
            data.extend([xyz(line.ArcCenter),xyz(line.ArcAxis),round(line.ArcRadius,5),str(line.Direction)])
            if shape == S.Helical:
                data.append(round(line.NumberOfRevolutions,5))
        digest.update(json.dumps(data,separators=(',',':')).encode('ascii'))
    rec.update(motion_sha256=digest.hexdigest(),shapes=dict(shapes),cycle_axes=axes,tool_axes=sorted(tool_axes))
    if linear:
        rec.update(linear_count=len(linear), linear_xyz_axis_sha256=hashlib.sha256(
            json.dumps(linear, separators=(',', ':')).encode('ascii')).hexdigest(),
            min_linear_z=min(t[1][2] for t in linear))
    if endpoints:
        rec['projection']=[round(fn(sum(x*y for x,y in zip(p,(line.ToolAxis.X,line.ToolAxis.Y,line.ToolAxis.Z))) for p in endpoints),5) for fn in (min,max)]
        rec['cut_bounds']=[fn(p[i] for p in endpoints) for fn in (min,max) for i in range(3)]
    if cuts:
        rec.update(min_cut_endpoint_z=min(cuts), cut_z_levels=sorted(set(cuts))[:40])
    if cycles:
        rec['cycle_entries'] = cycles
    return rec


def tool_info(groups, op):
    factory = groups.CreateDrillStdToolBuilder if isinstance(op, cam.HoleDrilling) else groups.CreateMillToolBuilder
    tb = factory(op.GetParent(V.MachineTool))
    try:
        return dict(number=tb.TlNumberBuilder.Value, diameter=tb.TlDiameterBuilder.Value,
                    length=tb.TlHeightBuilder.Value, flute=tb.TlFluteLnBuilder.Value,
                    corner=None if isinstance(op,cam.HoleDrilling) else tb.TlCor1RadBuilder.Value)
    finally:
        tb.Destroy()


def inspect(part, setup, uf):
    groups = setup.CAMGroupCollection
    report = dict(machine_root=setup.GetRoot(V.MachineTool).Name, machine_ref=setup.GetMachineLibref(),
                  solids=[], operations=[], tools={}, workpieces={}, unsupported=[], simulation='not_run')
    for body in part.Bodies:
        if body.IsSolidBody:
            report['solids'].append(dict(tag=int(body.Tag), name=body.Name, faces=len(body.GetFaces()),
                                         bounds=box(body, uf)))
    signatures = collections.defaultdict(list)
    motions = collections.defaultdict(list)
    for op in setup.CAMOperationCollection:
        row = path_info(op)
        row['program_group'] = op.GetParent(V.ProgramOrder).Name
        report['operations'].append(row)
        if row.get('shapes') and not row.get('unknown_motion'):
            motions[row['motion_sha256']].append(op.Name)
        if row.get('linear_xyz_axis_sha256'):
            signatures[row['linear_xyz_axis_sha256']].append(op.Name)
        if row['kind'] not in ('CavityMilling', 'FaceMilling', 'HoleDrilling', 'CylinderMilling'):
            report['unsupported'].append(op.Name)
            continue
        if row['tool'] not in report['tools']:
            report['tools'][row['tool']] = tool_info(groups, op)
        wp = op.GetParent(V.Geometry)
        row['geometry_parent'] = wp.Name
        if isinstance(wp, cam.FeatureGeometry) and wp.Name not in report['workpieces']:
            wb = groups.CreateMillGeomBuilder(wp)
            try:
                info = bindings(wb)
            finally:
                wb.Destroy()
            mb = groups.CreateMillOrientGeomBuilder(wp.GetParent())
            try:
                matrix = mb.Mcs.Orientation.Element
                info['matrix'] = [round(getattr(matrix, k), 8) for k in ('Xx','Xy','Xz','Yx','Yy','Yz','Zx','Zy','Zz')]
                info.update(mcs=wp.GetParent().Name, origin=xyz(mb.Mcs.Origin), fixture=mb.FixtureOffsetBuilder.Value)
            finally:
                mb.Destroy()
            report['workpieces'][wp.Name] = info
        if row['kind'] == 'HoleDrilling':
            ob = setup.CAMOperationCollection.CreateHoleDrillingBuilder(op)
            try:
                row['use_model_depth'] = ob.GetFeatureGeometry().UseModelDepth
            finally:
                ob.Destroy()
        else:
            ob = getattr(setup.CAMOperationCollection, 'Create' + row['kind'] + 'Builder')(op)
            try:
                row['bindings'] = bindings(ob)
                if row['kind']=='CavityMilling':
                    row['uses_3d_ipw'] = ob.CutParameters.IpwType == cam.CutParametersIpwTypes.ThreeDimension
                    row['depth_per_cut'] = ob.CutLevel.GlobalDepthPerCut.DistanceBuilder.Value
                    row['part_stock'] = ob.CutParameters.PartStock.Value
                    row.update(feed=ob.FeedsBuilder.FeedCutBuilder.Value,
                               rpm=ob.FeedsBuilder.SpindleRpmBuilder.Value,
                               percent_flat=ob.BndStepover.StepoverType==cam.StepoverBuilder.StepoverTypes.PercentToolFlat,
                               stepover_pct=ob.BndStepover.PercentToolFlatBuilder.Value)
                    row['tolerances'] = [ob.CutParameters.Tolerances.Value0,ob.CutParameters.Tolerances.Value1]
                if row['kind']=='CylinderMilling':
                    row.update(feed=ob.FeedsBuilder.FeedCutBuilder.Value,rpm=ob.FeedsBuilder.SpindleRpmBuilder.Value,
                               pitch=ob.AxialDistance.Value,part_units=ob.AxialDistance.Intent==cam.ParamValueIntent.PartUnits,
                               distance_mode=ob.DepthPerRevolution==ob.DepthPerRevolutionTypes.Distance)
                    fg = ob.GetFeatureGeometry()
                    row['feature_sets'] = len(fg.GeometryList.GetContents())
                    row['use_model_depth'] = fg.UseModelDepth
                    row['machining_area'] = fg.GetMachiningArea()
            finally:
                ob.Destroy()
    report['same_motion'] = [names for names in motions.values() if len(names)>1]
    report['same_linear_moves'] = [names for names in signatures.values() if len(names)>1]
    return report


def replace(geometry, objects):
    geometry.GeometryList.Clear()
    if objects:
        geometry.AppendGeometrySet(geometry.CreateGeometrySet(), objects)


def findings(setup, op):
    setup.GougeCheck([op], True, True, False, 0.0)
    path = op.GetPath()
    return {key:path.GetNumberOfFindings(getattr(cam.Path.FindingTypes,key))
            for key in ('Gouge','Collision')}


def main():
    source = os.environ['NX12_AUDIT_COPY']
    with open(source,'rb') as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    s = NXOpen.Session.GetSession()
    part, status = s.Parts.OpenBaseDisplay(source)
    status.Dispose()
    if not s.IsCamSessionInitialized():
        s.CreateCamSession()
    setup = part.CAMSetup
    uf = NXOpen.UF.UFSession.GetUFSession().Modeling
    report = inspect(part,setup,uf)
    report['source_sha256'] = digest
    return report


if __name__ == '__main__':
    try:
        data = main()
    except Exception:
        data = {'error':traceback.format_exc()}
    with open(os.environ['NX12_AUDIT_OUTPUT'],'x',encoding='utf-8') as out:
        json.dump(data,out,ensure_ascii=False,indent=2)

