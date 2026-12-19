# SPDX-License-Identifier: MIT
"""Verify chemical identity, native dimensions and page geometry independently."""

from collections import Counter
import json
from io import BytesIO
from pathlib import Path
from struct import unpack
import sys
from zipfile import ZipFile

import numpy as np
from pptx import Presentation
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from chemdraw_measure import describe, records
from chemdraw_ole import STYLES, prepare_chemdraw, shared
from chemdraw_update import substitute
from check_chemdraw import inspect_presentation
from organic_synthesis import build

Chem = pytest.importorskip("rdkit.Chem")
olefile = pytest.importorskip("olefile")
pytestmark = pytest.mark.skipif(
    not getattr(Chem, "HasChemDrawCDXSupport", lambda: False)(),
    reason="needs CDX writer",
)


def contents(storage):
    with olefile.OleFileIO(BytesIO(storage)) as obj:
        return obj.openstream("CONTENTS").read()


@pytest.mark.parametrize("name", list(STYLES))
def test_style_stored_in_native_and_display_units(name):
    style = STYLES[name]
    drawing = prepare_chemdraw("C[C@H](O)C(=O)O", scheme=style)
    data = contents(drawing.storage)
    settings = {k: r for stack, k, r in records(data) if len(stack) == 1}
    assert describe(data)[1]["bond"] == pytest.approx(style.bond_pt, abs=0.001)
    for k, v in [
        (0x803, style.angle),
        (0x805, style.bond_pt),
        (0x806, style.bold_pt),
        (0x807, style.line_pt),
        (0x808, style.margin_pt),
        (0x809, style.hash_pt),
    ]:
        assert unpack("<i", settings[k])[0] / 65536 == pytest.approx(v, abs=0.00002)
    assert unpack("<H", settings[0x804])[0] == 180
    assert unpack("<4H", settings[0x80A])[2] / 20 == style.label_pt
    assert drawing.label / drawing.bond == pytest.approx(
        style.label_pt / style.bond_pt, abs=0.001
    )
    assert style.font.encode() in settings[0x100]


@pytest.mark.parametrize(
    "s",
    [
        "[13CH3]/C=C/F",
        "C/C=C\\F",
        "[Cl-]->[Pt+2](<-N)(<-N)<-[Cl-]",
        "CC(C)(C)[O]",
        "C1CC2CCC1C2",
        "O=C1OC2(CCCCC2)CC1",
        "C1[C@H]2[C@@H](C1)C[C@@H]1C[C@H]2O1",
    ],
)
def test_graph_survives_layout(s):
    drawing = prepare_chemdraw(s, scheme=STYLES["journal"], rotation=30)
    graph = contents(drawing.storage)
    assert describe(graph)[0]["smiles"] == Chem.MolToSmiles(Chem.MolFromSmiles(s))
    if s.endswith("[O]"):
        assert [raw for _, k, raw in records(graph) if k == 0x422] == [b"\x02"]


@pytest.mark.parametrize(
    "s,group",
    [
        ("COc1ccccc1", "OMe"),
        ("CC(=O)Nc1ccccc1", "Ac"),
        ("CC(C)(C)OC(=O)Nc1ccccc1", "Boc"),
        ("CCc1ccccc1", "Me"),
        ("NCCCCCCc1ccccc1", "Ph"),
    ],
)
def test_abbreviations_never_replace_the_embedded_graph(s, group):
    a, b = [
        prepare_chemdraw(s, scheme=STYLES["journal"], abbreviations=names)
        for names in ((), [group])
    ]
    assert a.storage == b.storage and a.emf != b.emf
    assert (
        prepare_chemdraw("[13CH3]Oc1ccccc1", abbreviations=["OMe"]).atoms[0] is not None
    )


def test_common_core_is_placed_at_equal_relative_coordinates():
    aligned = []
    for s in ("CCOc1ccc(C)cc1", "CCOc1ccc(F)cc1", "CCOc1ccc(Cl)cc1"):
        d = shared(s, scheme=STYLES["journal"], core="CCOc1ccccc1")
        pts = np.array([d.atoms[i] for i in d.core])
        aligned.append((pts - pts.mean(axis=0)) / d.bond)
    for match in aligned[1:]:
        assert match == pytest.approx(aligned[0], abs=0.001)


def test_layout_rejects_unknown_core_and_undeclared_bond(tmp_path):
    with pytest.raises(ValueError, match="core"):
        prepare_chemdraw("CCO", core="CN")
    step = {
        "reactants": [{"id": "1", "smiles": "CCO"}],
        "products": [{"id": "2", "smiles": "CC=O"}],
        "label": "test",
        "arrows": [{"from": ["1", 0, 2], "to": ["1", 1]}],
    }
    with pytest.raises(ValueError, match="bond"):
        build(
            {"pages": [{"kind": "mechanism", "steps": [step], "title": "Geometry"}]},
            tmp_path / "invalid.pptx",
        )


def test_local_update_preserves_other_objects_and_scaffold(tmp_path):
    original = tmp_path / "input.pptx"
    output = tmp_path / "out.pptx"
    build(
        {
            "pages": [
                {
                    "title": "Scope",
                    "kind": "scope",
                    "entries": [
                        {"id": "A", "smiles": "Fc1ccc(CCO)cc1", "rotation": 70},
                        {"id": "B", "smiles": "CC(=O)N"},
                    ],
                }
            ]
        },
        original,
    )
    report = substitute(
        original, "1/Compound A", "Clc1ccc(CCO)cc1", output, keep_core=True
    )
    assert report["fit_scale"] == 1
    before, after = [inspect_presentation(f, edited=True) for f in (original, output)]
    assert before["1/Compound B"] == after["1/Compound B"]
    assert "Cl" in after["1/Compound A"]["smiles"]
    points = []
    for p in (original, output):
        with ZipFile(p) as z:
            m = Chem.MolsFromCDXML(contents(z.read("ppt/embeddings/oleObject1.bin")))[0]
        match = m.GetSubstructMatch(Chem.MolFromSmiles("OCCc1ccccc1"))
        xy = m.GetConformer().GetPositions()[list(match)]
        points.append(xy[0] - xy[2])
    assert points[0] == pytest.approx(points[1], abs=0.001)


@pytest.mark.parametrize("key", ["pressure", "mechanism", "independent"])
def test_rebuild_public_deck(tmp_path, key):
    recipe = ROOT.parent / "docs" / "gallery" / f"organic-{key}.json"
    if key == "independent":
        recipe = recipe.parent / "organic-pressure-study" / "independent.json"
    if not recipe.exists():
        pytest.skip("Gallery is outside standalone skill")
    data = json.loads(recipe.read_text(encoding="utf8"))
    path = tmp_path / "deck.pptx"
    result = build(data, path)
    deck = Presentation(path)
    slides = deck.slides
    objects = inspect_presentation(path, edited=True)
    assert len(objects) == result["molecules"]

    def structures(obj):
        if isinstance(obj, dict):
            if "smiles" in obj:
                yield Chem.MolToSmiles(Chem.MolFromSmiles(obj["smiles"]))
            for child in obj.values():
                yield from structures(child)
        elif isinstance(obj, list):
            for child in obj:
                yield from structures(child)

    # Include repeated intermediates and both radical fragments.
    assert Counter(structures(data)) == Counter(v["smiles"] for v in objects.values())
    if key == "mechanism":
        assert (
            sum(len(slide._element.xpath(".//a:cubicBezTo")) for slide in slides) >= 10
        )
        assert result["molecules"] == 15
        assert objects["1/Step 2 / chloride"]["smiles"] == "[Cl-]"
    else:
        from rdkit.Chem.rdMolDescriptors import CalcMolFormula

        assert len(objects) == (53 if key == "pressure" else 5)
        for slide_number, panel in enumerate(data["pages"], 1):
            for rank, page in enumerate(panel.get("panels", [panel]), 1):
                for item in page.get("entries", page.get("nodes")):
                    prefix = f"Panel {rank} / " if "panels" in panel else ""
                    obj = objects[f"{slide_number}/{prefix}Compound {item['id']}"]
                    mol = Chem.MolFromSmiles(obj["smiles"])
                    assert Chem.MolToInchiKey(mol) == item["inchi_key"]
                    assert CalcMolFormula(mol) == item["formula"]
    if key == "independent":
        # Two collinear single bonds hide an unlabelled methylene in a macrocycle.
        from chemical_layout import _normalized, _straight_carbons

        with ZipFile(path) as archive:
            for part in archive.namelist():
                if part.startswith("ppt/embeddings/"):
                    cdx = Chem.MolsFromCDXML(contents(archive.read(part)))[0]
                    assert not _straight_carbons(cdx, _normalized(cdx))
    for slide in slides:
        for shape in slide.shapes:
            assert min(shape.left, shape.top) >= 0
            assert shape.width + shape.left <= deck.slide_width
            assert shape.height + shape.top <= deck.slide_height


def test_highlight_is_also_present_in_native_cdx():
    drawing = prepare_chemdraw(
        "COc1ccccc1", scheme=STYLES["mechanism"], highlight=[0, 1, 2]
    )
    rec = list((tag, value) for _, tag, value in records(contents(drawing.storage)))
    assert rec.count((0x301, b"\x04\x00")) == 5
    assert next(value for tag, value in rec if tag == 0x300).endswith(
        bytes.fromhex("a5a53c3c2525")
    )


def test_default_metal_orientation_has_room_for_dative_heads():
    for s in ("N->[Cu+2]<-N", "[Cl-]->[Pt+2](<-N)(<-N)<-[Cl-]"):
        for style in STYLES.values():
            d = prepare_chemdraw(s, scheme=style)
            assert describe(contents(d.storage))[0]["smiles"] == Chem.MolToSmiles(
                Chem.MolFromSmiles(s)
            )
