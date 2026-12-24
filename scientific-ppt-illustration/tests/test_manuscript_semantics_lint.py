# SPDX-License-Identifier: MIT
import json
import sys
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from manuscript_lint import lint
from manuscript_review import evaluate
from manuscript_semantics import build_index
from manuscript_spec import load_spec


def _caption(doc, text):
    doc.add_paragraph(text)


def test_semantic_index_records_roles_objects_tables_and_format(tmp_path):
    source = tmp_path / "paper.docx"
    doc = Document()
    doc.add_heading("A study", level=1)
    doc.add_paragraph("Figure 1. Overview of the experiment.")
    doc.add_paragraph("See Figure 1 and Table 1 for the result.")
    table = doc.add_table(rows=2, cols=2)
    table.style = "Table Grid"
    table.cell(0, 0).text = "Condition"
    table.cell(0, 1).text = "Value"
    table.cell(1, 0).text = "A"
    table.cell(1, 1).text = "1"
    doc.add_paragraph("Table 1. Conditions.")
    doc.save(source)

    result = build_index(source)
    assert result["schema"] == "scientific-manuscript-semantics-v1"
    roles = [row["role"] for row in result["paragraphs"]]
    assert "heading1" in roles
    assert "Figure" in roles
    assert result["tables"][0]["columns"] == 2
    assert result["tables"][0]["kind"] == "data"
    assert result["summary"]["paragraph_count"] >= 4


def test_semantic_index_protects_standalone_omml_as_equation(tmp_path):
    source = tmp_path / "equation.docx"
    doc = Document()
    paragraph = doc.add_paragraph()
    equation = OxmlElement("m:oMath")
    run = OxmlElement("m:r")
    text = OxmlElement("m:t")
    text.text = "x"
    run.append(text)
    equation.append(run)
    paragraph._p.append(equation)
    doc.save(source)

    result = build_index(source)
    assert result["paragraphs"][0]["role"] == "equation"
    assert result["summary"]["equation_paragraph_count"] == 1


def test_lint_detects_duplicate_gap_missing_reference_and_unit_spacing(tmp_path):
    source = tmp_path / "paper.docx"
    doc = Document()
    _caption(doc, "Figure 1. First.")
    _caption(doc, "Figure 3. Third.")
    _caption(doc, "Figure 3. Duplicate.")
    doc.add_paragraph("See Figure 2. The sample used 10mV.")
    doc.save(source)

    result = lint(source, spec_name="sci_manuscript")
    codes = {row["code"] for row in result["findings"]}
    assert result["status"] == "review"
    assert "duplicate_caption_number" in codes
    assert "caption_number_gap" in codes
    assert "missing_caption" in codes
    assert "unit_spacing" in codes


def test_lint_accepts_referenced_caption_and_inherited_spec(tmp_path):
    source = tmp_path / "paper.docx"
    doc = Document()
    paragraph = doc.add_paragraph("See Figure 1 for the result.")
    paragraph.style = "Normal"
    _caption(doc, "Figure 1. Result.")
    doc.save(source)
    parent = tmp_path / "base.json"
    parent.write_text(json.dumps({"roles": {"body": {"size_pt": 11}}}), encoding="utf8")
    child = tmp_path / "child.json"
    child.write_text(json.dumps({"extends": "base.json", "roles": {"Figure": {"size_pt": 10}}}), encoding="utf8")

    spec = load_spec(child)
    assert spec["roles"]["body"]["size_pt"] == 11
    assert spec["roles"]["Figure"]["size_pt"] == 10
    result = lint(source, spec=child)
    assert not any(row["code"] == "missing_caption" for row in result["findings"])


def test_manuscript_review_can_include_semantics_and_lint(tmp_path):
    source = tmp_path / "paper.docx"
    doc = Document()
    doc.add_paragraph("Figure 1. Result.")
    doc.add_paragraph("See Figure 1.")
    doc.save(source)
    manifest = {
        "sources": {"input": "paper.docx"},
        "objects": {"figure": {"inputs": ["input"]}},
        "documents": {"main": {"source": "paper.docx"}},
        "semantics": ["main"],
        "lint": {"documents": ["main"], "spec_name": "sci_manuscript"},
    }
    report = evaluate(manifest, root=tmp_path)
    assert report["checks"]["semantics"][0]["status"] == "found"
    assert report["checks"]["lint"][0]["status"] in {"found", "review"}


def test_independent_selections_and_shared_reader(tmp_path, monkeypatch):
    import manuscript_semantics
    import pytest
    calls = []
    def read(path):
        calls.append(path.name)
        return build_index(path)
    monkeypatch.setattr(manuscript_semantics, "build_index", read)
    for name in ("main", "si"):
        doc = Document()
        doc.add_paragraph("See Table 3." if name == "si" else "Results")
        doc.save(tmp_path / (name + ".docx"))
    cfg = {"sources": {"input": "main.docx"}, "objects": {"figure": {"inputs": ["input"]}},
           "documents": {k: {"source": k+".docx"} for k in ("main", "si")},
           "semantics": ["main"], "lint": {"documents": ["si"]}}
    report = evaluate(cfg, root=tmp_path)
    assert [r["document"] for r in report["checks"]["lint"]] == ["si"]
    assert report["checks"]["lint"][0]["summary"]["errors"] == 1
    assert report["review"][0]["document"] == "si"
    calls.clear()
    evaluate(dict(cfg, semantics=True), root=tmp_path)
    assert calls == ["main.docx", "si.docx"]
    with pytest.raises(ValueError, match="lint documents"):
        evaluate(dict(cfg, lint=["unknown"]), root=tmp_path)


def test_supplement_and_panel_citations(tmp_path):
    doc = Document()
    for line in ("Figure A. Extra", "Figure 1. Base", "Figure S1a. One", "Figure S1b. Two",
                 "See Figure A, Figure 1b, Fig. S1a and Figure S1b.", "A table shows progress."):
        doc.add_paragraph(line)
    src = tmp_path / "paper.docx"
    doc.save(src)
    original = src.read_bytes()
    assert lint(src)["findings"] == []
    assert src.read_bytes() == original


def test_cycle_and_child_identity(tmp_path):
    import pytest
    path = tmp_path / "journal.json"
    path.write_text('{"extends":"sci_manuscript"}')
    assert load_spec(path)["name"] == "journal"
    path.write_text('{"extends":"journal.json"}')
    with pytest.raises(ValueError, match="Circular"):
        load_spec(path)


def test_explicit_false_and_paragraph_units(tmp_path):
    from docx.shared import Pt
    doc = Document()
    p = doc.add_paragraph("Example")
    p.runs[0].bold = False
    p.runs[0].italic = False
    p.paragraph_format.space_before = Pt(6)
    doc.save(tmp_path / "paper.docx")
    row = build_index(tmp_path / "paper.docx")["paragraphs"][0]
    assert row["format"]["before_pt"] == 6
    assert not row["run_format"]["bold"] and not row["run_format"]["italic"]
