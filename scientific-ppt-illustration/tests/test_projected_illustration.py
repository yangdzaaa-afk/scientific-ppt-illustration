# SPDX-License-Identifier: MIT
from collections import Counter
from itertools import repeat
from pathlib import Path
import sys
import tempfile
from unittest import TestCase
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'));sys.path.insert(0,str(ROOT/'examples'))
from pptx import Presentation
from pptx_primitives import Canvas,U
from projected_illustration import (ProjectedAtom as P,projected_molecule,packed_surface_rows,
                                    contact_shadow,sphere,native_metal_sphere,
                                    native_metal_cluster,
                                    SPHERE_APPEARANCES)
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

    def test_native_metal_sphere_keeps_zero_depth_bevel_material_and_light_editable(self):
        canvas=Canvas()
        group=native_metal_sphere(canvas,'Ag site',80,60,18,'AEBBC5')
        self.assertEqual(group.name,'Ag site')
        self.assertEqual([shape.name for shape in group.shapes],
                         ['Ag site / contact shadow','Ag site / 3D body'])
        body=group.shapes[1]
        ns={'a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
        settings=body._element.spPr.find('a:sp3d',ns)
        self.assertEqual(settings.get('prstMaterial'),'metal')
        self.assertEqual(int(settings.get('extrusionH')),0)
        bevel=settings.find('a:bevelT',ns)
        self.assertEqual(bevel.get('prst'),'circle')
        self.assertEqual(int(bevel.get('w')),round(36*.8*.42*12700))
        scene=body._element.spPr.find('a:scene3d',ns)
        self.assertEqual(scene.find('a:camera',ns).get('prst'),'orthographicFront')
        self.assertEqual(scene.find('a:lightRig',ns).get('dir'),'tl')
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/'native-metal-bead.pptx'
            canvas.save(target)
            restored=Presentation(target).slides[0].shapes[0]
            self.assertEqual(restored.name,'Ag site')
            self.assertEqual(int(restored.shapes[1]._element.spPr.find('a:sp3d',ns)
                                 .get('extrusionH')),0)

    def test_native_metal_sphere_rejects_invalid_bevel_without_partial_shapes(self):
        for bevel_fraction in (0,-.1,1.01,float('nan')):
            canvas=Canvas()
            with self.assertRaises(ValueError):
                native_metal_sphere(canvas,'invalid',40,40,15,'BB8866',
                                    bevel_fraction=bevel_fraction)
            self.assertEqual(len(canvas.slide.shapes),0)

    def test_native_metal_cluster_is_seeded_3d_group_and_all_beads_remain_editable(self):
        c1=Canvas();c2=Canvas()
        group1=native_metal_cluster(c1,'Ag cluster',150,120,62,
                                     bead_radius=12,seed=71)
        group2=native_metal_cluster(c2,'Ag cluster',150,120,62,
                                     bead_radius=12,seed=71)
        self.assertEqual(group1.name,'Ag cluster')
        self.assertEqual(len(group1.shapes),len(group2.shapes))
        beads=[item for item in group1.shapes if hasattr(item,'shapes')]
        self.assertGreaterEqual(len(beads),25)
        self.assertEqual([item.name for item in group1.shapes],
                         [item.name for item in group2.shapes])
        ns={'a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
        for bead in beads:
            body=bead.shapes[-1]
            sp3d=body._element.spPr.find('a:sp3d',ns)
            self.assertEqual(sp3d.get('prstMaterial'),'metal')
            self.assertEqual(int(sp3d.get('extrusionH')),0)
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/'metal-cluster.pptx';c1.save(target)
            restored=Presentation(target).slides[0].shapes[0]
            self.assertEqual(restored.name,'Ag cluster')
            self.assertEqual(len(restored.shapes),len(group1.shapes))

    def test_native_metal_cluster_rejects_bad_parameters_before_drawing(self):
        invalid_cases=[(60,{'bead_radius':0}),
                       (60,{'packing_ratio':0}),
                       (60,{'jitter_fraction':.2}),
                       (60,{'contact_shadow_opacity':101}),
                       (0,{})]
        for cluster_radius,values in invalid_cases:
            c=Canvas()
            with self.assertRaises(ValueError):
                native_metal_cluster(c,'bad',50,50,cluster_radius,**values)
            self.assertEqual(len(c.slide.shapes),0)

    def test_native_metal_invalid_styles_preserve_existing_objects(self):
        invalid=({'material':'invalid'},{'camera':'invalid'},{'light':'invalid'},
                 {'direction':'invalid'},{'rotation':(1,2)},
                 {'light_rotation':(0,float('nan'),0)}, {'rotation':repeat(0)},
                 {'rotation':(10**1000,0,0)})
        for kwargs in invalid:
            for cluster in (False,True):
                with self.subTest(kwargs=kwargs,cluster=cluster):
                    c=Canvas();prior=c.rect('Existing',10,10,20,20,'123456')
                    before=c.slide._element.xml
                    with self.assertRaises(ValueError):
                        if cluster:native_metal_cluster(c,'bad',80,80,40,**kwargs)
                        else:native_metal_sphere(c,'bad',80,80,10,'AABBCC',**kwargs)
                    self.assertEqual(c.slide._element.xml,before)
                    self.assertIs(c.slide.shapes[0]._element,prior._element)

    def test_native_metal_cluster_budgets_reject_before_drawing(self):
        cases=({'packing_ratio':1e-300},{'bead_radius':1e-300,'packing_ratio':1e-300},
               {'cluster_radius':1e308,'bead_radius':1e-308},
               {'max_candidates':10},{'max_beads':2},{'max_shapes':4},
               {'max_candidates':True},{'max_beads':0},{'max_shapes':1.5},
               {'cluster_radius':10**1000})
        for kwargs in cases:
            with self.subTest(kwargs=kwargs):
                c=Canvas();c.rect('Existing',10,10,20,20,'123456');before=c.slide._element.xml
                with self.assertRaises(ValueError):
                    args={'cluster_radius':62,'bead_radius':12,**kwargs}
                    native_metal_cluster(c,'bad',120,120,**args)
                self.assertEqual(c.slide._element.xml,before)

    def test_native_metal_failure_rolls_back_only_created_shapes(self):
        for cluster in (False,True):
            c=Canvas();prior=c.rect('Existing',10,10,20,20,'123456');before=c.slide._element.xml
            original=c.ellipse;calls=0
            def failing_ellipse(*args,**kwargs):
                nonlocal calls
                result=original(*args,**kwargs);calls+=1
                if calls==2:raise RuntimeError('injected drawing failure')
                return result
            with patch.object(c,'ellipse',side_effect=failing_ellipse),self.assertRaises(RuntimeError):
                if cluster:native_metal_cluster(c,'bad',120,120,62,bead_radius=12)
                else:native_metal_sphere(c,'bad',80,80,10,'AABBCC')
            self.assertEqual(c.slide._element.xml,before)
            self.assertIs(c.slide.shapes[0]._element,prior._element)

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
