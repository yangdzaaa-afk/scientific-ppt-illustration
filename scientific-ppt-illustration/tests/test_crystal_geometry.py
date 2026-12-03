# SPDX-License-Identifier: MIT
"""Independent linear systems, supercell continuity, native IO and rollback."""
from dataclasses import asdict, replace, FrozenInstanceError
from itertools import repeat
from math import hypot, pi
from pathlib import Path
import random
import json
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from crystal_geometry import (Lattice,Supercell,BasisSite,MillerPlane,MillerSlice,DefectMarker,CrystalStyle,
    CrystalBudget,CrystalError,CrystalBudgetError,prepare_crystal,emit_crystal,plane_section)
from crystal_geometry_cases import cases,solve,analytic_intersection,projection,native_oracle
from spatial_geometry import Camera
from pptx_primitives import Canvas
from audit_pptx import audit
from pptx import Presentation


def semantic_metadata(shape):
    nodes=shape._element.xpath('.//*[local-name()="metadata"]')
    return json.loads(nodes[0].text)


def prepare(case,**kwargs):
    data=dict(case);data.pop('name');data.pop('family');data.pop('variant');data.update(kwargs)
    return prepare_crystal(**data)


class CrystalGeometryTests(unittest.TestCase):
    def test_inverse_reciprocal_signed_volume_and_left_handed_cell(self):
        for case in cases()[::2]:
            original=case['lattice']
            for lattice in (original,replace(original,c=tuple(-v for v in original.c),origin=(2,-3,4))):
                rows=tuple(zip(lattice.a,lattice.b,lattice.c))
                for f in ((0,0,0),(.35,.4,.45),(-2,3,.7),(2.1,1.2,-.6)):
                    xyz=lattice.world(f);expected=solve(rows,tuple(v-o for v,o in zip(xyz,lattice.origin)))
                    self.assertLess(hypot(*(a-b for a,b in zip(lattice.fractional(xyz),expected))),1e-12)
                    self.assertLess(hypot(*(a-b for a,b in zip(lattice.fractional(xyz),f))),1e-12)
                for two_pi in (False,True):
                    reciprocal=lattice.reciprocal(two_pi=two_pi)
                    for i,row in enumerate(reciprocal):
                        for j,col in enumerate((lattice.a,lattice.b,lattice.c)):
                            self.assertAlmostEqual(sum(a*b for a,b in zip(row,col)),(2*pi if two_pi else 1)*int(i==j),places=11)
                self.assertEqual(lattice.signed_volume>0,lattice is original)

    def test_analytic_sections_independent_face_pair_linear_system_oracle(self):
        rng=random.Random(20261204)
        for case in cases()[::2]:
            for left in (False,True):
                lattice=case['lattice']
                if left:lattice=replace(lattice,c=tuple(-v for v in lattice.c))
                for iteration in range(75):
                    hkl=tuple(rng.randint(-3,3) for _ in range(3))
                    if hkl==(0,0,0):continue
                    center=tuple(rng.uniform(.15,.85)*n for n in case['supercell'].counts)
                    level=sum(h*f for h,f in zip(hkl,center));p=MillerPlane(hkl,level,'random')
                    try:s=plane_section(lattice,case['supercell'],p,case['camera'],reciprocal_two_pi=False)
                    except CrystalError as error:
                        # These cameras can make an exact particular plane
                        # nearly edge-on, but randomized ordinary cases don't.
                        self.fail(str(error))
                    expected=analytic_intersection(case['supercell'],p)
                    self.assertEqual(len(s.fractional),len(expected))
                    for point in s.fractional:
                        self.assertLess(min(hypot(*(a-b for a,b in zip(point,q))) for q in expected),1e-9)
                        self.assertAlmostEqual(sum(h*f for h,f in zip(hkl,point)),level,places=10)
                    for point in s.world:
                        self.assertAlmostEqual(sum(a*b for a,b in zip(s.normal,tuple(v-o for v,o in zip(point,lattice.origin)))),level,places=10)

    def test_exact_box_face_negative_hkl_gcd_offset_and_missing_intersections(self):
        c=cases()[0];l=c['lattice'];box=Supercell((2,2,2),(-1,-1,-1));cam=c['camera']
        for p in (MillerPlane((1,0,0),-1,'face'),MillerPlane((-1,0,0),1,'negative'),MillerPlane((2,2,2),0,'unreduced')):
            s=plane_section(l,box,p,cam,reciprocal_two_pi=True)
            self.assertGreaterEqual(len(s.fractional),3)
            self.assertEqual(s.plane.hkl,p.hkl)
            for f in s.fractional:self.assertAlmostEqual(sum(a*b for a,b in zip(p.hkl,f)),p.offset)
        for p in (MillerPlane((1,0,0),3,'miss'),MillerPlane((1,1,1),3,'point'),MillerPlane((1,1,0),2,'edge')):
            with self.assertRaisesRegex(CrystalError,'finite-area'):plane_section(l,box,p,cam,reciprocal_two_pi=False)
        with self.assertRaisesRegex(CrystalError,'edge-on'):
            plane_section(l,Supercell((1,1,1)),MillerPlane((1,0,0),.5,'edge-on'),Camera(azimuth=0,elevation=0),reciprocal_two_pi=False)

    def test_supercell_replica_continuity_half_open_boundary_and_origin(self):
        c=cases()[0];box=Supercell((2,3,2),(-2,-1,1));l=replace(c['lattice'],origin=(2,3,-1))
        p=prepare(c,supercell=box,lattice=l,planes=(),markers=())
        self.assertEqual(len(p.atoms),24)
        lookup={(a.cell,a.basis_index):a for a in p.atoms}
        for atom in p.atoms:
            self.assertEqual(atom.element,c['basis'][atom.basis_index].element)
            self.assertEqual(atom.fractional,tuple(a+b for a,b in zip(atom.cell,c['basis'][atom.basis_index].fractional)))
            for axis,vector in enumerate((l.a,l.b,l.c)):
                neighbor=tuple(v+int(k==axis) for k,v in enumerate(atom.cell))
                if (neighbor,atom.basis_index) in lookup:
                    delta=tuple(a-b for a,b in zip(lookup[(neighbor,atom.basis_index)].world,atom.world))
                    self.assertLess(hypot(*(a-b for a,b in zip(delta,vector))),1e-12)
        self.assertEqual(len({a.fractional for a in p.atoms}),24)
        self.assertEqual(max(a.cell[0] for a in p.atoms),-1)

    def test_slices_highlight_without_moving_or_removing_atoms_and_marker_is_symbol(self):
        c=cases()[1];p=prepare(c);plain=prepare(c,slices=(),markers=())
        self.assertEqual(tuple((a.fractional,a.world,a.element) for a in p.atoms),tuple((a.fractional,a.world,a.element) for a in plain.atoms))
        for a in p.atoms:
            s=c['slices'][0];value=sum(x*y for x,y in zip(s.hkl,a.fractional))
            self.assertEqual(a.slices,(0,) if s.lower<=value<=s.upper else ())
        self.assertEqual(len([r for r in p.primitives if r.role=='slice_atom_mark']),sum(bool(a.slices) for a in p.atoms))
        self.assertEqual(len(p.sections),2)
        self.assertTrue(p.reciprocal_two_pi)
        no_sections=prepare(c,slices=())
        emit_crystal(Canvas(),c['name'],no_sections)  # True convention survives without sections.

    def test_explicit_label_layout_does_not_change_source_coordinates(self):
        c=cases()[0];p=prepare(c)
        basis=tuple(replace(b,label_offset=(-20,40)) for b in c['basis'])
        q=prepare(c,basis=basis,style=replace(p.style,annotation_origin=(100,120)))
        self.assertEqual(tuple((a.fractional,a.world,a.screen) for a in p.atoms),tuple((a.fractional,a.world,a.screen) for a in q.atoms))
        self.assertEqual(tuple(s.world for s in p.sections),tuple(s.world for s in q.sections))
        labels=[r for r in q.primitives if r.role=='atom_label']
        for atom,label in zip(q.atoms,labels):self.assertEqual(label.box[:2],(atom.screen[0]-20,atom.screen[1]+40))
        self.assertEqual(next(r for r in q.primitives if r.role=='plane_label').box[:2],(100,120))
        for bad in ((True,0),(float('nan'),2),(1,2,3),repeat(1)):
            with self.assertRaises(ValueError):replace(p.style,annotation_origin=bad)

    def test_slice_label_boundary_preserves_source_and_separate_boundary_role(self):
        case=cases()[1];original=case['slices'][0]
        for length in (90,91,95,96):
            label='s'*length;slice_=replace(original,label=label)
            with self.subTest(length=length):
                prepared=prepare(case,slices=(slice_,))
                self.assertEqual(prepared.slices[0].label,label)
                self.assertEqual(tuple(s.plane.label for s in prepared.sections),(label,label))
                self.assertEqual(tuple(s.boundary_role for s in prepared.sections),('lower','upper'))
                labels=tuple(p.text for p in prepared.primitives if p.role=='plane_label')
                for text,role,level in zip(labels,('lower','upper'),(slice_.lower,slice_.upper)):
                    self.assertEqual(text,f'{label} {role}: {slice_.hkl} . f = {level:g}')
                canvas=Canvas();group=emit_crystal(canvas,'Long slice label',prepared)
                emitted=tuple(s.text for s in group.shapes if ' / plane_label ' in s.name)
                self.assertEqual(emitted,labels)
        with self.assertRaisesRegex(ValueError,'at most 96'):replace(original,label='s'*97)

    def test_native_source_metadata_and_two_pi_normal_equation(self):
        c=cases()[1];p=prepare(c);canvas=Canvas();group=emit_crystal(canvas,'source-probe',p)
        metadata=semantic_metadata(group)
        self.assertEqual(metadata['direct_vectors'],[list(p.lattice.a),list(p.lattice.b),list(p.lattice.c)])
        self.assertTrue(metadata['reciprocal_two_pi'])
        for section in p.sections:
            for world in section.world:
                self.assertAlmostEqual(sum(n*(v-o) for n,v,o in zip(section.normal,world,p.lattice.origin)),2*pi*section.plane.offset,places=10)
        for shape in group.shapes:
            record=semantic_metadata(shape)
            if record['role']=='atom_point':
                atom=p.atoms[int(record['crystal_key'])]
                self.assertEqual(record['fractional'],list(atom.fractional));self.assertEqual(record['element'],atom.element)
            if record['role']=='defect_mark':self.assertEqual(record['kind'],'vacancy')

    def test_projection_matches_independent_camera_equation_and_collapsed_edges_recorded(self):
        for c in cases():
            p=prepare(c)
            for a in p.atoms:self.assertEqual(a.screen,projection(c['camera'],a.world))
        c=cases()[0];p=prepare(c,planes=(),markers=(),camera=Camera(azimuth=0,elevation=0,scale=50))
        self.assertEqual(len(p.collapsed_edges),6)
        self.assertEqual(len([r for r in p.primitives if r.role=='cell_edge']),14)

    def test_strict_finite_types_degenerate_cell_and_no_silent_wrapping(self):
        for value in (True,False,float('nan'),float('inf'),'1'):
            for make in (lambda: Lattice((value,0,0),(0,1,0),(0,0,1),'u'),
                         lambda: BasisSite('s','X',(value,0,0),'FFFFFF'),
                         lambda: MillerPlane((1,0,0),value,'p'),
                         lambda: CrystalStyle(atom_radius_px=value)):
                with self.assertRaises(ValueError):make()
        for vectors in (((1,0,0),(2,0,0),(0,0,1)),((1,0,0),(0,1,0),(0,0,1e-12)),((1,0,0),(1,1e-12,0),(0,0,1))):
            with self.assertRaises(ValueError):Lattice(*vectors,'u')
        for f in ((1,0,0),(-.1,0,0)):
            with self.assertRaisesRegex(ValueError,'wrapping'):BasisSite('s','X',f,'FFFFFF')
        for hkl in ((True,0,0),(1.,0,0),(0,0,0),(1001,0,0)):
            with self.assertRaises(ValueError):MillerPlane(hkl,0,'p')
        for counts in ((True,1,1),(1.0,1,1),(0,1,1),(16,16,16)):
            with self.assertRaises(ValueError):Supercell(counts)
        for kind in ('guessed',''):
            with self.assertRaises(ValueError):DefectMarker((0,0,0),'m',kind)
        with self.assertRaises(ValueError):MillerSlice((1,0,0),1,1,'slice')
        with self.assertRaises(ValueError):prepare(cases()[0],camera=Camera('perspective'))
        with self.assertRaises(ValueError):prepare(cases()[0],reciprocal_two_pi=1)
        with self.assertRaises(ValueError):prepare(cases()[0],basis=())
        with self.assertRaises(ValueError):prepare(cases()[0],basis=(cases()[0]['basis'][0],)*2)
        with self.assertRaises(ValueError):prepare(cases()[0],markers=(DefectMarker((3,0,0),'outside','note'),))
        with self.assertRaises(ValueError):prepare(cases()[0],basis=repeat(cases()[0]['basis'][0]))

    def test_exact_cost_budgets_caps_and_aggregate_planes(self):
        c=cases()[0];p=prepare(c)
        exact=replace(p.budget,max_cells=p.supercell.cell_count,max_atoms=len(p.atoms),max_shapes=p.shape_count,max_commands=p.path_commands,max_edges=20,max_planes=1,max_markers=1)
        self.assertEqual(prepare(c,budget=exact).shape_count,p.shape_count)
        for field,value in (('max_cells',1),('max_atoms',3),('max_shapes',p.shape_count-1),('max_commands',p.path_commands-1),('max_edges',19)):
            with self.subTest(field=field),self.assertRaises(CrystalBudgetError):prepare(c,budget=replace(p.budget,**{field:value}))
        with self.assertRaises(CrystalBudgetError):prepare(c,slices=(MillerSlice((1,0,0),.3,.7,'s'),),budget=CrystalBudget(max_planes=2))
        for key,value in asdict(CrystalBudget()).items():
            for bad in (True,0,value+1):
                with self.assertRaises(ValueError):CrystalBudget(**{key:bad})

    def test_native_serialization_independent_XML_oracle_and_python_reopen(self):
        with tempfile.TemporaryDirectory() as temp:
            for c in cases():
                p=prepare(c);canvas=Canvas();group=emit_crystal(canvas,c['name'],p)
                self.assertEqual(len(group.shapes)+1,p.shape_count)
                path=Path(temp)/(c['name']+'.pptx');canvas.save(path)
                report=audit(path,require_native=True)
                self.assertEqual((report['errors'],report['warnings'],report['media_files']),([],[],[]))
                with ZipFile(path) as archive:result=native_oracle(archive.read('ppt/slides/slide1.xml'),c)
                self.assertLess(result['max_native_displacement_px'],.002)
                reopened=Presentation(path);copy=Path(temp)/(c['name']+'-reopened.pptx');reopened.save(copy)
                with ZipFile(copy) as archive:self.assertEqual(native_oracle(archive.read('ppt/slides/slide1.xml'),c),result)

    def test_plan_integrity_replay_refuses_before_canvas_calls(self):
        c=cases()[0];p=prepare(c);canvas=Canvas();old=canvas.rect('user content',10,10,10,10,'FFFFFF');before=canvas.slide._element.xml
        variants=(replace(p,primitives=p.primitives*200),replace(p,atoms=p.atoms*400),
                  replace(p,primitives=list(p.primitives)),replace(p,sections=()),replace(p,atoms=p.atoms[:-1]),
                  replace(p,reciprocal_two_pi=True),replace(p,primitives=(replace(p.primitives[0],color='FFFFFF'),*p.primitives[1:])),
                  replace(p,atoms=(replace(p.atoms[0],basis_index=False),*p.atoms[1:])),
                  replace(p,primitives=(replace(p.primitives[0],width=True),*p.primitives[1:])),
                  replace(p,primitives=(replace(p.primitives[0],commands=p.primitives[0].commands*5000),*p.primitives[1:])),
                  replace(p,camera=replace(p.camera,scale=121)))
        for v in variants:
            with patch.object(canvas,'path',side_effect=AssertionError('Canvas called')) as spy:
                with self.assertRaises(ValueError):emit_crystal(canvas,'forged',v)
                spy.assert_not_called()
            self.assertEqual(canvas.slide._element.xml,before);self.assertIs(canvas.slide.shapes[0]._element,old._element)
        with self.assertRaises(FrozenInstanceError):p.atoms=()

    def test_canvas_path_ellipse_text_group_failures_roll_back_only_new_shapes(self):
        p=prepare(cases()[0])
        for method in ('path','ellipse','text','group'):
            canvas=Canvas();old=canvas.rect('user content',10,10,10,10,'FFFFFF');before=canvas.slide._element.xml
            real=getattr(canvas,method);calls=[]
            def fail(*args,**kwargs):
                result=real(*args,**kwargs);calls.append(result)
                raise RuntimeError('injected after mutation')
            with patch.object(canvas,method,side_effect=fail),self.assertRaisesRegex(RuntimeError,'injected'):
                emit_crystal(canvas,'failure',p)
            self.assertTrue(calls);self.assertEqual(canvas.slide._element.xml,before)
            self.assertIs(canvas.slide.shapes[0]._element,old._element)


if __name__=='__main__':unittest.main()
