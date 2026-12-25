# SPDX-License-Identifier: MIT
"""Full sample identities in multi-document revisions."""

import sys
from pathlib import Path

import pytest
from docx import Document
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Mm

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import paper_entities
from edit_native import read_inventory
from entity_source_scanner import scan_file
from material_identity import alias_index, mentions
from paper_entities import identities, match, plan
from scientific_entities import extend_registry, find_entities
from scientific_entity_graph import EntityGraph
from semantic_bindings import plan_bindings
from semantic_palette import contrast_ratio, plan_semantic_palette

SAMPLES = ["Cu&Ag–TiO₂/Ti", "Cu–TiO₂/Ti", "Ag–TiO₂/Ti", "TiO₂/Ti", "Ti", "Cu foil", "Ag foil"]
KEYS = ["Cu&Ag-TiO2/Ti", "Cu-TiO2/Ti", "Ag-TiO2/Ti", "TiO₂/Ti", "Ti", "Cu foil", "Ag foil"]


@pytest.mark.parametrize("names", [
    SAMPLES, ["Cu/Ag", "Cu–Ag", "CuAg", "Ag@Cu", "Cu&Ag", "Ag", "Cu"],
    ["Cu₃Sn", "Cu₆Sn₅", "Cu/Cu₂O", "Pt/C", "Pt₁/CeO₂", "Fe–N–C", "FeN₄"],
    ["NiFe-LDH", "Co₃O₄/NF", "RuO₂–TiO₂", "Cu–Bi", "N-doped carbon", "Cu SA",
     "Ag NPs", "CuO", "Cu₂O", "Ti mesh", "TiO₂−x", "Co", "CO", "Cu(111)"],
    ["0.5 wt% Pt/C", "5 at.% Pt/C", "FeNi (3:1)", "FeNi (1:3)", "TiO₂-400 °C",
     "TiO₂-600°C", "CuAg (CAT-1)", "CuAg (CAT-2)", "α-Fe₂O₃", "β-Fe₂O₃"],
])
def test_distinct_materials(names):
    combined = identities("、".join(names))
    assert len(combined) == len(names)
    for name in names:
        assert len(identities(name)) == 1
        assert identities(name) <= combined


def test_alias_and_component_boundaries():
    assert identities("催化剂Cu & Ag – TiO<sub>2</sub> / Ti") == {KEYS[0]}
    assert identities("Cu&Ag–二氧化钛/钛") == {KEYS[0]}
    assert identities("silver foil, 铜箔") == {"Ag foil", "Cu foil"}
    assert identities("Cu2O (111)") == {"Cu2O(111)"}
    assert not identities("Figure S4: XPS and XANES. Scheme S2. SI. EXAFS.")
    assert not identities("Ag@support")
    assert match(SAMPLES[0], {"Cu": [], "Ag": [], "Ti": [], "TiO₂/Ti": []}) == []
    with pytest.raises(ValueError, match="collision"):
        alias_index({"sample-a": ["CuAg"], "sample-b": ["CuAg"]})
    assert identities("A1", alias_index({KEYS[0]: ["A1"]})) == {KEYS[0]}
    compound = next(mentions(SAMPLES[0]))
    assert compound["elements"] == ["Cu", "Ag", "Ti", "O"]
    assert compound["parts"] == ["Cu", "Ag", "TiO2", "Ti"]
    assert compound["separators"] == ["&", "-", "/"]
    assert next(mentions("电解液 1 M KOH"))["roles"] == ["electrolyte", "solution", "condition", "sample"]
    assert "adsorbate" in next(mentions("*COOH"))["roles"]
    registry = extend_registry({"Co": [], "CO": []})
    assert set(find_entities("CO", registry)) == {"CO"}
    graph = EntityGraph(aliases={"Co": [], "CO": []})
    assert graph.resolve("Co")["entity"] == "Co"


def test_cdxml_and_alias_candidates(tmp_path):
    source = tmp_path / "scheme.cdxml"
    source.write_text('<CDXML><t id="1"><s>Cu&amp;Ag–TiO</s><s>2</s><s>/Ti</s></t></CDXML>', "utf8")
    result = scan_file(source, labels=["Cu", KEYS[0]], include_pending=True)["candidates"]
    assert result[0]["entity"] == KEYS[0] and result[0]["object"]["cdxml_id"] == "1"
    assert result[1]["status"] == "pending" and result[1]["label"] == "Cu"
    palette = plan_semantic_palette({"entities": [{"id": name} for name in [*KEYS, "Ag", "Cu"]]})
    binding = plan_bindings({1: [{"shape_id": 3, "name": SAMPLES[0]}]}, palette)
    assert binding["bindings"][0]["entity"] == KEYS[0]


def _documents(folder):
    main, supporting = Document(), Document()
    p = main.add_paragraph("Figure 1. Cu&Ag–TiO")
    p.add_run("2").font.subscript = True
    p.add_run("/Ti, Cu–TiO₂/Ti, Ag–TiO₂/Ti.")
    supporting.add_paragraph("Figure S3. " + ", ".join(SAMPLES) + ", Ag, Pd.")
    docs = {"main": folder / "main.docx", "SI": folder / "si.docx"}
    main.save(docs["main"])
    supporting.save(docs["SI"])
    return docs


def test_joint_native_binding_and_incremental_palette(tmp_path, monkeypatch):
    docs = _documents(tmp_path)
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    group = slide.shapes.add_group_shape()
    for i, name in enumerate(["Batch A", *SAMPLES[1:]]):
        obj = group.shapes.add_shape(MSO_SHAPE.RECTANGLE, Mm(i * 30), Mm(5), Mm(25), Mm(8))
        obj.name = name
        obj.fill.solid()
        obj.fill.fore_color.rgb = RGBColor.from_string("206040" if i == 0 else "AAAAAA")
    path = tmp_path / "graph.pptx"
    deck.save(path)
    shapes = read_inventory(path, slide=1)["slides"][0]["shapes"]
    records = [
        ("a", "B_Y", ("", "Batch A"), ["#206040"]),
        ("a", "B_Z", (KEYS[1], SAMPLES[2]), ["#EE7070"]),
        ("a", "B_W", (KEYS[1], ""), ["#006600"]),
    ]
    monkeypatch.setattr(paper_entities, "columns", lambda *args: records)
    aliases = {KEYS[0]: ["Batch A"]}
    result = plan(path, 1, {"a": {"origin": "mock"}}, docs, None, shapes, sample_aliases=aliases)
    assert [r["entity"] for r in result["palette_bindings"]] == KEYS
    assert len(result["evidence"][KEYS[0]]) == 2
    assert result["origin_palette"] == {"a": {"B_Y": KEYS[0], "B_W": KEYS[1]}}
    assert result["origin_changes"] == {"a": {"B_W": KEYS[1]}}
    assert result["review"][0]["object"] == ["a", "B_Z"]
    palette = result["palette"]
    assert palette["colors"][KEYS[0]] == "#206040"
    assert len(set(palette["colors"].values())) == len(KEYS)
    added = {"shape_id": 99, "name": "Pd", "fill": {"rgb": "BBBBBB"}, "type": "sp"}
    after = plan(path, 1, {}, docs, palette, [added, *reversed(shapes)], sample_aliases=aliases)
    assert after["palette"]["colors"]["Pd"] == "#BBBBBB"
    for key in KEYS:
        assert after["palette"]["colors"][key] == palette["colors"][key]
        assert after["palette"]["encodings"][key] == palette["encodings"][key]


def test_manual_priority_and_independent_roles(tmp_path, monkeypatch):
    docs = _documents(tmp_path)
    monkeypatch.setattr(paper_entities, "columns", lambda *a: [("p", "B_Y", "Ag")])
    shapes = [{"name": "Ag", "shape_id": i, "type": "sp", "fill": {"rgb": "AAAAAA"},
               "metadata": {"role": role}} for i, role in enumerate(["sample", "phase", "element", "sample"], 1)]
    manual = [{"entity": "Cu foil", "select": {"shape_id": 4}}]
    result = plan(None, 1, {"p": {"origin": "mock"}}, docs, None, shapes,
                  explicit_shapes=manual, explicit_origin={"p": {"B_Y": "Ag foil"}})
    assert not result["origin_palette"]
    assert [r["entity"] for r in result["palette_bindings"]] == ["Ag", "phase:Ag", "element:Ag"]
    assert set(result["palette"]["colors"]) == {"Ag", "phase:Ag", "element:Ag", "Cu foil", "Ag foil"}


@pytest.mark.parametrize("background", ["#FFFFFF", "#111111"])
def test_contrast_and_sort_stability(background):
    items = [{"id": name} for name in KEYS]
    colors = plan_semantic_palette({"entities": items, "background": background})["colors"]
    assert all(contrast_ratio(rgb, background) >= 3 for rgb in colors.values())
    assert plan_semantic_palette({"entities": items[::-1], "background": background})["colors"] == colors


def test_charge_hydrate_and_oxidation_state_are_not_typographic_aliases(tmp_path):
    from scientific_entities import canonicalize

    # Preserve the glyph's *role* before NFKC / scientific alias matching.
    assert identities("Cu²⁺") == identities("Cu^{2+}") == {"Cu^2+"}
    assert identities("Cu₂⁺") == identities("Cu_{2}^{+}") == {"Cu2^+"}
    assert not identities("Cu2+")
    assert not identities("H₂¹⁸O")
    mixed = plan_bindings({1:[{"shape_id":1, "name":"Cu", "text":"Cu2+"}]},
                          plan_semantic_palette({"entities":[{"id":"Cu"}]}))
    assert not mixed["bindings"] and mixed["review"]
    assert next(mentions("Cu(II)"))["elements"] == ["Cu"]
    assert next(mentions("Pd(IV)"))["elements"] == ["Pd"]
    assert identities("Cu(I)") != identities("CuI")
    assert identities("CuCl₂·2H₂O") == {"CuCl2·2H2O"}
    registry = extend_registry({"Cu²⁺": [], "Cu₂⁺": []})
    assert canonicalize("Cu²⁺", registry) != canonicalize("Cu₂⁺", registry)

    names = ["Cu²⁺", "Cu₂⁺", "CuCl₂", "CuCl₂·2H₂O", "Cu2+"]
    doc = Document()
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    for i, name in enumerate(names):
        shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Mm(5+25*i), Mm(5), Mm(20), Mm(10))
        shape.name = "sample marker"
        shape.fill.solid()
        shape.fill.fore_color.rgb = RGBColor.from_string(("336699","993333","339933","AA8833","888888")[i])
        wp = doc.add_paragraph()
        pp = shape.text_frame.paragraphs[0]
        spec = ([("Cu", None), ("2", ["superscript","subscript"][i]), ("+", "superscript")]
                if i < 2 else [(name, None)])
        for text, role in spec:
            w = wp.add_run(text)
            r = pp.add_run()
            r.text = text
            if role:
                if role == "superscript":
                    w.font.superscript = True
                else:
                    w.font.subscript = True
                r._r.get_or_add_rPr().set("baseline", "30000" if role == "superscript" else "-25000")
    src, deck_path = tmp_path / "main.docx", tmp_path / "series.pptx"
    doc.save(src); deck.save(deck_path)
    rows = read_inventory(deck_path, slide=1)["slides"][0]["shapes"]
    prepared = plan(deck_path, 1, {}, {"main": src}, None, rows)
    bound = [x["entity"] for x in prepared["palette_bindings"]]
    assert bound == ["Cu^2+", "Cu2^+", "CuCl2", "CuCl2·2H2O"]
    assert prepared["review"] == [{"object": rows[-1]["shape_id"],
                                   "text": "sample marker | Cu2+", "candidates": []}]
    assert len(set(prepared["palette"]["colors"].values())) == 4
    for p in (src, deck_path):
        cs = scan_file(p, labels=names[:4], include_pending=True)["candidates"]
        assert {c.get("entity") for c in cs if c["status"] == "unique"} >= set(bound)
