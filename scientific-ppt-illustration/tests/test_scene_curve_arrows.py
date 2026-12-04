# SPDX-License-Identifier: MIT
"""Shared-source routes, true bounded retry, replay and native Scene IR IO."""
from copy import deepcopy
from dataclasses import replace
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from audit_pptx import audit
from edit_native import _identity,_metadata
from font_metrics import resolve_font,FontFace
from scene_compiler import SceneCompiler,PreparedGeometry,default_registry
from scene_curve_arrows import register_curve_arrow_scene
from curve_scene_cases import build_cases
from pptx_primitives import Canvas

HAS_SHAPELY=importlib.util.find_spec('shapely') is not None


def registry():
    return register_curve_arrow_scene(default_registry(),PreparedGeometry,font_faces={'sans':resolve_font('Arial')})


def node(compiler,source):
    return compiler.prepare(source)[3][1]


@unittest.skipUnless(HAS_SHAPELY,'optional Shapely geometry runtime required')
class CurveSceneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.registry=registry()

    def compiler(self):return SceneCompiler(registry=self.registry)

    def test_opt_in_and_shared_contours_labels_sources_and_native_cost(self):
        self.assertNotIn('curve_arrow_scene',default_registry().kinds)
        source=build_cases()[0];prepared=node(self.compiler(),source);payload=prepared.geometry.payload
        ids={item.source_id for item in payload.routing.obstacles}
        self.assertIn('obstacle:catalyst',ids)
        self.assertIn('label:feed-label',ids)
        self.assertIn('label:catalyst-label',ids)
        self.assertEqual(len(payload.drawn_obstacles),1)
        compiled=self.compiler().compile(source);group=compiled.objects[prepared.identity]
        count=1+len(group._element.xpath('.//p:sp | .//p:grpSp'))
        commands=len(group._element.xpath('.//a:moveTo | .//a:lnTo | .//a:cubicBezTo | .//a:close'))
        self.assertEqual((count,commands),(prepared.geometry.shape_count,prepared.geometry.path_commands))
        metadata=[_metadata(_identity(x)) for x in group._element.xpath('.//p:sp | .//p:grpSp')]
        local_ids=[m['id'] for m in metadata if 'id' in m]
        self.assertEqual(len(local_ids),len(set(local_ids)))
        self.assertEqual(sum('scene_id' in _metadata(_identity(x)) for x in (group._element,*group._element.xpath('.//p:sp | .//p:grpSp'))),1)
        roles={m.get('role') for m in metadata}
        self.assertTrue({'shaft','head','labels','obstacle'}<=roles)
        edge_meta=[m for m in metadata if m.get('role') in ('shaft','head')]
        self.assertEqual({m['edge_id'] for m in edge_meta},{'conversion'})
        self.assertEqual({m['source_id'] for m in edge_meta},{'reaction:feed'})

    def test_first_smoothing_refusal_then_increased_margin_success_is_recorded(self):
        payload=node(self.compiler(),build_cases()[0]).geometry.payload
        edge=payload.routing.edges[0]
        self.assertEqual(edge.selected_strategy,1)
        self.assertEqual([a.status for a in edge.attempts],['curve_refused','placed','feasible'])
        self.assertIn('violates clearance',edge.attempts[0].reason)
        self.assertNotEqual(edge.attempts[0].route.points,edge.attempts[1].route.points)
        self.assertGreater(edge.attempts[1].margin,edge.attempts[0].margin)
        reservations=dict(payload.routing.reservations)
        self.assertEqual(reservations['attempts'],3)
        self.assertEqual(reservations['curve_evaluations'],60000)
        self.assertGreaterEqual(reservations['route_nodes'],dict(payload.routing.measured)['route_nodes'])

    def test_all_failed_report_has_no_polyline_fallback_and_reject_has_no_canvas_effect(self):
        source=deepcopy(build_cases()[0]);geometry=source['objects'][1]['geometry']
        geometry['routes'][0]['max_attempts']=1
        with self.assertRaisesRegex(ValueError,'required curved routes unplaced'):self.compiler().prepare(source)
        geometry['failure_policy']='report'
        p=node(self.compiler(),source).geometry.payload
        self.assertEqual(p.unplaced,('conversion',));self.assertIsNone(p.routing.edges[0].arrow)
        compiled=self.compiler().compile(source)
        group=compiled.objects['reaction-1']
        self.assertFalse(group._element.xpath('.//a:cubicBezTo'))
        labels=next(x for x in group.shapes if x.name.endswith('/labels'))
        self.assertEqual(_metadata(_identity(labels._element))['unplaced'],['conversion'])

    def test_shared_aggregate_reservation_budget_cannot_reset_on_failure(self):
        source=deepcopy(build_cases()[0]);geometry=source['objects'][1]['geometry']
        geometry['failure_policy']='report';geometry['curve_budgets']={'max_attempts':1}
        p=node(self.compiler(),source).geometry.payload
        self.assertEqual([a.status for a in p.routing.edges[0].attempts],['curve_refused','budget_refused'])
        self.assertEqual(dict(p.routing.reservations)['attempts'],1)
        geometry['curve_budgets']={'max_curve_evaluations':20000}
        p=node(self.compiler(),source).geometry.payload
        self.assertEqual(p.unplaced,('conversion',))
        self.assertEqual(dict(p.routing.reservations)['curve_evaluations'],20000)

    def test_naturalness_evaluates_every_candidate_and_selects_lowest_score(self):
        source=deepcopy(build_cases()[1]);geometry=source['objects'][1]['geometry']
        p=node(self.compiler(),source).geometry.payload.routing.edges[0]
        feasible=[a for a in p.attempts if a.quality is not None]
        self.assertEqual(len(feasible),3)
        self.assertEqual(p.selected_strategy,min(feasible,key=lambda a:(a.quality.score,a.strategy_index)).strategy_index)
        self.assertNotEqual(p.selected_strategy,feasible[0].strategy_index)
        self.assertLess(p.selected_quality.score,feasible[0].quality.score)
        for attempt in feasible:
            quality=attempt.quality
            self.assertAlmostEqual(quality.score,sum(v for _,v in quality.components))
            self.assertEqual(dict(quality.metrics)['metrics_are_measured_not_certified'],True)
            self.assertLessEqual(quality.evaluations,dict(attempt.reserved)['quality_evaluations'])
        geometry['selection_policy']='first_feasible'
        legacy=node(self.compiler(),source).geometry.payload.routing.edges[0]
        self.assertEqual(legacy.selected_strategy,0)
        self.assertEqual([a.quality for a in legacy.attempts],[a.quality for a in p.attempts])

    def test_naturalness_budget_and_incomplete_search_do_not_publish_partial_winner(self):
        source=deepcopy(build_cases()[1]);geometry=source['objects'][1]['geometry']
        geometry['failure_policy']='report';geometry['curve_budgets']={'max_attempts':1}
        p=node(self.compiler(),source).geometry.payload.routing.edges[0]
        self.assertIsNone(p.arrow);self.assertEqual(p.status,'unplaced')
        self.assertEqual([a.status for a in p.attempts],['feasible','budget_refused'])
        geometry.pop('curve_budgets');geometry['routes'][0]['max_quality_evaluations']=256
        p=node(self.compiler(),source).geometry.payload.routing.edges[0]
        self.assertIsNone(p.arrow)
        self.assertTrue(any('naturalness evaluation budget exhausted' in (a.reason or '') for a in p.attempts))
        geometry['routes'][0]['max_quality_evaluations']=1500
        p=node(self.compiler(),source).geometry.payload.routing.edges[0]
        self.assertIsNone(p.arrow)
        self.assertTrue(any(a.quality is not None for a in p.attempts))
        self.assertTrue(any(a.status=='quality_refused' for a in p.attempts))

    def test_differential_naturalness_on_a_straight_cubic_and_uniform_scale(self):
        from curve_arrows import CubicSegment
        from curve_route_planner import evaluate_naturalness
        prepared=node(self.compiler(),build_cases()[1]).geometry.payload.routing.edges[0].arrow
        signatures=[]
        for scale in (1.,2.):
            shaft=(CubicSegment((0.,0.),(100/3*scale,0.),(200/3*scale,0.),(100*scale,0.)),)
            arrow=replace(prepared,shaft=shaft,head_polygon=((110*scale,0.),(100*scale,-3*scale),(100*scale,3*scale)),width=scale)
            q=evaluate_naturalness(arrow,scale=scale,proximity_obstacles=(),competing=())
            metrics=dict(q.metrics)
            self.assertAlmostEqual(metrics['shaft_length_local_px'],100.,delta=.001)
            self.assertEqual(metrics['total_turn_radians'],0.)
            self.assertEqual(metrics['bending_energy_inverse_local_px'],0.)
            signatures.append(q.score)
        self.assertAlmostEqual(*signatures,delta=1e-6)

    def test_prior_pinned_leader_cannot_cross_a_later_pinned_label(self):
        from curve_scene_cases import label,edge,scene
        a=label('A','source:A','A',[240,90]);a['leader_anchor']=[20,100]
        b=label('B','source:B','B',[100,90])
        source=scene('pinned-conflict','Pinned labels',{'canvas':[340,280],'obstacles':[],
            'labels':[a,b],'routes':[edge('bottom','source:A','source:B',(35,240),(300,240))]},scale=1.,translation=(0,0))
        canvas=Canvas();old=canvas.rect('prior',1,2,30,40,'FFFFFF');before=canvas.slide._element.xml
        with self.assertRaisesRegex(ValueError,'label leader ink intersects'):
            self.compiler().prepare(source)
        self.assertEqual(canvas.slide._element.xml,before);self.assertIs(canvas.slide.shapes[0]._element,old._element)
        source['objects'][1]['geometry']['labels'][1]['fixed_top_left']=[100,150]
        self.compiler().compile(source)

    def test_wide_leader_ink_cannot_cross_text_without_a_centerline_hit(self):
        from curve_scene_cases import label,edge,scene
        a=label('A','source:A','A',[240,90]);a['leader_anchor']=[20,100]
        b=label('B','source:B','B',[100,105])
        source=scene('wide-conflict','Wide pinned leaders',{'canvas':[340,280],'obstacles':[],
            'leader_width':30,'labels':[a,b],'routes':[edge('bottom','source:A','source:B',(35,240),(300,240))]},scale=1.,translation=(0,0))
        with self.assertRaisesRegex(ValueError,'label leader ink intersects actual text frame'):self.compiler().prepare(source)
        # Narrower ink misses its own inner text but still enters the later
        # conservative frame even though the y=100 centerline misses it.
        geometry=source['objects'][1]['geometry'];geometry['leader_width']=8
        geometry['labels'][1]['fixed_top_left']=[100,103]
        with self.assertRaisesRegex(ValueError,'another label protection frame'):self.compiler().prepare(source)

    def test_leader_search_is_pre_reserved_independently_and_in_combined_totals(self):
        from curve_scene_cases import label,edge,scene
        import route_paths
        a=label('A','source:A','A',[240,90]);a['leader_anchor']=[20,100]
        b=label('B','source:B','B',[100,150])
        row=edge('bottom','source:A','source:B',(35,240),(300,240),strategies=(0,))
        row.update(max_nodes=2,max_visibility_edges=1,max_search_states=1)
        source=scene('tiny-arrow-budget','Independent leader budget',{'canvas':[340,280],'obstacles':[],
            'labels':[a,b],'routes':[row],'failure_policy':'report',
            'budgets':{'max_route_nodes':2,'max_visibility_edges':1,'max_search_states':1}},scale=1.,translation=(0,0))
        real=route_paths.route_connector;calls=[]
        def track(*a,**kw):
            result=real(*a,**kw);calls.append((kw,result));return result
        with patch.object(route_paths,'route_connector',side_effect=track):payload=node(self.compiler(),source).geometry.payload
        self.assertTrue(calls)
        leaders=dict(payload.routing.leader_reservations);combined=dict(payload.routing.combined_reservations)
        self.assertEqual(leaders['max_leader_route_calls'],1)
        self.assertEqual(leaders['max_leader_route_nodes'],180)
        self.assertEqual(leaders['max_leader_visibility_edges'],12000)
        self.assertEqual(leaders['max_leader_search_states'],50000)
        self.assertGreaterEqual(leaders['max_leader_route_nodes'],sum(result[1] for _,result in calls))
        self.assertGreaterEqual(leaders['max_leader_visibility_edges'],sum(result[2] for _,result in calls))
        self.assertEqual(combined['route_nodes'],182)
        self.assertEqual(combined['visibility_edges'],12001)
        self.assertEqual(combined['search_states'],50001)
        source['objects'][1]['geometry']['leader_budgets']={'max_leader_route_calls':0}
        with patch.object(route_paths,'route_connector',side_effect=AssertionError('leader budget must preflight')) as spy:
            with self.assertRaisesRegex(ValueError,'leader search reservation'):self.compiler().prepare(source)
            spy.assert_not_called()

    def test_source_arrow_tip_or_exemption_is_never_silently_discarded(self):
        for extra in ({'arrow_tip':[50,100],'obstacle_id':'body'},
                      {'arrow_tip':[9999,9999],'obstacle_id':'body'},
                      {'arrow_tip':None},{'obstacle_id':None}):
            source=deepcopy(build_cases()[0]);source['objects'][1]['geometry']['routes'][0]['source_ports'][0].update(extra)
            with self.assertRaisesRegex(ValueError,'source port.*unsupported'):self.compiler().prepare(source)

    def test_same_input_ab_final_xml_curvature_footprints_and_external_composition(self):
        from build_curve_scene_ab_benchmark import build
        with tempfile.TemporaryDirectory() as tmp:
            result=build(Path(tmp)/'ab')
            self.assertEqual(len(result['comparisons']),3)
            self.assertTrue(all(c['same_candidate_reservations'] for c in result['comparisons']))
            self.assertTrue(any(c['score_gain']>1 and c['A_selected']!=c['B_selected'] for c in result['comparisons']))
            self.assertTrue(result['composition_example']['final_native_oracle']['all_clear'])
            for artifact in result['artifacts']:
                self.assertTrue(artifact['geometry_oracle']['all_clear'])
                self.assertTrue(any(row['obstacle']=='label:parameters' for row in artifact['geometry_oracle']['clearances']))
                self.assertEqual(artifact['cost']['gradient_stops'],0)

    def test_port_candidates_and_low_attempt_limit_are_explicit(self):
        source=deepcopy(build_cases()[0]);row=source['objects'][1]['geometry']['routes'][0]
        row['source_ports'].append({'point':[35,245]})
        row['target_ports'].append({'point':[465,245]})
        row['strategies']=[{'routing_margin':0},{'routing_margin':1,'source_port_index':1,'target_port_index':1}]
        p=node(self.compiler(),source).geometry.payload.routing.edges[0]
        self.assertEqual(p.selected_strategy,1)
        self.assertEqual(p.arrow.spec.route.source_port_index,1)
        self.assertEqual(p.arrow.spec.route.target_port_index,1)

    def test_size_parameters_nested_scale_and_root_anchor_reprepare(self):
        source=deepcopy(build_cases()[0]);first=node(self.compiler(),source).geometry.payload
        source['parameters']['bed']=140
        second=node(self.compiler(),source).geometry.payload
        self.assertNotEqual(first.routing.edges[0].arrow.shaft,second.routing.edges[0].arrow.shaft)
        wrapped=deepcopy(source);child=wrapped['objects'][1]
        wrapped['objects'][1]={'id':'assembly','type':'group','transform':{'translate':[15,20],'scale':.8},'children':[child]}
        self.compiler().compile(wrapped)
        anchored=deepcopy(source)
        anchored['objects'].insert(0,{'id':'anchor','type':'rect','geometry':{'x':10,'y':200,'width':90,'height':80},'style':{'stroke':None}})
        anchored['objects'][2]['layout']={'target':'anchor','self_anchor':'left','target_anchor':'right','offset':[15,0]}
        compiled=self.compiler().compile(anchored)
        self.assertIn('reaction-1',compiled.layout.translations)

    def test_scene_ink_cost_caps_exact_and_below(self):
        source=deepcopy(build_cases()[0]);p=node(self.compiler(),source).geometry
        source['objects'][1]['geometry']['budgets']={'max_shapes':p.shape_count,'max_path_commands':p.path_commands}
        self.compiler().compile(source)
        source['objects'][1]['geometry']['budgets']['max_shapes']-=1
        with self.assertRaisesRegex(ValueError,'shape budget'):self.compiler().prepare(source)

    def test_complete_replay_rejects_changes_before_first_canvas_call(self):
        source=build_cases()[0];n=node(self.compiler(),source);p=n.geometry.payload
        first=p.routing.edges[0];arrow=first.arrow
        altered_region=deepcopy(p.drawn_obstacles[0].region)
        altered_region.max_vertices=float(altered_region.max_vertices)
        variants=(replace(p,shape_count=p.shape_count+1),replace(p,scale=p.scale*2),
                  replace(p,labels=replace(p.labels,texts=())),
                  replace(p,routing=replace(p.routing,edges=(replace(first,selected_strategy=0),))),
                  replace(p,routing=replace(p.routing,edges=(replace(first,arrow=replace(arrow,width=True)),))),
                  replace(p,routing=replace(p.routing,reservations=())),
                  replace(p,drawn_obstacles=()),
                  replace(p,routing=replace(p.routing,edges=(replace(first,
                      selected_quality=replace(first.selected_quality,score=first.selected_quality.score+1)),))),
                  replace(p,drawn_obstacles=(replace(p.drawn_obstacles[0],region=altered_region),)))
        adapter=self.registry.get('curve_arrow_scene')
        for forged in variants:
            canvas=Canvas();old=canvas.rect('user',1,2,30,40,'FFFFFF');xml=canvas.slide._element.xml
            with patch.object(canvas,'path',side_effect=AssertionError('must reject before Canvas')) as spy:
                with self.assertRaises(ValueError):adapter.emit(canvas,n.identity,forged,n.style)
                spy.assert_not_called()
            self.assertEqual(canvas.slide._element.xml,xml);self.assertIs(canvas.slide.shapes[0]._element,old._element)

    def test_path_text_group_failures_after_real_mutation_roll_back(self):
        n=node(self.compiler(),build_cases()[0]);adapter=self.registry.get('curve_arrow_scene')
        for method in ('path','text','group'):
            canvas=Canvas();old=canvas.rect('user',1,2,30,40,'FFFFFF');xml=canvas.slide._element.xml
            real=getattr(canvas,method)
            def fail(*a,**kw):
                real(*a,**kw)
                raise RuntimeError('injected after actual mutation')
            with patch.object(canvas,method,side_effect=fail),self.assertRaises(RuntimeError):adapter.emit(canvas,n.identity,n.geometry.payload,n.style)
            self.assertEqual(canvas.slide._element.xml,xml);self.assertIs(canvas.slide.shapes[0]._element,old._element)

    def test_late_head_and_outer_group_failures_restore_prior_xml_and_order(self):
        n=node(self.compiler(),build_cases()[0]);adapter=self.registry.get('curve_arrow_scene')
        for stage in ('head','outer_group'):
            canvas=Canvas();old=canvas.rect('user',1,2,30,40,'FFFFFF');xml=canvas.slide._element.xml
            real_path,real_group=canvas.path,canvas.group;triggered=[]
            def path(name,*a,**kw):
                shape=real_path(name,*a,**kw)
                if stage=='head' and name.endswith('/ arrowhead'):
                    triggered.append(name);raise RuntimeError('late head failure')
                return shape
            def group(name,*a,**kw):
                shape=real_group(name,*a,**kw)
                if stage=='outer_group' and name==n.identity:
                    triggered.append(name);raise RuntimeError('late outer group failure')
                return shape
            with patch.object(canvas,'path',side_effect=path),patch.object(canvas,'group',side_effect=group),self.assertRaises(RuntimeError):
                adapter.emit(canvas,n.identity,n.geometry.payload,n.style)
            self.assertTrue(triggered);self.assertEqual(canvas.slide._element.xml,xml)
            self.assertIs(canvas.slide.shapes[0]._element,old._element)

    def test_competing_arrow_includes_prior_head_and_complete_shaft_width(self):
        source=deepcopy(build_cases()[0]);geometry=source['objects'][1]['geometry']
        second=deepcopy(geometry['routes'][0]);second['id']='competing-link'
        geometry['routes'].append(second);geometry['failure_policy']='report'
        p=node(self.compiler(),source).geometry.payload
        self.assertEqual(p.routing.edges[0].status,'placed')
        self.assertEqual(p.routing.edges[1].status,'unplaced')
        self.assertTrue(p.routing.edges[1].attempts)

    def test_native_width_or_head_collapse_is_an_explicit_failed_candidate(self):
        for key in ('width','head_width'):
            source=deepcopy(build_cases()[0]);geometry=source['objects'][1]['geometry']
            geometry['routes'][0][key]=1e-12;geometry['failure_policy']='report'
            p=node(self.compiler(),source).geometry.payload
            self.assertEqual(p.unplaced,('conversion',))
            self.assertTrue(any('native' in (a.reason or '') for a in p.routing.edges[0].attempts))

    def test_drawn_compound_obstacle_is_quantized_before_clearance_and_collapsed_hole_refuses(self):
        source=deepcopy(build_cases()[1]);n=node(self.compiler(),source)
        payload=n.geometry.payload
        self.assertEqual(len(payload.routing.protected_obstacles),len(payload.routing.obstacles))
        self.assertEqual(len(payload.drawn_obstacles[0].region.polygons[0][1]),1)
        geometry=source['objects'][1]['geometry']
        geometry['obstacles'].append({'id':'micro-ring','source_id':'device:micro-ring',
            'outer':[[20,45],[25,45],[25,50],[20,50]],
            'holes':[[[22,47],[22.000001,47],[22.000001,47.000001],[22,47.000001]]]})
        with self.assertRaises(ValueError):self.compiler().prepare(source)

    def test_ports_or_direction_stubs_outside_canvas_are_explicit_unplaced(self):
        source=deepcopy(build_cases()[0]);geometry=source['objects'][1]['geometry']
        geometry['routes'][0]['source_ports'][0]['point']=[-10000,135]
        geometry['failure_policy']='report'
        p=node(self.compiler(),source).geometry.payload
        self.assertEqual(p.unplaced,('conversion',))
        self.assertTrue(all('outside the declared canvas' in a.reason for a in p.routing.edges[0].attempts))

    def test_strict_schema_types_fonts_and_strategy_caps(self):
        for mutate in (lambda g:g.update(unknown=1),lambda g:g['routes'][0].update(smoothing=True),
                       lambda g:g['routes'][0].update(source_direction=[0,0]),
                       lambda g:g['routes'][0].update(ink='+FFFFF'),
                       lambda g:g['routes'][0].update(ink='FF_FFF'),
                       lambda g:g['routes'][0].update(ink='１２３４５６'),
                       lambda g:g['routes'][0].update(strategies=[{'routing_margin':0}]*5),
                       lambda g:g['routes'][0].update(strategies=[{'routing_margin':-1}]),
                       lambda g:g['routes'][0].update(strategies=[{'routing_margin':0,'source_port_index':15}]),
                       lambda g:g.update(curve_budgets={'max_attempts':129}),
                       lambda g:g.update(curve_budgets={'max_quality_evaluations':2000001}),
                       lambda g:g['routes'][0].update(max_quality_evaluations=True),
                       lambda g:g.update(selection_policy='approximate'),
                       lambda g:g.update(draw_obstacles=1),
                       lambda g:g['labels'][0]['font'].update(family='missing')):
            source=deepcopy(build_cases()[0]);mutate(source['objects'][1]['geometry'])
            with self.assertRaises(ValueError):self.compiler().prepare(source)
        face=resolve_font('Arial')
        with self.assertRaises(ValueError):register_curve_arrow_scene(default_registry(),PreparedGeometry,
            font_faces={'sans':replace(face,family='Invented family')})

    def test_seven_full_scenes_native_oracle_audit_and_reopen(self):
        from build_curve_scene_benchmark import build
        with tempfile.TemporaryDirectory() as tmp:
            report=build(Path(tmp)/'benchmark')
            self.assertEqual(len(report['artifacts']),7)
            self.assertGreater(report['first_fail_then_success_edges'],0)
            for artifact in report['artifacts']:
                self.assertEqual(artifact['native_audit'],{'errors':0,'warnings':0,'media':0})
                self.assertTrue(artifact['oracle']['all_clear'])
            with self.assertRaises(FileExistsError):build(Path(tmp)/'benchmark')


class CurveSceneOptionalTests(unittest.TestCase):
    def test_import_and_registration_do_not_require_backend(self):
        r=registry();self.assertIn('curve_arrow_scene',r.kinds)
        if not HAS_SHAPELY:
            with self.assertRaisesRegex(ImportError,'Shapely'):SceneCompiler(registry=r).prepare(build_cases()[0])


if __name__=='__main__':unittest.main()
