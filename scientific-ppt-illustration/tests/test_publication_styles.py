# SPDX-License-Identifier: MIT
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from origin_figures import apply_template, build, figure_settings, options
from origin_layout import resolve
from origin_publication import targets
from publication_styles import apply, load, names


def test_registry_has_stable_names_and_physical_widths():
    assert names() == ("angew", "compact", "jacs", "nature")
    assert load("nature", "single")["request"]["width"] == pytest.approx(89.0)
    assert load("nature", "double")["request"]["width"] == pytest.approx(183.0)


def test_style_merge_preserves_explicit_request_and_journal_values():
    cfg = {
        "publication_style": "jacs",
        "publication_column": "single",
        "journal": {"axis_pt": 1.7},
        "request": {"width": 120, "columns": 2},
        "figures": [{"panels": [{"id": "p", "source": "data.csv"}]}],
    }
    apply(cfg)
    assert cfg["request"]["width"] == 120
    assert cfg["request"]["columns"] == 2
    assert cfg["journal"]["axis_pt"] == 1.7
    assert targets(cfg, {}, {"source": "data.csv"}) == {
        "tick_pt": 7.5,
        "title_pt": 8.5,
        "line_pt": 1.1,
    }
    assert cfg["publication_defaults"]["label_pt"] == pytest.approx(8.0)


def test_explicit_page_replaces_preset_width_when_width_is_omitted():
    cfg = {
        "publication_style": "nature",
        "request": {"page": [210, 150]},
        "figures": [{"panels": [{"id": "p", "source": "data.csv"}]}],
    }
    apply(cfg)
    assert cfg["request"] == {"page": [210, 150]}


def test_string_journal_alias_is_normalized_by_template():
    cfg, _ = apply_template(
        {
            "journal": "nature",
            "figures": [{"panels": [{"id": "p", "source": "data.csv"}]}],
        },
        {},
    )
    assert isinstance(cfg["journal"], dict)
    assert cfg["publication_style"] == "nature"
    opts, _ = resolve(figure_settings(cfg, {}))
    assert opts["font"] == "Arial"
    assert opts["page_width_mm"] == pytest.approx(183.0)


@pytest.mark.parametrize("column,width", [("single", 89), ("double", 183)])
def test_raw_publication_page_width_includes_its_padding(column, width):
    panels = [
        {
            "id": "data",
            "source": "data.csv",
            "size": [180, 120],
            "frame": [30, 10, 130, 110],
            "ink": [15, 8, 140, 118],
            "layer_mm": [50, 50],
        }
    ]
    cfg, _ = apply_template(
        {
            "publication_style": "nature",
            "publication_column": column,
            "request": {"compact": True},
            "figures": [{"panels": panels}],
        },
        {},
    )
    opts, _ = options(cfg, cfg["figures"][0], panels)
    assert opts["page"][0] == width
    assert (opts["label_pt"], opts["clearance"]) == (8, 1.2)
    cfg["figures"][0]["request"] = {"label_pt": 9, "clearance": 2}
    opts, _ = options(cfg, cfg["figures"][0], panels)
    assert (opts["label_pt"], opts["clearance"]) == (9, 2)


@pytest.mark.parametrize("boxed", [False, True])
def test_build_mixed_artwork_inherits_global_settings_and_respects_local_fields(
    tmp_path, boxed
):
    from PIL import Image
    from pptx import Presentation
    from pptx.util import Mm, Pt

    Image.new("RGB", (180, 100), "white").save(tmp_path / "image.png")
    native = Presentation()
    native.slide_width, native.slide_height = Mm(50), Mm(35)
    slide = native.slides.add_slide(native.slide_layouts[6])
    art = slide.shapes.add_textbox(Mm(1), Mm(1), Mm(45), Mm(12))
    run = art.text_frame.paragraphs[0].add_run()
    run.text, run.font.name, run.font.size = "Editable panel", "Arial", Pt(12)
    native.save(tmp_path / "native.pptx")
    panels = [
        {"id": "photo", "image": "image.png"},
        {"id": "diagram", "native": "native.pptx"},
    ]
    if boxed:
        panels[0]["box_mm"] = [4, 4, 63, 40]
        panels[1]["box_mm"] = [71, 4, 63, 40]
    request = {
        "publication_style": "nature",
        "purpose": "paper",
        "layout_defaults": {"margin": 3, "row_gap": 4},
        "profile": {"font": "Calibri", "columns": 2},
        "figures": [
            {
                "request": {"label_pt": 10, **({"page": [140, 70]} if boxed else {})},
                "panels": panels,
            }
        ],
    }
    recipe = tmp_path / "figure.json"
    recipe.write_text(json.dumps(request), encoding="utf-8")
    output = tmp_path / "out"
    build(recipe, output)
    deck = Presentation(output / "figures.pptx")
    assert deck.slide_width == Mm(140 if boxed else 183)
    for shape in (s for s in deck.slides[0].shapes if s.name.endswith("_label")):
        run = shape.text_frame.paragraphs[0].runs[0]
        assert (run.font.name, run.font.size) == ("Calibri", Pt(10))
    sheet = json.loads((output / "index.json").read_text(encoding="utf-8"))["figures"][
        0
    ]
    assert sheet["options"]["margin"] == 3
    assert sheet["options"]["row_gap"] == 4


def test_unknown_style_fails_before_build():
    with pytest.raises(ValueError, match="Unknown publication style"):
        apply({"publication_style": "unknown", "figures": []})
