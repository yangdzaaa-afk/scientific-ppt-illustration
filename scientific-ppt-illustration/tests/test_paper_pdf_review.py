# SPDX-License-Identifier: MIT
"""Portable publication checks with a synthetic figure and manuscript."""

from hashlib import sha256
from pathlib import Path
import json
import sys

import pymupdf
import pytest
from PIL import Image
from docx import Document
from lxml import etree

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from native_scripts import W
from paper_pdf_review import review
from paper_pdf_restore import restore


def source(tmp_path, shared=False, wrong=False):
    png, small, word, pdf = [
        tmp_path / name for name in ("src.png", "small.png", "text.docx", "paper.pdf")
    ]
    image = Image.new("RGB", (400, 200), "navy")
    image.save(png)
    if wrong:
        image = Image.new("RGB", image.size, "orange")
    image.resize((100, 50)).save(small)
    doc = Document()
    p = doc.add_paragraph("O")
    p.add_run("2").font.subscript = True
    doc.add_paragraph("Missing σ")
    p = doc.add_paragraph()
    etree.SubElement(p._p, W + "bookmarkStart", {W + "name": "fig", W + "id": "1"})
    p.add_run().add_picture(str(png))
    etree.SubElement(p._p, W + "bookmarkEnd", {W + "id": "1"})
    doc.save(word)
    with pymupdf.open() as file:
        page = file.new_page()
        page.insert_text((60, 30), "O2", fontsize=9)
        page.draw_line((60, 31), (140, 31), width=0.7)
        xref = page.insert_image((60, 50, 96, 122), filename=str(small), rotate=90)
        if shared:
            page.insert_image((60, 150, 96, 222), xref=xref, rotate=90)
        file.save(pdf)
    return dict(
        pdf=pdf,
        word=word,
        output=tmp_path / "result.pdf",
        xref=xref,
        bookmark="fig",
        pdf_sha256=sha256(pdf.read_bytes()).hexdigest(),
        image_sha256=sha256(png.read_bytes()).hexdigest(),
    )


def test_export_parts_and_warnings(tmp_path):
    data = source(tmp_path)
    folder = tmp_path / "parts"
    report = review(
        data["pdf"],
        word=data["word"],
        min_ppi=300,
        min_pt=10,
        extract=folder,
        pages=[1],
    )
    json.dumps(report, allow_nan=False)
    assert {r["issue"] for r in report["review"]} == {
        "unmatched_text",
        "symbol_deficits",
        "script_deficits",
        "small_type",
        "image_resolution",
        "check_font_embedding",
    }
    assert report["pages"][0]["images"][0]["ppi"] == [100, 100]
    assert report["pages"][0]["stroke_pt"] == [0.7]
    assert report["word"]["symbol_deficits"][0]["symbol"] == "σ"
    assert {p.stem for p in (folder / "page-1").iterdir()} == {
        "paths",
        "text",
        "images",
        "image-" + str(data["xref"]),
    }
    with pytest.raises(FileExistsError):
        review(data["pdf"], extract=folder)
    with pytest.raises(ValueError):
        review(data["pdf"], extract=tmp_path / "bad", pages=[2])
    assert not (tmp_path / "bad").exists()


def test_restoration_preserves_layout(tmp_path):
    data = source(tmp_path)
    summary = restore(**data)
    assert summary["after"]["ppi"] == [400, 400]
    assert summary["before"]["box_pt"] == summary["after"]["box_pt"]
    assert sha256(data["pdf"].read_bytes()).hexdigest() == data["pdf_sha256"]
    with pytest.raises(ValueError):
        restore(**data)


@pytest.mark.parametrize(
    "case", ["shared", "wrong", "xref", "pdf_sha256", "image_sha256", "bookmark"]
)
def test_decline_unknown_or_mismatched_image(tmp_path, case):
    data = source(tmp_path, shared=case == "shared", wrong=case == "wrong")
    if case in data:
        data[case] = 0 if case == "xref" else "bad"
    with pytest.raises(ValueError):
        restore(**data)
    assert not data["output"].exists()


@pytest.mark.parametrize(
    "variant,missing",
    [
        ("complete", []),
        ("no_lower", ["0"]),
        ("wrong_upper", ["t"]),
        ("swapped", ["0", "t"]),
        ("wrong_page", ["0", "t"]),
        ("distant", ["0", "t"]),
        ("no_operator", ["0", "t"]),
    ],
)
def test_native_integral_needs_the_right_neighbouring_glyph(tmp_path, variant, missing):
    from word_math import equation

    src = tmp_path / "integral.docx"
    pdf = tmp_path / "integral.pdf"
    word = Document()
    p = word.add_paragraph()
    p._p.append(equation({"nary": ["∫", "0", "t", "I dt"]}))
    word.save(src)
    with pymupdf.open() as d:
        page = d.new_page()
        if variant != "no_operator":
            page.insert_text((60, 100), "∫", fontsize=12, fontname="china-s")
        if variant == "wrong_page":
            page = d.new_page()
        if variant != "no_lower":
            page.insert_text(
                (250 if variant == "distant" else 66, 110),
                "t" if variant == "swapped" else "0",
                fontsize=8,
            )
        page.insert_text(
            (250 if variant == "distant" else 69, 89),
            "0" if variant == "swapped" else "x" if variant == "wrong_upper" else "t",
            fontsize=8,
        )
        # Same characters elsewhere must not hide missing limits.
        page.insert_text((70, 200), "t 0", fontsize=8)
        d.save(pdf)
    result = review(pdf, word=src)["word"]
    assert [item["text"] for item in result["script_deficits"]] == missing
    assert [
        item["text"] for item in result["integral_limits"] if not item["matched"]
    ] == missing


def test_placement_reports_downsampling_and_resolution(tmp_path):
    files = source(tmp_path)
    report = review(
        files["pdf"],
        word=files["word"],
        min_ppi=300,
        figures={"fig": {"page": 1, "box_pt": [60, 50, 96, 122]}},
    )
    match = report["figures"][0]
    assert match["content"] == "similar"
    assert {
        "physical_size_changed",
        "downsampled",
        "image_resolution",
        "transformed",
    } <= set(match["issues"])
    assert match["placement"]["ppi"] == [100, 100]
    assert "position_changed" not in match["issues"]
    assert match["image_sha256"] == files["image_sha256"]


def test_swapped_figure_and_correct_alternative(tmp_path):
    files = source(tmp_path, wrong=True)
    pdf = tmp_path / "swapped.pdf"
    with pymupdf.open(files["pdf"]) as doc:
        doc[0].insert_image((60, 200, 460, 400), filename=str(tmp_path / "src.png"))
        doc.save(pdf)

    def check(**rule):
        return review(pdf, word=files["word"], figures={"fig": rule})["figures"][0]

    mismatch = check(page=1, box_pt=[60, 50, 96, 122])
    assert mismatch["content"] == "different"
    assert "content_mismatch" in mismatch["issues"]
    assert mismatch["alternate_placements"][0]["box_pt"] == (60, 200, 460, 400)
    shifted = check(page=1, box_pt=[60, 180, 460, 380])
    assert shifted["issues"] == ["position_changed"]
    good = check(page=1, box_pt=[60, 200.2, 460, 400])
    assert not good["issues"]
    assert good["content"] == "identical_rgb"
    assert check()["placement"] == good["placement"]


def test_no_guess_when_bookmark_or_placement_is_ambiguous(tmp_path):
    files = source(tmp_path, shared=True)
    report = review(files["pdf"], word=files["word"], figures={"fig": {}, "other": {}})
    assert report["figures"][0]["issues"] == ["ambiguous_placement"]
    assert report["figures"][1]["issues"] == ["missing_or_ambiguous_bookmark"]
    assert len([r for r in report["review"] if r["issue"] == "figure_check"]) == 2


@pytest.mark.parametrize(
    "rule",
    [
        {"page": 0},
        {"box_pt": [1, 2, 3, 4]},
        {"page": 1, "box_pt": [3, 5, 1, 2]},
        {"page": 1, "box_pt": [1, 2, 3, 4], "tolerance_pt": -1},
        {"name": "x"},
    ],
)
def test_invalid_figure_rule(tmp_path, rule):
    files = source(tmp_path)
    with pytest.raises(ValueError):
        review(files["pdf"], word=files["word"], figures={"fig": rule})
