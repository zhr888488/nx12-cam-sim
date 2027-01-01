"""NX12 Python 3.6: bounded, rotated six-flat body with axial well/stem and radial features."""
import math
from planner import sizes, center


def qualify(ok,detail):
    if not ok:raise ValueError('Indexed prism: '+detail)


def dot(a,b):return sum(x*y for x,y in zip(a,b))


def recognize(records,faces):
    if len(records)!=1 or records[0]['hidden']:return None
    rec=records[0]; box=rec['bounds']; top=box[5];low=box[2]
    if any(f['type'] not in (16,22) for f in faces):return None
    horiz=[f for f in faces if f['type']==22 and abs(f['axis'][2])>.9999999]
    roof=[f for f in horiz if f['bounds'][5]==top and f['edges']==12]
    foot=[f for f in horiz if f['bounds'][2]==low and f['edges']==6]
    if len(roof)!=1 or len(foot)!=1:return None
    roof=roof[0];foot=foot[0]
    main=[f for f in horiz if f['edges']==12 and f!=roof]
    floor=[f for f in horiz if f['edges']==6 and f!=foot]
    if len(main)!=1 or len(floor)!=1:return None
    back=main[0];base=back['bounds'][2];floor=floor[0];bottom=floor['bounds'][2]
    walls=[f for f in faces if f['type']==22 and abs(f['axis'][2])<1e-7]
    hull=[f for f in walls if f['bounds'][2]==base and f['bounds'][5]==top]
    if len(hull)!=6:return None
    well=[f for f in walls if f['bounds'][2]==bottom and f['bounds'][5]==top]
    stem=[f for f in walls if f['bounds'][2]==low and f['bounds'][5]==base]
    qualify(len(well)==len(stem)==6 and low<base<bottom<top,'axial feature topology')
    qualify(max(sizes(box))<=135 and top-low<=108 and 8<top-bottom<=21.5 and base-low<=24,'envelope')
    origin=center(roof['bounds']);origin[2]=(top+base)/2
    def direction(f):
        a=f['axis'];sign=1 if dot(a,[x-y for x,y in zip(f['pt'],origin)])>0 else -1
        return [round(x*sign,11) for x in a]
    def level(f):return dot(direction(f),[x-y for x,y in zip(f['pt'],origin)])
    def regular(group):
        axes=[direction(f) for f in group];levels=[level(f) for f in group]
        qualify(max(levels)-min(levels)<.0001 and min(levels)>0,'nonconcentric flats')
        for axis in axes:
            qualify(sorted(round(dot(axis,v),6) for v in axes)==[-1,-.5,-.5,.5,.5,1],'nonregular hexagon')
        return sum(levels)/6
    a=regular(hull);b=regular(well);c=regular(stem)
    qualify(24<=a<=55 and 12<=min(b,c) and max(b,c)<a-12,'hexagon dimensions')
    cylinders=[f for f in faces if f['type']==16]
    unused=[f for f in faces if f not in hull+stem+well+[roof,back,floor,foot]+cylinders]
    floor_options=[f for f in unused if f['edges']==4 and abs(f['axis'][2])<1e-7 and any(dot(direction(f),direction(h))>.999999 for h in hull)]
    qualify(len(floor_options)==1,'side pocket bottom')
    pf=floor_options[0];axis=direction(pf);depth=round(a-level(pf),6)
    slot=[f for f in unused if f['edges']==4];remaining=[f for f in unused if f not in slot]
    qualify(len(slot)==5 and all(f['edges']<=2 for f in remaining) and 3<=depth<=10,'single side pocket')
    tangent=[-axis[1],axis[0],0.]
    def limits(normal):
        values=sorted(dot(normal,g['pt']) for g in slot if abs(dot(g['axis'],normal))>.9999999)
        qualify(len(values)==2,'nonrectangular slot')
        return values
    u0,u1=limits(tangent);z0,z1=limits([0.,0.,1.]);throat=a+dot(axis,origin)
    qualify(min(u1-u0,z1-z0)>12 and z0>base+1 and z1<top-1 and
            max(abs(x-dot(tangent,origin)) for x in (u0,u1))<a/math.sqrt(3)-1 and
            a-depth>max(b,c)*2/math.sqrt(3)+1,'recess margins')
    qualify(all(abs(sizes(g['bounds'])[2]-(z1-z0))<.0001 for g in slot if abs(g['axis'][2])<.001),'slot levels')
    volume=2*math.sqrt(3)*(a*a*(top-base)+c*c*(base-low)-b*b*(top-bottom))-(u1-u0)*(z1-z0)*depth
    bore=[];boss=[]
    for f in cylinders:
        qualify(abs(f['axis'][2])<1e-7 and f['edges']==2 and f['adjacent']==[22,22],'unqualified side cylinder')
        vec=direction(f);r=f['radius']
        qualify(any(dot(direction(h),vec)>.999999 for h in hull),'nonradial side cylinder')
        sideways=[-vec[1],vec[0],0.];offset=dot(sideways,[x-y for x,y in zip(f['pt'],origin)])
        qualify(abs(offset)+r<a/math.sqrt(3)-1 and base+1<f['pt'][2]-r and f['pt'][2]+r<top-1
                and dot(vec,axis)<.999999,'side feature margins')
        if f['sense']<0:
            qualify(len(f['rings'])==2,'incomplete bore')
            outer,inner=sorted([g['center'] for g in f['rings']],key=lambda x:-dot(x,vec))
            length=dot(vec,[x-y for x,y in zip(outer,inner)])
            qualify(10<=r<=23 and 1<length<=18,'bore dimensions')
            volume-=math.pi*r*r*length
            bore.append(dict(id=f['id'],axis=vec,diameter=2*r,entry=outer,depth=length))
        else:
            caps=[g for g in remaining if dot(direction(g),vec)>.999999 and level(g)>a+.0001]
            qualify(len(caps)==1 and 5<=r<=25,'boss cap')
            height=level(caps[0])-a
            qualify(1<height<=16,'boss height')
            point=[origin[i]+vec[i]*a+sideways[i]*offset for i in range(3)];point[2]=f['pt'][2]
            boss.append(dict(id=f['id'],axis=vec,radius=r,base=point,height=height))
            volume+=math.pi*r*r*height
    qualify(len(boss)==len(bore)==2 and len(remaining)==4,'unsupported radial feature set')
    for h in bore:
        match=[g for g in boss if dot(g['axis'],h['axis'])>.999999]
        qualify(len(match)<=1,'overlapping boss pair')
        height=match[0]['height'] if match else 0.
        if match:
            g=match[0];offset=[x-y-height*v for x,y,v in zip(h['entry'],g['base'],g['axis'])]
            qualify(dot(offset,offset)<1e-7 and g['radius']>h['diameter']/2+1,'not a coaxial recess')
        qualify(abs(dot(h['entry'],h['axis'])-dot(origin,h['axis'])-a-height)<.0001,'unsupported bore opening')
    qualify(abs(volume-rec['volume'])<max(.01,volume*1e-6),'analytical volume mismatch')
    stock=[round(x+(-3 if i<3 else 3),5) for i,x in enumerate(box)]
    steps=[];up=[0.,0.,1.];down=[0.,0.,-1.]
    tools={}
    def cut(label,vec,d,step,group,flute,mode='PRISM'):
        n=len(steps)+1
        flute=float(max(flute,2*d,12.))
        qualify(flute<=15*d and flute<=120,'simulated cutter reach')
        number=tools.setdefault((d,flute),len(tools)+1)
        steps.append(dict(number=number,mode=mode,name='%02d_%s_D%s'%(n,label,('%g'%d).replace('.','P')),diameter=d,corner=0.,
                          step=float(step),area=[f['id'] for f in group],rest=n>1,tolerance=.001,vec=vec,flute=flute))
    cut('顶面',up,20,3,[roof],40)
    cut('主轮廓',up,16,4,[],math.ceil(top-low+8))
    cut('背面凸台',down,12,3,[],math.ceil(top-low+8))
    cut('六角清角',up,2,.5,well+[floor],24)
    for f in sorted(hull,key=lambda x:math.atan2(*direction(x)[1::-1])):
        vec=direction(f);angle=round(math.degrees(math.atan2(vec[1],vec[0])))%360
        group=[g for g in remaining+cylinders if dot(vec,direction(g))>.999999]
        if not group and dot(vec,axis)<.999999:continue
        if dot(vec,axis)>.999999:group=slot
        cut('分度%03d'%angle,vec,10,2,[f]+group,48)
    cut('侧腔清根',axis,3,.7,slot,15)
    steps[-1]['entry_level']=a+dot(axis,origin)
    cut('侧腔清角',axis,.8,.2,slot,12)
    steps[-1]['entry_level']=a+dot(axis,origin)
    return dict(target_ids=[0],targets=[box],excluded=[],stock_id=None,offsets=[3.]*6,stock=stock,
                origin=center(stock)[:2]+[stock[5]],design_mm3=rec['volume'],steps=steps,vertical_bores=[],
                side_slot=dict(axis=axis,depth=depth,entry=throat,u=[u0,u1],z=[z0,z1]),
                hexagon=dict(center=origin,top=top,base=base,well_floor=bottom,apothem=a,well=b,stem=c,
                             flats=[direction(g) for g in hull],walls=[direction(g) for g in well],foot=[direction(g) for g in stem]),
                bosses=boss,milled_bores=bore,
                machine='sim06_mill_5ax_fanuc_mm',indexed=True,simulation_only=True,prism=True)


