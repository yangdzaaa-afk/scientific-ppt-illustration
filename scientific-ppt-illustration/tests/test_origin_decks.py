# SPDX-License-Identifier: MIT
import json
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import origin_decks as decks
from origin_emf import check_preview, preview
from origin_figures import apply_template
from origin_layout import resolve
from origin_profiles import paging
from origin_typography import regular, target_style


def setup_layout(purpose, panels=None, **options):
    cfg = dict(
        figures=[{"panels": panels or [{"source": "a.csv"}]}],
        purpose=purpose,
        **options,
    )
    preset = {"style": {"tickLabelPt": 18, "axisTitlePt": 22}}
    c, defaults = apply_template(cfg, preset)
    assert preset["style"]["tickLabelPt"] == 18
    o, _ = resolve(
        {k: c.get(k, {}) for k in ("request", "journal", "profile")}
        | {"layout_defaults": c["figures"][0].get("layout_defaults", {})}
    )
    return o, defaults["style"]


@pytest.mark.parametrize("purpose", ["auto", "paper", "si", "presentation"])
def test_common_origin_points(purpose):
    o, defaults = setup_layout(purpose)
    assert (o["tick_pt"], o["title_pt"]) == (24, 28)
    assert defaults["tickLabelPt"] == 24 and defaults["axisTitlePt"] == 28
    assert target_style(None)["colorbar_pt"] == 24
    if purpose == "presentation":
        assert o["page"][0] / o["page"][1] == pytest.approx(16 / 9)
        assert o["min_tick_pt"] == 14
    o, _ = setup_layout(
        purpose,
        profile={"tick_pt": 19},
        journal={"title_pt": 23},
        request={"tick_pt": 20, "colorbar_pt": 21},
    )
    assert (o["tick_pt"], o["title_pt"], o["colorbar_pt"]) == (20, 23, 21)
    o, _ = setup_layout(purpose, preset="custom.json")
    assert (o["tick_pt"], o["title_pt"]) == (18, 22)


def test_templates_and_mixed_panels():
    for p in ({"source": "a.csv", "template": "MyGraph"}, {"source": "a.opju"}):
        for purpose in ("paper", "presentation"):
            opts, defaults = setup_layout(purpose, [p, {"source": "b.csv"}])
            assert not {"font", "tick_pt", "title_pt", "colorbar_pt"}.intersection(opts)
            assert defaults["tickLabelPt"] == 24


def test_projection_respects_layer_factor():
    p = {
        "id": "a",
        "size": [100] * 2,
        "frame": [5, 5, 95, 95],
        "ink": [0, 0, 100, 100],
        "layer_mm": [100, 100],
        "tick_pt": 24,
        "layer_factor": 0.5,
    }
    s = {
        "projection": True,
        "panels": [p],
        "decision_sources": {},
        "options": {"page": [160, 100], "min_tick_pt": 14},
    }
    with pytest.raises(ValueError, match="minimum"):
        paging({}, [s])
    assert p["tick_pt"] == 24


def test_markup():
    original = r"\i(k) \(40)Å\+(-1)\(41)"
    assert regular(r"\b(" + original + ")") == original
    with pytest.raises(ValueError):
        regular(r"\b(Broken")
    assert target_style({"title_pt": 27}) == {"title_pt": 27}
    for v in (
        {"tick_pt": True},
        {"title_pt": float("nan")},
        {"tick_bold": 1},
        {"font": "Arial);"},
        {"colors": []},
    ):
        with pytest.raises(ValueError):
            target_style(v)


def test_scope_and_stale_review(tmp_path, monkeypatch):
    monkeypatch.setattr(decks, "scan", lambda p: {"1/Chart": {}, "2/Plot": {}})
    config = tmp_path / "scope.json"
    for k in ("main", "si"):
        (tmp_path / f"{k}.pptx").write_bytes(b"test")
    cfg = {
        "decks": {"main": "main.pptx", "si": "si.pptx"},
        "targets": "all",
        "pending": ["si/1/Chart"],
        "locked": ["main/2/Plot"],
    }
    config.write_text(json.dumps(cfg))
    paths, _, manifest = decks.plan(config)
    assert manifest["targets"] == ["main/1/Chart", "si/2/Plot"]
    report = tmp_path / "audit.json"
    report.write_text(json.dumps({"manifest": manifest}))
    paths["si"].write_bytes(b"updated")
    with pytest.raises(ValueError, match="changed"):
        decks.restyle(config, report, tmp_path / "out")
    cfg["locked"] = ["main/3/Typo"]
    config.write_text(json.dumps(cfg))
    with pytest.raises(ValueError, match="locked"):
        decks.plan(config)


def emf(width=2, stick=9, word="A", bar=45):
    header = bytearray(88)
    struct.pack_into("<II", header, 0, 1, 88)
    struct.pack_into("<i", header, 20, 100)
    header[40:44] = b" EMF"
    pen = struct.pack("<7i", 38, 28, 1, 0, width, 0, 0)
    select = struct.pack("<3i", 37, 12, 1)
    line = struct.pack("<4i", 54, 16, stick, 23)
    rectangles = b"".join(
        struct.pack("<II16xi8h", 86, 44, 4, 20, y, bar, y, bar, y + 1, 20, y + 1)
        for y in range(10)
    )
    label = (
        struct.pack("<II36xII24x", 84, 80, 1, 76) + word.encode("utf-16-le") + b"\0\0"
    )
    return bytes(header) + pen + select + line + rectangles + label


def test_emf_protects_short_lines_pens_and_text():
    before = preview(emf(), 50, colorbar=True)
    check_preview(before, preview(emf(bar=47), 50, colorbar=True))
    for arg in ({"width": 3}, {"stick": 10}, {"word": "B"}, {"bar": 49}):
        with pytest.raises(ValueError):
            check_preview(before, preview(emf(**arg), 50, colorbar=True))
    with pytest.raises(ValueError):
        check_preview(preview(emf(), 50), preview(emf(bar=47), 50))
    with pytest.raises(ValueError):
        preview(emf()[:-8], 50)
