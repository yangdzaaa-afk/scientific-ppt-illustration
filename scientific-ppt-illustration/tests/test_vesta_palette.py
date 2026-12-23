import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from structure_data import parse_xyz
from vesta_palette import atom_displays, colors, load_vesta_palette, periodic_colors


def test_bundled_vesta_palette_contains_all_elements_and_deuterium():
    rows = load_vesta_palette()
    assert len(rows) == 97
    assert rows[0].symbol == "H"
    assert rows[1].symbol == "D"
    assert rows[-1].symbol == "XX"
    assert colors(include_deuterium=False)["C"] == "814929"
    assert colors(include_deuterium=False)["O"] == "FF0300"


def test_local_ini_import_has_same_complete_preset(tmp_path):
    source = ROOT / "assets" / "vesta-elements.json"
    rows = load_vesta_palette()
    lines = [
        f"{row.atomic_number:3d} {row.symbol:>2} {row.radius_1:0.5f} {row.radius_2:0.5f} "
        f"{row.radius_3:0.3f} {row.rgb[0]:0.5f} {row.rgb[1]:0.5f} {row.rgb[2]:0.5f}"
        for row in rows
    ]
    ini = tmp_path / "elements.ini"
    ini.write_text("\n".join(lines) + "\n", encoding="utf-8")
    imported = load_vesta_palette(str(ini))
    assert imported == rows


def test_vesta_preset_builds_explicit_displays_and_periodic_colors():
    structure = parse_xyz(
        "2\nHCl\nH 0 0 0\nCl 1.3 0 0\n",
        bonds={"schema": "structure-bonds-v1", "index_base": 1, "bonds": [{"a": 1, "b": 2, "order": 1}]},
        length_unit="angstrom",
    )
    displays = atom_displays(structure)
    assert [display.color for display in displays] == ["FFCCCC", "32FC03"]
    assert displays[0].radius == pytest.approx(0.46 * 0.28)
    assert periodic_colors(["H", "Cl"]) == {"H": "FFCCCC", "Cl": "32FC03"}


def test_legacy_molecule_drawer_can_select_complete_vesta_style_table():
    from molecules import Atom, MoleculeModel, element_style

    model = MoleculeModel((Atom("Na", 0, 0, 0, 1), Atom("Cl", 1, 0, 0, 2)), ())
    model.validate(preset="vesta")
    styles = element_style("vesta")
    assert len(styles) == 97
    assert styles["Na"][0] == "FADD3D"
    assert styles["Cl"][0] == "32FC03"


def test_semantic_palette_overrides_named_elements_only():
    structure = parse_xyz(
        "2\nCuAg\nCu 0 0 0\nAg 1 0 0\n",
        bonds={"schema": "structure-bonds-v1", "index_base": 1, "bonds": []},
        length_unit="angstrom",
    )
    palette = {
        "schema": "scientific-ppt-semantic-palette-v1",
        "colors": {"Cu": "#00585B", "Ag": "#607A9C"},
        "entities": [{"id": "Cu"}, {"id": "Ag"}],
    }
    displays = atom_displays(structure, semantic_palette=palette)
    assert [item.color for item in displays] == ["00585B", "607A9C"]
    assert periodic_colors(["Cu", "Ag"], semantic_palette=palette) == {
        "Cu": "00585B", "Ag": "607A9C"
    }
