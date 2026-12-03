# SPDX-License-Identifier: MIT
"""Fill rules, explicit stroke expansion, Boolean provenance and native grid."""
import builtins
import importlib.util
from math import hypot, isclose, pi
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import path_regions as pr
import planar_geometry as planar

HAS_SHAPELY = importlib.util.find_spec('shapely') is not None


def rect(x, y, w, h):
    return planar.PolygonRegion(((x, y), (x+w, y), (x+w, y+h), (x, y+h)))


def circle_commands(cx, cy, r, *, reverse=False):
    k = .5522847498307936*r
    rows = [('M', cx+r, cy), ('C', cx+r, cy+k, cx+k, cy+r, cx, cy+r),
            ('C', cx-k, cy+r, cx-r, cy+k, cx-r, cy),
            ('C', cx-r, cy-k, cx-k, cy-r, cx, cy-r),
            ('C', cx+k, cy-r, cx+r, cy-k, cx+r, cy), ('Z',)]
    if not reverse:
        return rows
    # Reverse a closed cubic sequence, swapping each segment's controls.
    segments = [row for row in rows if row[0] == 'C']
    points = [segments[-1][-2:]]
    result = [('M', *points[0])]
    for row in reversed(segments):
        result.append(('C', row[3], row[4], row[1], row[2], *row[-2:]))
    result.append(('Z',))
    return result


class OptionalPathRegionTests(unittest.TestCase):
    def test_office_import_and_empty_region_remain_lazy_without_shapely(self):
        original=builtins.__import__
        def blocked(name,*args,**kwargs):
            if name=='shapely' or name.startswith('shapely.'):
                raise ImportError('blocked optional backend')
            return original(name,*args,**kwargs)
        with patch('builtins.__import__',side_effect=blocked):
            spec=importlib.util.spec_from_file_location('path_regions_without_shapely',ROOT/'scripts/path_regions.py')
            isolated=importlib.util.module_from_spec(spec);spec.loader.exec_module(isolated)
            self.assertTrue(isolated.PathRegion((),(),100).is_empty)
            with self.assertRaisesRegex(ImportError,'optional Shapely'):
                isolated.fill_path([('M',0,0),('L',10,0),('L',0,10),('Z',)],tolerance=.1)


@unittest.skipUnless(HAS_SHAPELY, 'optional Shapely is only present in geometry runtime')
class FillPathTests(unittest.TestCase):
    def test_nonzero_uses_winding_and_evenodd_uses_nesting_depth(self):
        same = [('M',0,0),('L',100,0),('L',100,100),('L',0,100),('Z',),
                ('M',20,20),('L',80,20),('L',80,80),('L',20,80),('Z',)]
        nonzero = pr.fill_path(same, tolerance=.05, fill_rule='nonzero')
        evenodd = pr.fill_path(same, tolerance=.05, fill_rule='evenodd')
        self.assertAlmostEqual(nonzero.area, 10000)
        self.assertEqual(nonzero.hole_count, 0)
        self.assertAlmostEqual(evenodd.area, 6400)
        self.assertEqual((evenodd.island_count, evenodd.hole_count), (1,1))
        opposite = same[:5] + [('M',20,20),('L',20,80),('L',80,80),('L',80,20),('Z',)]
        self.assertAlmostEqual(pr.fill_path(opposite,tolerance=.05).area,6400)

    def test_nested_island_disjoint_regions_and_provenance(self):
        commands = [('M',0,0),('L',100,0),('L',100,100),('L',0,100),('Z',),
                    ('M',20,20),('L',80,20),('L',80,80),('L',20,80),('Z',),
                    ('M',40,40),('L',60,40),('L',60,60),('L',40,60),('Z',),
                    ('M',120,0),('L',140,0),('L',140,20),('L',120,20),('Z',)]
        region=pr.fill_path(iter(commands),tolerance=.1,fill_rule='evenodd')
        self.assertEqual((region.island_count,region.hole_count),(3,1))
        self.assertAlmostEqual(region.area,10000-3600+400+400)
        record=region.records[0]
        self.assertEqual(record.input_commands,len(commands))
        self.assertEqual(record.sampled_points,20)
        self.assertEqual(record.closed_subpaths,(True,True,True,True))
        self.assertEqual(record.bound_scope,
                         'source curves to pre-fill sampled contours only; not resulting fill boundary, topology or Boolean result')
        with self.assertRaises(TypeError):
            region.polygons[0][0][0]=(-1,-1)
        shell=((0,0),(10,0),(10,10),(0,10))
        with self.assertRaisesRegex(ValueError,'rings require three or more'):
            pr.PathRegion(((shell,((),)),),(),100)

    def test_rejects_open_degenerate_selfcrossing_and_touching_rings(self):
        cases=[([('M',0,0),('L',10,0),('L',10,10)],'explicit closed'),
               ([('M',0,0),('L',10,10),('L',0,10),('L',10,0),('Z',)],'self-crossing|invalid'),
               ([('M',0,0),('L',10,0),('L',10,0),('L',0,10),('Z',)],'zero-length|invalid'),
               ([('M',0,0),('L',10,0),('L',10,10),('L',0,10),('Z',),
                 ('M',10,0),('L',20,0),('L',20,10),('L',10,10),('Z',)],'cross, touch')]
        for commands,message in cases:
            with self.subTest(message=message),self.assertRaisesRegex(ValueError,message):
                pr.fill_path(commands,tolerance=.05)

    def test_strict_fill_budget_and_rule_inputs(self):
        shell=[('M',0,0),('L',20,0),('L',20,20),('L',0,20),('Z',)]
        with self.assertRaisesRegex(ValueError,'fill_rule'):
            pr.fill_path(shell,tolerance=.1,fill_rule='positive')
        with self.assertRaisesRegex(ValueError,'subpath budget'):
            pr.fill_path(shell+shell,tolerance=.1,budget=pr.RegionBudget(max_subpaths=1))
        with self.assertRaises(ValueError):
            pr.RegionBudget(max_points=200001)
        with self.assertRaisesRegex(ValueError,'intermediate vertex budget'):
            pr.fill_path(shell,tolerance=.1,budget=pr.RegionBudget(max_work_vertices=3))

@unittest.skipUnless(HAS_SHAPELY, 'optional Shapely is only present in geometry runtime')
class StrokePathTests(unittest.TestCase):
    def test_cap_semantics_have_known_areas(self):
        line=[('M',0,0),('L',100,0)]
        butt=pr.stroke_path(line,4,tolerance=.1,round_tolerance=.01,cap='butt',join='bevel')
        square=pr.stroke_path(line,4,tolerance=.1,round_tolerance=.01,cap='square',join='bevel')
        rounded=pr.stroke_path(line,4,tolerance=.1,round_tolerance=.01,cap='round',join='bevel')
        self.assertAlmostEqual(butt.area,400)
        self.assertAlmostEqual(square.area,416)
        segments=dict(rounded.records[0].parameters)['disk_segments']
        self.assertEqual(segments%4,0)
        self.assertLessEqual(rounded.records[0].round_error_bound,.01)
        self.assertLess(abs(rounded.area-(400+4*pi)),.1)
        self.assertIsNone(butt.records[0].combined_error_bound)

    def test_explicit_join_styles_and_miter_fallback(self):
        elbow=[('M',0,0),('L',50,0),('L',50,50)]
        results={join:pr.stroke_path(elbow,4,tolerance=.1,round_tolerance=.02,
                                     cap='butt',join=join,miter_limit=2)
                 for join in ('bevel','round','miter')}
        self.assertTrue(all(not r.is_empty for r in results.values()))
        self.assertNotEqual(results['bevel'].polygons,results['round'].polygons)
        from shapely.geometry import LineString
        source=LineString(((0,0),(50,0),(50,50)))
        for join,join_style in (('bevel','bevel'),('round','round'),('miter','mitre')):
            expected=source.buffer(2,quad_segs=16,cap_style='flat',join_style=join_style,mitre_limit=2)
            actual=planar._geometry(results[join].as_polygon_region())
            self.assertLess(actual.symmetric_difference(expected).area,.05)
        acute=[('M',0,0),('L',40,0),('L',.01,.02)]
        miter=pr.stroke_path(acute,4,tolerance=.1,round_tolerance=.02,
                             cap='butt',join='miter',miter_limit=1.2)
        self.assertGreater(dict(miter.records[0].parameters)['bevel_fallbacks'],0)

    def test_closed_curve_stroke_has_true_hole_and_explicit_round_budget(self):
        commands=circle_commands(0,0,40)
        region=pr.stroke_path(commands,8,tolerance=.08,round_tolerance=.04,
                              cap='butt',join='round')
        self.assertEqual((region.island_count,region.hole_count),(1,1))
        record=region.records[0]
        self.assertLessEqual(record.round_error_bound,.04)
        self.assertIsNotNone(record.combined_error_bound)
        self.assertAlmostEqual(record.combined_error_bound,
                               record.curve_error_bound+record.round_error_bound)

    def test_zero_length_edges_turnbacks_and_multiple_subpaths_are_handled(self):
        commands=[('M',0,0),('L',0,0),('L',100,0),('M',200,0),('L',220,0),('L',200,0)]
        region=pr.stroke_path(commands,4,tolerance=.1,round_tolerance=.03,cap='round',join='round')
        record=region.records[0]
        self.assertEqual(dict(record.parameters)['zero_edges_removed'],1)
        self.assertEqual(dict(record.parameters)['turnbacks'],1)
        self.assertEqual(region.island_count,2)
        with self.assertRaisesRegex(ValueError,'degenerate stroke'):
            pr.stroke_path([('M',0,0),('L',0,0)],4,tolerance=.1,round_tolerance=.02)

    def test_stroke_budgets_caps_and_miter_parameters_reject_before_output(self):
        line=[('M',0,0),('L',100,0)]
        for kwargs in ({'cap':'flat'},{'join':'sharp'},{'miter_limit':.5}):
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):
                pr.stroke_path(line,4,tolerance=.1,round_tolerance=.01,**kwargs)
        with self.assertRaisesRegex(ValueError,'round segment budget'):
            pr.stroke_path(line,4,tolerance=.1,round_tolerance=1e-10,
                           budget=pr.RegionBudget(max_round_quadrants=1))
        with self.assertRaisesRegex(ValueError,'intermediate vertex budget'):
            pr.stroke_path(line,4,tolerance=.1,round_tolerance=.02,
                           budget=pr.RegionBudget(max_work_vertices=8))

    def test_round_stroke_matches_independent_dense_curve_buffer(self):
        row=('C',25,-80,75,80,100,0)
        cubic=[('M',0,0),row]
        flattened=pr.stroke_path(cubic,10,tolerance=.05,round_tolerance=.02,
                                 cap='round',join='round')
        from shapely.geometry import LineString
        from path_geometry import _evaluate
        controls=((0.,0.),(25.,-80.),(75.,80.),(100.,0.))
        dense=LineString(tuple(_evaluate(controls,i/20000) for i in range(20001)))
        reference=dense.buffer(5,quad_segs=16,cap_style='round',join_style='round')
        area_delta=planar._geometry(flattened.as_polygon_region()).symmetric_difference(reference).area
        scale=area_delta/max(reference.length,1)
        self.assertLessEqual(scale,.18)
        self.assertLessEqual(flattened.records[0].combined_error_bound,.08)


@unittest.skipUnless(HAS_SHAPELY, 'optional Shapely is only present in geometry runtime')
class BooleanAndNativeTests(unittest.TestCase):
    def test_boolean_clip_preserves_holes_islands_and_operation_provenance(self):
        outer=rect(0,0,100,100);hole=rect(20,20,60,60)
        ring=pr.region_boolean('difference',outer,hole)
        island=rect(35,35,10,10)
        combo=pr.region_boolean('union',ring,island)
        self.assertEqual((combo.island_count,combo.hole_count),(2,1))
        self.assertAlmostEqual(combo.area,6500)
        clipped=pr.region_boolean('intersection',combo,rect(0,0,55,100))
        self.assertAlmostEqual(clipped.area,100*55-35*60+10*10)
        self.assertEqual(clipped.records[-1].operation,'intersection')
        self.assertTrue(all(r.source_digest for r in clipped.records))
        exported=clipped.as_polygon_region().to_geometry()
        self.assertAlmostEqual(exported.area,clipped.area)
        self.assertEqual(exported.geom_type,'MultiPolygon')
        interoperable=planar.PolygonRegion.from_polygons(clipped.polygons,max_vertices=100)
        self.assertEqual(interoperable.polygons,clipped.polygons)
        self.assertAlmostEqual(interoperable.to_geometry().area,clipped.area)
        with self.assertRaisesRegex(ValueError,'Non-polygonal result'):
            planar.PolygonRegion.from_geometry(planar._backend()[-2]( ((0,0),(1,1)) ))
        self.assertTrue(pr.region_boolean('difference',outer,outer).is_empty)

    def test_lower_dimensional_and_mixed_contact_results_are_not_silently_lost(self):
        for a,b in ((rect(0,0,10,10),rect(10,0,10,10)),
                    (rect(0,0,10,10),rect(10,10,10,10))):
            with self.assertRaisesRegex(ValueError,'Non-polygonal result'):
                pr.region_boolean('intersection',a,b)
        with self.assertRaisesRegex(ValueError,'expected PathRegion or PolygonRegion'):
            pr.region_boolean('intersection',object(),rect(0,0,1,1))

    def test_affine_after_stroke_scales_existing_area_not_declared_width(self):
        line=pr.stroke_path([('M',0,0),('L',10,0)],2,tolerance=.1,round_tolerance=.02,
                            cap='butt',join='bevel')
        transformed=pr.transform_region(line,(2,0,0,1,20,30))
        self.assertAlmostEqual(line.area,20)
        self.assertAlmostEqual(transformed.area,40)
        self.assertEqual(transformed.records[-1].operation,'transform')
        self.assertEqual(transformed.records[0].bound_scope,line.records[0].bound_scope)

    def test_native_quantization_reports_area_displacement_and_minimum_clearance(self):
        ring=pr.region_boolean('difference',rect(-10,20,100,100),rect(10,40,30,30))
        result=pr.prepare_native(ring,min_feature=.01)
        self.assertEqual((result.path_count,result.vertex_count),(2,8))
        self.assertLessEqual(result.max_vertex_displacement,1/1000)
        self.assertTrue(isclose(result.area_after,result.area_before,abs_tol=.2))
        self.assertGreaterEqual(result.minimum_clearance,.01)
        self.assertEqual(sum(row[0]=='Z' for row in result.commands),2)

    def test_native_extent_overflow_refuses_before_creating_shape(self):
        # All coordinates pass the absolute input limit, but the bbox width
        # cannot fit a DrawingML shape extent after the actual EMU rounding.
        wide=rect(-2e9,0,4e9,100)
        tall=rect(0,-2e9,100,4e9)
        from pptx_primitives import Canvas
        canvas=Canvas()
        for region in (wide,tall):
            with self.subTest(polygons=region.polygons),self.assertRaisesRegex(ValueError,'DrawingML'):
                pr.draw_path_region(canvas,'oversize',region,'336699')
        self.assertEqual(len(canvas.slide.shapes),0)

    def test_returned_vertex_budget_does_not_count_closing_coordinate(self):
        budget=pr.RegionBudget(max_vertices=4)
        square=rect(0,0,10,10)
        native=pr.prepare_native(square,budget=budget)
        self.assertEqual(native.vertex_count,4)
        filled=pr.fill_path([('M',0,0),('L',10,0),('L',10,10),('L',0,10),('Z',)],
                            tolerance=.01,budget=budget)
        self.assertEqual(filled.vertex_count,4)

    def test_fill_bound_describes_prefill_contours_when_winding_removes_boundary(self):
        source=[('M',0,0),('L',100,0),('L',100,100),('L',0,100),('Z',),
                ('M',10,10),('L',90,10),('L',90,90),('L',10,90),('Z',)]
        filled=pr.fill_path(source,tolerance=.01,fill_rule='nonzero')
        from shapely.geometry import LineString
        removed=LineString(((10,10),(90,10),(90,90),(10,90),(10,10)))
        self.assertGreater(removed.distance(filled.as_polygon_region().to_geometry().boundary),
                           filled.records[0].combined_error_bound)
        self.assertIn('pre-fill sampled contours only',filled.records[0].bound_scope)
        self.assertIn('not resulting fill boundary',filled.records[0].bound_scope)

    def test_native_grid_collapse_feature_and_command_budget_refuse(self):
        collapsed=rect(0,0,20,20)
        thin=planar.difference(collapsed,rect(10,1,.0004,18))
        with self.assertRaisesRegex(ValueError,'collapse|clearance'):
            pr.prepare_native(thin,min_feature=0.00001)
        ordinary=pr.PathRegion(rect(0,0,20,20).polygons,(),100)
        with self.assertRaisesRegex(ValueError,'command budget'):
            pr.prepare_native(ordinary,max_path_commands=4)
        empty=pr.PathRegion((),(),100)
        self.assertEqual(pr.prepare_native(empty).path_count,0)


if __name__=='__main__':
    unittest.main()
