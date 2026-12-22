# SPDX-License-Identifier: MIT
import sys
from pathlib import Path

from docx import Document
from pptx import Presentation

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
