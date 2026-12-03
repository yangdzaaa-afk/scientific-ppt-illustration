# SPDX-License-Identifier: MIT
"""Topology, affine orientation, provenance and budgets for Cube isosurfaces."""
from collections import Counter
from dataclasses import FrozenInstanceError
from itertools import product
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from cube_data import CubeData
from spatial_geometry import Mesh
from volume_geometry import IsosurfaceMesh,SignedIsosurfaces,extract_isosurface,extract_signed_isosurfaces


def make_cube(field,*,counts=(5,5,5),origin=(.13,.23,.31),
              vectors=((.8,.1,0),(.2,.9,.15),(.1,.25,.7))):
    values=[]
    for i,j,k in product(*(range(count) for count in counts)):
        point=tuple(origin[a]+i*vectors[0][a]+j*vectors[1][a]+k*vectors[2][a]
                    for a in range(3))
        values.append(float(field((i,j,k),point)))
    return CubeData(counts,origin,vectors,tuple(values),(),('analytic test fixture','not a calculation'),
                    (), 'angstrom','0'*64,origin,vectors,'explicit test geometry')


def cross(a,b):
    return (a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0])


def sub(a,b):return tuple(x-y for x,y in zip(a,b))


def signed_lobes():
    def field(index,point):
        x,y,z=point
        return max(0,2.1-((x-2)**2+y*y+z*z))-max(0,2.1-((x+2)**2+y*y+z*z))
    return make_cube(field,counts=(11,9,9),origin=(-5,-4,-4),
                     vectors=((1,0,0),(0,1,0),(0,0,1)))


class VolumeGeometryTests(unittest.TestCase):
    def test_nonorthogonal_affine_plane_lies_on_world_plane_and_faces_point_outward(self):
        gradient=(1,2,3);level=2
        cube=make_cube(lambda index,point:sum(a*b for a,b in zip(gradient,point)),
                       counts=(5,5,5))
        original=cube.values
        mesh=extract_isosurface(cube,level)
        self.assertIsInstance(mesh,Mesh);self.assertIsInstance(mesh,IsosurfaceMesh)
        self.assertEqual(cube.values,original)
        self.assertEqual(mesh.metadata['level'],level)
        with self.assertRaises(TypeError):mesh.metadata['level']=3
        for vertex in mesh.vertices:
            self.assertAlmostEqual(sum(a*b for a,b in zip(gradient,vertex)),level,places=10)
        for face in mesh.faces:
            a,b,c=(mesh.vertices[index] for index in face)
            normal=cross(sub(b,a),sub(c,a))
            self.assertLess(sum(x*y for x,y in zip(normal,gradient)),0)
        low_inside=extract_isosurface(cube,level,high_inside=False)
        for face in low_inside.faces:
            a,b,c=(low_inside.vertices[index] for index in face)
            normal=cross(sub(b,a),sub(c,a))
            self.assertGreater(sum(x*y for x,y in zip(normal,gradient)),0)

    def test_closed_sphere_has_shared_vertices_and_two_incident_triangles_per_edge(self):
        cube=make_cube(lambda index,point:sum((coordinate-4)**2 for coordinate in index)-5.5,
                       counts=(9,9,9),origin=(-4,-4,-4),
                       vectors=((1,0,0),(0,1,0),(0,0,1)))
        mesh=extract_isosurface(cube,0,high_inside=False)
        self.assertEqual(mesh.metadata['boundary_status'],'closed_within_sampled_volume')
        self.assertEqual(mesh.metadata['boundary_edges'],0)
        self.assertEqual(len(mesh.vertices),len(set(mesh.vertices)))
        center=(0,0,0)
        for face in mesh.faces:
            a,b,c=(mesh.vertices[index] for index in face)
            normal=cross(sub(b,a),sub(c,a))
            radial=tuple(sum(point[axis] for point in (a,b,c))/3-center[axis]
                         for axis in range(3))
            self.assertGreater(sum(x*y for x,y in zip(normal,radial)),0)
        edges=Counter(tuple(sorted(edge)) for face in mesh.faces
                      for edge in ((face[0],face[1]),(face[1],face[2]),(face[2],face[0])))
        self.assertTrue(edges)
        self.assertEqual(set(edges.values()),{2})

    def test_plane_cut_by_sampled_volume_is_open_and_status_is_explicit(self):
        cube=make_cube(lambda index,point:index[0],counts=(4,4,4),origin=(0,0,0),
                       vectors=((1,0,0),(0,1,0),(0,0,1)))
        mesh=extract_isosurface(cube,1.5)
        self.assertEqual(mesh.metadata['boundary_status'],'truncated_at_volume_boundary')
        self.assertGreater(mesh.metadata['boundary_edges'],0)
        self.assertEqual(len(mesh.faces)>0,True)

    def test_budgets_empty_data_exact_ties_and_invalid_numbers_are_rejected(self):
        cube=make_cube(lambda index,point:point[0],counts=(3,3,3),origin=(0,0,0),
                       vectors=((1,0,0),(0,1,0),(0,0,1)))
        before=cube.values
        for kwargs in ({'max_faces':1},{'max_vertices':1},{'max_faces':True},
                       {'max_vertices':0},{'high_inside':1}):
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):extract_isosurface(cube,.5,**kwargs)
        with self.assertRaisesRegex(ValueError,'exact-level'):
            extract_isosurface(cube,1)
        constant=make_cube(lambda index,point:2.,counts=(2,2,2),origin=(0,0,0),
                           vectors=((1,0,0),(0,1,0),(0,0,1)))
        with self.assertRaisesRegex(ValueError,'empty'):
            extract_isosurface(constant,1)
        for level in (float('nan'),float('inf'),True):
            with self.assertRaises(ValueError):extract_isosurface(cube,level)
        with self.assertRaises(ValueError):
            make_cube(lambda index,point:float('nan'),counts=(2,2,2),origin=(0,0,0),
                      vectors=((1,0,0),(0,1,0),(0,0,1)))
        self.assertEqual(cube.values,before)

    def test_extreme_finite_scalar_range_interpolates_without_overflow_or_mutation(self):
        cube=make_cube(lambda index,point:-1e308 if index[0]==0 else 1e308,
                       counts=(2,2,2),origin=(0,0,0),
                       vectors=((1,0,0),(0,1,0),(0,0,1)))
        before=cube.values
        mesh=extract_isosurface(cube,0)
        self.assertTrue(all(abs(point[0]-.5)<1e-12 for point in mesh.vertices))
        self.assertEqual(cube.values,before)

    def test_left_handed_affine_frame_keeps_world_outward_winding(self):
        gradient=(1,2,3);level=9.25
        cube=make_cube(lambda index,point:sum(a*b for a,b in zip(gradient,point)),
                       counts=(5,5,5),origin=(1,1,2),
                       vectors=((.8,.1,0),(.2,.9,.15),(.1,.25,-.7)))
        mesh=extract_isosurface(cube,level)
        for face in mesh.faces:
            a,b,c=(mesh.vertices[index] for index in face)
            normal=cross(sub(b,a),sub(c,a))
            self.assertLess(sum(x*y for x,y in zip(normal,gradient)),0)

    def test_degenerate_singleton_axis_is_explicitly_rejected(self):
        cube=make_cube(lambda index,point:index[0]-1,
                       counts=(3,2,1),origin=(0,0,0),
                       vectors=((1,0,0),(0,1,0),(0,0,1)))
        with self.assertRaisesRegex(ValueError,'two samples'):
            extract_isosurface(cube,0)


class SignedIsosurfaceTests(unittest.TestCase):
    def test_two_closed_lobes_have_outward_normals_sign_labels_and_source(self):
        cube=signed_lobes();before=cube.values
        pair=extract_signed_isosurfaces(cube,.37)
        self.assertIsInstance(pair,SignedIsosurfaces)
        self.assertEqual(pair.magnitude,.37)
        self.assertEqual(pair.total_faces,len(pair.positive.faces)+len(pair.negative.faces))
        self.assertEqual(pair.total_vertices,len(pair.positive.vertices)+len(pair.negative.vertices))
        with self.assertRaises(FrozenInstanceError):pair.positive=pair.negative
        for mesh,sign,level,inside,center in ((pair.positive,'positive',.37,'high',(2,0,0)),
                                            (pair.negative,'negative',-.37,'low',(-2,0,0))):
            self.assertEqual(mesh.metadata['signed_region'],sign)
            self.assertEqual(mesh.metadata['level'],level)
            self.assertEqual(mesh.metadata['inside'],inside)
            self.assertEqual(mesh.metadata['source_sha256'],cube.source_sha256)
            self.assertEqual(mesh.metadata['source_name'],cube.source_name)
            self.assertEqual(mesh.metadata['scalar_unit'],cube.scalar_unit)
            self.assertEqual(mesh.metadata['boundary_status'],'closed_within_sampled_volume')
            self.assertEqual(mesh.metadata['boundary_edges'],0)
            edges=Counter(tuple(sorted(edge)) for face in mesh.faces
                          for edge in ((face[0],face[1]),(face[1],face[2]),(face[2],face[0])))
            self.assertEqual(set(edges.values()),{2})
            for face in mesh.faces:
                a,b,c=(mesh.vertices[index] for index in face)
                normal=cross(sub(b,a),sub(c,a))
                radial=tuple(sum(point[axis] for point in (a,b,c))/3-center[axis]
                             for axis in range(3))
                self.assertGreater(sum(x*y for x,y in zip(normal,radial)),0)
        self.assertEqual(cube.values,before)

    def test_combined_budgets_are_enforced_before_any_vertex_interpolation(self):
        cube=signed_lobes();pair=extract_signed_isosurfaces(cube,.37)
        self.assertLess(len(pair.positive.faces),pair.total_faces-1)
        self.assertLess(len(pair.negative.faces),pair.total_faces-1)
        for kwargs in ({'max_faces':pair.total_faces-1},
                       {'max_vertices':pair.total_vertices-1}):
            with self.subTest(kwargs=kwargs),patch('volume_geometry._crossing_point',
                       side_effect=AssertionError('interpolation happened before aggregate budget rejection')):
                with self.assertRaisesRegex(ValueError,'budget'):
                    extract_signed_isosurfaces(cube,.37,**kwargs)
        exact=extract_signed_isosurfaces(cube,.37,max_faces=pair.total_faces,
                                         max_vertices=pair.total_vertices)
        self.assertEqual(exact,pair)

    def test_signed_record_rejects_reversed_or_mismatched_members(self):
        pair=extract_signed_isosurfaces(signed_lobes(),.37)
        with self.assertRaisesRegex(ValueError,'sign or inside'):
            SignedIsosurfaces(pair.negative,pair.positive)
        with self.assertRaisesRegex(ValueError,'IsosurfaceMesh'):
            SignedIsosurfaces(None,pair.negative)
        changed=dict(pair.negative.metadata);changed['source_sha256']='1'*64
        other=IsosurfaceMesh(pair.negative.vertices,pair.negative.faces,changed)
        with self.assertRaisesRegex(ValueError,'one Cube source'):
            SignedIsosurfaces(pair.positive,other)

    def test_distinct_signed_levels_that_collapse_in_world_coordinates_are_rejected(self):
        cube=make_cube(lambda index,point:-1e308 if index[0]==0 else 1e308,
                       counts=(2,2,2),origin=(0,0,0),
                       vectors=((1,0,0),(0,1,0),(0,0,1)))
        before=cube.values
        with self.assertRaisesRegex(ValueError,'different signed levels collapse'):
            extract_signed_isosurfaces(cube,1)
        self.assertEqual(cube.values,before)

    def test_affine_planes_keep_both_sign_boundaries_and_correct_winding(self):
        gradient=(1,2,3)
        cube=make_cube(lambda index,point:sum(a*b for a,b in zip(gradient,point)),
                       counts=(5,5,5),origin=(-2,-2,2),
                       vectors=((.8,.1,0),(.2,.9,.15),(.1,.25,-.7)))
        pair=extract_signed_isosurfaces(cube,.37)
        for mesh,sign in ((pair.positive,-1),(pair.negative,1)):
            self.assertEqual(mesh.metadata['boundary_status'],'truncated_at_volume_boundary')
            for vertex in mesh.vertices:
                self.assertAlmostEqual(sum(a*b for a,b in zip(gradient,vertex)),mesh.metadata['level'],places=10)
            for face in mesh.faces:
                a,b,c=(mesh.vertices[index] for index in face)
                normal=cross(sub(b,a),sub(c,a))
                self.assertGreater(sign*sum(x*y for x,y in zip(normal,gradient)),0)

    def test_invalid_magnitude_exact_samples_and_missing_sign_are_rejected_without_input_change(self):
        cube=signed_lobes();before=cube.values
        for magnitude in (0,-.37,True,float('nan'),float('inf'),10**1000,'0.37'):
            with self.subTest(magnitude=magnitude),self.assertRaises(ValueError):
                extract_signed_isosurfaces(cube,magnitude)
        for kwargs in ({'max_faces':True},{'max_vertices':0}):
            with self.assertRaises(ValueError):extract_signed_isosurfaces(cube,.37,**kwargs)
        for tied_value in (-.37,.37):
            tied=make_cube(lambda index,point:tied_value if index[0]==0 else 1.3,
                           counts=(2,2,2),origin=(0,0,0),vectors=((1,0,0),(0,1,0),(0,0,1)))
            with self.assertRaisesRegex(ValueError,'exact-level'):
                extract_signed_isosurfaces(tied,.37)
        positive_only=make_cube(lambda index,point:index[0]+.1,
                               counts=(2,2,2),origin=(0,0,0),vectors=((1,0,0),(0,1,0),(0,0,1)))
        with patch('volume_geometry._crossing_point',side_effect=AssertionError('built first mesh')):
            with self.assertRaisesRegex(ValueError,'empty'):
                extract_signed_isosurfaces(positive_only,.37)
        self.assertEqual(cube.values,before)


if __name__=='__main__':unittest.main()
