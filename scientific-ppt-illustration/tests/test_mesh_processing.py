# SPDX-License-Identifier: MIT
"""Independent topology/geometry invariants for opt-in mesh processing."""
from dataclasses import FrozenInstanceError
from itertools import repeat
from math import cos,pi,sin
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from mesh_processing import (MeshData,ProcessingLimits,MeshBudgetError,inspect_mesh,
                             clean_mesh,merge_coplanar_faces,simplify_mesh,measure_mesh_error,process_mesh,_triangle_collision)
from spatial_geometry import Camera


def grid(n=4,hole=False):
    vertices=tuple((float(i),float(j),0.) for j in range(n+1) for i in range(n+1))
    faces=[]
    for j in range(n):
        for i in range(n):
            if hole and n//3<=i<2*n//3 and n//3<=j<2*n//3:continue
            a=j*(n+1)+i;b=a+1;d=a+n+1;c=d+1
            faces.extend(((a,b,c),(a,c,d)))
    return MeshData(vertices,tuple(faces))


def octahedron():
    return MeshData(((1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(0,0,1),(0,0,-1)),
                    ((0,2,4),(4,2,1),(1,2,5),(5,2,0),(4,3,0),(1,3,4),(5,3,1),(0,3,5)))


def sphere(level=2):
    base=octahedron();vertices=list(base.vertices);faces=base.faces
    for _ in range(level):
        midpoint={};new=[]
        def middle(a,b):
            key=tuple(sorted((a,b)))
            if key not in midpoint:
                point=tuple((x+y)/2 for x,y in zip(vertices[a],vertices[b]));length=sum(x*x for x in point)**.5
                midpoint[key]=len(vertices);vertices.append(tuple(x/length for x in point))
            return midpoint[key]
        for a,b,c in faces:
            ab,bc,ca=middle(a,b),middle(b,c),middle(c,a)
            new.extend(((a,ab,ca),(ab,b,bc),(ca,bc,c),(ab,bc,ca)))
        faces=tuple(new)
    return MeshData(tuple(vertices),faces)


class MeshQualityTests(unittest.TestCase):
    def test_open_patch_hole_and_closed_surface_have_known_euler_and_boundary(self):
        patch=inspect_mesh(grid(3));ring=inspect_mesh(grid(6,True));sphere=inspect_mesh(octahedron())
        self.assertEqual((patch.classification,len(patch.boundary_loops),patch.euler_characteristic),('open_manifold',1,1))
        self.assertEqual((ring.classification,len(ring.boundary_loops),ring.euler_characteristic),('open_manifold',2,0))
        self.assertEqual((sphere.classification,len(sphere.boundary_loops),sphere.euler_characteristic),('closed_manifold',0,2))
        self.assertEqual(patch.surface_area,9)
        self.assertEqual(ring.surface_area,32)
        self.assertIn('self_intersection_not_checked',sphere.unknown)
        with self.assertRaises(FrozenInstanceError):patch.classification='wrong'

    def test_defects_are_reported_without_constructing_renderer_mesh(self):
        data=MeshData(((0,0,0),(1,0,0),(0,1,0),(0,0,0),(2,0,0),(9,9,9)),
                      ((0,1,2),(1,2,0),(0,1,4),(0,0,1)))
        report=inspect_mesh(data)
        self.assertEqual(report.duplicate_vertex_groups,((0,3),))
        self.assertEqual(report.duplicate_face_groups,((0,1),))
        self.assertEqual(report.zero_area_faces,(2,3))
        self.assertEqual(report.repeated_index_faces,(3,))
        self.assertIn((0,1),report.nonmanifold_edges)
        self.assertEqual(report.unused_vertices,(3,5))
        self.assertEqual(report.classification,'defective')
        self.assertIn((0,0),report.unresolved_boundary_edges)

    def test_disconnected_vertex_fans_and_winding_are_distinguished(self):
        bow=MeshData(((0,0,0),(1,0,0),(0,1,0),(-1,0,0),(0,-1,0)),((0,1,2),(0,3,4)))
        report=inspect_mesh(bow)
        self.assertEqual(report.nonmanifold_vertices,(0,))
        self.assertEqual(len(report.connected_components),2)
        flipped=MeshData(((0,0,0),(1,0,0),(1,1,0),(0,1,0)),((0,1,2),(0,3,2)))
        self.assertEqual(inspect_mesh(flipped).inconsistent_winding_edges,((0,2),))
        repaired=clean_mesh(flipped,repair_winding=True)
        self.assertEqual(repaired.after.orientation,'consistent')
        self.assertEqual(dict(repaired.details)['reversed_faces'],(1,))
        self.assertEqual(repaired.data.vertices,flipped.vertices)

    def test_exact_cleanup_provenance_and_degenerate_weld_rejection(self):
        data=MeshData(((0,0,0),(1,0,0),(0,1,0),(0,0,0),(8,8,8)),((0,1,2),(3,1,2)))
        self.assertEqual(inspect_mesh(data).coincident_face_groups,((0,1),))
        result=clean_mesh(data,weld_exact=True,remove_duplicate_faces=True,compact_unused=True)
        self.assertEqual(result.data.vertices,((0,0,0),(1,0,0),(0,1,0)))
        self.assertEqual(result.data.faces,((0,1,2),))
        self.assertEqual(result.vertex_map,(0,1,2,0,None));self.assertEqual(result.face_map,(0,0))
        self.assertEqual(dict(result.removed_vertices),{3:'exact_duplicate_vertex',4:'unused_vertex'})
        self.assertEqual(result.after.classification,'open_manifold')
        invalid=MeshData(((0,0,0),(1,0,0),(0,0,0)),((0,1,2),))
        with self.assertRaisesRegex(ValueError,'degenerate'):clean_mesh(invalid,weld_exact=True)
        opposite=MeshData(data.vertices,((0,1,2),(0,2,1)),('a','a'))
        self.assertEqual(len(clean_mesh(opposite,remove_duplicate_faces=True).data.faces),2)
        material=MeshData(data.vertices,((0,1,2),(0,1,2)),('a','b'))
        self.assertEqual(len(clean_mesh(material,remove_duplicate_faces=True).data.faces),2)
        separate=MeshData(((0,0,0),(1,0,0),(0,1,0),(0,0,0),(-1,0,0),(0,-1,0)),((0,1,2),(3,4,5)))
        with self.assertRaisesRegex(ValueError,'nonmanifold'):clean_mesh(separate,weld_exact=True)

    def test_input_limits_nonfinite_indices_and_infinite_sequences(self):
        for vertices,faces in ((repeat((0,0,0)),((0,1,2),)),
                               (((0,0,float('nan')),),((0,0,0),)),
                               (((0,0,0),),((0,1,2),)),
                               (((0,0,0),(1,0,0),(0,1,0)),((0,1,True),))):
            with self.assertRaises(ValueError):MeshData(vertices,faces)
        with self.assertRaises(MeshBudgetError):inspect_mesh(grid(3),limits=ProcessingLimits(max_faces=2))
        with self.assertRaises(MeshBudgetError):inspect_mesh(grid(3),limits=ProcessingLimits(max_work=10))
        with self.assertRaises(ValueError):ProcessingLimits(max_work=True)

    def test_coplanar_merging_preserves_area_boundaries_hole_and_materials(self):
        for data in (grid(4),grid(6,True)):
            result=merge_coplanar_faces(data)
            self.assertLess(len(result.data.faces),len(data.faces))
            self.assertAlmostEqual(result.after.surface_area,result.before.surface_area)
            def boundary_coordinates(mesh,report):
                return {tuple(sorted((mesh.vertices[a],mesh.vertices[b]))) for a,b in report.boundary_edges}
            self.assertEqual(boundary_coordinates(result.data,result.after),boundary_coordinates(data,result.before))
            self.assertEqual(result.after.euler_characteristic,result.before.euler_characteristic)
            result.data.to_mesh()
            self.assertTrue(all(value is not None for value in result.face_map))
        data=grid(1);tagged=MeshData(data.vertices,data.faces,('a','b'))
        self.assertEqual(merge_coplanar_faces(tagged).data.faces,tagged.faces)
        curved=merge_coplanar_faces(octahedron())
        self.assertEqual(curved.data.faces,octahedron().faces)
        self.assertIn('normal_difference',dict(dict(curved.details)['rejections']))

    def test_small_coplanar_merges_cannot_cross_a_concave_boundary(self):
        for scale in (1,1e-6):
            vertices=tuple((scale*x,scale*y,0) for x,y in ((0,0),(2,0),(2,1),(1,1),(1,2),(0,2)))
            data=MeshData(vertices,((0,1,3),(1,2,3),(0,3,5),(3,4,5)))
            result=merge_coplanar_faces(data)
            with self.subTest(scale=scale):
                self.assertGreater(len(result.data.faces),1)
                for face in result.data.faces:
                    points=[result.data.vertices[i] for i in face]
                    for i,p in enumerate(points):
                        q=points[(i+1)%len(points)]
                        self.assertTrue(all((q[0]-p[0])*(r[1]-p[1])-(q[1]-p[1])*(r[0]-p[0])>=-scale**2*1e-12
                                            for r in points))
                self.assertAlmostEqual(result.after.surface_area/scale**2,3)


class MeshSimplificationTests(unittest.TestCase):
    def test_pipeline_protected_indices_refer_to_source_before_cleanup(self):
        base=sphere(1)
        source=MeshData(((9,9,9),)+base.vertices,tuple(tuple(i+1 for i in face) for face in base.faces))
        for index in (7,len(source.vertices)-1):
            with self.subTest(index=index):
                result=process_mesh(source,clean={'compact_unused':True},simplify={
                    'target_faces':10,'max_error':2,'sharp_angle_degrees':180,
                    'max_normal_change_degrees':89,'protected_vertices':(index,)})
                self.assertEqual(source.vertices[index],result.data.vertices[result.vertex_map[index]])
                self.assertIn(index-1,dict(result.stages[1].details)['locked_explicit_vertices'])
        with self.assertRaisesRegex(ValueError,'protected vertex.*removed'):
            process_mesh(source,clean={'compact_unused':True},simplify={
                'target_faces':10,'max_error':2,'protected_vertices':(0,)})
        with self.assertRaisesRegex(ValueError,'protected_vertices.*used by faces'):
            simplify_mesh(source,target_faces=10,max_error=2,sharp_angle_degrees=180,
                          max_normal_change_degrees=89,protected_vertices=(0,))

    def test_error_measurement_rejects_concave_polygons_at_any_scale(self):
        for scale in (1,1e-6):
            points=((0,0),(3,0),(3,1),(1,1),(1,2),(3,2),(3,3),(0,3))
            data=MeshData(tuple((scale*x,scale*y,0) for x,y in points),(tuple(range(len(points))),))
            with self.subTest(scale=scale),self.assertRaisesRegex(ValueError,'convex planar'):
                measure_mesh_error(data,data)

    def test_sphere_reduction_preserves_topology_and_all_vertex_error_constraints(self):
        original=sphere(2)
        result=simplify_mesh(original,target_faces=64,max_error=.6,sharp_angle_degrees=60)
        self.assertTrue(dict(result.details)['target_reached'],dict(result.details))
        self.assertLessEqual(len(result.data.faces),64)
        self.assertEqual(result.after.classification,'closed_manifold')
        self.assertEqual(result.after.euler_characteristic,2)
        for old,new in enumerate(result.vertex_map):
            self.assertIsNotNone(new)
            displacement=sum((a-b)**2 for a,b in zip(original.vertices[old],result.data.vertices[new]))**.5
            self.assertLessEqual(displacement,.6)
        # Independently check normals against the original face identity.
        for old,new in enumerate(result.face_map):
            if new is None:continue
            def normal(data,face):
                a,b,c=(data.vertices[v] for v in face);u=[b[i]-a[i] for i in range(3)];v=[c[i]-a[i] for i in range(3)]
                return (u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0])
            self.assertGreater(sum(a*b for a,b in zip(normal(original,original.faces[old]),normal(result.data,result.data.faces[new]))),0)
        result.data.to_mesh()

    def test_hole_boundary_and_material_vertex_positions_are_exactly_retained(self):
        data=grid(6,True)
        materials=tuple('left' if sum(data.vertices[v][0] for v in f)/3<3 else 'right' for f in data.faces)
        data=MeshData(data.vertices,data.faces,materials)
        result=simplify_mesh(data,target_faces=24,max_error=2,max_normal_change_degrees=10)
        self.assertLess(len(result.data.faces),len(data.faces))
        self.assertEqual(len(result.after.boundary_loops),2)
        self.assertEqual(result.after.euler_characteristic,0)
        info=dict(result.details)
        for old in set(info['locked_boundary_vertices'])|set(info['locked_material_vertices']):
            self.assertEqual(data.vertices[old],result.data.vertices[result.vertex_map[old]])
        for old,new in enumerate(result.face_map):
            if new is not None:self.assertEqual(data.face_materials[old],result.data.face_materials[new])

    def test_unreachable_target_and_attempt_work_budgets_return_explicit_partial_results(self):
        protected=simplify_mesh(octahedron(),target_faces=2,max_error=2,sharp_angle_degrees=10)
        self.assertEqual(protected.data.faces,octahedron().faces)
        self.assertEqual(dict(protected.details)['stop_reason'],'no_safe_candidate')
        tight=simplify_mesh(sphere(),target_faces=10,max_error=0)
        self.assertFalse(dict(tight.details)['target_reached'])
        self.assertGreater(dict(dict(tight.details)['rejections'])['vertex_error'],0)
        limited=simplify_mesh(sphere(),target_faces=10,max_error=1,max_attempts=1)
        self.assertLessEqual(dict(limited.details)['attempts'],1)
        self.assertEqual(dict(limited.details)['stop_reason'],'attempt_budget')
        limited=simplify_mesh(sphere(),target_faces=10,max_error=1,limits=ProcessingLimits(max_work=10000))
        self.assertEqual(dict(limited.details)['stop_reason'],'work_budget')

    def test_explicit_landmarks_and_tetrahedron_topology_are_protected(self):
        data=sphere();result=simplify_mesh(data,target_faces=64,max_error=.6,
                                         sharp_angle_degrees=60,protected_vertices=(0,1,2,3,4,5,42))
        for old in (0,1,2,3,4,5,42):self.assertEqual(data.vertices[old],result.data.vertices[result.vertex_map[old]])
        with self.assertRaises(ValueError):simplify_mesh(data,target_faces=64,max_error=.6,protected_vertices=(True,))
        tetra=MeshData(((1,1,1),(-1,-1,1),(-1,1,-1),(1,-1,-1)),((0,2,1),(0,1,3),(0,3,2),(1,2,3)))
        refused=simplify_mesh(tetra,target_faces=2,max_error=3,sharp_angle_degrees=180,max_normal_change_degrees=89)
        self.assertEqual(refused.data.faces,tetra.faces)
        self.assertGreater(dict(dict(refused.details)['rejections'])['duplicate_face'],0)

    def test_numeric_collision_detects_coplanar_overlap_and_shared_contact_boundary(self):
        a=((0.,0.,0.),(2.,0.,0.),(0.,2.,0.))
        self.assertTrue(_triangle_collision(a,((.5,.5,-1.),(.5,.5,1.),(2.,2.,0.))))
        self.assertTrue(_triangle_collision(a,((.5,.5,0.),(2.,.5,0.),(.5,2.,0.))))
        self.assertFalse(_triangle_collision(a,((2.,0.,0.),(2.,2.,0.),(0.,2.,0.)),((2.,0.,0.),(0.,2.,0.))))
        self.assertFalse(_triangle_collision(a,((0.,0.,0.),(-1.,0.,0.),(0.,-1.,0.)),((0.,0.,0.),)))

    def test_collapse_rejects_new_contact_with_an_originally_disjoint_internal_component(self):
        original=sphere(1)
        obstacle=((.34011931677879176,.5758215771743076,.23851310677266402),
                  (.3194762820760094,.5693206780952562,.2328914140183676),
                  (.3336184176997403,.5551785424715252,.2328914140183676))
        # The obstacle is strictly inside every outward face halfspace of this
        # convex fixture, so it is initially disjoint from the outer surface.
        for face in original.faces:
            a,b,c=(original.vertices[i] for i in face);u=[b[k]-a[k] for k in range(3)];v=[c[k]-a[k] for k in range(3)]
            n=(u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0])
            self.assertTrue(all(sum(n[k]*(p[k]-a[k]) for k in range(3))<0 for p in obstacle))
        count=len(original.vertices)
        combined=MeshData(original.vertices+obstacle,original.faces+((count,count+1,count+2),))
        result=simplify_mesh(combined,target_faces=len(original.faces)-1,max_error=2,
                             sharp_angle_degrees=180,max_normal_change_degrees=89)
        self.assertGreater(dict(dict(result.details)['rejections'])['new_intersection_or_contact'],0)
        self.assertEqual(len(result.after.connected_components),2)
        self.assertEqual(result.after.euler_characteristic,result.before.euler_characteristic)

    def test_measured_errors_have_known_parallel_plane_distance_and_sampling_labels(self):
        data=grid(2);shifted=MeshData(tuple((x,y,z+.25) for x,y,z in data.vertices),data.faces)
        measured=measure_mesh_error(data,shifted,camera=Camera(azimuth=0,elevation=0,scale=10),max_samples=20)
        self.assertAlmostEqual(measured.max_distance_3d_measured,.25)
        self.assertEqual(measured.max_outline_px_measured,0)
        self.assertIn('not_a_global_Hausdorff_bound',measured.limitations)
        self.assertLessEqual(measured.distance_tests,1000000)
        with self.assertRaises(MeshBudgetError):measure_mesh_error(data,shifted,max_tests=1)


if __name__=='__main__':unittest.main()
