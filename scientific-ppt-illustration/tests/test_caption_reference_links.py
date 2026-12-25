# SPDX-License-Identifier: MIT
"""Read-only joint manuscript/SI checks must follow references inside captions."""
import sys
from pathlib import Path

from docx import Document

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from manuscript_semantics import build_index
from scientific_ppt import run_request


def test_joint_word_audit_checks_cross_document_caption_references_without_self_citation(tmp_path):
    main, si = tmp_path / "main.docx", tmp_path / "si.docx"
    doc = Document()
    doc.add_paragraph("Results", style="Heading 1")
    doc.add_paragraph("The observation is summarized in Figure 1.")
    doc.add_paragraph("Figure 1. Compare Figures S1 and S99 with Table S1.")
    doc.save(main)
    supp = Document()
    supp.add_paragraph("Supporting Information", style="Heading 1")
    supp.add_paragraph("Figure S1. See Fig. 1 for the complete series.")
    supp.add_paragraph("Table S1. Reference measurements; compare Fig. 9.")
    supp.save(si)
    before = [p.read_bytes() for p in (main, si)]
    state = run_request("按 JACS 的投稿要求检查正文和 SI", sources=[main, si])
    assert state["status"] == "succeeded"
    rep = state["artifacts"]["result_1"]["metadata"]["report"]
    for r, label in ((rep,"S99"),(rep["companion"],"9")):
        missing = [m for m in r["findings"] if m["code"] == "missing_caption"]
        assert [m["label"] for m in missing] == [label]
        assert missing[0]["context"] == "caption"
    # An entry in a caption is not evidence of citation in running text.
    assert any(m["code"] == "unreferenced_caption" and m["label"] == "S1"
               for m in rep["companion"]["findings"])
    assert [p.read_bytes() for p in (main, si)] == before


def test_leading_hyphen_range_does_not_invent_a_caption(tmp_path):
    main, si = tmp_path / "main.docx", tmp_path / "si.docx"
    d=Document()
    d.add_paragraph("Results", style="Heading 1")
    d.add_paragraph("Figure S1-S3 show the control data.")
    d.save(main)
    d=Document()
    d.add_paragraph("Figure S2 - Control.")
    d.add_paragraph("Figure S3. Replicate.")
    d.save(si)
    scoped=build_index(main)
    assert scoped["paragraphs"][1]["role"] != "Figure"
    assert build_index(si)["paragraphs"][0]["role"] == "Figure"
    result=run_request("按 JACS 的投稿要求检查正文和 SI",sources=[main,si])
    findings=result["artifacts"]["result_1"]["metadata"]["report"]["findings"]
    assert [f["label"] for f in findings if f["code"] == "missing_caption"] == ["S1"]
