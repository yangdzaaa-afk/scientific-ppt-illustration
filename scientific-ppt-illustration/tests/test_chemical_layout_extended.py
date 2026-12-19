# SPDX-License-Identifier: MIT
"""Native graph readback and input-indexed vector geometry, without COM."""

import json
import sys
from io import BytesIO
from pathlib import Path

import numpy as np
import olefile
import pytest
from rdkit import Chem

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import chemical_layout as layout
from chemdraw_measure import describe, records
from chemdraw_ole import ACS_DOCUMENT_1996, prepare_chemdraw

pytestmark = pytest.mark.skipif(
    not getattr(Chem, "HasChemDrawCDXSupport", lambda: False)(),
    reason="requires CDX writer",
)


def roundtrip(smiles, **kwargs):
    d = prepare_chemdraw(smiles, scheme=ACS_DOCUMENT_1996, **kwargs)
    with olefile.OleFileIO(BytesIO(d.storage)) as obj:
        data = obj.openstream("CONTENTS").read()
    graph, sizes = describe(data)
    assert graph["smiles"] == Chem.MolToSmiles(Chem.MolFromSmiles(smiles))
    assert sizes["bond"] == pytest.approx(14.4, abs=0.001)
    assert len(d.atoms) == Chem.MolFromSmiles(smiles).GetNumAtoms()
    return d, data


def test_scope_and_stereo():
    config = json.loads((ROOT / "examples/complex-structures.json").read_text())
    for page in config["pages"]:
        for item in page["entries"]:
            d, _ = roundtrip(
                item["smiles"], abbreviations=item.get("abbreviations", ())
            )
            if item["id"] == "A":
                m = Chem.MolFromSmiles(item["smiles"])
                a, b = layout._edges(m)
                xy = np.array(d.atoms) / d.bond
                lengths = np.linalg.norm(xy[a] - xy[b], axis=1)
                assert lengths.max() / lengths.min() < 1.5
            if item["id"] == "E":
                m = Chem.MolFromSmiles(item["smiles"])
                oxygen = np.array(
                    [d.atoms[a.GetIdx()] for a in m.GetAtoms() if a.GetSymbol() == "O"]
                )
                gaps = np.linalg.norm(oxygen[:, None] - oxygen, axis=2)
                np.fill_diagonal(gaps, np.inf)
                assert gaps.min() > 1.5 * d.bond
                assert (
                    Chem.MolToInchiKey(Chem.MolFromSmiles(d.smiles))
                    == "CCAZWUJBLXKBAY-ULZPOIKGSA-N"
                )


@pytest.mark.parametrize(
    "s", ["C" * 129, "C" * 384, "CC(=O)[O-].[Na+]", "[Cl-].C[C@H](O)C[NH3+]", "CCO.O.O"]
)
def test_large_and_disconnected(s):
    d, _ = roundtrip(s)
    m = Chem.MolFromSmiles(s)
    for piece in Chem.GetMolFrags(m):
        if len(piece) == 1:
            xy = np.array(d.atoms)
            assert (
                np.min(
                    np.linalg.norm(np.delete(xy, piece, axis=0) - xy[piece[0]], axis=1)
                )
                > 2 * d.bond
            )


@pytest.mark.parametrize(
    "s,ids",
    [("[O]Cc1ccc(C[O])cc1", [0, 7]), ("[CH2][CH2]", [0, 1]), ("C[O].[O]CC", [1, 2])],
)
def test_radical_centers_follow_input_atom_order(s, ids):
    d, data = roundtrip(s, rotation=30)
    assert [raw for _, k, raw in records(data) if k == 0x422] == [bytes([2])] * 2
    assert [i for i, _, _ in d.radicals] == ids
    for i, x, y in d.radicals:
        distances = np.linalg.norm(np.array(d.atoms) - [x, y], axis=1)
        assert np.argmin(distances) == i
        assert 0 < x < d.width and 0 < y < d.height


def test_local_abbreviation_protection():
    sm = "COc1ccc(OC)cc1"
    original, _ = roundtrip(sm, highlight=[0])
    short, _ = roundtrip(sm, highlight=[0], abbreviations=["OMe"])
    assert short.storage == original.storage
    assert short.atoms[0] and short.atoms[1]
    assert short.atoms[7] is None
    d, _ = roundtrip("[13CH3]Oc1ccc(OC)cc1", abbreviations=["OMe"])
    assert d.atoms[0] and d.atoms[7] is None


def test_cached_candidates_survive_rotation():
    m = Chem.MolFromSmiles("C12C3C4C1C1C2C3C41")
    score, a, _ = layout.candidates(m, "auto", None)[0]
    saved = a.GetConformer().GetPositions()
    layout.rotate(a, 45)
    hits = layout._cached_free.cache_info().hits
    _, b, _ = layout.candidates(m, "auto", None)[0]
    assert layout._cached_free.cache_info().hits == hits + 1
    assert b.GetConformer().GetPositions() == pytest.approx(saved)
    assert score <= layout.candidates(m, "rdkit", None)[0][0]


@pytest.mark.parametrize("s", ["C" * 385, "C.[O]", "[C]CC", "C.C"])
def test_unsupported_spin_or_scale(s):
    with pytest.raises(ValueError):
        prepare_chemdraw(s)


def test_visible_methylene_vertices_in_natural_products():
    recipe = ROOT.parent / "docs/gallery/organic-pressure.json"
    if not recipe.exists():
        pytest.skip("Gallery is outside standalone skill")
    for item in json.loads(recipe.read_text(encoding="utf-8"))["pages"][0]["entries"]:
        d, _ = roundtrip(item["smiles"])
        m = Chem.MolFromSmiles(item["smiles"])
        assert not layout._straight_carbons(m, np.array(d.atoms))


def test_wedge_crossing_interrupts_only_the_plain_bond():
    from xml.etree import ElementTree as ET

    from chemdraw_preview import _bridge_gaps

    mol = Chem.MolFromSmiles("CC.CC")
    mol.GetBondWithIdx(0).SetBondDir(Chem.BondDir.BEGINWEDGE)
    wedge = ET.Element(
        "path",
        {
            "class": "bond-0 atom-0 atom-1",
            "style": "fill:#000000",
            "d": "M 50,0 L 45,100 L 55,100 Z",
        },
    )
    line = ET.Element(
        "path",
        {"class": "bond-1 atom-2 atom-3", "style": "fill:none", "d": "M 0,50 L 100,50"},
    )
    _bridge_gaps(
        [wedge, line], mol, 100, [(50, 0), (50, 100), (0, 50), (100, 50)].__getitem__
    )
    assert wedge.attrib["d"] == "M 50,0 L 45,100 L 55,100 Z"
    assert line.attrib["d"].count("M") == 2
