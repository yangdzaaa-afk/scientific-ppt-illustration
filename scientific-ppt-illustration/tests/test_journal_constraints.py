# SPDX-License-Identifier: MIT
"""Regression tests for guideline scope, Word compliance and reversible edits."""

import json
import sys
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.shared import Pt
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from journal_guidelines import extract, generate, parse
from manuscript_format import apply_styles
from manuscript_lint import lint
from manuscript_objects import apply
from manuscript_semantics import build_index
from manuscript_spec import load_spec
from native_scripts import W, check_document
from word_layout import apply_layout


def rule_file(folder, text):
    guide, spec = folder / "guide.txt", folder / "guide.json"
    guide.write_text(text, encoding="utf-8")
    generate(guide, spec)
    return spec


@pytest.mark.parametrize("text,key,kind,value,strength", [
    ("Body text must use 11 or 12 pt Arial.", "size_pt", "allowed", [11, 12], "required"),
    ("Body text should be 1.5-spaced.", "line_spacing", "fixed", 1.5, "recommended"),
    ("Body text must use a font no smaller than 12 pt.", "size_pt", "minimum", 12, "required"),
    ("Body text must be single- or double-spaced.", "line_spacing", "allowed", [1, 2], "required"),
    ("Abstract: no more than 250 words.", "words", "maximum", 250, "required"),
    ("Body text between 10 and 12 pt.", "size_pt", "range", [10, 12], "required"),
    ("Body text may use 11 pt.", "size_pt", "fixed", 11, "optional"),
    ("If accepted, body text must be 12 pt.", "size_pt", "fixed", 12, "conditional"),
    ("Body text must be 12 pt unless exempt.", "size_pt", "fixed", 12, "exception"),
    ("Body text must not use 10 pt.", "size_pt", "fixed", 10, "prohibited"),
])
def test_extraction(text, key, kind, value, strength):
    _, rows, _ = parse(text)
    row = next(r for r in rows if r["property"] == key)
    assert (row["kind"], row["value"], row["strength"]) == (kind, value, strength)


def test_local_repair_and_second_pass(tmp_path):
    spec = rule_file(tmp_path, "Body text must use 11 or 12 pt Arial. Body text should be 1.5-spaced.")
    source, out, again = [tmp_path / f"{name}.docx" for name in ("input", "output", "second")]
    doc = Document()
    p = doc.add_paragraph()
    p.paragraph_format.line_spacing = 2.0
    for pt in (11, 12, 17):
        run = p.add_run(f"Text {pt}. ")
        run.font.name = "Arial"
        run.font.size = Pt(pt)
    doc.save(source)
    findings = lint(source, spec=spec)["findings"]
    assert {r["code"] for r in findings} == {"font_size_mismatch", "line_spacing_mismatch"}
    report = apply_styles(source, spec, out)
    assert report["revisions"] == 1 and report["reversal_verified"]
    p = Document(out).paragraphs[0]
    assert [r.font.size.pt for r in p.runs] == [11, 12, 12]
    assert p.paragraph_format.line_spacing == 2
    assert [f["strength"] for f in lint(out, spec=spec)["findings"]] == ["recommended"]
    assert apply_styles(out, spec, again)["unchanged"]
    assert out.read_bytes() == again.read_bytes()


def test_role_and_scope(tmp_path):
    spec = rule_file(tmp_path, "The running title must be in Arial 10 pt.\n"
                     "Body text must use a font no smaller than 12 pt.\nAbstract: no more than 2 words.")
    src, out = tmp_path / "paper.docx", tmp_path / "out.docx"
    doc = Document()
    doc.add_paragraph("Main title", style="Title")
    doc.add_paragraph("Short title: Catalysis")
    doc.add_paragraph("Abstract: A new catalyst.")
    doc.add_paragraph("Science.").runs[0].font.size = Pt(14)
    doc.add_paragraph("More science.").runs[0].font.size = Pt(9)
    doc.save(src)
    assert [p["paragraph"] for p in apply_styles(src, spec, out)["applied"]] == [2, 5]
    rows = build_index(out)["paragraphs"]
    assert [r["run_format"]["sizes_pt"] for r in rows[1:]] == [[10], [11], [14], [12]]
    assert [f["code"] for f in lint(out, spec=spec)["findings"]] == ["word_count_mismatch"]


def test_context_and_local_overrides(tmp_path):
    raw = (b"<h2>Running title</h2><ul><li>Use Arial 10 pt.</li></ul>"
           b"<table><tr><th>Property</th><th>Body text</th><th>Abstract</th></tr>"
           b"<tr><td>Size</td><td>11 or 12 pt</td><td>9 pt</td></tr></table>")
    spec = rule_file(tmp_path, extract(raw, ".html"))
    assert load_spec(spec)["roles"] == {"running_title": {"font_candidates": ["Arial"], "size_pt": 10},
                                         "abstract": {"size_pt": 9}}
    child = tmp_path / "child.json"
    child.write_text(json.dumps({"extends": "guide.json", "roles": {"body": {"size_pt": 13}}}))
    assert not any(c["role"] == "body" for c in load_spec(child)["constraints"])


def test_jacs_double_spacing_not_replaced(tmp_path):
    doc = Document()
    p = doc.add_paragraph("Results here.")
    p.paragraph_format.line_spacing = 2.0
    src, out = tmp_path / "source.docx", tmp_path / "candidate.docx"
    doc.save(src)
    apply_styles(src, None, out, profile="jacs_article")
    row = build_index(out)["paragraphs"][0]
    assert row["format"]["line"] == "480" and row["run_format"]["fonts"] == ["Times"]
    assert lint(out, spec_name="jacs_article")["findings"] == []


def test_native_section_and_picture_pagination(tmp_path):
    doc = Document()
    png = BytesIO()
    Image.new("RGB", (20, 30), "white").save(png, format="PNG")
    doc.add_picture(png)
    doc.add_paragraph("Figure 1. Catalytic performance.")
    doc.add_paragraph("Table 1. Data")
    doc.add_table(2, 2).cell(1, 0).text = "Cu"
    source = tmp_path / "layout.docx"
    doc.save(source)
    settings = {"sections": [{"index": 1, "columns": 2, "line_numbers": 5, "page_mm": [210, 297]}],
                "pagination": {"keep_captions": True, "center_figures": True, "widow_control": True}}
    result, log = apply_layout(source.read_bytes(), settings)
    assert log["pagination"] == [1, 2, 3]
    loaded = Document(BytesIO(result))
    section = loaded.sections[0]
    assert round(section.page_width.mm) == 210
    assert section._sectPr.find(W + "cols").get(W + "num") == "2"
    assert section._sectPr.find(W + "lnNumType").get(W + "countBy") == "5"
    p, cap, table = loaded.paragraphs
    assert p.paragraph_format.keep_with_next and table.paragraph_format.keep_with_next
    assert cap.paragraph_format.keep_together and cap.paragraph_format.widow_control
    assert apply_layout(result, settings)[1]["pagination"] == []
    with ZipFile(source) as old, ZipFile(BytesIO(result)) as new:
        assert old.read("word/media/image1.png") == new.read("word/media/image1.png")


def test_protected_fields_and_native_electrodes(tmp_path):
    source, output = tmp_path / "author.docx", tmp_path / "normalized.docx"
    doc = Document()
    doc.add_paragraph("NO₃⁻ at 0.2 V_RHE and 0.3 V_Ag/AgCl")
    doc.add_paragraph("10.1234/test₂")
    p = doc.add_paragraph()
    for marker in ("begin", "separate", "end"):
        node = OxmlElement("w:fldChar")
        node.set(W + "fldCharType", marker)
        p.add_run()._r.append(node)
        if marker == "begin":
            code = OxmlElement("w:instrText")
            code.text = " ADDIN EN.CITE author "
            p.add_run()._r.append(code)
        if marker == "separate":
            p = doc.add_paragraph("CO₂ in reference")
    doc.save(source)
    check_document(source, output)
    p, doi, _, citation = Document(output).paragraphs
    assert [r.text for r in p.runs if r.font.subscript] == ["3", "RHE", "Ag/AgCl"]
    assert [r.text for r in p.runs if r.font.superscript] == ["−"]
    assert citation.text == "CO₂ in reference" and doi.text == "10.1234/test₂"
    assert build_index(output)["markup_counts"]["instrText"] == 1


def test_normalize_in_word_object_flow(tmp_path):
    source, out = tmp_path / "author.docx", tmp_path / "edited.docx"
    doc = Document()
    doc.add_paragraph("Ag⁰ and Cu²⁺ at 0.2 V_RHE")
    doc.add_paragraph("References")
    doc.add_paragraph("[1] CO₂ conversion.")
    doc.save(source)
    report = apply(source, {"normalize_scripts": True}, out)
    assert report["native_scripts"] == {"converted_runs": 1, "review_text_nodes": 1}
    assert Document(out).paragraphs[-1].text == "[1] CO₂ conversion."
