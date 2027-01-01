"""Bounded 3+2 indexing for horizontal features. No simultaneous five-axis cuts."""
import math
from collections import defaultdict


def dot(a,b):return sum(x*y for x,y in zip(a,b))


def station_plan(plan,faces):
    if len(plan['targets'])!=1:raise ValueError('Indexed strategy needs one part')
    part=plan['targets'][0];centre=[(part[i]+part[i+3])/2 for i in range(3)]
    if max(part[i+3]-part[i] for i in range(3))>75:raise ValueError('Beyond indexed simulation envelope')
    directions={}; holes=defaultdict(list); z_bores=[]; milled=[]; seen=set()
    for f in faces:
        t,axis,r=f['type'],f['axis'],f['radius']
        if t==22:continue
        if t not in (16,17):raise ValueError('Unqualified indexed surface')
        if abs(axis[2])>.999999:
            if t==16 and f['sense']<0 and f['edges']==2:
                z_bores.append(dict(diameter=round(r*2,5),bounds=f['bounds']))
            continue
        if abs(axis[2])>1e-7:raise ValueError('Oblique Z axis requires another fixture')
        a=tuple(round(x,11) for x in axis)
        if t==17 or f['sense']>0:continue
        for sign in (1,-1):
            vec=tuple(x*sign for x in a)
            directions[round(math.degrees(math.atan2(vec[1],vec[0]))%360,5)%360]=vec
        # A pair of tangent half cylinders from a split Parasolid can describe one bore.
        if not f['rings']:continue
        rings=f['rings'];pt=f['pt'];d=round(2*r,5)
        if len(rings)!=2:raise ValueError('Incomplete indexed cylinder')
        key=tuple(round(v,4) for v in pt)+(d,)
        if key in seen:continue
        seen.add(key)
        def radius(q):return sum((x-y)**2 for x,y in zip(q,centre))
        outer,inner=sorted(rings,key=lambda ring:-radius(ring['center']))
        if abs(radius(outer['center'])-radius(inner['center']))<.001:
            raise ValueError('Ambiguous indexed entry')
        diff=[x-y for x,y in zip(outer['center'],inner['center'])]
        length=abs(dot(diff,axis))
        sign=1 if dot(diff,axis)>0 else -1
        wall=dict(id=f['id'],entry=[round(x,5) for x in outer['center']],axis=[sign*x for x in a],
                  flip=sign<0,depth=round(length,5),diameter=d)
        if length<0.05 or length>6*d:raise ValueError('Unsupported bore depth')
        if inner['type']==17:
            if abs(inner['angle']-59)>0.01 or outer['type'] not in (17,22):
                raise ValueError('Only 118 degree drill points supported')
            wall['point']=118
            # For point-bottom features NX infers entry from the cone, not the face axis.
            wall['flip']=False
        if d<=8 and (inner['type']==17 or inner['edges']>1):
            holes[tuple(wall['axis']),d].append(wall)
        else:milled.append(wall)
    if not 2<=len(directions)<=8:raise ValueError('Missing or excessive indexed directions')
    # Include matching horizontal planar stations, even when a rectangular
    # side pocket has no concave cylinder. Do not infer a full polar array.
    for f in faces:
        if f['type']!=22 or abs(f['axis'][2])>1e-7:continue
        a=tuple(round(x,11) for x in f['axis'])
        angle=round(math.degrees(math.atan2(a[1],a[0]))%360,5)%360
        if angle%60!=0:continue
        directions.setdefault(angle,a)
        directions.setdefault((angle+180)%360,tuple(-x for x in a))
    if len(directions)>8:raise ValueError('Too many indexed stations')
    # Traverse three alternating facets, then the opposing orientations.
    order={angle:n for n,angle in enumerate((0,120,240,180,300,60,90,270))}
    steps=[dict(name='01_ROUGH_D6',mode='ROUGH',number=1,diameter=6,corner=0.,area=[],step=1.,rest=False)]
    for angle in sorted(directions,key=lambda x:(order.get(x,8),x)):
        vec=directions[angle]
        steps.append(dict(name='%02d_IDX_%03d_D4'%(len(steps)+1,round(angle)),mode='INDEX',number=2,
                          diameter=4,corner=0.,area=[],step=.5,rest=True,vec=list(vec)))
    tools={}
    for (axis,d),group in sorted(holes.items()):
        steps.append(dict(mode='DRILL',name='%02d_BORE_D%s'%(len(steps)+1,('%g'%d).replace('.','P')),
                          diameter=d,holes=group,number=tools.setdefault(d,3+len(tools)),partial=True))
    plan.update(machine='sim06_mill_5ax_fanuc_mm',steps=steps,vertical_bores=z_bores,milled_bores=milled,indexed=True)
    return plan

