# SPDX-License-Identifier: MIT
import sys
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import device_fonts as df
from pptx_primitives import Canvas


@pytest.fixture
def target(monkeypatch):
    families = ["Arial", "Microsoft YaHei", "SimSun", "Liberation Sans"]
    monkeypatch.setattr(
        df,
        "faces",
        lambda: tuple(SimpleNamespace(family=f, style="Regular") for f in families),
    )
    monkeypatch.setattr(
        df,
        "supports",
        lambda f, c: (
            c.isascii()
            or c == "→"
            or (df.slot(c) == "ea" and f.family in families[1:3])
        ),
    )
    return {"SimSun": ["Regular"], "Liberation Sans": ["Regular"]}


def test_shared_faces_native_scripts(target, tmp_path):
    c = Canvas(devices=[target, df.inventory()])
    c.text("Title", "产物 CO₂ → CO", 0, 0, 500, 80)
    c.formula_text("Ion", "H^{+}", 0, 80, 500, 80)
    path = tmp_path / "deck.pptx"
    c.save(path)
    with ZipFile(path) as z:
        xml = z.read("ppt/slides/slide1.xml")
        assert b'baseline="-' in xml and b'a:ea typeface="SimSun"' in xml
    report = df.audit(path, {"device": target}, origin=True)
    assert report == {
        "native_slide_fonts": ["Liberation Sans", "SimSun"],
        "origin_preview_fonts": [],
        "review": [],
    }


def test_explicit_font_survives_and_is_flagged(target, tmp_path):
    c = Canvas(devices=[target])
    c.text("Name", "Title", 0, 0, 100, 40, font_name="Arial")
    path = tmp_path / "deck.pptx"
    c.save(path)
    (warning,) = df.audit(path, {"tablet": target})["review"]
    assert (
        warning["shape"],
        warning["review"],
        warning["family"],
        warning["alternative"],
    ) == ("Name", ["tablet"], "Arial", "Liberation Sans")


def test_missing_face_weight_or_glyph(target):
    with pytest.raises(ValueError, match="No common"):
        Canvas(devices=[{}]).text("Title", "标题", 0, 0, 40, 40)
    with pytest.raises(ValueError, match="Bold"):
        Canvas(devices=[target]).formula_text("Ion", "H", 0, 0, 40, 40, bold=True)
    assert df.select("symbol", "⟡", [target]) is None


def test_device_paths_relative_to_build(target, tmp_path):
    import json

    path = tmp_path / "inventory.json"
    path.write_text(json.dumps(target), encoding="utf-8-sig")
    assert df.load_devices([path.name], tmp_path) == {path.name: target}
    with pytest.raises(TypeError):
        df.load_devices(path.name, tmp_path)
    path.write_text('{"Arial":"Regular"}', encoding="utf-8")
    with pytest.raises(ValueError):
        df.load_devices([path.name], tmp_path)


def test_no_freetype_keeps_default(monkeypatch):
    def missing():
        raise ImportError

    monkeypatch.setattr(df, "faces", missing)
    assert Canvas().text("Title", "Title", 0, 0, 40, 40).text == "Title"
