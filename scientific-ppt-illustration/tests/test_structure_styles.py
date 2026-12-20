import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from ball_stick_scene import BallStickCamera
from structure_data import parse_xyz
from structure_styles import atom_display_radius, atom_displays, available_styles, bond_display_radius, prepare_ball_stick, style


def water():
    return parse_xyz(
        "3\nwater\nO 0 0 0\nH 0.8 0.6 0\nH -0.8 0.6 0\n",
        bonds={"schema": "structure-bonds-v1", "index_base": 1,
               "bonds": [{"a": 1, "b": 2, "order": 1}, {"a": 1, "b": 3, "order": 1}]},
        length_unit="angstrom",
    )


def test_registered_style_families_have_explicit_atom_displays():
    data = water()
    for name in available_styles():
        spec = style(name)
        if spec.kind == "ball_stick":
            displays = atom_displays(data, name)
            assert len(displays) == 3
            assert all(len(d.color) == 6 for d in displays)
            assert all(d.radius > 0 for d in displays)
    assert "coordination_polyhedra" in available_styles()


@pytest.mark.parametrize("name", ("vesta", "jmol", "cpk", "chem3d", "licorice", "spacefill", "soft_light"))
def test_named_ball_stick_styles_prepare_without_geometry_mutation(name):
    plan = prepare_ball_stick(water(), BallStickCamera(origin=(250, 180), scale=100), name)
    assert plan.structure.name == "water"
    assert plan.options.bond_width == pytest.approx(style(name).bond_width)


def test_polyhedra_style_requires_explicit_polyhedron_geometry():
    with pytest.raises(ValueError, match="explicit polyhedron scene"):
        prepare_ball_stick(water(), BallStickCamera(), "coordination_polyhedra")


def test_spacefill_uses_full_van_der_waals_radii():
    assert atom_display_radius("C", "vesta", model="spacefill") == pytest.approx(1.70)
    assert atom_display_radius("O", "vesta", model="spacefill") == pytest.approx(1.52)
    assert atom_display_radius("H", "vesta", model="spacefill") == pytest.approx(1.20)


def test_native_and_rendered_share_bond_radius():
    assert bond_display_radius("vesta") == pytest.approx(style("vesta").bond_width)
    assert bond_display_radius("vesta", model="licorice") == pytest.approx(style("vesta").bond_width * .54)

