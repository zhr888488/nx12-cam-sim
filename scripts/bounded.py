# NX12 native associative Bounding Body, not a free block.
def bound(part,bodies,offsets):
    import NXOpen, NXOpen.Features
    cls=NXOpen.Features.ToolingBoxBuilder
    b=part.Features.ToolingFeatureCollection.CreateToolingBoxBuilder(NXOpen.Features.ToolingBox.Null)
    try:
        b.Type=cls.Types.BoundedBlock
        b.ReferenceCsysType=cls.RefCsysType.AbsoluteinDisplayedPart
        b.NonAlignedMinimumBox=False
        b.SingleOffset=len(set(offsets))==1
        b.Clearance.RightHandSide=str(offsets[0])
        for axis,v in zip(('NegativeX','NegativeY','NegativeZ','PositiveX','PositiveY','PositiveZ'),offsets):
            getattr(b,'Offset'+axis).RightHandSide=str(v)
        b.BoundedObject.ReplaceRules([part.ScRuleFactory.CreateRuleBodyDumb(bodies)],False)
        b.SetSelectedOccurrences(bodies,[])
        m=NXOpen.Matrix3x3();m.Xx=1.;m.Yy=1.;m.Zz=1.
        b.SetBoxMatrixAndPosition(m,NXOpen.Point3d(0.,0.,0.))
        b.CalculateBoxSize()
        feat=b.CommitFeature()
        if not isinstance(feat,NXOpen.Features.ToolingBox):raise ValueError('Not a ToolingBox')
        blank,=feat.GetBodies();blank.SetName('SIM_BLANK')
        return blank
    finally:b.Destroy()



def association(part, parts, blank):
    """Read back a native box by output body and actual selected design bodies."""
    import NXOpen.Features
    features=[f for f in part.Features if isinstance(f,NXOpen.Features.ToolingBox)
              and any(o.Tag==blank.Tag for o in f.GetBodies())]
    if not features:return None  # existing stock may be a plain solid
    feature,=features
    b=part.Features.ToolingFeatureCollection.CreateToolingBoxBuilder(feature)
    try:
        if b.Type!=b.Types.BoundedBlock or sorted(o.Tag for o in b.BoundedObject.GetObjects())!=sorted(o.Tag for o in parts):
            raise ValueError('Bounding body is not linked to CAM Part selection')
        offsets=[b.Clearance.Value]*6 if b.SingleOffset else [getattr(b,'Offset'+side+axis).Value
                for side in ('Negative','Positive') for axis in 'XYZ']
        return dict(feature=type(feature).__name__, offsets=offsets, linked_parts=len(parts))
    finally:b.Destroy()
