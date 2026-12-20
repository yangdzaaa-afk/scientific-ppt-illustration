# SPDX-License-Identifier: MIT
from pathlib import Path
import sys
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from molecules import Atom, Bond, MoleculeModel, project


class MoleculeTests(TestCase):
    def test_coordinate_model_preserves_topology_and_projects_depth(self):
        model = MoleculeModel((Atom('O', -1.16, 0, 0, 0), Atom('C', 0, 0, 0, 1), Atom('O', 1.16, 0, 0, 2)),
                              (Bond(0, 1, 2), Bond(1, 2, 2)), 'CO2')
        model.validate()
        points = project(model, origin=(100, 100), scale=40, azimuth=30, elevation=20)
        self.assertEqual(len(points), 3)
        self.assertEqual([bond.order for bond in model.bonds], [2, 2])
        self.assertNotEqual(points[0][3], points[1][3])

    def test_invalid_bond_is_rejected(self):
        model = MoleculeModel((Atom('C', 0, 0, 0, 0),), (Bond(0, 1),))
        with self.assertRaises(ValueError):
            model.validate()

    def test_duplicate_bonds_rejected_and_bond_valences_count_order(self):
        atoms=(Atom('C',0,0,0,0),Atom('O',1.2,0,0,1))
        with self.assertRaises(ValueError):
            MoleculeModel(atoms,(Bond(0,1),Bond(1,0))).validate()
        self.assertEqual(MoleculeModel(atoms,(Bond(0,1,2),)).bond_valences(),{0:2,1:2})

    def test_legacy_entry_can_apply_explicit_chemistry_gate_without_inference(self):
        carbon_dioxide=MoleculeModel(
            (Atom('O',-1.16,0,0,0),Atom('C',0,0,0,1),Atom('O',1.16,0,0,2)),
            (Bond(0,1,2),Bond(1,2,2)), 'CO2')
        carbon_dioxide.validate(chemistry='organic')
        invalid=MoleculeModel((Atom('C',0,0,0,0),Atom('F',1.4,0,0,1)),
                              (Bond(0,1,2),), 'invalid C=F')
        with self.assertRaises(ValueError): invalid.validate(chemistry='organic')

    def test_triple_bond_draws_three_separate_native_bond_axes(self):
        from pptx_primitives import Canvas
        from molecules import draw_ball_stick
        canvas=Canvas()
        model=MoleculeModel((Atom('N',-1,0,0,0),Atom('N',1,0,0,1)),(Bond(0,1,3),))
        draw_ball_stick(canvas,model)
        axes=[s for s in canvas.slide.shapes if s.name.endswith(('order 0','order 1','order 2'))]
        self.assertEqual(len(axes),3)
