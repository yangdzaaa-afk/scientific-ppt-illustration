# SPDX-License-Identifier: MIT
"""Explicit native custom dash, persistence, inheritance and rejection boundaries."""
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

from lxml import etree
from pptx import Presentation

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scene_compiler import SceneCompiler
from scene_diff import diff_scenes
from advanced_drawingml import set_stroke
from pptx_primitives import Canvas, U

def path(identity='path',style=None):
    obj={'id':identity,'type':'path','geometry':{'commands':[['M',20,30],['L',90,30],['C',100,50,110,40,130,80]]}}
    if style is not None:obj['style']=style
    return obj

def scene(style=None,objects=None):
    spec={'schema_version':1,'page':{'width':800,'height':500},
          'objects':objects or [path()]}
    if style is not None:spec['style']=style
    return spec

def line(shape):
    return shape._element.xpath('./p:spPr/a:ln')[0]

def dashes(shape):
    return [(int(item.get('d')),int(item.get('sp'))) for item in line(shape).xpath('a:custDash/a:ds')]

class SceneCustomDashTests(unittest.TestCase):
    def test_native_dashes_preserve_geometry_color_alpha_width_and_marker_after_reopen(self):
        obj=path()
        obj['geometry']['end_marker']={'type':'triangle','width':'lg','length':'sm'}
        # Endpoint marker intentionally keeps its existing opaque RGB contract.
        style={'fill':None,'stroke':'123456','line_width':4,'line_cap':'round',
               'line_join':'miter','miter_limit':3,'line_dash':[400000,200000,100000,200000]}
        spec=scene(style,[{'id':'assembly','type':'group','transform':{'scale':2},'children':[obj]}])
        saved_source=deepcopy(spec)
        compiled=SceneCompiler().compile(spec)
        reference=deepcopy(spec);reference['style'].pop('line_dash')
        undashed=SceneCompiler().compile(reference).objects['path']
        dashed=compiled.objects['path']
        self.assertEqual(etree.tostring(dashed._element.spPr.find('{*}custGeom')),
                         etree.tostring(undashed._element.spPr.find('{*}custGeom')))
        self.assertEqual(spec,saved_source)
        self.assertEqual(compiled.source,saved_source)
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/'dash.pptx';compiled.canvas.save(target)
            restored=Presentation(target).slides[0].shapes[0].shapes[0]
            self.assertEqual(restored.name,'path')
            self.assertEqual(dashes(restored),[(400000,200000),(100000,200000)])
            stroke=line(restored)
            self.assertEqual(stroke.get('w'),str(8*U))
            self.assertEqual(stroke.get('cap'),'rnd')
            self.assertEqual(stroke.find('{*}miter').get('lim'),'300000')
            self.assertEqual(stroke.find('{*}tailEnd').attrib,{'type':'triangle','w':'lg','len':'sm'})
            self.assertEqual(stroke.find('.//{*}srgbClr').get('val'),'123456')
            self.assertIsNone(stroke.find('{*}prstDash'))
            self.assertEqual([n.tag.rsplit('}',1)[-1] for n in stroke],
                             ['solidFill','custDash','miter','headEnd','tailEnd'])
            self.assertEqual(len(restored._element.xpath('.//a:pathLst/a:path')),1)

    def test_group_inheritance_theme_and_null_reset_preserve_other_primitives(self):
        spec=scene({'stroke':'accent2','line_dash':[300000,200000]},[
            {'id':'group','type':'group','style':{'line_width':3},'children':[
                path('first'),path('second',{'line_dash':None,'stroke':['ABCDEF',55]}),
                {'id':'svg','type':'svg_path','geometry':{'d':'M 21 30 L 42 70'},
                 'style':{'stroke':['112233',60]}},
                {'id':'rectangle','type':'rect','geometry':{'x':100,'y':100,'width':30,'height':30},
                 'style':{'line_dash':None}}]}])
        spec['theme']={'accent2':'42A1B3'}
        compiled=SceneCompiler().compile(spec)
        self.assertEqual([shape.name for shape in compiled.canvas.slide.shapes[0].shapes],
                         ['first','second','svg','rectangle'])
        self.assertEqual(dashes(compiled.objects['first']),[(300000,200000)])
        self.assertEqual(line(compiled.objects['first']).find('.//{*}schemeClr').get('val'),'accent2')
        self.assertEqual(dashes(compiled.objects['svg']),[(300000,200000)])
        self.assertEqual(line(compiled.objects['svg']).find('.//{*}alpha').get('val'),'60000')
        for identity in ('second','rectangle'):
            stroke=line(compiled.objects[identity])
            self.assertFalse(stroke.xpath('a:prstDash | a:custDash'))
            self.assertIsNone(stroke.get('cap'))

    def test_bad_sequences_and_nondrawable_or_invisible_styles_fail_preflight(self):
        for pattern in ([],[3],[3,2,1],[3,2,1,2,4,2],[3,2,1,4],
                        [0,2],[-1,2],[True,2],[1.,2],['3',2],[10_000_001,2],
                        'dash',{'d':300000,'sp':200000}):
            with self.subTest(pattern=pattern),self.assertRaises(ValueError):
                SceneCompiler().prepare(scene({'stroke':'123456','line_dash':pattern}))
        # Explicit invalid root values remain invalid even if all descendants
        # reset their own effective dash to null.
        with self.assertRaises(ValueError):
            SceneCompiler().prepare(scene({'line_dash':[0,2]},[path(style={'line_dash':None})]))
        for bad in ({'stroke':None},{'stroke':['123456',0]},{'stroke':['123456',.00001]},
                    {'line_width':0},{'line_width':.000001},{'stroke':{'stops':[[0,'123456',100],[100,'123456',100]]}}):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                SceneCompiler().prepare(scene({'stroke':'123456','line_dash':[300000,200000],**bad}))
        for obj in ({'id':'rectangle','type':'rect','geometry':{'x':100,'y':100,'width':30,'height':30}},
                    {'id':'ellipse','type':'ellipse','geometry':{'x':100,'y':100,'width':30,'height':30}},
                    {'id':'ribbon','type':'path','geometry':{'commands':[['M',1,2],['L',10,20]],'ribbon':{'width':3}}},
                    {'id':'move-only','type':'path','geometry':{'commands':[['M',1,2],['M',10,20]]}},
                    {'id':'degenerate','type':'path','geometry':{'commands':[['M',1,2],['L',1,2],['M',10,20],['Z']]}}):
            with self.subTest(obj=obj),self.assertRaises(ValueError):
                SceneCompiler().prepare(scene({'stroke':'ABCDEF','line_dash':[300000,200000]},[obj]))

    def test_real_scene_diff_tracks_effective_dash_changes_and_solid_reset(self):
        base=scene({'stroke':'123456'},[{'id':'assembly','type':'group','children':[
            path('primary'),path('always-solid',{'line_dash':None}),
            {'id':'svg','type':'svg_path','geometry':{'d':'M 21 30 L 42 70'}}]}])
        dashed=deepcopy(base)
        dashed['objects'][0]['style']={'line_dash':[300000,200000]}
        revised=deepcopy(dashed)
        revised['objects'][0]['style']['line_dash']=[400000,200000,100000,200000]
        reset=deepcopy(revised)
        reset['objects'][0]['style']['line_dash']=None
        for before,after in ((base,dashed),(dashed,revised),(revised,reset)):
            report=diff_scenes(before,after)
            self.assertEqual(report['affected_ids'],['primary','svg'])
            self.assertEqual(report['replacement_ids'],['primary','svg'])
            changes={row['scene_id']:row for row in report['changes']}
            for identity in ('primary','svg'):
                self.assertEqual(changes[identity]['effective_changes'],['style'])
            self.assertNotIn('always-solid',changes)
        self.assertEqual(diff_scenes(base,reset)['affected_ids'],[])
        self.assertEqual(diff_scenes(dashed,deepcopy(dashed))['changes'],[])

    def test_native_writer_atomic_and_default_output_control(self):
        canvas=Canvas()
        shape=canvas.path('solid',[('M',10,10),('L',80,30)],None,'123456',2)
        before=etree.tostring(shape._element)
        for bad in ({'dash':[300000,200000,100000,300000]},{'dash':[0,3]},
                    {'dash':[3,2],'color':None},{'dash':[3,2],'width':0}):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                set_stroke(shape,**bad)
            self.assertEqual(etree.tostring(shape._element),before)
        rect=canvas.rect('solid rect',150,150,50,50,'123456')
        old=etree.tostring(rect._element)
        with self.assertRaises(ValueError):set_stroke(rect,dash=[300000,200000])
        self.assertEqual(etree.tostring(rect._element),old)
        source=scene({'stroke':'123456','line_width':2})
        solid=SceneCompiler().compile(source).objects['path']
        self.assertEqual(etree.tostring(line(solid)),etree.tostring(line(shape)))
        reset=SceneCompiler().compile(scene({'stroke':'123456','line_width':2,'line_dash':None})).objects['path']
        self.assertEqual(etree.tostring(line(reset)),etree.tostring(line(solid)))
        set_stroke(shape,dash=[300000,200000])
        self.assertEqual(dashes(shape),[(300000,200000)])
        set_stroke(shape,dash='dash')
        self.assertFalse(dashes(shape))
        self.assertEqual(line(shape).find('{*}prstDash').get('val'),'dash')

if __name__=='__main__':unittest.main()
