import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from ball_stick_scene import AtomDisplay, BallStickCamera, prepare_ball_stick
from structure_chemistry import StructureChemistryError, validate_structure
from structure_data import parse_xyz


def structure(rows, bonds):
    text = f"{len(rows)}\nexplicit structure\n" + "".join(
        f"{element} {x} {y} {z}\n" for element, x, y, z in rows
    )
    return parse_xyz(
        text,
        bonds={"schema": "structure-bonds-v1", "index_base": 1, "bonds": [
            {"a": a, "b": b, "order": order} for a, b, order in bonds
        ]},
        length_unit="angstrom",
    )


def test_explicit_carbonyl_arene_fragment_is_valid():
    rows = [
        ("O", 0, 0, 0), ("C", 1.2, 0, 0), ("C", 2.6, 0, 0),
        ("H", 3.2, 0, 0), ("C", 3.3, 1.2, 0), ("H", 4.0, 1.7, 0),
    ]
    data = structure(rows, [(1, 2, 2), (2, 3, 1), (3, 4, 1), (3, 5, 2), (5, 6, 1)])
    report = validate_structure(data, mode="organic", require_connected=True)
    assert report.valid
    assert report.formula == "C3H2O"
    assert report.rdkit_sanitized is True


def test_overvalent_carbon_is_rejected_by_organic_gate():
    data = structure(
        [("C", 0, 0, 0), ("H", 1, 0, 0), ("H", -1, 0, 0), ("H", 0, 1, 0), ("H", 0, -1, 0), ("H", 0, 0, 1)],
        [(1, 2, 1), (1, 3, 1), (1, 4, 1), (1, 5, 1), (1, 6, 1)],
    )
    report = validate_structure(data, mode="organic")
    assert not report.valid
    assert any("exceeds allowed 4" in issue for issue in report.issues)
    with pytest.raises(StructureChemistryError):
        prepare_ball_stick(
            data,
            BallStickCamera(origin=(200, 200), scale=100),
            tuple(AtomDisplay(atom.index, .12) for atom in data.atoms),
            chemistry="organic",
        )


def test_periodic_mode_allows_disconnected_sites_without_organic_valence_gate():
    data = structure([("Na", 0, 0, 0), ("Cl", 3, 0, 0)], [])
    report = validate_structure(data, mode="periodic")
    assert report.valid
    assert report.components == 2
