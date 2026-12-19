# SPDX-License-Identifier: MIT
import json
import sys
from argparse import ArgumentTypeError
from pathlib import Path

import pymupdf
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from paper_pdf_style import extract, main, parse_pages


def make_paper(path):
    document = pymupdf.open()
    for page_number in range(3):
        page = document.new_page(width=595, height=842)
        page.insert_text(
            (48, 52), "Results and Discussion", fontsize=14, color=(0.125, 0.188, 0.25)
        )
        page.insert_text(
            (48, 92),
            "Shared body typography for comparison.",
            fontsize=9,
            color=(0.125, 0.188, 0.25),
        )
        page.insert_text(
            (48, 770),
            "Figure 1. Representative caption",
            fontsize=8,
            color=(0.25, 0.314, 0.376),
        )
        page.draw_rect(pymupdf.Rect(48, 150, 530, 520), color=(0.188, 0.251, 0.314))
    document.save(path)
    document.close()


def test_pdf_style_profile_extracts_reusable_page_typography(tmp_path):
    source = tmp_path / "paper.pdf"
    make_paper(source)
    result = extract(source, pages=[0, 2])
    assert result["page_count"] == 3
    assert result["analyzed_pages"] == [1, 3]
    assert len(result["pages"]) == 2
    assert result["pages"][0]["vector_path_count"] >= 1
    assert result["vector_colors"]
    assert result["text_role_sizes"]["caption"] == [
        {
            "size_pt": 8.0,
            "text_weight": 2 * len("Figure 1. Representative caption"),
        }
    ]
    assert result["font_styles"]
    assert result["source"]["sha256"]


def test_page_selection_parser():
    assert parse_pages("2-4,8,3") == [1, 2, 3, 7]
    with pytest.raises(ArgumentTypeError):
        parse_pages("0-2")


def test_invalid_page_selection_is_rejected(tmp_path):
    source = tmp_path / "paper.pdf"
    make_paper(source)
    with pytest.raises(ValueError, match="outside"):
        extract(source, pages=[3])


def test_cli_writes_a_new_style_profile(tmp_path):
    source = tmp_path / "paper.pdf"
    target = tmp_path / "style.json"
    make_paper(source)
    main([str(source), str(target), "--pages", "1,3"])
    assert json.loads(target.read_text(encoding="utf-8"))["analyzed_pages"] == [1, 3]
    with pytest.raises(FileExistsError):
        main([str(source), str(target)])
