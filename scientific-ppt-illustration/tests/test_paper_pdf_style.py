# SPDX-License-Identifier: MIT
import json
import sys
from argparse import ArgumentTypeError
from pathlib import Path

import pymupdf
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from paper_pdf_style import apply_to_request, extract, main, origin_profile, parse_pages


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
        page.insert_text((60, 175), "Chart title", fontsize=12)
        page.insert_text((60, 210), "Small legend", fontsize=7)
        for x in (60, 150, 240, 330, 420, 510):
            page.insert_text((x, 532), str(x), fontsize=7)
        page.insert_text((250, 552), "Wavenumber", fontsize=12)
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
    assert result["text_role_fonts"]["body"]
    assert result["source"]["sha256"]
    style = origin_profile(result)
    assert style["tick_pt"] == 7
    assert style["title_pt"] == 12
    assert style["font"]


def test_pdf_style_flows_into_origin_request_and_user_values_win(tmp_path):
    source = tmp_path / "paper.pdf"
    make_paper(source)
    request = {"learn_pages": [2], "profile": {"tick_pt": 24}}
    result = apply_to_request(request, source)
    assert result["profile"]["tick_pt"] == 24
    assert "title_pt" not in result["profile"]
    assert result["publication_pt"] == {"tick_pt": 7, "title_pt": 12}
    assert result["profile"]["font"] == "Helvetica"
    assert result["learned_pdf_style"]["pages"] == [2]
    assert "learn_pages" not in result


def test_raster_figure_page_does_not_apply_article_body_font(tmp_path):
    source = tmp_path / "paper.pdf"
    document = pymupdf.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((48, 92), "Body typography", fontsize=12)
    pixels = pymupdf.Pixmap(pymupdf.csRGB, 2, 2, bytes([80, 120, 160] * 4), False)
    page.insert_image(pymupdf.Rect(48, 150, 530, 520), pixmap=pixels)
    document.save(source)
    document.close()
    result = apply_to_request({"learn_pages": [1]}, source)
    assert result["profile"] == {}
    assert "project defaults retained" in result["learned_pdf_style"]["scope"]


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


def test_local_panels_skip_intervening_text_and_page_rules(tmp_path):
    source = tmp_path / "multigraph.pdf"
    with pymupdf.open() as doc:
        p = doc.new_page(width=510, height=690)
        p.draw_rect((14, 14, 496, 676))
        p.draw_line((32, 37), (478, 37))
        p.insert_text((170, 68), "Article heading", fontsize=20)
        p.insert_text((150, 313), "Results and discussion", fontsize=16)
        for top in (100, 390):
            p.draw_line((115, top), (115, top + 125))
            p.draw_line((115, top + 125), (395, top + 125))
            for i in range(4):
                p.insert_text((95, top + 8 + i * 37), str(i * 10), fontsize=7)
            p.insert_text((78, top + 85), "Current (A)", fontsize=9, rotate=90)
            p.insert_text((126, top + 21), "999", fontsize=19)
            p.insert_text((100, top + 147), "Fig. S12. Results", fontsize=14)
        doc.save(source)
    report = extract(source)
    assert len(report["pages"][0]["figure_box_fractions"]) == 2
    assert len(report["pages"][0]["figure_caption_samples"]) == 2
    assert report["pages"][0]["figure_role_counts"] == {"tick": 8, "axis_title": 2}
    assert origin_profile(report) == {"tick_pt": 7, "title_pt": 9, "font": "Helvetica"}


def test_overlay_and_explicit_values(tmp_path):
    source = tmp_path / "overlaid.pdf"
    with pymupdf.open() as doc:
        p = doc.new_page(width=510, height=690)
        pixmap = pymupdf.Pixmap(pymupdf.csRGB, 2, 2, bytes([80, 120, 160] * 4), False)
        p.insert_image((100, 100, 400, 400), pixmap=pixmap)
        for i in range(4):
            p.insert_text((105 + 90 * i, 414), str(i), fontsize=8)
        p.insert_text((235, 430), "Time (s)", fontsize=10)
        p.insert_text((140, 450), "Scheme 2. Additional context", fontsize=17)
        doc.save(source)
    request = apply_to_request(
        {
            "profile": {"font": "Arial", "tick_pt": 24, "title_pt": 28},
            "publication_pt": {"tick_pt": 6.5},
        },
        source,
    )
    assert request["profile"] == {"font": "Arial", "tick_pt": 24, "title_pt": 28}
    assert request["publication_pt"] == {"tick_pt": 6.5, "title_pt": 10}
    assert request["learned_pdf_style"]["observed"]["tick_pt"] == 8


def test_rendered_background_and_prose_do_not_leak(tmp_path):
    source = tmp_path / "background.pdf"
    with pymupdf.open() as doc:
        p = doc.new_page(width=510, height=690)
        px = pymupdf.Pixmap(pymupdf.csRGB, 2, 2, bytes([244, 244, 244] * 4), False)
        p.insert_image(p.rect, pixmap=px, keep_proportion=False)
        p.insert_text((50, 55), "Body text", fontsize=12)
        for i in range(4):
            p.insert_text((10 + 120 * i, 680), str(i), fontsize=10)
        doc.save(source)
    result = apply_to_request({}, source)
    assert result["profile"] == {}
    assert "publication_pt" not in result


def test_weighted_size_and_no_assumed_title():
    report = {
        "figure_text_role_sizes": {
            "tick": [
                {"size_pt": size, "text_weight": weight}
                for size, weight in [(6, 2), (7, 1), (8, 1), (9, 1), (11, 40)]
            ]
        }
    }
    assert origin_profile(report) == {"tick_pt": 11}


def test_streamed_extraction_reads_each_page_once(tmp_path, monkeypatch):
    source = tmp_path / "paper.pdf"
    make_paper(source)

    def reject(*args, **kwargs):
        raise AssertionError("No full-file reads")

    monkeypatch.setattr(Path, "read_bytes", reject)
    original = pymupdf.Page.get_text
    seen = []

    def get_text(page, *args, **kwargs):
        assert not kwargs["flags"] & pymupdf.TEXT_PRESERVE_IMAGES
        seen.append(page.number)
        return original(page, *args, **kwargs)

    monkeypatch.setattr(pymupdf.Page, "get_text", get_text)
    report = extract(source, pages=[0, 2], include_samples=False)
    assert seen == [0, 2] and report["pages"] == []
    assert origin_profile(report)["tick_pt"] == 7
