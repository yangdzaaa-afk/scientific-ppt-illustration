# SPDX-License-Identifier: MIT
import json
import struct
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from delivery_check import audit, author_emf, author_svg, description, require
from device_review import capture, compare, diff
from font_metrics import available_fonts
from font_pack import editable, embed, inspect, needed
from office_output import serialize, username, xml
from paper_scope import apply, grid, learn, recipes
from paper_visual import evaluate, text_findings
from pptx_primitives import Canvas


def test_rights():
    for flag in (0, 8, 0x108):
        assert editable(flag)
    for flag in (2, 4, 6, 12, 0x208):
        assert not editable(flag)


def test_embed_and_compare(tmp_path):
    import io

    from fontTools.ttLib import TTFont

    name = next(
        (
            f.family
            for f in available_fonts()
            if f.family in ("Arial", "Liberation Sans", "DejaVu Sans")
            and f.style == "Regular"
        ),
        None,
    )
    if not name:
        pytest.skip("missing editable font fixture")
    c = Canvas()
    c.text("main", "Test", 10, 10, 150, 40, font_name=name)
    a, b = tmp_path / "a.pptx", tmp_path / "b.pptx"
    c.save(a)
    embed(a, b)
    with ZipFile(a) as before, ZipFile(b) as after:
        assert needed(before)[name, "Regular"] == set("Test")
        part = inspect(after)[name, "Regular"]
        data = after.read(part)
        size = struct.unpack_from("<I", data, 4)[0]
        with TTFont(io.BytesIO(data[-size:])) as font:
            assert ord("T") in font.getBestCmap()
        assert before.read("ppt/slides/slide1.xml") == after.read(
            "ppt/slides/slide1.xml"
        )
    with pytest.raises(FileExistsError):
        embed(a, b)
    assert not require(b)["review"]
    assert len(learn([b])["examples"]) == 1


def test_real_render_pairing(tmp_path):
    deck = tmp_path / "deck.pptx"
    Canvas().save(deck)
    d = tmp_path / "images"
    d.mkdir()
    im = Image.new("RGB", (320, 180), "white")
    ImageDraw.Draw(im).rectangle([30, 25, 60, 78], "black")
    im.save(d / "slide1.png")
    a, b = tmp_path / "a", tmp_path / "b"
    capture(deck, a, "one", d)
    capture(deck, b, "two", d)
    assert not compare(a, b)["review"]
    ImageDraw.Draw(im).rectangle([120, 85, 160, 150], "black")
    im.save(d / "slide1.png")
    capture(deck, tmp_path / "c", "three", d)
    assert compare(a, tmp_path / "c")["review"] == [1]
    assert diff(im, im.resize((88, 88)))["review"]
    (b / "1.png").write_bytes(b"changed")
    with pytest.raises(ValueError, match="changed"):
        compare(a, b)
    c = Canvas()
    c.text("label", "new", 5, 5, 40, 20)
    c.save(deck, overwrite=True)
    capture(deck, tmp_path / "d", "other", d)
    with pytest.raises(ValueError, match="same deck"):
        compare(a, tmp_path / "d")


def test_reuse_combined_chart(tmp_path):
    item = {
        "id": "a",
        "kind": "stacked_combo",
        "stack": ["B", "A"],
        "right": [{"column": "Yield", "kind": "line"}],
        "right_title": "Yield (%)",
        "axes": ["V", "FE (%)"],
        "embedded": {"contents_sha256": "one", "emf_sha256": "two"},
    }
    (tmp_path / "index.json").write_text(json.dumps({"figures": [{"panels": [item]}]}))
    pattern = recipes(tmp_path / "figures.pptx", {"1/a": item["embedded"]})["1/a"]
    with pytest.raises(ValueError, match="Stale"):
        recipes(tmp_path / "figures.pptx", {"1/a": {"contents_sha256": "different"}})
    sample = {
        "deck": "layout",
        "slide": 1,
        "rows": [1],
        "mixed": {},
        "panels": [{"id": "a", "role": None, "recipe": pattern}],
    }
    cfg = {
        "request": {"columns": 2},
        "figures": [{"panels": [{"source": "new.csv", "like": "a"}]}],
    }
    data = {"examples": [sample], "layouts": [{"rows": [1], "count": 1}]}
    result = apply(cfg, data)
    panel = result["figures"][0]["panels"][0]
    assert panel["stack"] == ["B", "A"] and panel["source"] == "new.csv"
    assert "columns" not in result["figures"][0]["project"]
    assert "kind" not in cfg["figures"][0]["panels"][0]
    cfg["figures"][0]["panels"][0]["like"] = "b"
    with pytest.raises(ValueError, match="order"):
        apply(cfg, data)


def test_grid_and_visual():
    panels = [{"box": [x, y, 25, 15]} for x, y in [(30, 0), (1, 0), (0, 29)]]
    assert list(map(len, grid(panels))) == [2, 1]
    assert (
        text_findings(
            [{"id": "a", "box": [3, 2, 10, 5]}, {"id": "b", "box": [4, 2, 10, 5]}],
            20,
            15,
        )[0][0]
        == "text overlap"
    )
    assert (
        text_findings([{"id": "a", "box": [-4, 2, 10, 5]}], 20, 15)[0][0] == "off slide"
    )
    chart = {
        "id": "p",
        "fonts": [],
        "native": {
            "layers": [{"layer": 0, "legend": {"review": "legend over content"}}]
        },
    }
    assert (
        evaluate(
            {"examples": [{"deck": "d", "slide": 1, "panels": [chart], "rows": [1]}]}
        )[0][3]
        == "legend over content"
    )


def test_vector_properties(tmp_path):
    svg = tmp_path / "figure.svg"
    root = xml(
        b'<svg xmlns="http://www.w3.org/2000/svg"><!--Generated by Python--><metadata><creator>OpenAI</creator></metadata><text>Scientific data</text></svg>'
    )
    svg.write_bytes(serialize(root))
    assert audit(svg)["review"]
    author_svg(root, new=True)
    svg.write_bytes(serialize(root))
    assert not require(svg, publication=True)["review"]
    assert b"Scientific data" in svg.read_bytes()
    emf = tmp_path / "figure.emf"
    buf = bytearray(108)
    struct.pack_into("<II", buf, 0, 1, 108)
    buf[40:44] = b" EMF"
    struct.pack_into("<I", buf, 48, 112)
    data = author_emf(bytes(buf) + b"tail")
    assert data.endswith(b"tail") and username() in description(data)
    emf.write_bytes(data)
    assert not require(emf, publication=True)["review"]
    with pytest.raises(ValueError):
        description(data[:-4])
    binary = tmp_path / "mol.cdx"
    binary.write_bytes(b"VjCD0100" + b"generated by python")
    with pytest.raises(ValueError, match="review native"):
        require(binary)


def test_portable_anchor_and_formula():
    canvas = Canvas(portable=True)
    for item in (
        canvas.text("Label", "Item", 1, 2, 80, 25),
        canvas.formula_text("Formula", "CO2", 1, 45, 80, 25),
    ):
        assert item.text_frame.paragraphs[0].alignment == 1
        assert item.text_frame.vertical_anchor == 1
    assert 'baseline="-' in item._element.xml


def test_cdx_new_document_only():
    from chemdraw_measure import records
    from chemdraw_storage import CDX_HEADER
    from delivery_check import new_cdx

    data = CDX_HEADER.ljust(22, bytes(1)) + struct.pack("<HIH", 0x8000, 1, 0)
    changed = new_cdx(data)
    names = [
        value[2:].decode("utf8")
        for stack, tag, value in records(changed)
        if tag in (1, 4)
    ]
    assert names == [username()] * 2
    with pytest.raises(ValueError, match="fresh"):
        new_cdx(changed)


def test_generated_png_keeps_pixels_and_resolution(tmp_path):
    from delivery_check import generated_png
    from PIL.PngImagePlugin import PngInfo

    file = tmp_path / "preview.png"
    info = PngInfo()
    info.add_text("Software", "Python")
    src = Image.new("RGBA", (80, 30), (55, 144, 91, 120))
    src.save(file, pnginfo=info, dpi=(300, 300))
    generated_png(file)
    with Image.open(file) as out:
        assert out.tobytes() == src.tobytes()
        assert out.info["Author"] == username() and "Software" not in out.info
        assert out.info["dpi"][0] == pytest.approx(300, abs=0.1)
