# -*- coding: utf-8 -*-
"""Conservative recognition of a prismatic block with rear bosses and one side recess."""
import math
from itertools import combinations, product
from planner import sizes, center, EPS


def check(ok, message):
    if not ok:
        raise ValueError('Indexed box: '+message)


def choose(diameters, limit, reach):
    for d in diameters:
        if d<=limit+EPS and reach<=min(10*d,75):
            return d
    raise ValueError('Indexed box: no suitable simulated end mill')


def recognize(records, faces):
    if len(records)!=1:return None
    cyl=[f for f in faces if f['type']==16]
    bosses=[f for f in cyl if abs(f['axis'][2])>.9999999 and f['sense']==1 and f['edges']==2]
    corners=[f for f in cyl if abs(f['axis'][2])<1e-7 and f['sense']==-1 and f['edges']==4]
    if not bosses or not corners:return None
    rec=records[0]; box=rec['bounds']; top=box[5]; base=bosses[0]['bounds'][5]
    w,h,total=sizes(box); thick=top-base
    check(not rec['hidden'] and 30<=min(w,h) and max(w,h)<=150 and 12<thick<total<=65,'envelope')
    check(all(f['type'] in (16,22) for f in faces),'unexpected surface')
    bores=[f for f in cyl if f['sense']==-1 and abs(f['axis'][2])>.9999999 and f['edges']==2]
    check(bores and len(cyl)==len(bores+bosses+corners),'unclassified cylinders')
    planes=[f for f in faces if f['type']==22]
    def plane(bounds,count):
        match=[f for f in planes if f['edges']==count and all(abs(x-y)<EPS for x,y in zip(bounds,f['bounds']))]
        check(len(match)==1,'missing or ambiguous planar face '+str(bounds))
        planes.remove(match[0]);return match[0]['id']
    main=box[:2]+[base]+box[3:]
    def flat(bounds,k,x):
        b=bounds[:];b[k]=b[k+3]=x;return b
    roof=plane(flat(main,2,top),4+len(bores))
    back=[plane(flat(main,2,base),4+len(bores+bosses))]
    v=w*h*thick
    for f in bores+bosses:
        b=f['bounds'];r=f['radius'];z=sizes(b)[2]
        check(f['adjacent']==[22,22] and r>0 and z>0 and all(abs(b[k]+sign*r-f['pt'][k%3])<EPS
              for k,sign in ((0,1),(1,1),(3,-1),(4,-1))),'incomplete circular section')
        check(all(b[k]-box[k]>=1 and box[k+3]-b[k+3]>=1 for k in (0,1)),'thin side wall')
        if f['sense']==1:
            check(b[5]==base and b[2]==box[2],'inconsistent boss levels')
            back.extend([f['id'],plane(flat(b,2,b[2]),1)])
            v+=math.pi*r*r*z
        else:
            check(b[2]==base and b[5]==top,'not a through hole')
            v-=math.pi*r*r*z
    gaps=[math.hypot(*(a['pt'][i]-b['pt'][i] for i in (0,1)))-a['radius']-b['radius']
          for a,b in combinations(bores+bosses,2)]
    check(min(gaps)>1,'intersecting or close features')
    # Determine the open side from the stock boundary, not the cylinder sense.
    k=max((0,1),key=lambda i:abs(corners[0]['axis'][i])); j=1-k
    r=corners[0]['radius']
    check(len(corners)==4 and all(abs(f['axis'][k])>.9999999 and abs(f['radius']-r)<EPS for f in corners),'corner axes/radii')
    pocket=[fn(f['bounds'][i] for f in corners) for fn,indices in ((min,range(3)),(max,range(3,6))) for i in indices]
    openings=[i for i in (k,k+3) if pocket[i]==box[i]]
    check(len(openings)==1,'side entry')
    opening=openings[0]; end=pocket[2*k+3-opening]; sign=1 if opening>=3 else -1
    depth=sizes(pocket)[k]; a,b=sizes(pocket)[j],sizes(pocket)[2]
    check(min(a,b)>2*r and 1<depth<sizes(box)[k]-1 and all(pocket[i]-main[i]>=1 and main[i+3]-pocket[i+3]>=1 for i in (j,2)),'recess margins')
    for f in bores:
        check(any(f['bounds'][i+3]+1<=pocket[i] or pocket[i+3]+1<=f['bounds'][i] for i in (0,1)),'bore crosses pocket')
    for i in (0,1,3,4):plane(flat(main,i%3,main[i]),12 if i==opening else 4)
    side=[plane(flat(pocket,k,end),8)]
    for i,t in ((j,2),(2,j)):
        for low in (i,i+3):
            wall=flat(pocket,i,pocket[low]);wall[t]+=r;wall[t+3]-=r
            side.append(plane(wall,4))
    check(not planes,'unexpected planar geometry')
    for x,y in product((j,j+3),(2,5)):
        expected=pocket[:]
        for i in (x,y):expected[2*(i%3)+3-i]=pocket[i]+(r if i<3 else -r)
        match=[f for f in corners if all(abs(u-t)<EPS for u,t in zip(expected,f['bounds']))]
        check(len(match)==1,'corner extents');side.append(match[0]['id'])
    pocket_volume=(a*b-(4-math.pi)*r*r)*depth
    check(abs(v-pocket_volume-rec['volume'])<max(.01,v*1e-6),'analytical volume mismatch')
    offsets=[4.]*6;stock=[round(x+(-4 if i<3 else 4),5) for i,x in enumerate(box)]
    steps=[];up=[0.,0.,1.];lateral=[0.,0.,0.];lateral[k]=float(sign)
    def cut(label,vec,d,step,area,flute,limit):
        n=len(steps)+1
        steps.append(dict(number=n,mode='BOX',name='%02d_%s_D%d'%(n,label,d),diameter=d,corner=0.,
                          step=float(step),area=area,rest=n>1,tolerance=.001,vec=vec,flute=float(max(flute,2*d)),limit=limit))
    cut('顶面',up,20,2,[roof],40,top)
    cut('外轮廓',up,16,5,[],math.ceil(total+10),stock[2])
    # Mill to the design back plane while +Z is active. Back milling
    # removes the remaining stock behind the holes; test continuity on final IPW.
    holes=[dict(id=f['id'],bounds=f['bounds'],entry=[round(x,5) for x in f['pt'][:2]]+[top],
                diameter=2*f['radius'],depth=thick) for f in bores]
    holes.sort(key=lambda h:h['entry'])
    reach=math.ceil(thick+8); d=choose([10,8,6,5,4],min(h['diameter'] for h in holes)-1,reach)
    check(all(h['diameter']<2*d-.1 for h in holes),'uncut bore core')
    steps.append(dict(mode='HELIX',name='03_螺旋铣孔_D%d'%d,number=3,diameter=d,flute=float(max(reach,2*d)),
                      corner=0.,vec=up,feed=250.,rpm=8000.,pitch=.6,bore_features=holes))
    boss_gap=min([math.hypot(*(f['pt'][i]-g['pt'][i] for i in (0,1)))-f['radius']-g['radius']
                  for f,g in combinations(bosses,2)]+[12.])
    reach=math.ceil(base-stock[2]+4)
    cut('背面凸台',[0.,0.,-1.],choose([12,10,8,6,4],boss_gap,reach),2,back,max(30,reach),base)
    reach=math.ceil(depth+6);d=choose([12,10,8,6,4],2*r,reach)
    cut('侧面型腔',lateral,d,2,side,max(24,reach),end)
    return dict(target_ids=[0],targets=[box],excluded=[],stock_id=None,offsets=offsets,stock=stock,
                origin=center(stock)[:2]+[stock[5]],design_mm3=rec['volume'],steps=steps,vertical_bores=holes,
                pocket=dict(bounds=pocket,radius=r,volume=pocket_volume,axis=lateral),
                bosses=[dict(bounds=f['bounds'],radius=f['radius']) for f in bosses],
                machine='sim06_mill_5ax_fanuc_mm',indexed=True,simulation_only=True)

