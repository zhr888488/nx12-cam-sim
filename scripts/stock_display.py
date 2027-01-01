"""NX12: style only the solid bound as WORKPIECE Blank; never the design."""
COLOR = 50
TRANSLUCENCY = 75


def workpiece_bodies(setup):
    groups = setup.CAMGroupCollection
    wp, = [g for g in groups if g.Name == 'WORKPIECE']
    wb = groups.CreateMillGeomBuilder(wp)
    try:
        parts = [o for group in wb.PartGeometry.GeometryList.GetContents() for o in group.GetItems()]
        blank, = [o for group in wb.BlankGeometry.GeometryList.GetContents() for o in group.GetItems()]
        if not parts or not blank.IsSolidBody or any(b.Tag == blank.Tag for b in parts):
            raise ValueError('Expected a separate CAM stock solid')
        return parts, blank
    finally:
        wb.Destroy()


def show_stock(session, part, parts, blank, pocket=None):
    import NXOpen, NXOpen.Layer, NXOpen.Facet
    if not parts or any(b.Tag == blank.Tag for b in parts):
        raise ValueError('Stock overlaps design selection')
    mod = session.DisplayManager.NewDisplayModification()
    try:
        mod.ApplyToAllFaces = True
        mod.NewColor = COLOR
        mod.NewTranslucency = TRANSLUCENCY
        mod.Apply([blank])
    finally:
        mod.Dispose()
    for b in list(parts) + [blank]:
        if part.Layers.GetState(b.Layer) == NXOpen.Layer.State.Hidden:
            # Do not unhide unrelated objects on a hidden source layer.
            part.Layers.MoveDisplayableObjects(part.Layers.WorkLayer, [b])
        if b.IsBlanked:
            b.Unblank()
    view = part.ModelingViews.WorkView
    # GetInputIpw can leave a separate opaque faceted stock for EVERY operation.
    # Hide those display objects without deleting the IPW or changing CAM geometry.
    for obj in view.AskVisibleObjects():
        if isinstance(obj, NXOpen.Facet.FacetedBody):
            obj.Blank()
    view.RenderingStyle = NXOpen.View.RenderingStyleType.ShadedWithEdges
    if pocket:
        import math
        for obj in view.AskVisibleObjects():
            if isinstance(obj,(NXOpen.DatumAxis,NXOpen.DatumPlane,NXOpen.Point,NXOpen.CartesianCoordinateSystem,NXOpen.Curve)):
                obj.Blank()
        for sk in part.Sketches:sk.Blank()
        view.WcsVisibility=False
        a,b,_=pocket['axis'];x,y,z=1.15*a-.83*b,1.15*b+.83*a,1.05
        m=NXOpen.Matrix3x3();r=math.hypot(x,y);l=math.hypot(r,z)
        m.Xx=-y/r;m.Xy=x/r;m.Xz=0.;m.Zx=x/l;m.Zy=y/l;m.Zz=z/l
        m.Yx=-z*x/(r*l);m.Yy=-z*y/(r*l);m.Yz=r/l
        view.Orient(m);view.Fit();view.SetScale(view.Scale*.84)
        return
    view.Orient(NXOpen.View.Canned.Trimetric, NXOpen.View.ScaleAdjustment.Fit)
    # The interactive CAM navigator consumes part of the batch journal viewport.
    view.SetScale(view.Scale * 0.78)


def check_stock(part, setup, uf):
    import NXOpen, NXOpen.Layer, NXOpen.Facet
    parts, blank = workpiece_bodies(setup)
    faces = list(blank.GetFaces())
    attrs = [(o.Color, uf.Obj.AskTranslucency(o.Tag)) for o in [blank] + faces]
    if len(faces) != 6 or any(pair != (COLOR, TRANSLUCENCY) for pair in attrs):
        raise ValueError('Unexpected stock color/translucency: ' + str(attrs))
    if any(b.IsBlanked or part.Layers.GetState(b.Layer) == NXOpen.Layer.State.Hidden for b in parts + [blank]):
        raise ValueError('Stock or design hidden')
    if part.ModelingViews.WorkView.RenderingStyle != NXOpen.View.RenderingStyleType.ShadedWithEdges:
        raise ValueError('Expected shaded work view with edges')
    visible = part.ModelingViews.WorkView.AskVisibleObjects()
    if any(isinstance(obj, NXOpen.Facet.FacetedBody) for obj in visible):
        raise ValueError('A visible IPW or faceted object can obscure the workpiece')
    if not {b.Tag for b in parts + [blank]}.issubset({obj.Tag for obj in visible}):
        raise ValueError('Part or stock missing in work view')
    from bounded import association
    return dict(box=association(part, parts, blank), visible_facets=0, tag=int(blank.Tag), color=COLOR, translucency=TRANSLUCENCY,
                face_count=len(faces), visible=True, shaded_edges=True)
