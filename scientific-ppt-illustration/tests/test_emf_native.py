# SPDX-License-Identifier: MIT
"""Tiny EMF records exercise native shape emission and strict rejection."""

from hashlib import sha256
import json
from pathlib import Path
from struct import pack
import sys
from zipfile import ZipFile

from lxml import etree
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from emf_native import convert, import_emf


def record(tag, *words):
    return pack("<II", tag, 8 + len(words) * 4) + pack(f"<{len(words)}I", *words)


def emf(*parts):
    body = b"".join(parts) + record(14, 0, 0, 20)
    return (
        record(
            1,
            0,
            0,
            799,
            499,
            0,
            0,
            8000,
            5000,
            0x464D4520,
            0x10000,
            len(body) + 88,
            len(parts) + 2,
            4,
            0,
            0,
            0,
            1000,
            1000,
            100,
            100,
        )
        + body
    )


def test_primitives_and_custom_ink(tmp_path):
    src = tmp_path / "drawing.emf"
    output = tmp_path / "editable"
    raw = emf(
        record(17, 1),
        record(38, 1, 0, 4, 0, 0xFF0000),
        record(37, 1),
        record(39, 2, 0, 0x123456, 0),
        record(37, 2),
        record(42, 50, 50, 150, 150),
        record(43, 200, 50, 300, 150),
        record(27, 50, 170),
        record(54, 300, 170),
        record(4, 50, 180, 300, 200, 3, 50, 180, 120, 200, 300, 190),
        record(37, 0x80000004),
        record(40, 2),
        record(37, 0x80000007),
        record(40, 1),
    )
    src.write_bytes(raw)
    data = convert(src, output)
    assert data["primitives"] == 4
    assert data["sha256"] == sha256(raw).hexdigest()
    assert data["frame_mm"] == pytest.approx([80, 50])
    assert src.read_bytes() == raw
    scene = json.loads((output / "figure.scene.json").read_text("utf-8"))
    assert scene["metadata"]["emf"] == data
    with ZipFile(output / "figure.pptx") as z:
        slide = etree.fromstring(z.read("ppt/slides/slide1.xml"))
        assert len(slide.findall(".//{*}custGeom")) == 4
        assert not slide.findall(".//{*}pic")
        colors = {node.get("val") for node in slide.findall(".//{*}srgbClr")}
        assert {"563412", "0000FF"} <= colors
    with pytest.raises(FileExistsError):
        convert(src, output)


def test_filled_glyph_counter_and_curve():
    boxes = [
        record(59),
        record(27, 20, 20),
        record(54, 120, 20),
        record(54, 120, 120),
        record(54, 20, 120),
        record(61),
        record(27, 40, 40),
        record(54, 100, 40),
        record(54, 100, 100),
        record(54, 40, 100),
        record(60),
        record(62, 20, 20, 120, 120),
    ]
    raw = emf(
        record(19, 1),
        record(37, 0x80000004),
        *boxes,
        record(27, 140, 140),
        record(5, 140, 140, 170, 160, 3, 145, 160, 155, 145, 170, 160),
    )
    scene = import_emf(raw)
    assert not scene["metadata"]["clipping"]["omissions"]
    glyph, curve = scene["objects"][0]["children"]
    assert glyph["metadata"]["svg_clip"]["holes"] == 1
    assert "C" in curve["geometry"]["d"]


@pytest.mark.parametrize(
    "part",
    [
        record(84, 2),
        record(81, 0),
        record(35, 1),
        record(70),
        record(59),
        record(37, 99),
        record(17, 8),
        record(38, 1, 1, 3, 0, 0),
        record(54, 100),
        record(4, 0, 0, 50, 50, 999, 10, 10),
        record(27, 900, 1) + record(54, 10, 20),
        record(59) + record(27, 10, 10) + record(54, 40, 40) + record(60),
    ],
)
def test_unsupported_drawing_never_publishes_a_partial_result(tmp_path, part):
    src = tmp_path / "drawing.emf"
    raw = emf(record(43, 20, 20, 40, 40), part)
    src.write_bytes(raw)
    with pytest.raises(ValueError):
        convert(src, tmp_path / "output")
    assert not (tmp_path / "output").exists()
    assert src.read_bytes() == raw


def test_reject_truncated_or_extended_stream():
    data = emf(record(43, 20, 20, 40, 40))
    for malformed in [
        data[:50],
        data[:-1],
        data + bytes(8),
        data.replace(b" EMF", b" bad"),
    ]:
        with pytest.raises(ValueError):
            import_emf(malformed)
