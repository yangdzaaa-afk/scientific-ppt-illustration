# SPDX-License-Identifier: MIT
"""Check molecular identity, stoichiometry and isolated edits on generated schemes."""

import json
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from chemdraw_ole import prepare_chemdraw
from chemdraw_update import substitute
from check_chemdraw import inspect_presentation
from native_scripts import count_scripts
from origin_package import xml
from reaction_plate import equivalents, ketyl_products
from visual_scenes import run

Chem = pytest.importorskip("rdkit.Chem")
pytestmark = pytest.mark.skipif(
    not getattr(Chem, "HasChemDrawCDXSupport", lambda: False)(),
    reason="Needs RDKit with CDX support",
)


def path():
    return {
        "diagram": "ketyl_branch",
        "source": "Example for connectivity checks",
        "substrate": {"name": "Furfural", "smiles": "O=Cc1ccco1"},
        "ketyl": {"name": "Ketyl", "smiles": "O[CH]c1ccco1"},
        "alcohol": {"name": "Alcohol", "smiles": "OCc1ccco1"},
        "dimer": {"name": "Dimer", "smiles": "OC(c1ccco1)C(O)c1ccco1"},
        "note": "Stereochemistry unspecified.",
    }


def test_radical_branch_preserves_atom_identity_and_skeletal_connections():
    spec = path()
    assert ketyl_products(spec) == 1
    # Structural isomers of identical elemental composition do not qualify.
    with pytest.raises(ValueError, match="ketyl structure"):
        ketyl_products(spec | {"ketyl": {"smiles": "[O]Cc1ccco1"}})
    with pytest.raises(ValueError, match="dimer structure"):
        ketyl_products(spec | {"dimer": {"smiles": "OCC(O)(c1ccco1)c1ccco1"}})
    with pytest.raises(ValueError, match="radical electron"):
        ketyl_products(spec | {"ketyl": spec["alcohol"]})
    # A two-site diradical is drawable but cannot be substituted for a ketyl.
    assert [i for i, _, _ in prepare_chemdraw("[CH2][CH2]").radicals] == [0, 1]
    with pytest.raises(ValueError, match="radical electron"):
        ketyl_products(spec | {"ketyl": {"smiles": "[CH2][CH2]"}})
    with pytest.raises(ValueError, match="one unpaired"):
        prepare_chemdraw("[C]C")


def test_net_products_reject_atom_charge_and_isotope_mismatches():
    s = path()
    feed = s["substrate"] | {"symbol": "FF"}
    product = s["dimer"] | {"reactants": 2, "protons": 2, "electrons": 2}
    assert equivalents(feed, product) == ("2FF + 2H^{+} + 2e^{−}", "")
    furan = {
        "name": "2-MF",
        "smiles": "Cc1ccco1",
        "protons": 4,
        "electrons": 4,
        "water": 1,
    }
    assert equivalents(feed, furan)[1] == "H_{2}O"
    for bad in (
        {"electrons": 3},
        {"protons": 2},
        {"water": 0},
        {"smiles": "[13CH3]c1ccco1"},
    ):
        with pytest.raises(ValueError, match="balance"):
            equivalents(feed, furan | bad)


def test_cdx_preserves_the_radical_and_its_independent_preview(tmp_path):
    recipe = tmp_path / "scene.json"
    recipe.write_text(json.dumps({"slides": [path()]}), encoding="utf8")
    pptx = run(recipe, tmp_path / "diagram")
    rows = inspect_presentation(pptx, edited=True, metrics=True)
    assert len(rows) == 5
    first, second = rows["1/Ketyl A"], rows["1/Ketyl B"]
    assert first["smiles"] == second["smiles"] == path()["ketyl"]["smiles"]
    assert first["preview_sha256"] != rows["1/Alcohol product"]["preview_sha256"]
    assert all(abs(r["display"]["bond_pt"] - 30) < 0.01 for r in rows.values())
    with ZipFile(pptx) as z:
        assert not count_scripts(xml(z, "ppt/slides/slide1.xml"))
    out = tmp_path / "one-object.pptx"
    substitute(
        pptx, "1/Ketyl A", path()["alcohol"]["smiles"], out, match=first["smiles"]
    )
    after = inspect_presentation(out, edited=True, metrics=True)
    assert after["1/Ketyl B"] == second
    assert after["1/Ketyl A"]["smiles"] == path()["alcohol"]["smiles"]
