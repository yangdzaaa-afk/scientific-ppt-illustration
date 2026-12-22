# SPDX-License-Identifier: MIT
"""Structure and typography regression tests for Origin's single-page PDF export."""

import sys
from io import BytesIO
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
)
from pypdf.generic import (
    DictionaryObject as Dict,
)
from pypdf.generic import (
    NameObject as N,
)
from pypdf.generic import (
    NumberObject as I,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import origin_pdf

TEXT = b"BT /F1 11 Tf 10 20 Td <01> Tj 6 0 Td <02> Tj ET"


def fixture(content=TEXT):
    writer = PdfWriter()
    page = writer.add_blank_page(width=90, height=60)

    def stream(data):
        s = DecodedStreamObject()
        s.set_data(data)
        return writer._add_object(s)

    page[N("/Contents")] = stream(content)
    font = Dict(
        {
            N("/Type"): N("/Font"),
            N("/Subtype"): N("/Type3"),
            N("/FirstChar"): I(1),
            N("/LastChar"): I(2),
            N("/Widths"): ArrayObject([I(750), I(556)]),
            N("/Encoding"): writer._add_object(
                Dict({N("/Differences"): ArrayObject([I(1), N("/s8722"), N("/s48")])})
            ),
            N("/CharProcs"): Dict(
                {
                    N("/s8722"): stream(b"1260 0 -10 -2 1400 1100 d1\n"),
                    N("/s48"): stream(b"1139 0 d0\n"),
                }
            ),
        }
    )
    page[N("/Resources")] = Dict(
        {N("/Font"): Dict({N("/F1"): writer._add_object(font)})}
    )
    return writer, page, font


def test_searchable_without_touching_drawing():
    writer, page, _ = fixture()
    assert origin_pdf.improve(writer, page) == {
        "unicode_fonts": 1,
        "unicode_glyphs": 2,
        "type3_widths": 1,
        "truetype_widths": 0,
    }
    assert origin_pdf.improve(writer, page)["unicode_fonts"] == 0
    buf = BytesIO()
    writer.write(buf)
    check = PdfReader(buf).pages[0]
    assert check.get_contents().get_data() == TEXT
    loaded = check["/Resources"]["/Font"]["/F1"]
    assert loaded["/Widths"] == [1260, 1139]
    assert loaded["/CharProcs"]["/s48"].get_data() == b"1139 0 d0\n"
    assert "<01> <2212>\n<02> <0030>" in loaded["/ToUnicode"].get_data().decode()
    assert check.extract_text().replace(" ", "") == "\u22120"


@pytest.mark.parametrize(
    "content",
    [
        b"BT <0102> Tj ET",
        b"BT <01> Tj <02> Tj ET",
        b"BT [<01> 1 <02>] TJ ET",
        b"/X Do " + TEXT,
        b"",
        b"BT <01> ' ET",
    ],
)
def test_width_fallback_for_combined_or_indirect_text(content):
    writer, page, font = fixture(content)
    report = origin_pdf.improve(writer, page)
    assert report["unicode_fonts"] == 1 and report["type3_widths"] == 0
    assert font["/Widths"] == [750, 556]


@pytest.mark.parametrize(
    "name", ["/s9", "/s55296", "/s9999999", "/unknown", "/s55x", "/s47"]
)
def test_unrecognized_or_missing_glyph_keeps_native_resources(name):
    writer, page, font = fixture()
    font["/Encoding"]["/Differences"][1] = N(name)
    if name != "/s47":
        font["/CharProcs"][N(name)] = font["/CharProcs"]["/s48"]
    assert origin_pdf.improve(writer, page)["unicode_fonts"] == 0
    assert "/ToUnicode" not in font
    assert font["/Widths"] == [750, 556]


def test_partial_coverage_and_existing_map():
    writer, page, font = fixture()
    font[N("/LastChar")] = I(255)
    assert origin_pdf.improve(writer, page)["unicode_fonts"] == 0
    font[N("/LastChar")] = I(2)
    font[N("/ToUnicode")] = N("/Keep")
    assert origin_pdf.improve(writer, page)["unicode_fonts"] == 0
    assert font["/ToUnicode"] == "/Keep"


def test_non_horizontal_glyph_and_large_mapping():
    writer, page, font = fixture()
    font["/CharProcs"]["/s48"].set_data(b"1139 1 d0")
    assert origin_pdf.improve(writer, page)["type3_widths"] == 0
    cmap = origin_pdf._cmap({i: ("\U0001d400", None) for i in range(201)})
    assert cmap.count(b"100 beginbfchar") == 2
    assert b"1 beginbfchar\n<C8> <D835DC00>" in cmap


def test_truetype_widths_only_for_recognized_empty_metrics(monkeypatch):
    writer, page, font = fixture()
    font.clear()
    font.update(
        {
            N("/Subtype"): N("/TrueType"),
            N("/Encoding"): N("/WinAnsiEncoding"),
            N("/BaseFont"): N("/ArialMT"),
            N("/FontDescriptor"): Dict({N("/FontName"): N("/ArialMT")}),
            N("/FirstChar"): I(0),
            N("/LastChar"): I(0),
            N("/Widths"): ArrayObject([I(750)]),
        }
    )
    assert origin_pdf._windows_widths("../../untrusted.ttf") is None
    monkeypatch.setattr(
        origin_pdf,
        "_windows_widths",
        lambda face: [528] * 256 if face == "ArialMT" else None,
    )
    desc = font["/FontDescriptor"]
    desc[N("/FontFile2")] = N("/Keep")
    assert origin_pdf.improve(writer, page)["truetype_widths"] == 0
    del desc["/FontFile2"]
    desc[N("/FontName")] = N("/Other")
    assert origin_pdf.improve(writer, page)["truetype_widths"] == 0
    desc[N("/FontName")] = N("/ArialMT")
    assert origin_pdf.improve(writer, page)["truetype_widths"] == 1
    assert font["/Widths"] == [528] * 256 and font["/LastChar"] == 255
    assert origin_pdf.improve(writer, page)["truetype_widths"] == 0
