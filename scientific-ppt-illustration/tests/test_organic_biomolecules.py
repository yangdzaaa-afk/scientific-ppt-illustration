# SPDX-License-Identifier: MIT
import json
import sys
from itertools import product
from pathlib import Path
from zipfile import ZipFile

import pytest
from pptx import Presentation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from organic_biomolecules import (
    SNFG,
    aldose,
    glycan_tree,
    peptide_links,
    render_biomolecules,
)
from organic_synthesis import STYLES
from pptx_primitives import Canvas, U


def pages():
    return json.loads(
        (ROOT / "examples" / "biomolecules.json").read_text(encoding="utf-8")
    )["pages"]


@pytest.mark.parametrize("style", ["journal", "illustration"])
def test_editable_gallery(tmp_path, style):
    c = Canvas(800, 450, portable=True)
    for i, page in enumerate(pages()):
        if i:
            c.slide = c.presentation.slides.add_slide(c.presentation.slide_layouts[6])
        gs = render_biomolecules(c, page, STYLES[style])
        assert len(gs) == 3
        for g in gs:
            assert 0 <= g.left and g.left + g.width <= 800 * U
            assert 45 * U < g.top and g.top + g.height < 400 * U
    out = tmp_path / "biomolecules.pptx"
    c.save(out)
    with ZipFile(out) as z:
        assert not any(
            n.startswith(("ppt/media/", "ppt/embeddings/")) for n in z.namelist()
        )
    deck = Presentation(out)
    assert len(deck.slides) == 4
    for slide, page in zip(deck.slides, pages(), strict=True):
        assert page["source"] in slide._element.xml
        assert slide.shapes[0].text_frame.paragraphs[0].runs[0].font.size.pt == 18
    sugar, _, _, coord = deck.slides
    assert sugar._element.xpath(".//a:rPr[@baseline='-25000']")
    assert len(coord._element.xpath(".//a:rPr[@baseline='30000']")) == 2
    assert len([s for s in coord.shapes[3].shapes if s.name.endswith(" away")]) == 14
    assert len([s for s in coord.shapes[3].shapes if s.name.endswith(" toward")]) == 2
    assert coord.shapes[1].shapes[-2].text == "2−"


def test_aldoses_and_face_assignments():
    assert (
        len({aldose(list(row)) for row in product(["left", "right"], repeat=4)}) == 16
    )
    assert aldose(["left", "left", "right", "right"]) == ("D", "manno")
    assert aldose(["left", "right", "right", "left"]) == ("L", "galacto")
    for mirror in (False, True):
        p = pages()[0]
        if mirror:
            p["oh_sides"] = ["left" if s == "right" else "right" for s in p["oh_sides"]]
        _, a, b = render_biomolecules(Canvas(800, 450), p, STYLES["illustration"])
        for g, anomer in [(a, "α"), (b, "β")]:
            assert (
                g.shapes[-1].text == f"{anomer}-{'L' if mirror else 'D'}-glucopyranose"
            )
            for index in range(1, 6):
                s = next(s for s in g.shapes if s.name == f"C{index} substituent")
                p0, p1 = s._element.xpath(".//a:path//a:pt")
                above = int(p1.get("y")) < int(p0.get("y"))
                assert above == (
                    (index in (3, 5) or (index == 1 and anomer == "β")) != mirror
                )
    with pytest.raises(ValueError):
        aldose(["left"] * 3)


def test_snfg_branch_order_and_guards():
    p = pages()[1]
    lanes = glycan_tree(p)
    assert lanes["m6"][1] > lanes["m3"][1]
    assert lanes["n1"][0] == 0 and lanes["g3"][0] == 5
    assert SNFG["Man"] == ("circle", "00A651")
    assert SNFG["GlcNAc"] == ("square", "0072BC")
    assert SNFG["Gal"] == ("circle", "FFD400")
    for extra in [
        ["n2", "n1", "β", 1, 3],
        ["m3", "m", "β", 1, 6],
        ["m3", "m", "α", 2, 3],
        ["m3", "n1", "α", 1, 2],
        ["m3", "m", "?", 1, 3],
    ]:
        with pytest.raises(ValueError):
            glycan_tree({**p, "links": [*p["links"][:2], extra, *p["links"][3:]]})
    with pytest.raises(ValueError, match="cyclic"):
        glycan_tree({**p, "links": [["n2", "m", "β", 1, 4], *p["links"][1:]]})


def test_insulin_precursor_numbering_and_invalid_bridges():
    p = pages()[2]
    off = {"A": 89, "B": 24}
    assert [len(chain) for chain in p["chains"].values()] == [21, 30]
    assert {
        tuple(sorted((off[a] + i, off[b] + j))) for a, i, b, j in peptide_links(p)
    } == {(31, 96), (43, 109), (95, 100)}
    for links in [
        [["A", 0, "B", 7]],
        [["A", 1, "B", 7]],
        [["A", 6, "B", 7], ["A", 6, "A", 11]],
        [["A", 6, "B", 19], ["A", 7, "B", 7]],
    ]:
        with pytest.raises(ValueError):
            peptide_links({**p, "disulfides": links})


def test_indices_clear_same_chain_bridges():
    page = {**pages()[2], "chains": {"A": "CAAAC"}, "disulfides": [["A", 1, "A", 5]]}
    chain, bridges = render_biomolecules(Canvas(800, 450), page, STYLES["journal"])
    indices = [s for s in chain.shapes if s.name == "Residue index"]
    assert len(indices) == 2
    assert all(s.top > bridges.top + bridges.height for s in indices)


def test_geometry_requires_complete_sites():
    p = pages()[3]
    p["entries"][0]["ligands"].pop()
    with pytest.raises(ValueError, match="ordered ligand"):
        render_biomolecules(Canvas(800, 450), p, STYLES["journal"])
