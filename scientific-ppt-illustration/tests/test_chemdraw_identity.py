# SPDX-License-Identifier: MIT
import sys
from pathlib import Path

import pytest
from rdkit import Chem
from rdkit.Chem.rdDepictor import Compute2DCoords

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_chemdraw import verify_expected
from chemdraw_identity import evidence
from chemdraw_measure import describe


def drawing(smiles, coords=None):
    m = Chem.MolFromSmiles(smiles)
    Compute2DCoords(m)
    if coords:
        for i, (x, y) in enumerate(coords):
            m.GetConformer().SetAtomPosition(i, (x, y, 0))
    data = Chem.MolToCDXMLBlock(m, Chem.CDXMLFormat.CDX)
    row, _ = describe(data)
    return row


def check(row, s, **other):
    assert verify_expected({"1/m": row}, {"1/m": {"smiles": s, **other}}) == []


def test_counterions_and_coordination():
    row = drawing("N->[Cu+2]<-N.[Cl-].[Cl-]")
    check(row, "[Cl-].N->[Cu+2]<-N.[Cl-]")
    proof = evidence(row)
    assert proof["charge"] == 0 and proof["components"] == 3
    (metal,) = proof["centers"]
    assert metal["formal_charge"] == 2
    assert [(n["element"], n["type"]) for n in metal["links"]] == [("N", "donor")] * 2
    for spec in [
        "N[Cu+2]N.[Cl-].[Cl-]",
        "N->[Cu+2]<-N.[Cl-]",
        "N->[Ni+2]<-N.[Cl-].[Cl-]",
    ]:
        with pytest.raises(ValueError, match="structure mismatch"):
            check(row, spec)


def test_projected_opposites():
    s = "N->[Pt+2](<-N)(<-[Cl-])<-[Cl-]"
    trans = [(0, 1), (0, 0), (0, -1), (1, 0), (-1, 0)]
    cis = [(0, 1), (0, 0), (1, 0), (0, -1), (-1, 0)]
    row = drawing(s, trans)
    check(row, s, opposites=["Pt:N-N", "Pt:Cl-Cl"])
    assert evidence(row)["review"]
    with pytest.raises(ValueError, match="projected ligand"):
        check(drawing(s, cis), s, opposites=["Pt:N-N", "Pt:Cl-Cl"])
    check(drawing(s, cis), s, opposites=["Pt:Cl-N"] * 2)


@pytest.mark.parametrize(
    ("s", "wrong", "cip"),
    [
        ("F/C=C/F", r"F/C=C\F", "E"),
        ("F[C@H](Cl)Br", "F[C@@H](Cl)Br", "R"),
        ("O=C(O)/C=N/O", "O=C(O)C=NO", "E"),
    ],
)
def test_stereo(s, wrong, cip):
    row = drawing(s)
    check(row, s, require_stereo=True)
    assert evidence(row)["stereo"][0]["CIP"] == cip
    with pytest.raises(ValueError, match="stereochemistry"):
        check(row, wrong)


def test_unassigned_and_isotope():
    row = {"smiles": "FC(Cl)Br"}
    assert evidence(row)["review"]
    with pytest.raises(ValueError, match="unspecified stereo"):
        check(row, "FC(Cl)Br", require_stereo=True)
    with pytest.raises(ValueError, match="isotopes"):
        check(drawing("[13CH3]CO"), "CCO")
    check({"smiles": "[CH3:2][OH:1]"}, "CO")
    with pytest.raises(ValueError):
        check({"smiles": "CO"}, "CO trivial name")
    with pytest.raises(ValueError):
        check({"smiles": "C*"}, "C*")
