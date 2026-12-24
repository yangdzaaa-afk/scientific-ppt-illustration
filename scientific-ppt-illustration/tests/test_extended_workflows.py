# SPDX-License-Identifier: MIT
"""Regression coverage for manuscript, palette and spectrum execution."""

import json
import sys
from pathlib import Path

import pytest
from docx import Document

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import journal_guidelines as journal
import paper_entities
from origin_lens import axes_config
from origin_spectra import match_peaks
from scientific_ppt import plan_request, run_request
from task_router import route
from word_layout import apply_layout


def test_discover_generate_reuse(tmp_path, monkeypatch):
    def fetch(url):
        if "openalex" in url:
            return (
                url,
                b'{"results":[{"homepage_url":"https://example.org","display_name":"Demo"}]}',
            )
        if url.endswith("/guide"):
            return url, b"<p>Body text must be double-spaced in Arial 11 pt.</p>"
        return url, b'<a href="/guide">Author guidelines</a>'

    monkeypatch.setattr(journal, "fetch", fetch)
    query, rules, src, out = [
        tmp_path / s for s in ("query.json", "rules.json", "a.docx", "b.docx")
    ]
    query.write_text('{"journal":"Demo"}')
    assert (
        run_request("检索期刊规范", sources=[query], destination=rules)["status"]
        == "succeeded"
    )
    parsed = json.loads(rules.read_bytes())
    assert parsed["roles"]["body"] == {
        "size_pt": 11,
        "font_candidates": ["Arial"],
        "line_spacing": 2,
    }
    assert parsed["provenance"]["source"] == "https://example.org/guide"
    doc = Document()
    doc.add_paragraph("This is a test of a manuscript body.")
    doc.save(src)
    assert (
        run_request("批量统一 Word 全文排版", sources=[src, rules], destination=out)[
            "status"
        ]
        == "succeeded"
    )
    assert Document(out).paragraphs[0].style.font.size.pt == 11
    with pytest.raises(ValueError):
        journal.generate(query, rules)


def test_menu_commands_are_not_body_fonts():
    roles, evidence, review = journal.parse(
        "To add symbols to the manuscript, use the Insert → Symbol function in your word processor "
        "or paste in the appropriate Unicode character. Manuscript text should be double-spaced."
    )
    assert roles == {"body": {"line_spacing": 2}}
    assert len(evidence) == 1 and "Insert" in review[0]


def test_review_ambiguous_and_optional():
    rules, _, review = journal.parse(
        "正文用宋体 12 磅。正文用11磅。图内用Arial 9磅。建议使用黑体。"
        "Do not use Times New Roman. If accepted, use double spacing."
    )
    assert rules == {"body": {"font_candidates": ["宋体"]}}
    assert len(review) == 5


def test_document_bindings(tmp_path, monkeypatch):
    docs = {}
    for name, text in (
        ("main", "Trace A and silver. XPS and XANES."),
        ("SI", "Ag and Cu. Fe₂O₃."),
    ):
        doc = Document()
        doc.add_paragraph(text)
        docs[name] = tmp_path / (name + ".docx")
        doc.save(docs[name])
    shapes = [
        {"name": s, "shape_id": n, "type": "sp", "fill": {"rgb": "987654"}}
        for n, s in enumerate(["Trace A", "Ag Cu", "Fe2O3", "Ag", "Trace A Trace B"], 1)
    ]
    monkeypatch.setattr(
        paper_entities, "columns", lambda *args: [("a", "B_Y", "silver")]
    )
    plan = paper_entities.plan(
        None, 1, {"a": {"origin": "fixture"}}, docs, None, shapes
    )
    assert set(plan["evidence"]) == {"Ag", "Cu", "Fe2O3", "Trace A"}
    assert len(plan["evidence"]["Ag"]) == 2
    assert [b["entity"] for b in plan["palette_bindings"]] == ["Trace A", "Fe2O3", "Ag"]
    assert plan["origin_palette"] == {"a": {"B_Y": "Ag"}}
    assert len(plan["review"]) == 2


def test_peaks():
    x, y = [1, 2, 3, 4, 5], [0, 1, 0, 2, 0]
    refs = [{"angle": i, "label": "(111)"} for i in [1, 3, 10]]
    matched, pending = match_peaks(x, y, refs, 1, 0.1)
    assert matched[0]["row"] == 2
    assert [p["candidates"] for p in pending] == [[2, 4], []]
    with pytest.raises(ValueError, match="Multiple"):
        match_peaks(x, y, refs[:1] * 2, 1, 0)
    with pytest.raises(ValueError, match="monotone"):
        match_peaks([1, 3, 2], y[:3], refs, 1, 0)


@pytest.mark.parametrize("kind", ["XPS", "EXAFS", "XANES", "XRD"])
def test_route_spectrum(tmp_path, kind):
    paths = [tmp_path / "s.opju", tmp_path / "request.json"]
    for p in paths:
        p.touch()
    text = kind + (" 自动标注晶面" if kind == "XRD" else " 修改局部样式")
    assert route(text)["route"] == "origin_spectra"
    plan = plan_request("只读核对，不修改 " + text, sources=paths)
    assert plan["route"]["route"] == "figure_source_inspection"
    assert (
        run_request(text, sources=paths, destination=tmp_path / "out.opju")["status"]
        == "needs_input"
    )


def test_layout(tmp_path):
    doc = Document()
    doc.add_paragraph("Introduction")
    tab = doc.add_table(rows=3, cols=3)
    tab.cell(0, 0).merge(tab.cell(0, 1)).text = "Heading"
    doc.add_section()
    doc.add_paragraph("Results")
    source, cfg, out = [tmp_path / s for s in ("source.docx", "rules.json", "new.docx")]
    doc.save(source)
    original = source.read_bytes()
    rules = {
        "chapters": [{"paragraph": 1, "level": 1, "text": "Introduction"}],
        "sections": [
            {"index": 1, "header": "First", "page_number": True},
            {"index": 2, "header": "Second", "start": 1, "page_number": True},
        ],
        "tables": [{"index": 1, "header_rows": 2, "keep_rows": True}],
        "toc": 3,
    }
    cfg.write_text(json.dumps({"layout": rules}))
    result = run_request(
        "设置 Word 页眉页脚和自动目录", sources=[source, cfg], destination=out
    )
    assert result["status"] == "succeeded"
    assert source.read_bytes() == original
    new = Document(out)
    assert [s.header.paragraphs[0].text for s in new.sections] == ["First", "Second"]
    assert new.tables[0].cell(0, 1).text == "Heading"
    assert new.paragraphs[1].style.name == "Heading 1"
    assert apply_layout(out.read_bytes(), {"toc": 3})[1]["toc"] == "preserved"
    with pytest.raises(ValueError, match="heading changed"):
        apply_layout(
            original, {"chapters": [{"paragraph": 1, "level": 1, "text": "Other"}]}
        )


def test_axes():
    data = [(1, 3, 10), (1, 5, 7)]
    axes_config(
        {"x": {"scale": "log10"}, "y": {"breaks": [[2, 4]]}}, data, (1, 3, 1, 6)
    )
    for options in [
        {"breaks": [[1, 4]]},
        {"breaks": [[3, 5], [4, 6]]},
        {"breaks": [[2, 4]]},
        {"scale": "log10"},
        {"scale": "unknown"},
    ]:
        with pytest.raises(ValueError):
            axes_config({"x": options}, data, (0, 3, 1, 6))


def test_palette_route():
    assert (
        route("全文科学实体自动识别、自动建立跨软件配色绑定")["route"]
        == "paper_linked_revision"
    )
