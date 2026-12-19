# SPDX-License-Identifier: MIT
"""Mechanism semantics, article geometry, and local PowerPoint updates."""

from collections import Counter
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import numpy as np
from pptx import Presentation
from pptx.util import Pt
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
Chem = pytest.importorskip("rdkit.Chem")
pytest.importorskip("olefile")
pytestmark = pytest.mark.skipif(
    not getattr(Chem, "HasChemDrawCDXSupport", lambda: False)(),
    reason="requires CDX writer",
)

from chemdraw_ole import shared, STYLES, inspect_storage
from organic_electrons import resolve_page
from organic_links import KEY, relink
from organic_synthesis import build
from edit_native import _identity, _metadata
from check_chemdraw import inspect_presentation


def example():
    return json.loads((ROOT / "examples/electrons.json").read_text(encoding="utf-8"))


def bindings(page):
    return [
        v[KEY]
        for shape in page.shapes
        if KEY in (v := _metadata(_identity(shape._element)))
    ]


@pytest.mark.parametrize(
    "s,i",
    [
        ("C[O-]", 1),
        ("[18O-]CC", 0),
        ("C[N-]C", 1),
        ("C[S-]", 1),
        ("[Cl-]", 0),
        ("[F-]", 0),
        ("[Br-]", 0),
        ("[C-]#N", 0),
        ("[OH-]", 0),
    ],
)
def test_negative_donors_are_not_double_drawn(s, i):
    page = example()["pages"][0]
    step = page["steps"][0]
    x = step["reactants"][0]
    x.update(smiles=s, sites=[dict(kind="pair", atom=i, id="old")])
    step["arrows"][0]["from"] = {"mol": x["id"], "site": "old"}
    compiled = resolve_page(page)["steps"][0]
    item = compiled["reactants"][0]
    assert x["sites"] and not item["sites"] and item["circled"] == [i]
    assert compiled["arrows"][0]["from"] == dict(mol=x["id"], charge=i)
    d = shared(s, scheme=STYLES["mechanism"], circled=[i])
    normal = shared(s, scheme=STYLES["mechanism"])
    assert d.emf != normal.emf and d.storage == normal.storage
    assert inspect_storage(d.storage)["smiles"] == Chem.MolToSmiles(
        Chem.MolFromSmiles(s)
    )
    ((index, x, y, r),) = d.charges
    assert index == i and r <= x <= d.width - r and r <= y <= d.height - r


def test_select_participating_pair_only_and_respect_bond():
    raw = example()["pages"][0]
    a, b = resolve_page(raw)["steps"]
    assert a["arrows"][0]["from"] == {"mol": "methoxide", "charge": 1}
    assert b["arrows"][0]["from"] == {"mol": "methanol", "site": "donor-1"}
    assert len(b["reactants"][0]["sites"]) == 1
    assert b["arrows"][1]["from"]["pi"] == [0, 1]
    assert not b["reactants"][1].get("sites")
    assert (
        resolve_page(raw, "detailed")["steps"][0]["reactants"][0]["sites"][0]["kind"]
        == "pair"
    )
    item = a["reactants"][0]
    item.update(smiles="[BH4-]", hydrogens=[0])
    a["arrows"][0]["from"] = {"mol": item["id"], "sigma": [0, 1]}
    step = resolve_page(dict(kind="mechanism", steps=[a]))["steps"][0]
    assert step["arrows"][0]["from"]["sigma"] == [0, 1]
    for sym in ["N", "O", "S"]:
        d = shared(sym, scheme=STYLES["mechanism"])
        assert inspect_storage(d.storage)["smiles"] == sym and not d.charges
        item = {"id": "x", "smiles": sym}
        ref = {"mol": "x", "atom": 0}
        single = resolve_page(
            dict(
                kind="mechanism",
                steps=[dict(reactants=[item], products=[], arrows=[{"from": ref}])],
            )
        )["steps"][0]
        assert single["reactants"][0]["sites"][0]["kind"] == "pair"
    p = example()["pages"][3]
    a = p["steps"][1]["arrows"][0]
    a["from"] = ["A", 4]
    assert resolve_page(p)["steps"][1]["arrows"][0]["from"] == {
        "mol": "A",
        "electron": 4,
    }


@pytest.mark.parametrize(
    "issue", ["duplicate", "radical", "empty", "fakepair", "bond", "product", "charge"]
)
def test_invalid_sources_do_not_publish(tmp_path, issue):
    cfg = example()
    p = cfg["pages"][0]
    a = p["steps"][0]
    donor = a["reactants"][0]
    first = a["arrows"][0]
    if issue == "duplicate":
        a["arrows"].append(first.copy())
    if issue == "radical":
        first["from"] = dict(mol="methoxide", electron=1)
    if issue == "empty":
        donor["sites"] = [dict(kind="vacant", atom=1, id="v")]
        first["from"] = dict(mol="methoxide", site="v")
    if issue == "fakepair":
        first["from"] = dict(mol="methoxide", donor=0)
    if issue == "bond":
        first["from"] = dict(mol="methoxide", pi=[0, 1])
    if issue == "product":
        first["to"] = {"forming": [["methoxide", 0], ["methoxide", 1]]}
    if issue == "charge":
        first["from"] = dict(mol="methoxide", charge=0)
    out = tmp_path / "refused.pptx"
    with pytest.raises(ValueError):
        build({"pages": [p]}, out)
    assert not out.exists()


def test_explicit_h_and_transition_state_subset(tmp_path):
    p = example()["pages"][5]
    p["steps"][0]["transition_state"] = ["base", "acid"]
    out = tmp_path / "ts.pptx"
    build(dict(style="mechanism", pages=[p]), out)
    deck = Presentation(out)
    info = bindings(deck.slides[0])
    acid = info[1]["records"][1]
    assert len(acid["points"]) == 5 and acid["hydrogens"] == [3]
    assert info[1]["arrows"][1]["from"]["sigma"] == [3, 4]
    assert (
        inspect_presentation(out, edited=True)["1/Step 2 / acid"]["smiles"] == "CC(=O)O"
    )
    shapes = list(deck.slides[0].shapes)
    right = next(s.left for s in shapes if s.name.endswith("TS -1"))
    assert right < next(s.left for s in shapes if s.name == "Step 1 / acidB")
    for s, i in [("C[C@@H](F)Cl", 1), ("N[C@@H](C)C(=O)O", 1), ("O", 0)]:
        d = shared(s, scheme=STYLES["journal"], hydrogens=[i])
        assert d.smiles == Chem.MolToSmiles(Chem.MolFromSmiles(s))
        assert np.linalg.norm(np.array(d.atoms[i]) - d.atoms[-1]) == pytest.approx(
            d.bond, rel=0.01
        )


def test_move_preserves_other_pages_user_edits_and_cdx(tmp_path):
    cfg = example()
    cfg["pages"] = cfg["pages"][:2]
    base, moved, fixed = [tmp_path / (s + ".pptx") for s in ("start", "moved", "fixed")]
    build(cfg, base)
    doc = Presentation(base)
    shapes = {s.name: s for s in doc.slides[0].shapes}
    shapes["Step 1 / methoxide"].left -= Pt(18)
    shapes["Electron flow 2.1"].left += Pt(2)
    user_left = shapes["Electron flow 2.1"].left
    doc.save(moved)
    report = relink(moved, fixed, slide=1)
    assert report["updated"] == 1 and report["shapes"] >= 1
    new = Presentation(fixed)
    after = {s.name: s for s in new.slides[0].shapes}
    assert after["Electron flow 2.1"].left == user_left
    assert after["Electron flow 1.1"].left != shapes["Electron flow 1.1"].left
    with ZipFile(moved) as a, ZipFile(fixed) as b:
        assert {k for k in a.namelist() if a.read(k) != b.read(k)} <= {
            "ppt/slides/slide1.xml",
            "docProps/core.xml",
        }
    assert relink(fixed, tmp_path / "repeat.pptx")["updated"] == 0
    shapes["Step 1 / methoxide"].width += Pt(2)
    doc.save(moved)
    with pytest.raises(ValueError, match="translation"):
        relink(moved, tmp_path / "refuse.pptx")


def test_dense_groups_keep_scale_and_paginate(tmp_path):
    page = dict(
        kind="plate",
        title="Scope",
        group_by="series",
        core="c1ccccc1",
        emphasis="changes",
        metrics=["ee", "dr"],
        entries=[
            dict(
                id=str(i),
                series=str(i // 8),
                smiles=["Clc1ccccc1", "CCOc1ccccc1"][i % 2],
                ee="94%",
                dr="3:1",
            )
            for i in range(24)
        ],
    )
    cfg = dict(style="nature", print_mm=[89, 115], pages=[page])
    file = tmp_path / "scope.pptx"
    out = build(cfg, file)
    assert out["slides"] > 1 and out["molecules"] == 24
    deck = Presentation(file)
    assert deck.slide_width.mm == pytest.approx(89, abs=0.001)
    for row in inspect_presentation(file, metrics=True).values():
        assert row["display"]["bond_pt"] == pytest.approx(10.8, abs=0.002)
    assert all(
        bindings(p) == [] and any(s.name.startswith("Section") for s in p.shapes)
        for p in deck.slides
    )


def test_long_route_fold(tmp_path):
    # Pure layout exercise, without experimental claims.
    p = dict(
        kind="route",
        title="Geometry",
        nodes=[
            dict(
                id=str(j),
                smiles=["CCOC", "CC(=O)N", "c1ccccc1", "O=C1CCO1"][j % 4],
                label=str(j),
            )
            for j in range(25)
        ],
        edges=[
            dict(source=str(j), target=str(j + 1), conditions="step " + str(j + 1))
            for j in range(24)
        ],
    )
    output = tmp_path / "long.pptx"
    result = build(dict(size=[970, 650], pages=[p]), output)
    assert result["slides"] == 1
    deck = Presentation(output)
    density = Counter(
        round((s.top + s.height / 2) / 12700)
        for s in deck.slides[0].shapes
        if s._element.xpath(".//p:oleObj")
    )
    assert sorted(density.values()) == [6, 6, 6, 7]
    assert (
        sum(s.name.endswith("/ arrow") for pg in deck.slides for s in pg.shapes) == 24
    )
