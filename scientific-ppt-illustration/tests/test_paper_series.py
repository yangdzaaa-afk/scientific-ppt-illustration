# SPDX-License-Identifier: MIT
"""Portable regression cases for successive figure revisions."""

import json
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from docx import Document
from lxml import etree as ET
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Mm
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from edit_native import patch_pptx, read_inventory
from manuscript_objects import apply, inspect
from native_scripts import W
from panel_mentions import update
from paper_series import audit, register, step


def save(path, data):
    path.write_text(json.dumps(data), "utf8")
    return path


def seed(folder):
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    titles = ["Cold", "Warm"]
    panels = {}
    for i, key in enumerate(titles):
        left = Mm(15 + 90 * i)
        obj = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, Mm(30), Mm(60), Mm(40))
        obj.name = key
        label = slide.shapes.add_textbox(left, Mm(20), Mm(60), Mm(8))
        label.name = key + "_label"
        label.text_frame.text = "ab"[i] + " " + key
        panels[key] = {"name": key, "label": label.name}
    deck.save(folder / "fig.pptx")
    doc = Document()
    doc.add_paragraph("@caption")
    doc.add_paragraph("Other text. (a) Cold O2. (b) Warm O2.")
    doc.save(folder / "raw.docx")
    apply(
        folder / "raw.docx",
        {
            "objects": [
                {
                    "id": "fig",
                    "kind": "Figure",
                    "anchor": "@caption",
                    "caption": "(a) Cold O_{2}. (b) Warm O_{2}.",
                }
            ]
        },
        folder / "article.docx",
    )
    rule = {
        "bookmark": "fig",
        "reorder": True,
        "mentions": {"Cold": "({mark}) Cold O2.", "Warm": "({mark}) Warm O2."},
    }
    cfg = {
        "base": "fig.pptx",
        "slide": 1,
        "panels": panels,
        "layout": {"columns": 2},
        "documents": {"article.docx": {"source": "article.docx", "links": [rule]}},
    }
    manifest = folder / "manifest.json"
    register(save(folder / "cfg.json", cfg), manifest)
    return manifest


@pytest.fixture
def calls(monkeypatch):
    rendered = []

    def render(src, dest, **kwargs):
        rendered.append(src)
        dest.mkdir()
        Image.new("RGB", (80, 40), "white").save(dest / "page-1.png")
        return {"renderer": "test"}

    monkeypatch.setattr("figure_panels.preview", render)
    return rendered


def test_multiple_rounds(tmp_path, calls):
    manifest = seed(tmp_path)
    before = (tmp_path / "article.docx").read_bytes()
    first = tmp_path / "one"
    result = step(
        manifest,
        save(
            tmp_path / "1.json",
            {"rename": {"Cold": "Run 26"}, "order": ["Warm", "Cold"]},
        ),
        first,
    )
    assert result["review"] == []
    assert inspect(first / "article.docx")["objects"][0]["caption"].endswith(
        "(a) Warm O2. (b) Cold O2."
    )
    assert (
        Document(first / "article.docx").paragraphs[1].text
        == "Other text. (a) Cold O2. (b) Warm O2."
    )
    with ZipFile(first / "article.docx") as z:
        assert (
            len(list(ET.fromstring(z.read("word/document.xml")).iter(W + "vertAlign")))
            == 2
        )
    second = tmp_path / "two"
    step(
        first / "series.json",
        save(tmp_path / "2.json", {"order": ["Cold", "Warm"]}),
        second,
    )
    assert (
        inspect(second / "article.docx")["objects"]
        == inspect(tmp_path / "article.docx")["objects"]
    )
    assert (
        read_inventory(second / "figure.pptx")["slides"][0]["shapes"][0]["name"]
        == "Run 26"
    )
    assert (tmp_path / "article.docx").read_bytes() == before
    third = tmp_path / "three"
    report = step(
        second / "series.json",
        save(
            tmp_path / "3.json",
            {
                "documents": {
                    "article.docx": {
                        "manuscript_edits": {
                            "tracked_edits": [
                                {"anchor": "Other text", "replace": "New text"}
                            ]
                        }
                    }
                }
            },
        ),
        third,
    )
    assert report["reused_render"] and len(calls) == 2
    assert (second / "figure.pptx").read_bytes() == (third / "figure.pptx").read_bytes()
    assert len(inspect(third / "article.docx")["tracked_revisions"]) == 2
    (third / "figure.png").write_bytes(b"stale")
    step(third / "series.json", save(tmp_path / "4.json", {}), tmp_path / "four")
    assert len(calls) == 3


def test_manual_rename_and_changed_reference(tmp_path, calls):
    manifest = seed(tmp_path)
    patch_pptx(
        tmp_path / "fig.pptx",
        tmp_path / "working.pptx",
        [{"slide": 1, "name": "Warm", "rename": "Edited manually"}],
    )
    (tmp_path / "fig.pptx").write_bytes((tmp_path / "working.pptx").read_bytes())
    doc = Document(tmp_path / "article.docx")
    doc.paragraphs[0].add_run(" (a) Cold O2.")
    doc.save(tmp_path / "article.docx")
    dest = tmp_path / "result"
    r = step(manifest, save(tmp_path / "step.json", {"order": ["Warm", "Cold"]}), dest)
    assert any(f["field"] == "name" for f in r["detected"])
    assert r["review"][0]["reason"] == "missing_or_ambiguous_mention"
    assert (dest / "article.docx").read_bytes() == (
        tmp_path / "article.docx"
    ).read_bytes()
    assert (
        json.loads((dest / "series.json").read_text("utf8"))["documents"][
            "article.docx"
        ]["marks"][0]["Cold"]
        == "a"
    )


def test_caption_does_not_swallow_author_text(tmp_path):
    seed(tmp_path)
    src = tmp_path / "article.docx"
    doc = Document(src)
    doc.paragraphs[0].runs[2].text += "Important. "
    doc.save(src)
    rule = {
        "bookmark": "fig",
        "reorder": True,
        "mentions": {"Cold": "({mark}) Cold O2.", "Warm": "({mark}) Warm O2."},
    }
    report = update(
        src,
        tmp_path / "out.docx",
        rule,
        {"Cold": "a", "Warm": "b"},
        {"Cold": "b", "Warm": "a"},
        ["Warm", "Cold"],
    )
    assert report["review"]
    assert src.read_bytes() == (tmp_path / "out.docx").read_bytes()


@pytest.mark.parametrize(
    "request_data",
    [
        {"order": ["Cold", "Cold"]},
        {"order": ["Cold"]},
        {"rename": {"bad": "Name"}},
        {"documents": {"../outside.docx": {}}},
    ],
)
def test_invalid_step_does_not_publish(tmp_path, calls, request_data):
    manifest = seed(tmp_path)
    with pytest.raises(ValueError):
        step(manifest, save(tmp_path / "step.json", request_data), tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_talk_letter_changes_only(tmp_path):
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    box = slide.shapes.add_textbox(1, 1, 100, 100)
    p = box.text_frame.paragraphs[0]
    p.add_run().text = "Figure 3"
    p.add_run().text = "b (Run 26)"
    slide.notes_slide.notes_text_frame.text = "Figure 3b (Run 26)"
    src = tmp_path / "old.pptx"
    dest = tmp_path / "new.pptx"
    deck.save(src)
    report = update(
        src,
        dest,
        {"mentions": {"cold": "Figure 3{mark} (Run 26)"}},
        {"cold": "b"},
        {"cold": "d"},
        ["cold"],
    )
    assert not report["review"]
    new = Presentation(dest).slides[0]
    assert new.shapes[0].text == "Figure 3d (Run 26)"
    assert new.notes_slide.notes_text_frame.text == "Figure 3b (Run 26)"


def test_audit_resolves_each_round_and_detects_stale_text(tmp_path, calls):
    seed_path = seed(tmp_path)
    step(
        seed_path,
        save(tmp_path / "swap.json", {"order": ["Warm", "Cold"]}),
        tmp_path / "new",
    )
    binding = save(
        tmp_path / "binding.json",
        {
            "sources": {"experiment": "cfg.json"},
            "objects": {
                "cold": {
                    "inputs": ["experiment"],
                    "word": {"document": "main", "bookmark": "fig"},
                }
            },
            "documents": {"main": {"source": "article.docx"}},
        },
    )
    before = audit(seed_path, binding)
    path = tmp_path / "new" / "series.json"
    after = audit(path, binding, save(tmp_path / "before.json", before))
    assert not after["review"] and after["round"] == 1
    dest = tmp_path / "new" / "article.docx"
    orig = (tmp_path / "article.docx").read_bytes()
    dest.write_bytes(orig)
    stale = audit(path, binding)
    assert stale["review"][0]["reason"] == "missing_or_ambiguous_mention"
    assert dest.read_bytes() == orig


def test_unconfirmed_changes_persist_until_reviewed(tmp_path, calls):
    path = seed(tmp_path)
    state = json.loads(path.read_text())
    state["pending"] = {"1-1": {"panel": "Cold", "reason": "check"}}
    save(path, state)
    report = step(path, save(tmp_path / "empty.json", {}), tmp_path / "first")
    assert report["pending"] == state["pending"]
    current = tmp_path / "first" / "series.json"
    with pytest.raises(ValueError, match="explicit author"):
        step(
            current,
            save(tmp_path / "bad.json", {"resolved": {"1-1": " "}}),
            tmp_path / "fail",
        )
    notes = {"1-1": "Checked with author"}
    report = step(
        current, save(tmp_path / "ok.json", {"resolved": notes}), tmp_path / "next"
    )
    assert not report["pending"] and report["resolved"] == notes


def test_do_not_rewrite_hidden_text(tmp_path):
    doc = Document()
    doc.add_paragraph().add_run("Figure 1b").font.hidden = True
    src = tmp_path / "hidden.docx"
    doc.save(src)
    dest = tmp_path / "new.docx"
    result = update(
        src,
        dest,
        {"mentions": {"cold": "Figure 1{mark}"}},
        {"cold": "b"},
        {"cold": "d"},
        ["cold"],
    )
    assert result["review"] and dest.read_bytes() == src.read_bytes()
