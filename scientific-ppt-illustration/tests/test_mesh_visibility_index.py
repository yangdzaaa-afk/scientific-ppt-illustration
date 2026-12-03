# SPDX-License-Identifier: MIT
"""Independent broad-phase oracles, strict payload/native parity and budgets."""
from dataclasses import replace
import importlib.util
from itertools import repeat
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
import mesh_visibility as mv
from mesh_index_cases import cases,patches,assert_equivalent,native_xml,execution,stable_hash
from spatial_geometry import Mesh,MeshLayer,Camera

HAS_GEOMETRY=importlib.util.find_spec('shapely') is not None


class IndexProtocolTests(unittest.TestCase):
    def test_budget_strict_type_range_and_modes(self):
        for name in mv.VisibilityIndexBudget.__dataclass_fields__:
            for value in (0,-1,True,1.5,float('inf'),float('nan'),getattr(mv.VisibilityIndexBudget,name)+1):
                with self.subTest(name=name,value=value),self.assertRaises(ValueError):mv.VisibilityIndexBudget(**{name:value})
        for mode in ('unknown',True,[],None):
            with self.assertRaisesRegex(ValueError,'execution_mode'):
                mv.prepare_opaque_scene((),Camera(),execution_mode=mode)

    def test_independent_2d_3d_inclusive_bbox_oracle_and_ties(self):
        for d in (2,3):
            # Equal bounds, zero thickness, negative/reversed positions and
            # nextafter contacts. Expected is an independent scalar loop.
            boxes=[]
            for i in range(97):
                low=tuple(((i*(k+3))%13-7)*.25 for k in range(d))
                boxes.append(low+tuple(v+(0 if i%4==0 else .5) for v in low))
            boxes.extend([boxes[0]]*10)
            e=mv._Execution('indexed',mv.VisibilityIndexBudget());index=mv._AABBIndex(iter(boxes),e)
            for q in boxes+[tuple([-100]*d+[100]*d)]:
                expected=tuple(i for i,b in enumerate(boxes) if not any(b[k]>q[k+d] or q[k]>b[k+d] for k in range(d)))
                self.assertEqual(index.query(q),expected)
            index.close();self.assertEqual(e.live_slots,0)
        e=mv._Execution('indexed',mv.VisibilityIndexBudget(max_entries=4))
        with self.assertRaisesRegex(mv.VisibilityBudgetError,'entries'):mv._AABBIndex(repeat((0,0,1,1)),e)

    def test_invalid_index_boxes_and_queries(self):
        for box in ((1,0,0,1),(0,0,math.inf,1),(0,False,1,1),(0,1,2)):
            with self.assertRaises(ValueError):mv._AABBIndex((box,),mv._Execution('indexed',mv.VisibilityIndexBudget()))
        index=mv._AABBIndex(((0,0,1,1),),mv._Execution('indexed',mv.VisibilityIndexBudget()))
        for box in ((1,0,0,1),(0,0,math.nan,1),(0,0,1)):
            with self.assertRaises(ValueError):index.query(box)

    def test_triangle_epsilon_conservative_superset_at_offsets_and_scales(self):
        from mesh_processing import _triangle_collision
        for offset,scale in ((0,1),(1e8,1),(0,1e-3),(0,1e5)):
            # Two coplanar disjoint-source triangles separated by <=epsilon.
            eps=max(1e-12,math.sqrt(2)*scale*1e-10,(offset+scale)*2e-15)
            points=((offset,0,0),(offset+scale,0,0),(offset,scale,0),
                    (offset+scale+eps*.25,0,0),(offset+2*scale,0,0),(offset+scale,scale,0))
            triangles=(((0,1,2),),((3,4,5),))
            counter=mv._Counter(mv.VisibilityBudget(),mv._Execution('indexed',mv.VisibilityIndexBudget()))
            candidates=list(mv._collision_candidates(triangles,points,counter))
            # Oracle enumerates exact routine without consulting the tree.
            exact=_triangle_collision(points[:3],points[3:],())
            if exact:self.assertEqual(len(candidates),1)
            self.assertGreaterEqual(mv._collision_expansion(points,triangles),eps)

    def test_collision_fan_candidates_cover_independent_pair_epsilon_oracle_in_old_order(self):
        mesh=patches(((i%5*.7,i//5*.6,i%5*.7+1,i//5*.6+1,(i%3)*1e-13) for i in range(20)))
        triangles=tuple(((f[0],f[1],f[2]),(f[0],f[2],f[3])) for f in mesh.faces)
        counter=mv._Counter(mv.VisibilityBudget(),mv._Execution('indexed',mv.VisibilityIndexBudget()))
        actual=list(mv._collision_candidates(triangles,mesh.vertices,counter))
        keys=[(i,j,triangles[i].index(a),triangles[j].index(b)) for i,j,a,b in actual]
        self.assertEqual(keys,sorted(set(keys)))
        expected=set()
        for i,face in enumerate(triangles):
            for j in range(i):
                for ai,ta in enumerate(face):
                    for bi,tb in enumerate(triangles[j]):
                        a=tuple(mesh.vertices[v] for v in ta);b=tuple(mesh.vertices[v] for v in tb)
                        eps=max(1e-12,max(math.dist(p,q) for tri in (a,b) for p,q in zip(tri,tri[1:]+tri[:1]))*1e-10,
                                max(abs(v) for p in a+b for v in p)*2e-15)
                        if all(max(p[k] for p in a)+eps>=min(p[k] for p in b) and
                               max(p[k] for p in b)+eps>=min(p[k] for p in a) for k in range(3)):
                            expected.add((i,j,ai,bi))
        self.assertTrue(expected.issubset(set(keys)));self.assertTrue(expected)
        self.assertEqual(counter.counts['collision_tests'],20*19//2*4)


@unittest.skipUnless(HAS_GEOMETRY,'optional Shapely geometry environment')
class IndexIntegrationTests(unittest.TestCase):
    def compare(self,layers,camera,**options):
        a=mv.prepare_opaque_scene(layers,camera,**options)
        b=mv.prepare_opaque_scene(layers,camera,execution_mode='brute_force',**options)
        assert_equivalent(a,b);self.assertEqual(native_xml(a)[2],native_xml(b)[2]);return a,b

    def test_six_workloads_complete_payload_record_and_native_equality(self):
        for stem,layers,camera,options,_ in cases():
            with self.subTest(stem=stem):
                a,b=self.compare(layers,camera,**options)
                x,y=(dict(execution(p)['counts']) for p in (a,b))
                for key in ('face_intersection_calls','edge_intersection_calls'):
                    self.assertEqual(x.get(key,0),y.get(key,0))
                if stem.startswith('sparse'):
                    for key in ('face_candidate_visits','edge_candidate_visits','collision_exact_calls'):
                        self.assertLessEqual(x.get(key,0),.25*y[key])
                if stem.startswith('apertures'):
                    rear=next(r for r in a.visible_regions if r.source==('Rear panel',0))
                    self.assertEqual(len(rear.polygons),3)
                    self.assertEqual(sum(len(holes) for _,holes in rear.polygons),6)
                    self.assertFalse(any(r.source[0]=='Hidden stack' for r in a.visible_regions))

    def test_edge_modes_slab_culling_model_offset_scale_and_page_translation(self):
        from mesh_visibility_fixtures import cases as old_cases
        _,layers,camera,_=old_cases()[4]
        for edge_mode in ('none','features','all'):
            for cull in (False,True):
                self.compare(layers,replace(camera,origin=(100000,200000)),edge_mode=edge_mode,cull_backfaces=cull,depth_clip=(-.85,1.4))
        layer=MeshLayer('plane',patches(((0,0,2,2,0),)))
        for offset,scale in ((0,.1),(0,100),(1e5,1)):
            shifted=MeshLayer('plane',Mesh(tuple((x+offset,y+offset,z+offset) for x,y,z in layer.mesh.vertices),layer.mesh.faces))
            self.compare((shifted,),Camera(azimuth=0,elevation=0,scale=scale,origin=(0,0)),edge_mode='all')

    def test_legacy_logical_budget_boundaries_do_not_become_candidate_counts(self):
        _,layers,camera,_,_=cases()[0]
        prepared=mv.prepare_opaque_scene(layers,camera)
        counts=dict(dict(prepared.statistics)['counters'])
        for key in ('pair_tests','collision_tests','edge_face_tests','work_vertices','output_vertices'):
            for delta in (-1,0,1):
                for mode in ('indexed','brute_force'):
                    opts={'budget':replace(mv.VisibilityBudget(),**{'max_'+key:counts[key]+delta}),'execution_mode':mode}
                    with self.subTest(key=key,delta=delta,mode=mode):
                        if delta<0:
                            with self.assertRaises(mv.VisibilityBudgetError):mv.prepare_opaque_scene(layers,camera,**opts)
                        else:self.assertEqual(dict(dict(mv.prepare_opaque_scene(layers,camera,**opts).statistics)['counters']),counts)
        no_edges=mv.prepare_opaque_scene(layers,camera,edge_mode='none',budget=mv.VisibilityBudget(max_edge_face_tests=1))
        self.assertNotIn('edge_face_tests',dict(dict(no_edges.statistics)['counters']))
        # A single source polygon has multiple fan triangles but zero cross-face pairs.
        single=mv.prepare_opaque_scene((MeshLayer('one',patches(((0,0,1,1,0),))),),camera)
        self.assertNotIn('collision_tests',dict(dict(single.statistics)['counters']))

    def test_all_index_budget_exhaustions_are_explicit_before_output(self):
        _,layers,camera,_,_=cases()[0]
        from pptx_primitives import Canvas
        canvas=Canvas();prior=canvas.rect('Prior',10,10,20,20,'123456');xml=canvas.slide._element.xml
        for key in mv.VisibilityIndexBudget.__dataclass_fields__:
            with self.subTest(key=key),patch.object(canvas,'path',side_effect=AssertionError('must not emit')):
                with self.assertRaisesRegex(mv.VisibilityBudgetError,'index'):
                    mv.draw_opaque_scene(canvas,'Rejected',layers,camera,index_budget=replace(mv.VisibilityIndexBudget(),**{key:1}))
            self.assertEqual(canvas.slide._element.xml,xml);self.assertIs(canvas.slide.shapes[0]._element,prior._element)

    def test_new_budget_exact_success_boundaries(self):
        _,layers,camera,_,_=cases()[2]
        measured=dict(execution(mv.prepare_opaque_scene(layers,camera))['counts'])
        for key in mv.VisibilityIndexBudget.__dataclass_fields__:
            field=key.removeprefix('max_')
            cost=measured['index_peak_storage_slots' if field=='storage_slots' else 'index_'+field]
            for delta in (-1,0,1):
                budget=replace(mv.VisibilityIndexBudget(),**{key:cost+delta})
                with self.subTest(key=key,delta=delta):
                    if delta<0:
                        with self.assertRaises(mv.VisibilityBudgetError):mv.prepare_opaque_scene(layers,camera,index_budget=budget)
                    else:mv.prepare_opaque_scene(layers,camera,index_budget=budget)

    def test_ambiguity_sources_and_categories_equal(self):
        a=patches(((0,0,2,2,0),))
        cases_bad=[(MeshLayer('same layer',patches(((0,0,2,2,0),(1,1,3,3,0)))),),
                   (MeshLayer('A',a),MeshLayer('B',a)),
                   (MeshLayer('A',a),MeshLayer('near',patches(((0,0,2,2,1e-10),)))),
                   (MeshLayer('contact',patches(((0,0,1,1,0),(1,0,2,1,0)))),),
                   (MeshLayer('bad adjacency',Mesh(a.vertices,((0,1,2),(0,1,3)))),)]
        for layers in cases_bad:
            errors=[]
            for mode in ('indexed','brute_force'):
                with self.assertRaises(mv.VisibilityError) as caught:
                    mv.prepare_opaque_scene(layers,Camera(azimuth=0,elevation=0,scale=40),execution_mode=mode)
                errors.append((type(caught.exception).__name__,str(caught.exception)))
            self.assertEqual(*errors)

    def test_hashseed_exact_replay_stability(self):
        source="""import json,sys
from mesh_index_cases import cases,stable_hash
from dataclasses import asdict
from mesh_visibility import prepare_opaque_scene
print(stable_hash([asdict(prepare_opaque_scene(l,c,**o)) for _,l,c,o,_ in cases()]))
"""
        outputs=[]
        for seed in ('0','1','371'):
            env=dict(os.environ,PYTHONHASHSEED=seed,PYTHONPATH=os.pathsep.join((str(ROOT/'scripts'),str(ROOT/'examples'))))
            outputs.append(subprocess.check_output([sys.executable,'-B','-c',source],env=env,text=True).strip())
        self.assertEqual(len(set(outputs)),1)

    def test_emitter_failures_preserve_existing_identity_and_xml(self):
        _,layers,camera,options,_=cases()[2];prepared=mv.prepare_opaque_scene(layers,camera,**options)
        from pptx_primitives import Canvas
        for operation in ('path','group'):
            canvas=Canvas();prior=canvas.rect('Prior',0,0,10,10,'123456');xml=canvas.slide._element.xml
            original=getattr(canvas,operation);calls=0
            def injected(*args,**kwargs):
                nonlocal calls
                result=original(*args,**kwargs);calls+=1
                if operation=='group' or calls==2:raise RuntimeError('injected after mutation')
                return result
            with patch.object(canvas,operation,side_effect=injected),self.assertRaises(RuntimeError):
                mv.emit_opaque_scene(canvas,'Fail',prepared)
            self.assertEqual(canvas.slide._element.xml,xml);self.assertIs(canvas.slide.shapes[0]._element,prior._element)


if __name__=='__main__':unittest.main()
