# SPDX-License-Identifier: MIT
"""Transport-frame and shared-vertex sweep geometry invariants."""
from collections import Counter
from math import cos, dist, pi, sin, sqrt
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from audit_pptx import audit
from pptx import Presentation
from pptx_primitives import Canvas
from spatial_geometry import Camera, draw_mesh, transform_points
from sweep_geometry import sweep_tube, transport_frames


def dot(a,b):
    return sum(x*y for x,y in zip(a,b))


def cross(a,b):
    return a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]


class SweepGeometryTests(unittest.TestCase):
    def test_parallel_transport_keeps_frames_continuous_at_inflection(self):
        path=tuple((index*2,sin(index*pi/12)*3,cos(index*pi/16)) for index in range(25))
        frames=transport_frames(path,initial_normal=(0,1,0))
        for frame in frames:
            self.assertAlmostEqual(dot(frame.normal,frame.normal),1)
            self.assertAlmostEqual(dot(frame.binormal,frame.binormal),1)
            self.assertAlmostEqual(dot(frame.tangent,frame.normal),0,places=12)
            self.assertAlmostEqual(dot(frame.tangent,frame.binormal),0,places=12)
            for value,expected in zip(cross(frame.normal,frame.binormal),frame.tangent):
                self.assertAlmostEqual(value,expected,places=12)
        self.assertTrue(all(dot(a.normal,b.normal)>.98 for a,b in zip(frames,frames[1:])))
        self.assertEqual(frames[0].fraction,0);self.assertEqual(frames[-1].fraction,1)

    def test_port_radii_and_variable_taper_are_preserved(self):
        path=((0,0,0),(0,10,0),(0,25,0))
        mesh=sweep_tube(path,radius=(2,3,4),taper=(1,.5),segments=12,caps=False)
        self.assertEqual(len(mesh.vertices),36)
        for index,(center,radius) in enumerate(zip(path,(2,2.4,2))):
            ring=mesh.vertices[index*12:(index+1)*12]
            self.assertTrue(all(abs(dist(point,center)-radius)<1e-10 for point in ring))
            self.assertTrue(all(abs(point[1]-center[1])<1e-10 for point in ring))
        functional=sweep_tube(path,radius=lambda t:2+2*t,segments=12)
        self.assertTrue(all(abs(dist(point,path[-1])-4)<1e-10 for point in functional.vertices[24:36]))

    def test_closed_caps_share_side_vertices_and_have_opposite_directed_edges(self):
        mesh=sweep_tube(((0,0,0),(0,10,0),(3,20,0)),2,segments=8)
        counts=Counter();directions=Counter()
        for face in mesh.faces:
            for a,b in zip(face,face[1:]+face[:1]):
                counts[tuple(sorted((a,b)))]+=1;directions[(a,b)]+=1
        self.assertTrue(all(value==2 for value in counts.values()))
        self.assertTrue(all(value==directions[(b,a)] for (a,b),value in directions.items()))
        self.assertEqual(len(mesh.vertices),3*8+2)
        self.assertEqual(len(mesh.faces),2*8*2+2*8)
        open_mesh=sweep_tube(((0,0,0),(0,10,0)),2,segments=8,caps=False)
        open_edges=Counter(tuple(sorted((a,b))) for face in open_mesh.faces for a,b in zip(face,face[1:]+face[:1]))
        self.assertEqual(sum(value==1 for value in open_edges.values()),16)

    def test_reversing_open_path_preserves_a_closed_outward_mesh(self):
        path=((0,0,0),(0,10,0),(3,20,0))
        forward=sweep_tube(path,2,segments=8)
        reverse=sweep_tube(tuple(reversed(path)),2,segments=8)
        for mesh in (forward,reverse):
            volume=0
            for a,b,c in mesh.faces:
                volume+=dot(mesh.vertices[a],cross(mesh.vertices[b],mesh.vertices[c]))/6
            self.assertGreater(volume,0)
        self.assertEqual(len(forward.vertices),len(reverse.vertices))
        self.assertEqual(len(forward.faces),len(reverse.faces))

    def test_twist_rotates_custom_section_and_winding_is_normalized(self):
        section=((-2,-1),(2,-1),(2,1),(-2,1))
        path=((0,0,0),(0,10,0),(0,20,0))
        mesh=sweep_tube(path,1,section=section,twist=90,initial_normal=(1,0,0))
        frames=transport_frames(path,initial_normal=(1,0,0),twist=90)
        self.assertAlmostEqual(frames[-1].normal[0],0,places=10)
        self.assertAlmostEqual(frames[-1].normal[2],-1,places=10)
        for actual,expected in zip(mesh.vertices[8],(1,20,2)):
            self.assertAlmostEqual(actual,expected,places=10)
        reversed_section=(section[0],*reversed(section[1:]))
        self.assertEqual(sweep_tube(path,1,section=reversed_section,twist=90,initial_normal=(1,0,0)),mesh)

    def test_rotating_path_and_reference_normal_rotates_mesh_without_frame_flips(self):
        path=((0,0,0),(0,10,0),(2,20,1),(5,30,3))
        original=sweep_tube(path,1,segments=10,initial_normal=(1,0,0))
        rotated_path=transform_points(path,rotation=(25,40,15))
        rotated_normal=transform_points(((1,0,0),),rotation=(25,40,15))[0]
        rotated=sweep_tube(rotated_path,1,segments=10,initial_normal=rotated_normal)
        expected=transform_points(original.vertices,rotation=(25,40,15))
        self.assertEqual(rotated.faces,original.faces)
        self.assertTrue(all(dist(a,b)<1e-9 for a,b in zip(rotated.vertices,expected)))

    def test_native_projection_save_reopen_and_shape_budget(self):
        mesh=sweep_tube(((0,0,0),(0,30,0),(12,50,8),(30,55,12)),4,segments=12)
        canvas=Canvas(600,400)
        group=draw_mesh(canvas,'Swept electrode lead',mesh,Camera(origin=(220,280),scale=3))
        self.assertEqual(group.name,'Swept electrode lead')
        with tempfile.TemporaryDirectory() as directory:
            output=Path(directory)/'sweep.pptx';canvas.save(output)
            self.assertEqual(len(Presentation(output).slides[0].shapes[0].shapes),len(group.shapes))
            report=audit(output,require_native=True)
            self.assertEqual(report['errors'],[]);self.assertEqual(report['media_files'],[])
        canvas=Canvas()
        with self.assertRaisesRegex(ValueError,'shape budget'):
            draw_mesh(canvas,'Too many',mesh,Camera(),max_shapes=1)
        self.assertEqual(len(canvas.slide.shapes),0)

    def test_degenerate_reversed_closed_nonfinite_and_overbudget_sweeps_are_rejected(self):
        for path in (((0,0,0),(0,0,0)),((0,0,0),(0,10,0),(0,0,0)),
                     ((0,0,0),(0,10,0),(.01,.01,0)),((0,0,0),(0,float('nan'),0)),
                     ((-1e308,0,0),(1e308,0,0))):
            with self.subTest(path=path),self.assertRaises(ValueError):sweep_tube(path)
        path=((0,0,0),(0,10,0))
        for options in ({'radius':0},{'radius':-1},{'radius':float('nan')},{'radius':(1,2,3)},
                        {'initial_normal':(0,1,0)},{'twist':float('inf')},{'taper':(1,0)},
                        {'segments':True},{'max_faces':1},{'max_points':1},{'caps':'yes'},
                        {'section':((0,0),(1,0),(1,1),(0,1))},
                        {'section':((-2,-1),(2,-1),(0,0),(2,1),(-2,1))}):
            with self.subTest(options=options),self.assertRaises(ValueError):sweep_tube(path,**options)
        with self.assertRaisesRegex(ValueError,'refine'):
            sweep_tube(((0,0,0),(0,1,0)),2,section=((-2,-1),(2,-1),(2,1),(-2,1)),twist=180)
        with self.assertRaisesRegex(ValueError,'folded'):
            sweep_tube(((0,0,0),(0,1,0),(1,1,0)),10)
        star=tuple((cos(4*pi*index/5),sin(4*pi*index/5)) for index in range(5))
        with self.assertRaisesRegex(ValueError,'convex'):
            sweep_tube(path,section=star)

    def test_infinite_input_iterators_stop_after_budget_plus_one(self):
        def endless(value,counter):
            while True:
                counter.append(1)
                yield value
        counter=[]
        with self.assertRaisesRegex(ValueError,'budget'):
            sweep_tube(endless((0,0,0),counter),max_points=5)
        self.assertEqual(len(counter),6)
        counter=[]
        with self.assertRaisesRegex(ValueError,'budget'):
            sweep_tube(((0,0,0),(0,10,0)),section=endless((1,0),counter))
        self.assertEqual(len(counter),257)
        counter=[]
        with self.assertRaisesRegex(ValueError,'budget'):
            sweep_tube(((0,0,0),(0,10,0)),radius=endless(1,counter))
        self.assertEqual(len(counter),3)
        counter=[]
        with self.assertRaisesRegex(ValueError,'budget'):
            transport_frames(((0,0,0),(0,10,0)),initial_normal=endless(1,counter))
        self.assertEqual(len(counter),4)
        counter=[]
        with self.assertRaisesRegex(ValueError,'budget'):
            sweep_tube((endless(1,counter),(0,10,0)))
        self.assertEqual(len(counter),4)


if __name__=='__main__':unittest.main()
