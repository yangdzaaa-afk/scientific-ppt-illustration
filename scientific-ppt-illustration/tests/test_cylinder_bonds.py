# SPDX-License-Identifier: MIT
"""Bounded solid cylinders: independent rays, native output and transactions."""
from dataclasses import asdict,replace
from importlib.util import find_spec
from math import hypot,sqrt
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from cylinder_bonds import (CylinderSolid,CylinderBondOptions,CylinderBondBudget,prepare_finite_cylinder,
    ray_cylinder,prepare_cylinder_bonds,emit_cylinder_bonds,annotation_geometry)
from ball_stick_scene import AtomDisplay,BallStickCamera
from cylinder_bond_cases import cases,explicit,ray_solid,decode,final_xml_oracle,N

GEOMETRY=find_spec('shapely') is not None


class ProtocolTests(unittest.TestCase):
    def test_import_and_explicit_registration(self):
        from scene_cylinder_bonds import register_cylinder_bonds
        from scene_compiler import default_registry,PreparedGeometry
        registry=register_cylinder_bonds(default_registry(),PreparedGeometry)
        self.assertIsNotNone(registry)
        if not GEOMETRY:
            c=cases()[0]
            with self.assertRaisesRegex(ImportError,'Shapely'):prepare_cylinder_bonds(c['structure'],c['camera'],c['displays'])

    def test_numeric_controls_and_only_lowerable_budget(self):
        for field in ('radius','multiple_spacing','roughness','chord_tolerance_px'):
            for bad in (True,float('nan'),float('inf')):
                with self.subTest(field=field,bad=bad),self.assertRaises(ValueError):CylinderBondOptions(**{field:bad})
        for key in CylinderBondBudget.__dataclass_fields__:
            with self.assertRaises(ValueError):CylinderBondBudget(**{key:True})
            with self.assertRaises(ValueError):CylinderBondBudget(**{key:getattr(CylinderBondBudget(),key)+1})
        with self.assertRaises(ValueError):CylinderBondOptions(light=(0,0,0))
        with self.assertRaises(ValueError):CylinderBondOptions(color='gray')
        with self.assertRaises(ValueError):CylinderSolid((0,0,0),(0,0,0),.1)


@unittest.skipUnless(GEOMETRY,'optional Shapely geometry environment')
class CylinderTests(unittest.TestCase):
    def plan(self,**kwargs):
        c=cases()[0]
        return prepare_cylinder_bonds(c['structure'],c['camera'],c['displays'],options=c['options'],**kwargs)

    def test_true_cross_section_depth_against_world_quadratic(self):
        camera=BallStickCamera(0,0,(300,200),80)
        surface=prepare_finite_cylinder(CylinderSolid((-2,0,-.8),(2,0,.8),.15),camera)
        for x in range(150,451,10):
            for y in range(185,216,2):
                actual=ray_cylinder(surface,(x,y));expected=ray_solid(surface.solid.start,surface.solid.end,.15,camera,(x,y))
                self.assertEqual(actual is None,expected is None)
                if actual:self.assertAlmostEqual(actual[0],expected,places=8)
        centre=ray_cylinder(surface,(300,200))[0];near=ray_cylinder(surface,(300,211))[0]
        self.assertGreater(centre-near,5)  # actual circular depth, not a ribbon plus highlight
        self.assertTrue(surface.cap_commands)
        self.assertTrue(any(c[0]=='C' for c in surface.side_commands))

    def test_endpoint_join_entire_width_has_analytic_sphere_depth(self):
        c=cases()[0];p=self.plan()
        for strand in p.cylinders:
            surface=strand.surface
            self.assertFalse(surface.cap_commands)  # contained caps never fake visible ovals
            self.assertEqual(strand.endpoint_caps,'both inside declared endpoint spheres; omitted')
            for shell,holes in strand.contour:
                for point in shell:
                    hit=ray_cylinder(surface,point)
                    self.assertIsNotNone(hit)
        from pptx_primitives import Canvas
        canvas=Canvas();emit_cylinder_bonds(canvas,'Solid',p)
        result=final_xml_oracle(canvas.slide._element.xml.encode(),p,step=.8)
        self.assertEqual(result['errors'],[]);self.assertGreater(result['checked_samples'],3000)

    def test_multiple_parallel_cylinders_keep_explicit_source(self):
        c=cases()[4];p=prepare_cylinder_bonds(c['structure'],c['camera'],c['displays'],options=c['options'])
        triple=[s for s in p.cylinders if s.bond_identity==1]
        self.assertEqual([s.strand for s in triple],[0,1,2])
        self.assertEqual(triple[1].offset_world,(0.,0.,0.))
        self.assertEqual(p.structure.record(),c['structure'].record())
        exports=annotation_geometry(p)
        self.assertEqual(exports['source_sha256'],c['structure'].source_sha256)
        self.assertEqual(len(exports['bonds']),6)
        self.assertTrue(all('solid' in b and 'contour' in b for b in exports['bonds']))

    def test_nonbonded_sphere_occludes_full_transverse_area(self):
        from pptx_primitives import Canvas
        from shapely.geometry import Point
        source=explicit('offaxis spectator',[('C',(-2,0,0)),('C',(2,0,0)),('O',(0,.2,.5))],[(1,2,1)])
        displays=(AtomDisplay(1,.25),AtomDisplay(2,.25),AtomDisplay(3,.2,'D96E66'))
        p=prepare_cylinder_bonds(source,BallStickCamera(0,0,(300,200),100),displays,options=CylinderBondOptions(radius=.12))
        canvas=Canvas();emit_cylinder_bonds(canvas,'Spectator',p);ink=decode(canvas.slide._element.xml.encode())[0][0][1]
        self.assertTrue(ink.covers(Point(300,192)));self.assertFalse(ink.covers(Point(300,208)))
        self.assertEqual(final_xml_oracle(canvas.slide._element.xml.encode(),p,step=1.)['errors'],[])

    def test_disconnected_overlap_only_removes_the_front_component(self):
        from shapely.geometry import box
        from cylinder_bonds import _subtract_visible_part
        # A U-shaped back footprint meets the front strip in two disjoint
        # components: removing one cannot erase the other based on its depth.
        back = box(0, 0, 5, 5).difference(box(1, 1, 4, 6))
        front = box(-1, 2, 6, 4)
        overlap = back.intersection(front)
        left, right = sorted(overlap.geoms, key=lambda p: p.bounds)
        actual = _subtract_visible_part(back, front, overlap, left)
        self.assertTrue(actual.equals(back.difference(left)))
        self.assertTrue(actual.covers(right))
        # The fix avoids overlay line remnants; it does not accept arbitrary
        # mixed-dimensional geometry or discard non-area authored objects.
        from shapely.geometry import GeometryCollection, LineString
        from cylinder_bonds import _parts
        with self.assertRaisesRegex(ValueError, 'non-area'):
            _parts(GeometryCollection([box(0, 0, 1, 1), LineString([(2, 0), (3, 0)])]))
        # The native island-loss guard remains strict for a true area feature
        # that cannot be represented on the existing grid.
        from cylinder_bonds import _native
        islands = box(0, 0, 1, 1).union(box(2, 0, 2.0004, 1))
        with self.assertRaisesRegex(ValueError, 'loses an island'):
            _native(islands, CylinderBondBudget())

    def test_default_periodic_shell_through_entry_saved_ray_and_color_oracle(self):
        from zipfile import ZipFile
        import json
        from scientific_ppt import run_request
        from scene_compiler import default_registry, Parameters, PreparationContext
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root/'POSCAR'
            source.write_text('Synthetic shifted rocksalt\n1\n0 2.82 2.82\n2.82 0 2.82\n2.82 2.82 0\n'
                              'Na Cl\n1 1\nDirect\n.30 .30 .30\n.80 .80 .80\n')
            original = source.read_bytes()
            result = run_request('把 POSCAR 画成原生球棍图，Na–Cl 2.80–2.82 Å，包含跨晶胞近邻',
                                 sources=[source], destination=root/'native')
            self.assertEqual(result['status'], 'succeeded')
            info = result['artifacts']['result_1']['metadata']['report']['display_contacts']
            self.assertEqual((info['camera']['azimuth'], info['camera']['elevation']), (35., 25.))
            self.assertEqual((info['counts']['display_atoms'], info['counts']['display_rods']), (14, 12))
            self.assertEqual(original, source.read_bytes())
            scene = json.loads((root/'native/scene.record.json').read_text())
            geom = scene['source_scene']['objects'][0]['geometry']
            plan = default_registry().get('ball_stick').prepare(
                geom, PreparationContext(Parameters({}), (0, 0), 1)).payload
            with ZipFile(root/'native/scenes.pptx') as archive:
                self.assertFalse(any(n.startswith('ppt/media/') for n in archive.namelist()))
                check = final_xml_oracle(archive.read('ppt/slides/slide1.xml'), plan)
            self.assertEqual(check['errors'], [])
            self.assertEqual(check['native_cylinder_count'], 12)
            self.assertGreater(check['checked_samples'], 10000)

    def test_crossed_disjoint_cylinders_actual_local_depth(self):
        from pptx_primitives import Canvas
        from shapely.geometry import Point
        source=explicit('local solid crossing',[('C',(-2,0,-2)),('C',(2,0,3)),('O',(-1,-1,0)),('O',(-1,1,0))],[(1,2,1),(3,4,1)])
        displays=tuple(AtomDisplay(a.index,.16) for a in source.atoms)
        p=prepare_cylinder_bonds(source,BallStickCamera(0,0,(300,200),80),displays,options=CylinderBondOptions(radius=.055))
        canvas=Canvas();emit_cylinder_bonds(canvas,'Cross',p);by={m['bond_identity']:g for m,g,f in decode(canvas.slide._element.xml.encode())[0]}
        self.assertFalse(by[1].covers(Point(220,200)));self.assertTrue(by[2].covers(Point(220,200)))
        self.assertEqual(final_xml_oracle(canvas.slide._element.xml.encode(),p,step=1.)['errors'],[])

    def test_reject_intersections_near_axis_and_noncontained_end_discs(self):
        c=cases()[0]
        with self.assertRaisesRegex(ValueError,'display spheres'):
            prepare_cylinder_bonds(c['structure'],c['camera'],tuple(replace(d,radius=.8) for d in c['displays']))
        with self.assertRaisesRegex(ValueError,'endpoint cylinder disc'):
            prepare_cylinder_bonds(c['structure'],c['camera'],c['displays'],options=CylinderBondOptions(radius=.16))
        with self.assertRaisesRegex(ValueError,'near-axial'):
            prepare_finite_cylinder(CylinderSolid((0,0,0),(.01,0,2),.1),BallStickCamera(0,0))
        source=explicit('penetration',[('C',(-2,0,0)),('C',(2,0,0)),('O',(0,0,.08))],[(1,2,1)])
        with self.assertRaisesRegex(ValueError,'nonincident'):
            prepare_cylinder_bonds(source,BallStickCamera(0,0),tuple(AtomDisplay(a.index,.16) for a in source.atoms))
        source=explicit('physical crossing',[('C',(-2,0,0)),('C',(2,0,0)),('O',(0,-2,0)),('O',(0,2,0))],[(1,2,1),(3,4,1)])
        with self.assertRaisesRegex(ValueError,'exterior cylinders'):
            prepare_cylinder_bonds(source,BallStickCamera(0,0),tuple(AtomDisplay(a.index,.16) for a in source.atoms))

    def test_budgets_replay_before_first_canvas_call(self):
        from pptx_primitives import Canvas
        p=self.plan();canvas=Canvas();old=canvas.rect('Existing',1,2,30,40,'123456');xml=canvas.slide._element.xml
        mutations=[replace(p,cylinders=p.cylinders*20),replace(p,cost=(1,1,1,1,1)),replace(p,evidence='{}'),
            replace(p,cylinders=(replace(p.cylinders[0],commands=p.cylinders[0].commands*2),*p.cylinders[1:]))]
        for bad in mutations:
            with patch.object(canvas,'path') as call,self.assertRaisesRegex(ValueError,'replay'):emit_cylinder_bonds(canvas,'Bad',bad)
            call.assert_not_called();self.assertEqual(xml,canvas.slide._element.xml)
        for key in CylinderBondBudget.__dataclass_fields__:
            with self.subTest(key=key),self.assertRaises(ValueError):self.plan(budget=replace(CylinderBondBudget(),**{key:0}))
        self.assertIs(old._element,canvas.slide.shapes[0]._element)
        exact=replace(p.budget,max_shapes=p.cost[0],max_commands=p.cost[1],max_stops=p.cost[2],max_pairs=p.cost[3],max_work=p.cost[4])
        q=self.plan(budget=exact);emit_cylinder_bonds(Canvas(),'Exact',q)

    def test_whole_slide_node_identity_order_text_protection(self):
        from pptx_primitives import Canvas
        from lxml import etree
        p=self.plan()
        for raises in (False,True):
            for mutation in ('order','nested','root','replace'):
                with self.subTest(raises=raises,mutation=mutation):
                    canvas=Canvas();leaf=canvas.rect('Existing leaf',2,3,30,20,'123456');group=canvas.group('Existing group',[leaf]);text=canvas.text('Existing text','User text',1,50,100,30)
                    slide=canvas.slide._element;tree=canvas.slide.shapes._spTree;nodes=tuple(slide.iter());xml=slide.xml;original=canvas.path;done=[]
                    def injected(*args,**kwargs):
                        if done:return original(*args,**kwargs)
                        done.append(True)
                        if mutation=='order':tree.insert(0,text._element)
                        elif mutation=='nested':leaf.name='Changed';leaf._element.spPr.set('x','bad')
                        elif mutation=='root':etree._Element.text.__set__(slide,'changed')
                        else:
                            from copy import deepcopy
                            parent=leaf._element.getparent();index=parent.index(leaf._element);parent.remove(leaf._element);parent.insert(index,deepcopy(leaf._element))
                        if raises:raise RuntimeError('injected')
                        return original(*args,**kwargs)
                    with patch.object(canvas,'path',side_effect=injected),self.assertRaises((ValueError,RuntimeError)):emit_cylinder_bonds(canvas,'Protected',p)
                    self.assertEqual(slide.xml,xml);self.assertEqual(tuple(slide.iter()),nodes)
                    leaf.name='Still editable';self.assertEqual(group.shapes[0].name,'Still editable')

    def test_scene_adapter_parameter_scale_and_default_optin(self):
        from scene_compiler import SceneCompiler,PreparedGeometry,PreparationContext,Parameters,default_registry
        from scene_cylinder_bonds import register_cylinder_bonds
        c=cases()[0]
        scene={'schema_version':1,'page':{'width':1200,'height':675},'parameters':{'s':100},
            'objects':[{'id':'Solid','type':'cylinder_bonds','geometry':{'structure':c['structure'].record(),
                'camera':{'origin':[600,300],'azimuth':28,'elevation':18,'scale':'s'},
                'displays':[asdict(d) for d in c['displays']],'options':asdict(c['options'])}}]}
        registry=register_cylinder_bonds(default_registry(),PreparedGeometry)
        # Use the established SceneCompiler public prepare protocol.
        compiled=SceneCompiler(registry=registry).compile(scene)
        self.assertIsNotNone(compiled)
        prepared=registry.get('cylinder_bonds').prepare(scene['objects'][0]['geometry'],PreparationContext(Parameters({'s':100}),(10,20),2))
        self.assertEqual(prepared.payload.camera.origin,(1210,620));self.assertEqual(prepared.payload.camera.scale,200)
        self.assertEqual(prepared.payload.structure,c['structure']);self.assertEqual(prepared.shape_count,prepared.payload.cost[0])
        with self.assertRaises((ValueError,KeyError)):default_registry().get('cylinder_bonds')

    def test_explicit_spatial_camera_reflection_keeps_world_light_and_geometry(self):
        from spatial_geometry import Camera
        from pptx_primitives import Canvas
        c=cases()[2];spatial=Camera(azimuth=13,elevation=15,origin=(600,330),scale=82)
        camera=BallStickCamera.from_spatial_camera(spatial)
        p=prepare_cylinder_bonds(c['structure'],camera,c['displays'],options=c['options'])
        for atom in p.atoms:self.assertEqual(atom.world,c['structure'].atoms[atom.identity-1].position)
        canvas=Canvas();emit_cylinder_bonds(canvas,'Reflected',p)
        self.assertEqual(final_xml_oracle(canvas.slide._element.xml.encode(),p)['errors'],[])

    def test_pinched_endpoint_projection_rejects_before_native_emission(self):
        # World spheres are separated but their projected endpoint trim
        # boundaries meet. This restricted domain must reject, not fill a
        # backwards side loop or silently discard the neck.
        source=explicit('pinched side',[('C',(0,0,0)),('C',(.2,0,1.))],[(1,2,1)])
        with self.assertRaisesRegex(ValueError,'visibility boundaries'):
            prepare_cylinder_bonds(source,BallStickCamera(0,0,(300,200),100),(AtomDisplay(1,.2),AtomDisplay(2,.2)))

    def test_own_cylinder_stage_mutation_is_rolled_back_with_old_handles(self):
        from pptx_primitives import Canvas
        p=self.plan()
        for raises in (False,True):
            canvas=Canvas();leaf=canvas.rect('User leaf',1,2,30,40,'123456');group=canvas.group('User group',[leaf]);xml=canvas.slide._element.xml;nodes=tuple(canvas.slide._element.iter());original=canvas.path
            def injected(name,*args,**kwargs):
                if ' / cylinder ' in name:
                    leaf.name='Changed late';canvas.slide.shapes._spTree.insert(0,group._element)
                    if raises:raise RuntimeError('late injection')
                return original(name,*args,**kwargs)
            with patch.object(canvas,'path',side_effect=injected),self.assertRaises((ValueError,RuntimeError)):emit_cylinder_bonds(canvas,'Late',p)
            self.assertEqual(canvas.slide._element.xml,xml);self.assertEqual(tuple(canvas.slide._element.iter()),nodes)
            leaf.name='After rollback';self.assertEqual(group.shapes[0].name,'After rollback')

    def test_six_saved_native_ray_cost_color_and_roundtrip(self):
        from pptx_primitives import Canvas
        from pptx import Presentation
        from zipfile import ZipFile
        from audit_pptx import audit
        for c in cases():
            with self.subTest(case=c['name']),tempfile.TemporaryDirectory() as tmp:
                p=prepare_cylinder_bonds(c['structure'],c['camera'],c['displays'],options=c['options']);canvas=Canvas()
                group=emit_cylinder_bonds(canvas,'C '+c['name'],p);path=Path(tmp)/'solid.pptx';canvas.save(path)
                result=audit(path,require_native=True);self.assertFalse(result['errors']);self.assertFalse(result['warnings']);self.assertFalse(result['media_files'])
                with ZipFile(path) as archive:xml=archive.read('ppt/slides/slide1.xml')
                self.assertEqual(final_xml_oracle(xml,p,step=2.)['errors'],[])
                self.assertEqual(decode(xml)[1],p.cost[:3])
                reopened=Presentation(path);again=Path(tmp)/'again.pptx';reopened.save(again)
                with ZipFile(again) as archive:self.assertEqual(xml,archive.read('ppt/slides/slide1.xml'))

    def test_oracle_detects_saved_path_and_source_corruption(self):
        from pptx_primitives import Canvas
        from lxml import etree
        p=self.plan();canvas=Canvas();emit_cylinder_bonds(canvas,'C',p);root=etree.fromstring(canvas.slide._element.xml.encode())
        sides=[s for s in root.xpath('.//p:sp',namespaces=N) if s.xpath('./p:nvSpPr/p:cNvPr',namespaces=N)[0].get('name','').endswith('cylinder 0')]
        sides[0].find('p:spPr/a:xfrm/a:off',N).set('x','0')
        self.assertTrue(final_xml_oracle(etree.tostring(root),p)['errors'])
        root=etree.fromstring(canvas.slide._element.xml.encode())
        for node in root.iter():
            if node.text and 'cylinder_bond_side' in node.text:
                import json
                try:meta=json.loads(node.text)
                except ValueError:continue
                if meta.get('kind')!='cylinder_bond_side':continue
                meta['source_sha256']='0'*64;node.text=json.dumps(meta);break
        else:self.fail('source metadata not found')
        self.assertIn('scientific cylinder source mismatch',final_xml_oracle(etree.tostring(root),p)['errors'])


if __name__=='__main__':unittest.main()
