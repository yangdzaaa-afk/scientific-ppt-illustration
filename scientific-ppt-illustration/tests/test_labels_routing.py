# SPDX-License-Identifier: MIT
"""Font-file provenance, contour-first label fitting and bounded routing."""
import importlib.util
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from font_metrics import TextRun,available_fonts,font_face,measure_text,resolve_font
from label_layout import ForbiddenZone,LabelSpec,layout_labels
from path_regions import PathRegion
from planar_geometry import PolygonRegion
from route_paths import NamedObstacle,RoutePort,RouteRequest,route_connector,route_requests

HAS_SHAPELY=importlib.util.find_spec('shapely') is not None


def face(family='Arial'):
    return resolve_font(family,fallback_families=('Hiragino Sans GB',))


class FontMeasurementTests(unittest.TestCase):
    def test_resolver_uses_real_system_font_and_records_hash_and_fallback(self):
        fonts=available_fonts(max_files=1000)
        self.assertGreater(len(fonts),20)
        exact=resolve_font('Arial')
        fallback=resolve_font('Font Family That Cannot Exist',fallback_families=('Arial',))
        self.assertEqual(exact.family,'Arial')
        self.assertEqual(fallback.family,'Arial')
        self.assertTrue(fallback.fallback)
        self.assertEqual(fallback.requested_family,'Font Family That Cannot Exist')
        self.assertEqual(len(font_face(exact.path).path),len(exact.path))

    def test_latin_han_greek_multiline_and_glyph_extents_are_measured(self):
        metrics=measure_text('Channel CO2 β\n孔洞 label',face(),fallback_faces=(resolve_font('Hiragino Sans GB', fallback_families=('Microsoft YaHei','Noto Sans CJK SC')),),size=18,padding=(2,3,4,5))
        self.assertEqual(metrics.units,'Canvas logical px; 10160 EMU; .8 pt')
        self.assertEqual(len(metrics.line_advances),2)
        self.assertGreater(metrics.line_advances[0],metrics.line_advances[1])
        self.assertEqual(metrics.font.family,'Arial')
        self.assertEqual(len(metrics.font_files),2)
        self.assertRegex(metrics.font_sha256,r'^[0-9a-f]{64}$')
        self.assertGreaterEqual(metrics.box_size[0],metrics.ink_bounds[2]-metrics.ink_bounds[0]+6)
        self.assertGreaterEqual(metrics.box_size[1],metrics.ink_bounds[3]-metrics.ink_bounds[1]+8)
        self.assertEqual(metrics.confidence.startswith('measured FreeType'),True)

    def test_runs_support_subscript_scale_and_baseline_shift(self):
        metrics=measure_text((TextRun('CO'),TextRun('2',.7,.3),TextRun(' / pore')),face(),size=20)
        self.assertEqual([run.scale for run in metrics.runs],[1,.7,1])
        self.assertGreater(metrics.runs[1].origin[1],metrics.runs[0].origin[1])
        self.assertEqual(metrics.line_advances[0],sum(run.advance for run in metrics.runs))

    def test_missing_glyph_complex_scripts_bad_files_and_budgets_fail_clearly(self):
        metrics=(('direction',lambda:measure_text('سلام',resolve_font('Geeza Pro', fallback_families=('Arial',)))),
                 ('missing',lambda:measure_text('A\U0010ffff',face())),
                 ('characters',lambda:measure_text('x'*8,face(),max_characters=4)),
                 ('lines',lambda:measure_text('a\nb\nc',face(),max_lines=2)),
                 ('font',lambda:font_face('/tmp/does-not-exist.ttf')))
        for name,operation in metrics:
            with self.subTest(name=name),self.assertRaises(ValueError):operation()
        with self.assertRaisesRegex(ValueError,'font family is unavailable'):
            resolve_font('Font Family That Cannot Exist')
        with self.assertRaisesRegex(ValueError,'enumeration budget'):
            available_fonts(max_files=1)

    def test_raqm_shapes_arabic_with_explicit_direction_and_language(self):
        from PIL import features
        if not features.check_feature('raqm'):
            with self.assertRaisesRegex(ValueError,'RAQM'):
                measure_text(TextRun('مرحبا',direction='rtl',language='ar'),resolve_font('Geeza Pro', fallback_families=('Arial',)))
            return
        metrics=measure_text((TextRun('مرحبا',direction='rtl',language='ar'),),
                             resolve_font('Geeza Pro', fallback_families=('Arial',)),size=18)
        self.assertEqual(metrics.runs[0].font.family,resolve_font('Geeza Pro', fallback_families=('Arial',)).family)
        self.assertIn('RAQM',metrics.source)
        self.assertGreater(metrics.line_advances[0],0)
        with self.assertRaisesRegex(ValueError,'language|direction'):
            measure_text(TextRun('مرحبا',direction='rtl'),resolve_font('Geeza Pro', fallback_families=('Arial',)),size=18)


@unittest.skipUnless(HAS_SHAPELY,'optional Shapely geometry runtime is unavailable')
class LabelLayoutTests(unittest.TestCase):
    def test_real_hole_is_free_and_outer_wall_remains_a_blocker(self):
        panel=PolygonRegion(((20,20),(180,20),(180,180),(20,180)),
                            holes=(((70,70),(70,130),(130,130),(130,70)),))
        metrics=measure_text('Lumen',face(),size=10,padding=(1,1,1,1))
        label=LabelSpec('lum','device:lumen',metrics,(100,100),preferred=('N','NE','E'))
        result=layout_labels((label,),obstacles=(('device:shell',panel),),canvas=(220,220),label_clearance=1)
        self.assertEqual(len(result.placements),1)
        placed=result.placements[0]
        box=PolygonRegion(((placed.frame[0],placed.frame[1]),(placed.frame[2],placed.frame[1]),
                           (placed.frame[2],placed.frame[3]),(placed.frame[0],placed.frame[3])))
        from shapely.geometry import box as shapely_box
        frame=shapely_box(*placed.frame)
        self.assertFalse(frame.intersects(panel.to_geometry()))
        self.assertGreaterEqual(frame.distance(panel.to_geometry()),1)

    def test_path_region_adapter_preserves_hole_free_space_for_labels_and_routes(self):
        shell=((0,0),(100,0),(100,100),(0,100));hole=((30,30),(30,70),(70,70),(70,30))
        region=PathRegion(((shell,(hole,)),),(),8)
        metrics=measure_text('Core',face(),size=5,padding=(.2,.2,.2,.2))
        result=layout_labels((LabelSpec('core','region:core',metrics,(50,50),preferred=('E','N')) ,),
            obstacles=(NamedObstacle('region:donut',region),),canvas=(120,120))
        self.assertEqual(len(result.placements),1)
        route,*_=route_connector(((40,50),),((60,50),),obstacles=(NamedObstacle('region:donut',region),),clearance=.25)
        self.assertEqual(route.status,'placed')

    def test_forbidden_regions_labels_and_leaders_are_scored_and_reported(self):
        metrics=measure_text('Particle',face(),size=13)
        obstacle=PolygonRegion(((70,50),(110,50),(110,100),(70,100)))
        fixed=LabelSpec('manual','grain:1',metrics,(90,75),fixed_top_left=(78,64))
        free=LabelSpec('auto','grain:2',metrics,(95,78),preferred=('NE','NW','S'))
        zone=ForbiddenZone('legend',PolygonRegion(((150,0),(225,0),(225,60),(150,60))),'grain:map')
        result=layout_labels((free,fixed),obstacles=(('grain:1',obstacle),),forbidden=(zone,),canvas=(240,180))
        by_id={item.label_id:item for item in result.placements}
        self.assertTrue(by_id['manual'].pinned)
        self.assertIn('obstacle:grain:1',by_id['manual'].violations)
        self.assertTrue(any(row[0]=='auto' for row in result.report))
        self.assertLessEqual(result.candidates_examined,result.candidate_budget)

    def test_explicit_leader_routes_around_an_obstacle_contour(self):
        metrics=measure_text('Outlet',face(),size=11)
        middle=PolygonRegion(((90,35),(112,35),(112,115),(90,115)))
        spec=LabelSpec('out','component:source',metrics,(35,75),fixed_top_left=(130,65),leader_anchor=(40,75))
        result=layout_labels((spec,),obstacles=(('component:blocker',middle),),canvas=(200,160))
        self.assertEqual(len(result.placements),1)
        route=result.placements[0].leader_points
        self.assertGreater(len(route),2)
        from shapely.geometry import LineString
        self.assertFalse(LineString(route).crosses(middle.to_geometry()))

    def test_default_candidate_budget_visits_all_directions_and_keeps_pinned(self):
        metrics=measure_text('site',face(),size=10)
        label=LabelSpec('a','source',metrics,(150,5),preferred=('N','S'))
        result=layout_labels((label,),obstacles=(),canvas=(300,180))
        self.assertEqual(result.placements[0].direction,'S')
        fixed=LabelSpec('fixed','manual',metrics,(0,0),fixed_top_left=(40,100))
        result=layout_labels((label,fixed),obstacles=(),canvas=(300,180),max_candidates=1)
        self.assertLessEqual(result.candidates_examined,1)
        self.assertTrue(any(p.label_id=='fixed' for p in result.placements))

    def test_identical_input_is_deterministic_and_invalid_anchor_refuses(self):
        metrics=measure_text('site',face(),size=10)
        labels=tuple(LabelSpec(str(i),'island',metrics,(80+i*3,80+i*3)) for i in range(4))
        a=layout_labels(labels,obstacles=(),canvas=(240,180))
        self.assertEqual(a,layout_labels(labels,obstacles=(),canvas=(240,180)))
        with self.assertRaisesRegex(ValueError,'leader_anchor'):
            layout_labels((LabelSpec('bad','source',metrics,(20,20),leader_anchor=(float('nan'),0)),),obstacles=(),canvas=(200,200))

    def test_dense_no_solution_and_budget_stop_return_explicit_unplaced_ids(self):
        metrics=measure_text('Wide note',face(),size=20)
        huge=PolygonRegion(((0,0),(200,0),(200,200),(0,200)))
        labels=tuple(LabelSpec(f'l{i}',f'node:{i}',metrics,(100,100)) for i in range(5))
        blocked=layout_labels(labels,obstacles=(('solid',huge),),canvas=(200,200))
        self.assertEqual(len(blocked.unplaced),5)
        limited=layout_labels(labels,obstacles=(),canvas=(300,300),max_candidates=1)
        self.assertTrue(limited.stopped_by_budget)
        self.assertEqual(len(limited.unplaced)+len(limited.placements),len(labels))

    def test_seeded_independent_polygon_intersection_oracle(self):
        labels=[];obstacles=[]
        metrics=measure_text('site',face(),size=11)
        for i in range(9):
            x=25+(i%3)*75;y=30+(i//3)*70
            obstacles.append((f'grain:{i}',PolygonRegion(((x-9,y-9),(x+9,y-9),(x+9,y+9),(x-9,y+9)))))
            labels.append(LabelSpec(f'label:{i}',f'grain:{i}',metrics,(x,y),preferred=('NE','NW','SE','SW','N','S')))
        result=layout_labels(labels,obstacles=obstacles,canvas=(260,220),label_clearance=2)
        from shapely.geometry import box
        for placement in result.placements:
            frame=box(*placement.frame)
            for source_id,region in obstacles:
                self.assertFalse(frame.intersects(region.to_geometry()),(placement.label_id,source_id))


@unittest.skipUnless(HAS_SHAPELY,'optional Shapely geometry runtime is unavailable')
class RouteTests(unittest.TestCase):
    def test_route_uses_outline_nets_clearance_and_rejects_bbox_shortcut(self):
        wall=PolygonRegion(((4,1),(6,1),(6,9),(4,9)))
        result,*_=route_connector(((0,5),),((10,5),),obstacles=(NamedObstacle('wall',wall),),clearance=1,corner_tolerance=.02)
        self.assertEqual(result.status,'placed')
        self.assertGreaterEqual(result.net_clearance,1-1e-8)
        self.assertGreater(len(result.points),2)
        from shapely.geometry import LineString
        self.assertFalse(LineString(result.points).crosses(wall.to_geometry()))

    def test_hole_is_routeable_and_endpoints_inside_obstacles_refuse(self):
        donut=PolygonRegion(((0,0),(20,0),(20,20),(0,20)),holes=(((5,5),(5,15),(15,15),(15,5)),))
        route,*_=route_connector(((7,10),),((13,10),),obstacles=(donut,),clearance=.5)
        self.assertEqual(route.status,'placed')
        blocked,*_=route_connector(((2,10),),((18,10),),obstacles=(donut,),clearance=.2)
        self.assertEqual(blocked.status,'unplaced')

    def test_route_budget_bad_clearance_determinism_and_arrow_terminal_exemption(self):
        obstacle=NamedObstacle('node:B',PolygonRegion(((7,3),(13,3),(13,9),(7,9))))
        args={'source_ports':((0,6),),'target_ports':(RoutePort((5,6),(7,6),'node:B'),),
              'obstacles':(obstacle,),'clearance':1,'corner_tolerance':.1}
        a=route_connector(**args)[0];b=route_connector(**args)[0]
        self.assertEqual(a.points,b.points)
        self.assertEqual(a.terminal_exempt_obstacle,'node:B')
        with self.assertRaisesRegex(ValueError,'cannot meet tolerance'):
            route_connector(((0,0),),((1,0),),obstacles=(obstacle,),clearance=10,corner_tolerance=1e-8)
        result,*_=route_connector(((0,0),),((20,0),),obstacles=(obstacle,),max_nodes=10)
        self.assertEqual(result.status,'unplaced')

    def test_route_batch_rejects_crossings_and_returns_all_failed_requests(self):
        requests=(RouteRequest('a','source:A','target:A',((0,0),),((10,0),)),
                  RouteRequest('b','source:B','target:B',((5,-5),),((5,5),)))
        result=route_requests(requests,obstacles=(),max_visibility_edges=100)
        self.assertLessEqual(len(result.routes),2)
        self.assertEqual(len(result.routes)+len(result.unplaced),2)
        if len(result.routes)==2:self.assertFalse(result.routes[0].crossings or result.routes[1].crossings)

    def test_shared_hub_fanout_is_explicit_bounded_and_uses_one_junction(self):
        requests=(RouteRequest('east','hub','east',((0,0),),((10,0),),'junction'),
                  RouteRequest('south','hub','south',((0,0),),((0,10),),'junction'))
        refused=route_requests(requests,obstacles=())
        self.assertEqual(len(refused.routes),0)
        self.assertEqual(len(refused.unplaced),2)
        allowed=route_requests(requests,obstacles=(),shared_start=(0,0),allow_shared_trunk=True)
        self.assertEqual(len(allowed.routes),2)
        self.assertEqual(allowed.routes[0].points[0],allowed.routes[1].points[0])

    def test_search_budget_buffer_error_and_arrow_crossing_are_explicit(self):
        wall=PolygonRegion(((4,1),(6,1),(6,9),(4,9)))
        route,*_=route_connector(((0,5),),((10,5),),obstacles=(wall,),clearance=1,
                                corner_tolerance=.02,max_search_states=1)
        self.assertEqual(route.status,'unplaced')
        self.assertIn('budget',route.reason)
        self.assertLessEqual(route.round_error_bound,.02)
        from route_paths import RoutePort
        target=NamedObstacle('target',PolygonRegion(((10,1),(12,1),(12,4),(10,4))))
        result,*_=route_connector(((0,0),),(RoutePort((8,0),(11,2),'target'),),
            obstacles=(target,),clearance=0,existing_routes=(('crossing',((9,-2),(9,4))),))
        self.assertEqual(result.status,'unplaced')

    def test_arrow_tip_and_obstacle_identity_are_checked(self):
        from route_paths import RoutePort
        target=PolygonRegion(((10,1),(12,1),(12,4),(10,4)))
        with self.assertRaisesRegex(ValueError,'unique'):
            route_connector(((0,0),),(RoutePort((8,0),(11,2),'target'),),
                obstacles=(NamedObstacle('target',target),NamedObstacle('target',target)))
        with self.assertRaisesRegex(ValueError,'tip must lie'):
            route_connector(((0,0),),(RoutePort((8,0),(15,2),'target'),),
                obstacles=(NamedObstacle('target',target),))


class OptionalDependencyTests(unittest.TestCase):
    @unittest.skipIf(HAS_SHAPELY,'exercise fallback in Office interpreter')
    def test_modules_import_without_shapely_and_call_refuses(self):
        metrics=measure_text('note',face(),size=10)
        with self.assertRaises(ImportError):
            route_connector(((0,0),),((10,0),),obstacles=())
        with self.assertRaisesRegex(ImportError,'Shapely'):
            layout_labels((LabelSpec('note','node',metrics,(20,20)),),obstacles=(),canvas=(100,100))


if __name__=='__main__':unittest.main()
