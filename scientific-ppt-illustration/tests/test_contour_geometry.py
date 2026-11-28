# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Geometric invariants for the original band, open-wall and repeat recipes."""
import math
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from contour_geometry import (annular_sector_path,centerline_path,corrugated_profile,
                              radial_paths,ribbon_path,wave_edge_path)
from pptx_primitives import Canvas,native3d,native_scene
from pptx import Presentation


def contour_areas(path):
    contours=[];points=[];current=None
    for op,*values in path:
        if op=='M':points=[tuple(values)];current=tuple(values)
        elif op=='L':points.append(tuple(values));current=tuple(values)
        elif op=='C':
            a=current;b=values[:2];c=values[2:4];d=values[4:]
            for step in range(1,41):
                t=step/40;u=1-t
                points.append(tuple(u**3*x+3*u*u*t*y+3*u*t*t*z+t**3*w for x,y,z,w in zip(a,b,c,d)))
            current=tuple(d)
        elif op=='Z':
            contours.append(sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(points,points[1:]+points[:1]))/2)
    return contours


class ContourGeometryTests(unittest.TestCase):
    def test_straight_ribbon_has_requested_width_and_one_closed_contour(self):
        path=ribbon_path(((0,0),(50,0),(100,0)),(20,30,40))
        self.assertEqual(path[0],('M',0,10))
        self.assertEqual(sum(command[0]=='M' for command in path),1)
        self.assertEqual(path[-1],('Z',))
        end=next(command for command in path if command[0]=='L')
        self.assertEqual(end,('L',100,-20))
        self.assertAlmostEqual(abs(contour_areas(path)[0]),3000,delta=1)

    def test_full_ring_winds_hole_oppositely_and_partial_wall_has_correct_area(self):
        ring=annular_sector_path(0,0,50,30)
        areas=contour_areas(ring)
        self.assertEqual(len(areas),2)
        self.assertLess(areas[0]*areas[1],0)
        self.assertAlmostEqual(sum(areas),math.pi*(50**2-30**2),delta=3)
        half=annular_sector_path(0,0,50,30,start_deg=15,sweep_deg=180)
        self.assertEqual(len(contour_areas(half)),1)
        self.assertAlmostEqual(abs(contour_areas(half)[0]),math.pi*(50**2-30**2)/2,delta=2)
        reversed_ring=annular_sector_path(0,0,50,30,sweep_deg=-360)
        self.assertAlmostEqual(sum(contour_areas(reversed_ring)),-sum(areas),delta=.01)

    def test_radial_positions_and_profile_forward_axis_follow_orientation(self):
        unit=[('M',0,0),('L',10,0),('L',0,3),('Z',)]
        original=list(unit)
        items=radial_paths(unit,center=(100,100),count=4,radius=20)
        self.assertEqual(unit,original)
        self.assertEqual(len(items),4)
        for item in items:
            self.assertAlmostEqual(math.dist(item.center,(100,100)),20)
            nose=item.path[1][1:]
            self.assertAlmostEqual(math.dist(nose,(100,100)),30)
        tangential=radial_paths(unit,center=(0,0),count=4,radius=20,orientation='tangential')
        self.assertAlmostEqual(tangential[0].path[1][1],20)
        self.assertAlmostEqual(tangential[0].path[1][2],10)
        fixed=radial_paths(unit,center=(0,0),count=4,radius=20,orientation='fixed')
        self.assertTrue(all(item.rotation_deg==0 for item in fixed))

    def test_wave_open_edge_and_closed_outline_have_distinct_meanings(self):
        edge=wave_edge_path(240,20,2)
        self.assertEqual(len(edge),9)
        self.assertFalse(any(command[0]=='Z' for command in edge))
        outline=corrugated_profile(240,45,20,2)
        self.assertEqual(outline[-1],('Z',))
        self.assertAlmostEqual(abs(contour_areas(outline)[0]),240*45,delta=.1)
        phase=wave_edge_path(240,20,2,phase_deg=90)
        self.assertAlmostEqual(phase[0][2],20)
        # Adjacent cubics retain the same tangent at every wave knot.
        for a,b in zip(edge[1:],edge[2:]):
            end=a[-2:];outgoing=(end[0]-a[3],end[1]-a[4]);incoming=(b[1]-end[0],b[2]-end[1])
            self.assertAlmostEqual(outgoing[0]*incoming[1]-outgoing[1]*incoming[0],0,places=7)

    def test_width_radius_count_and_wave_changes_affect_actual_contours(self):
        narrow=ribbon_path(((0,0),(50,20),(100,0)),12)
        wide=ribbon_path(((0,0),(50,20),(100,0)),24)
        self.assertGreater(abs(contour_areas(wide)[0]),abs(contour_areas(narrow)[0])*1.8)
        ring=annular_sector_path(0,0,50,40)
        thicker=annular_sector_path(0,0,50,20)
        self.assertGreater(sum(contour_areas(thicker)),sum(contour_areas(ring)))
        unit=[('M',0,0),('L',10,0),('L',0,3),('Z',)]
        self.assertEqual(len(radial_paths(unit,center=(0,0),count=9,radius=25)),9)
        self.assertNotEqual(wave_edge_path(100,10,1),wave_edge_path(100,20,1))
        self.assertNotEqual(wave_edge_path(100,10,1),wave_edge_path(100,10,2))

    def test_shapes_reopen_as_native_editable_paths_with_group_scene(self):
        canvas=Canvas();parts=[]
        for item in radial_paths(centerline_path(((0,0),(20,-5),(40,0))),
                                 center=(200,200),count=5,radius=25):
            shape=canvas.path('Leaf '+str(item.index),item.path,None,'80AABB',4)
            native3d(shape,depth=8,scene=False);parts.append(shape)
        group=canvas.group('Radial set',parts);native_scene(group,camera='perspectiveFront',camera_fov_deg=45)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'native.pptx';canvas.save(path)
            restored=Presentation(path).slides[0].shapes[0]
            self.assertEqual(len(restored.shapes),5)
            self.assertEqual(restored._element.xml,group._element.xml)
            self.assertFalse(restored._element.xpath('.//p:pic'))

    def test_invalid_parameters_are_rejected_without_output(self):
        cases=[lambda:ribbon_path(((0,0),(20,0)),0),
               lambda:ribbon_path(((0,0),(0,0)),10),
               lambda:ribbon_path(((0,0),(20,0)),(10,)),
               lambda:ribbon_path(((0,0),(20,0)),10,samples_per_span=True),
               lambda:annular_sector_path(0,0,20,20),
               lambda:annular_sector_path(0,0,20,10,sweep_deg=0),
               lambda:annular_sector_path(0,0,20,10,sweep_deg=361),
               lambda:radial_paths([('M',0,0)],center=(0,0),count=0,radius=1),
               lambda:wave_edge_path(0,10,2),lambda:corrugated_profile(100,0,20,2)]
        for call in cases:
            with self.subTest(call=call),self.assertRaises(ValueError):call()


if __name__=='__main__':unittest.main()
