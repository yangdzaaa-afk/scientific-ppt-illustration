# SPDX-License-Identifier: MIT
"""Region algebra, native topology and composition through the scene compiler."""
import builtins
import copy
import importlib.util
from math import pi
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from audit_pptx import audit
from pptx import Presentation
from pptx_primitives import U
from scene_compiler import SceneCompiler,PreparedGeometry,default_registry

HAS_SHAPELY=importlib.util.find_spec('shapely') is not None


def rectangle(x=0,y=0,width=10,height=10):
    return {'op':'polygon','outer':[[x,y],[x+width,y],[x+width,y+height],[x,y+height]]}


def scene(geometry):
    return {'schema_version':1,'page':{'width':800,'height':500},
            'objects':[{'id':'region','type':'region','geometry':geometry}]}


def prepared(geometry):
    return SceneCompiler().prepare(scene(geometry))[3][0].geometry


def contours(commands):
    rings=[];ring=[]
    for row in commands:
        if row[0]=='M':ring=[row[1:]]
        elif row[0]=='L':ring.append(row[1:])
        elif row[0]=='Z':rings.append(tuple(ring));ring=[]
        else:raise AssertionError('Expected polygonal region path')
    return rings


def areas(commands):
    return [sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(ring,ring[1:]+ring[:1]))/2
            for ring in contours(commands)]


class SceneRegionDependencyTests(unittest.TestCase):
    def test_registration_and_basic_compiler_work_without_optional_backend(self):
        original=builtins.__import__
        def blocked(name,*args,**kwargs):
            if name=='shapely' or name.startswith('shapely.'):
                raise ImportError('deliberately unavailable optional package')
            return original(name,*args,**kwargs)
        with patch('builtins.__import__',side_effect=blocked):
            self.assertIn('region',default_registry().kinds)
            basic=scene(rectangle());basic['objects'][0].update(type='rect',
                geometry={'x':0,'y':0,'width':10,'height':10})
            self.assertEqual(len(SceneCompiler().compile(basic).objects),1)
            with self.assertRaisesRegex(ImportError,'optional Shapely'):
                SceneCompiler().prepare(scene(rectangle()))

    def test_expression_schema_and_whole_input_budgets_precede_kernel(self):
        invalid=[{'op':'unknown'}, {'op':[]}, {'op':'polygon','outer':[[0,0],[1,0],[1,1]],'surprise':1},
                 {'op':'polygon','outer':[[0,0,1],[1,0],[1,1]]},
                 {'op':'polygon','outer':[[0,0],[1,0],[1,1]],'holes':'no'},
                 {'op':'union','a':rectangle()},
                 {'op':'offset','input':rectangle(),'distance':1,'join':[]},
                 {'op':'offset','input':rectangle(),'distance':1,'quad_segs':1.5},
                 {'op':'offset','input':rectangle(),'distance':1,'quad_segs':65},
                 {'op':'offset','input':rectangle(),'distance':1,'mitre_limit':0},
                 {'op':'stroke','points':[[0,0],[1,0]],'width':0},
                 {'op':'stroke','points':[[0,0],[1,0]],'width':1,'cap':'bad'},
                 rectangle(1e300,0)]
        deep=rectangle()
        for _ in range(16):deep={'op':'offset','input':deep,'distance':1}
        invalid.append(deep)
        # A balanced tree reaches node 129 without exceeding the depth limit.
        tree=rectangle()
        for _ in range(7):tree={'op':'union','a':tree,'b':copy.deepcopy(tree)}
        invalid.append(tree)
        invalid.append({'op':'union','a':{'op':'polygon','outer':[[0,0]]*6000},
                        'b':{'op':'polygon','outer':[[0,0]]*4001}})
        for expression in invalid:
            with self.subTest(expression=str(expression)[:200]),patch('scene_regions._evaluate') as kernel:
                with self.assertRaises(ValueError):SceneCompiler().prepare(scene(expression))
                kernel.assert_not_called()

    def test_adapter_resource_declaration_preserves_old_constructor_and_is_validated(self):
        registry=default_registry()
        registry.register('legacy',lambda g,c:PreparedGeometry(None,(0,0,10,10)),
                          lambda c,n,p,s:c.rect(n,0,0,10,10,s['fill']))
        source=scene({});source['objects'][0]['type']='legacy'
        self.assertEqual(len(SceneCompiler(registry).compile(source).objects),1)
        for count in (-1,True,1.5):
            registry=default_registry()
            registry.register('bad',lambda g,c:PreparedGeometry(None,(0,0,10,10),count),lambda *args:None)
            source['objects'][0]['type']='bad'
            with self.assertRaisesRegex(ValueError,'path_commands'):SceneCompiler(registry).prepare(source)


@unittest.skipUnless(HAS_SHAPELY,'Optional Shapely geometry runtime is unavailable')
class SceneRegionGeometryTests(unittest.TestCase):
    def test_binary_algebra_has_expected_area_islands_and_command_cost(self):
        a=rectangle();b=rectangle(5,0)
        for op,area,islands in (('union',150,1),('intersection',50,1),('difference',50,1),('xor',100,2)):
            with self.subTest(op=op):
                result=prepared({'op':op,'a':a,'b':b})
                self.assertAlmostEqual(sum(areas(result.payload)),area)
                self.assertEqual(len(contours(result.payload)),islands)
                self.assertEqual(result.path_commands,len(result.payload))

    def test_true_hole_and_explicit_hole_have_opposite_winding(self):
        cut={'op':'difference','a':rectangle(width=20,height=20),'b':rectangle(5,5)}
        direct=rectangle(width=20,height=20)
        direct['holes']=[[[5,5],[15,5],[15,15],[5,15]]]
        for geometry in (cut,direct):
            result=prepared(geometry);signed=areas(result.payload)
            self.assertEqual(len(signed),2);self.assertAlmostEqual(sum(signed),300)
            self.assertGreater(signed[0],0);self.assertLess(signed[1],0)

    def test_offset_and_stroke_options_preserve_known_area(self):
        self.assertAlmostEqual(sum(areas(prepared({'op':'offset','input':rectangle(),
            'distance':2,'join':'mitre'}).payload)),196)
        for cap,area in (('flat',20),('square',24),('round',20+pi)):
            result=prepared({'op':'stroke','points':[[0,0],[10,0]],'width':2,
                             'cap':cap,'quad_segs':32,'join':'bevel','mitre_limit':4})
            self.assertAlmostEqual(sum(areas(result.payload)),area,delta=.002)

    def test_empty_intermediates_can_feed_union_but_final_empty_and_line_intersection_fail(self):
        empty={'op':'difference','a':rectangle(),'b':rectangle()}
        result=prepared({'op':'union','a':empty,'b':rectangle(20,0)})
        self.assertAlmostEqual(sum(areas(result.payload)),100)
        for expression in (empty,{'op':'offset','input':rectangle(),'distance':-10}):
            with self.assertRaisesRegex(ValueError,'final result is empty'):prepared(expression)
        with self.assertRaisesRegex(ValueError,'Non-polygonal'):
            prepared({'op':'intersection','a':rectangle(),'b':rectangle(10,0)})

    def test_local_operations_transform_once_and_anchor_dependencies_recompile(self):
        source=scene(rectangle())
        source['parameters']={'width':20,'gap':15}
        source['style']={'fill':'ABCDEF','stroke':'123456','line_width':.5}
        source['objects']=[
          {'id':'module','type':'group','transform':{'translate':[10,20],'scale':2},
           'layout':{'target':'base','self_anchor':'left','target_anchor':'right','offset':['gap',0]},
           'children':[{'id':'frame','type':'region','geometry':{'op':'difference',
             'a':{'op':'polygon','outer':[[0,0],['width',0],['width',20],[0,20]]},'b':rectangle(5,5,5,5)}}]},
          {'id':'base','type':'rect','geometry':{'x':100,'y':120,'width':60,'height':80}}]
        result=SceneCompiler().compile(source);shape=result.objects['frame']
        self.assertEqual((shape.left,shape.top,shape.width,shape.height),(175*U,140*U,40*U,40*U))
        self.assertEqual(str(shape.fill.fore_color.rgb),'ABCDEF')
        self.assertEqual(shape._element.xpath('.//a:ln')[0].get('w'),str(U))
        self.assertEqual(result.layout.bounds['frame'],(175,140,215,180))
        changed=copy.deepcopy(source);changed['objects'][1]['geometry']['width']=90
        rebuilt=SceneCompiler().compile(changed)
        self.assertEqual(rebuilt.objects['frame'].left-shape.left,30*U)
        changed['parameters']['width']=30
        self.assertEqual(SceneCompiler().compile(changed).objects['frame'].width,60*U)

    def test_compound_path_gradient_identity_and_hole_survive_save(self):
        source=scene({'op':'difference','a':rectangle(width=100,height=100),'b':rectangle(30,30,40,40)})
        source['objects'][0]['style']={'fill':{'stops':[[0,'FFFFFF',100],[100,'336677',80]],'angle':90}}
        result=SceneCompiler().compile(source);shape=result.objects['region']
        self.assertEqual(len(result.canvas.slide.shapes),1)
        self.assertEqual(len(shape._element.xpath('.//a:moveTo')),2)
        self.assertEqual(len(shape._element.xpath('.//a:close')),2)
        self.assertEqual(len(shape._element.xpath('.//a:gradFill')),1)
        self.assertFalse(shape._element.xpath('.//a:blip'))
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'region.pptx';result.canvas.save(path)
            reopened=Presentation(path).slides[0].shapes[0]
            self.assertEqual(len(reopened._element.xpath('.//a:moveTo')),2)
            check=audit(path,require_native=True)
            self.assertFalse(check['errors']);self.assertFalse(check['warnings'])
        self.assertEqual(result.record()['source_scene'],source)

    def test_region_and_ordinary_paths_share_full_scene_command_budget(self):
        source=scene(rectangle())
        source['objects'].append({'id':'line','type':'path','geometry':{'commands':[['M',20,0],['L',30,10]]}})
        with self.assertRaisesRegex(ValueError,'command budget'):SceneCompiler(max_path_commands=6).prepare(source)
        self.assertEqual(len(SceneCompiler(max_path_commands=7).compile(source).objects),2)
        hole=rectangle(width=20,height=20);hole['holes']=[rectangle(5,5)['outer']]
        with self.assertRaisesRegex(ValueError,'command budget'):SceneCompiler(max_path_commands=9).prepare(scene(hole))
        self.assertEqual(prepared(hole).path_commands,10)

    def test_native_precision_refuses_thin_walls_collapsed_vertices_and_island_contacts(self):
        invalid=[]
        wall=rectangle(width=10,height=10)
        wall['holes']=[[[.0001,1],[9,1],[9,9],[.0001,9]]]
        invalid.append(wall)
        invalid.append({'op':'polygon','outer':[[0,0],[.0001,0],[1,0],[1,1],[0,1]]})
        invalid.append({'op':'union','a':rectangle(),'b':rectangle(10.0001,10.0001)})
        for geometry in invalid:
            with self.subTest(geometry=geometry),self.assertRaisesRegex(ValueError,'native path precision'):
                prepared(geometry)
        with self.assertRaisesRegex(ValueError,'path viewport'):prepared(rectangle(width=.01,height=1))
        source=scene(rectangle());source['objects'][0]['transform']={'scale':1e-10}
        with self.assertRaisesRegex(ValueError,'collapses in EMU'):SceneCompiler().prepare(source)
        source=scene(rectangle());source['objects'][0]['transform']={'translate':[1e20,0]}
        with self.assertRaisesRegex(ValueError,'DrawingML'):SceneCompiler().prepare(source)

    def test_invalid_input_and_intermediate_vertex_explosion_are_rejected(self):
        bow={'op':'polygon','outer':[[0,0],[10,10],[0,10],[10,0]]}
        with self.assertRaisesRegex(ValueError,'Invalid polygon'):prepared(bow)
        outside=rectangle();outside['holes']=[rectangle(20,20)['outer']]
        with self.assertRaisesRegex(ValueError,'Invalid polygon'):prepared(outside)
        # A valid serrated edge with 2,602 input vertices expands beyond the
        # output budget when its round offset uses fine corner subdivision.
        expression={'op':'offset','distance':1,'quad_segs':64,'input':
                    {'op':'polygon','outer':[[i,(-1)**i] for i in range(2600)]+[[2599,5],[0,5]]}}
        with self.assertRaisesRegex(ValueError,'vertex budget'):prepared(expression)


if __name__=='__main__':unittest.main()
