# SPDX-License-Identifier: MIT
"""SVG path grammar, reflection semantics and independently sampled arc geometry."""
from math import cos,hypot,pi,sin,sqrt
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from svg_paths import parse_svg_path


def cubic(start,row,t):
    a,b,end=row[1:3],row[3:5],row[5:7];s=1-t
    return tuple(s*s*s*x+3*s*s*t*y+3*s*t*t*z+t*t*t*w for x,y,z,w in zip(start,a,b,end))


class SvgPathTests(unittest.TestCase):
    def test_moveto_relative_implicit_pairs_close_and_following_draw_reset_current(self):
        self.assertEqual(parse_svg_path('m10 20 30 40 -5,-6z l7 8'),
            (('M',10,20),('L',40,60),('L',35,54),('Z',),('L',17,28)))
        self.assertEqual(parse_svg_path('M10 10h30v40H5V2Z'),
            (('M',10,10),('L',40,10),('L',40,50),('L',5,50),('L',5,2),('Z',)))

    def test_number_grammar_signs_exponents_and_compact_decimal_pairs(self):
        self.assertEqual(parse_svg_path('M.5-.25L1e2+2E-1 3.4.5'),
            (('M',.5,-.25),('L',100,.2),('L',3.4,.5)))
        self.assertEqual(parse_svg_path(' \n\t\f '),())
        self.assertEqual(parse_svg_path('M0 0'),(('M',0,0),))
        self.assertEqual(parse_svg_path('M0\f0L1\f2'),(('M',0,0),('L',1,2)))

    def test_cubic_smooth_reflection_and_reset_after_other_commands(self):
        commands=parse_svg_path('M10 20 c10 0 20 10 30 20 s20 10 30 0 l10 0 s5 5 10 10')
        self.assertEqual(commands[1],('C',20,20,30,30,40,40))
        self.assertEqual(commands[2],('C',50,50,60,50,70,40))
        self.assertEqual(commands[4],('C',80,40,85,45,90,50))
        self.assertEqual(parse_svg_path('M0 0S1 2 3 4')[1],('C',0,0,1,2,3,4))

    def test_quadratic_smooth_reflection_and_reset_after_close_or_arc(self):
        commands=parse_svg_path('M10 20q10 20 30 0t30 0z t5 5')
        self.assertEqual(commands[1],('Q',20,40,40,20))
        self.assertEqual(commands[2],('Q',60,0,70,20))
        self.assertEqual(commands[4],('Q',10,20,15,25))
        self.assertEqual(parse_svg_path('M0 0Q1 2 3 4A1 1 0 0 1 3 4T5 6')[-1],('Q',3,4,5,6))

    def test_compact_arc_flags_and_relative_endpoints_are_equivalent(self):
        separated=parse_svg_path('M0 0A10 10 0 0 1 10 10')
        self.assertEqual(separated,parse_svg_path('M0 0A10,10,0,0110,10'))
        relative=parse_svg_path('M20 30a10 10 0 0110 10')
        for expected,actual in zip(separated,relative):
            self.assertEqual(expected[0],actual[0])
            for i,(a,b) in enumerate(zip(expected[1:],actual[1:])):
                self.assertAlmostEqual(b-a,20 if i%2==0 else 30)

    def test_circle_arcs_sweep_direction_large_flag_and_cubic_approximation(self):
        for sweep in (0,1):
            small=parse_svg_path(f'M10 0A10 10 0 0 {sweep} 0 10')
            large=parse_svg_path(f'M10 0A10 10 0 1 {sweep} 0 10')
            self.assertEqual((len(small),len(large)),(3,7))
            # Sweep 1 minor arc uses the origin as circle center. Sweep 0
            # minor arc uses (10,10), as required by endpoint arc geometry.
            center=(0,0) if sweep else (10,10)
            start=(10,0)
            for row in small[1:]:
                for step in range(21):
                    x,y=cubic(start,row,step/20)
                    self.assertLess(abs(hypot(x-center[0],y-center[1])-10),.00005)
                start=row[-2:]
            self.assertEqual(small[-1][-2:],(0,10))
        self.assertGreater(parse_svg_path('M10 0A10 10 0 0 1 0 10')[1][2],0)
        self.assertLess(parse_svg_path('M10 0A10 10 0 0 0 0 10')[1][1],10)

    def test_rotated_ellipse_points_follow_analytic_geometry(self):
        phi=pi/6;rx,ry=40,15;cx,cy=100,80
        def point(theta):return (cx+rx*cos(phi)*cos(theta)-ry*sin(phi)*sin(theta),
                                 cy+rx*sin(phi)*cos(theta)+ry*cos(phi)*sin(theta))
        start,end=point(0),point(pi/2)
        commands=parse_svg_path(f'M{start[0]} {start[1]}A40 15 30 0 1 {end[0]} {end[1]}')
        before=start
        for row in commands[1:]:
            for step in range(21):
                x,y=cubic(before,row,step/20);dx,dy=x-cx,y-cy
                u=(cos(phi)*dx+sin(phi)*dy)/rx;v=(-sin(phi)*dx+cos(phi)*dy)/ry
                self.assertLess(abs(u*u+v*v-1),.00001)
            before=row[-2:]
        self.assertEqual(commands[-1][-2:],end)

    def test_arc_radius_correction_absolute_radii_and_degenerate_cases(self):
        corrected=parse_svg_path('M0 0A1 1 0 0 1 10 0')
        self.assertEqual(corrected,parse_svg_path('M0 0A-5 -5 0 0 1 10 0'))
        self.assertEqual(len(corrected),5)
        self.assertEqual(parse_svg_path('M0 0A0 5 30 0 1 10 20'),(('M',0,0),('L',10,20)))
        self.assertEqual(parse_svg_path('M1 2A5 6 30 1 0 1 2'),(('M',1,2),))
        tiny=parse_svg_path('M0 0A1e-300 1e-300 0 0 1 10 0')
        self.assertEqual(tiny[-1][-2:],(10,0))
        with self.assertRaisesRegex(ValueError,'numerical range'):
            parse_svg_path('M0 0A1e-320 1e-320 0 0 1 10 0')

    def test_malformed_input_is_rejected_instead_of_partial_rendering(self):
        invalid=('L1 2','M,1 2','M1 2,','M1,,2','M1 2,L3 4','M1','M0 0L1 2 3',
            'M0 0R1 2','M0 0Z1 2','M0 0A1 1 001 2 3','M0 0A1 1 0 2 0 3 4',
            'M0 0A1 1 0 0.0 1 3 4','M0 0A1 1 0 0 1 3','M0 0L1e 2',
            'M0 0Lnan 2','M0 0L1e9999 2','M0 0L1e-9999 2','M0 0L1\v2',
            'M0 0L3000000000 2','M0 0X','M0 0, Z')
        for source in invalid:
            with self.subTest(source=source),self.assertRaises(ValueError):parse_svg_path(source)
        with self.assertRaisesRegex(ValueError,'valid Unicode'):parse_svg_path('M0 0\ud800')

    def test_budgets_include_omitted_arcs_and_generated_cubics(self):
        with self.assertRaisesRegex(ValueError,'parsed command budget'):
            parse_svg_path('M0 0A1 1 0 0 1 0 0 1 1 0 0 1 0 0',max_commands=2)
        with self.assertRaisesRegex(ValueError,'emitted command budget'):
            parse_svg_path('M0 0A5 5 0 0 1 10 0',max_commands=4)
        self.assertEqual(len(parse_svg_path('M0 0A5 5 0 0 1 10 0',arc_max_degrees=90)),3)
        with self.assertRaisesRegex(ValueError,'input budget'):parse_svg_path(' '*1000001)
        for kwargs in ({'max_commands':True},{'max_commands':0},{'max_commands':20001},
                       {'arc_max_degrees':0},{'arc_max_degrees':91},{'arc_max_degrees':float('nan')}):
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):parse_svg_path('M0 0',**kwargs)


if __name__=='__main__':unittest.main()
