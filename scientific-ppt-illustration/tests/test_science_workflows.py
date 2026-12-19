# SPDX-License-Identifier: MIT
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from lxml import etree as ET
from pptx import Presentation
from pptx.util import Pt

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from native_scripts import A, W, check_document
from origin_native import origin_text
from origin_profiles import chart, paging, prepare_profiles, shared_style


def add(slide, x, y, width, height, token, pt):
    box = slide.shapes.add_textbox(Pt(x), Pt(y), Pt(width), Pt(height))
    r = box.text_frame.paragraphs[0].add_run()
    r.text = token
    r.font.size = Pt(pt)
    return box


def test_review_ppt(tmp_path):
    p = Presentation()
    slide = p.slides.add_slide(p.slide_layouts[6])
    for i, shift in enumerate([0, 12000, 30000]):
        box = add(slide, 10, 30 + 50 * i, 70, 26, "Fe", 20)
        r = box.text_frame.paragraphs[0].add_run()
        r.text = "3+"
        r.font.size = Pt(20 if shift else 12)
        if shift:
            r._r.get_or_add_rPr().set("baseline", str(shift))
    add(slide, 120, 30, 38, 24, "CO", 20)
    add(slide, 158, 40, 14, 14, "2", 12)
    add(slide, 300, 40, 24, 14, "42", 12)
    src = tmp_path / "a.pptx"
    dst = tmp_path / "b.pptx"
    p.save(src)
    before = src.read_bytes()
    review = {}
    check_document(src, review=review)
    assert [i["kind"] for i in review.values()] == ["small", "offset", "box"]
    with pytest.raises(ValueError, match="stale"):
        check_document(src, dst, choices={"unknown": "sub"})
    assert not dst.exists()
    check_document(
        src, dst, choices={k: v["suggested"] or "super" for k, v in review.items()}
    )
    assert before == src.read_bytes()
    shapes = Presentation(dst).slides[0].shapes
    assert len(shapes) == 5
    assert shapes[3].text == "CO2" and shapes[4].text == "42"
    for i, b in enumerate(list(shapes)[:4]):
        r = b.text_frame.paragraphs[0].runs[-1]
        assert r.font.size == Pt(20)
        assert r._r.find(A + "rPr").get("baseline") == ("-25000" if i == 3 else "30000")
    review = {}
    check_document(dst, review=review)
    assert not review


def test_word_offset(tmp_path):
    src = tmp_path / "a.docx"
    dst = tmp_path / "b.docx"
    xml = f'<w:document xmlns:w="{W[1:-1]}"><w:body><w:p><w:r><w:rPr><w:sz w:val="24"/></w:rPr><w:t>H</w:t></w:r><w:r><w:rPr><w:position w:val="-4"/><w:sz w:val="16"/></w:rPr><w:t>2</w:t></w:r></w:p></w:body></w:document>'
    with ZipFile(src, "w") as z:
        z.writestr("word/document.xml", xml)
    candidates = {}
    check_document(src, review=candidates)
    check_document(src, dst, choices={next(iter(candidates)): "sub"})
    with ZipFile(dst) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    assert root.find(".//" + W + "position") is None
    assert root.find(".//" + W + "vertAlign").get(W + "val") == "subscript"
    assert [s.get(W + "val") for s in root.iter(W + "sz")] == ["24", "24"]


@pytest.mark.parametrize(
    "kind,x,y,expected",
    [
        ("LSV", "rhe", "geometricArea", "RHE"),
        ("cv", "rawReference", "ecsa", "raw ref"),
        ("i–t", "hours", "ecsa", "(h)"),
        ("GITT", "seconds", "voltage", "Time (s)"),
        ("EIS", "ohm", "ohm", "Ω"),
        ("insitu", "ftir", "absorbance", "Wavenumber"),
        ("XPS", None, None, "eV"),
        ("XRD", None, None, "Theta"),
    ],
)
def test_techniques(kind, x, y, expected):
    p = {
        "id": "a",
        "technique": kind,
        "x_unit": x,
        "y_unit": y,
        "imaginary": "negative_imaginary",
    }
    chart(p, {})
    assert expected in p["axes"][0]
    if kind == "GITT":
        assert p["axes"][1] == "Potential (V)"
    if y == "ecsa":
        assert r"\-(ECSA)" in origin_text(p["axes"][1])
    if kind == "XPS":
        assert p["reverse_x"]
    if kind == "EIS":
        p.pop("axes")
        p.pop("imaginary")
        with pytest.raises(ValueError):
            chart(p, {})


def test_series():
    a = {"id": "a", "source": "a.csv", "series": ["A", "B"]}
    b = {
        "id": "b",
        "source": "b.csv",
        "series": ["B", "A"],
        "colors": ["#000000", "#ABCDEF"],
    }
    cfg = {"figures": [{"panels": [a]}, {"panels": [b]}]}
    prepare_profiles(cfg, {})
    assert a["colors"] == b["colors"][::-1]
    a["colors"][0] = "#AAAAAA"
    with pytest.raises(ValueError, match="Conflicting"):
        prepare_profiles(cfg, {})


def test_paging():
    items = [
        {
            "id": str(i),
            "size": [100, 100],
            "frame": [5, 5, 95, 95],
            "ink": [0, 0, 100, 100],
            "layer_mm": [100, 100],
            "tick_pt": 20,
            "native_style": {"lines": [3]},
        }
        for i in range(5)
    ]
    sheet = {
        "projection": True,
        "panels": items,
        "decision_sources": {},
        "options": {"page": [200, 110], "min_tick_pt": 14},
    }
    pages = paging({}, [sheet])
    assert [len(p["panels"]) for p in pages] == [2, 2, 1]
    assert [p["label"] for p in items] == list("abcde")
    for s in pages:
        s["layout"] = {"layer_height": 82}
    shared_style(pages)
    items[-1]["native_style"]["lines"] = [4]
    with pytest.raises(ValueError):
        shared_style(pages)
    assert paging({"paginate": False}, [sheet]) == [sheet]
    sheet["options"]["min_tick_pt"] = 30
    with pytest.raises(ValueError, match="cannot fit"):
        paging({}, [sheet])


def test_crystal_states(tmp_path):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))
    from catalyst_states import draw_site_sequence
    from catalyst_states_demo import example, sample

    c = example()
    dst = tmp_path / "states.pptx"
    c.save(dst)
    p = Presentation(dst)
    group = p.slides[0].shapes[2]
    assert [s.name for s in group.shapes] == [
        "free",
        "free to bound",
        "bound",
        "bound to product",
        "product",
    ]
    assert group.shapes[2].shapes[-1].text == "*A2"
    with ZipFile(dst) as z:
        assert not any(n.startswith("ppt/media/") for n in z.namelist())
        assert b'baseline="-25000"' in z.read("ppt/slides/slide1.xml")
    count = len(c.slide.shapes)
    with pytest.raises(ValueError, match="Unknown"):
        draw_site_sequence(
            c,
            "bad",
            sample(),
            site=("M", (6, 2, 0)),
            states=[("a", "*"), ("b", "*B")],
            source="example",
            accent="123456",
            support="123456",
        )
    assert len(c.slide.shapes) == count
