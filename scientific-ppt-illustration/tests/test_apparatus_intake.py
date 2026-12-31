# SPDX-License-Identifier: MIT
import hashlib
import json
from pathlib import Path
import shutil
import sys

import pytest
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from apparatus_intake import inspect_map


def _diagram(path, *, fault=None):
    img = Image.new("RGB", (960, 540), "white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 22)
    except OSError:
        pytest.skip("No DejaVu Sans")
    for x, label in [(150, "Feed"), (440, "Pump"), (760, "Reactor")]:
        fn = draw.ellipse if label == "Pump" else draw.rectangle
        fn((x-80, 150, x+80, 250), "#ebf1f9", "#243650", 3)
        draw.text((x, 200), label, font=font, anchor="mm", fill="#122634")
    for a, b in [(230, 360), (520, 680)]:
        draw.line((a, 200, b-6, 200), "#174873", 3)
        if fault != "plain" or b == 360:
            draw.polygon([(b-2, 200), (b-17, 192), (b-17, 208)], "#174873")
    draw.line([(760, 250), (760, 420), (440, 420), (440, 255)], "#13776a", 3)
    draw.polygon([(440, 251), (432, 267), (448, 267)], "#13776a")
    if fault == "branch":
        draw.line((600, 420, 600, 300), "#13776a", 3)
    if fault == "extra":
        draw.line((66, 90, 230, 90), "black", 3)
    if fault == "pale":
        draw.line((70, 290, 220, 290), "#CCCCCC", 3)
    if fault == "double":
        draw.polygon([(233, 200), (248, 192), (248, 208)], "#174873")
    img.save(path)


@pytest.mark.skipif(not shutil.which("tesseract"), reason="requires local Tesseract eng")
@pytest.mark.parametrize("fault", [None, "branch", "plain", "double", "extra", "pale"])
def test_local_map(tmp_path, fault):
    pytest.importorskip("scipy.ndimage")
    path = tmp_path / "diagram.png"
    _diagram(path, fault=fault)
    raw = path.read_bytes()
    spec = inspect_map(path)
    assert path.read_bytes() == raw
    if fault:
        assert spec is None
        return
    assert spec and spec["sha256"] == hashlib.sha256(raw).hexdigest()
    assert json.loads(json.dumps(spec)) == spec
    assert {n["label"]: n["shape"] for n in spec["nodes"]} == {
        "Feed": "rect", "Pump": "ellipse", "Reactor": "rect"}
    assert {(e["from"], e["to"]) for e in spec["links"]} == {
        ("feed", "pump"), ("pump", "reactor"), ("reactor", "pump")}
    loop = next(e for e in spec["links"] if e["from"] == "reactor")
    assert loop["via"] == [[760, 420], [440, 420]]
    assert loop["source_port"] == loop["target_port"] == "bottom"


def test_missing_ocr_and_invalid_input(tmp_path, monkeypatch):
    path = tmp_path / "unknown.png"
    path.write_bytes(b"bad")
    assert inspect_map(path) is None
    monkeypatch.setattr(shutil, "which", lambda _: None)
    _diagram(path)
    assert inspect_map(path) is None


@pytest.mark.skipif(not shutil.which("tesseract"), reason="requires local Tesseract eng")
@pytest.mark.parametrize("elbow", [True, False])
def test_different_layout_and_reverse_arrow(tmp_path, elbow):
    pytest.importorskip("scipy.ndimage")
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 24)
    except OSError:
        pytest.skip("No DejaVu Sans")
    image = Image.new("RGB", (780, 600), "white")
    draw = ImageDraw.Draw(image)
    for x, y, label in [(145, 125, "Filter"), (620, 470, "Pump")]:
        draw.rectangle((x-92, y-48, x+92, y+48), outline="black", width=4)
        draw.text((x, y), label, font=font, anchor="mm", fill="black")
    if elbow:
        path = [(528, 470), (145, 470), (145, 180)]
        arrow = [(145, 178), (135, 196), (155, 196)]
    else:
        path = [(528, 470), (350, 470), (350, 125), (245, 125)]
        arrow = [(241, 125), (258, 115), (258, 135)]
    draw.line(path, "#39708b", 4)
    draw.polygon(arrow, "#39708b")
    source = tmp_path / "reverse.png"
    image.save(source)
    spec = inspect_map(source)
    assert spec and len(spec["links"]) == 1
    link = spec["links"][0]
    assert (link["from"], link["to"]) == ("pump", "filter")
    assert len(link["via"]) == len(path)-2
    for actual, expected in zip(link["via"], path[1:-1]):
        assert actual == pytest.approx(expected, abs=1)
