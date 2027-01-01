"""Optional fine IPW screen in bounded-memory overlapping slabs. Not a tolerance proof."""
import argparse
import json
import math
from pathlib import Path
import numpy as np
from stock_compare import read_mesh,raster,dilate_one


def slabs(design,stock,pitch=0.05,cap=12000000):
    bounds=np.array([m.GetBounds() for m in (design,stock)])
    low=bounds[:,::2].min(0);span=bounds[:,1::2].max(0)-low
    if not math.isfinite(pitch) or pitch<=0 or not np.isfinite(span).all() or min(span)<=0:
        raise ValueError('Invalid sampling dimensions')
    shape=np.ceil(span/pitch).astype(int)+6
    nx,ny,nz=map(int,shape)
    layers=cap//(nx*ny)-4
    if layers<1 or nx*ny*nz>3000000000:raise ValueError('Choose a coarser pitch for this part')
    origin=low-2.5*pitch
    counts=np.zeros((2,3),dtype=np.int64);totals=np.zeros(2,dtype=np.int64)
    for z in range(0,nz,layers):
        lo=max(0,z-2);hi=min(nz,z+layers+2)
        start=origin+np.array([0.,0.,lo*pitch]);dims=(nx,ny,hi-lo)
        # A two-cell halo is necessary for two dilations, but contributes no volume.
        core=slice(z-lo,min(z+layers,nz)-lo)
        a,b=[raster(m,start,pitch,dims) for m in (stock,design)]
        for i,(source,other) in enumerate(((a,b),(b,a))):
            totals[i]+=source[core].sum(dtype=np.int64)
            for k in range(3):
                if k:other=dilate_one(other)
                counts[i,k]+=np.count_nonzero(source[core] & ~other[core])
    if min(totals)==0:raise ValueError('Empty raster')
    return dict(pitch_mm=pitch,grid_xyz=shape.tolist(),slabs=math.ceil(nz/layers),
                grid_stock_mm3=round(float(totals[0])*pitch**3,6),grid_design_mm3=round(float(totals[1])*pitch**3,6),
                excess_mm3=(counts[0]*pitch**3).round(6).tolist(),missing_mm3=(counts[1]*pitch**3).round(6).tolist(),
                meaning='Each array: raw volume, outside 1 cell, outside 2 cells. Chebyshev screening, not drawing tolerance.')


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('directory',type=Path)
    ap.add_argument('--pitch',type=float,default=.05)
    ap.add_argument('--cap',type=int,default=12000000,help='Max voxels per slab including halo, not a byte count')
    args=ap.parse_args()
    design,stock=[read_mesh(args.directory/name)[0] for name in ('target.stl','ipw.stl')]
    print(json.dumps(slabs(design,stock,args.pitch,cap=args.cap),indent=2))


if __name__=='__main__':main()
