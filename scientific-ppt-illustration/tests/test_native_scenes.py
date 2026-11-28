# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Example parameters must change real native geometry and DrawingML state."""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'examples'))
from build_native_scenes import build,electrode_callouts,exploded_layout
from pptx import Presentation
from pptx_primitives import U,project

N={'a':'http://schemas.openxmlformats.org/drawingml/2006/main',
   'p':'http://schemas.openxmlformats.org/presentationml/2006/main'}


def named(slide,name):
    return next(shape for shape in slide.shapes if shape.name==name)


def last_path_point(shape):
    points=shape._element.xpath('p:spPr/a:custGeom/a:pathLst/a:path/*/a:pt')
    point=points[-1]
    return shape.left/U+int(point.get('x'))/1000,shape.top/U+int(point.get('y'))/1000


def segments_cross(a,b,c,d):
    def cross(p,q,r):return (q[0]-p[0])*(r[1]-p[1])-(q[1]-p[1])*(r[0]-p[0])
    return cross(a,b,c)*cross(a,b,d)<0 and cross(c,d,a)*cross(c,d,b)<0


class NativeSceneExampleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parameters=json.loads((ROOT/'examples/native-scene-parameters.json').read_text())
        cls.default=build(cls.parameters)

    def test_lower_liquid_level_rejects_nonimmersed_reference_before_construction(self):
        parameters=copy.deepcopy(self.parameters)
        parameters['vessel']['level_height_fraction']=.35
        with patch('build_native_scenes.Canvas') as canvas:
            with self.assertRaisesRegex(ValueError,'Reference electrode.*浸没'):
                build(parameters)
            canvas.assert_not_called()

    def test_empty_liquid_and_surface_only_contact_are_rejected(self):
        for level in (0,-.1):
            parameters=copy.deepcopy(self.parameters)
            parameters['vessel']['level_height_fraction']=level
            with self.subTest(level=level),self.assertRaisesRegex(ValueError,'液位.*大于 0'):
                build(parameters)
        parameters=copy.deepcopy(self.parameters)
        vessel=parameters['vessel'];vessel['level_height_fraction']=.35
        reference=next(row for row in vessel['electrodes'] if row[0]=='Reference electrode')
        reference[4]=vessel['height']*(1-vessel['level_height_fraction'])
        with self.assertRaisesRegex(ValueError,'Reference electrode.*浸没'):
            build(parameters)

    def test_lower_level_with_longer_reference_preserves_immersed_three_electrode_scene(self):
        parameters=copy.deepcopy(self.parameters)
        vessel=parameters['vessel'];vessel['level_height_fraction']=.35
        reference=next(row for row in vessel['electrodes'] if row[0]=='Reference electrode')
        reference[4]=180
        canvas=build(parameters)
        self.assertEqual(len(canvas.presentation.slides),6)
        cell=named(canvas.presentation.slides[2],'Three-electrode cell')
        electrode=next(shape for shape in cell.shapes if shape.name.endswith('/ Reference electrode'))
        liquid=next(shape for shape in cell.shapes if shape.name.endswith('/ liquid / cap'))
        self.assertGreater(electrode.top+electrode.height,liquid.top+liquid.height/2)

    def test_particle_diameter_is_diameter_and_zero_extrusion_is_retained(self):
        particle=named(self.default.presentation.slides[1],'Base / particle')
        self.assertEqual(particle.width,round(self.parameters['particles']['diameter_px']*U))
        self.assertEqual(particle.height,particle.width)
        self.assertEqual(particle._element.spPr.find('a:sp3d',N).get('extrusionH'),'0')

    def test_particle_input_changes_native_dimensions_bevel_material_camera_and_light(self):
        parameters=copy.deepcopy(self.parameters)
        parameters['particles'].update(diameter_px=90,extrusion_pt=7,
            bevel_width_diameter_ratio=.15,bevel_height_diameter_ratio=.3,
            material='metal',camera='isometricOffAxis1Right',camera_rotation=[12,35,9],
            light='harsh',light_direction='r',light_rotation=[0,0,110])
        canvas=build(parameters)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'parameters.pptx'
            canvas.save(path)
            restored=Presentation(path)
        particle=named(restored.slides[1],'Base / particle')
        self.assertEqual(particle.width,90*U)
        props=particle._element.spPr
        format3d=props.find('a:sp3d',N)
        self.assertEqual(format3d.get('extrusionH'),str(7*12700))
        self.assertEqual(format3d.get('prstMaterial'),'metal')
        bevel=format3d.find('a:bevelT',N)
        self.assertEqual(int(bevel.get('w')),round(90*.8*.15*12700))
        self.assertEqual(int(bevel.get('h')),round(90*.8*.3*12700))
        camera=props.find('a:scene3d/a:camera',N)
        self.assertEqual(camera.get('prst'),'isometricOffAxis1Right')
        self.assertEqual(camera.find('a:rot',N).get('lat'),str(12*60000))
        light=props.find('a:scene3d/a:lightRig',N)
        self.assertEqual((light.get('rig'),light.get('dir')),('harsh','r'))
        self.assertEqual(light.find('a:rot',N).get('rev'),str(110*60000))
        # Explicit variation overrides coexist with inherited physical geometry.
        matte=named(restored.slides[1],'Matte soft light / particle')
        self.assertEqual(matte.width,90*U)
        self.assertEqual(matte._element.spPr.find('a:sp3d',N).get('prstMaterial'),'matte')

    def test_common_normal_controls_plane_and_assembly_axis(self):
        original=exploded_layout(self.parameters['exploded'])
        settings={**self.parameters['exploded'],'common_normal':[1,2,3]}
        changed=exploded_layout(settings)
        for tangent in (changed['u'],changed['v']):
            self.assertAlmostEqual(sum(a*b for a,b in zip(changed['normal'],tangent)),0)
            self.assertAlmostEqual(sum(v*v for v in tangent),1)
        self.assertNotEqual(original['point'](100,20,100),changed['point'](100,20,100))
        p0=changed['point'](0,0,0);p1=changed['point'](0,0,settings['pitch'])
        axis=project(changed['normal'],azimuth=settings['azimuth_deg'],elevation=settings['elevation_deg'])
        self.assertAlmostEqual((p1[0]-p0[0])*axis[1]-(p1[1]-p0[1])*axis[0],0)
        self.assertAlmostEqual(changed['distances'][1]-changed['distances'][0],settings['pitch'])
        parameters=copy.deepcopy(self.parameters);parameters['exploded']=settings
        changed_face=named(build(parameters).presentation.slides[3],'Assembly / layer 1').shapes[-1]
        original_face=named(self.default.presentation.slides[3],'Assembly / layer 1').shapes[-1]
        self.assertNotEqual(changed_face._element.spPr.xml,original_face._element.spPr.xml)

    def test_projected_assembly_fits_default_and_changed_spacing_normal_count(self):
        cases=[{}, {'pitch':250,'part_count':6,'common_normal':[0,1,1]},
               {'pitch':50,'part_count':3,'common_normal':[0,0,-1]}]
        for variation in cases:
            parameters=copy.deepcopy(self.parameters);parameters['exploded'].update(variation)
            slide=build(parameters).presentation.slides[3]
            with self.subTest(variation=variation):
                groups=[shape for shape in slide.shapes if shape.name.startswith('Assembly / layer')]
                self.assertEqual(len(groups),parameters['exploded']['part_count'])
                for shape in slide.shapes:
                    if shape.name.endswith('/ title') or shape.name.endswith('/ subtitle'):continue
                    self.assertGreaterEqual(shape.left/U,139.9,shape.name)
                    self.assertGreaterEqual(shape.top/U,144.9,shape.name)
                    self.assertLessEqual((shape.left+shape.width)/U,1060.1,shape.name)
                    self.assertLessEqual((shape.top+shape.height)/U,605.1,shape.name)

    def test_electrode_leaders_target_visible_middle_sections_without_crossing(self):
        callouts=electrode_callouts(self.parameters['vessel'])
        slide=self.default.presentation.slides[2]
        rows=self.parameters['vessel']['electrodes']
        for (name,label,points),row in zip(callouts,rows):
            tip=points[-1];_,fraction,width,above,depth,fill=row
            self.assertAlmostEqual(tip[1],265+depth/2)
            self.assertAlmostEqual(abs(tip[0]-(450+fraction*self.parameters['vessel']['width'])),width/2)
            actual=last_path_point(named(slide,name+' / leader'))
            self.assertAlmostEqual(actual[0],tip[0],places=2)
            self.assertAlmostEqual(actual[1],tip[1],places=2)
        for index,(_,_,first) in enumerate(callouts):
            for _,_,second in callouts[index+1:]:
                for a,b in zip(first,first[1:]):
                    for c,d in zip(second,second[1:]):
                        self.assertFalse(segments_cross(a,b,c,d))

    def test_exploded_labels_stay_below_all_parts_and_do_not_overlap(self):
        slide=self.default.presentation.slides[3]
        groups=[shape for shape in slide.shapes if shape.name.startswith('Assembly / layer')]
        labels=sorted((shape for shape in slide.shapes if shape.name.startswith('Layer label')),
                      key=lambda shape:shape.left)
        for label in labels:
            for group in groups:
                self.assertGreater(label.top,group.top+group.height)
        for left,right in zip(labels,labels[1:]):
            self.assertLess(left.left+left.width,right.left)

    def test_group_scene_and_depth_variations_reach_group_and_children(self):
        parameters=copy.deepcopy(self.parameters)
        parameters['group_scene'].update(depth_step_pt=8,light='soft',light_direction='b',
                                        light_rotation=[0,0,75],camera='isometricOffAxis2Right')
        parameters['group_scene']['groups'][1]['camera_rotation']=[10,90,25]
        group=named(build(parameters).presentation.slides[5],'Group B')
        scene=group._element.find('p:grpSpPr/a:scene3d',N)
        self.assertEqual(scene.find('a:camera',N).get('prst'),'isometricOffAxis2Right')
        self.assertEqual(scene.find('a:camera/a:rot',N).get('rev'),str(25*60000))
        self.assertEqual(scene.find('a:lightRig',N).get('rig'),'soft')
        self.assertEqual(scene.find('a:lightRig/a:rot',N).get('rev'),str(75*60000))
        child=next(shape for shape in group.shapes if shape.name.endswith('bead 1-2'))
        self.assertEqual(child._element.spPr.find('a:sp3d',N).get('z'),str(3*8*12700))
        self.assertIsNone(child._element.spPr.find('a:scene3d',N))


if __name__=='__main__':unittest.main()
