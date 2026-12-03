# SPDX-License-Identifier: MIT
"""Observable SVG transform order and viewport alignment invariants."""
from math import sqrt
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from svg_transforms import IDENTITY,multiply,parse_transform,similarity_scale,viewport_transform


def point(matrix,x,y):
    a,b,c,d,e,f=matrix
    return a*x+c*y+e,b*x+d*y+f


class SvgTransformTests(unittest.TestCase):
    def assertPoint(self,actual,expected):
        for a,b in zip(actual,expected):self.assertAlmostEqual(a,b,places=10)

    def test_list_order_and_parent_child_composition(self):
        matrix=parse_transform('translate(10 20) scale(2 3)')
        self.assertPoint(point(matrix,4,5),(18,35))
        self.assertPoint(point(parse_transform('scale(2 3) translate(10 20)'),4,5),(28,75))
        child=parse_transform('translate(-3 4)')
        self.assertPoint(point(multiply(matrix,child),4,5),point(matrix,*point(child,4,5)))

    def test_rotate_about_pivot_leaves_pivot_fixed(self):
        matrix=parse_transform('rotate(90 12 30)')
        self.assertPoint(point(matrix,12,30),(12,30))
        self.assertPoint(point(matrix,17,30),(12,35))
        self.assertPoint(point(parse_transform('rotate(-270)'),1,0),(0,1))

    def test_matrix_translate_scale_and_reflection_syntax(self):
        self.assertEqual(parse_transform('matrix(1,2,3,4,5,6)'),(1,2,3,4,5,6))
        self.assertEqual(parse_transform('translate(2e1 -3.5)'),(1,0,0,1,20,-3.5))
        self.assertEqual(parse_transform('scale(-2)'),(-2,0,0,-2,0,0))
        self.assertEqual(parse_transform(' \n\t\f'),IDENTITY)
        self.assertEqual(parse_transform('translate(.5,.6)'),(1,0,0,1,.5,.6))
        self.assertPoint(point(parse_transform('translate(2), scale(3)'),1,2),(5,6))

    def test_skew_maps_known_points(self):
        self.assertPoint(point(parse_transform('skewX(45)'),2,3),(5,3))
        self.assertPoint(point(parse_transform('skewY(-45)'),2,3),(2,1))

    def test_viewbox_default_center_and_negative_origin(self):
        matrix=viewport_transform((-10,-20,100,50),400,300)
        self.assertPoint(point(matrix,-10,-20),(0,50))
        self.assertPoint(point(matrix,90,30),(400,250))
        self.assertPoint(point(matrix,40,5),(200,150))

    def test_all_nine_alignments_and_none(self):
        factors={'Min':0,'Mid':.5,'Max':1}
        for x,fx in factors.items():
            for y,fy in factors.items():
                alignment='x'+x+'Y'+y
                with self.subTest(alignment=alignment):
                    matrix=viewport_transform((10,20,100,50),300,300,alignment+' meet')
                    self.assertPoint(point(matrix,10,20),(0,150*fy))
                    matrix=viewport_transform((10,20,50,100),300,300,alignment)
                    self.assertPoint(point(matrix,10,20),(150*fx,0))
        matrix=viewport_transform((10,20,100,50),300,300,'none')
        self.assertPoint(point(matrix,10,20),(0,0))
        self.assertPoint(point(matrix,110,70),(300,300))
        self.assertEqual(matrix,viewport_transform((10,20,100,50),300,300,'none meet'))

    def test_similarity_strokes_accept_rotation_and_reflection_but_reject_affine_distortion(self):
        self.assertAlmostEqual(similarity_scale(parse_transform('translate(100 80) rotate(33) scale(2)')),2)
        self.assertAlmostEqual(similarity_scale((0,3,3,0,5,6)),3)
        self.assertAlmostEqual(similarity_scale((1,1,-1,1,0,0)),sqrt(2))
        for matrix in ((2,0,0,3,0,0),(1,0,1,1,0,0),(1,0,0,0,0,0)):
            with self.subTest(matrix=matrix),self.assertRaises(ValueError):similarity_scale(matrix)

    def test_malformed_and_unsupported_lists_are_rejected(self):
        invalid=['translate()','translate(1 2 3)','rotate(1 2)','matrix(1 2 3 4 5)',
            'Scale(2)','skew(30)','translate(1,,2)','translate(1,)','translate(,1)',
            ',scale(2)','scale(2),','scale(2),,translate(1)','scale(2))','scale(2',
            'scale 2','scale(0)','matrix(1 2 2 4 0 0)','scale(1e-300)',
            'translate(1e-999)','skewX(90)','translate(NaN)','translate(1e999)',
            'translate(1px)','scale(2)garbage','scale(2)\vscale(3)',
            'translate(10-20)','translate(.5.6)','translate(1)scale(2)',
            'translate(1)'*65,' '*4097,None]
        for text in invalid:
            with self.subTest(text=str(text)[:70]),self.assertRaises(ValueError):parse_transform(text)

    def test_invalid_viewboxes_and_unrepresentable_products_fail(self):
        invalid=[((0,0,0,10),100,100,'none'),((0,0,10,-1),100,100,'none'),
            ((0,0,10,10),0,100,'none'),((0,0,10,10),100,100,'xMidYMid slice'),
            ((0,0,10,10),100,100,'none slice'),((0,0,10,10),100,100,''),
            ((0,0,10,10),100,100,'defer xMidYMid'),((0,0,10,10),100,100,'left'),
            ((0,0,10,10),100,100,'xMidYMid\vmeet'),((0,0,10,10),100,100,'xMidYMid\u00a0meet'),
            ((0,0,1e-300,1),100,100,'none'),((0,0,True,10),100,100,'none')]
        for args in invalid:
            with self.subTest(args=args),self.assertRaises(ValueError):viewport_transform(*args)
        with self.assertRaises(ValueError):multiply((1e9,0,0,1e9,0,0),(1e9,0,0,1e9,0,0))
        for matrix in ((1,0,0,1,0),[1,0,0,1,True,0],(1,0,0,1,float('inf'),0)):
            with self.assertRaises(ValueError):multiply(matrix,IDENTITY)


if __name__=='__main__':unittest.main()
