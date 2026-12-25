# SPDX-License-Identifier: MIT
"""Semantic coverage for guideline constraint kinds, role scopes and Word compliance."""

import json
import sys
from pathlib import Path

import pytest
from docx import Document
from docx.shared import Pt

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from journal_guidelines import generate, parse
from manuscript_constraints import accepts, by_role, canonical_role, correction
from manuscript_format import apply_styles
from manuscript_lint import lint
from manuscript_semantics import build_index
from manuscript_spec import load_spec

ROW_KEYS = {"role", "property", "kind", "value", "unit", "strength", "source"}
KINDS = {"fixed", "allowed", "range", "minimum", "maximum", "unspecified"}
STRENGTHS = {"required", "recommended", "optional", "prohibited", "conditional", "exception", "unspecified"}


def evidence(text):
    _, rows, _ = parse(text)
    return rows


def only(text, property=None, role=None):
    hits = [row for row in evidence(text)
            if (property is None or row["property"] == property)
            and (role is None or row["role"] == role)]
    assert len(hits) == 1, (text, hits)
    return hits[0]


def rule_file(folder, text):
    guide, spec = folder / "guide.txt", folder / "guide.json"
    guide.write_text(text, encoding="utf-8")
    generate(guide, spec)
    return spec


def formats(path):
    return [
        (row["paragraph"], row["role"], row["run_format"]["fonts"],
         row["run_format"]["sizes_pt"], row["format"]["line"])
        for row in build_index(path)["paragraphs"]
    ]


@pytest.mark.parametrize("text, role, property, kind, value, strength, unit", [
    # The four reported sentences and the companion length/line-spacing rules.
    ("Body text must use 11 or 12 pt Arial.", "body", "size_pt", "allowed", [11, 12], "required", "pt"),
    ("Body text should be 1.5-spaced.", "body", "line_spacing", "fixed", 1.5, "recommended", "multiple"),
    ("The running title must be in Arial 10 pt.", "running_title", "size_pt", "fixed", 10, "required", "pt"),
    ("Body text must use a font no smaller than 12 pt.", "body", "size_pt", "minimum", 12, "required", "pt"),
    ("Body text must be single- or double-spaced.", "body", "line_spacing", "allowed", [1, 2], "required", "multiple"),
    ("Body text must be 1.5- or double-spaced.", "body", "line_spacing", "allowed", [1.5, 2], "required", "multiple"),
    ("Abstract: no more than 250 words.", "abstract", "words", "maximum", 250, "required", "words"),
    ("Abstract: \u2264 250 words.", "abstract", "words", "maximum", 250, "required", "words"),
    ("Running title: no more than 50 characters.", "running_title", "characters", "maximum", 50,
     "required", "characters"),
    ("The running title should be no more than 50 characters including spaces.", "running_title",
     "characters_with_spaces", "maximum", 50, "recommended", "characters_with_spaces"),
    ("Title: no more than 20 words.", "title", "words", "maximum", 20, "required", "words"),
    ("Body text must not be smaller than 10 pt.", "body", "size_pt", "minimum", 10, "required", "pt"),
    ("Body text must not be larger than 12 pt.", "body", "size_pt", "maximum", 12, "required", "pt"),
    ("Body text must not exceed 12 pt.", "body", "size_pt", "maximum", 12, "required", "pt"),
    ("Body text must be at least 12 pt.", "body", "size_pt", "minimum", 12, "required", "pt"),
    ("Abstract should not exceed 250 words.", "abstract", "words", "maximum", 250, "recommended", "words"),
    ("Abstract: 150-250 words.", "abstract", "words", "range", [150, 250], "required", "words"),
])
def test_reported_and_related_sentences(text, role, property, kind, value, strength, unit):
    row = only(text, property=property)
    assert row["role"] == role
    assert (row["kind"], row["value"], row["strength"], row["unit"]) == (kind, value, strength, unit)
    assert ROW_KEYS <= row.keys()
    assert row["source"] == text
    if kind in {"allowed", "range"}:
        assert row["values"] == value
    json.dumps(row, ensure_ascii=False)


def test_running_title_never_binds_to_title():
    rows = evidence("The running title must be in Arial 10 pt.")
    assert {row["role"] for row in rows} == {"running_title"}
    assert all(row["role"] != "title" for row in rows)
    rows = evidence("Article title must be 14 pt.")
    assert {row["role"] for row in rows} == {"title"}
    rows = evidence("Short title should be no more than 50 characters.")
    assert {row["role"] for row in rows} == {"running_title"}


@pytest.mark.parametrize("text, expected", [
    ("Article title must be 14 pt.", "title"),
    ("Running title must be 10 pt.", "running_title"),
    ("Short title must be 10 pt.", "running_title"),
    ("Subtitle must be 12 pt.", "subtitle"),
    ("Section headings must be 12 pt.", "heading1"),
    ("Subheadings must be 11 pt.", "heading2"),
    ("Figure titles must be 9 pt.", "figure_title"),
    ("Figure captions must be 9 pt.", "Figure"),
    ("Table titles must be 9 pt.", "table_title"),
    ("Table captions must be 9 pt.", "Table"),
    ("Figure lettering must be at least 5 pt.", "figure_lettering"),
    ("Table footnotes must be 8 pt.", "table_footnote"),
    ("Body text must be 12 pt.", "body"),
    ("Main text must be 12 pt.", "body"),
    ("Abstract: no more than 250 words.", "abstract"),
    ("References: no more than 50 references.", "reference_item"),
    ("Supplementary text must be 10 pt.", "supplementary"),
])
def test_role_scopes_are_distinguished(text, expected):
    rows = evidence(text)
    assert rows and {row["role"] for row in rows} == {expected}


def test_consumer_aliases_never_merge_running_title_and_title():
    assert canonical_role("figure_title") == "Figure"
    assert canonical_role("table_title") == "Table"
    assert canonical_role("running_title") == "running_title"
    assert canonical_role("title") == "title"


def test_realistic_guideline_phrasing():
    rows = evidence("The manuscript must not exceed 5000 words including references.")
    assert [(row["role"], row["property"], row["kind"], row["value"]) for row in rows] == [
        ("body", "words", "maximum", 5000)]
    row = only("Line spacing should be 1.5 or 2.0.", property="line_spacing")
    assert (row["kind"], row["value"]) == ("allowed", [1.5, 2])
    row = only("The manuscript should be double-spaced with 1-inch margins.", property="line_spacing")
    assert (row["kind"], row["value"]) == ("fixed", 2)
    row = only("Line spacing: single or double.", property="line_spacing")
    assert (row["kind"], row["value"]) == ("allowed", [1, 2])
    assert evidence("Single-column artwork is preferred.") == []
    assert evidence("Use 1.5 cm margins.") == []


def test_realistic_guideline_phrasing():
    rows = evidence("The manuscript must not exceed 5000 words including references.")
    assert [(row["role"], row["property"], row["kind"], row["value"]) for row in rows] == [
        ("body", "words", "maximum", 5000)]
    row = only("Line spacing should be 1.5 or 2.0.", property="line_spacing")
    assert (row["kind"], row["value"]) == ("allowed", [1.5, 2])
    row = only("The manuscript should be double-spaced with 1-inch margins.", property="line_spacing")
    assert (row["kind"], row["value"]) == ("fixed", 2)
    row = only("Line spacing: single or double.", property="line_spacing")
    assert (row["kind"], row["value"]) == ("allowed", [1, 2])
    assert evidence("Single-column artwork is preferred.") == []
    assert evidence("Use 1.5 cm margins.") == []


def test_every_constraint_kind_is_represented():
    cases = {
        "fixed": ("Body text must be 12 pt.", "fixed", 12, "required"),
        "allowed": ("Body text must use 11 or 12 pt.", "allowed", [11, 12], "required"),
        "range": ("Body text must be between 10 and 12 pt.", "range", [10, 12], "required"),
        "minimum": ("Body text must be at least 12 pt.", "minimum", 12, "required"),
        "maximum": ("Body text must be at most 12 pt.", "maximum", 12, "required"),
        "recommended": ("Body text should be 12 pt.", "fixed", 12, "recommended"),
        "prohibited": ("Body text must not use 10 pt.", "fixed", 10, "prohibited"),
        "optional": ("Body text may use 11 pt.", "fixed", 11, "optional"),
        "conditional": ("If accepted, body text must be 12 pt.", "fixed", 12, "conditional"),
        "exception": ("Body text must be 12 pt unless exempt.", "fixed", 12, "exception"),
        "unspecified": ("Body text must be 2 pt.", "unspecified", 2, "required"),
    }
    for name, (text, kind, value, strength) in cases.items():
        row = only(text, property="size_pt")
        assert (row["kind"], row["value"], row["strength"]) == (kind, value, strength), name
        assert row["kind"] in KINDS and row["strength"] in STRENGTHS
    conditional = only("If accepted, body text must be 12 pt.", property="size_pt")
    assert conditional["condition"] == "accepted"


def test_inherited_constraints_resolve_in_by_role():
    text = ("Body text must use 11 or 12 pt Arial.\nBody text must be 1.5-spaced.\n"
            "Figure captions must follow the same font and size as the body text.")
    rules, rows, _ = parse(text)
    inherited = [row for row in rows if row["role"] == "Figure"]
    assert inherited and all(row["inherits"] == "body" for row in inherited)
    assert all(row["kind"] == "unspecified" for row in inherited)
    assert {row["property"] for row in inherited} == {"font_candidates", "size_pt"}
    spec = {"roles": rules, "constraints": [{k: v for k, v in row.items() if k != "quote"} for row in rows]}
    resolved = by_role(spec)
    assert resolved["Figure"]["size_pt"]["kind"] == "allowed"
    assert resolved["Figure"]["size_pt"]["value"] == [11, 12]
    assert resolved["Figure"]["font_candidates"]["value"] == ["Arial"]
    assert resolved["Figure"]["font_candidates"]["inherited_from"] == "body"
    # Chinese inheritance wording is recognised too.
    chinese, rows, _ = parse("图注格式与正文一致。")
    assert rows and rows[0]["inherits"] == "body" and rows[0]["property"] == "format"
    assert by_role({"roles": {"body": {"size_pt": 12}}, "constraints": rows})["Figure"]["size_pt"]["value"] == 12


def test_exception_and_coordination_clauses():
    rows = evidence("Body text must be 12 pt, except figure captions, which must be 9 pt.")
    body = next(row for row in rows if row["role"] == "body")
    figure = next(row for row in rows if row["role"] == "Figure")
    assert (body["value"], body["strength"], body["except_roles"]) == (12, "required", ["Figure"])
    assert (figure["value"], figure["strength"]) == (9, "required")
    for text in ("Figure captions must be 8 pt; table footnotes must be 7 pt.",
                 "Figure captions must be 8 pt and table footnotes must be 7 pt."):
        rows = evidence(text)
        assert {(row["role"], row["property"], row["value"]) for row in rows} == {
            ("Figure", "size_pt", 8), ("table_footnote", "size_pt", 7)}


def test_chinese_sentences_and_font_sizes():
    rows = evidence("摘要不超过250词。")
    assert rows[0]["role"] == "abstract"
    assert (rows[0]["property"], rows[0]["kind"], rows[0]["value"], rows[0]["unit"]) == (
        "words", "maximum", 250, "words")
    row = only("标题不超过20个字。", property="characters")
    assert (row["role"], row["kind"], row["value"], row["unit"]) == ("title", "maximum", 20, "characters")
    row = only("眉题不超过 50 个字符。", property="characters")
    assert row["role"] == "running_title"
    row = only("正文行距为1.5倍。", property="line_spacing")
    assert (row["kind"], row["value"]) == ("fixed", 1.5)
    row = only("正文必须使用1.5倍或双倍行距。", property="line_spacing")
    assert (row["kind"], row["value"]) == ("allowed", [1.5, 2])
    rows = evidence("正文请使用小四号宋体。")
    size = next(row for row in rows if row["property"] == "size_pt")
    font = next(row for row in rows if row["property"] == "font_candidates")
    assert (size["kind"], size["value"]) == ("fixed", 12.0)
    assert (font["role"], font["value"]) == ("body", ["宋体"])
    row = only("图注使用 8 磅字。", property="size_pt")
    assert (row["role"], row["value"]) == ("Figure", 8)
    assert evidence("三号样品用于测试。") == []


def test_accepts_and_correction_for_each_kind():
    fixed = only("Body text must be 12 pt.", property="size_pt")
    assert accepts(12, fixed) and not accepts(11, fixed) and correction(11, fixed) == 12

    allowed = only("Body text must use 11 or 12 pt.", property="size_pt")
    assert accepts(11, allowed) and accepts(12, allowed) and not accepts(10, allowed)
    assert correction(11, allowed) is None and correction(12, allowed) is None
    assert correction(10, allowed) == 11 and correction(17, allowed) == 12

    range_row = only("Body text must be between 10 and 12 pt.", property="size_pt")
    assert accepts(11, range_row) and accepts(10, range_row) and accepts(12, range_row)
    assert not accepts(9, range_row) and correction(9, range_row) == 10

    minimum = only("Body text must be at least 12 pt.", property="size_pt")
    assert accepts(12, minimum) and accepts(14, minimum) and not accepts(11, minimum)
    assert correction(11, minimum) == 12

    maximum = only("Body text must be at most 12 pt.", property="size_pt")
    assert accepts(12, maximum) and accepts(10, maximum) and not accepts(14, maximum)
    assert correction(14, maximum) == 12

    recommended = only("Body text should be 1.5-spaced.", property="line_spacing")
    assert accepts(1.5, recommended) and not accepts(2, recommended)
    assert correction(2, recommended) is None

    prohibited = only("Body text must not use 10 pt.", property="size_pt")
    assert not accepts(10, prohibited) and accepts(12, prohibited)
    assert correction(10, prohibited) is None

    optional = only("Body text may use 11 pt.", property="size_pt")
    assert accepts(11, optional) and correction(13, optional) is None

    conditional = only("If accepted, body text must be 12 pt.", property="size_pt")
    assert accepts(12, conditional) and correction(10, conditional) is None

    exception = only("Body text must be 12 pt unless exempt.", property="size_pt")
    assert correction(10, exception) is None

    unspecified = only("Body text must be 2 pt.", property="size_pt")
    assert accepts(2, unspecified) is None and correction(2, unspecified) is None

    fonts = only("Body text must use Arial or Times New Roman.", property="font_candidates")
    assert accepts("Arial", fonts) and accepts("Times New Roman", fonts)
    assert not accepts("Calibri", fonts) and correction("Calibri", fonts) == ["Arial", "Times New Roman"]


def test_docx_compliant_body_remains_untouched_and_noncompliant_is_corrected(tmp_path):
    spec = rule_file(tmp_path, "Body text must use 11 or 12 pt Arial.\nBody text must be 1.5-spaced.")
    source, output = tmp_path / "input.docx", tmp_path / "output.docx"
    doc = Document()
    for size, spacing in ((11, 1.5), (12, 1.5), (10, 1.0), (17, 2.0)):
        paragraph = doc.add_paragraph()
        run = paragraph.add_run("Compliant body copy.")
        run.font.name = "Arial"
        run.font.size = Pt(size)
        paragraph.paragraph_format.line_spacing = spacing
    doc.save(source)

    report = apply_styles(source, spec, output)
    assert [item["paragraph"] for item in report["applied"]] == [3, 4]
    assert report["reversal_verified"]
    assert formats(output) == [
        (1, "body", ["Arial"], [11.0], "360"),
        (2, "body", ["Arial"], [12.0], "360"),
        (3, "body", ["Arial"], [11.0], "360"),
        (4, "body", ["Arial"], [12.0], "360"),
    ]
    assert lint(output, spec=spec)["findings"] == []


def test_docx_fully_compliant_document_is_not_rewritten(tmp_path):
    spec = rule_file(tmp_path, "Body text must use 11 or 12 pt Arial.\nBody text must be 1.5-spaced.")
    source, output = tmp_path / "input.docx", tmp_path / "output.docx"
    doc = Document()
    for size in (11, 12):
        paragraph = doc.add_paragraph()
        run = paragraph.add_run("Compliant body copy.")
        run.font.name = "Arial"
        run.font.size = Pt(size)
        paragraph.paragraph_format.line_spacing = 1.5
    doc.save(source)
    report = apply_styles(source, spec, output)
    assert report["unchanged"] and report["revisions"] == 0 and report["applied"] == []
    assert output.read_bytes() == source.read_bytes()


def test_docx_recommended_value_is_never_forced(tmp_path):
    spec = rule_file(tmp_path, "Body text should be 1.5-spaced.")
    source, output = tmp_path / "input.docx", tmp_path / "output.docx"
    doc = Document()
    paragraph = doc.add_paragraph()
    run = paragraph.add_run("Body copy.")
    run.font.name = "Times New Roman"
    run.font.size = Pt(12)
    paragraph.paragraph_format.line_spacing = 1.0
    doc.save(source)
    report = apply_styles(source, spec, output)
    assert report["unchanged"] and output.read_bytes() == source.read_bytes()
    findings = lint(output, spec=spec)["findings"]
    assert [(f["code"], f["strength"]) for f in findings] == [("line_spacing_mismatch", "recommended")]


def test_docx_running_title_only_never_touches_title(tmp_path):
    spec = rule_file(tmp_path, "The running title must be in Arial 10 pt.")
    source, output = tmp_path / "input.docx", tmp_path / "output.docx"
    doc = Document()
    title = doc.add_paragraph("Catalyst Design")
    title.style = doc.styles["Title"]
    title.runs[0].font.name = "Times New Roman"
    title.runs[0].font.size = Pt(14)
    doc.add_paragraph("Running title: Short form")
    doc.add_paragraph("Body sentence here.")
    doc.save(source)

    report = apply_styles(source, spec, output)
    assert [(item["paragraph"], item["role"]) for item in report["applied"]] == [(2, "running_title")]
    assert formats(output) == [
        (1, "title", ["Times New Roman"], [14.0], "240"),
        (2, "running_title", ["Arial"], [10.0], "276"),
        (3, "body", ["Cambria"], [11.0], "276"),
    ]


def test_docx_figure_title_alias_and_inherited_caption_format(tmp_path):
    spec = rule_file(tmp_path, "Body text must use 11 or 12 pt Arial.\n"
                               "Figure captions must follow the same font and size as the body text.\n"
                               "Figure titles must be 9 pt.")
    loaded = load_spec(spec)
    resolved = by_role(loaded)
    assert resolved["Figure"]["font_candidates"]["value"] == ["Arial"]
    assert resolved["Figure"]["size_pt"]["value"] == 9
    source, output = tmp_path / "input.docx", tmp_path / "output.docx"
    doc = Document()
    doc.add_paragraph("Body sentence.")
    paragraph = doc.add_paragraph("Figure 1. Performance.")
    paragraph.runs[0].font.name = "Calibri"
    paragraph.runs[0].font.size = Pt(14)
    doc.save(source)
    apply_styles(source, spec, output)
    rows = {row["paragraph"]: row for row in build_index(output)["paragraphs"]}
    assert rows[2]["run_format"]["fonts"] == ["Arial"] and rows[2]["run_format"]["sizes_pt"] == [9.0]
    assert rows[1]["run_format"]["fonts"] == ["Arial"] and rows[1]["run_format"]["sizes_pt"] == [11.0]


def test_docx_chinese_guideline(tmp_path):
    spec = rule_file(tmp_path, "正文使用 11 或 12 磅宋体。正文行距为1.5倍。摘要不超过250词。")
    payload = json.loads(spec.read_text(encoding="utf-8"))
    assert {(row["role"], row["property"], row["kind"], row["strength"])
            for row in payload["constraints"]} == {
        ("body", "font_candidates", "fixed", "required"),
        ("body", "size_pt", "allowed", "required"),
        ("body", "line_spacing", "fixed", "required"),
        ("abstract", "words", "maximum", "required"),
    }
    source, output = tmp_path / "input.docx", tmp_path / "output.docx"
    doc = Document()
    first = doc.add_paragraph()
    run = first.add_run("正文内容使用宋体。")
    run.font.name = "宋体"
    run.font.size = Pt(11)
    first.paragraph_format.line_spacing = 1.5
    second = doc.add_paragraph()
    run = second.add_run("需要修正的正文。")
    run.font.name = "宋体"
    run.font.size = Pt(10)
    second.paragraph_format.line_spacing = 1.0
    doc.add_paragraph("摘要：这是摘要内容。")
    doc.save(source)

    report = apply_styles(source, spec, output)
    assert [item["paragraph"] for item in report["applied"]] == [2]
    assert formats(output) == [
        (1, "body", ["宋体"], [11.0], "360"),
        (2, "body", ["宋体"], [11.0], "360"),
        (3, "abstract", ["Cambria"], [11.0], "276"),
    ]
    assert lint(output, spec=spec)["findings"] == []


def test_generated_spec_rows_are_structured_and_loadable(tmp_path):
    spec = rule_file(tmp_path,
                     "Body text must use 11 or 12 pt Arial.\n"
                     "Body text must be 1.5-spaced.\n"
                     "Abstract: no more than 250 words.\n"
                     "Running title: no more than 50 characters.\n"
                     "Figure captions must follow the same font and size as the body text.")
    payload = json.loads(spec.read_text(encoding="utf-8"))
    assert payload["schema"] == "scientific-manuscript-spec-v1"
    assert payload["roles"]["body"] == {
        "font_candidates": ["Arial"], "line_spacing": 1.5}
    for row in payload["constraints"]:
        assert ROW_KEYS <= row.keys(), row
        assert row["kind"] in KINDS and row["strength"] in STRENGTHS
        assert isinstance(row["source"], str) and row["source"]
        if row["kind"] in {"allowed", "range"}:
            assert row["values"] == row["value"]
    loaded = load_spec(spec)
    resolved = by_role(loaded)
    assert resolved["Figure"]["size_pt"]["kind"] == "allowed"
    assert resolved["Figure"]["size_pt"]["value"] == [11, 12]
    assert "line_spacing" not in resolved["Figure"]
    assert resolved["Figure"]["font_candidates"]["inherited_from"] == "body"
