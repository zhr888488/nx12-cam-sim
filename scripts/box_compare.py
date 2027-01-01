"""Independent surface and opening checks for recognized indexed boxes (external Python)."""
import math
import json
from pathlib import Path
from itertools import product
import numpy as np
from vtkmodules.vtkCommonDataModel import vtkCellLocator
from vtkmodules.vtkCommonCore import reference
from stock_compare import read_mesh


def probe_box(job,plan):
    locators=[];out={}
    for name in ('target.stl','ipw.stl'):
        loc=vtkCellLocator();loc.SetDataSet(read_mesh(job/name)[0]);loc.BuildLocator();locators.append(loc)

    def ray(group,start,end,expected=None):
        hits=[]
        for loc in locators:
            x=[0.]*3
            hit=loc.IntersectWithLine(start,end,1.e-7,reference(0.),x,[0.]*3,reference(0),reference(0))
            if bool(hit)!=(expected is not None):
                raise ValueError('Missing surface or obstructed passage: '+group+' '+str(start))
            hits.append(np.array(x))
        row=out.setdefault(group,dict(samples=0,worst_abs_mm=0,worst_design_to_ipw_mm=0))
        row['samples']+=1
        if expected is not None:
            row['worst_abs_mm']=max(row['worst_abs_mm'],float(np.linalg.norm(hits[1]-expected)))
            row['worst_design_to_ipw_mm']=max(row['worst_design_to_ipw_mm'],float(np.linalg.norm(hits[0]-hits[1])))
    p=plan['pocket'];r=p['radius'];ax=np.array(p['axis']);k=int(np.argmax(abs(ax)));j=1-k
    lo,hi=np.array(p['bounds']).reshape(2,3);outer,inner=(lo[k],hi[k]) if ax[k]<0 else (hi[k],lo[k])
    def pt(depth,u,z):
        a=np.zeros(3);a[k]=depth;a[j]=u;a[2]=z;return a
    lin=np.linspace
    for u,z in product(lin(lo[j]+.1,hi[j]-.1,35),lin(lo[2]+.1,hi[2]-.1,29)):
        if max(0,lo[j]+r-u,u-hi[j]+r)**2+max(0,lo[2]+r-z,z-hi[2]+r)**2<(r-.05)**2:
            point=pt(inner,u,z);ray('side_floor',pt(outer,u,z)+ax,point-ax*.5,point)
    for t in lin(.01,.99,13):
        depth=outer+(inner-outer)*t
        for i,m in ((j,2),(2,j)):
            for sign in (-1,1):
                for q in lin(lo[m]+r,hi[m]-r,16):
                    point=np.zeros(3);point[k]=depth;point[m]=q;point[i]=(hi if sign>0 else lo)[i]
                    d=np.eye(3)[i]*sign;ray('side_walls',point-d,point+d*.5,point)
        for a,b in product((-1,1),repeat=2):
            c=pt(depth,(hi if a>0 else lo)[j]-a*r,(hi if b>0 else lo)[2]-b*r)
            for phi in lin(.01,math.pi/2-.01,24):
                d=pt(0,a*math.cos(phi),b*math.sin(phi));ray('side_corners',c,c+(r+.5)*d,c+r*d)
    boxes=plan['bosses'];base=boxes[0]['bounds'][5];part=plan['targets'][0];top=part[5]
    for boss in boxes:
        mn,mx=np.array(boss['bounds']).reshape(2,3);r=boss['radius'];c=(mn+mx)/2
        for phi in lin(0,math.tau,120,endpoint=False):
            d=np.array([math.cos(phi),math.sin(phi),0])
            for z in lin(mn[2]+.02,mx[2]-.02,5):
                c[2]=z;ray('boss_walls',c+d*(r+.5),c,c+d*r)
            c[2]=mn[2];q=c+d*(r-.05);ray('boss_ends',q-[0,0,1],q+[0,0,.02],q)
    for h in plan['vertical_bores']:
        c=np.array(h['entry']);r=h['diameter']/2
        for phi in lin(0,math.tau,64,endpoint=False):
            d=np.array([math.cos(phi),math.sin(phi),0]);q=c+d*(r-.05)
            ray('open_passages',q+[0,0,1],q-[0,0,top-base+1])
            for z in (top-.05,base+.05):
                a=np.array([c[0],c[1],z]);ray('bore_rims',a,a+(r+.5)*d,a+r*d)
    for x,y in product(*(lin(part[i]+.05,part[i+3]-.05,42) for i in (0,1))):
        if any(math.dist([x,y],h['entry'][:2])<=h['diameter']/2+.05 for h in plan['vertical_bores']):continue
        ray('top',[x,y,top+1],[x,y,top-1],[x,y,top])
        if any(math.dist([x,y],np.mean(np.array(q['bounds']).reshape(2,3),axis=0)[:2])<=q['radius']+.05 for q in boxes):continue
        ray('back',[x,y,part[2]-1],[x,y,base+1],[x,y,base])
    for face in (0,1,3,4):
        i=face%3;m=1-i;d=np.eye(3)[i]*(1 if face>=3 else -1)
        for z,t in product(lin(base+.05,top-.05,41),lin(part[m]+.05,part[m+3]-.05,41)):
            if d[i]==ax[i] and lo[m]-.05<t<hi[m]+.05 and lo[2]-.05<z<hi[2]+.05:continue
            q=np.zeros(3);q[2]=z;q[i]=part[face];q[m]=t;ray('outside',q+d,q-.5*d,q)
    if any(max(a['worst_abs_mm'],a['worst_design_to_ipw_mm'])>.05 for a in out.values()):
        raise ValueError('Local box surface screen failed: '+str(out))
    return dict(samples=sum(a['samples'] for a in out.values()),regions=out)


if __name__=='__main__':
    import sys
    job=Path(sys.argv[1]);plan=json.loads((job/'build.json').read_text(encoding='utf8'))['plan']
    print(json.dumps(probe_box(job,plan),indent=2))
