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


def test_coordination_bridges_notation_and_stereochemistry_are_explicit():
    p = pages()[3]
    p["entries"] = [
        {
            "geometry": "square_planar",
            "centre": "Pd",
            "ligands": [
                {"label": "Cl", "notation": "κ"},
                "Cl",
                "NH3",
                "NH3",
            ],
            "charge": 0,
            "stereochemistry": "cis",
        },
        {
            "geometry": "square_planar",
            "centre": "Pd",
            "ligands": ["Cl", "NH3", "Cl", "NH3"],
            "charge": 0,
            "stereochemistry": "trans",
        },
    ]
    p["bridges"] = [{"a": [0, 0], "b": [1, 0], "label": "μ-Cl"}]
    group = render_biomolecules(Canvas(800, 450), p, STYLES["journal"])[-1]
    names = [s.name for s in group.shapes]
    assert "Bridge 1" in names
    assert "Bridge 1 label" in names
    assert any("μ-Cl" in s.text for s in group.shapes if hasattr(s, "text"))
    with pytest.raises(ValueError, match="cis, trans"):
        bad = {**p, "entries": [{**p["entries"][0], "stereochemistry": "facial"}, p["entries"][1]]}
        render_biomolecules(Canvas(800, 450), bad, STYLES["journal"])
    with pytest.raises(ValueError, match="Bridge endpoints"):
        bad = {**p, "bridges": [{"a": [0, 9], "b": [1, 0], "label": "μ-Cl"}]}
        render_biomolecules(Canvas(800, 450), bad, STYLES["journal"])


COORDINATION = ROOT / "examples/coordination-bridges.json"


def coordination():
    return json.loads(COORDINATION.read_text(encoding="utf-8"))["pages"]


@pytest.mark.parametrize("query", [
    "帮我画一个 μ-Cl 桥联的双核钯配合物",
    "绘制 cis/trans 配位化合物",
    "画个 fac/mer 八面体配合物示意图",
    "draw a coordination diagram with bridging ligands",
])
def test_native_coordination_discovery(query):
    from task_router import route

    assert route(query)["route"] == "coordination_diagram"
    assert route("只检查配位几何")["route"] == "style_audit"
    assert route("根据 CIF 绘制三维配位几何")["route"] != "coordination_diagram"


def test_coordination_native_route_and_geometry(tmp_path):
    from organic_biomolecules import verify_coordination
    from scientific_ppt import run_request

    path = tmp_path / "native.pptx"
    result = run_request("绘制桥联配体和配位几何示意图", sources=[COORDINATION], destination=path)
    assert result["metadata"]["route"] == "coordination_diagram"
    assert result["status"] == "succeeded"
    with ZipFile(path) as z:
        assert not any(n.startswith(("ppt/embeddings/", "ppt/media/")) for n in z.namelist())
    deck = Presentation(path)
    assert [len(s._element.xpath(".//p:grpSp")) for s in deck.slides] == [3, 2, 2]
    first, planar, octa = deck.slides
    left, right, bridge = list(first.shapes)[1:4]
    line, label = bridge.shapes
    assert line._element.xpath(".//a:prstDash[@val='dash']")
    assert label.text == "μ-pyz" and label.top + label.height < line.top
    assert any(getattr(s, "text", "") == "κ N" for s in left.shapes)
    assert any(getattr(s, "text", "") == "κ N′" for s in right.shapes)
    for slide, stereo in ((planar, ["cis", "trans"]), (octa, ["fac", "mer"])):
        assert [s.shapes[-1].text.split()[-1] for s in slide.shapes if hasattr(s, "shapes")] == stereo
    original = path.read_bytes()
    assert run_request("绘制桥联配体", sources=[COORDINATION], destination=path)["status"] != "succeeded"
    assert path.read_bytes() == original
    stale = coordination()
    stale[0]["bridges"][0]["b"] = [1, 0]
    with pytest.raises(ValueError, match="endpoints changed"):
        verify_coordination(path, stale)
    label.text = "changed"
    edited = tmp_path / "changed.pptx"
    deck.save(edited)
    with pytest.raises(ValueError, match="line or label"):
        verify_coordination(edited, coordination())


@pytest.mark.parametrize("page_index,wrong", [(1, "trans"), (1, "fac"), (2, "mer")])
def test_stereo_incompatible_with_slots(page_index, wrong):
    page = coordination()[page_index]
    page["entries"][0]["stereochemistry"] = wrong
    with pytest.raises(ValueError, match="Stereochemistry"):
        render_biomolecules(Canvas(800, 450), page, STYLES["journal"])


@pytest.mark.parametrize("bad", [None, {}, [{"a": [0, 1], "b": [0, 3], "label": "μ"}],
                                 [{"a": [False, 1], "b": [1, 3], "label": "μ"}]])
def test_invalid_bridges(bad):
    page = coordination()[0]
    page["bridges"] = bad
    with pytest.raises(ValueError):
        render_biomolecules(Canvas(800, 450), page, STYLES["journal"])


def test_notation_and_reverse_duplicate():
    page = coordination()[0]
    # Replacing one of the two chlorides removes the basis for the trans label.
    del page["entries"][0]["stereochemistry"]
    page["entries"][0]["ligands"][0] = {"label": "L", "notation": "η^{2}"}
    left, _, _ = render_biomolecules(Canvas(800, 450), page, STYLES["journal"])
    assert left._element.xpath(".//a:rPr[@baseline='30000']")
    page["bridges"].append({"a": [1, 3], "b": [0, 1], "label": "μ-pyz"})
    with pytest.raises(ValueError, match="Duplicate"):
        render_biomolecules(Canvas(800, 450), page, STYLES["journal"])


@pytest.mark.parametrize(("kind","labels","stereo"), [
    ("square_planar", ["Cl"]*4, "cis"),
    ("square_planar", ["NH_{3}", "NH_{3}", "H_{3}N", "H_{3}N"], "cis"),
    ("octahedral", ["Cl"]*6, "fac"),
    ("octahedral", ["Cl"]*5+["Br"], "mer"),
])
def test_inapplicable_stereo_rejected(kind, labels, stereo):
    page = coordination()[1]
    page["entries"] = [{"geometry":kind, "centre":"M", "charge":0,
                        "ligands":labels, "stereochemistry":stereo}]
    with pytest.raises(ValueError, match="identifiable repeated ligand"):
        render_biomolecules(Canvas(800,450), page, STYLES["journal"])


def test_verify_uses_visible_coordination_contents_and_bridge_positions(tmp_path):
    from organic_biomolecules import verify_coordination
    from scientific_ppt import run_request
    from pptx.util import Mm
    config = coordination()
    path = tmp_path / "original.pptx"
    assert run_request("绘制桥联配体和配位几何示意图", sources=[COORDINATION],
                       destination=path)["status"] == "succeeded"
    assert verify_coordination(path, config) == [3,2,2]
    for index, change in enumerate(("ligand", "caption", "path_offset", "group_offset", "site_offset", "subscript")):
        deck = Presentation(path)
        groups = [g for g in deck.slides[0].shapes if hasattr(g, "shapes")]
        left = {s.name: s for s in groups[0].shapes}
        if change == "ligand":
            left["Site 1 ligand"].text = "Br"
        elif change == "caption":
            left["Geometry"].text = "Square planar · cis"
        elif change == "subscript":
            script = left["Site 4 ligand"]._element.xpath(".//a:rPr[@baseline]")[0]
            script.set("baseline", "0")
        elif change == "site_offset":
            left["Site 2 ligand"].left += Mm(8)
        elif change == "group_offset":
            groups[-1].left += Mm(8)
        else:
            groups[-1].shapes[0].left += Mm(45)
        edited = tmp_path / f"control-{index}.pptx"; deck.save(edited)
        with pytest.raises(ValueError):
            verify_coordination(edited, config)
