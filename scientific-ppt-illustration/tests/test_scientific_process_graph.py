# SPDX-License-Identifier: MIT
"""Focused protocol/planning/native-preservation tests; no Office claims."""
from dataclasses import replace
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'scripts'), str(ROOT/'examples')]
from lxml import etree
from font_metrics import resolve_font
from planar_geometry import PolygonRegion
from pptx_primitives import Canvas
from scientific_process_graph import (GraphNode, GraphPort, GraphEdge, GraphLabel, GraphCondition,
    ProcessGraphOptions, ProcessGraphBudget, ProcessGraphError, ProcessGraphBudgetError,
    prepare_process_graph, emit_process_graph)
from build_process_graph_benchmark import saved_oracle, negative_saved_files
import scientific_process_graph as module


def source(leader=False):
    a = GraphNode('overview','source:shared',PolygonRegion(((100,250),(220,250),(220,330),(100,330))),
                  (('out',(220,290)),('caption',(160,250))))
    b = GraphNode('detail','source:shared',PolygonRegion(((500,250),(620,250),(620,330),(500,330))),
                  (('in',(500,290)),))
    ports = (GraphPort('out','overview','out',(244,290)),GraphPort('in','detail','in',(476,290)))
    labels = (GraphLabel('title','author:title','Explicit source association',(30,25),fixed_top_left=(30,25),size=20),)
    if leader:
        ports += (GraphPort('caption','overview','caption',(160,226)),)
        labels += (GraphLabel('caption','source:shared','Source overview',(160,250),node_id='overview',
                              fixed_top_left=(90,180),leader_anchor=(160,250),size=12),)
    else:
        labels += (GraphLabel('caption','source:shared','Source overview',(100,210),node_id='overview',
                              fixed_top_left=(100,210),size=12),)
    return {'id':'unit','nodes':(a,b),'ports':ports,
        'edges':(GraphEdge('association','author:relation','out','in','association'),),
        'labels':labels,'conditions':(GraphCondition('condition','author:condition','edge','association',
            'same authored source',(310,240),fixed_top_left=(310,240),size=12),)}


class ProcessGraphTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fonts={'sans':resolve_font('Arial')}

    def prepare(self, values=None, **kwargs):
        c=values or source()
        return prepare_process_graph(c['nodes'],c['ports'],c['edges'],c['labels'],c['conditions'],
            canvas=(800,500),font_faces=self.fonts,draw_nodes=kwargs.pop('draw_nodes',True),**kwargs)

    def test_shared_scientific_source_distinct_instances_and_port_endpoints(self):
        c=source();p=self.prepare(c);self.assertTrue(p.ready,p.report)
        self.assertEqual([n.source_id for n in p.nodes],['source:shared','source:shared'])
        with tempfile.TemporaryDirectory() as tmp:
            canvas=Canvas(800,500);emit_process_graph(canvas,'Process graph',p)
            path=Path(tmp)/'source.pptx';canvas.save(path); report=saved_oracle(path,c)
            self.assertLess(report['max_endpoint_error_px'],.003)
            self.assertEqual(report['relations'],[('association','association','overview','detail')])
            self.assertNotIn('/Users/',json.dumps(p.record()))

    def test_conflicting_direction_is_not_silently_reinterpreted(self):
        from scene_process_graph import _parse
        for kind, directed in (("association",True),("transport",False),("transport",1)):
            with self.assertRaisesRegex(ValueError,'Direction conflicts'):
                _parse({"edges":[{"kind":kind,"directed":directed}]},(800,500))

    def test_relation_kind_not_id_or_colour_decides_direction(self):
        # Same authorship and geometry throughout; the word "association"
        # remains in the public ID even on the directed controls.
        from pptx import Presentation
        with tempfile.TemporaryDirectory() as tmp:
            for kind in module.KINDS:
                with self.subTest(kind=kind):
                    c=source()
                    c['edges']=(replace(c['edges'][0], kind=kind, ink='32576C'),)
                    plan=self.prepare(c)
                    self.assertTrue(plan.ready,plan.report)
                    canvas=Canvas(800,500)
                    emit_process_graph(canvas,'Process graph',plan)
                    path=Path(tmp)/(kind+'.pptx'); canvas.save(path)
                    saved=Presentation(path)
                    names=saved.slides[0].shapes[0]._element.xpath('.//p:cNvPr/@name')
                    base='Process graph/routes/edge:association/'
                    self.assertIn(base+'shaft',names)
                    self.assertEqual(base+'head' in names,kind!='association')
                    resaved=path.with_suffix('.edited.pptx'); saved.save(resaved)
                    self.assertEqual(saved_oracle(resaved,c)['cost'],dict(plan.cost))

    def test_actual_saved_wrong_condition_source_tip_and_kind_are_detected(self):
        c=source();p=self.prepare(c)
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp);canvas=Canvas(800,500);emit_process_graph(canvas,'Process graph',p)
            path=out/'good.pptx';canvas.save(path)
            negatives=negative_saved_files(path,out,c)
            self.assertEqual(len(negatives),4)
            self.assertTrue(all(n['detected'] for n in negatives))

    def test_scientific_source_is_not_an_endpoint_instance(self):
        c=source();c['ports']=(replace(c['ports'][0],node_id='source:shared'),c['ports'][1])
        with self.assertRaises(ProcessGraphError):self.prepare(c)

    def test_type_namespaces_allow_a_node_and_edge_with_same_public_id(self):
        c=source();c['nodes']=(replace(c['nodes'][0],instance_id='association'),c['nodes'][1])
        c['ports']=(replace(c['ports'][0],node_id='association'),c['ports'][1])
        c['labels']=(c['labels'][0],replace(c['labels'][1],node_id='association'))
        p=self.prepare(c);self.assertTrue(p.ready,p.report)
        with tempfile.TemporaryDirectory() as tmp:
            canvas=Canvas(800,500);emit_process_graph(canvas,'Process graph',p)
            path=Path(tmp)/'namespaced.pptx';canvas.save(path);saved_oracle(path,c)

    def test_each_edge_has_only_its_incident_corridors_not_global_openings(self):
        a=GraphNode('shared','material:shared',PolygonRegion(((100,240),(220,240),(220,350),(100,350))),
            (('upper',(220,265)),('lower',(220,325))))
        b=GraphNode('top','material:top',PolygonRegion(((500,220),(620,220),(620,290),(500,290))), (('in',(500,255)),))
        c=GraphNode('bottom','material:bottom',PolygonRegion(((500,360),(620,360),(620,430),(500,430))), (('in',(500,395)),))
        values={'nodes':(a,b,c),'ports':(GraphPort('u','shared','upper',(244,265)),GraphPort('ui','top','in',(476,255)),
            GraphPort('l','shared','lower',(244,325)),GraphPort('li','bottom','in',(476,395))),
            'edges':(GraphEdge('upper','author:upper','u','ui','product_branch'),GraphEdge('lower','author:lower','l','li','product_branch')),
            'labels':(GraphLabel('title','author:title','Explicit branches',(30,25),fixed_top_left=(30,25),size=20),),'conditions':()}
        self.assertTrue(self.prepare(values).ready)
        original=module._arrow_ink
        def invalid_solver_ink(arrow):
            ink=original(arrow)
            if arrow.route_id=='edge:upper':
                from shapely.geometry import Point
                ink=ink.union(Point(217,325).buffer(2))
            return ink
        with patch.object(module,'_arrow_ink',side_effect=invalid_solver_ink):
            p=self.prepare(values)
        self.assertFalse(p.ready)
        self.assertTrue(any('nonincident node/corridor: upper -> shared' in x for x in p.report['failures']))

    def test_unknown_owner_and_wrong_port_or_anchor_reject(self):
        for kind in ('owner','port','anchor'):
            c=source()
            if kind=='owner':c['conditions']=(replace(c['conditions'][0],owner_id='unknown'),)
            elif kind=='port':c['edges']=(replace(c['edges'][0],source_port='unknown'),)
            else:c['ports']=(replace(c['ports'][0],anchor_id='unknown'),c['ports'][1])
            with self.subTest(kind=kind),self.assertRaises(ProcessGraphError):self.prepare(c)

    def test_ports_cannot_start_in_blank_space_or_escape_inside_a_node(self):
        c=source();c['nodes']=(replace(c['nodes'][0],anchors=(('out',(250,200)),)),c['nodes'][1])
        with self.assertRaises(ProcessGraphError):self.prepare(c)
        c=source();c['ports']=(replace(c['ports'][0],escape=(210,290)),c['ports'][1])
        with self.assertRaises(ProcessGraphError):self.prepare(c)

    def test_finite_corridor_cannot_cross_second_island_or_remove_whole_node(self):
        c=source();c['nodes']=(replace(c['nodes'][0],contour=PolygonRegion.from_polygons((
            (((100,250),(220,250),(220,330),(100,330)),()),
            (((235,270),(255,270),(255,310),(235,310)),())))),c['nodes'][1])
        c['ports']=(replace(c['ports'][0],escape=(280,290)),c['ports'][1])
        with self.assertRaises(ProcessGraphError):self.prepare(c)
        with self.assertRaises(ProcessGraphError):self.prepare(options=ProcessGraphOptions(max_node_cut_fraction=.01))

    def test_external_geometry_can_be_drawn_once_by_caller(self):
        c=source();p=self.prepare(c,draw_nodes=False);self.assertTrue(p.ready,p.report)
        canvas=Canvas(800,500)
        for node in c['nodes']:canvas.path('External '+node.instance_id,node.contour.to_commands(),node.fill)
        before=[s._element for s in canvas.slide.shapes]
        root=emit_process_graph(canvas,'Process graph',p)
        self.assertEqual(list(canvas.slide.shapes)[:2][0]._element,before[0])
        self.assertFalse(root._element.xpath('.//p:cNvPr[contains(@name,"/node:")]'))
        self.assertEqual(len(canvas.slide.shapes),3)

    def test_external_contour_budget_survives_replay_and_native_save(self):
        from pptx import Presentation
        c=source()
        c['nodes']=tuple(replace(n,contour=PolygonRegion.from_polygons(
            n.contour.polygons,max_vertices=20000)) for n in c['nodes'])
        p=self.prepare(c,draw_nodes=False);self.assertTrue(p.ready,p.report)
        canvas=Canvas(800,500)
        for node in c['nodes']:canvas.path('External '+node.instance_id,node.contour.to_commands(),node.fill)
        originals=tuple(s._element for s in canvas.slide.shapes)
        emit_process_graph(canvas,'Process graph',p)
        self.assertEqual([n['max_vertices'] for n in json.loads(p.source_json)['nodes']],[20000,20000])
        self.assertEqual(tuple(s._element for s in canvas.slide.shapes)[:2],originals)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'external-budget.pptx';canvas.save(path)
            reopened=Presentation(path)
            self.assertEqual([s.name for s in reopened.slides[0].shapes],
                ['External overview','External detail','Process graph'])
        changed_source=json.loads(p.source_json);changed_source['nodes'][0]['max_vertices']=10000
        changed_node=replace(p.nodes[0],contour=PolygonRegion.from_polygons(p.nodes[0].contour.polygons))
        for changed in (replace(p,source_json=module._json(changed_source)),
                        replace(p,nodes=(changed_node,*p.nodes[1:]))):
            before=etree.tostring(canvas.slide._element)
            with patch.object(canvas,'path',side_effect=AssertionError('Canvas touched')):
                with self.assertRaisesRegex(ProcessGraphError,'deterministic replay'):
                    emit_process_graph(canvas,'Rejected replay',changed)
            self.assertEqual(etree.tostring(canvas.slide._element),before)
            self.assertEqual(tuple(s._element for s in canvas.slide.shapes)[:2],originals)

    def test_holes_and_multipart_node_geometry_survive_native_save(self):
        c=source();region=PolygonRegion.from_polygons((
            (((100,250),(220,250),(220,330),(100,330)),(((130,270),(130,300),(160,300),(160,270)),)),
            (((110,380),(140,380),(140,410),(110,410)),())))
        c['nodes']=(replace(c['nodes'][0],contour=region),c['nodes'][1]);p=self.prepare(c)
        self.assertTrue(p.ready,p.report)
        with tempfile.TemporaryDirectory() as tmp:
            canvas=Canvas(800,500);emit_process_graph(canvas,'Process graph',p)
            path=Path(tmp)/'compound.pptx';canvas.save(path)
            self.assertEqual(saved_oracle(path,c)['node_holes']['overview'],1)

    def test_caption_leader_uses_dedicated_anchor_port_and_joint_budget(self):
        c=source(leader=True);p=self.prepare(c);self.assertTrue(p.ready,p.report)
        self.assertEqual(p.report['leader_port_bindings'],{'caption':'caption'})
        self.assertEqual(p.report['combined_reservations']['route_nodes'],580)
        c['labels']=(*c['labels'][:-1],replace(c['labels'][-1],leader_anchor=(150,250)))
        with self.assertRaises(ProcessGraphError):self.prepare(c)

    def test_candidate_and_leader_reservations_are_not_reset(self):
        p=self.prepare(options=ProcessGraphOptions(routing_margins=(0,2)))
        self.assertTrue(p.ready,p.report);self.assertEqual(p.report['reservations']['attempts'],2)
        self.assertEqual(p.report['reservations']['route_nodes'],800)
        with self.assertRaises(ProcessGraphBudgetError):
            self.prepare(source(leader=True),budget=ProcessGraphBudget(max_route_nodes=500))
        with self.assertRaises(ProcessGraphBudgetError):ProcessGraphBudget(max_edges=7)

    def test_declared_condition_owner_is_not_inferred_science(self):
        c=source();c['conditions']=(GraphCondition('node-condition','author:declared','node','overview',
            'author supplied',(100,165),fixed_top_left=(100,165),size=12),)
        p=self.prepare(c);self.assertTrue(p.ready,p.report)
        self.assertIn('no inference',p.report['condition_scope'])

    def test_condition_unique_visual_owner_rejects_equal_and_near_equal_nodes(self):
        for x in (347.,347.2):
            c=source();c['conditions']=(GraphCondition('ambiguous','author:declared','node','overview',
                'X',(x,200),fixed_top_left=(x,200),size=12,max_distance_px=200),)
            with self.subTest(x=x):
                p=self.prepare(c)
                self.assertFalse(p.ready,p.report)
                self.assertTrue(any('ambiguous' in reason for reason in p.report['failures']))
                with self.assertRaises(ProcessGraphError):emit_process_graph(Canvas(800,500),'Process graph',p)

    def test_condition_unique_visual_owner_applies_to_parallel_edges(self):
        nodes=[];ports=[];edges=[]
        for name,y in (('upper',220),('lower',380)):
            a=GraphNode(name+'-a','source:a',PolygonRegion(((100,y-30),(220,y-30),(220,y+30),(100,y+30))), (('out',(220,y)),))
            b=GraphNode(name+'-b','source:b',PolygonRegion(((500,y-30),(620,y-30),(620,y+30),(500,y+30))), (('in',(500,y)),))
            nodes.extend((a,b));ports.extend((GraphPort(name+'-out',a.instance_id,'out',(244,y)),GraphPort(name+'-in',b.instance_id,'in',(476,y))))
            edges.append(GraphEdge(name,'author:'+name,name+'-out',name+'-in','transport'))
        for y in (284.5,284.7):
            c={'nodes':tuple(nodes),'ports':tuple(ports),'edges':tuple(edges),
               'labels':(GraphLabel('title','author:title','Explicit parallel relations',(30,25),fixed_top_left=(30,25),size=20),),
               'conditions':(GraphCondition('ambiguous','author:condition','edge','upper','X',(347,y),fixed_top_left=(347,y),size=12,max_distance_px=200),)}
            with self.subTest(y=y):
                p=self.prepare(c);self.assertFalse(p.ready,p.report)
                self.assertTrue(any('ambiguous' in reason for reason in p.report['failures']))

    def test_not_ready_preserves_failures_and_never_emits_partial_graph(self):
        c=source();c['labels']=(replace(c['labels'][0],fixed_top_left=(110,260)),)
        p=self.prepare(c);self.assertFalse(p.ready);self.assertTrue(p.report['failures'])
        canvas=Canvas(800,500)
        with patch.object(canvas,'path',side_effect=AssertionError('Canvas touched')):
            with self.assertRaises(ProcessGraphError):emit_process_graph(canvas,'Process graph',p)
        self.assertEqual(len(canvas.slide.shapes),0)

    def test_payload_cost_style_and_declared_edges_tampering_reject_before_canvas(self):
        p=self.prepare()
        changes=(replace(p,cost=(('shapes',1),('commands',0))),
                 replace(p,style_json='{}'),replace(p,edges=(replace(p.edges[0],kind='transport'),)))
        for changed in changes:
            canvas=Canvas(800,500)
            with self.subTest(changed=changed.cost),patch.object(canvas,'path',side_effect=AssertionError('Canvas touched')):
                with self.assertRaises(ProcessGraphError):emit_process_graph(canvas,'Process graph',changed)

    def test_failure_and_silent_mutation_restore_nested_original_nodes(self):
        p=self.prepare()
        for silent in (False,True):
            canvas=Canvas(800,500);leaf=canvas.rect('User leaf',20,400,70,40,'AABBCC')
            group=canvas.group('User assembly',[leaf]); old=etree.tostring(canvas.slide._element)
            original=canvas.path
            def injected(*args,**kwargs):
                leaf.name='Unexpected mutation';group.name='Unexpected group'
                if not silent:raise RuntimeError('injected emission failure')
                return original(*args,**kwargs)
            with self.subTest(silent=silent),patch.object(canvas,'path',side_effect=injected):
                with self.assertRaisesRegex(ValueError if silent else RuntimeError,'changed|injected'):
                    emit_process_graph(canvas,'Process graph',p)
            self.assertEqual(etree.tostring(canvas.slide._element),old)
            self.assertIs(group.shapes[0]._element,leaf._element)
            self.assertEqual(leaf.name,'User leaf')

    def test_missing_geometry_dependency_is_an_executed_isolated_refusal(self):
        code='''import builtins,sys
sys.path.insert(0,sys.argv[1])
old=builtins.__import__
def blocked(name,*a,**kw):
 if name=='shapely' or name.startswith('shapely.'): raise ImportError('isolated optional dependency')
 return old(name,*a,**kw)
builtins.__import__=blocked
import scientific_process_graph as m
try:m.prepare_process_graph((),(),(),(),canvas=(800,500),font_faces={'sans':None})
except ImportError as e:
 assert 'equipped Shapely' in str(e)
 print('import safe; preparation explicitly refused missing required geometry')
else:raise AssertionError('missing dependency accepted')
'''
        result=subprocess.run([sys.executable,'-B','-c',code,str(ROOT/'scripts')],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn('explicitly refused',result.stdout)


if __name__=='__main__':unittest.main()
