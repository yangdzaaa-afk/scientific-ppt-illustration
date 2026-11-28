# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Fault-injection checks for the audit's declared structural checks."""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from lxml import etree as E

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from audit_pptx import N, REL_NS, audit

SLIDE = 'ppt/slides/slide1.xml'
RELS = 'ppt/slides/_rels/slide1.xml.rels'


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'case.pptx'
        with ZipFile(ROOT / 'examples/demo.pptx') as archive:
            self.parts = {name: archive.read(name) for name in archive.namelist()}

    def edit(self, name, callback):
        root = E.fromstring(self.parts[name])
        callback(root)
        self.parts[name] = E.tostring(root)

    def write(self):
        with ZipFile(self.path, 'w') as archive:
            for name, content in self.parts.items():
                archive.writestr(name, content)
        return self.path

    def errors(self):
        return '\n'.join(audit(self.write())['errors'])

    def test_bundled_files_have_no_structural_errors(self):
        for relative in ('examples/demo.pptx', 'examples/glassware.pptx'):
            with self.subTest(file=relative):
                result = audit(ROOT / relative)
                self.assertEqual(result['errors'], [])
                self.assertTrue(result['slides'])
                for key in ('file', 'slides', 'warnings', 'media_files', 'limitations'):
                    self.assertIn(key, result)

    def test_missing_internal_target(self):
        self.edit(RELS, lambda root: root[0].set('Target', '../media/absent.png'))
        self.assertIn('missing internal Target: ppt/media/absent.png', self.errors())

    def test_empty_and_unrelated_zip_are_not_pptx(self):
        for parts in ({}, {'unrelated.xml': b'<root/>'}):
            with self.subTest(members=list(parts)):
                self.parts = parts
                errors = self.errors()
                for required in ('[Content_Types].xml', '_rels/.rels', 'ppt/presentation.xml'):
                    self.assertIn('Missing required PPTX part: ' + required, errors)

    def test_missing_required_part(self):
        for required in ('[Content_Types].xml', '_rels/.rels', 'ppt/presentation.xml'):
            with self.subTest(part=required):
                content = self.parts.pop(required)
                self.assertIn('Missing required PPTX part: ' + required, self.errors())
                self.parts[required] = content

    def test_unknown_relationship_references(self):
        def add_references(root):
            for attr in ('embed', 'link', 'id'):
                node = E.SubElement(root, '{' + N['a'] + '}blip')
                node.set('{' + N['r'] + '}' + attr, 'rIdMissing' + attr)
        self.edit(SLIDE, add_references)
        errors = self.errors()
        for attr in ('embed', 'link', 'id'):
            self.assertIn('r:' + attr + ' references unknown relationship', errors)

    def test_duplicate_relationship_id(self):
        self.edit(RELS, lambda root: root.append(copy.deepcopy(root[0])))
        self.assertIn('duplicate relationship ID', self.errors())

    def test_external_target_is_counted_without_fetching(self):
        def external(root):
            relation = E.SubElement(root, '{' + REL_NS + '}Relationship')
            relation.set('Id', 'rIdExternal')
            relation.set('Type', N['r'] + '/hyperlink')
            relation.set('Target', 'https://does-not-exist.invalid/asset')
            relation.set('TargetMode', 'External')
        self.edit(RELS, external)
        result = audit(self.write())
        self.assertEqual(result['errors'], [])
        self.assertEqual(len(result['external_relationships']), 1)

    def test_invalid_camera(self):
        self.edit(SLIDE, lambda root: root.find('.//a:camera', N).set('prst', 'imaginaryCamera'))
        self.assertIn('invalid camera.prst', self.errors())

    def test_native_only_detects_inherited_picture_fill(self):
        layout='ppt/slideLayouts/slideLayout1.xml'
        def add_fill(root):
            bg=E.SubElement(root.find('p:cSld',N),'{'+N['p']+'}bg')
            pr=E.SubElement(bg,'{'+N['p']+'}bgPr')
            E.SubElement(pr,'{'+N['a']+'}blipFill')
        self.edit(layout,add_fill)
        self.assertEqual(audit(self.write())['errors'],[])
        result=audit(self.path,require_native=True)
        self.assertGreater(result['package_image_usage']['picture_fills'],0)
        self.assertTrue(any('Native-only' in e for e in result['errors']))

    def test_invalid_bevel_and_negative_depth(self):
        self.edit(SLIDE,lambda root:root.find('.//a:bevelT',N).set('prst','badBevel'))
        self.edit(SLIDE,lambda root:root.find('.//a:sp3d',N).set('extrusionH','-1'))
        errors=self.errors()
        self.assertIn('invalid bevelT.prst',errors)
        self.assertIn('must be non-negative',errors)

    def test_theme_3d_colors_and_fov_are_reported_with_transforms(self):
        from pptx_primitives import Canvas,native3d
        canvas=Canvas();shape=canvas.rect('Theme plate',30,30,100,90,'ABCDEF')
        native3d(shape,contour_width=2,contour_color={'scheme':'bg1','lum_mod':85},
                 extrusion_color={'scheme':'accent6','lum_mod':40,'lum_off':60},
                 camera='perspectiveFront',camera_fov_deg=45)
        canvas.save(self.path)
        result=audit(self.path,require_native=True)
        self.assertEqual(result['errors'],[])
        shape=result['slides'][0]['shapes'][0]
        colors={child['type']:child for child in shape['3d']['children']}
        self.assertEqual(colors['contourClr']['children'][0]['attributes'],{'val':'bg1'})
        self.assertEqual(colors['extrusionClr']['children'][0]['children'][1],
                         {'type':'lumOff','attributes':{'val':'60000'},'children':[]})
        self.assertEqual(shape['scene'][0]['fov'],'2700000')
        self.assertEqual(result['3d_mechanism_counts']['slides']['contourClr'],1)
        self.assertEqual(result['3d_mechanism_counts']['slides']['sp3d'],1)
        self.assertGreaterEqual(result['3d_mechanism_counts']['package_xml']['sp3d'],1)
        self.assertEqual(result['3d_mechanism_counts']['slides']['flatTx'],0)

    def test_3d_color_faults_and_contour_order_are_detected(self):
        def add_colors(root):
            sp=root.find('.//a:sp3d',N)
            contour=E.SubElement(sp,'{'+N['a']+'}contourClr')
            color=E.SubElement(contour,'{'+N['a']+'}schemeClr',val='inventedTheme')
            E.SubElement(color,'{'+N['a']+'}lumMod',val='NaN')
            extrusion=E.SubElement(sp,'{'+N['a']+'}extrusionClr')
            E.SubElement(extrusion,'{'+N['a']+'}srgbClr',val='GHIJKL')
            sp.set('contourW','2.5')
        self.edit(SLIDE,add_colors)
        errors=self.errors()
        for expected in ('invalid schemeClr.val','integer percentage','six hexadecimal',
                         'sp3d children out of order','contourW must be integer'):
            self.assertIn(expected,errors)

    def test_camera_fov_out_of_range_is_detected(self):
        self.edit(SLIDE,lambda root:root.find('.//a:camera',N).set('fov','10800001'))
        self.assertIn('camera.fov must be integer angle units',self.errors())

    def test_text_geometry_mechanisms_are_counted_without_claiming_authoring_support(self):
        def add_text_settings(root):
            body=root.find('.//a:bodyPr',N)
            E.SubElement(body,'{'+N['a']+'}flatTx',z='12700')
            warp=E.SubElement(body,'{'+N['a']+'}prstTxWarp',prst='textPlain')
            E.SubElement(warp,'{'+N['a']+'}avLst')
        self.edit(SLIDE,add_text_settings)
        result=audit(self.write())
        self.assertEqual(result['3d_mechanism_counts']['slides']['flatTx'],1)
        self.assertEqual(result['3d_mechanism_counts']['slides']['prstTxWarp'],1)
        settings=[item['text_geometry'] for item in result['slides'][0]['shapes'] if 'text_geometry' in item]
        self.assertTrue(settings)

    def test_group_scene_rotations_are_reported_and_survive_roundtrip(self):
        from pptx import Presentation
        from pptx_primitives import Canvas, native3d, native_scene

        canvas=Canvas()
        rotations=[('Front',(0,0,0),(0,0,25)),
                   ('Rotated',(10,90,25),(0,0,75)),
                   ('Unspecified',None,None)]
        for index,(name,camera_rotation,light_rotation) in enumerate(rotations):
            shape=canvas.ellipse(name+' / bead',100+index*90,120,40,40,'A5C7CC')
            native3d(shape,depth=0,bevel=(8,8),scene=False)
            group=canvas.group(name,[shape])
            native_scene(group,camera='orthographicFront',rotation=camera_rotation,
                         light='threePt',direction='tl',light_rotation=light_rotation)
        canvas.save(self.path)
        result=audit(self.path,require_native=True)
        self.assertEqual(result['errors'],[])
        summaries={scene['name']:scene for scene in result['group_scenes']}
        self.assertEqual(set(summaries),{name for name,_,_ in rotations})
        for name,camera_rotation,light_rotation in rotations:
            scene=summaries[name]
            self.assertEqual(scene['camera'],{'prst':'orthographicFront'})
            self.assertEqual(scene['light'],{'rig':'threePt','dir':'tl'})
            for key,values in (('camera_rotation',camera_rotation),
                               ('light_rotation',light_rotation)):
                expected=(dict(zip(('lat','lon','rev'),
                                   (str(round(value*60000)) for value in values)))
                          if values is not None else None)
                self.assertEqual(scene[key],expected)
        self.assertNotEqual(summaries['Front']['camera_rotation'],
                            summaries['Rotated']['camera_rotation'])
        self.assertNotEqual(summaries['Front']['light_rotation'],
                            summaries['Rotated']['light_rotation'])
        reopened=Presentation(self.path)
        saved=Path(self.temp.name)/'reopened.pptx'
        reopened.save(saved)
        restored=audit(saved,require_native=True)
        self.assertEqual(restored['errors'],[])
        self.assertEqual(restored['group_scenes'],result['group_scenes'])

    def test_xml_comments_do_not_break_audit(self):
        def add_comments(root):
            root.find('p:cSld/p:spTree', N).append(E.Comment('editable objects'))
            root.find('.//a:sp3d', N).append(E.Comment('extrusion settings'))
        self.edit(SLIDE, add_comments)
        self.assertEqual(audit(self.write())['errors'], [])

    def test_duplicate_shape_id_is_error_and_legacy_warning(self):
        def duplicate(root):
            ids = root.findall('.//p:cNvPr', N)
            ids[1].set('id', ids[0].get('id'))
        self.edit(SLIDE, duplicate)
        result = audit(self.write())
        self.assertTrue(any('duplicate shape IDs' in error for error in result['errors']))
        self.assertTrue(any('duplicate shape IDs' in warning for warning in result['warnings']))

    def test_wrong_property_order(self):
        def reorder(root):
            pr = root.find('.//p:spPr', N)
            xf = pr.find('a:xfrm', N)
            pr.remove(xf)
            pr.append(xf)
        self.edit(SLIDE, reorder)
        self.assertIn('out of DrawingML order', self.errors())

    def test_mutually_exclusive_geometry(self):
        def duplicate_geometry(root):
            pr = root.find('.//p:spPr', N)
            pr.insert(2, E.Element('{' + N['a'] + '}custGeom'))
        self.edit(SLIDE, duplicate_geometry)
        self.assertIn('mutually exclusive shape properties', self.errors())

    def test_nonfinite_numeric_value(self):
        self.edit(SLIDE, lambda root: root.find('.//a:sp3d', N).set('extrusionH', 'NaN'))
        result = audit(self.write())
        self.assertTrue(any('finite number' in error for error in result['errors']))
        json.dumps(result, allow_nan=False)

    def test_top_level_bounds_warn(self):
        self.edit(SLIDE, lambda root: root.find('.//p:spPr/a:xfrm/a:off', N).set('x', '-100'))
        result = audit(self.write())
        self.assertEqual(result['errors'], [])
        self.assertTrue(any('outside slide' in warning for warning in result['warnings']))

    def test_group_coordinates_are_not_slide_coordinates(self):
        def group_shape(root):
            tree = root.find('p:cSld/p:spTree', N)
            shape = tree.find('p:sp', N)
            shape.find('p:spPr/a:xfrm/a:off', N).set('x', '500000000')
            group = E.SubElement(tree, '{' + N['p'] + '}grpSp')
            nv = E.SubElement(group, '{' + N['p'] + '}nvGrpSpPr')
            E.SubElement(nv, '{' + N['p'] + '}cNvPr', id='1000', name='group')
            E.SubElement(nv, '{' + N['p'] + '}cNvGrpSpPr')
            E.SubElement(nv, '{' + N['p'] + '}nvPr')
            pr = E.SubElement(group, '{' + N['p'] + '}grpSpPr')
            xf = E.SubElement(pr, '{' + N['a'] + '}xfrm')
            for tag, attrs in (
                ('off', {'x': '0', 'y': '0'}), ('ext', {'cx': '10000', 'cy': '10000'}),
                ('chOff', {'x': '0', 'y': '0'}), ('chExt', {'cx': '1000000000', 'cy': '1000000000'}),
            ):
                E.SubElement(xf, '{' + N['a'] + '}' + tag, **attrs)
            tree.remove(shape)
            group.append(shape)
        self.edit(SLIDE, group_shape)
        result = audit(self.write())
        self.assertEqual(result['errors'], [])
        self.assertFalse(any('outside slide' in warning for warning in result['warnings']))

    def test_strict_exit_and_source_protection(self):
        self.edit(RELS, lambda root: root[0].set('Target', '../media/absent.png'))
        self.write()
        script = str(ROOT / 'scripts/audit_pptx.py')
        args = [sys.executable, '-B', script, str(self.path)]
        before = self.path.read_bytes()
        self.assertEqual(subprocess.run(args, capture_output=True).returncode, 0)
        self.assertEqual(subprocess.run(args + ['--strict'], capture_output=True).returncode, 1)
        self.assertEqual(subprocess.run(args + ['--out', str(self.path)], capture_output=True).returncode, 2)
        self.assertEqual(self.path.read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
