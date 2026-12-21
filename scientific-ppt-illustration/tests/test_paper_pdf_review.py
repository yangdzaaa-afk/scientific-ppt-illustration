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
