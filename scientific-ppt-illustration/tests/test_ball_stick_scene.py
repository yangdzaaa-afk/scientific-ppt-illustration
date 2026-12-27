# SPDX-License-Identifier: MIT
"""Scientific input, fixed-view finite-ink visibility and native transactions."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from structure_data import (StructureBond, StructureData,
                            parse_xyz, read_xyz, parse_mol_v2000,
                            transform_structure)


XYZ = '3\nExplicit package-authored water-like geometry\nO 0 0 0\nH 0.8 0.6 0\nH -0.8 0.6 0\n'
SIDECAR = {'schema': 'structure-bonds-v1', 'index_base': 1,
           'bonds': [{'a': 1, 'b': 2, 'order': 1}, {'a': 1, 'b': 3, 'order': 1}]}


def mol(*, charge=0, props=(), stereo=0):
    lines = ['Declared 3D fixture', '  authored          3D', '',
             '  2  1  0  0  0  0  0  0  0  0999 V2000',
             f'{0.:10.4f}{0.:10.4f}{0.:10.4f} C  {0:2d}{charge:3d}' + '  0' * 10,
             f'{1.2:10.4f}{0.:10.4f}{0.5:10.4f} O  {0:2d}{0:3d}' + '  0' * 10,
             f'{1:3d}{2:3d}{2:3d}{stereo:3d}' + '  0' * 3]
    return '\n'.join(lines + list(props) + ['M  END', ''])


class StructureDataTests(unittest.TestCase):
    def test_xyz_explicit_bonds_units_and_exact_bytes(self):
        raw = XYZ.replace('\n', '\r\n').encode()
        side = json.dumps(SIDECAR, indent=2).encode()
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / 's.xyz'; p.write_bytes(raw)
            b = Path(td) / 'b.json'; b.write_bytes(side)
            data = read_xyz(p, bonds_path=b, length_unit='nm')
        self.assertEqual(data.source_sha256, hashlib.sha256(raw).hexdigest())
        self.assertEqual(data.sidecar_sha256, hashlib.sha256(side).hexdigest())
        self.assertEqual(data.atoms[1].source_position, (.8, .6, 0.))
        self.assertEqual(data.atoms[1].position, (8., 6., 0.))
        self.assertEqual([(b.a, b.b, b.order) for b in data.bonds], [(1, 2, 1), (1, 3, 1)])
        self.assertEqual(data.length_unit, 'angstrom')
        self.assertEqual(data.source_unit, 'nm')
        self.assertTrue(data.validate() is None)

    def test_xyz_never_infers_bonds_or_units(self):
        for kwargs in ({'length_unit': 'angstrom'}, {'bonds': SIDECAR}):
            with self.assertRaises(ValueError): parse_xyz(XYZ, **kwargs)
        empty = dict(SIDECAR, bonds=[])
        self.assertEqual(parse_xyz(XYZ, bonds=empty, length_unit='angstrom').bonds, ())

    def test_xyz_rejects_extended_trajectory_and_bad_topology(self):
        bad = [XYZ + XYZ, XYZ.replace('O 0 0 0', 'O 0 0 0 0'), XYZ.replace('H 0.8', 'Xx 0.8'),
               XYZ.replace('H 0.8', 'H nan'), XYZ.replace('3\n', '4\n', 1)]
        for text in bad:
            with self.subTest(text=text[:40]), self.assertRaises(ValueError):
                parse_xyz(text, bonds=SIDECAR, length_unit='angstrom')
        for bonds in ([{'a': 1, 'b': 4, 'order': 1}], [{'a': 1, 'b': 1, 'order': 1}],
                      [{'a': 1, 'b': 2, 'order': 4}], [{'a': 1, 'b': 2, 'order': True}],
                      [{'a': 1, 'b': 2, 'order': 1}, {'a': 2, 'b': 1, 'order': 1}]):
            with self.subTest(bonds=bonds), self.assertRaises(ValueError):
                parse_xyz(XYZ, bonds=dict(SIDECAR, bonds=bonds), length_unit='angstrom')

    def test_budget_and_sidecar_identity(self):
        for kwargs in ({'max_atoms': 2}, {'max_bonds': 1}, {'max_bytes': 10}):
            with self.assertRaises(ValueError):
                parse_xyz(XYZ, bonds=SIDECAR, length_unit='angstrom', **kwargs)
        for side in (dict(SIDECAR, index_base=0), dict(SIDECAR, inference=True),
                     dict(SIDECAR, source_sha256='0'*64)):
            with self.assertRaises(ValueError): parse_xyz(XYZ, bonds=side, length_unit='angstrom')

    def test_mol_3d_charge_precedence_and_recorded_properties(self):
        data = parse_mol_v2000(mol(charge=3, props=('M  CHG  1   2  -2',)), length_unit='angstrom')
        self.assertEqual([a.charge for a in data.atoms], [0, -2])
        self.assertEqual(data.bonds[0].order, 2)
        self.assertEqual(data.atoms[1].position, (1.2, 0., .5))
        self.assertEqual(data.source_records[-2:], ('M  CHG  1   2  -2', 'M  END'))
        atom_only = parse_mol_v2000(mol(charge=3), length_unit='angstrom')
        self.assertEqual([a.charge for a in atom_only.atoms], [1, 0])

    def test_mol_rejects_scientifically_unsupported_fields(self):
        for text in (mol(stereo=1), mol(charge=4), mol(props=('M  ISO  1   1  13',)),
                     mol().replace('V2000', 'V3000'), mol().replace('  1  2  2', '  1  2  4'),
                     mol().replace('  authored          3D', '  authored          2D'),
                     mol() + '$$$$\n', mol().replace('M  END', 'M  RAD  1   1   2\nM  END')):
            with self.subTest(text=text[:40]), self.assertRaises(ValueError):
                parse_mol_v2000(text, length_unit='angstrom')

    def test_rigid_uniform_transform_preserves_scientific_source(self):
        source = parse_xyz(XYZ, bonds=SIDECAR, length_unit='angstrom')
        moved = transform_structure(source, rotation=((0., -1., 0.), (1., 0., 0.), (0., 0., 1.)),
                                    scale=2., translation=(3., 4., 5.), label='illustrative placement')
        self.assertEqual(moved.atoms[1].position, (1.8, 5.6, 5.))
        self.assertEqual(moved.atoms[1].source_position, source.atoms[1].source_position)
        self.assertEqual(moved.source_sha256, source.source_sha256)
        self.assertEqual(moved.bonds, source.bonds)
        self.assertEqual(len(moved.transforms), 1)
        self.assertEqual(source.transforms, ())
        with self.assertRaises(ValueError): transform_structure(source, rotation=((1, 1, 0), (0, 1, 0), (0, 0, 1)))
        with self.assertRaises(ValueError): transform_structure(source, scale=-1)
        with self.assertRaises(ValueError): transform_structure(source, rotation=((-1, 0, 0), (0, 1, 0), (0, 0, 1)))

    def test_frozen_replay_rejects_tampered_coordinate_or_source(self):
        data = parse_xyz(XYZ, bonds=SIDECAR, length_unit='angstrom')
        for broken in (replace(data, atoms=(replace(data.atoms[0], position=(1., 0., 0.)),) + data.atoms[1:]),
                       replace(data, source_sha256='0'*64), replace(data, bonds=(StructureBond(1, 1, 3, 3),))):
            with self.assertRaises(ValueError): broken.validate()

    def test_all_reaction_fields_and_duplicate_charges_refuse(self):
        base = mol()
        lines = base.splitlines()
        for start in (39, 42, 45, 48, 51, 54, 57, 60, 63, 66):
            atom_line = lines[4].ljust(69)
            changed = list(lines)
            changed[4] = atom_line[:start] + '  1' + atom_line[start + 3:]
            with self.subTest(start=start), self.assertRaises(ValueError):
                parse_mol_v2000('\n'.join(changed), length_unit='angstrom')
        with self.assertRaises(ValueError):
            parse_mol_v2000(mol(props=('M  CHG  1   2  -2', 'M  CHG  1   2  -2')), length_unit='angstrom')

    def test_unit_oracle_and_numerical_overflow_refusal(self):
        data = parse_xyz(XYZ, bonds=SIDECAR, length_unit='bohr')
        self.assertAlmostEqual(data.atoms[1].position[0], .8 * .529177210903, places=15)
        with self.assertRaises(ValueError):
            parse_xyz(XYZ.replace('0.8', '1e308'), bonds=SIDECAR, length_unit='nm')
        with self.assertRaises(ValueError):
            transform_structure(data, translation=(float('inf'), 0, 0))


try:
    import shapely
except ImportError:
    shapely=None


@unittest.skipUnless(shapely,'optional Shapely geometry runtime')
class BallStickTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples'))
        from ball_stick_cases import cases
        cls.case=cases()[0]

    def plan(self,case=None,**kwargs):
        from ball_stick_scene import prepare_ball_stick
        c=case or self.case
        return prepare_ball_stick(c['structure'],c['camera'],c['displays'],options=c['options'],**kwargs)

    def test_six_sources_views_saved_native_finiteink_oracle_and_cost(self):
        from ball_stick_cases import cases,final_xml_oracle
        from ball_stick_scene import emit_ball_stick
        from pptx_primitives import Canvas
        from zipfile import ZipFile
        from lxml import etree
        from audit_pptx import audit
        for case in cases():
            with self.subTest(case=case['name']),tempfile.TemporaryDirectory() as td:
                plan=self.plan(case);c=Canvas(1200,675);emit_ball_stick(c,'B '+case['name'],plan)
                path=Path(td)/'out.pptx';c.save(path)
                report=audit(path,require_native=True)
                self.assertEqual(report['errors'],[]);self.assertEqual(report['warnings'],[]);self.assertEqual(report['media_files'],[])
                with ZipFile(path) as z:
                    self.assertIsNone(z.testzip());xml=z.read('ppt/slides/slide1.xml')
                result=final_xml_oracle(xml,case['structure'],case['camera'],case['displays'],case['options'])
                self.assertEqual(result['errors'],[]);self.assertGreater(result['checked_samples'],100)
                self.assertGreater(result['transverse_samples'],100)
                root=etree.fromstring(xml);ns={'p':'http://schemas.openxmlformats.org/presentationml/2006/main'}
                self.assertEqual(len(root.findall('.//p:sp',ns))+len(root.findall('.//p:grpSp',ns)),plan.cost[0])
                self.assertEqual(result['actual_native']['commands'],plan.cost[1]);self.assertEqual(result['actual_native']['stops'],plan.cost[2])

    def test_full_width_nonbonded_sphere_differs_transversely(self):
        from ball_stick_cases import explicit,final_xml_oracle,decode_ribbons
        from ball_stick_scene import AtomDisplay,BallStickCamera,BallStickOptions,prepare_ball_stick,emit_ball_stick
        from pptx_primitives import Canvas
        from shapely.geometry import Point
        s=explicit('nonbonded wide ribbon occlusion',[('C',(-2,0,0)),('C',(2,0,0)),('O',(0,.12,.5))],[(1,2,1)])
        camera=BallStickCamera(0,0,(300,200),100);opts=BallStickOptions(bond_width=.36)
        displays=tuple(AtomDisplay(a.index,.20,'E9534B') for a in s.atoms)
        p=prepare_ball_stick(s,camera,displays,options=opts);c=Canvas(600,400);emit_ball_stick(c,'Wide',p)
        xml=c.slide._element.xml.encode();region=decode_ribbons(xml)[0][0][1]
        self.assertFalse(region.covers(Point(300,215)))
        self.assertTrue(region.covers(Point(300,183)))
        result=final_xml_oracle(xml,s,camera,displays,opts,step=1.)
        self.assertEqual(result['errors'],[]);self.assertGreater(result['hidden_samples'],100)

    def test_local_depth_switch_two_disjoint_ribbons_centroid_counterexample(self):
        from ball_stick_cases import explicit,decode_ribbons,final_xml_oracle
        from ball_stick_scene import AtomDisplay,BallStickCamera,BallStickOptions,prepare_ball_stick,emit_ball_stick
        from pptx_primitives import Canvas
        from shapely.geometry import Point
        # Bond 1 mean depth +0.5, but at x=-1 it is behind bond 2 at depth 0.
        s=explicit('local crossing',[('C',(-2,0,-2)),('C',(2,0,3)),('O',(-1,-1,0)),('O',(-1,1,0))],[(1,2,1),(3,4,1)])
        camera=BallStickCamera(0,0,(300,200),80);opts=BallStickOptions(bond_width=.08)
        displays=tuple(AtomDisplay(a.index,.14,'6D747C') for a in s.atoms)
        p=prepare_ball_stick(s,camera,displays,options=opts);c=Canvas(600,400);emit_ball_stick(c,'Cross',p)
        saved=decode_ribbons(c.slide._element.xml.encode())[0];by={m['bond_identity']:g for m,g in saved}
        self.assertFalse(by[1].covers(Point(220,200)));self.assertTrue(by[2].covers(Point(220,200)))
        self.assertEqual(final_xml_oracle(c.slide._element.xml.encode(),s,camera,displays,opts)['errors'],[])

    def test_sphere_overlap_order_has_world_nonintersection_evidence(self):
        from ball_stick_cases import explicit
        from ball_stick_scene import AtomDisplay,BallStickCamera,prepare_ball_stick
        from shapely.geometry import Point,Polygon
        s=explicit('overlap projection',[('C',(0,0,0)),('O',(.1,0,.8))],[])
        p=prepare_ball_stick(s,BallStickCamera(0,0,(200,200),100),tuple(AtomDisplay(a.index,.3) for a in s.atoms))
        self.assertEqual([a.identity for a in p.atoms],[1,2]);self.assertFalse(Polygon(p.atoms[0].visible_contour[0][0]).covers(Point(205,200)))
        with self.assertRaisesRegex(ValueError,'intersecting'):
            prepare_ball_stick(s,BallStickCamera(),tuple(AtomDisplay(a.index,.6) for a in s.atoms))

    def test_budget_frozen_replay_and_old_canvas_preserved(self):
        from ball_stick_scene import BallStickBudget,emit_ball_stick
        from pptx_primitives import Canvas
        p=self.plan();c=Canvas(1200,675);old=c.rect('Existing',1,2,30,40,'123456');node=old._element;xml=c.slide._element.xml
        bad=replace(p,ribbons=p.ribbons*30)
        with self.assertRaisesRegex(ValueError,'reprepare'):emit_ball_stick(c,'Bad',bad)
        self.assertIs(node,old._element);self.assertEqual(c.slide._element.xml,xml)
        for key in ('max_atoms','max_bonds','max_strands','max_pairs','max_curve_segments','max_shapes','max_commands','max_stops'):
            with self.subTest(key=key),self.assertRaises(ValueError):self.plan(budget=replace(BallStickBudget(),**{key:0}))
        for key in BallStickBudget.__dataclass_fields__:
            with self.assertRaises(ValueError):BallStickBudget(**{key:True})

    def test_whole_slide_root_tag_attributes_text_topology_rollback(self):
        from ball_stick_scene import emit_ball_stick
        from pptx_primitives import Canvas
        from unittest.mock import patch
        from lxml import etree
        p=self.plan()
        for raises in (False,True):
            for mutate in ('slide_attribute','tree_attribute','root_text','old_leaf','order'):
                with self.subTest(raises=raises,mutate=mutate):
                    c=Canvas(1200,675);s=c.rect('Existing',1,2,30,40,'123456');slide=c.slide._element
                    slide.set('showMasterSp','1');tree=c.slide.shapes._spTree;nodes=tuple(slide.iter());old_node=s._element;xml=slide.xml
                    original=c.path
                    def injected(*args,**kwargs):
                        if mutate=='slide_attribute':slide.set('showMasterSp','0')
                        elif mutate=='tree_attribute':tree.set('injected','yes')
                        elif mutate=='root_text':etree._Element.text.__set__(slide,'changed')
                        elif mutate=='old_leaf':s._element.set('injected','yes')
                        else:tree.insert(0,s._element)
                        if raises:raise RuntimeError('injected')
                        return original(*args,**kwargs)
                    with patch.object(c,'path',side_effect=injected),self.assertRaises((ValueError,RuntimeError)):
                        emit_ball_stick(c,'Mutation',p)
                    self.assertEqual(slide.xml,xml);self.assertEqual(tuple(slide.iter()),nodes);self.assertIs(s._element,old_node)

    def test_spatial_factory_world_projection_basis_and_native_sphere_reflection(self):
        from spatial_geometry import Camera
        from ball_stick_scene import BallStickCamera,prepare_ball_stick,emit_ball_stick
        from ball_stick_cases import final_xml_oracle
        from pptx_primitives import Canvas
        legacy=Camera(azimuth=23,elevation=-18,origin=(500,300),scale=100)
        camera=BallStickCamera.from_spatial_camera(legacy)
        for atom in self.case['structure'].atoms:
            self.assertEqual(camera.project(atom.position),tuple(v*100 if i==2 else v for i,v in enumerate(legacy.project(atom.position))))
        right,down,view=camera.basis
        self.assertEqual(view,legacy.view_direction)
        p=prepare_ball_stick(self.case['structure'],camera,self.case['displays'],options=self.case['options']);c=Canvas(1200,675);emit_ball_stick(c,'Shared camera',p)
        self.assertTrue(all(g.get('flipV')=='1' for g in c.slide._element.xpath('.//p:grpSp[p:nvGrpSpPr/p:cNvPr[contains(@name,"/ atom")]]/p:grpSpPr/a:xfrm')))
        self.assertEqual(final_xml_oracle(c.slide._element.xml.encode(),p.structure,camera,p.displays,p.options)['errors'],[])

    def test_structure_record_scene_parameters_uniform_scale_and_source_immutable(self):
        from ball_stick_scene import annotation_geometry
        from scene_compiler import PreparationContext,Parameters,PreparedGeometry,default_registry
        from scene_ball_stick import register_ball_stick_scene
        s=self.case['structure'];record=s.record();self.assertEqual(StructureData.from_record(record),s)
        record['atoms'][0]['position'][0]+=1
        with self.assertRaises(ValueError):StructureData.from_record(record)
        geometry={'structure':s.record(),'camera':{'origin':[100,200],'scale':'scale'},'displays':[vars(d) for d in self.case['displays']]}
        registry=register_ball_stick_scene(default_registry(),PreparedGeometry)
        adapter=registry.get('ball_stick')
        context=PreparationContext(Parameters({'scale':80}), (10,20),2)
        prepared=adapter.prepare(geometry,context);p=prepared.payload
        self.assertEqual(p.camera.origin,(210,420));self.assertEqual(p.camera.scale,160)
        self.assertEqual(p.structure,s);self.assertEqual(annotation_geometry(p)['atoms'][0]['world'],p.atoms[0].world)
        self.assertEqual(prepared.shape_count,p.cost[0])

    def test_numpy_coordinate_vectors_match_builtin_numeric_tuples(self):
        import numpy as np
        from ball_stick_scene import BallStickCamera, BallStickOptions

        origin = np.array([200,100],dtype=np.int64)
        position = np.array([1.2,-0.5,2.0],dtype=np.float32)
        light = np.array([-.65,-.55,1.],dtype=np.float64)
        camera = BallStickCamera(origin=origin)
        self.assertEqual(camera.project(position),
                         BallStickCamera(origin=(200,100)).project(tuple(map(float,position))))
        self.assertEqual(BallStickOptions(light=light).light,tuple(light.tolist()))
        with self.assertRaises(ValueError):
            camera.project(np.array([[1],[2],[3]]))

    def test_default_scene_registry_accepts_named_style_and_chemistry_gate(self):
        from scene_compiler import SceneCompiler
        scene={
            'schema_version':1,
            'page':{'width':600,'height':400},
            'objects':[{'id':'water','type':'ball_stick','geometry':{
                'structure':self.case['structure'].record(),
                'camera':{'origin':[300,200],'scale':100},
                'style':'vesta','chemistry':'organic'}}]
        }
        compiled=SceneCompiler().compile(scene)
        self.assertIn('water',compiled.objects)
        group=compiled.objects['water']
        self.assertIn('scene_type',group._element.xml)
        self.assertIn('ball_stick',group._element.xml)
        prepared=SceneCompiler().prepare(scene)
        plan=prepared[3][0].geometry.payload
        self.assertEqual(plan.chemistry,'organic')
        self.assertIsNotNone(plan.chemistry_report)

    def test_requested_face_triplet_preserves_source_lengths_and_angle(self):
        from copy import deepcopy
        from math import dist
        from scene_compiler import SceneCompiler
        xyz='3\nExplicit synthetic coordinates\nC 1.3 -0.4 2\nO -.25 .4 1.2\nC -1.2 .35 -.3\n'
        source=parse_xyz(xyz,bonds={'schema':'structure-bonds-v1','index_base':1,'bonds':[]},length_unit='angstrom')
        geom={'structure':source.record(),'camera':{'origin':[275,200],'scale':47,'face_triplet':[1,2,3]},
              'displays':[{'identity':i,'radius':.12,'color':'466074'} for i in (1,2,3)]}
        scene={'schema_version':1,'page':{'width':600,'height':400},'objects':[{'id':'motif','type':'ball_stick','geometry':geom}]}
        compiler=SceneCompiler()
        forward=compiler.prepare(scene)[3][0].geometry.payload
        world=[atom.position for atom in source.atoms]
        points=[forward.camera.project(p) for p in world]
        # All three sides (not just two arms) stay to scale; depths are equal.
        for a,b in ((0,1),(1,2),(0,2)):
            self.assertAlmostEqual(dist(points[a][:2],points[b][:2]),47*dist(world[a],world[b]),places=9)
            self.assertAlmostEqual(points[a][2],points[b][2],places=9)
        group=compiler.compile(scene).objects['motif']._element
        self.assertFalse(group.xpath('.//p:pic'))
        self.assertEqual(len(group.xpath('.//p:grpSp[p:nvGrpSpPr/p:cNvPr[contains(@name,"/ atom ")]]')),3)
        flipped=deepcopy(scene);flipped['objects'][0]['geometry']['camera']['face_triplet']=[3,2,1]
        back=compiler.prepare(flipped)[3][0].geometry.payload
        for a,b in zip(forward.camera.basis[2],back.camera.basis[2]):self.assertAlmostEqual(a,-b)
        self.assertEqual(forward.structure,source)
        for bad in ({'azimuth':35},{'elevation':0},{'azimuth_frame':'xy_from_x_toward_y'},{'automatic_view':True}):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError,'face_triplet'):
                conflict=deepcopy(scene);conflict['objects'][0]['geometry']['camera'].update(bad)
                compiler.prepare(conflict)

    def test_face_triplet_refuses_ambiguous_or_ill_conditioned_geometry(self):
        from bond_layout import triplet_plane_view
        empty={'schema':'structure-bonds-v1','index_base':1,'bonds':[]}
        def data(c):return parse_xyz('3\nSource\nC 1 0 0\nO 0 0 0\nC '+c+'\n',bonds=empty,length_unit='angstrom')
        for value in (None,'123',[1,1,2],[True,2,3],[1,2],[0,1,2],[1,2,4]):
            with self.subTest(indices=value),self.assertRaisesRegex(ValueError,'face_triplet'):
                triplet_plane_view(data('0 1 0'),value)
        for c in ('-1 0 0','0 0 0','-1 0 0.000000001'):
            with self.subTest(last_site=c),self.assertRaisesRegex(ValueError,'face_triplet'):
                triplet_plane_view(data(c),[1,2,3])

    def test_default_scene_ball_stick_uses_editable_circular_cylinder_backend(self):
        from scene_compiler import SceneCompiler
        from cylinder_bonds import CylinderBondPlan
        from structure_data import parse_xyz

        source=parse_xyz('2\nExplicit ethene fragment\nC 0 0 0\nC 1.34 0 0\n',
            bonds={'schema':'structure-bonds-v1','index_base':1,
                   'bonds':[{'a':1,'b':2,'order':2}]},length_unit='angstrom')
        scene={'schema_version':1,'page':{'width':600,'height':400},'objects':[
            {'id':'alkene','type':'ball_stick','geometry':{
                'structure':source.record(),
                'camera':{'origin':[300,200],'scale':100,'automatic_view':True},
                'displays':[{'identity':1,'radius':.24,'color':'94A3B2'},
                            {'identity':2,'radius':.24,'color':'94A3B2'}],
                'options':{'bond_width':.08}}}]}
        compiled=SceneCompiler().compile(scene)
        root=compiled.objects['alkene']
        self.assertFalse(root._element.xpath('.//p:pic'))
        self.assertEqual(len(root._element.xpath('.//p:sp[p:nvSpPr/p:cNvPr[contains(@name,"/ bond ")]]')),2)
        self.assertEqual(len(root._element.xpath('.//p:grpSp[p:nvGrpSpPr/p:cNvPr[contains(@name,"/ atom ")]]')),2)
        prepared=SceneCompiler().prepare(scene)
        self.assertIsInstance(prepared[3][0].geometry.payload,CylinderBondPlan)

    def test_scene_named_style_keeps_explicit_display_override_and_rejects_polyhedra(self):
        from scene_compiler import SceneCompiler
        base={'schema_version':1,'page':{'width':600,'height':400},'objects':[{'id':'water','type':'ball_stick','geometry':{
            'structure':self.case['structure'].record(),'camera':{'origin':[300,200]},'style':'cpk',
            'displays':[{'identity':1,'radius':.22,'color':'112233','material':'metal'},
                        {'identity':2,'radius':.12,'color':'445566','material':'metal'},
                        {'identity':3,'radius':.12,'color':'445566','material':'metal'}]}}]}
        compiled=SceneCompiler().compile(base)
        self.assertIn('112233',compiled.objects['water']._element.xml)
        broken={**base,'objects':[{'id':'water','type':'ball_stick','geometry':{**base['objects'][0]['geometry'],'style':'coordination_polyhedra','displays':None}}]}
        with self.assertRaisesRegex(ValueError,'explicit polyhedron scene'):
            SceneCompiler().prepare(broken)

    def test_oracle_detects_native_path_move_and_broken_scientific_identity(self):
        from ball_stick_scene import emit_ball_stick
        from ball_stick_cases import final_xml_oracle,N
        from pptx_primitives import Canvas
        from lxml import etree
        p=self.plan();c=Canvas(1200,675);emit_ball_stick(c,'B',p)
        for kind in ('path_move','source'):
            root=etree.fromstring(c.slide._element.xml.encode())
            shape=root.xpath('.//p:sp[p:nvSpPr/p:cNvPr[contains(@name,"/ bond")]]',namespaces=N)[0]
            if kind=='path_move':
                off=shape.find('p:spPr/a:xfrm/a:off',N);off.set('x',str(int(off.get('x'))+30*10160))
            else:
                meta=shape.xpath('.//*[local-name()="metadata"]')[0];body=json.loads(meta.text);body['source_sha256']='0'*64;meta.text=json.dumps(body)
            result=final_xml_oracle(etree.tostring(root),p.structure,p.camera,p.displays,p.options)
            self.assertTrue(result['errors'])


if __name__ == '__main__': unittest.main()
