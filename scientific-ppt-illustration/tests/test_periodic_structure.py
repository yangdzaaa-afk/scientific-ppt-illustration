# SPDX-License-Identifier: MIT
"""Input science, refusal boundaries, native saved coordinates and transactions."""
from dataclasses import replace,asdict
from fractions import Fraction
from hashlib import sha256
import importlib.util
from itertools import product
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from periodic_structure import (PeriodicStructure,PeriodicBudget,parse_poscar,parse_cif,
    read_periodic,crystal_input,finite_structure)
from periodic_structure_cases import SKEW_POSCAR,PARTIAL_CIF,source_oracle

HAS_CIF=importlib.util.find_spec('pymatgen') is not None
HAS_NATIVE=importlib.util.find_spec('pptx') is not None


def poscar(scale='1',mode='Direct',positions=('0 0 0','.5 .5 .5'),selective=False):
    return '\n'.join(['fixture',scale,'1 0 0','0 2 0','0 0 3','Na Cl','1 1']+
        (['Selective dynamics'] if selective else [])+[mode]+list(positions))+ '\n'


class InputTests(unittest.TestCase):
    def test_positive_target_volume_cartesian_and_axis_scale_oracle(self):
        import numpy as np
        for scale,mode in (('2','Direct'),('-48','Cartesian'),('2 3 4','Cartesian')):
            with self.subTest(scale=scale):
                p=parse_poscar(poscar(scale,mode));A=np.array(p.lattice)
                factors=np.array((2,2,2) if scale in ('2','-48') else (2,3,4))
                self.assertTrue(np.allclose(A,np.diag((1,2,3))*factors));self.assertAlmostEqual(p.volume,abs(np.linalg.det(A)))
                xyz=np.array((.5,.5,.5));expected=xyz@A if mode=='Direct' else xyz*factors
                self.assertTrue(np.allclose(p.sites[1].cartesian,expected));self.assertTrue(np.allclose(p.sites[1].fractional,np.linalg.solve(A.T,expected)))
                self.assertEqual(source_oracle(p)['errors'],[])

    def test_selective_flags_raw_source_byte_sha_and_no_wrapping(self):
        raw=poscar('1','Cartesian',('0 0 0 T F T','1.2 -.5 2 F F F'),True).replace('\n','\r\n').encode()
        p=parse_poscar(raw)
        self.assertEqual(p.source_sha256,sha256(raw).hexdigest());self.assertEqual(p.sites[0].selective,(True,False,True))
        self.assertEqual(p.sites[1].fractional,(1.2,-.25,2/3))
        info=crystal_input(p,{'Na':'AABBCC','Cl':'CCDDEE'})
        self.assertEqual(info.source_image_shifts,(('Na1',(0,0,0)),('Cl2',(1,-1,0))))
        self.assertTrue(all(0<=v<1 for b in info.basis for v in b.fractional));self.assertEqual(info.periodic,p)
        self.assertIn('direct lattice axes',p.source_details)

    def test_legacy_species_never_guessed_and_tail_refusal(self):
        legacy=poscar().replace('Na Cl\n','')
        with self.assertRaisesRegex(ValueError,'explicit species'):parse_poscar(legacy)
        self.assertEqual([s.element for s in parse_poscar(legacy,species=('Na','Cl')).sites],['Na','Cl'])
        bad=[poscar('0'),poscar('1 -2 1'),poscar('1 2'),poscar().replace('Na Cl','Na_s Cl'),
            poscar().replace('1 1\nDirect','1 2\nDirect'),poscar(mode='garbage'),poscar()+'\nCartesian\n0 0 0\n0 0 0\n',
            poscar()+'\nLattice velocities and vectors\n1\n',poscar()+poscar(),poscar().replace('.5 .5 .5','NaN 0 0')]
        for value in bad:
            with self.subTest(value=value[:60]),self.assertRaises(ValueError):parse_poscar(value)

    def test_budgets_roundtrip_and_changed_source_plan_reject(self):
        p=parse_poscar(SKEW_POSCAR)
        self.assertEqual(PeriodicStructure.from_record(p.record()),p)
        for budget in (PeriodicBudget(max_bytes=10),PeriodicBudget(max_sites=2)):
            with self.assertRaises(ValueError):parse_poscar(SKEW_POSCAR,budget=budget)
        for k in PeriodicBudget.__dataclass_fields__:
            with self.assertRaises(ValueError):PeriodicBudget(**{k:True})
        for changed in (replace(p,source_sha256='0'*64),replace(p,sites=(replace(p.sites[0],occupancy=.4),)+p.sites[1:]),
            replace(p,sites=(replace(p.sites[0],cartesian=(1.,0.,0.)),)+p.sites[1:])):
            with self.assertRaises(ValueError):changed.validate()
        record=p.record();record['unknown']=1
        with self.assertRaises(ValueError):PeriodicStructure.from_record(record)

    def test_finite_selection_wrapper_keeps_periodicity_and_explicit_topology(self):
        p=parse_poscar(SKEW_POSCAR)
        selection=finite_structure(p,((0,0,0),(1,0,0)),bonds=[{'a':1,'b':4,'order':1}],bond_source='Caller-selected translated Si pair; illustrative connection')
        self.assertIs(selection.periodic,p);self.assertEqual(len(selection.structure.atoms),6);self.assertEqual(selection.source_mapping[3],(4,'Si1',(1,0,0)))
        for a,b in zip(selection.structure.atoms[:3],selection.structure.atoms[3:]):
            self.assertEqual(tuple(round(y-x,10) for x,y in zip(a.position,b.position)),tuple(round(v,10) for v in p.lattice[0]))
        with self.assertRaises(ValueError):finite_structure(p,((0,0,0),(0,0,0)),bonds=[],bond_source='explicit empty')
        with self.assertRaises(ValueError):finite_structure(p,((0,0,0),),bonds=[],bond_source='')

    @unittest.skipUnless(HAS_CIF,'optional installed pymatgen parser')
    def test_cif_partial_occupancy_su_origin_type_and_scientific_record(self):
        p=parse_cif(PARTIAL_CIF);self.assertEqual(p.origin,(0.,0.,0.));self.assertEqual(p.sites[0].fractional_su,(.002,.03,.01))
        self.assertEqual(p.sites[0].occupancy_su,.05);self.assertEqual(p.cell_su,(.02,.03,.04,None,.2,None));self.assertEqual(p.sites[-1].fractional,(1.,-.125,.25))
        self.assertEqual(p.sites[-1].occupancy,.5);self.assertEqual(PeriodicStructure.from_record(p.record()),p)
        selection=finite_structure(p,((0,0,0),),bonds=[],bond_source='explicit no bond table')
        self.assertEqual(selection.periodic.sites[0].occupancy,.75);self.assertEqual(selection.periodic.pbc,(True,True,True))
        self.assertEqual(source_oracle(p)['errors'],[])
        exponent=PARTIAL_CIF.replace('0.125(2)','1.25(2)e-1')+"\n_publ_section_title\n;A valid\nmultiline metadata field\n;\n"
        q=parse_cif(exponent);self.assertAlmostEqual(q.sites[0].fractional_su[0],.002)
        self.assertIn('multiline metadata',q.source_details)

    @unittest.skipUnless(HAS_CIF,'optional installed pymatgen parser')
    def test_cif_nonp1_ambiguity_missing_semantics_and_lexical_refusal(self):
        raw=(ROOT/'examples/data/r12-cod1000041-original.cif').read_bytes()
        with self.assertRaisesRegex(ValueError,'non-P1'):parse_cif(raw)
        bad=[PARTIAL_CIF.replace("'P 1'","'P -1'"),PARTIAL_CIF.replace("'x,y,z'","'x+1/2,y,z'"),
            PARTIAL_CIF+'\n_cell_length_a 4\n',PARTIAL_CIF+'\ndata_second\n_cell_length_a 2\n',
            PARTIAL_CIF.replace('_atom_site_occupancy','_atom_site_B_iso_or_equiv'),PARTIAL_CIF.replace('0.75(5)','?'),
            PARTIAL_CIF.replace('0.75(5)','1.5'),PARTIAL_CIF.replace('Na1 Na','Na1 Na+'),PARTIAL_CIF+'\nloop_\n_tag_a\n_tag_b\n1\n',
            PARTIAL_CIF.replace('4.00(2)','1e9999'),PARTIAL_CIF+'\n_cell_volume 9999.000\n',
            PARTIAL_CIF+'\n_geom_bond_distance 2\n',PARTIAL_CIF+'\nsave_frame\n_tag 1\nsave_\n',
            PARTIAL_CIF+'\nloop_\n_atom_type_symbol\nNa\nCl\nO\nloop_\n_atom_type_oxidation_number\n-1\n1\n0\n']
        for value in bad:
            with self.subTest(value=value[-70:]),self.assertRaises(ValueError):parse_cif(value)
        for budget in (PeriodicBudget(max_tokens=5),PeriodicBudget(max_loops=1),PeriodicBudget(max_fields=3)):
            with self.assertRaises(ValueError):parse_cif(PARTIAL_CIF,budget=budget)

    @unittest.skipUnless(HAS_CIF,'optional installed pymatgen parser')
    def test_cod_fullcell_exact_symmetry_expansion_independent_oracle(self):
        # Dedicated exact rational evaluator for this archived source's signed
        # coordinate permutations and 1/2 translations; never production parser.
        raw=(ROOT/'examples/data/r12-cod1000041-original.cif').read_text();lines=raw.splitlines()
        start=lines.index('_symmetry_equiv_pos_as_xyz')+1;operations=lines[start:start+192]
        self.assertEqual(len(operations),192)
        def evaluate(expr,point):
            terms=re.findall(r'[+-]?[^+-]+',expr);out=Fraction(0)
            for t in terms:
                sign=-1 if t.startswith('-') else 1;t=t.lstrip('+-')
                out+=sign*(point['xyz'.index(t)] if t in ('x','y','z') else Fraction(t))
            return out%1
        sets={}
        for element,point in (('Na',(Fraction(0),)*3),('Cl',(Fraction(1,2),)*3)):
            sets[element]={tuple(evaluate(e,point) for e in op.split(',')) for op in operations}
        p=read_periodic(ROOT/'examples/data/r12-cod1000041-explicit-p1.cif',format='cif')
        for element in sets:self.assertEqual({s.fractional for s in p.sites if s.element==element},sets[element])
        self.assertEqual(len(p.sites),8);self.assertAlmostEqual(p.volume,5.62**3)
        self.assertEqual({s.oxidation_number for s in p.sites},{-1.,1.})
        source=json.loads((ROOT/'examples/data/r12-cod1000041-source.json').read_text())
        for entry in source['files'].values():
            self.assertEqual(sha256((ROOT/'examples/data'/entry['path']).read_bytes()).hexdigest(),entry['sha256'])


@unittest.skipUnless(HAS_NATIVE,'native pptx drawing environment')
class NativeTests(unittest.TestCase):
    def case(self):
        from crystal_geometry import Supercell,CrystalStyle,MillerPlane
        from spatial_geometry import Camera
        return {'structure':parse_poscar(SKEW_POSCAR),'colors':{'Si':'6C91BA','O':'D85D51'},
            'supercell':Supercell((2,1,1)),'camera':Camera(origin=(420,330),scale=48),
            'planes':(MillerPlane((1,1,1),1,'111 level'),),'style':CrystalStyle(label_size_pt=7)}

    def test_native_save_independent_points_miller_source_and_cost_negative(self):
        from scene_periodic_structure import prepare_periodic_scene,emit_periodic_scene
        from periodic_structure_cases import saved_xml_oracle,N
        from pptx_primitives import Canvas
        from audit_pptx import audit
        from zipfile import ZipFile
        from lxml import etree
        c=self.case();plan=prepare_periodic_scene(**c);canvas=Canvas(1200,675);emit_periodic_scene(canvas,'Periodic',plan)
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'out.pptx';canvas.save(path);result=audit(path,require_native=True)
            self.assertEqual(result['errors'],[]);self.assertEqual(result['warnings'],[]);self.assertEqual(result['media_files'],[])
            with ZipFile(path) as z:xml=z.read('ppt/slides/slide1.xml');self.assertIsNone(z.testzip())
        report=saved_xml_oracle(xml,c);self.assertEqual(report['errors'],[]);self.assertEqual(report['point_glyphs'],6)
        root=etree.fromstring(xml);self.assertEqual(len(root.findall('.//p:sp',N))+len(root.findall('.//p:grpSp',N)),plan.shape_count)
        self.assertEqual(report['actual_path_commands'],plan.path_commands)
        for kind in ('move','occupancy'):
            root=etree.fromstring(xml);shape=root.xpath('.//p:sp[p:nvSpPr/p:cNvPr[contains(@name,"atom_point")]]',namespaces=N)[0]
            if kind=='move':
                off=shape.find('p:spPr/a:xfrm/a:off',N);off.set('x',str(int(off.get('x'))+10160*10))
            else:
                meta=shape.xpath('.//*[local-name()="metadata"]')[0];d=json.loads(meta.text);d['source_site']['occupancy']=.1;meta.text=json.dumps(d)
            self.assertTrue(saved_xml_oracle(etree.tostring(root),c)['errors'])

    def test_replay_budget_duplicate_and_whole_slide_identity_protection(self):
        from scene_periodic_structure import prepare_periodic_scene,emit_periodic_scene
        from crystal_geometry import CrystalBudget
        from pptx_primitives import Canvas
        c=self.case();p=prepare_periodic_scene(**c)
        for key in ('max_shapes','max_commands','max_atoms','max_cells','max_edges'):
            with self.assertRaises(ValueError):prepare_periodic_scene(**c,budget=replace(CrystalBudget(),**{key:1}))
        for raises in (False,True):
            canvas=Canvas(1200,675);old=canvas.rect('Old',1,2,30,40,'123456');root=canvas.slide._element;root.set('showMasterSp','1')
            xml=root.xml;nodes=tuple(root.iter());original=canvas.path
            def poisoned(*args,**kw):
                root.set('showMasterSp','0');old._element.set('injected','1')
                if raises:raise RuntimeError('injected')
                return original(*args,**kw)
            with patch.object(canvas,'path',side_effect=poisoned),self.assertRaises((ValueError,RuntimeError)):emit_periodic_scene(canvas,'Bad',p)
            self.assertEqual(root.xml,xml);self.assertEqual(tuple(root.iter()),nodes)
        broken=replace(p,crystal=replace(p.crystal,primitives=p.crystal.primitives*10))
        with self.assertRaisesRegex(ValueError,'replay'):emit_periodic_scene(canvas,'Changed',broken)
        self.assertEqual(root.xml,xml)
        emit_periodic_scene(canvas,'Valid',p)
        with self.assertRaisesRegex(ValueError,'exists'):emit_periodic_scene(canvas,'Valid',p)

    def test_explicit_scene_parameters_anchor_secondary_prepare_and_source_literal(self):
        from scene_compiler import SceneCompiler,PreparedGeometry,default_registry
        from scene_periodic_structure import register_periodic_structure_scene
        p=parse_poscar(SKEW_POSCAR)
        geometry={'structure':p.record(),'colors':{'Si':'6C91BA','O':'D85D51'},'camera':{'origin':[0,0],'scale':'scale'}}
        source={'schema_version':1,'page':{'width':1200,'height':675},'parameters':{'scale':50},'objects':[
            {'id':'anchor','type':'rect','geometry':{'x':500,'y':40,'width':50,'height':40}},
            {'id':'periodic','type':'periodic_structure','geometry':geometry,'transform':{'scale':1.2},
             'layout':{'target':'anchor','self_anchor':'top','target_anchor':'bottom','offset':[0,40]}}]}
        registry=register_periodic_structure_scene(default_registry(),PreparedGeometry)
        result=SceneCompiler(registry=registry).compile(source);self.assertEqual(len(result.canvas.slide.shapes),2)
        self.assertEqual(p.sites[0].cartesian,(0.,0.,0.))
        bad=p.record();bad['sites'][0]['fractional'][0]='scale'
        with self.assertRaises(ValueError):PeriodicStructure.from_record(bad)


if __name__=='__main__':unittest.main()
