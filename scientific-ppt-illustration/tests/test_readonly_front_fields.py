# SPDX-License-Identifier: MIT
import hashlib
import json
import sys
from pathlib import Path
from zipfile import ZipFile
import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from scientific_ppt import plan_request, run_request, _brief_result
from manuscript_semantics import build_index, requested_front_fields

Q = "只读提取这份 Word 的摘要与关键词，不改稿。"
FULL = "提取 Word 的全文结构和段落角色"
LINT = "检查 Word 的公式与图表交叉引用，不修改文件。"


def make(target, *, keywords=True):
    d = Document()
    d.add_paragraph("Independent document", style="Title")
    d.add_heading("Abstract", level=1)
    d.add_paragraph("First authored abstract paragraph.")
    d.add_paragraph("Second abstract contains Δ and α.")
    if keywords:
        d.add_paragraph("Keywords: Alpha; Beta; Gamma")
    d.add_heading("Results", level=1)
    p = d.add_paragraph("BODY-CONTROL; not a keyword.")
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), " REF SecretBookmark ")
    p._p.append(field)
    d.add_table(rows=1, cols=1).cell(0, 0).text = "TABLE-CONTROL"
    d.save(target)
    return target


@pytest.mark.parametrize("q,roles", [
    (Q, ["abstract", "keywords"]),
    ("提取 Word 的摘要、关键词与标题，不改稿。", ["abstract", "keywords", "title"]),
    ("从附件中只提取关键词", ["keywords"]),
    ("从这份 DOCX 中读取所属单位与通讯作者", ["affiliation", "corresponding_author"]),
    ("请列出论文的标题", ["title"]),
    ("只读取文稿的关键词，不返回全文", ["keywords"]), ("只要摘要和关键词", ["abstract", "keywords"]),
    ("识别 Word 的摘要与关键词", ["abstract", "keywords"]),
    ("只读提取正文的摘要，另外翻译成英文", []),
    (FULL, []), ("检查全文", []),
])
def test_only_complete_declared_field_lists(q, roles):
    assert list(requested_front_fields(q)) == roles


def test_scoped_and_full_outputs_are_distinct_and_source_bound(tmp_path, monkeypatch):
    from manuscript_semantics import __name__ as module
    src = make(tmp_path / "case.docx")
    h = hashlib.sha256(src.read_bytes()).hexdigest()
    full = build_index(src)
    before = plan_request(Q, sources=[src])
    receipt = before["source_binding"]
    assert before["route"]["route"] == "manuscript_semantics"
    assert receipt["state"] == "bound_not_executed" and receipt["source_sha256"] == h
    assert receipt["missing_inputs"] == [] and receipt["parameters"]["requested_fields"] == ["abstract", "keywords"]
    assert "First authored" not in json.dumps(receipt)
    with monkeypatch.context() as m:
        def should_not_run(*args): pytest.fail("unrequested object or paragraph diagnostics were evaluated")
        for helper in ("_tables", "_fields_report", "_ole_report", "_hyperlinks", "_text_boxes_report"):
            m.setattr(module + "." + helper, should_not_run)
        result = run_request(Q, sources=[src])
        assert result["status"] == "succeeded"
        rep = _brief_result(result)["result"]["metadata"]["report"]
        assert rep["front_matter"] == {k: full["front_matter"][k] for k in ("abstract", "keywords")}
        assert len(rep["front_matter"]["abstract"]) == 2 and len(rep["front_matter"]["keywords"]) == 1
        assert rep["not_identified"] == [] and rep["source_sha256"] == h
        for technical in ("paragraphs","tables","fields","styles","ancillary"):
            assert technical not in rep
        blob = json.dumps(rep); assert "BODY-CONTROL" not in blob and "TABLE-CONTROL" not in blob
        assert "SecretBookmark" not in blob
    full_state = run_request(FULL, sources=[src])
    assert _brief_result(full_state)["result"]["metadata"]["report"] == full
    assert hashlib.sha256(src.read_bytes()).hexdigest() == h


def test_implicit_docx_field_role_and_missing_not_invented(tmp_path):
    src = make(tmp_path / "other.docx", keywords=False)
    q = "从附件中只提取关键词"
    assert plan_request(q, sources=[src])["source_binding"]["parameters"]["requested_fields"] == ["keywords"]
    r = _brief_result(run_request(q, sources=[src]))["result"]["metadata"]["report"]
    assert r["front_matter"] == {"keywords": []} and r["not_identified"] == ["keywords"]


@pytest.mark.parametrize("q", [Q, LINT])
def test_readonly_source_is_known_and_not_a_missing_argument(tmp_path,q):
    src = make(tmp_path / "a.docx")
    plan = plan_request(q, sources=[src])
    assert plan["source_binding"]["state"] == "bound_not_executed"
    assert plan["route"]["support"]["missing_inputs"] == [] and "stdout" in plan["source_binding"]["run_output"]
    assert run_request(q, sources=[src])["status"] == "succeeded"
    assert run_request(q)["status"] == "needs_input"
    assert plan_request(q)["source_binding"]["state"] == "needs_input"


@pytest.mark.parametrize("case", ["pdf", "empty", "non-word-part", "not-docx-zip", "ambiguous"])
def test_declared_docx_does_not_accept_wrong_or_multiple_sources(tmp_path,case):
    src = tmp_path / ("wrong.pdf" if case == "pdf" else "wrong.docx")
    files = [src]
    if case == "ambiguous":
        make(src);files.append(make(tmp_path / "b.docx"))
    elif case == "empty": src.write_bytes(b"")
    else:
        with ZipFile(src, "w") as z:
            z.writestr("presentation.xml" if case == "not-docx-zip" else "word/document.xml", "<notWord/>")
    r = run_request(Q, sources=files)
    assert r["status"] == "needs_input" and "result_1" not in r["artifacts"]
    assert plan_request(Q, sources=files)["source_binding"]["input_issue"]


@pytest.mark.parametrize("q", ["提取 Word 的摘要，并翻译成英文", "提取 Word 的关键词与全部图片",
                               "只读取 Word 的摘要和关键词，再概括所有段落", "提取 Word 的摘要，不要全文结构，再另外改图"])
def test_partial_selection_does_not_disclose_body_or_imply_other_operation(tmp_path, q):
    src = make(tmp_path / "x.docx")
    state = run_request(q, sources=[src])
    assert state["status"] == "needs_input"
    assert "BODY-CONTROL" not in json.dumps(state)

def test_unclosed_inferred_abstract_cannot_publish_unrelated_body(tmp_path):
    src = tmp_path / "unmarked-tail.docx"
    d = Document(); d.add_heading("Abstract", 1)
    d.add_paragraph("An actual abstract paragraph.")
    for i in range(12): d.add_paragraph(f"UNMARKED-BODY-{i}")
    d.save(src)
    # Preserve the original role index for inspecting the ambiguity.
    assert len(build_index(src)["front_matter"]["abstract"]) == 13
    result = _brief_result(run_request(Q, sources=[src]))
    rep = result["result"]["metadata"]["report"]
    assert rep["front_matter"]["abstract"] == [] and "abstract" in rep["needs_review"]
    assert rep["not_identified"] == ["keywords"] and "UNMARKED-BODY" not in json.dumps(result)


def test_explicitly_styled_multiparagraph_abstract_at_end_is_complete(tmp_path):
    from docx.enum.style import WD_STYLE_TYPE
    src = tmp_path / "abstract-only.docx";d = Document()
    d.styles.add_style("Abstract", WD_STYLE_TYPE.PARAGRAPH)
    d.add_paragraph("First paragraph.", style="Abstract"); d.add_paragraph("Last paragraph.", style="Abstract")
    d.save(src)
    rep = _brief_result(run_request(Q, sources=[src]))["result"]["metadata"]["report"]
    assert rep["front_matter"]["abstract"] == ["First paragraph.", "Last paragraph."] and "needs_review" not in rep

@pytest.mark.parametrize("q", ["提取 Word 全文，包括摘要与关键词", "请提取 Word 的所有内容，包括标题、摘要和关键词",
                              "提取 Word 全部内容以及关键词", "从 Word 文档提取完整段落角色、摘要和关键词"])
def test_positive_whole_document_request_not_shrunk(q,tmp_path):
    src = make(tmp_path / "whole.docx")
    r = _brief_result(run_request(q, sources=[src]))
    assert r["status"] == "succeeded" and r["result"]["metadata"]["report"] == build_index(src)


@pytest.mark.parametrize("q", ["从 Word 全文中提取摘要与关键词", "提取 Word 全文中的摘要与关键词"])
def test_full_document_as_source_not_full_content_request(q,tmp_path):
    src = make(tmp_path / "phrase.docx")
    r = _brief_result(run_request(q, sources=[src]))
    assert r["result"]["metadata"]["report"]["requested_fields"] == ["abstract", "keywords"]
    assert "BODY-CONTROL" not in json.dumps(r)


def test_restriction_after_full_document_mention_does_not_disclose_body(tmp_path):
    src=make(tmp_path / "mixed.docx")
    r = _brief_result(run_request("提取 Word 所有内容，但只返回摘要", sources=[src]))
    assert r["status"] == "needs_input" and "BODY-CONTROL" not in json.dumps(r)
