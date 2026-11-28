# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Catalog finds inheritance/non-native scopes and de-duplicates effect roles."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile, ZIP_DEFLATED

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from catalog_native3d import catalog, compare_atlas, coverage, greedy_cover, write_reports
from catalog_native3d import scene_key, signature

A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PKG = 'http://schemas.openxmlformats.org/package/2006/relationships'


def fixture(path):
    scene = '<a:scene3d><a:camera prst="perspectiveFront" fov="2700000"/><a:lightRig rig="threePt" dir="t"/></a:scene3d>'
    def shape(number, size, colour, depth):
        return f'''<p:sp><p:nvSpPr><p:cNvPr id="{number}" name="component{number}"/></p:nvSpPr>
        <p:spPr><a:xfrm flipH="1"><a:off x="0" y="0"/><a:ext cx="{size}" cy="{size}"/></a:xfrm>
        <a:prstGeom prst="ellipse"/><a:solidFill><a:srgbClr val="{colour}"/></a:solidFill>
        <a:sp3d extrusionH="{depth}" prstMaterial="metal"><a:bevelT w="{size//10}" h="{size//5}"/></a:sp3d>
        </p:spPr></p:sp>'''
    group = f'''<p:grpSp><p:nvGrpSpPr><p:cNvPr id="2" name="assembly"/></p:nvGrpSpPr>
    <p:grpSpPr><a:xfrm rot="1200000" flipV="1"><a:off x="10" y="20"/><a:ext cx="60000" cy="60000"/>
    <a:chOff x="-10" y="-20"/><a:chExt cx="60000" cy="60000"/></a:xfrm>{scene}</p:grpSpPr>
    {shape(3,10000,'AA0000',1000)}{shape(4,20000,'00AA00',2000)}</p:grpSp>'''
    picture = f'''<p:pic><p:nvPicPr><p:cNvPr id="5" name="photo"/></p:nvPicPr>
    <p:blipFill><a:blip r:embed="rImg"/></p:blipFill><p:spPr><a:prstGeom prst="rect"/>
    <a:sp3d><a:bevelB/></a:sp3d></p:spPr></p:pic>'''
    text = f'''<p:sp><p:nvSpPr><p:cNvPr id="6" name="text"/></p:nvSpPr><p:spPr/>
    <p:txBody><a:bodyPr>{scene}<a:sp3d extrusionH="12700"/></a:bodyPr>
    <a:p><a:r><a:t>Editable label</a:t></a:r></a:p></p:txBody></p:sp>'''
    slide = f'<p:sld xmlns:p="{P}" xmlns:a="{A}" xmlns:r="{R}"><p:cSld><p:spTree>{group}{picture}{text}</p:spTree></p:cSld></p:sld>'
    presentation = f'<p:presentation xmlns:p="{P}" xmlns:r="{R}"><p:sldIdLst><p:sldId id="256" r:id="rTwo"/><p:sldId id="257" r:id="rOne"/></p:sldIdLst></p:presentation>'
    rels = f'<Relationships xmlns="{PKG}"><Relationship Id="rOne" Type="{R}/slide" Target="slides/slide1.xml"/><Relationship Id="rTwo" Type="{R}/slide" Target="slides/slide2.xml"/></Relationships>'
    slide_rels = f'<Relationships xmlns="{PKG}"><Relationship Id="rImg" Type="{R}/image" Target="../media/image1.png"/></Relationships>'
    with ZipFile(path, 'w', ZIP_DEFLATED) as package:
        package.writestr('ppt/presentation.xml', presentation)
        package.writestr('ppt/_rels/presentation.xml.rels', rels)
        package.writestr('ppt/slides/slide1.xml', slide)
        package.writestr('ppt/slides/slide2.xml', f'<p:sld xmlns:p="{P}" xmlns:a="{A}"><p:cSld><p:spTree>{shape(8,10000,"0000AA",0)}</p:spTree></p:cSld></p:sld>')
        package.writestr('ppt/slides/_rels/slide1.xml.rels', slide_rels)
        package.writestr('ppt/media/image1.png', b'test image placeholder; never rendered')


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / 'source.pptx'
        fixture(self.path)
        self.original = self.path.read_bytes()
        self.result = catalog(self.path)

    def test_actual_page_order_every_scope_and_no_source_rewrite(self):
        summary = self.result['summary']
        self.assertEqual(self.result['slides'][0]['part'], 'ppt/slides/slide2.xml')
        self.assertEqual(summary['slide_counts']['a:sp3d'], 5)
        self.assertEqual(summary['sp3d_owner_counts'], {'sp': 4, 'pic': 1})
        self.assertEqual(summary['sp3d_scope_counts'], {'spPr': 4, 'bodyPr': 1})
        self.assertTrue(summary['original_unchanged'])
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_scene_chain_images_and_effect_defaults(self):
        rows = self.result['effects']
        child = next(r for r in rows if r['owner']['id'] == '3')
        self.assertEqual(child['scene_relation'], 'nearest-group')
        self.assertEqual(child['effective_scene_candidate']['camera']['fov'], '2700000')
        self.assertEqual(child['ancestor_groups_nearest_first'][0]['transform']['attrs']['flipV'], '1')
        picture = next(r for r in rows if r['owner']['id'] == '5')
        self.assertEqual(picture['native_route'], 'non-native-picture')
        self.assertEqual(picture['spatial']['effective']['extrusionH'], '0')
        self.assertEqual(picture['spatial']['bottom']['effective'], {'w':'76200','h':'76200','prst':'circle'})
        self.assertFalse(picture['spatial']['top']['present'])
        text = next(r for r in rows if r['scope'] == 'bodyPr')
        self.assertEqual(text['mechanism_family'], 'text-or-other-3d')
        self.assertTrue(text['text']['has_text'])

    def test_normalized_signature_ignores_scale_and_colour_but_not_extrusion(self):
        rows = self.result['effects']
        a, b = (next(r for r in rows if r['owner']['id'] == str(i)) for i in (3,4))
        self.assertNotEqual(a['exact_parameter_signature'], b['exact_parameter_signature'])
        self.assertEqual(a['normalized_signature'], b['normalized_signature'])
        zero = next(r for r in rows if r['owner']['id'] == '8')
        self.assertNotEqual(a['normalized_signature'], zero['normalized_signature'])

    def test_coverage_maps_fields_and_refuses_to_overwrite_reports(self):
        cov = coverage(self.result)
        self.assertEqual(cov['fields']['scene3d/camera@fov']['"2700000"']['pages'], [2])
        self.assertEqual(cov['fields']['sp3d@extrusionH']['"0"']['pages'], [1])
        target = Path(self.temporary.name) / 'reports'
        write_reports(self.result, cov, target)
        self.assertEqual(json.loads((target/'catalog.json').read_text())['summary']['slide_count'],2)
        with self.assertRaises(FileExistsError):
            write_reports(self.result, cov, target)
        self.assertEqual(self.path.read_bytes(), self.original)
        cover = greedy_cover({1:{'a','b'},2:{'b','c'},3:{'a','b','c'}})
        self.assertEqual(cover['pages'],[3])
        self.assertEqual(cover['covered'],3)

    def test_compact_catalog_and_manifest_coverage_do_not_claim_rendering(self):
        cov = coverage(self.result)
        before = json.dumps(self.result, sort_keys=True)
        target = Path(self.temporary.name) / 'compact'
        write_reports(self.result, cov, target)
        self.assertEqual(json.dumps(self.result, sort_keys=True), before)
        saved = json.loads((target/'catalog.json').read_text())
        self.assertEqual(len(saved['records']), len(self.result['effects']))
        self.assertNotIn('effects', saved)
        self.assertIn('scene', saved['dictionaries'])
        self.assertFalse((target/'catalog-detailed.json').exists())
        report = compare_atlas(self.result, {'coverage': {'materials':['metal','warmMatte'],
            'cameras':['perspectiveFront'], 'light_rigs':['threePt'], 'bevel_presets':['circle'],
            'fov_deg':[45], 'contour_width_pt':[0]}})
        self.assertTrue(report['matches_all_observed_values'])
        self.assertFalse(report['powerpoint_verified_by_this_tool'])
        missing = compare_atlas(self.result, {'coverage': {'materials':['metal']}})
        self.assertEqual(missing['fields']['materials']['missing'], ['warmMatte'])

    def test_scene_signature_keeps_actual_fov_and_rotation(self):
        scene = next(r['effective_scene_candidate'] for r in self.result['effects']
                     if r['effective_scene_candidate'] is not None)
        before = scene_key(scene)
        scene['camera_effective']['fov'] = '3000000'
        self.assertNotEqual(signature(before), signature(scene_key(scene)))
        scene['camera_effective']['fov'] = '2700000'
        scene['camera_rotation'] = {'tag':'rot','attrs':{'lat':'600000','lon':'0','rev':'0'},'children':[]}
        self.assertNotEqual(signature(before), signature(scene_key(scene)))

    def test_theme_images_are_context_candidates_and_missing_parts_unresolved(self):
        with ZipFile(self.path) as package:
            parts = {n:package.read(n) for n in package.namelist()}
        parts['ppt/slides/_rels/slide2.xml.rels'] = f'<Relationships xmlns="{PKG}"><Relationship Id="rLayout" Type="{R}/slideLayout" Target="../slideLayouts/slideLayout1.xml"/></Relationships>'.encode()
        parts['ppt/slideLayouts/slideLayout1.xml'] = f'<p:sldLayout xmlns:p="{P}"/>'.encode()
        parts['ppt/slideLayouts/_rels/slideLayout1.xml.rels'] = f'<Relationships xmlns="{PKG}"><Relationship Id="rMaster" Type="{R}/slideMaster" Target="../slideMasters/slideMaster1.xml"/></Relationships>'.encode()
        parts['ppt/slideMasters/slideMaster1.xml'] = f'<p:sldMaster xmlns:p="{P}"/>'.encode()
        parts['ppt/slideMasters/_rels/slideMaster1.xml.rels'] = f'<Relationships xmlns="{PKG}"><Relationship Id="rTheme" Type="{R}/theme" Target="../theme/theme1.xml"/></Relationships>'.encode()
        parts['ppt/theme/theme1.xml'] = f'<a:theme xmlns:a="{A}"><a:themeElements><a:fmtScheme><a:fillStyleLst><a:blipFill><a:blip/></a:blipFill></a:fillStyleLst></a:fmtScheme></a:themeElements></a:theme>'.encode()
        target = Path(self.temporary.name)/'theme.pptx'
        def save():
            with ZipFile(target,'w',ZIP_DEFLATED) as package:
                for name,data in parts.items():package.writestr(name,data)
        save()
        result = catalog(target)
        row = next(r for r in result['effects'] if r['page']==1)
        self.assertEqual(row['native_route'],'native-subtree-in-image-context')
        self.assertFalse(row['dependency']['image_or_foreign'])
        self.assertTrue(result['slides'][0]['context']['scan_complete'])
        del parts['ppt/theme/theme1.xml']
        save()
        unresolved = catalog(target)
        self.assertEqual(unresolved['effects'][0]['native_route'],'native-subtree-context-unresolved')
        self.assertEqual(unresolved['slides'][0]['context']['missing_parts'],['ppt/theme/theme1.xml'])


if __name__ == '__main__':
    unittest.main()
