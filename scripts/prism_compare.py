from pathlib import Path
import sys,json,math
import numpy as np
from itertools import product
from vtkmodules.vtkCommonDataModel import vtkCellLocator
from vtkmodules.vtkCommonCore import reference
from stock_compare import read_mesh


def probe_prism(job,plan):
    locators=[];stats={}
    for name in ('target.stl','ipw.stl'):
        search=vtkCellLocator();search.SetDataSet(read_mesh(job/name)[0]);search.BuildLocator();locators.append(search)
    def ray(group,q,d,span=1.):
        hits=[]
        for locator in locators:
            x=[0.]*3
            if not locator.IntersectWithLine(q-d*span,q+d*span,1.e-7,reference(0.),x,[0.]*3,reference(0),reference(0)):
                raise ValueError('Unresolved surface: '+group+' '+str(q))
            hits.append(float((np.array(x)-q)@d))
        if abs(hits[0])>.01:raise ValueError('Nominal surface mismatch: '+group)
        bucket=stats.setdefault(group,dict(count=0,worst_mm=0.))
        bucket['count']+=1
        error=abs(hits[1]-hits[0])
        if error>bucket['worst_mm']:bucket.update(worst_mm=round(error,7),xyz=q.round(5).tolist())
    h=plan['hexagon'];c=np.array(h['center']);Z=np.array([0.,0.,1.]); lin=np.linspace
    for vec in h['walls']:
        n=np.array(vec);t=np.cross(Z,n)
        for z in lin(h['well_floor']+.05,h['top']-.05,29):
            q=c+n*h['well'];q[2]=z
            for u in lin(-h['well']/math.sqrt(3)+1,h['well']/math.sqrt(3)-1,19):ray('hex_walls',q+t*u,n)
            corner=q+t*h['well']/math.sqrt(3)
            ray('hex_corners',corner,n*math.cos(math.pi/6)+.5*t)
        for r in lin(.05,h['well']-.1,28):
            q=c+n*r;q[2]=h['well_floor'];ray('hex_floor',q,-Z)
    slot=plan['side_slot'];n=np.array(slot['axis']);t=np.cross(Z,n);a,b=slot['u'];lo,hi=slot['z']
    for v in lin(slot['entry']-slot['depth']+.05,slot['entry']-.05,29):
        for x,y in product((-1,1),repeat=2):
            u=a if x<0 else b;z=lo if y<0 else hi
            ray('slot_corners',v*n+u*t+z*Z,(x*t+y*Z)/math.sqrt(2))
        for sign in (-1,1):
            for u in lin(a+.55,b-.55,19):ray('slot_walls',v*n+u*t+(lo if sign<0 else hi)*Z,sign*Z)
            for z in lin(lo+.55,hi-.55,19):ray('slot_walls',v*n+(a if sign<0 else b)*t+z*Z,sign*t)
    for u,z in product(lin(a+.5,b-.5,23),lin(lo+.5,hi-.5,23)):
        ray('slot_floor',(slot['entry']-slot['depth'])*n+u*t+z*Z,-n)
    for boss in plan['bosses']:
        axis=np.array(boss['axis']);base=np.array(boss['base']);r=boss['radius']
        for angle in lin(0,math.tau,96,endpoint=False):
            d=np.cross(Z,axis)*math.cos(angle)+Z*math.sin(angle)
            for v in lin(.15,boss['height']-.15,7):ray('boss_walls',base+v*axis+r*d,-d)
            ray('boss_ends',base+boss['height']*axis+(r-.3)*d,-axis)
    for vec in h['foot']:
        d=np.array(vec);t=np.cross(Z,d)
        for z,u in product(lin(plan['targets'][0][2]+.1,h['base']-.1,9),lin(-.5,.5,19)):
            q=c+h['stem']*(d+u*t);q[2]=z;ray('stem',q,-d)
    for name,row in stats.items():
        row['screen_mm']=.20 if name.endswith('corners') else .05
        if row['worst_mm']>row['screen_mm']:raise ValueError('Prism local mismatch: '+str(stats))
    return dict(samples=sum(x['count'] for x in stats.values()),regions=stats)


if __name__=='__main__':
    job=Path(sys.argv[1]);plan=json.loads((job/'build.json').read_text(encoding='utf8'))['plan']
    print(json.dumps(probe_prism(job,plan),indent=2))
