# SPDX-License-Identifier: MIT
import sys
from pathlib import Path

from docx import Document
from pptx import Presentation
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from document_audit import audit


def test_document_audit_combines_word_and_ppt_changes(tmp_path):
    source = tmp_path / "source.docx"
    revised = tmp_path / "revised.docx"
    Document().save(source)
    doc = Document()
    doc.add_paragraph("Changed")
    doc.save(revised)
    old_ppt = tmp_path / "old.pptx"
    new_ppt = tmp_path / "new.pptx"
    old_deck = Presentation()
    old_deck.slides.add_slide(old_deck.slide_layouts[6])
    old_deck.save(old_ppt)
    deck = Presentation()
    deck.slides.add_slide(deck.slide_layouts[6])
    deck.slides.add_slide(deck.slide_layouts[6])
    deck.save(new_ppt)
    request = {"series": str(tmp_path / "series.json"),
               "word": {"before": str(source), "after": str(revised)},
               "ppt": {"before": str(old_ppt), "after": str(new_ppt)}}
    (tmp_path / "series.json").write_text("{}", "utf8")
    report = audit(request)
    assert report["status"] == "review_required"
    assert set(report["checks"]) == {"word", "ppt"}
    assert any(row["source"] == "Word" for row in report["review"])
    assert any(row["source"] == "PowerPoint" for row in report["review"])


def test_audit_distinguishes_uninspected_bytes_from_identical_files(tmp_path):
    before, after = tmp_path / "a.docx", tmp_path / "b.docx"
    document = Document()
    document.save(before)
    document.core_properties.title = "Change outside the main document story"
    document.save(after)
    report = audit({"word":{"before":"a.docx","after":"b.docx"}}, root=tmp_path)
    assert report["status"] == "no_findings"
    assert report["byte_identical"] == {"word":False}
    assert audit({"word":{"before":"a.docx","after":"a.docx"}}, root=tmp_path)["status"] == "identical"
    with pytest.raises(ValueError, match="at least one"):
        audit({}, root=tmp_path)


def test_audit_reports_pending_scientific_review_with_issue_id(tmp_path, monkeypatch):
    for filename in ("bindings.json","series.json"):
        (tmp_path / filename).write_text("{}","utf8")
    monkeypatch.setattr("document_audit.audit_series",lambda *args: {
        "review": [], "pending":{"1-2":{"panel":"cold","reason":"changed_data"}}
    })
    report = audit({"series":"series.json","bindings":"bindings.json"}, root=tmp_path)
    assert report["status"] == "review_required"
    assert report["review"][0]["id"] == "1-2"
