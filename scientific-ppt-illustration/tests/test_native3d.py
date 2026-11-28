# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Native 3D edits preserve geometry and reject invalid state atomically."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from pptx import Presentation
from lxml import etree
from pptx_primitives import Canvas, native3d, native_scene, group_transform

N={'a':'http://schemas.openxmlformats.org/drawingml/2006/main',
   'p':'http://schemas.openxmlformats.org/presentationml/2006/main'}


class Native3dTests(unittest.TestCase):
    def test_bevel_only_zero_depth_particle_and_legacy_call(self):
        canvas=Canvas()
        particle=canvas.ellipse('Particle',20,20,45,45,'C7A66B')
        native3d(particle,0,(3,3),'softmetal','orthographicFront',
                 bevel_top=(3,4),bevel_bottom=(1,2))
        shape3d=particle._element.spPr.find('a:sp3d',N)
        self.assertEqual(shape3d.get('extrusionH'),'0')
        self.assertEqual(shape3d.get('prstMaterial'),'softmetal')
        self.assertEqual(shape3d.find('a:bevelT',N).get('w'),'38100')
        self.assertEqual(shape3d.find('a:bevelT',N).get('h'),'50800')
        self.assertEqual(shape3d.find('a:bevelB',N).get('h'),'25400')

    def test_independent_bevels_camera_light_z_and_color_round_trip(self):
        canvas=Canvas()
        shape=canvas.rect('Plate',10,10,100,140,'A0B0C0')
        native3d(shape,depth=12,bevel_top=(2,3),bevel_bottom=(4,1),
                 bevel_type='angle',bottom_bevel_type='softRound',
                 material='metal',rotation=(10,290,-15),
                 light_rotation=(0,0,160),z=-2.5,extrusion_color='#506070')
        before=shape._element.spPr.xml
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/'native.pptx'
            canvas.save(target)
            restored=Presentation(target).slides[0].shapes[0]
            self.assertEqual(restored._element.spPr.xml,before)
        props=shape._element.spPr
        top=props.find('a:sp3d/a:bevelT',N)
        bottom=props.find('a:sp3d/a:bevelB',N)
        self.assertEqual(dict(top.attrib),{'w':'25400','h':'38100','prst':'angle'})
        self.assertEqual(dict(bottom.attrib),{'w':'50800','h':'12700','prst':'softRound'})
        self.assertEqual(props.find('a:sp3d',N).get('z'),'-31750')
        camera=props.find('a:scene3d/a:camera/a:rot',N)
        rig=props.find('a:scene3d/a:lightRig/a:rot',N)
        self.assertEqual(camera.get('rev'),str(345*60000))
        self.assertEqual(rig.get('rev'),str(160*60000))

    def test_contour_and_theme_extrusion_colors_with_fov_roundtrip(self):
        canvas=Canvas();shape=canvas.rect('Theme edges',20,30,100,80,'B0C0D0')
        native3d(shape,depth=12,contour_width=1.5,
                 contour_color={'scheme':'bg1','lum_mod':85},
                 extrusion_color={'scheme':'accent6','lum_mod':40,'lum_off':60},
                 camera='perspectiveFront',camera_fov_deg=45)
        shape3d=shape._element.spPr.find('a:sp3d',N)
        self.assertEqual(shape3d.get('contourW'),str(round(1.5*12700)))
        self.assertEqual([etree.QName(node).localname for node in shape3d],
                         ['bevelT','bevelB','extrusionClr','contourClr'])
        extruded=shape3d.find('a:extrusionClr/a:schemeClr',N)
        self.assertEqual(extruded.get('val'),'accent6')
        self.assertEqual([node.get('val') for node in extruded],['40000','60000'])
        self.assertEqual(shape3d.find('a:contourClr/a:schemeClr/a:lumMod',N).get('val'),'85000')
        camera=shape._element.spPr.find('a:scene3d/a:camera',N)
        self.assertEqual(camera.get('fov'),'2700000')
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/'theme.pptx';canvas.save(target)
            restored=Presentation(target).slides[0].shapes[0]
            self.assertEqual(restored._element.spPr.xml,shape._element.spPr.xml)
        # RGB remains available for the 3D contour independently of the 2D line.
        native3d(shape,contour_width=0,contour_color='#1a2B3c',camera_fov_deg=0)
        self.assertEqual(shape._element.spPr.find('a:sp3d/a:contourClr/a:srgbClr',N).get('val'),'1A2B3C')
        self.assertEqual(shape._element.spPr.find('a:scene3d/a:camera',N).get('fov'),'0')

    def test_group_field_of_view_does_not_rewrite_child_3d(self):
        canvas=Canvas();shape=canvas.rect('Part',20,30,100,80,'B0C0D0')
        native3d(shape,scene=False)
        group=canvas.group('Group',[shape]);before=shape._element.xml
        native_scene(group,camera='perspectiveFront',camera_fov_deg=80)
        self.assertEqual(shape._element.xml,before)
        self.assertEqual(group._element.find('p:grpSpPr/a:scene3d/a:camera',N).get('fov'),'4800000')

    def test_invalid_contour_theme_and_fov_are_atomic(self):
        canvas=Canvas();shape=canvas.rect('Part',20,30,100,80,'B0C0D0')
        native3d(shape);before=shape._element.xml
        invalid=[{'contour_width':-1},{'contour_width':True},{'contour_width':float('nan')},
                 {'contour_color':'BAD'},{'extrusion_color':{'scheme':'accent9'}},
                 {'contour_color':{'scheme':[]}},{'contour_color':{'scheme':'bg1','lum_mod':101}},
                 {'extrusion_color':{'scheme':'bg1','lum_off':-1}},
                 {'extrusion_color':{'scheme':'bg1','alpha':50}},
                 {'extrusion_color':{'scheme':'bg1','lum_mod':True}},
                 {'camera_fov_deg':-1},{'camera_fov_deg':180},
                 {'camera_fov_deg':179.999999},{'camera_fov_deg':float('inf')}]
        for parameters in invalid:
            with self.subTest(parameters=parameters),self.assertRaises(ValueError):
                native3d(shape,**parameters)
            self.assertEqual(shape._element.xml,before)
        group=canvas.group('Group',[shape]);native_scene(group);before=group._element.xml
        with self.assertRaises(ValueError):native_scene(group,camera_fov_deg=180)
        self.assertEqual(group._element.xml,before)

    def test_invalid_new_settings_preserve_existing_xml(self):
        canvas=Canvas()
        shape=canvas.rect('Plate',10,10,100,100,'AABBCC')
        native3d(shape)
        before=shape._element.xml
        for params in ({'bevel_top':(-1,1)}, {'bevel_bottom':(1,float('inf'))},
                       {'bevel_type':'rounded'}, {'bottom_bevel_type':'typo'},
                       {'bevel_top':(1,)}, {'bevel_bottom':None,'bevel':3},
                       {'light_rotation':(0,0,float('nan'))},
                       {'light_rotation':(0,0)}, {'z':float('inf')},
                       {'z':True}, {'depth':-1}, {'scene':1},
                       {'extrusion_color':'AAAAA!'}):
            with self.subTest(params=params),self.assertRaises(ValueError):
                native3d(shape,**params)
            self.assertEqual(shape._element.xml,before)

    def test_group_scene_inherits_without_changing_child_geometry(self):
        canvas=Canvas()
        a=canvas.ellipse('A',30,30,45,45,'BB8866')
        b=canvas.ellipse('B',80,30,45,45,'88AACC')
        native3d(a,depth=0,scene=False,bevel=(3,3))
        native3d(b,depth=0,scene=False,bevel=(2,2))
        group=canvas.group('Particles',[a,b])
        children=[s._element.xml for s in group.shapes]
        native_scene(group,camera='isometricOffAxis1Right',rotation=(10,90,0),
                     light_rotation=(0,0,210))
        self.assertEqual([s._element.xml for s in group.shapes],children)
        properties=group._element.find('p:grpSpPr',N)
        self.assertIsNotNone(properties.find('a:scene3d',N))
        self.assertIsNone(properties.find('a:sp3d',N))
        self.assertFalse(group._element.xpath('.//p:sp/p:spPr/a:scene3d'))
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/'group-scene.pptx'
            canvas.save(target)
            restored=Presentation(target).slides[0].shapes[0]
            self.assertEqual(restored._element.xml,group._element.xml)

    def test_setting_group_scene_only_clears_child_scenes_when_requested(self):
        canvas=Canvas()
        shape=canvas.ellipse('A',30,30,45,45,'BB8866')
        native3d(shape,depth=0)
        shape3d=etree.tostring(shape._element.spPr.find('a:sp3d',N))
        group=canvas.group('Particle',[shape])
        native_scene(group)
        self.assertIsNotNone(shape._element.spPr.find('a:scene3d',N))
        native_scene(group,clear_child_scenes=True)
        self.assertIsNone(shape._element.spPr.find('a:scene3d',N))
        self.assertEqual(etree.tostring(shape._element.spPr.find('a:sp3d',N)),shape3d)
        with self.assertRaises(ValueError):
            native3d(group)

    def test_group_mapping_roundtrip_preserves_children(self):
        canvas=Canvas()
        a=canvas.rect('A',20,30,50,60,'AABBCC')
        b=canvas.rect('B',80,40,50,60,'CCDDEE')
        group=canvas.group('Assembly',[a,b])
        before=[s._element.xml for s in group.shapes]
        group_transform(group,offset=(250,150),extent=(220,140),
                        child_offset=(20,30),child_extent=(110,70),
                        rotation=25,flip_h=True,flip_v=False)
        self.assertEqual([s._element.xml for s in group.shapes],before)
        transform=group._element.find('p:grpSpPr/a:xfrm',N)
        self.assertEqual(transform.get('rot'),str(25*60000))
        self.assertEqual(transform.get('flipH'),'1')
        self.assertEqual(transform.get('flipV'),'0')
        self.assertEqual(transform.find('a:off',N).get('x'),str(250*10160))
        group_transform(group,rotation=10)
        self.assertEqual(group._element.find('p:grpSpPr/a:xfrm/a:off',N).get('x'),str(250*10160))
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/'mapping.pptx'
            canvas.save(target)
            restored=Presentation(target).slides[0].shapes[0]
            self.assertEqual([s._element.xml for s in restored.shapes],before)
            self.assertEqual(restored._element.xml,group._element.xml)

    def test_invalid_group_scene_and_transform_are_atomic(self):
        canvas=Canvas()
        shape=canvas.rect('A',20,30,50,60,'AABBCC')
        group=canvas.group('Assembly',[shape])
        native_scene(group)
        before=group._element.xml
        for params in ({'camera':'unknown'}, {'light_rotation':(1,2)},
                       {'clear_child_scenes':1}):
            with self.subTest(params=params),self.assertRaises(ValueError):
                native_scene(group,**params)
            self.assertEqual(group._element.xml,before)
        for params in ({'extent':(0,10)}, {'child_extent':(-1,10)},
                       {'offset':(1,float('nan'))}, {'rotation':float('inf')},
                       {'flip_h':1}, {'offset':3}):
            with self.subTest(params=params),self.assertRaises(ValueError):
                group_transform(group,**params)
            self.assertEqual(group._element.xml,before)


if __name__=='__main__':
    unittest.main()
