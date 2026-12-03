# SPDX-License-Identifier: MIT
"""Geometry, visibility and editable-file invariants for the bounded renderer."""
from collections import Counter
from itertools import repeat
from math import hypot, isfinite
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from audit_pptx import audit
from pptx import Presentation
from pptx_primitives import Canvas, U
from spatial_geometry import (Camera, Mesh, MeshLayer, draw_mesh, draw_mesh_scene,
                              loft_sections, revolve_profile, transform_points)


class SpatialGeometryTests(unittest.TestCase):
    @staticmethod
    def stacked_triangles(depths):
        vertices=tuple(point for depth in depths for point in
                       ((0,0,depth),(30,0,depth),(0,30,depth)))
        return Mesh(vertices,tuple((3*index,3*index+1,3*index+2) for index in range(len(depths))))

    def test_scene_interleaves_faces_from_multiple_layers_and_roundtrips(self):
        canvas=Canvas(600,400)
        layers=(MeshLayer('Positive',self.stacked_triangles((0,20)),'#B35D49'),
                MeshLayer('Negative',self.stacked_triangles((10,30)),'4D7B9C'))
        group=draw_mesh_scene(canvas,'Signed surface',layers,
                              Camera(azimuth=0,elevation=0,origin=(100,150)),max_shapes=5)
        expected=['Signed surface / Positive / face 0','Signed surface / Negative / face 0',
                  'Signed surface / Positive / face 1','Signed surface / Negative / face 1']
        self.assertEqual([shape.name for shape in group.shapes],expected)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'scene.pptx';canvas.save(path)
            restored=Presentation(path).slides[0].shapes[0]
            self.assertEqual([shape.name for shape in restored.shapes],expected)
            report=audit(path,require_native=True)
            self.assertEqual(report['errors'],[])
            self.assertEqual(report['warnings'],[])
            self.assertEqual(report['media_files'],[])

    def test_scene_culls_backfaces_and_clips_with_one_shared_camera(self):
        front=self.stacked_triangles((0,))
        back=Mesh(front.vertices,((0,2,1),))
        c=Canvas();camera=Camera(azimuth=0,elevation=0,origin=(100,150))
        group=draw_mesh_scene(c,'Front only',(MeshLayer('front',front),MeshLayer('back',back)),camera)
        self.assertEqual(len(group.shapes),1)
        crossing=Mesh(((-1,-1,0),(1,-1,0),(0,1,11)),((0,1,2),))
        group=draw_mesh_scene(c,'Clipped',(MeshLayer('crossing',crossing),),
                             Camera('perspective',azimuth=0,elevation=0,
                                    origin=(100,150),focal_distance=10,near=1),
                             cull_backfaces=False)
        self.assertEqual(len(group.shapes[0]._element.xpath('.//a:path/a:lnTo')),3)

    def test_scene_rejects_budgets_invalid_layers_and_unbounded_input_before_drawing(self):
        layer=MeshLayer('A',self.stacked_triangles((0,10)))
        valid=(layer,MeshLayer('B',layer.mesh,'557799'))
        cases=((valid,{'max_shapes':4}),(valid,{'max_layers':1}),(valid,{'max_faces':3}),
               (repeat(layer),{'max_layers':2}),((layer,layer),{}),((None,),{}),
               ((),{}),(valid,{'max_shapes':True}),(valid,{'ambient':float('nan')}),
               (valid,{'light':(0,0,0)}),(valid,{'light':repeat(1)}),
               (valid,{'seam_width':.6}))
        for layers,kwargs in cases:
            with self.subTest(kwargs=kwargs):
                c=Canvas();prior=c.rect('Existing',10,10,20,20,'123456');before=c.slide._element.xml
                with self.assertRaises(ValueError):
                    draw_mesh_scene(c,'invalid',layers,Camera(),**kwargs)
                self.assertEqual(c.slide._element.xml,before)
                self.assertIs(c.slide.shapes[0]._element,prior._element)
        for args in (('',layer.mesh,'112233'),('A',None,'112233'),('A',layer.mesh,'##112233'),
                     ('A\x01',layer.mesh,'112233')):
            with self.assertRaises(ValueError):MeshLayer(*args)

    def test_scene_display_overflow_and_path_collapse_preflight_leave_canvas_unchanged(self):
        mesh=self.stacked_triangles((0,))
        for camera in (Camera(azimuth=0,elevation=0,origin=(1e308,100)),
                       Camera(azimuth=0,elevation=0,scale=1e-5),
                       Camera(azimuth=0,elevation=0,scale=1e307)):
            c=Canvas();c.rect('Existing',10,10,20,20,'123456');before=c.slide._element.xml
            with self.assertRaises(ValueError):
                draw_mesh_scene(c,'invalid',(MeshLayer('A',mesh),),camera)
            self.assertEqual(c.slide._element.xml,before)

    def test_scene_drawing_or_grouping_failure_rolls_back_only_new_elements(self):
        for operation in ('path','group'):
            c=Canvas();prior=c.rect('Existing',10,10,20,20,'123456');before=c.slide._element.xml
            original=getattr(c,operation);calls=0
            def failing(*args,**kwargs):
                nonlocal calls
                result=original(*args,**kwargs);calls+=1
                if operation=='group' or calls==2:raise RuntimeError('injected scene failure')
                return result
            with patch.object(c,operation,side_effect=failing),self.assertRaises(RuntimeError):
                draw_mesh_scene(c,'Scene',(MeshLayer('A',self.stacked_triangles((0,10))),),
                                Camera(azimuth=0,elevation=0,origin=(100,150)))
            self.assertEqual(c.slide._element.xml,before)
            self.assertIs(c.slide.shapes[0]._element,prior._element)

    def test_camera_shared_projection_and_near_clipping(self):
        camera = Camera(azimuth=0, elevation=0, origin=(100, 200), scale=2)
        self.assertEqual(camera.project((3, 4, 5)), (106, 192, 5))
        perspective = Camera('perspective', azimuth=0, elevation=0, focal_distance=100, near=2)
        self.assertEqual(perspective.project((10, 0, 0)), (10, 0, 0))
        self.assertEqual(perspective.project((10, 0, 50)), (20, 0, 50))
        self.assertIsNone(perspective.project((10, 0, 98)))
        self.assertIsNone(perspective.project((10, 0, 110)))

    def test_rotation_uses_requested_pivot_and_preserves_distance(self):
        points=((1,1,0),(2,1,0),(1,1,2))
        transformed=transform_points(points,pivot=(1,1,0),rotation=(0,0,90))
        self.assertEqual(points[0],transformed[0])
        self.assertAlmostEqual(transformed[1][0],1)
        self.assertAlmostEqual(transformed[1][1],2)
        self.assertEqual(transformed[2],(1,1,2))
        mirrored=transform_points(points,pivot=(1,1,0),scale=(-2,1,1),translation=(3,0,0))
        self.assertEqual(mirrored[1],(2,1,0))

    def test_revolve_is_closed_and_consistently_wound_with_axis_tips(self):
        mesh=revolve_profile(((0,0),(3,2),(2,5),(0,6)),segments=12)
        edges=Counter()
        directed=Counter()
        for face in mesh.faces:
            for a,b in zip(face,face[1:]+face[:1]):
                edges[tuple(sorted((a,b)))]+=1; directed[(a,b)]+=1
        self.assertTrue(all(count==2 for count in edges.values()))
        self.assertTrue(all(count==directed[(b,a)] for (a,b),count in directed.items()))
        self.assertAlmostEqual(max(hypot(x,z) for x,y,z in mesh.vertices),3)
        self.assertEqual((min(v[1] for v in mesh.vertices),max(v[1] for v in mesh.vertices)),(0,6))

    def test_loft_preserves_section_coordinates_and_has_closed_caps(self):
        sections=(((0,0,0),(2,0,0),(2,0,2),(0,0,2)),
                  ((.3,4,.3),(1.7,4,.3),(1.7,4,1.7),(.3,4,1.7)))
        mesh=loft_sections(sections,caps=True)
        self.assertEqual(mesh.vertices[:8],tuple(point for ring in sections for point in ring))
        edges=Counter(tuple(sorted((a,b))) for face in mesh.faces for a,b in zip(face,face[1:]+face[:1]))
        self.assertTrue(all(count==2 for count in edges.values()))
        self.assertEqual(len(mesh.faces),16)
        two_dimensional=tuple(tuple((x,z) for x,y,z in ring) for ring in sections)
        lifted=loft_sections(two_dimensional,heights=(0,4),caps=True)
        self.assertEqual(lifted,mesh)
        with self.assertRaisesRegex(ValueError,'heights'):
            loft_sections(two_dimensional)

    def test_draw_mesh_is_native_semantic_group_after_save_reopen(self):
        canvas=Canvas(600,400)
        mesh=revolve_profile(((40,0),(55,50),(25,130)),segments=16)
        group=draw_mesh(canvas,'Variable vessel profile',mesh,
                        Camera(origin=(300,280),scale=1.2),fill='94B3BF')
        self.assertEqual(group.name,'Variable vessel profile')
        self.assertLess(len(group.shapes),len(mesh.faces))
        self.assertTrue(all(' / face ' in shape.name for shape in group.shapes))
        with tempfile.TemporaryDirectory() as directory:
            output=Path(directory)/'mesh.pptx';canvas.save(output)
            restored=Presentation(output).slides[0].shapes[0]
            self.assertEqual(len(restored.shapes),len(group.shapes))
            report=audit(output,require_native=True)
            self.assertEqual(report['errors'],[])
            self.assertEqual(report['media_files'],[])

    def test_polygon_crossing_near_plane_is_trimmed_before_projection(self):
        mesh=Mesh(((-1,-1,0),(1,-1,0),(0,1,11)),((0,1,2),))
        canvas=Canvas()
        group=draw_mesh(canvas,'Clipped triangle',mesh,
                        Camera('perspective',azimuth=0,elevation=0,focal_distance=10,near=1),
                        cull_backfaces=False)
        shape=group.shapes[0]
        self.assertTrue(all(isfinite(value) for value in (shape.left,shape.top,shape.width,shape.height)))
        path=shape._element.xpath('.//a:path')[0]
        self.assertEqual(len(path.findall('{http://schemas.openxmlformats.org/drawingml/2006/main}lnTo')),3)

    def test_opaque_face_seams_use_bounded_same_color_outline_and_can_be_disabled(self):
        mesh=Mesh(((0,0,0),(100,0,0),(0,100,0)),((0,1,2),))
        canvas=Canvas()
        camera=Camera(azimuth=0,elevation=0,origin=(100,200))
        enabled=draw_mesh(canvas,'Opaque seams',mesh,camera)
        disabled=draw_mesh(canvas,'No seam treatment',mesh,camera,seam_width=0)
        original_path=enabled.shapes[0]._element.xpath('.//a:custGeom')[0]
        disabled_path=disabled.shapes[0]._element.xpath('.//a:custGeom')[0]
        self.assertEqual(original_path.xml,disabled_path.xml)
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/'seams.pptx';canvas.save(target)
            groups=Presentation(target).slides[0].shapes
            treated=groups[0].shapes[0]
            line=treated._element.spPr.xpath('a:ln')[0]
            self.assertEqual(int(line.get('w')),round(.4*U))
            self.assertEqual(treated._element.spPr.xpath('a:solidFill/a:srgbClr')[0].get('val'),
                             line.xpath('a:solidFill/a:srgbClr')[0].get('val'))
            self.assertEqual(len(groups[1].shapes[0]._element.spPr.xpath('a:ln/a:noFill')),1)

    def test_invalid_seam_width_is_rejected_before_writing_any_face(self):
        canvas=Canvas();mesh=revolve_profile(((2,0),(2,5)),segments=12)
        for width in (-.01,.500001,float('nan'),True,'thin'):
            with self.subTest(width=width),self.assertRaises(ValueError):
                draw_mesh(canvas,'Invalid seam',mesh,Camera(),seam_width=width)
            self.assertEqual(len(canvas.slide.shapes),0)

    def test_invalid_inputs_and_shape_budget_do_not_mutate_canvas(self):
        for parameters in ({'projection':'fish-eye'},{'near':0},{'scale':float('nan')},{'focal_distance':1,'near':2}):
            with self.assertRaises(ValueError):Camera(**parameters)
        for profile in (((2,3),(3,1)),((2,0),(-1,2)),((1,0),(0,1),(1,2))):
            with self.assertRaises(ValueError):revolve_profile(profile)
        with self.assertRaises(ValueError):revolve_profile(((1,0),(1,1)),segments=200,max_faces=2)
        with self.assertRaisesRegex(ValueError,'planar'):
            Mesh(((0,0,0),(1,0,0),(1,1,0),(0,1,.5)),((0,1,2,3),))
        concave=((0,0,0),(2,0,0),(1,0,1),(2,0,2),(0,0,2))
        with self.assertRaisesRegex(ValueError,'convex'):
            loft_sections((concave,tuple((x,y+1,z) for x,y,z in concave)),caps=True)
        canvas=Canvas();mesh=revolve_profile(((2,0),(2,5)),segments=12)
        for kwargs in ({'max_shapes':1,'cull_backfaces':False},{'light':(0,0,0)},{'fill':'nocolor'}):
            with self.assertRaises(ValueError):draw_mesh(canvas,'invalid',mesh,Camera(),**kwargs)
            self.assertEqual(len(canvas.slide.shapes),0)


if __name__=='__main__':unittest.main()
