"""Geometry-only checks, with synthetic closed boxes, independent of the NX SDK."""
import sys
import unittest
from pathlib import Path
from vtkmodules.vtkFiltersSources import vtkCubeSource
from vtkmodules.vtkFiltersCore import vtkTriangleFilter, vtkCleanPolyData

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from fine_compare import slabs
from stock_compare import seam_audit, surface_distance, triangles, face_samples
import numpy as np


def cube(offset):
    box=vtkCubeSource()
    box.SetBounds(0,2,0,2,offset,2+offset)
    clean=vtkCleanPolyData()
    clean.SetInputConnection(box.GetOutputPort())
    tri=vtkTriangleFilter()
    tri.SetInputConnection(clean.GetOutputPort())
    tri.Update()
    return tri.GetOutput()


class MeshTests(unittest.TestCase):
    def test_identical_mesh(self):
        a=cube(0)
        self.assertEqual(seam_audit(a)['oriented_unmatched'],0)
        self.assertEqual(surface_distance(a,a)['max_mm'],0)
        r=slabs(a,a,pitch=.1)
        self.assertEqual(r['grid_design_mm3'],8.)
        self.assertEqual(r['missing_mm3'],[0,0,0])
        self.assertEqual(r['excess_mm3'],[0,0,0])

    def test_slicing_cannot_hide_equal_and_opposite_errors(self):
        a,b=cube(0),cube(.3)
        self.assertAlmostEqual(surface_distance(a,b)['max_mm'],.3,places=5)
        one=slabs(a,b,pitch=.1)
        many=slabs(a,b,pitch=.1,cap=4100)
        self.assertGreater(many['slabs'],1)
        self.assertEqual(one['slabs'],1)
        for key in ['excess_mm3','missing_mm3']:
            self.assertEqual(one[key],[1.2,.8,.4])
            self.assertEqual(many[key],one[key])

    def test_extra_surface_samples_repeatable_and_bounded(self):
        a,b=cube(0),cube(.3)
        sparse=surface_distance(a,b);dense=surface_distance(a,b,True)
        self.assertEqual(dense['samples']-sparse['samples'],96)
        self.assertGreaterEqual(dense['max_mm'],sparse['max_mm'])
        args=triangles(a)
        points=face_samples(*args,budget=37)
        self.assertEqual(points.shape,(37,3));np.testing.assert_array_equal(points,face_samples(*args,budget=37))
        self.assertTrue(np.all(np.isclose(np.abs(points-1),1).any(axis=1)))
        with self.assertRaises(ValueError):face_samples(*args,budget=0)

    def test_limits(self):
        a=cube(0)
        for pitch in (0,-1,float('nan'),1e-5):
            with self.assertRaises(ValueError):slabs(a,a,pitch)


if __name__=='__main__':unittest.main()
