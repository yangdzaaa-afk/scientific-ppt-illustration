import json
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from scene_compiler import SceneCompiler


def source_record():
    path = ROOT / "tests" / "fixtures" / "benzaldehyde-structure.json"
    if not path.is_file():
        pytest.skip("regression structure record is not present")
    return json.loads(path.read_text(encoding="utf-8"))


def test_default_registry_exposes_rendered_structure_adapter():
    compiler = SceneCompiler()
    assert "rendered_structure" in compiler.registry.kinds


def test_scene_compiles_rendered_molecule_as_one_picture_with_native_label():
    scene = {
        "schema_version": 1,
        "page": {"width": 900, "height": 700},
        "objects": [
            {"id": "molecule", "type": "rendered_structure", "geometry": {
                "structure": source_record(), "x": 80, "y": 80, "width": 740,
                "height": 560, "style": "vesta", "model": "ball-stick",
                "chemistry": "organic", "render_width": 640, "render_height": 480}},
            {"id": "label", "type": "text", "geometry": {
                "x": 40, "y": 25, "width": 600, "height": 32,
                "text": "Rendered structure / editable label"}},
        ],
    }
    compiled = SceneCompiler().compile(scene)
    assert tuple(compiled.objects) == ("molecule", "label")
    assert compiled.objects["molecule"]._element.tag.endswith("pic")
    assert compiled.objects["label"]._element.tag.endswith("sp")
    assert compiled.canvas.slide.shapes[0].name == "molecule"


def test_rendered_scene_rejects_invalid_organic_structure_before_render():
    source = source_record()
    source["atoms"][0]["element"] = "Fe"
    source["source_sha256"] = "invalid"
    scene = {"schema_version": 1, "page": {"width": 900, "height": 700},
             "objects": [{"id": "bad", "type": "rendered_structure", "geometry": {
                 "structure": source, "x": 0, "y": 0, "width": 500, "height": 400,
                 "chemistry": "organic"}}]}
    with pytest.raises(ValueError):
        SceneCompiler().prepare(scene)


def test_rendered_scene_uses_fixture_without_work_directory_dependency():
    assert source_record()["atoms"]


def test_rendered_scene_preserves_image_aspect_ratio_inside_requested_box():
    scene = {
        "schema_version": 1, "page": {"width": 900, "height": 700},
        "objects": [{"id": "molecule", "type": "rendered_structure", "geometry": {
            "structure": source_record(), "x": 80, "y": 80, "width": 740,
            "height": 300, "chemistry": "organic", "render_width": 640,
            "render_height": 480}}],
    }
    compiler = SceneCompiler()
    _, _, _, nodes, _, _, _ = compiler._prepare(scene)
    left, top, right, bottom = nodes[0].geometry.bounds
    assert right - left == pytest.approx(400)
    assert bottom - top == pytest.approx(300)
    assert left == pytest.approx(250)
