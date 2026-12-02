# SPDX-License-Identifier: MIT
from collections import Counter
from pathlib import Path
import sys
import tempfile
from unittest import TestCase

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'));sys.path.insert(0,str(ROOT/'examples'))
from pptx import Presentation
from pptx_primitives import Canvas,U
from projected_illustration import (ProjectedAtom as P,projected_molecule,packed_surface_rows,
                                    contact_shadow,sphere,SPHERE_APPEARANCES)
from build_cn_coupling_redrawn import amide_pose,amine_pose,dual_site_co2


class ProjectedIllustrationTests(TestCase):
    def test_actual_adsorption_paths_start_at_oxygen_and_carbon_respectively(self):
        from math import hypot
        c=Canvas();record=dual_site_co2(c)
        shapes={shape.name:shape for shape in c.slide.shapes[0].shapes}
        ns={'a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
        centers={item['element']:item['center'] for item in record['contacts']}
        for element,material,name in (('O','Cu','CO2 / O-to-Cu adsorption'),
                                      ('C','ZnO','CO2 / C-to-ZnO adsorption')):
            line=shapes[name]
            path=line._element.spPr.find('a:custGeom/a:pathLst/a:path',ns)
            points=path.findall('.//a:pt',ns)
            world=[((line.left+float(p.get('x'))/float(path.get('w'))*line.width)/U,
                    (line.top+float(p.get('y'))/float(path.get('h'))*line.height)/U) for p in points]
            nearest=min(centers,key=lambda e:hypot(world[0][0]-centers[e][0],world[0][1]-centers[e][1]))
            self.assertEqual(nearest,element)
            contact=next(item for item in record['contacts'] if item['element']==element)
            self.assertEqual(contact['target_material'],material)
            self.assertAlmostEqual(world[-1][0],contact['site'][0],places=2)
            self.assertAlmostEqual(world[-1][1],contact['site'][1],places=2)
        self.assertLess(record['contacts'][0]['site'][0],record['contacts'][1]['site'][0])

    def test_reference_product_has_dmf_composition_and_neutral_amide_valence(self):
        atoms,bonds=amide_pose()
        self.assertEqual(Counter(a.element for a in atoms),{'C':3,'H':7,'N':1,'O':1})
        valence=[0]*len(atoms)
        for a,b,order in bonds:
            valence[a]+=order;valence[b]+=order
        for atom,value in zip(atoms,valence):
            self.assertEqual(value,{'C':4,'O':2,'N':3,'H':1}[atom.element])
        for nh,expected in ((True,3),(False,2)):
            atoms,bonds=amine_pose(nh=nh)
            self.assertEqual(sum(order for a,b,order in bonds if 0 in (a,b)),expected)

    def test_measured_pose_depth_and_three_bond_axes_survive_save(self):
        c=Canvas()
        group=projected_molecule(c,'N2',[P('N',-25,0,12,2),P('N',25,0,12,0)],
                                 [(0,1,3)],origin=(80,60))
        children=list(group.shapes)
        self.assertEqual(len([s for s in children if '/ bond ' in s.name]),3)
        first_atom=next(s.name for s in children if '/ atom ' in s.name)
        self.assertIn('atom 2',first_atom)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'model.pptx';c.save(path)
            restored=Presentation(path).slides[0].shapes[0]
            self.assertEqual([s.name for s in restored.shapes],[s.name for s in children])
            self.assertEqual(restored.shapes[0].shape_type,5)  # Freeform native rod

    def test_depth_scale_changes_apparent_atom_size_without_changing_pose(self):
        c=Canvas()
        projected_molecule(c,'depth',[P('C',0,0,4,0),P('O',20,0,4,20)],[(0,1,1)],depth_scale=.02)
        atoms=[s for s in c.slide.shapes[0].shapes if '/ atom ' in s.name and s.name.endswith('/ sphere')]
        self.assertEqual(len(atoms),2)
        self.assertGreater(atoms[1].width,atoms[0].width)

    def test_contact_shadow_is_native_and_rejects_invalid_values(self):
        c=Canvas();contact_shadow(c,'site',20,20,8,3)
        self.assertEqual(len(c.slide.shapes),1)
        for args in ((0,3,24),(-1,3,24),(3,3,101)):
            with self.assertRaises(ValueError):
                rx,ry,opacity=args
                contact_shadow(Canvas(),'bad',20,20,rx,ry,opacity=opacity)

    def test_surface_appearance_profile_changes_native_specular_and_shadow(self):
        c=Canvas()
        sphere(c,'matte',30,30,20,'CCAA55',appearance='satin_surface')
        sphere(c,'polished',90,30,20,'CCAA55',appearance='polished_surface')
        shapes=list(c.slide.shapes)
        matte_body=next(s for s in shapes if s.name=='matte / sphere')
        polished_body=next(s for s in shapes if s.name=='polished / sphere')
        matte_reflection=next(s for s in shapes if s.name=='matte / reflection')
        polished_reflection=next(s for s in shapes if s.name=='polished / reflection')
        self.assertGreater(polished_reflection.width,matte_reflection.width)
        self.assertNotEqual(matte_body._element.spPr.xml,polished_body._element.spPr.xml)
        with self.assertRaises(ValueError):
            sphere(Canvas(),'bad',20,20,10,'AABBCC',appearance='chrome')

    def test_invalid_projected_topology_is_atomic(self):
        c=Canvas();atoms=[P('C',0,0,10),P('O',20,0,9)]
        for bonds in ([(0,2,1)],[(0,1,2),(1,0,1)],[(0,1,4)]):
            with self.assertRaises(ValueError):
                projected_molecule(c,'invalid',atoms,bonds)
            self.assertEqual(len(c.slide.shapes),0)

    def test_packing_has_repeatable_depth_scale_and_nonflat_rows(self):
        a=packed_surface_rows(width=1752,seed=5)
        self.assertEqual(a,packed_surface_rows(width=1752,seed=5))
        self.assertNotEqual(a,packed_surface_rows(width=1752,seed=6))
        back=[p for p in a if p['row']==0];front=[p for p in a if p['row']==6]
        self.assertLess(max(p['radius'] for p in back),min(p['radius'] for p in front))
        self.assertGreater(max(p['y'] for p in back)-min(p['y'] for p in back),40)
