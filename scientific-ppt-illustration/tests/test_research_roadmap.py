# SPDX-License-Identifier: MIT
"""Regression checks for source tracking, PDF regions and editable talk slides."""

import json
from pathlib import Path
import sys

from docx import Document
from openpyxl import Workbook
from PIL import Image
from pptx import Presentation
from pptx.util import Mm
import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from academic_talk import build
from manuscript_objects import apply
from manuscript_review import evaluate
from paper_pdf_regions import compare, export, locate


def test_source_change_flags_only_bound_object_and_reference_check(tmp_path):
    source = tmp_path / "template.docx"
    manuscript = tmp_path / "main.docx"
    document = Document()
    document.add_paragraph("Test at 5 °C")
    document.add_paragraph("@caption")
    document.save(source)
    apply(
        source,
        {"objects": [{"anchor": "@caption", "id": "fig_rde", "kind": "Figure"}]},
        manuscript,
    )
    curve = tmp_path / "curve.csv"
    curve.write_text("E,I\n0,1\n", encoding="utf-8")
    grid = tmp_path / "grid.csv"
    grid.write_text("x,y\n0,1\n", encoding="utf-8")
    spec = {
        "sources": {"curve": curve.name, "grid": grid.name},
        "objects": {
            "figure": {
                "inputs": ["curve"],
                "word": {"document": "main", "bookmark": "fig_rde"},
            },
            "grid_figure": {"inputs": ["grid"]},
        },
        "documents": {
            "main": {
                "source": manuscript.name,
                "review": [{"find": "5 °C", "expected": 1}],
            }
        },
    }
    before = evaluate(spec, root=tmp_path)
    assert before["review"] == []
    curve.write_text("E,I\n0,2\n", encoding="utf-8")
    after = evaluate(spec, root=tmp_path, previous=before)
    assert after["changed_sources"] == ["curve"]
    assert after["objects"]["figure"]["word"]["number"] == "1"
    assert after["objects"]["figure"]["requires_review"]
    assert not after["objects"]["grid_figure"]["requires_review"]


def test_pdf_caption_not_assigned_to_adjacent_table_and_vector_clip_roundtrips(
    tmp_path,
):
    pathname, cropped = tmp_path / "original.pdf", tmp_path / "cropped.pdf"
    raster = tmp_path / "image.png"
    Image.new("RGB", (300, 140), "navy").save(raster)
    with pymupdf.open() as document:
        page = document.new_page(width=600, height=800)
        page.insert_image(pymupdf.Rect(40, 30, 340, 170), filename=raster)
        page.insert_text((40, 186), "Figure 1. Measurements")
        page.insert_text((40, 207), "Table 1. Conditions")
        for height in (220, 240, 270):
            page.draw_line((40, height), (340, height), width=1)
        page.insert_text((50, 235), "Temperature")
        page.insert_text((50, 255), "25 C")
        document.save(pathname)
    rows = locate(pathname)["items"]
    assert rows[0]["artwork_candidates"][0]["source"] == "image"
    rule = rows[1]["artwork_candidates"][0]
    assert rule["source"] == "table_rules"
    assert rule["box_pt"] == [40, 220, 340, 270]
    export(pathname, 1, rule["box_pt"], cropped)
    report = compare(pathname, cropped, (1, rule["box_pt"]), (1, [0, 0, 300, 50]))
    assert report["same_visible_text"]
    assert "Temperature" in report["final_text"]
    assert report["mean_rgb_difference"] < 0.02


def test_talk_preserves_native_shapes_notes_and_template(tmp_path):
    template, donor, config, out = (
        tmp_path / f for f in ("template.pptx", "donor.pptx", "talk.json", "talk.pptx")
    )
    base = Presentation()
    base.slides.add_slide(base.slide_layouts[6]).shapes.add_textbox(
        Mm(5), Mm(5), Mm(60), Mm(10)
    ).text = "Prior slide"
    base.save(template)
    layout = Presentation()
    label = layout.slides.add_slide(layout.slide_layouts[6]).shapes.add_textbox(
        Mm(5), Mm(5), Mm(60), Mm(10)
    )
    label.text = "Editable label"
    layout.save(donor)
    original = template.read_bytes()
    config.write_text(
        json.dumps(
            {
                "template": template.name,
                "slides": [
                    {
                        "title": "Results",
                        "artwork": [
                            {
                                "id": "native_science",
                                "kind": "native",
                                "source": donor.name,
                            }
                        ],
                        "citation": "Source DOI",
                        "notes": "Discussion",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    assert build(config, out)["slides"] == 2
    assert template.read_bytes() == original
    result = Presentation(out)
    shape = next(s for s in result.slides[1].shapes if s.name == "native_science")
    assert shape.shapes[0].text == "Editable label"
    assert "Source DOI" in result.slides[1].notes_slide.notes_text_frame.text


def test_review_checks_native_cells_and_sample_colors(tmp_path):
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE

    book = Workbook()
    book.active.title = "Conditions"
    book.active["A1"] = "Scan rate (mV/s)"
    book.active["A2"] = 10.001
    book.active["A3"] = "=A2*2"
    xlsx = tmp_path / "conditions.xlsx"
    book.save(xlsx)
    deck = tmp_path / "legend.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Mm(4), Mm(4), Mm(8), Mm(8))
    shape.name = "Sample A"
    shape.fill.solid()
    shape.fill.fore_color.rgb = RGBColor.from_string("204681")
    prs.save(deck)

    manifest = {
        "sources": {"conditions": xlsx.name, "legend": deck.name},
        "objects": {"figure": {"inputs": ["conditions", "legend"]}},
        "documents": {},
        "cells": [
            {
                "source": "conditions",
                "sheet": "Conditions",
                "cell": "A1",
                "expected": "Scan rate (mV/s)",
            },
            {
                "source": "conditions",
                "sheet": "Conditions",
                "cell": "A2",
                "expected": 10,
                "tolerance": 0.01,
            },
            {
                "source": "conditions",
                "sheet": "Conditions",
                "cell": "A3",
                "expected": 20,
            },
        ],
        "colors": [
            {"source": "legend", "slide": 1, "name": "Sample A", "rgb": "#204681"}
        ],
    }
    report = evaluate(manifest, root=tmp_path)
    assert [row["status"] for row in report["checks"]["cells"]] == [
        "found",
        "found",
        "blank_or_uncached",
    ]
    assert report["checks"]["colors"][0]["status"] == "found"
    assert [row["check"] for row in report["review"]] == ["cells"]


def test_review_compares_workbook_to_word_text_and_table(tmp_path):
    data = tmp_path / "conditions.xlsx"
    book = Workbook()
    book.active.append(["Scan rate (mV/s)", "Potential", "Temperature (°C)"])
    book.active.append([10, 850, 25])
    book.active.append(["=A2*2"])
    book.save(data)

    main = tmp_path / "main.docx"
    doc = Document()
    table = doc.add_table(rows=2, cols=2)
    for i, label in enumerate(("Temperature (K)", "Scan rate (V/s)")):
        table.cell(0, i).text = label
    table.cell(1, 0).text = "298.15"
    table.cell(1, 1).text = "0.0101"
    doc.save(main)

    si = tmp_path / "si.docx"
    doc = Document()
    line = doc.add_paragraph("Scan rate: 1 × 10")
    line.add_run("−2").font.superscript = True
    line.add_run(" V s")
    line.add_run("−1").font.superscript = True
    line.add_run(".")
    doc.add_paragraph("Potential: 0.850 V vs SHE.")
    doc.add_paragraph("Potential range: 0.8–0.9 V vs RHE.")
    doc.add_paragraph("Temperature: 25 °C.")
    doc.add_paragraph("Temperature: 298.15 K.")
    doc.save(si)

    def reference(cell, **unit):
        return {"source": "raw", "sheet": "Sheet", "cell": cell, **unit}

    def tab(column):
        return {
            "document": "main",
            "table": 1,
            "row": 2,
            "column": column,
            "unit_row": 1,
        }

    spec = {
        "sources": {"raw": data.name},
        "objects": {"conditions": {"inputs": ["raw"]}},
        "documents": {"main": {"source": main.name}, "si": {"source": si.name}},
        "quantities": [
            {
                "id": "scan_rate",
                "reference": reference("A2", unit_cell="A1"),
                "observations": [tab(2), {"document": "si", "prefix": "Scan rate: "}],
                "tolerance": 0.05,
            },
            {
                "id": "temperature",
                "reference": reference("C2", unit_cell="C1"),
                "observations": [tab(1), {"document": "si", "prefix": "Temperature: "}],
            },
            {
                "id": "potential",
                "reference": reference("B2", unit="mV vs RHE"),
                "observations": [
                    {"document": "si", "prefix": "Potential: "},
                    {"document": "si", "prefix": "Potential range: "},
                ],
            },
            {
                "id": "uncached",
                "reference": reference("A3", unit_cell="A1"),
                "observations": [tab(2)],
            },
        ],
    }
    before = [path.read_bytes() for path in (data, main, si)]
    report = evaluate(spec, root=tmp_path)
    rows = report["checks"]["quantities"]
    assert [[item["status"] for item in row["observations"]] for row in rows] == [
        ["different", "found"],
        ["found", "missing_or_ambiguous_text"],
        ["unit_mismatch", "not_scalar"],
        ["reference_unavailable"],
    ]
    assert rows[0]["observations"][0]["difference"] == "0.1"
    assert float(rows[1]["observations"][0]["converted"]) == 25
    assert rows[3]["reference"]["status"] == "blank_or_uncached"
    assert [item["check"] for item in report["review"]] == ["quantities"] * 4
    assert before == [path.read_bytes() for path in (data, main, si)]
