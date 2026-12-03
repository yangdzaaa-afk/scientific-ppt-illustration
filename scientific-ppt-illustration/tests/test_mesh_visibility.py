# SPDX-License-Identifier: MIT
"""Independent depth/coverage oracles and native visibility invariants."""
import importlib.util
from itertools import repeat
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from audit_pptx import audit
from pptx import Presentation
from pptx_primitives import Canvas
from spatial_geometry import Camera,Mesh,MeshLayer,PreparedMeshScene
from mesh_visibility import (VisibilityBudget,VisibilityTolerance,VisibilityError,VisibilityAmbiguity,
    VisibilityBudgetError,prepare_opaque_scene,emit_opaque_scene,draw_opaque_scene)

HAS_SHAPELY=importlib.util.find_spec('shapely') is not None


class VisibilityProtocolTests(unittest.TestCase):
    def test_options_reject_nonfinite_boolean_and_invalid_budgets(self):
        for options in ({'depth':float('nan')},{'area_px2':0},{'overlay_grid_px':.1},{'min_feature_px':True}):
            with self.subTest(options=options),self.assertRaises(ValueError):VisibilityTolerance(**options)
        for options in ({'max_faces':0},{'max_pair_tests':True},{'max_face_vertices':2}):
            with self.subTest(options=options),self.assertRaises(ValueError):VisibilityBudget(**options)


def patch_layer(name,z,extent=2,color='719CAC'):
    vertices=tuple((x,y,z(x,y)) for x,y in ((-extent,-extent),(extent,-extent),(extent,extent),(-extent,extent)))
    return MeshLayer(name,Mesh(vertices,((0,1,2,3),)),color)


@unittest.skipUnless(HAS_SHAPELY,'optional Shapely geometry environment')
class MeshVisibilityTests(unittest.TestCase):
    def setUp(self):self.camera=Camera(azimuth=0,elevation=0,origin=(250,250),scale=40)

    def test_crossing_depth_planes_split_both_faces_and_repair_centroid_failure(self):
        layers=(patch_layer('A',lambda x,y:x),patch_layer('B',lambda x,y:-x,color='BC7964'))
        result=prepare_opaque_scene(layers,self.camera,ambient=1)
        self.assertIsInstance(result,PreparedMeshScene)
        self.assertEqual(len(result.visible_regions),2)
        self.assertEqual(result.depth_evidence[0].relation,'crossing_depth_equality_split')
        for region in result.visible_regions:self.assertAlmostEqual(region.area_px2,12800)
        from shapely.geometry import Polygon,Point
        for x,expected in ((210,'B'),(290,'A')):
            actual=[r.source[0] for r in result.visible_regions if any(Polygon(s,h).contains(Point(x,250)) for s,h in r.polygons)]
            self.assertEqual(actual,[expected])
        self.assertEqual(dict(result.statistics)['native_symmetric_difference_area_px2'],0)
        self.assertGreater(sum(bool(edge.hidden_intervals) for edge in result.edges),0)
        self.assertTrue(any(b.kind=='depth_occlusion_cut' and b.role=='visible_surface_partition' for b in result.generated_boundaries))
        self.assertTrue(all('geometry_edge' in e.categories for e in result.edges))

    def test_hole_and_islands_stay_one_compound_shape_per_source(self):
        rear=patch_layer('Rear',lambda x,y:0,3)
        center=patch_layer('Front',lambda x,y:1,1,'BC7964')
        result=prepare_opaque_scene((rear,center),self.camera,ambient=1,edge_mode='none')
        region=next(r for r in result.visible_regions if r.source[0]=='Rear')
        self.assertEqual(len(region.polygons),1);self.assertEqual(len(region.polygons[0][1]),1)
        self.assertEqual(sum(command[0]=='Z' for command in region.commands),2)
        bar=MeshLayer('Bar',Mesh(((-.5,-4,1),(.5,-4,1),(.5,4,1),(-.5,4,1)),((0,1,2,3),)))
        split=prepare_opaque_scene((rear,bar),self.camera,edge_mode='none')
        region=next(r for r in split.visible_regions if r.source[0]=='Rear')
        self.assertEqual(len(region.polygons),2)
        self.assertEqual(split.shape_count,3)

    def test_analytic_hidden_edge_interval_matches_occluder_width(self):
        rear=patch_layer('Rear',lambda x,y:0,2)
        front=MeshLayer('Front',Mesh(((-.5,-3,1),(.5,-3,1),(.5,3,1),(-.5,3,1)),((0,1,2,3),)))
        result=prepare_opaque_scene((rear,front),self.camera)
        edge=next(e for e in result.edges if e.source==('Rear',0,1))
        self.assertEqual(edge.hidden_intervals,((.375,.625),))
        self.assertEqual(edge.visible_intervals,((0.,.375),(.625,1.)))
        self.assertEqual(len(edge.commands),4)

    def test_camera_rotation_and_affine_depth_match_direct_projected_points(self):
        camera=Camera(azimuth=23,elevation=19,origin=(320,220),scale=75)
        layer=patch_layer('plane',lambda x,y:.4*x-.2*y)
        result=prepare_opaque_scene((layer,),camera,edge_mode='none')
        face=result.projected_faces[0]
        for p in ((0,0,0),(.5,.2,.16),(-1,1,-.6)):
            x,y,z=camera.project(p)
            self.assertAlmostEqual(face.depth_at(x-camera.origin[0],y-camera.origin[1]),z,places=12)

    def test_coarser_overlay_grid_does_not_invent_generated_boundaries(self):
        camera=Camera(azimuth=23,elevation=19,origin=(320,220),scale=75)
        layer=patch_layer('plane',lambda x,y:.4*x-.2*y)
        for grid in (1e-7,1e-5,1e-4):
            tolerance=VisibilityTolerance(overlay_grid_px=grid)
            with self.subTest(grid=grid):
                result=prepare_opaque_scene((layer,),camera,tolerance=tolerance)
                self.assertEqual(result.depth_evidence,())
                self.assertIsNone(result.depth_clip)
                self.assertEqual(len(result.edges),4)
                self.assertEqual(result.generated_boundaries,())
                clipped=prepare_opaque_scene((layer,),camera,depth_clip=(-.5,.5),tolerance=tolerance)
                self.assertTrue(any(b.kind=='depth_slab_clip' for b in clipped.generated_boundaries))
                self.assertFalse(any(b.kind=='depth_occlusion_cut' for b in clipped.generated_boundaries))
                occluded=prepare_opaque_scene((patch_layer('Rear',lambda x,y:0),
                    patch_layer('Front',lambda x,y:1,1)),self.camera,tolerance=tolerance)
                self.assertTrue(any(b.kind=='depth_occlusion_cut' for b in occluded.generated_boundaries))
                self.assertFalse(any(b.kind=='depth_slab_clip' for b in occluded.generated_boundaries))

    def test_explicit_depth_slab_clips_faces_and_source_edges_without_reusing_camera_near(self):
        layer=patch_layer('plane',lambda x,y:x)
        full=prepare_opaque_scene((layer,),self.camera,edge_mode='none')
        clipped=prepare_opaque_scene((layer,),self.camera,depth_clip=(-1,1))
        self.assertAlmostEqual(sum(r.area_px2 for r in clipped.visible_regions),sum(r.area_px2 for r in full.visible_regions)/2)
        self.assertTrue(clipped.projected_faces[0].clipped)
        self.assertGreater(clipped.visible_regions[0].clipping_edge_length_px,0)

    def test_ambiguity_invalid_convexity_and_unsupported_projection_are_preflight_errors(self):
        same=patch_layer('A',lambda x,y:0)
        cases=[((same,patch_layer('B',lambda x,y:0)),self.camera,{}),
               ((same,patch_layer('B',lambda x,y:1e-10)),self.camera,{}),
               ((same,),Camera('perspective'),{}),((same,),self.camera,{'depth_clip':(1,0)})]
        for layers,camera,options in cases:
            with self.subTest(options=options),self.assertRaises(ValueError):prepare_opaque_scene(layers,camera,**options)
        concave=MeshLayer('concave',Mesh(((0,0,0),(2,0,0),(1,.5,0),(2,2,0),(0,2,0)),((0,1,2,3,4),)))
        with self.assertRaisesRegex(VisibilityError,'convex'):prepare_opaque_scene((concave,),self.camera)
        crossing=(patch_layer('X',lambda x,y:x),patch_layer('Y',lambda x,y:-x))
        merged=MeshLayer('self',Mesh(crossing[0].mesh.vertices+crossing[1].mesh.vertices,((0,1,2,3),(4,5,6,7))))
        with self.assertRaisesRegex(VisibilityAmbiguity,'same-layer'):prepare_opaque_scene((merged,),self.camera)
        bowtie=MeshLayer('bowtie',Mesh(((0,0,0),(1,0,0),(0,1,0),(-1,0,0),(0,-1,0)),((0,1,2),(0,3,4))))
        with self.assertRaisesRegex(VisibilityAmbiguity,'vertex fan'):prepare_opaque_scene((bowtie,),self.camera)

    def test_budgets_infinite_inputs_and_quantization_refuse_before_writing(self):
        layers=(patch_layer('A',lambda x,y:0),patch_layer('B',lambda x,y:1,1))
        for budget in (VisibilityBudget(max_faces=1),VisibilityBudget(max_pair_tests=1,max_edge_face_tests=1),
                       VisibilityBudget(max_shapes=1),VisibilityBudget(max_path_commands=2),VisibilityBudget(max_output_vertices=3),
                       VisibilityBudget(max_work_vertices=3),VisibilityBudget(max_collision_tests=1,max_faces=4)):
            # collision cap is tested with an explicitly triangulated patch.
            current=layers
            if budget.max_collision_tests==1:
                mesh=Mesh(((0,0,0),(1,0,0),(1,1,0),(0,1,0),(-1,1,0)),((0,1,2),(0,2,3),(0,3,4)))
                current=(MeshLayer('mesh',mesh),)
            with self.subTest(budget=budget),self.assertRaises(ValueError):prepare_opaque_scene(current,self.camera,budget=budget)
        with self.assertRaises(VisibilityBudgetError):prepare_opaque_scene(repeat(layers[0]),self.camera)
        tiny=Camera(azimuth=0,elevation=0,scale=.001)
        with self.assertRaisesRegex(ValueError,'viewport'):prepare_opaque_scene((layers[0],),tiny)

    def test_native_compound_paths_metadata_and_rollback_preserve_prior_content(self):
        result=prepare_opaque_scene((patch_layer('Rear',lambda x,y:0),patch_layer('Front',lambda x,y:1,1)),self.camera)
        for operation in ('path','group'):
            canvas=Canvas(600,500);prior=canvas.rect('Existing',20,20,30,30,'123456');xml=canvas.slide._element.xml
            original=getattr(canvas,operation);calls=0
            def fail(*args,**kwargs):
                nonlocal calls
                shape=original(*args,**kwargs);calls+=1
                if operation=='group' or calls==2:raise RuntimeError('injected visibility emission failure')
                return shape
            with patch.object(canvas,operation,side_effect=fail),self.assertRaises(RuntimeError):emit_opaque_scene(canvas,'test',result)
            self.assertEqual(canvas.slide._element.xml,xml);self.assertIs(canvas.slide.shapes[0]._element,prior._element)
        canvas=Canvas(600,500);prior=canvas.rect('Existing',20,20,30,30,'123456');before=prior._element.xml
        group=emit_opaque_scene(canvas,'Visible',result)
        self.assertEqual(prior._element.xml,before);self.assertEqual(len(group.shapes),result.shape_count-1)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'visible.pptx';canvas.save(path)
            restored=Presentation(path).slides[0].shapes
            self.assertEqual(restored[1].name,'Visible')
            native=audit(path,require_native=True)
            self.assertEqual(native['errors'],[]);self.assertEqual(native['warnings'],[]);self.assertEqual(native['media_files'],[])

    def test_three_structure_classes_two_variants_independent_ray_and_hidden_line_oracle(self):
        from dataclasses import replace
        from mesh_visibility_fixtures import cases
        from mesh_visibility_oracle import verify_visibility
        from spatial_geometry import prepare_mesh_scene
        mismatches=[]
        with tempfile.TemporaryDirectory() as directory:
            for name,layers,camera,note in cases():
                with self.subTest(name=name):
                    camera=replace(camera,origin=(600,315));result=prepare_opaque_scene(layers,camera)
                    original=prepare_mesh_scene(layers,camera,seam_width=0)
                    oracle=verify_visibility(layers,camera,result,original,grid=25,edge_samples=11)
                    self.assertEqual(oracle['surface_source_mismatches'],0)
                    self.assertEqual(oracle['native_surface_source_mismatches'],0)
                    self.assertEqual(oracle['hidden_interval_mismatches'],0)
                    self.assertLess(oracle['max_affine_vs_ray_depth_error'],1e-11)
                    self.assertLess(oracle['ray_boundary_distance_measured_px'],.002)
                    self.assertLess(oracle['ray_outline_distance_measured_px'],.002)
                    self.assertGreater(oracle['centroid_source_mismatches'],0)
                    mismatches.append(oracle['centroid_source_mismatches'])
                    canvas=Canvas(1200,675);emit_opaque_scene(canvas,name,result)
                    path=Path(directory)/(name+'.pptx');canvas.save(path)
                    report=audit(path,require_native=True)
                    self.assertEqual(report['errors'],[]);self.assertEqual(report['warnings'],[])
                    self.assertEqual(report['media_files'],[])
        self.assertEqual(len(mismatches),6)

    def test_processed_convex_mesh_is_accepted_and_source_mapping_remains_external(self):
        from mesh_processing import MeshData,merge_coplanar_faces
        data=MeshData(((-2,-2,0),(2,-2,0),(2,2,0),(-2,2,0)),((0,1,2),(0,2,3)))
        processed=merge_coplanar_faces(data)
        self.assertEqual(processed.face_map,(0,0))
        layer=MeshLayer('Merged panel',processed.data.to_mesh())
        result=prepare_opaque_scene((layer,patch_layer('Front',lambda x,y:1,1)),self.camera)
        region=next(r for r in result.visible_regions if r.source==('Merged panel',0))
        self.assertEqual(len(region.polygons[0][1]),1)
        self.assertEqual(result,prepare_opaque_scene((layer,patch_layer('Front',lambda x,y:1,1)),self.camera))

    def test_material_boundary_edge_and_backface_policies_are_explicit(self):
        left=MeshLayer('Blue',Mesh(((-2,-1,0),(0,-1,0),(0,1,0),(-2,1,0)),((0,1,2,3),)),'719CAC')
        right=MeshLayer('Ochre',Mesh(((0,-1,0),(2,-1,0),(2,1,0),(0,1,0)),((0,1,2,3),)),'BC7964')
        result=prepare_opaque_scene((left,right),self.camera)
        self.assertEqual(sum('material_boundary' in e.categories for e in result.edges),2)
        reversed_layer=MeshLayer('Back',Mesh(left.mesh.vertices,((3,2,1,0),)))
        with self.assertRaisesRegex(VisibilityError,'front faces'):prepare_opaque_scene((reversed_layer,),self.camera)
        self.assertEqual(len(prepare_opaque_scene((reversed_layer,),self.camera,cull_backfaces=False).visible_regions),1)

    def test_precision_refusal_reproduces_without_mutating_prior_content(self):
        from dataclasses import replace
        from mesh_visibility_fixtures import cases
        _,layers,camera,_=cases()[2]
        camera=replace(camera,origin=(880,320),scale=camera.scale*.94)
        canvas=Canvas();canvas.rect('Prior',10,10,20,20,'123456');xml=canvas.slide._element.xml
        with self.assertRaisesRegex(ValueError,'native precision'):
            draw_opaque_scene(canvas,'Rejected scale',layers,camera)
        self.assertEqual(canvas.slide._element.xml,xml)


if __name__=='__main__':unittest.main()
