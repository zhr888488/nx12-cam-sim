"""NX Python 3.6. Empty REST paths are failures, never proof of zero stock."""
import math


class EmptyRest(ValueError):
    def __init__(self, name):
        self.name=name
        super().__init__('No path after REST recovery: '+name)


def generate(setup, op, previous, mode, note):
    name=op.Name
    setup.GenerateToolPath([op])
    length=op.GetToolpathLength()
    note(name,length)
    if op.AskPathExists() and math.isfinite(length) and length>0:
        return False
    if (length!=0 or mode not in ('REST','BLEND') or previous is None or
            not previous.AskPathExists() or not 0<previous.GetToolpathLength()<math.inf):
        raise ValueError('No path: '+name)
    # Materialize the actual stock from the preceding operation, with no
    # local blank override, tolerance change or processing of later steps.
    note('empty rest path, reading input IPW',name)
    volume=op.GetInputIpw().Volume
    if not math.isfinite(volume) or volume<=0:
        raise ValueError('Invalid REST input IPW: '+name)
    note('retry same REST once',name,'incoming_mm3',volume)
    setup.GenerateToolPath([op])
    length=op.GetToolpathLength()
    note('REST retry result',name,length)
    if length==0:
        raise EmptyRest(name)
    if not op.AskPathExists() or not math.isfinite(length) or length<0:
        raise ValueError('Unusable retry path: '+name)
    return True


def bind_rest_geometry(plan, faces):
    """Stabilize face selection for the same part across fresh NX sessions."""
    if not any(s['mode'] in ('REST','BLEND') for s in plan['steps']):
        return
    by_id={f['id']:f for f in faces}
    def key(i):
        f=by_id[i]
        return [f['body'],f['type'],f['bounds'],f['sense'],f['edges'],
                round(f['radius'],6),[round(v,7) for v in f['axis']]]
    for step in plan['steps']:
        if step.get('area'):
            step['area'].sort(key=key)
            step['area_geometry']=[key(i) for i in step['area']]
        if step.get('holes'):
            step['holes'].sort(key=lambda h:(h['entry'],h['axis'],h['depth']))


def same_rest_plan(a,b):
    # NX assigns session-local face indices in enumeration order. Compare
    # the resolved geometric descriptors and the full process parameters.
    def process(plan):
        rows=[]
        for step in plan['steps']:
            row=dict(step)
            if row.get('area'):
                if len(row.get('area_geometry',[]))!=len(row['area']):
                    raise ValueError('Unresolved REST area geometry')
                row.pop('area')
            if row.get('holes'):
                row['holes']=[{k:v for k,v in h.items() if k!='id'} for h in row['holes']]
            rows.append(row)
        return rows
    return (all(a[k]==b[k] for k in ('targets','stock','origin','machine')) and
            abs(a['design_mm3']-b['design_mm3'])<.0001 and process(a)==process(b))
