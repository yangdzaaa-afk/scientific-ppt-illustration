# SPDX-License-Identifier: MIT
"""Area, topology and editable-path invariants of optional planar operations."""
import builtins
import importlib.util
from math import isclose, pi
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import planar_geometry as planar

HAS_SHAPELY=importlib.util.find_spec('shapely') is not None


def rectangle(x,y,w,h):
    return planar.PolygonRegion(((x,y),(x+w,y),(x+w,y+h),(x,y+h)))


def signed_area(points):
    return sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(points,points[1:]+points[:1]))/2


class OptionalDependencyTests(unittest.TestCase):
    def test_import_and_empty_region_work_without_optional_backend(self):
        original=builtins.__import__
        def blocked(name,*args,**kwargs):
            if name=='shapely' or name.startswith('shapely.'):
                raise ImportError('deliberately unavailable optional package')
            return original(name,*args,**kwargs)
        with patch('builtins.__import__',side_effect=blocked):
            spec=importlib.util.spec_from_file_location('isolated_planar_geometry',planar.__file__)
            isolated=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(isolated)
            self.assertEqual(isolated.PolygonRegion.empty().to_commands(),[])
            with self.assertRaisesRegex(ImportError,'optional Shapely'):
                isolated.PolygonRegion(((0,0),(10,0),(10,10),(0,10)))

    def test_coordinate_iterables_are_read_with_fixed_dimension_bounds(self):
        def guarded_coordinates():
            for coordinate in (0,1,2):
                yield coordinate
            raise AssertionError('coordinate reader consumed beyond dimension plus one')
        with self.assertRaisesRegex(ValueError,'2D points'):
            planar.PolygonRegion((guarded_coordinates(),(10,0),(10,10),(0,10)))
        with self.assertRaisesRegex(ValueError,'two coordinates'):
            planar.PolygonRegion.empty().to_commands(origin=guarded_coordinates())


@unittest.skipUnless(HAS_SHAPELY,'Optional Shapely geometry runtime is unavailable')
class PlanarGeometryTests(unittest.TestCase):
    def test_large_world_translation_preserves_area_and_opposite_hole_winding(self):
        from math import fsum
        def stable(ring):
            x0,y0=ring[0];p=tuple((x-x0,y-y0) for x,y in ring)
            return fsum(a[0]*b[1]-b[0]*a[1] for a,b in zip(p,p[1:]+p[:1]))/2
        for shift in (0,1e9,1e12):
            shell=((shift,shift),(shift+100,shift),(shift+100,shift+100),(shift,shift+100))
            hole=((shift+1,shift+1),(shift+4,shift+1),(shift+4,shift+4),(shift+1,shift+4))
            region=planar.PolygonRegion(shell,[hole])
            self.assertAlmostEqual(region.area,9991)
            outside,holes=region.polygons[0]
            self.assertGreater(stable(outside),0)
            self.assertLess(stable(holes[0]),0)
            self.assertAlmostEqual(rectangle(shift,shift,1,1).area,1)

    def test_overlap_operations_have_exact_area_and_island_counts(self):
        a=rectangle(0,0,10,10);b=rectangle(5,0,10,10)
        self.assertAlmostEqual(planar.union(a,b).area,150)
        self.assertAlmostEqual(planar.intersection(a,b).area,50)
        self.assertAlmostEqual(planar.difference(a,b).area,50)
        symmetric=planar.xor(a,b)
        self.assertAlmostEqual(symmetric.area,100)
        self.assertEqual(symmetric.island_count,2)
        remote=rectangle(25,0,5,5)
        self.assertEqual(planar.union(a,remote).island_count,2)
        self.assertTrue(planar.intersection(a,remote).is_empty)

    def test_difference_creates_hole_with_opposite_winding_and_removal_is_empty(self):
        outer=rectangle(0,0,20,20);inner=rectangle(5,5,10,10)
        frame=planar.difference(outer,inner)
        self.assertEqual(frame.hole_count,1)
        self.assertAlmostEqual(frame.area,300)
        shell,holes=frame.polygons[0]
        self.assertGreater(signed_area(shell),0)
        self.assertLess(signed_area(holes[0]),0)
        commands=frame.to_commands(origin=(10,20),scale=2)
        self.assertEqual(sum(command[0]=='M' for command in commands),2)
        self.assertEqual(sum(command[0]=='Z' for command in commands),2)
        self.assertTrue(planar.difference(outer,outer).is_empty)

    def test_positive_negative_offsets_and_erasure_have_known_square_area(self):
        square=rectangle(0,0,10,10)
        self.assertAlmostEqual(planar.offset(square,2,join='mitre').area,196)
        self.assertAlmostEqual(planar.offset(square,-2,join='mitre').area,36)
        self.assertTrue(planar.offset(square,-6).is_empty)
        round_area=planar.offset(square,1,quad_segs=32).area
        self.assertTrue(isclose(round_area,140+pi,abs_tol=.002))

    def test_stroke_caps_match_area_and_closed_polyline_retains_its_final_segment(self):
        line=((0,0),(10,0))
        self.assertAlmostEqual(planar.stroke_to_region(line,2,cap='flat').area,20)
        self.assertAlmostEqual(planar.stroke_to_region(line,2,cap='square').area,24)
        self.assertTrue(isclose(planar.stroke_to_region(line,2,cap='round',quad_segs=32).area,
                                20+pi,abs_tol=.002))
        closed=planar.stroke_to_region(((0,0),(10,0),(10,10),(0,10),(0,0)),2,
                                       cap='flat',join='mitre')
        self.assertEqual(closed.hole_count,1)
        self.assertAlmostEqual(closed.area,80)

    def test_simplify_removes_collinear_vertices_without_losing_holes_or_islands(self):
        a=planar.PolygonRegion(((0,0),(5,0),(10,0),(10,10),(0,10)),
                              holes=(((3,3),(3,7),(7,7),(7,3)),))
        region=planar.union(a,rectangle(20,0,4,4))
        simple=planar.simplify(region,.1)
        self.assertEqual((simple.island_count,simple.hole_count),(2,1))
        self.assertAlmostEqual(simple.area,region.area)
        self.assertLess(simple.vertex_count,region.vertex_count)

    def test_invalid_input_lower_dimensions_and_budgets_are_explicitly_rejected(self):
        invalid=[((0,0),(10,10),(0,10),(10,0)),
                 ((0,0),(1,0),(float('nan'),1)),((0,0),(1,0),(2,0))]
        for ring in invalid:
            with self.subTest(ring=ring),self.assertRaises(ValueError):
                planar.PolygonRegion(ring)
        with self.assertRaisesRegex(ValueError,'Invalid polygon'):
            planar.PolygonRegion(((0,0),(10,0),(10,10),(0,10)),
                                  holes=(((20,20),(25,20),(25,25),(20,25)),))
        with self.assertRaisesRegex(ValueError,'Non-polygonal result'):
            planar.intersection(rectangle(0,0,10,10),rectangle(10,0,10,10))
        # An area plus a touching edge is a GeometryCollection. Losing its edge
        # would change the source topology, so this must also be an explicit error.
        islands=planar.union(rectangle(0,0,10,10),rectangle(20,0,10,10))
        with self.assertRaisesRegex(ValueError,'Non-polygonal result GeometryCollection'):
            planar.intersection(islands,rectangle(5,0,15,10))
        with self.assertRaisesRegex(ValueError,'budget'):
            planar.PolygonRegion(((0,0),(10,0),(10,10),(0,10)),max_vertices=3)
        with self.assertRaisesRegex(ValueError,'budget'):
            planar.offset(rectangle(0,0,10,10),2,quad_segs=8,max_vertices=8)
        for options in ({'width':0},{'width':float('inf')},{'width':2,'join':'miter'},
                        {'width':2,'quad_segs':1000}):
            with self.subTest(options=options),self.assertRaises(ValueError):
                planar.stroke_to_region(((0,0),(10,0)),**options)

    def test_native_roundtrip_preserves_compound_hole_and_no_image_dependency(self):
        from pptx_primitives import Canvas
        from pptx import Presentation
        from audit_pptx import audit
        canvas=Canvas()
        frame=planar.difference(rectangle(10,10,100,100),rectangle(35,35,50,50))
        shape=planar.draw_region(canvas,'Editable real aperture',frame,'9CBBC8')
        self.assertEqual(shape.name,'Editable real aperture')
        count=len(canvas.slide.shapes)
        self.assertIsNone(planar.draw_region(canvas,'Empty',planar.PolygonRegion.empty(),'9CBBC8'))
        self.assertEqual(len(canvas.slide.shapes),count)
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/'planar-frame.pptx';canvas.save(target)
            restored=Presentation(target).slides[0].shapes[0]
            self.assertEqual(len(restored._element.xpath('.//a:custGeom')),1)
            self.assertEqual(len(restored._element.xpath('.//a:close')),2)
            report=audit(target,require_native=True)
            self.assertEqual(report['errors'],[])

    def test_invalid_styles_fail_before_any_native_shape_is_added(self):
        from pptx_primitives import Canvas
        canvas=Canvas()
        canvas.rect('User original',0,0,10,10,'FFFFFF')
        original=canvas.slide._element.xml
        region=rectangle(30,30,50,50)
        invalid=[{'fill':'oops'}, {'fill':('FFFFFF',101)},
                 {'fill':{'stops':[(0,'FFFFFF',100),(100,'INVALID',100)]}},
                 {'stroke':'not-a-color'}, {'stroke':{'stops':[]}},
                 {'width':-1}, {'width':float('nan')}, {'width':float('inf')},
                 {'width':1e308}, {'width':True}]
        for settings in invalid:
            with self.subTest(settings=settings),self.assertRaises(ValueError):
                planar.draw_region(canvas,'Invalid style',region,**{'fill':'AABBCC',**settings})
            self.assertEqual(canvas.slide._element.xml,original)
        self.assertIsNone(planar.draw_region(canvas,'Empty',planar.PolygonRegion.empty(),
                                             'invalid-style-is-unused',width=-1))
        self.assertEqual(canvas.slide._element.xml,original)


if __name__=='__main__':unittest.main()
