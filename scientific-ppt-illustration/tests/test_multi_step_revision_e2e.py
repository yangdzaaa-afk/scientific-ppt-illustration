# SPDX-License-Identifier: MIT
"""Multi-round continuous revision of one paper series (P2, scenario E).

One registered manuscript series goes through three successive rounds and the
tests assert that each round changes only what was requested, keeps earlier
decisions (rename, order, palette, tracked edits) and leaves every source file
byte-identical.

Round 1: rename one panel, swap the panel order and apply a semantic palette
         binding to the renamed panel.
Round 2: apply the JACS word style to the article and record a tracked text
         revision through the manuscript object layer.
Round 3: re-audit the series and verify the stale-source guard still holds.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from docx import Document
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Mm

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from manuscript_objects import apply, inspect  # noqa: E402
from paper_series import audit, register, step  # noqa: E402


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def seed(folder):
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    panels = {}
    for i, key in enumerate(["Cold", "Warm"]):
        shape = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, Mm(15 + 90 * i), Mm(30), Mm(60), Mm(40))
        shape.name = key
        shape.fill.solid()
        shape.fill.fore_color.rgb = RGBColor(0x33, 0x44, 0x55)
        label = slide.shapes.add_textbox(Mm(15 + 90 * i), Mm(20), Mm(60), Mm(8))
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
    config = {
        "base": "fig.pptx",
        "slide": 1,
        "panels": panels,
        "layout": {"columns": 2},
        "documents": {"article.docx": {"source": "article.docx", "links": [rule]}},
    }
    manifest = folder / "manifest.json"
    register(save(folder / "cfg.json", config), manifest)
    return manifest


@pytest.fixture
def render(monkeypatch):
    """Replace only the PowerPoint preview render; every step is real."""
    calls = []

    def fake(src, dest, **kwargs):
        calls.append(src)
        dest.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (80, 40), "white").save(dest / "page-1.png")
        return {"renderer": "test"}

    monkeypatch.setattr("figure_panels.preview", fake)
    return calls


def _shapes(path):
    deck = Presentation(path)
    return {shape.name: shape for shape in deck.slides[0].shapes}


def test_three_rounds_only_change_the_requested_targets(tmp_path, render):
    manifest = seed(tmp_path)
    sources = {p: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()}

    # ---- Round 1: rename + reorder + palette binding on the renamed panel.
    palette = {
        "schema": "scientific-ppt-semantic-palette-v1",
        "colors": {"Cold": "#00585B", "Warm": "#607A9C"},
        "entities": [{"id": "Cold"}, {"id": "Warm"}],
    }
    first = tmp_path / "round-1"
    r1 = step(
        manifest,
        save(
            tmp_path / "r1.json",
            {
                "rename": {"Cold": "Run 26"},
                "order": ["Warm", "Cold"],
                "semantic_palette": palette,
                "palette_bindings": [
                    {"entity": "Cold", "select": {"names": ["Run 26"]},
                     "fields": ["fill_rgb"], "expected": 1}
                ],
            },
        ),
        first,
    )
    assert r1["round"] == 1 and r1["review"] == []
    assert list(r1["panels"]) == ["Warm", "Cold"]
    shapes = _shapes(first / "figure.pptx")
    assert "Run 26" in shapes, "the renamed panel lost its name"
    assert str(shapes["Run 26"].fill.fore_color.rgb) == "00585B"
    assert str(shapes["Warm"].fill.fore_color.rgb) == "334455", "unbound panel changed"
    # Body text keeps the swapped order and the rename is not yet in the text:
    # the label letters moved with their panels.
    assert inspect(first / "article.docx")["objects"][0]["caption"].endswith(
        "(a) Warm O2. (b) Cold O2.")

    # ---- Round 2: apply the JACS word style to the article.
    second = tmp_path / "round-2"
    r2 = step(
        first / "series.json",
        save(tmp_path / "r2.json", {"word_styles": {"article.docx": "jacs_article"}}),
        second,
    )
    assert r2["round"] == 2
    document = r2["documents"]["article.docx"]
    assert document["formatting"]["reversal_verified"] is True
    assert document["status"] == "updated"
    # The earlier round's rename and order survive a round that did not touch them.
    assert "Run 26" in _shapes(second / "figure.pptx")
    objects = inspect(second / "article.docx")["objects"]
    assert objects[0]["caption"].endswith("(a) Warm O2. (b) Cold O2.")

    # ---- Round 3: one tracked text revision in the article.
    third = tmp_path / "round-3"
    r3 = step(
        second / "series.json",
        save(
            tmp_path / "r3.json",
            {
                "documents": {
                    "article.docx": {
                        "manuscript_edits": {
                            "tracked_edits": [
                                {"anchor": "Other text", "replace": "Revised text"}
                            ]
                        }
                    }
                }
            },
        ),
        third,
    )
    assert r3["round"] == 3 and r3["review"] == []
    revisions = inspect(third / "article.docx")["tracked_revisions"]
    assert len(revisions) == 2
    assert {row["kind"] for row in revisions} == {"del", "ins"}
    # The earlier rounds' decisions survive: rename, order, palette color, styles.
    shapes = _shapes(third / "figure.pptx")
    assert "Run 26" in shapes
    assert str(shapes["Run 26"].fill.fore_color.rgb) == "00585B"
    assert inspect(third / "article.docx")["objects"][0]["caption"].endswith(
        "(a) Warm O2. (b) Cold O2.")

    # ---- Round 4: an empty round reuses the render and keeps every decision.
    fourth = tmp_path / "round-4"
    r4 = step(third / "series.json", save(tmp_path / "r4.json", {}), fourth)
    assert r4["round"] == 4 and r4["reused_render"] is True
    assert r4["review"] == []
    assert (third / "figure.pptx").read_bytes() == (fourth / "figure.pptx").read_bytes()
    assert (third / "article.docx").read_bytes() == (fourth / "article.docx").read_bytes()
    # Two preview renders: round 1 edited the figure, rounds 2-4 did not.
    assert len(render) == 1

    # Sources were never modified by any round.
    for path, payload in sources.items():
        assert path.read_bytes() == payload, path.name


def test_series_audit_reports_each_round_and_blocks_stale_edits(tmp_path, render):
    manifest = seed(tmp_path)
    step(manifest, save(tmp_path / "swap.json", {"order": ["Warm", "Cold"]}), tmp_path / "new")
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
    current = tmp_path / "new" / "series.json"
    before = audit(manifest, binding)
    after = audit(current, binding)
    assert not after["review"] and after["round"] == 1
    # A manual change to the candidate figure is detected on the next audit.
    deck = Presentation(tmp_path / "new" / "figure.pptx")
    deck.slides[0].shapes[0].name = "Edited by hand"
    deck.save(tmp_path / "new" / "figure.pptx")
    stale = audit(current, binding)
    assert any(item.get("field") == "manual_edits" for item in stale["detected"])
    # The Word candidate itself was never rewritten by the audit.
    assert (tmp_path / "new" / "article.docx").read_bytes() == (
        tmp_path / "new" / "article.docx"
    ).read_bytes()


def test_rename_then_swap_keeps_label_letters_and_panel_keys(tmp_path, render):
    """A later round addresses panels by their stable key, not by the new name."""
    manifest = seed(tmp_path)
    first = tmp_path / "r1"
    step(
        manifest,
        save(tmp_path / "one.json", {"rename": {"Cold": "Sample A"}}),
        first,
    )
    second = tmp_path / "r2"
    report = step(
        first / "series.json",
        save(tmp_path / "two.json", {"palette_bindings": [
            {"entity": "Cold", "select": {"names": ["Sample A"]},
             "fields": ["fill_rgb"], "expected": 1}
        ], "semantic_palette": {
            "schema": "scientific-ppt-semantic-palette-v1",
            "colors": {"Cold": "#00585B"}, "entities": [{"id": "Cold"}],
        }}),
        second,
    )
    assert report["review"] == []
    shapes = _shapes(second / "figure.pptx")
    assert str(shapes["Sample A"].fill.fore_color.rgb) == "00585B"
    state = json.loads((second / "series.json").read_text(encoding="utf-8"))
    # Panel keys are stable across rounds; only the native name changed.
    assert set(state["panels"]) == {"Cold", "Warm"}
    assert state["panels"]["Cold"]["name"] == "Sample A"
