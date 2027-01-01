"""Millimetre stock and strategy rules. Also imported by NX12 (Python 3.6)."""
from collections import defaultdict
from itertools import combinations

EPS = 0.0001


def contains(a, b):
    return all(a[i] <= b[i]+EPS and a[i+3] >= b[i+3]-EPS for i in range(3))


def sizes(b):
    return [round(b[i+3]-b[i], 5) for i in range(3)]


def center(b):
    return [round((b[i+3]+b[i])/2, 5) for i in range(3)]


def overlap(a, b):
    return all(min(a[i+3],b[i+3])-max(a[i],b[i]) > EPS for i in range(3))


def layout(bodies):
    """Select targets and a single existing box, or plan a bottom-flush block."""
    visible = [i for i,b in enumerate(bodies) if not b['hidden']]
    hidden = [i for i,b in enumerate(bodies) if b['hidden']]
    if not visible or len(hidden)>1:
        raise ValueError('Expected visible solids and at most one hidden blank')
    boxes = [b['bounds'] for b in bodies]
    if hidden:
        stock = boxes[hidden[0]]
        if not bodies[hidden[0]]['block'] or not all(contains(stock,boxes[i]) for i in visible):
            raise ValueError('Hidden body is not a unique enclosing rectangular blank')
    else:
        stock = [round((min if k<3 else max)(boxes[i][k] for i in visible)+margin,5)
                 for k,margin in enumerate((-3,-3,0,3,3,2))]
    ignored = []
    for i,j in combinations(visible,2):
        if not overlap(boxes[i],boxes[j]):
            continue
        # Reviewed nested variant pattern: a wider station and a second copy of
        # the narrower repeated part share the exact same centre and Y/Z span.
        large,small = sorted((i,j),key=lambda k:-sizes(boxes[k])[0])
        a,b = boxes[large],boxes[small]
        repeated = [k for k in visible if k not in (i,j) and not overlap(boxes[k],a)
                    and bodies[k]['signature']==bodies[small]['signature']]
        if (not hidden or ignored or len(repeated)<2 or center(a)!=center(b)
                or not contains(a,b) or sizes(a)[1:]!=sizes(b)[1:] or sizes(a)[0]<=sizes(b)[0]
                or bodies[large]['types']!=bodies[small]['types']
                or bodies[large]['volume']<=bodies[small]['volume']):
            raise ValueError('Ambiguous overlapping target bodies')
        ignored.append(small)
    ids = sorted((i for i in visible if i not in ignored),key=lambda i:boxes[i])
    if any(abs(boxes[i][2]-stock[2])>EPS for i in ids):
        raise ValueError('Stock under the part requires a second setup')
    if min(sizes(stock))<=0 or max(sizes(stock))>500 or sizes(stock)[2]>60:
        raise ValueError('Stock outside simulated tool envelope')
    return dict(target_ids=ids, targets=[boxes[i] for i in ids], excluded=[boxes[i] for i in ignored],
                stock_id=hidden[0] if hidden else None, stock=stock, origin=center(stock)[:2]+[stock[5]],
                design_mm3=sum(bodies[i]['volume'] for i in ids))


def merge_vertical_halves(faces):
    """Treat paired semicylinders from a split import as a single bore for probing.

    Require a shared axial range, centre, diameter, two common seams and full
    circular bounds. Never merge by radius alone or edit the actual CAD bodies.
    """
    pairs=defaultdict(list)
    for f in faces:
        if (f['type']!=16 or f['sense']>=0 or f['edges']!=4 or abs(f['axis'][2])<.9999999
                or len(f.get('seams',[]))!=2):continue
        b=f['bounds']
        key=(f['index'],round(f['pt'][0],5),round(f['pt'][1],5),b[2],b[5],round(f['radius'],5),tuple(f['seams']))
        pairs[key].append(f)
    replace={};omit=set()
    for (_,x,y,z0,z1,r,_),group in pairs.items():
        if len(group)!=2:continue
        bounds=[(min if i<3 else max)(f['bounds'][i] for f in group) for i in range(6)]
        if any(abs(v-w)>EPS for v,w in zip(bounds,[x-r,y-r,z0,x+r,y+r,z1])):continue
        a,b=group
        replace[a['id']]=dict(a,bounds=bounds,edges=2)
        omit.add(b['id'])
    return [replace.get(f['id'],f) for f in faces if f['id'] not in omit]


def strategy(plan, faces):
    """Classify cylinders. Full side bores must have a unique exterior opening."""
    sides = defaultdict(list)
    crowns, radii, top_holes, blends = [], [], [], []
    for f in faces:
        t,ax,b,r = f['type'],f['axis'],f['bounds'],f['radius']
        if t not in (16,17,22):
            raise ValueError('Unqualified face type: '+str(t))
        if t==22:
            continue
        k = max(range(3),key=lambda n:abs(ax[n]))
        if abs(ax[k])<0.9999999 or (t==17 and k!=2):
            raise ValueError('Inclined or lateral compound feature requires indexed planning')
        if t!=16:
            continue
        body = f['body']
        d = round(2*r,5)
        if f['sense']>0:
            if k!=2 and abs(b[5]-body[5])<EPS:
                crowns.append(f['id'])
            continue
        full = f['edges']==2 and all(abs(sizes(b)[i]-d)<EPS for i in range(3) if i!=k)
        if k==2:
            if full:
                top_holes.append(dict(diameter=d,bounds=b))
            else:
                radii.append(r)
            continue
        if not full:
            if .49<=r<=.51 and b[2]>body[2]+EPS and b[5]<body[5]-EPS:blends.append(f['id'])
            if f['edges']==2:
                raise ValueError('Partial side cylinder with unclear entry')
            continue
        if f['adjacent']!=[22,22]:
            raise ValueError('Stepped or conical side bore requires separate depth planning')
        ends = [sign for sign,idx in [(-1,k),(1,k+3)] if abs(b[idx]-body[idx])<EPS]
        if len(ends)!=1:
            raise ValueError('Side bore has no unique outside entry')
        sign = ends[0]
        pos = center(b)
        pos[k] = b[k+3 if sign>0 else k]
        axis = [0,0,0]; axis[k]=sign
        sides[k,sign,d].append(dict(id=f['id'], entry=pos, axis=axis, flip=ax[k]*sign<0, depth=sizes(b)[k]))
    steps=[]
    def mill(label,d,depth,area=None,ball=False,rest=False):
        steps.append(dict(mode=label,diameter=d,corner=d/2. if ball else 0.,
                          step=depth,area=area or [],rest=rest))
    width = min(min(sizes(b)[:2]) for b in plan['targets'])
    rough = 6 if width<50 else (12 if width<120 else 16)
    mill('ROUGH',rough,round(rough/6.,3))
    # Leave stock only on a single bottom-flush, open-sided +Z job. Smaller
    # cutters clean corners afterwards rather than re-cutting the whole blank.
    if (len(plan['targets']) == 1 and plan['stock_id'] is None and rough >= 12
            and not (sides or crowns or blends) and all(
                f['type']==22 or (f['type']==16 and abs(f['axis'][2])>.9999999) for f in faces)):
        steps[0]['allowance'] = min(.5, rough / 40.)
        mill('FINISH',rough,steps[0]['step'],rest=True)
    if crowns:
        mill('BALL',4,0.25,crowns,True)
    # Clear cylindrical pockets with a flat end mill, including flat-bottom bores.
    limit = min([2*r for r in radii]+[h['diameter']*.60 for h in top_holes]+[rough])
    if limit<1-EPS:
        raise ValueError('Smaller cutter required than the simulation catalogue supports')
    for d in (8,4,2,1):
        if d>=rough or limit>=rough:continue
        if d>limit+EPS and (d>rough/2 or d>limit*2+EPS):continue
        if d==1 and blends:
            mill('BLEND',1,0.10,rest=True)
            steps[-1]['corner']=0.4
        mill('REST',d,min(1.,d/8.),rest=True)
        if d<=limit+EPS:break
    for (k,sign,d), holes in sorted(sides.items()):
        if not 1<=d<=20 or max(h['depth'] for h in holes)>6*d:
            raise ValueError('Side bore outside simulated drill envelope')
        steps.append(dict(mode='DRILL',diameter=d,holes=holes,side='XY'[k]+('P' if sign>0 else 'N')))
    tools = {}
    for n,step in enumerate(steps,1):
        key = (step['mode']=='DRILL',step['diameter'],step.get('corner',0))
        step['number']=tools.setdefault(key,len(tools)+1)
        step['name']='%02d_%s_D%s'%(n,step.get('side',step['mode']),('%g'%step['diameter']).replace('.','P'))
    plan.update(machine='sim06_mill_5ax_fanuc_mm' if sides else 'sim01_mill_3ax_fanuc_mm',
                steps=steps,vertical_bores=top_holes)
    return plan


def cutting_settings(plan):
    """Explicit settings for new builds. Legacy plans retain their original checks."""
    plan['milling_profile'] = 1
    for step in plan['steps']:
        if step['mode'] in ('DRILL','HELIX'):continue
        finish=step['mode']=='FINISH'
        step.update(allowance=step.get('allowance',0.), rpm=9000. if finish else 8000.,
                    feed=800. if finish else 250. if step['rest'] else 1000.,
                    stepover_pct=25. if step['mode']=='BALL' else 65. if step.get('allowance') else 50.)
