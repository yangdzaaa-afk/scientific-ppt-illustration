# SPDX-License-Identifier: MIT
"""SVG path geometry participates in the existing native scene contract."""
import copy
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from audit_pptx import audit
from pptx import Presentation
from pptx_primitives import U
from scene_compiler import SceneCompiler


def scene(d):
    return {'schema_version':1,'page':{'width':800,'height':500},
            'objects':[{'id':'curve','type':'svg_path','geometry':{'d':d}}]}


class SceneSvgPathTests(unittest.TestCase):
    def test_matrix_precedes_nested_uniform_transform_and_style_inheritance(self):
        source=scene('M0 0H100V40H0Z');source['parameters']={'height':40}
        node=source['objects'][0];node['geometry']['matrix']=[0,1,-1,0,'height',0]
        source['objects']=[{'id':'assembly','type':'group','transform':{'translate':[20,30],'scale':2},
            'style':{'fill':'ABCDEF','stroke':'123456','line_width':.5},'children':[node]}]
        compiled=SceneCompiler().compile(source);shape=compiled.objects['curve']
        self.assertEqual((shape.left,shape.top,shape.width,shape.height),(20*U,30*U,80*U,200*U))
        self.assertEqual(str(shape.fill.fore_color.rgb),'ABCDEF')
        self.assertEqual(int(shape._element.xpath('.//a:ln')[0].get('w')),U)
        self.assertEqual(compiled.record()['source_scene'],source)

    def test_anchor_reprepare_translates_svg_geometry_and_dependent_labels(self):
        source=scene('M0 0H60V40H0Z')
        source['objects'][0]['layout']={'target':'base','self_anchor':'left','target_anchor':'right','offset':[20,0]}
        source['objects'].extend([
            {'id':'base','type':'rect','geometry':{'x':100,'y':150,'width':50,'height':80}},
            {'id':'label','type':'text','geometry':{'x':0,'y':0,'width':60,'height':20,'text':'Detail'},
             'layout':{'target':'curve','self_anchor':'top','target_anchor':'bottom','offset':[0,10]}}])
        original=SceneCompiler().compile(source)
        changed=copy.deepcopy(source);changed['objects'][1]['geometry']['width']+=45
        rebuilt=SceneCompiler().compile(changed)
        for identity in ('curve','label'):
            self.assertEqual(rebuilt.objects[identity].left-original.objects[identity].left,45*U)
        self.assertEqual(rebuilt.objects['curve'].top,original.objects['curve'].top)

    def test_arc_is_native_bezier_with_gradient_identity_and_no_media_on_save(self):
        source=scene('M100 0A100 60 0 0 1 -100 0A100 60 0 0 1 100 0Z')
        source['objects'][0]['transform']={'translate':[250,200]}
        source['objects'][0]['style']={'fill':{'stops':[[0,'D8E9ED',100],[100,'53808F',100]],'angle':90}}
        compiled=SceneCompiler().compile(source);shape=compiled.objects['curve']
        self.assertEqual(len(shape._element.xpath('.//a:cubicBezTo')),8)
        self.assertEqual(len(shape._element.xpath('.//a:close')),1)
        self.assertEqual(len(shape._element.xpath('.//a:gradFill')),1)
        self.assertIn('curve',shape._element.xml)
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/'svg.pptx';compiled.canvas.save(target)
            restored=Presentation(target).slides[0].shapes[0]
            self.assertEqual(len(restored._element.xpath('.//a:cubicBezTo')),8)
            result=audit(target,require_native=True)
            self.assertFalse(result['errors']);self.assertFalse(result['warnings'])
            self.assertEqual(result['package_image_usage'],{'pictures':0,'picture_fills':0,'blips':0})

    def test_svg_and_canvas_commands_share_scene_budget_after_arc_expansion(self):
        source=scene('M100 0A100 100 0 0 1 0 100')
        source['objects'].append({'id':'line','type':'path','geometry':{'commands':[['M',0,0],['L',10,10]]}})
        with self.assertRaisesRegex(ValueError,'command budget'):SceneCompiler(max_path_commands=4).prepare(source)
        self.assertEqual(len(SceneCompiler(max_path_commands=5).compile(source).objects),2)

    def test_matrix_and_arc_parameters_evaluate_with_rebuild(self):
        source=scene('M0 0H10V10H0Z');source['parameters']={'stretch':2,'segments':45}
        source['objects'][0]['geometry'].update(matrix=['stretch',0,0,1,50,80],arc_max_degrees='segments')
        first=SceneCompiler().compile(source)
        source['parameters']['stretch']=3
        self.assertEqual(SceneCompiler().compile(source).objects['curve'].width-first.objects['curve'].width,10*U)

    def test_malformed_unsupported_empty_and_degenerate_inputs_fail_preflight(self):
        invalid=[{'d':'M0 0L10 10','unknown':1},{'d':'M0 0L10 10','matrix':[1,0]},
            {'d':'M0 0L10 10','matrix':[1,0,0,0,0,0]},
            {'d':'M0 0L10 10','matrix':[1e308,0,0,1e308,0,0]},
            {'d':''},{'d':'M0 0'},{'d':'M0 0L0 0'}, {'d':'M0 0F10 20'},
            {'d':'M0 0M10 10Z'},{'d':'M0 0L0 0M10 10L10 10'},
            {'d':'M0 0L.05 10'},
            {'d':'M0 0L1 1','arc_max_degrees':0},
            {'d':'M0 0L1 1','matrix':[True,0,0,1,0,0]},
            {'d':'M0 0L1 1','matrix':[1,0,0,1,1e20,0]}]
        for geometry in invalid:
            source=scene('');source['objects'][0]['geometry']=geometry
            with self.subTest(geometry=geometry),self.assertRaises(ValueError):SceneCompiler().prepare(source)

    def test_minimum_viewport_requires_exact_authored_line_and_only_translations(self):
        from svg_import import import_svg
        def read(body,box='0 0 180 120'):
            return import_svg(f'<svg xmlns="http://www.w3.org/2000/svg" width="180" height="120" viewBox="{box}" '
                              f'fill="none" stroke="#123456">{body}</svg>')
        def line(d):return '<path id="p" d="'+d+'"/>'
        for d,shift,axis in [('M73.4 2L73.5 7','',0),('M66.6 2L66.7 7','',0),
                             ('M-73.4 7L-73.5 2','',0),('M2 73.4L7 73.5','',1),
                             ('M0 0L.1 5','translate(73.4 10)',0)]:
            with self.subTest(d=d,shift=shift):
                doc=read(f'<g transform="{shift}">'+line(d)+'</g>')
                node=doc['objects'][0]['children'][0]['children'][0]
                if d!='M66.6 2L66.7 7':self.assertTrue(node['geometry']['literal_translation_line'])
                shape=SceneCompiler().compile(doc).objects[node['id']]
                self.assertEqual((shape.width,shape.height)[axis],round(.1*U))
                native=shape._element.xpath('.//a:path')[0]
                self.assertEqual(native.get(('w','h')[axis]),'100')
                self.assertEqual({pt.get(('x','y')[axis]) for pt in native.xpath('.//a:pt')},{'0','100'})
        for body in [line('M73.400000000000002 2L73.5 7'),line('M73.4 2l.09999999999999 5'),
                     '<line x1="73.400000000000002" x2="73.5" y1="2" y2="7"/>',
                     '<polyline points="73.400000000000002,2 73.5,7"/>',
                     '<g transform="translate(73.4 2) scale(.99999999999999999)">'+line('M0 0L.1 5')+'</g>',
                     '<g transform="translate(73.4 2)">'+line('M0 0L.09999999999999999 5')+'</g>',
                     line('M73.4 2Q73.45 4 73.5 7'),line('M0 0L.0999 5'),
                     '<path stroke="none" fill="#123456" d="M73.4 2L73.5 7"/>']:
            with self.subTest(body=body),self.assertRaisesRegex(ValueError,'path viewport'):
                read(body)
        with self.assertRaisesRegex(ValueError,'path viewport'):
            read(line('M73.4 2L73.5 7'),'0 0 180.000000000000001 120')
        # Keep the source check on replay, including edits to a saved flagged scene.
        doc=read(line('M73.4 2L73.5 7')); node=doc['objects'][0]['children'][0]
        node['geometry']['d']='M73.400000000000002 2L73.5 7'
        with self.assertRaisesRegex(ValueError,'path viewport'):SceneCompiler().prepare(doc)

    def test_exact_axis_line_does_not_get_rejected_as_a_thin_region(self):
        source=scene('M10 20h100');source['objects'][0]['style']={'fill':None,'stroke':'123456'}
        shape=SceneCompiler().compile(source).objects['curve']
        self.assertEqual(len(shape._element.xpath('.//a:lnTo')),1)


if __name__=='__main__':unittest.main()
