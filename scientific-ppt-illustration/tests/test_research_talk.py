# SPDX-License-Identifier: MIT
"""Build source-linked talks without an Office process."""

import json
from pathlib import Path
import sys

from docx import Document
from PIL import Image
from pptx import Presentation
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import research_talk
from manuscript_objects import apply


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


def fixture(root):
    d = root / "data"
    d.mkdir()
    doc = Document()
    doc.add_paragraph("@fig")
    doc.save(d / "blank.docx")
    apply(
        d / "blank.docx",
        {
            "objects": [
                {
                    "anchor": "@fig",
                    "kind": "Figure",
                    "id": "cell",
                    "caption": "O_{2} scan.",
                }
            ]
        },
        d / "paper.docx",
    )
    (d / "data.csv").write_text("T\n298\n", encoding="utf8")
    write(
        d / "bindings.json",
        {
            "sources": {"run": "data.csv"},
            "documents": {"main": {"source": "paper.docx"}},
            "objects": {
                "figure": {
                    "inputs": ["run"],
                    "word": {"document": "main", "bookmark": "cell"},
                    "origin": {"panel": "1/plot", "deck": "donor.pptx"},
                }
            },
        },
    )
    Image.new("RGB", (160, 90), "white").save(root / "image.png")
    config = {
        "mode": "literature",
        "bindings": "data/bindings.json",
        "citations": {"figure": "Author (2025)"},
        "artwork": {"figure": {"source": "image.png", "label": "O_{2}"}},
        "slides": [
            {
                "section": "results",
                "bullets": [{"object": "figure", "scope": "paragraph"}],
                "artwork": ["figure"],
                "notes": "Read conditions.",
            }
        ],
    }
    return config


def test_roundtrip(tmp_path):
    config = fixture(tmp_path)
    template = Presentation()
    template.slides.add_slide(template.slide_layouts[6])
    template.save(tmp_path / "template.pptx")
    config["template"] = "template.pptx"
    write(tmp_path / "request.json", config)
    out = tmp_path / "talk"
    report = research_talk.build(tmp_path / "request.json", out)
    assert report["slides"][0]["slide"] == 2
    assert report["slides"][0]["excerpts"][0]["paragraph"] == 1
    assert str(tmp_path / "data/data.csv") in report["source_sha256"]
    deck = Presentation(out / "talk.pptx")
    slide = deck.slides[1]
    body = next(s for s in slide.shapes if s.name == "_talk_body")
    assert "Figure 1. O2 scan." in body.text
    assert 'baseline="-25000"' in body._element.xml
    assert "Author (2025)" in slide.notes_slide.notes_text_frame.text
    assert "Read conditions." in slide.notes_slide.notes_text_frame.text
    assert json.loads((out / "sources.json").read_text("utf8")) == report
    assert not report["review"]
    with pytest.raises(FileExistsError):
        research_talk.build(tmp_path / "request.json", out)


@pytest.mark.parametrize("mode", list(research_talk.SECTIONS))
def test_mode_templates(tmp_path, mode):
    config = fixture(tmp_path)
    config["mode"] = mode
    config.pop("citations")
    config.pop("artwork")
    config["slides"][0]["section"] = next(iter(research_talk.SECTIONS[mode]))
    config["slides"][0]["bullets"] = [{"object": "figure"}]
    (tmp_path / "data/donor.pptx").write_bytes(b"only plan")
    write(tmp_path / "request.json", config)
    out = tmp_path / "output"
    report = research_talk.build(tmp_path / "request.json", out, plan_only=True)
    planned = json.loads((out / "plan.json").read_text("utf8"))["slides"][0]
    assert planned["bullets"] == ["Figure 1"]
    assert planned["artwork"][0]["panel"] == "1/plot"
    assert planned["artwork"][0]["kind"] == "origin"
    assert report["review"] == [{"position": 1, "reason": "missing_citation"}]
    assert not (out / "talk.pptx").exists()


def test_missing_or_changed_source(tmp_path, monkeypatch):
    config = fixture(tmp_path)
    path = tmp_path / "request.json"
    output = tmp_path / "output"
    write(path, config)

    def change(*args):
        (tmp_path / "data/data.csv").write_text("T\n299", encoding="utf8")
        return {"slides": 1}

    monkeypatch.setattr(research_talk.academic_talk, "build", change)
    with pytest.raises(ValueError, match="source changed"):
        research_talk.build(path, output)
    assert not output.exists()
    doc = Document()
    doc.add_paragraph("Figure 1. Unrelated text")
    doc.save(tmp_path / "data/paper.docx")
    with pytest.raises(ValueError, match="bookmark"):
        research_talk.build(path, output)
    assert not output.exists()
