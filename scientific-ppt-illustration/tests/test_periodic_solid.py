# SPDX-License-Identifier: MIT
"""Real non-P1 science, explicit image topology and saved native regressions."""
from dataclasses import asdict,replace
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from periodic_structure import parse_cif
from periodic_symmetry import expand_cif,ExpandedPeriodic,SymmetryBudget
from periodic_solid import (PeriodicBond,select_periodic,prepare_periodic_solid,emit_periodic_solid)
from periodic_solid_cases import (cases,prepare_case,independent_operator_oracle,pymatgen_reference,saved_science_oracle)
from cylinder_bonds import CylinderBondBudget
from cylinder_bond_cases import final_xml_oracle
from pptx_primitives import Canvas
from spatial_geometry import Camera
from audit_pptx import audit

SIMPLE='''data_explicit
_space_group_IT_number 2
_symmetry_space_group_name_H-M 'P -1'
_cell_length_a 5
_cell_length_b 5
_cell_length_c 5
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
loop_
_space_group_symop_operation_xyz
x,y,z
-x,-y,-z
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
_atom_site_occupancy
C1 C .1 .2 .3 1
'''


class SymmetryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.rows=cases()

    def test_two_real_nonp1_sources_independent_reference_and_exact_ops(self):
        for row,count,nops in ((self.rows[0],8,192),(self.rows[2],9,6)):
            x=row['expanded'];p=x.periodic
            self.assertEqual(len(p.sites),count);self.assertEqual(len(x.operations),nops)
            self.assertEqual(p.source_format,'cif1-expanded')
            self.assertEqual(p.source_sha256,sha256(row['source'].read_bytes()).hexdigest())
            self.assertEqual(p.source_text,row['source'].read_text())
            self.assertEqual(independent_operator_oracle(x)['errors'],[])
            reference=pymatgen_reference(x);self.assertEqual(reference['errors'],[]);self.assertEqual(reference['parser_warnings'],[])
            self.assertNotEqual(p.symmetry,'P 1 explicit full-cell identity')
            with self.assertRaisesRegex(ValueError,'non-P1'):parse_cif(row['source'].read_bytes())
        self.assertAlmostEqual(self.rows[2]['expanded'].periodic.lattice[1][0],-2.455)

    def test_special_position_all_aliases_and_original_uncertainties_retained(self):
        x=self.rows[0]['expanded'];aliases=dict(x.site_aliases)
        self.assertTrue(all(len(v)==48 for v in aliases.values()))
        self.assertEqual(sum(len(v) for v in aliases.values()),384)
        self.assertTrue(any(any(a.image_shift) for v in aliases.values() for a in v))
        q=self.rows[2]['expanded'];source=json.loads(q.source_sites_json)
        self.assertEqual(source[0]['_atom_site_fract_x'],'0.469(3)')
        self.assertEqual(source[1]['_atom_site_occupancy'],'1.')
        self.assertEqual(q.periodic.sites[0].fractional_su,(None,None,None))
        self.assertEqual(q.periodic.sites[0].oxidation_number,4)
        self.assertIn('no spacegroup inference',q.periodic.source_details)

    def test_literal_transport_and_forged_records_refused(self):
        x=self.rows[2]['expanded'];self.assertEqual(ExpandedPeriodic.from_record(x.record()),x)
        for mutate in (lambda r:r.update(extra=1),lambda r:r['operations'].append('x,y,z'),
                       lambda r:r['site_aliases'][0][1][0]['image_shift'].__setitem__(0,5),
                       lambda r:r['periodic']['sites'][0].update(occupancy=.5)):
            r=x.record();mutate(r)
            with self.assertRaises(ValueError):ExpandedPeriodic.from_record(r)

    def test_operation_group_identity_duplicates_closure_metric_and_budget(self):
        self.assertEqual(len(expand_cif(SIMPLE).periodic.sites),2)
        bad=[SIMPLE.replace('x,y,z\n-x,-y,-z','-x,-y,-z'),
             SIMPLE.replace('-x,-y,-z','x,y,z'),
             SIMPLE.replace('-x,-y,-z','y,z,x'),
             SIMPLE.replace('-x,-y,-z','2x,y,z'),
             SIMPLE.replace('-x,-y,-z','x+1/97,y,z'),
             SIMPLE.replace('-x,-y,-z','x+0.0000000000001,y,z'),
             SIMPLE.replace('-x,-y,-z','x+9007199254740993,y,z'),
             SIMPLE.replace('-x,-y,-z','y,x,z').replace('_cell_length_b 5','_cell_length_b 6')]
        for raw in bad:
            with self.subTest(raw=raw[:80]),self.assertRaises(ValueError):expand_cif(raw)
        for b in (SymmetryBudget(max_operations=1),SymmetryBudget(max_group_products=3),SymmetryBudget(max_images=1)):
            with self.assertRaises(ValueError):expand_cif(SIMPLE,budget=b)
        for k in SymmetryBudget.__dataclass_fields__:
            with self.assertRaises(ValueError):SymmetryBudget(**{k:True})

    def test_no_coordinate_repair_or_missing_scientific_semantics(self):
        raw=self.rows[2]['source'].read_text()
        for bad in (raw.replace('Si1 Si4+ 3 a','Si1 Si4+ 4 a'),
                    raw.replace('_atom_site_occupancy','_atom_site_missing_occupancy'),
                    raw.replace('Si1 Si4+','Si1 ?'),raw.replace('1. 0 d','1. 1 d',1),
                    raw+'\n_space_group_magn_name test\n'):
            with self.assertRaises(ValueError):expand_cif(bad)
        x=expand_cif(SIMPLE.replace('C1 C .1 .2 .3 1','C1 C .1 .2 .3 .5'))
        self.assertTrue(all(s.occupancy==.5 for s in x.periodic.sites))
        with self.assertRaisesRegex(ValueError,'fully occupied'):
            prepare_periodic_solid(x,((0,0,0),),Camera(scale=40),(('C',.2,'AABBCC','ceramic'),),bonds=(),boundary_policy='include_endpoints')

    def test_distinct_source_sites_never_merged_or_disorder_realized(self):
        x=expand_cif(SIMPLE+'C2 C .1 .2 .3 .5\n')
        self.assertEqual(len(x.periodic.sites),4)
        self.assertEqual(len(x.site_aliases),4)
        self.assertEqual({a.source_site for k,v in x.site_aliases for a in v},{'C1','C2'})
        near=expand_cif(SIMPLE.replace('C1 C .1 .2 .3 1','C1 C .50000000001 0 0 1'))
        self.assertEqual(len(near.periodic.sites),2)  # no near-special-position snapping

    def test_fractional_float_must_preserve_exact_lattice_boundary_side(self):
        identity=SIMPLE.replace('_space_group_IT_number 2','_space_group_IT_number 1').replace("'P -1'","'P 1'").replace('-x,-y,-z\n','')
        for literal in ('0.99999999999999999','-0.00000000000000001','999999.99999999999999999'):
            raw=identity.replace('C1 C .1 .2 .3 1',f'C1 C {literal} .2 .3 1')
            with self.subTest(literal=literal),self.assertRaisesRegex(ValueError,'represent|boundary'):
                expand_cif(raw)
        for literal in ('0.9999999999999999','1.00000000000000001','0.00000000000000001','1'):
            raw=identity.replace('C1 C .1 .2 .3 1',f'C1 C {literal} .2 .3 1');x=expand_cif(raw)
            self.assertTrue(all(0<=v<1 for v in x.periodic.sites[0].fractional))
            selection=select_periodic(x,((0,0,0),),bonds=(),boundary_policy='include_endpoints')
            self.assertEqual(selection.finite.structure.atoms[0].position,x.periodic.sites[0].cartesian)

    def test_exact_nominal_occupancy_range_and_fully_occupied_solid_gate(self):
        identity=SIMPLE.replace('_space_group_IT_number 2','_space_group_IT_number 1').replace("'P -1'","'P 1'").replace('-x,-y,-z\n','')
        with self.subTest(kind='exact upper bound'),self.assertRaisesRegex(ValueError,'occupancy'):
            expand_cif(identity.replace('C1 C .1 .2 .3 1','C1 C .1 .2 .3 1.00000000000000001'))
        partial=expand_cif(identity.replace('C1 C .1 .2 .3 1','C1 C .1 .2 .3 0.99999999999999999'))
        self.assertEqual(json.loads(partial.source_sites_json)[0]['_atom_site_occupancy'],'0.99999999999999999')
        with self.subTest(kind='exact partial solid gate'),self.assertRaisesRegex(ValueError,'fully occupied'):
            prepare_periodic_solid(partial,((0,0,0),),Camera(scale=40),(('C',.2,'AABBCC','ceramic'),),bonds=(),boundary_policy='include_endpoints')
        for literal in ('1','1.00000000000000000','1.0(1)'):
            x=expand_cif(identity.replace('C1 C .1 .2 .3 1',f'C1 C .1 .2 .3 {literal}'))
            plan=prepare_periodic_solid(x,((0,0,0),),Camera(scale=40),(('C',.2,'AABBCC','ceramic'),),bonds=(),boundary_policy='include_endpoints')
            self.assertEqual(len(plan.selection.finite.structure.atoms),1)

    def test_corecif_site_defaults_require_exact_cell_formula_and_complete_hall_setting(self):
        # Simple non-mineral control: a fully occupied, inversion-related FeO model.
        cif=(SIMPLE.replace('_cell_length_a 5',"_symmetry_space_group_name_Hall '-P 1'\n"
                    "_chemical_formula_sum 'Fe O'\n_cell_formula_units_Z 2\n_cell_length_a 5")
             .replace('_atom_site_type_symbol\n','').replace('_atom_site_occupancy','_atom_site_U_iso_or_equiv')
             .replace('C1 C .1 .2 .3 1','Fe1 .1 .2 .3 .005\nO .3 .4 .2 .006'))
        x=expand_cif(cif); x.validate()
        self.assertEqual([s.element for s in x.periodic.sites],['Fe','Fe','O','O'])
        self.assertTrue(all(s.occupancy==1 and s.occupancy_su is None for s in x.periodic.sites))
        details=json.loads(x.periodic.source_details)
        self.assertEqual(set(details['corecif_site_defaults']),{'_atom_site_type_symbol','_atom_site_occupancy'})
        self.assertNotIn('_atom_site_occupancy',details['fields'])
        self.assertNotIn('_atom_site_type_symbol',json.loads(x.source_sites_json)[0])
        self.assertEqual(json.loads(x.source_sites_json)[0]['_atom_site_u_iso_or_equiv'],'.005')
        self.assertEqual(x.periodic.source_text,cif)
        # A separate explicit type (including a label unlike that element) still wins.
        explicit_type=cif.replace('_atom_site_label','_atom_site_type_symbol\n_atom_site_label').replace('Fe1 .1','Fe M1 .1').replace('O .3','O Q .3')
        typed=expand_cif(explicit_type)
        self.assertEqual(set(json.loads(typed.periodic.source_details)['corecif_site_defaults']),{'_atom_site_occupancy'})
        # Not proof: Hall-number-only, coincident alternatives, contradictory formula, guessed type,
        # an incomplete but closed identity-only subgroup, a partial/unknown site, or disorder.
        bad=(cif.replace("'-P 1'","'P 1'"),cif.replace("'-P 1'","?"),cif.replace(" 2\n_cell_length_a"," 1\n_cell_length_a"),
             cif.replace("'Fe O'","'Fe0.5 O'"),cif.replace("'Fe O'","'Fe Fe O'"),cif.replace('-x,-y,-z\n',''),
             cif.replace('_IT_number 2','_IT_number 4'),cif.replace('Fe1 .1','M1 .1'),
             cif.replace('O .3 .4 .2','O .1 .2 .3'),cif.replace('.005','?'),
             cif.replace('_atom_site_U_iso_or_equiv','_atom_site_disorder_group'),
             cif.replace('_atom_site_U_iso_or_equiv','_atom_site_occupancy').replace('.005','0.5').replace('.006','1'),
             cif.replace('_atom_site_U_iso_or_equiv','_atom_site_occupancy').replace('.005','?').replace('.006','1'))
        for candidate in bad:
            with self.subTest(candidate=candidate),self.assertRaises(ValueError):expand_cif(candidate)

    def test_default_hm_screw_axis_typography_keeps_token_boundaries(self):
        from periodic_symmetry import _verify_default_symmetry, _operation
        fields={'_space_group_name_hall':'P 2ac 2ab','_space_group_it_number':'19'}
        ops=tuple(map(_operation,('x,y,z','-x+1/2,-y,z+1/2','x+1/2,-y+1/2,-z','-x,y+1/2,-z+1/2')))
        key='_space_group_name_h-m_alt'
        for valid in ('P 21 21 21','P 2_1 2_1 2_1','P212121'):
            _verify_default_symmetry({**fields,key:valid},ops)
        for invalid in ('P 2 121 21','P 21 21 2','P21 21 21','P 2_2 2_1 2_1'):
            with self.subTest(label=invalid),self.assertRaises(ValueError):
                _verify_default_symmetry({**fields,key:invalid},ops)

    def test_metric_uses_axis_scaled_dimensionless_residual(self):
        swap=SIMPLE.replace('-x,-y,-z','y,x,z')
        for a,b,c in (('.00001','.00002','1'),('.00001','.00002','100000'),('5','10','5')):
            raw=swap.replace('_cell_length_a 5',f'_cell_length_a {a}').replace('_cell_length_b 5',f'_cell_length_b {b}').replace('_cell_length_c 5',f'_cell_length_c {c}')
            with self.subTest(lengths=(a,b,c)),self.assertRaisesRegex(ValueError,'metric'):
                expand_cif(raw)
        for a,b,c in (('.00001','.00001','1'),('5','5','5'),('50000','50000','100000')):
            raw=swap.replace('_cell_length_a 5',f'_cell_length_a {a}').replace('_cell_length_b 5',f'_cell_length_b {b}').replace('_cell_length_c 5',f'_cell_length_c {c}')
            self.assertEqual(len(expand_cif(raw).periodic.sites),2)


class PeriodicSolidTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.rows=cases();cls.plans=tuple(prepare_case(c) for c in cls.rows)

    def test_endpoint_policy_adds_only_declared_sites_and_exact_images(self):
        for row,plan,count in zip(self.rows,self.plans,(11,11,12,12)):
            selection=plan.selection
            self.assertEqual(len(selection.finite.structure.atoms),count)
            self.assertEqual(len(selection.extra_endpoints),3)
            source={s.identity:s for s in row['expanded'].periodic.sites}
            for atom,(i,identity,cell) in zip(selection.finite.structure.atoms,selection.finite.source_mapping):
                self.assertEqual(atom.index,i)
                expected=row['expanded'].periodic.lattice_geometry.world(tuple(a+b for a,b in zip(source[identity].fractional,cell)))
                for a,b in zip(atom.position,expected):self.assertAlmostEqual(a,b,12)
            with self.assertRaisesRegex(ValueError,'outside'):
                select_periodic(row['expanded'],row['cells'],bonds=row['bonds'],boundary_policy='require_inside')

    def test_reverse_duplicates_keep_all_caller_sources_and_one_physical_edge(self):
        row=self.rows[0];b=row['bonds'][0]
        reverse=PeriodicBond('reverse-source',b.b,b.a,tuple(-v for v in b.image_shift),b.order,'Independent explicit reverse declaration')
        a=select_periodic(row['expanded'],row['cells'],bonds=(b,),boundary_policy='include_endpoints')
        d=select_periodic(row['expanded'],row['cells'],bonds=(reverse,b),boundary_policy='include_endpoints')
        self.assertEqual(a.finite.structure.atoms,d.finite.structure.atoms)
        self.assertEqual(a.finite.structure.bonds,d.finite.structure.bonds)
        self.assertEqual(len(d.bond_mapping),1)
        self.assertEqual({b.identity for b in d.bond_mapping[0][2]},{b.identity,reverse.identity})
        with self.assertRaisesRegex(ValueError,'conflicting order'):
            select_periodic(row['expanded'],row['cells'],bonds=(b,replace(reverse,order=2)),boundary_policy='include_endpoints')

    def test_explicit_identity_image_and_table_refusals(self):
        row=self.rows[0];b=row['bonds'][0]
        for bonds in ((b,b),(replace(b,a='not-a-source'),),):
            with self.assertRaises(ValueError):select_periodic(row['expanded'],row['cells'],bonds=bonds,boundary_policy='include_endpoints')
        with self.assertRaises(ValueError):PeriodicBond('bad','A','A',(0,0,0),1,'source')
        with self.assertRaises(ValueError):replace(b,image_shift=(True,0,0))
        with self.assertRaises(ValueError):select_periodic(row['expanded'],row['cells'],bonds=(b,),boundary_policy='clip')
        with self.assertRaises(ValueError):select_periodic(row['expanded'],row['cells'],bonds=(b,),boundary_policy='include_endpoints',max_atoms=2)

    def test_four_saved_native_pages_ray_science_and_python_roundtrip(self):
        from pptx import Presentation
        with tempfile.TemporaryDirectory() as tmp:
            for row,plan in zip(self.rows,self.plans):
                c=Canvas(1100,675);g=emit_periodic_solid(c,'Periodic crystal',plan)
                native=(sum(n.tag.rsplit('}',1)[-1] in ('sp','grpSp') for n in g._element.iter()),
                    sum(len(n) for n in g._element.iter() if n.tag.rsplit('}',1)[-1]=='path' and n.get('w') is not None),
                    sum(n.tag.rsplit('}',1)[-1]=='gs' for n in g._element.iter()))
                self.assertEqual(native,plan.cost)
                path=Path(tmp)/(row['name']+'.pptx');c.save(path)
                for iteration in range(2):
                    report=audit(path,require_native=True);self.assertEqual(report['errors'],[]);self.assertEqual(report['warnings'],[]);self.assertEqual(report['media_files'],[])
                    with ZipFile(path) as z:
                        self.assertIsNone(z.testzip());xml=z.read('ppt/slides/slide1.xml')
                    self.assertEqual(saved_science_oracle(xml,plan)['errors'],[])
                    self.assertEqual(final_xml_oracle(xml,plan.cylinders,step=3.)['errors'],[])
                    output=Path(tmp)/(row['name']+'-roundtrip.pptx')
                    if iteration==0:Presentation(path).save(output);path=output

    def test_saved_oracle_detects_real_frame_image_occupancy_and_miller_changes(self):
        from lxml import etree
        from edit_native import _identity,_metadata,set_semantic_metadata
        plan=self.plans[2];c=Canvas(1100,675);emit_periodic_solid(c,'Periodic crystal',plan)
        xml=etree.tostring(c.slide._element);N={'p':'http://schemas.openxmlformats.org/presentationml/2006/main','a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
        for kind in ('frame','occupancy','image','miller','order'):
            root=etree.fromstring(xml)
            if kind=='frame':
                sh=root.xpath('.//p:sp[p:nvSpPr/p:cNvPr[@name="Periodic crystal / solids / atom 1 / base-00"]]',namespaces=N)[0]
                off=sh.find('p:spPr/a:xfrm/a:off',N);off.set('x',str(int(off.get('x'))+10160))
            elif kind=='order':
                shapes=root.xpath('.//p:grpSp[p:nvGrpSpPr/p:cNvPr[@name="Periodic crystal / solids"]]',namespaces=N)[0]
                atom_groups=[s for s in shapes if s.tag.rsplit('}',1)[-1]=='grpSp' and _metadata(_identity(s)).get('kind')=='cylinder_bond_atom']
                shapes.insert(shapes.index(atom_groups[0]),atom_groups[-1])
            else:
                for sh in root.xpath('.//p:sp | .//p:grpSp',namespaces=N):
                    m=_metadata(_identity(sh))
                    if kind=='occupancy' and m.get('kind')=='cylinder_bond_atom':m['occupancy']=.5
                    elif kind=='image' and m.get('kind')=='cylinder_bond_side':m['periodic_endpoints'][0][1][0]+=1
                    elif kind=='miller' and m.get('role')=='periodic_context' and m['primitive']['role']=='miller_section':
                        pt=sh.find('.//a:pt',N);pt.set('x',str(int(pt.get('x'))+10000));break
                    else:continue
                    set_semantic_metadata(sh,m);break
            self.assertTrue(saved_science_oracle(etree.tostring(root),plan)['errors'],kind)

    def test_frozen_plan_and_lowered_cost_limits_reject_before_canvas(self):
        plan=self.plans[0];c=Canvas(1100,675)
        for bad in (replace(plan,cost=(1,2,3)),replace(plan,selection=replace(plan.selection,extra_endpoints=())),
                    replace(plan,cylinders=replace(plan.cylinders,cost=(1,2,3,4,5)))):
            with patch.object(c,'path',wraps=c.path) as spy,self.assertRaises(ValueError):emit_periodic_solid(c,'Bad',bad)
            self.assertEqual(spy.call_count,0)
        row=self.rows[0]
        with self.assertRaises(ValueError):prepare_periodic_solid(row['expanded'],row['cells'],row['camera'],row['displays'],
            bonds=row['bonds'],boundary_policy='include_endpoints',cylinder_budget=CylinderBondBudget(max_shapes=20))

    def test_rollback_restores_nested_existing_handles_order_and_xml(self):
        from lxml import etree
        for fail in (True,False):
            c=Canvas(1100,675);leaf=c.rect('User leaf',10,10,30,20,'ABCDEF');other=c.text('User note','Keep me',50,10,100,25)
            old=c.group('User group',[leaf,other]);before=etree.tostring(c.slide._element);nodes=tuple(old._element.iter());original_leaf=leaf._element
            method=c.path;count=[0]
            def mutate(*args,**kwargs):
                count[0]+=1
                if count[0]==1:
                    leaf.name='Changed user leaf';old._element.append(leaf._element)
                    if fail:raise RuntimeError('injected outer context failure')
                return method(*args,**kwargs)
            with patch.object(c,'path',side_effect=mutate),self.assertRaises((ValueError,RuntimeError)):
                emit_periodic_solid(c,'New crystal',self.plans[0])
            self.assertEqual(etree.tostring(c.slide._element),before);self.assertEqual(tuple(old._element.iter()),nodes)
            self.assertIs(leaf._element,original_leaf)
            leaf.name='Still editable';self.assertEqual(leaf.name,'Still editable')


if __name__=='__main__':unittest.main()
