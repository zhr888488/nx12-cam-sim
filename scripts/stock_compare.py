"""Compare NX's final faceted IPW to the design, in absolute mm. No CAM changes."""
import json
import math
from pathlib import Path
import numpy as np
from vtkmodules.vtkIOGeometry import vtkSTLReader
from vtkmodules.vtkImagingStencil import vtkPolyDataToImageStencil, vtkImageStencilToImage
from vtkmodules.vtkFiltersCore import vtkFeatureEdges
from vtkmodules.util.numpy_support import vtk_to_numpy


def read_mesh(path):
    reader = vtkSTLReader()
    reader.SetFileName(str(path))
    reader.MergingOn()
    reader.Update()
    mesh = reader.GetOutput()
    if not mesh.GetNumberOfPolys():
        raise ValueError('Empty STL: '+str(path))
    edges = vtkFeatureEdges()
    edges.SetInputData(mesh)
    edges.FeatureEdgesOff()
    edges.ManifoldEdgesOff()
    edges.BoundaryEdgesOn()
    edges.NonManifoldEdgesOn()
    edges.Update()
    return mesh, edges.GetOutput().GetNumberOfCells()


def triangles(mesh):
    cells = mesh.GetPolys()
    indices = vtk_to_numpy(cells.GetConnectivityArray()).reshape(-1,3)
    return vtk_to_numpy(mesh.GetPoints().GetData()).astype(float), indices


def topology(mesh):
    # A two-facet component can be a doubled, zero-volume sheet from the
    # faceter. Keep it in all distance and raster tests and report separately.
    from vtkmodules.vtkFiltersCore import vtkPolyDataConnectivityFilter
    c=vtkPolyDataConnectivityFilter()
    c.SetInputData(mesh)
    c.SetExtractionModeToAllRegions()
    c.Update()
    sizes=vtk_to_numpy(c.GetRegionSizes()).tolist()
    vertices,faces=triangles(mesh)
    _,counts=np.unique(np.sort(faces,axis=1),axis=0,return_counts=True)
    twins=int((counts==2).sum())
    pairs=sizes.count(2)
    return dict(regions=len(sizes),region_facets=sorted(sizes,reverse=True)[:24],
                paired_sheets=pairs,volume_regions=sum(n>=4 for n in sizes),
                unexplained=(any(n in (1,3) for n in sizes) or twins!=pairs or bool((counts>2).any())))


def seam_audit(mesh):
    # Count unmatched oriented edges. Some NX facets split one side of an
    # otherwise coincident seam into shorter segments. Account for exact
    # collinear subdivisions only; do not stitch, fill or edit the IPW.
    from collections import Counter, defaultdict
    points, faces = triangles(mesh)
    edges = Counter()
    for a,b,c in faces.tolist():
        for i,j in ((a,b),(b,c),(c,a)):
            if edges[j,i]: edges[j,i]-=1
            else: edges[i,j]+=1
    unmatched = dict((k,n) for k,n in edges.items() if n)
    original = sum(unmatched.values())
    fan = defaultdict(set)
    for i,j in unmatched: fan[i].add(j)
    def length(e):return np.linalg.norm(points[e[0]]-points[e[1]])
    seam_offsets=[]; gaps=unmatched.copy()
    for i,j in sorted(unmatched,key=length,reverse=True):
        if not gaps[i,j]: continue
        for k in fan[j]:
            if not gaps[j,k] or not gaps.get((k,i)): continue
            d = points[j]-points[i]; v = points[k]-points[i]
            if not 0 < v@d < d@d:continue
            deviation=float(np.linalg.norm(v-d*(v@d)/(d@d)))
            seam_offsets.append(deviation)
            for e in ((i,j),(j,k),(k,i)): gaps[e]-=1
            if deviation<=1e-6:
                for e in ((i,j),(j,k),(k,i)): unmatched[e]-=1
            break
    return dict(unclassified_edges=sum(gaps.values()),oriented_unmatched=original, unresolved_edges=sum(unmatched.values()),
                triangular_gaps=len(seam_offsets),max_gap_height_mm=round(max(seam_offsets,default=0.),7),
                unresolved_length_mm=round(float(sum(n*length(e) for e,n in unmatched.items())),6))


def face_samples(vertices, ids, budget=200000):
    """Deterministic area-weighted samples inside triangles, additional to vertices/centres."""
    if budget<1:raise ValueError('Invalid sample budget')
    a,b,c=vertices[ids].transpose(1,0,2)
    area=np.linalg.norm(np.cross(b-a,c-a),axis=1)*.5
    total=area.sum()
    if not np.isfinite(total) or total<=0:raise ValueError('Invalid mesh surface area')
    # Stratify by area, up to four probes/mm². No giant array for a long thin face.
    n=min(budget,math.ceil(4*total))
    index=np.arange(n)+.5
    cumulative=area.cumsum()
    tri=np.searchsorted(cumulative,index*(cumulative[-1]/n))
    u=np.sqrt((index*math.sqrt(2))%1)[:,None]
    v=((index*math.sqrt(3))%1)[:,None]
    return (1-u)*a[tri]+u*((1-v)*b[tri]+v*c[tri])


def surface_distance(source, target, dense=False):
    from vtkmodules.vtkCommonDataModel import vtkCellLocator
    from vtkmodules.vtkCommonCore import reference
    locator = vtkCellLocator()
    locator.SetDataSet(target)
    locator.BuildLocator()
    vertices, ids = triangles(source)
    samples = np.vstack((vertices,vertices[ids].mean(axis=1)))
    if dense:
        samples = np.vstack((samples,face_samples(vertices,ids)))
    nearest = [0.,0.,0.]; cell,sub,dist = reference(0),reference(0),reference(0.)
    ds = np.empty(len(samples))
    for i,point in enumerate(samples):
        locator.FindClosestPoint(point,nearest,cell,sub,dist)
        if int(cell)<0: raise ValueError('No closest triangle')
        ds[i]=math.sqrt(float(dist))
    if not np.isfinite(ds).all():raise ValueError('Nonfinite surface distance')
    return dict(samples=len(ds),max_mm=round(float(ds.max()),6),p99_mm=round(float(np.percentile(ds,99)),6),
                peak_xyz=samples[ds.argmax()].round(5).tolist())


def raster(mesh, origin, pitch, shape):
    stencil = vtkPolyDataToImageStencil()
    stencil.SetInputData(mesh)
    stencil.SetOutputOrigin(*origin)
    stencil.SetOutputSpacing(pitch,pitch,pitch)
    stencil.SetOutputWholeExtent(0,shape[0]-1,0,shape[1]-1,0,shape[2]-1)
    image = vtkImageStencilToImage()
    image.SetInputConnection(stencil.GetOutputPort())
    image.SetOutputScalarTypeToUnsignedChar()
    image.SetInsideValue(1)
    image.SetOutsideValue(0)
    image.Update()
    return vtk_to_numpy(image.GetOutput().GetPointData().GetScalars()).reshape(tuple(shape[::-1])).view(bool)


def dilate_one(mask):
    # Separable 3 x 3 x 3 neighbourhood (Chebyshev distance), no edge wrap.
    out = mask.copy()
    for axis in range(3):
        m = np.moveaxis(out,axis,0)
        old = m.copy()
        m[1:] |= old[:-1]
        m[:-1] |= old[1:]
    return out


def discrepancy(a,b,pitch,origin):
    diff = a & ~b
    total = int(diff.sum())
    diff &= ~dilate_one(b)
    count = int(diff.sum())
    xyz = []
    if count:
        for i in range(3):
            line = np.moveaxis(diff,2-i,0).sum(axis=(1,2))
            indices = np.flatnonzero(line)
            xyz.append([round(float(origin[i]+pitch*j),4) for j in (indices[0],line.argmax(),indices[-1])])
    return dict(raw_mm3=round(total*pitch**3,4), beyond_one_cell_mm3=round(count*pitch**3,4),
                outside_cells=count, xyz_min_peak_max=xyz)


def bores(directory, plan, *, legacy_bounds=False):
    """Probe the simulated wall from its nominal axis at three depths. No mesh edits."""
    from vtkmodules.vtkCommonDataModel import vtkCellLocator
    from vtkmodules.vtkCommonCore import reference
    mesh,_=read_mesh(Path(directory)/'ipw.stl')
    locator=vtkCellLocator(); locator.SetDataSet(mesh); locator.BuildLocator()
    target,_=read_mesh(Path(directory)/'target.stl')
    nominal=vtkCellLocator(); nominal.SetDataSet(target); nominal.BuildLocator()
    t,sub,cell=reference(0.),reference(0),reference(0)
    def hit(a,b,search=locator):
        x=[0.,0.,0.]; pc=[0.,0.,0.]
        if search.IntersectWithLine(a,b,1e-7,t,x,pc,sub,cell):return np.asarray(x)
    def probe(pos,axis,d,depth):
        start=np.array(pos); axis=np.array(axis,dtype=float);axis/=np.linalg.norm(axis)
        tangent=np.eye(3)[np.argmin(abs(axis))]
        u=np.cross(axis,tangent);u/=np.linalg.norm(u)
        v=np.cross(axis,u)
        errors=[]; missing=0
        for fraction in (.10,.50,.90):
            origin=start-axis*(depth*fraction)
            for angle in np.arange(32)*math.pi/16:
                delta=u*math.cos(angle)+v*math.sin(angle)
                point=hit(origin,origin+delta*d)
                if point is None:missing+=1
                else:errors.append(np.linalg.norm(point-origin)-d/2)
        blocked=hit(start-axis*0.01,start-axis*(depth-0.05)) is not None
        # Compare visible end surfaces in design and IPW. An open passage must
        # remain open, and a flat/conical bottom must not turn into a through bore.
        bottom=[]; mismatches=0
        for offset in [np.zeros(3)]+[(u*math.cos(a)+v*math.sin(a))*(d*0.3) for a in np.arange(8)*math.pi/4]:
            origin=start+offset-axis*(depth*.5)
            end=start+offset-axis*(depth+max(.25,.45*d))
            wanted=hit(origin,end,nominal); actual=hit(origin,end)
            if (wanted is None)!=(actual is None):mismatches+=1
            elif wanted is not None:bottom.append(np.linalg.norm(wanted-actual))
        return dict(entry=pos,axis=axis.tolist(),diameter=d,depth=round(depth,5),samples=len(errors),
                    missed_rays=missing,axis_blocked=blocked,end_mismatches=mismatches,
                    end_hits=len(bottom),max_end_delta_mm=round(float(max(bottom,default=0.)),6),
                    min_radial_mm=round(float(min(errors)),6) if errors else None,
                    max_radial_mm=round(float(max(errors)),6) if errors else None)
    result=[]
    for h in plan['vertical_bores']:
        b=h['bounds']; pos=[round((b[i]+b[i+3])/2,5) for i in range(2)]+[b[5]]
        # Use the actual cylinder axis, avoiding a second rounding of bounds.
        if not legacy_bounds and 'pocket' in plan:pos=h['entry']
        result.append(probe(pos,[0,0,1],h['diameter'],b[5]-b[2]))
    for h in plan.get('milled_bores',[]):
        result.append(probe(h['entry'],h['axis'],h['diameter'],h['depth']))
    for step in plan['steps']:
        for h in step.get('holes',[]):
            result.append(probe(h['entry'],h['axis'],step['diameter'],h['depth']))
    return result


def compare(directory, pitch=0.1, cap=36000000, dense=False):
    if not math.isfinite(pitch) or pitch<=0:
        raise ValueError('Invalid voxel pitch')
    directory = Path(directory)
    design, bad_design = read_mesh(directory/'target.stl')
    ipw, bad_ipw = read_mesh(directory/'ipw.stl')
    bounds = np.array([mesh.GetBounds() for mesh in (design,ipw)])
    low,high = bounds[:,::2].min(0),bounds[:,1::2].max(0)
    span = high-low
    if not np.isfinite(span).all() or min(span)<=0:
        raise ValueError('Invalid mesh extent')
    pitch=max(pitch,float((span.prod()/cap)**(1/3)))
    while True:
        shape = np.ceil(span/pitch).astype(int)+4
        if math.prod(map(int,shape))<=cap:break
        pitch*=1.02
    origin = low-1.5*pitch
    goal = raster(design,origin,pitch,shape)
    stock = raster(ipw,origin,pitch,shape)
    if not goal.any() or not stock.any():
        raise ValueError('Empty raster, cannot compare')
    return dict(ipw_seams=seam_audit(ipw),target_seams=seam_audit(design),
                ipw_topology=topology(ipw),target_topology=topology(design),
                ipw_to_target=surface_distance(ipw,design,dense),target_to_ipw=surface_distance(design,ipw,dense),
                pitch_mm=round(pitch,6), grid_xyz=shape.tolist(),
                target_boundary_or_nonmanifold_edges=bad_design,ipw_boundary_or_nonmanifold_edges=bad_ipw,
                target_grid_mm3=round(float(goal.sum())*pitch**3,4), ipw_grid_mm3=round(float(stock.sum())*pitch**3,4),
                excess=discrepancy(stock,goal,pitch,origin), missing=discrepancy(goal,stock,pitch,origin),
                dense=dense, interpretation=('Area-weighted interior samples added. ' if dense else '')+'Vertices and triangle centres sampled, not a distance bound; voxel screening only; one cell means Chebyshev neighbourhood, not drawing tolerance.')

if __name__=='__main__':
    import sys
    print(json.dumps(compare(sys.argv[1]),indent=2))
