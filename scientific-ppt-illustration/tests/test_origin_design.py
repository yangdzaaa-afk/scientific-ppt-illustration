# SPDX-License-Identifier: MIT

import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from origin_layout import compact_page, plan, resolve
from origin_legend import best_position
from origin_palette import preview_modes
from origin_profiles import prepare_profiles


def panel(*names):
    return {"source": "a.csv", "series": list(names)}


def test_combo_and_dems():
    combo = panel("Yield", "B", "A")
    combo.update(
        kind="stacked_combo",
        stack=["A", "B"],
        right=[{"column": "Yield", "kind": "line"}],
    )
    signal = panel("A")
    signal.update(technique="dems", x_unit="minutes", y_unit="arbitraryIntensity")
    registry = prepare_profiles(
        {"figures": [{"panels": [combo, signal]}], "palette": {}}, {}
    )
    assert combo["colors"] == [registry[n] for n in ("Yield", "B", "A")]
    assert signal["colors"] == [registry["A"]]
    assert signal["axes"] == ["Time (min)", "Intensity (a.u.)"]


def test_project_palette():
    a, b, c = panel("A", "B"), panel("B", "C"), panel("C", "D", "A")
    cfg = {
        "series_colors": {"A": "#223355"},
        "figures": [{"panels": [a, b]}, {"panels": [c]}],
        "palette": {"primary": ["B"], "controls": ["D"]},
    }
    colors = prepare_profiles(cfg, {})
    assert a["colors"][0] == c["colors"][-1] == "#223355"
    assert a["colors"][1] == b["colors"][0]
    assert len(set(colors.values())) == 4 and "palette_check" in b
    assert colors == prepare_profiles(cfg, {})


def test_semantic_palette_seeds_origin_series_and_rejects_conflict():
    a = panel("Cu", "Ag")
    palette = {
        "schema": "scientific-ppt-semantic-palette-v1",
        "colors": {"Cu": "#00585B", "Ag": "#607A9C"},
        "encodings": {
            "Cu": {"marker": "square", "line_style": "solid"},
            "Ag": {"marker": "circle", "line_style": "dash"},
        },
        "entities": [{"id": "Cu"}, {"id": "Ag"}],
    }
    cfg = {"semantic_palette": palette, "figures": [{"panels": [a]}]}
    colors = prepare_profiles(cfg, {})
    assert a["colors"] == ["#00585B", "#607A9C"]
    assert colors["Cu"] == "#00585B"
    assert cfg["series_styles"]["Cu"]["marker"] == "square"
    cfg["series_styles"]["Cu"] = {"marker": "triangle"}
    assert prepare_profiles(cfg, {})["Cu"] == "#00585B"
    assert cfg["series_styles"]["Cu"] == {"marker": "triangle"}
    cfg["series_colors"] = {"Cu": "#FFFFFF"}
    with pytest.raises(ValueError, match="Conflicting semantic palette color"):
        prepare_profiles(cfg, {})


def test_project_seed_respects_requested_colors():
    def run(seed):
        a, b = panel("A", "B"), panel("B", "C")
        cfg = {
            "figures": [
                {"request": {"colors": ["#a44122", "#3480ab"]}, "panels": [a]},
                {"panels": [b]},
            ],
            "palette": {"seed": seed},
        }
        return prepare_profiles(cfg, {})

    assert run("a") == run("a")
    assert run("a")["C"] != run("b")["C"]
    assert run("a")["B"] == "#3480AB"


def test_audit_explicit():
    a, b = panel("A", "B"), panel("C")
    cfg = {"figures": [{"panels": [a, b]}], "palette": {"mode": "check"}}
    with pytest.raises(ValueError, match="known colors"):
        prepare_profiles(cfg, {})
    fixed = {"A": "#FFFFFF", "B": "#FDFDFD", "C": "#FEFEFE"}
    cfg["series_colors"] = fixed
    assert prepare_profiles(cfg, {}) == fixed
    issues = a["palette_check"]["issues"]
    assert any("background_contrast" in issue for issue in issues)
    assert any(
        "deutan" in issue.get("risk", []) and "gray" in issue["risk"]
        for issue in issues
    )
    assert any(
        issue.get("scope") == "neighbor" for issue in b["palette_check"]["issues"]
    )


def test_preview_modes(tmp_path):
    path = tmp_path / "proof.png"
    Image.new("RGB", (3, 144), (255, 128, 32)).save(path)
    before = path.read_bytes()
    preview_modes(path)
    assert path.read_bytes() == before and len(list(tmp_path.glob("*.png"))) == 5
    with Image.open(tmp_path / "proof-gray.png") as im:
        assert len(set(im.getpixel((0, 143)))) == 1


def test_legend_reserves_event_intervals():
    mask = np.zeros((200, 400), dtype=bool)
    assert best_position(mask, 90, 40, rules={"corner": "top-right"})[0] > 200
    rule = {"regions": [{"role": "event", "box": [0.45, 0, 1, 1]}]}
    x, _y, hits = best_position(mask, 90, 40, rules=rule)
    assert x + 90 < 180 and hits == 0
    rule["regions"][0]["box"] = [0, 0, 1, 1]
    assert best_position(mask, 90, 40, rules=rule) is None
    with pytest.raises(ValueError):
        best_position(
            mask, 90, 40, rules={"regions": [{"role": "peak", "box": [1, 0, 0, 1]}]}
        )


def test_compact_does_not_override_explicit_gaps():
    items = [
        {
            "id": str(i),
            "size": [100, 100],
            "frame": [10, 10, 90, 90],
            "ink": [6, 6, 94, 94],
        }
        for i in range(4)
    ]
    cfg = {
        "layout_defaults": {
            "column_gaps": [23],
            "row_pitch": 78,
            "frame_width": 32,
            "frame_height": 32,
            "columns": 2,
            "labels": False,
            "clearance": 2,
        },
        "request": {"compact": True, "column_gaps": [12]},
    }
    opts, _ = resolve(cfg)
    assert opts["column_gaps"] == [12] and "row_pitch" not in opts
    page = compact_page(items, opts, [160, 200])
    assert page[0] < 100 and page[1] < 100
    layout = plan(items, opts | {"page": page})
    assert layout["layer_height"] == 32 and layout["gaps"] == [12]
    assert layout["row_pitches"][0] >= 32 + 2 + 3.2 - 1e-8
    cfg["request"]["compact"] = False
    assert resolve(cfg)[0]["row_pitch"] == 78
