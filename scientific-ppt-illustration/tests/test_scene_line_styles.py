# SPDX-License-Identifier: MIT
"""Explicit stroke semantics without changing legacy scene output."""
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scene_compiler import SceneCompiler
from pptx_primitives import U

def scene(style):
    return {'schema_version':1,'page':{'width':800,'height':500},'style':style,
        'objects':[{'id':'curve','type':'path','geometry':{'commands':[['M',20,30],['L',80,70],['L',100,20]]}}]}

class SceneLineStyleTests(unittest.TestCase):
    def test_explicit_native_caps_join_alpha_and_miter_limit_scale_width_only(self):
        source=scene({'fill':None,'stroke':['123456',60],'line_width':2,
                      'line_cap':'round','line_join':'miter','miter_limit':4})
        source['objects']=[{'id':'assembly','type':'group','transform':{'scale':2},'children':source['objects']}]
        shape=SceneCompiler().compile(source).objects['curve']
        line=shape._element.xpath('.//a:ln')[0]
        self.assertEqual(line.get('w'),str(4*U));self.assertEqual(line.get('cap'),'rnd')
        self.assertEqual(line.find('{*}miter').get('lim'),'400000')
        self.assertEqual(line.find('.//{*}alpha').get('val'),'60000')

    def test_old_scenes_keep_canvas_line_without_added_caps_or_joins(self):
        shape=SceneCompiler().compile(scene({'stroke':'123456'})).objects['curve']
        line=shape._element.xpath('.//a:ln')[0]
        self.assertIsNone(line.get('cap'));self.assertFalse(line.xpath('a:miter | a:round | a:bevel'))

    def test_invalid_line_styles_are_rejected_before_emission(self):
        for style in ({'line_cap':'butt'},{'line_join':'mitre'},{'miter_limit':.5},
                      {'miter_limit':1001},{'miter_limit':True},{'line_cap':[]}):
            with self.subTest(style=style),self.assertRaises(ValueError):SceneCompiler().prepare(scene(style))

if __name__=='__main__':unittest.main()
