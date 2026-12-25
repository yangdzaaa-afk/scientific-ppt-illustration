# SPDX-License-Identifier: MIT
"""Scene-series unified entry: diff -> guarded update -> accept / resolution.

Covers the follow-up wiring of the standalone scene CLI modules
(``scene_diff``, ``scene_update``, ``scene_baseline``, ``scene_versions``,
``scene_resolution``) behind one unified-entry route (``scene_workflow``) and
the scene-compiler additions that let previously import-only helpers run:
``path_geometry``/``path_algorithms`` (curve + ribbon), the theme API
(``pptx_primitives.apply_theme`` + ``world_gradient``) and the native-metal
sphere (``projected_illustration.native_metal_sphere`` + ``contact_shadow``).
"""
from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

import pytest
from lxml import etree
from pptx import Presentation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import task_router  # noqa: E402
from scientific_ppt import run_request  # noqa: E402

SIMPLE_SCENE = {
    "schema_version": 1,
    "page": {"width": 900, "height": 500},
    "objects": [
        {"id": "card", "type": "rect",
         "geometry": {"x": 100, "y": 100, "width": 220, "height": 140},
         "style": {"fill": "DDE6EC"}},
        {"id": "dot", "type": "ellipse",
         "geometry": {"x": 400, "y": 160, "width": 80, "height": 80},
         "style": {"fill": "3A7CA5"}},
        {"id": "label", "type": "text",
         "geometry": {"x": 120, "y": 300, "width": 400, "height": 40, "text": "Stage A"}},
    ],
}


def _route(text):
    return task_router.route(text)["route"]


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


def _shapes(path):
    return list(Presentation(path).slides[0].shapes)


# ---------------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "场景工作流：对比并应用有限更新",
    "场景系列工作流",
    "scene workflow 场景工作流",
    "有限更新与接受基线",
    "冲突解析",
    "scene diff 场景差异",
])
def test_scene_workflow_route_matches(text):
    assert _route(text) == "scene_workflow"


def test_scene_workflow_does_not_steal_existing_scene_routes():
    assert _route("用场景 JSON 编译出可编辑 PPTX") == "scene_compile"
    assert _route("用 VESTA 风格显示这个 CIF 的周期晶胞，标出 (100) 晶面") == "crystal_structure"
    assert _route("把参考图拆成可编辑 PPT") == "reference_figure_reconstruction"
    assert _route("画个H 型池示意图") == "experimental_device_scene"


# ---------------------------------------------------------------------------
# Guarded round through the unified entry
# ---------------------------------------------------------------------------

def test_scene_workflow_guarded_round_runs_diff_update_and_analyze(tmp_path):
    spec = _write(tmp_path / "workflow.json", {
        "scene": "base.json",
        "ops": [{"op": "fill", "id": "dot", "rgb": "CC3344"},
                {"op": "move", "id": "card", "dx": 12, "dy": -8}],
    })
    _write(tmp_path / "base.json", SIMPLE_SCENE)
    destination = tmp_path / "out"
    state = run_request("场景工作流：对比并应用有限更新", sources=[str(spec)],
                        destination=str(destination))
    assert state["status"] == "succeeded"
    assert state["metadata"]["route"] == "scene_workflow"
    report = json.loads((destination / "result.json").read_text(encoding="utf-8"))
    assert report["mode"] == "scene_workflow_guarded"
    assert report["steps"] == ["compile", "simulate_manual", "diff", "manual", "plan",
                               "apply", "analyze"]
    assert report["workflow"]["plan"]["status"] == "ready"
    assert report["workflow"]["manual"]["changed"]  # a manual move was simulated
    assert (destination / "update.plan.json").is_file()
    assert (destination / "updated.pptx").is_file()
    assert (destination / "updated.journal.json").is_file()
    assert (destination / "analyze.json").is_file()
    assert (destination / "work" / "baseline.pptx").is_file()
    assert (destination / "work" / "latest-edited.pptx").is_file()
    # The finite update applied the source fill change (dot) while the manual
    # move of another object stayed as retained override.
    shapes = {shape.name: shape for shape in _shapes(destination / "updated.pptx")}
    assert str(shapes["dot"].fill.fore_color.rgb) == "CC3344"


def test_scene_workflow_refuses_existing_destination(tmp_path):
    _write(tmp_path / "base.json", SIMPLE_SCENE)
    spec = _write(tmp_path / "workflow.json", {
        "scene": "base.json", "ops": [{"op": "fill", "id": "dot", "rgb": "CC3344"}],
    })
    destination = tmp_path / "out"
    destination.mkdir()
    state = run_request("场景工作流：对比并应用有限更新", sources=[str(spec)],
                        destination=str(destination))
    assert state["status"] == "failed"


# ---------------------------------------------------------------------------
# Explicit conflict resolution through the unified entry
# ---------------------------------------------------------------------------

def test_scene_workflow_conflict_resolution_accepts_bundle(tmp_path):
    _write(tmp_path / "base.json", SIMPLE_SCENE)
    spec = _write(tmp_path / "workflow.json", {
        "scene": "base.json",
        "ops": [{"op": "fill", "id": "dot", "rgb": "CC3344"}],
        "resolve": {"actor": "reviewer", "reason": "Explicit conflict on dot fill",
                    "choices": [{"property": "fill_rgb", "choice": "take_source"}]},
    })
    destination = tmp_path / "out"
    state = run_request("场景工作流：冲突解析与接受基线", sources=[str(spec)],
                        destination=str(destination))
    assert state["status"] == "succeeded"
    report = json.loads((destination / "result.json").read_text(encoding="utf-8"))
    assert report["mode"] == "scene_workflow_conflict"
    assert report["workflow"]["resolve"]["conflicts"] == 1
    assert report["workflow"]["resolve"]["choices"] == ["fill_rgb"]
    assert report["accepted_bundle"] == "accepted-1"
    for name in ("resolution.preview.json", "resolution.selection.json",
                 "resolution.plan.json", "resolved.pptx", "resolved.journal.json",
                 "acceptance.preview.json", "acceptance.selection.json"):
        assert (destination / name).is_file(), name
    assert (destination / "accepted-0" / "manifest.json").is_file()
    assert (destination / "accepted-1" / "manifest.json").is_file()
    # take_source moved the conflicted fill to the revised source value.
    shapes = {shape.name: shape for shape in _shapes(destination / "resolved.pptx")}
    assert str(shapes["dot"].fill.fore_color.rgb) == "CC3344"


def test_scene_workflow_resolution_requires_every_conflict_choice(tmp_path):
    _write(tmp_path / "base.json", SIMPLE_SCENE)
    spec = _write(tmp_path / "workflow.json", {
        "scene": "base.json",
        "ops": [{"op": "fill", "id": "dot", "rgb": "CC3344"}],
        "resolve": {"actor": "reviewer", "reason": "missing choice", "choices": []},
    })
    state = run_request("场景工作流：冲突解析与接受基线", sources=[str(spec)],
                        destination=str(tmp_path / "out"))
    assert state["status"] == "failed"


# ---------------------------------------------------------------------------
# Scene compiler additions: curve region, ribbon path, theme, native metal
# ---------------------------------------------------------------------------

def test_scene_compile_curve_region_uses_path_geometry(tmp_path):
    scene = {
        "schema_version": 1, "page": {"width": 400, "height": 300},
        "objects": [{"id": "curved", "type": "region",
                     "geometry": {"op": "curve", "tolerance": 0.5,
                                  "commands": [["M", 80, 80], ["C", 200, 20, 300, 60, 320, 160],
                                               ["C", 340, 260, 200, 280, 80, 220], ["Z"]]},
                     "style": {"fill": "3366AA"}}],
    }
    source = _write(tmp_path / "curve.json", scene)
    state = run_request("用场景 JSON 编译出可编辑 PPTX", sources=[str(source)],
                        destination=str(tmp_path / "curve.pptx"))
    assert state["status"] == "succeeded"
    shapes = _shapes(tmp_path / "curve.pptx")
    assert len(shapes) == 1
    # Flattening emits a closed polygon path (L segments, no remaining C).
    xml = etree.tostring(shapes[0]._element).decode()
    assert "lnTo" in xml and "cubicBezTo" not in xml


def test_scene_compile_ribbon_path_uses_path_algorithms(tmp_path):
    scene = {
        "schema_version": 1, "page": {"width": 500, "height": 400},
        "objects": [{"id": "band", "type": "path",
                     "geometry": {"commands": [["M", 60, 200], ["L", 200, 120], ["L", 340, 240]],
                                  "smooth": {"tolerance": 0.5},
                                  "ribbon": {"width": 18, "tip_width": 2}},
                     "style": {"fill": "E877A4"}}],
    }
    source = _write(tmp_path / "ribbon.json", scene)
    state = run_request("用场景 JSON 编译出可编辑 PPTX", sources=[str(source)],
                        destination=str(tmp_path / "ribbon.pptx"))
    assert state["status"] == "succeeded"
    assert len(_shapes(tmp_path / "ribbon.pptx")) == 1


def test_scene_theme_scheme_and_world_gradient(tmp_path):
    scene = {
        "schema_version": 1, "page": {"width": 400, "height": 300},
        "theme": {"dk1": "1B3448", "lt1": "FFFFFF", "accent1": "00585B", "accent2": "E877A4"},
        "objects": [
            {"id": "card", "type": "rect",
             "geometry": {"x": 50, "y": 50, "width": 120, "height": 80},
             "style": {"fill": "accent1"}},
            {"id": "card2", "type": "rect",
             "geometry": {"x": 220, "y": 50, "width": 120, "height": 80},
             "style": {"fill": {"stops": [[0, "accent1", 100], [100, "accent2", 100]], "angle": 45}}},
            {"id": "worlded", "type": "ellipse",
             "geometry": {"x": 150, "y": 170, "width": 90, "height": 90},
             "style": {"fill": {"stops": [[0, "lt1", 100], [100, "accent3", 100]],
                                "world": {"center": [0.4, 0.35], "radius": 0.8}}}},
        ],
    }
    source = _write(tmp_path / "theme.json", scene)
    state = run_request("用场景 JSON 编译出可编辑 PPTX", sources=[str(source)],
                        destination=str(tmp_path / "theme.pptx"))
    assert state["status"] == "succeeded"
    with zipfile.ZipFile(tmp_path / "theme.pptx") as deck:
        theme = deck.read("ppt/theme/theme1.xml").decode()
        slide = deck.read("ppt/slides/slide1.xml").decode()
    assert "00585B" in theme
    assert "schemeClr" in slide and "fillToRect" in slide


def test_scene_compile_native_metal_sphere_adds_contact_shadow(tmp_path):
    scene = {
        "schema_version": 1, "page": {"width": 500, "height": 400},
        "objects": [{"id": "bead", "type": "sphere_material",
                     "geometry": {"frame": {"center": [250, 200], "radius": 60},
                                  "material": {"material": "metal", "base_rgb": "B88763"},
                                  "appearance": {"kind": "native_metal", "shadow": True}}}],
    }
    source = _write(tmp_path / "bead.json", scene)
    state = run_request("用场景 JSON 编译出可编辑 PPTX", sources=[str(source)],
                        destination=str(tmp_path / "bead.pptx"))
    assert state["status"] == "succeeded"
    shapes = _shapes(tmp_path / "bead.pptx")
    assert len(shapes) == 1
    children = list(shapes[0].shapes)
    names = [child.name for child in children]
    assert any("contact shadow" in name for name in names), names
    assert any("3D body" in name for name in names), names


# ---------------------------------------------------------------------------
# path_text smooth / ribbon options
# ---------------------------------------------------------------------------

def test_path_text_smooth_and_ribbon_options(tmp_path):
    from path_text import build

    config = _write(tmp_path / "path-text.json", {
        "page": [600, 400],
        "labels": [
            {"id": "flow", "text": "CO2 flow",
             "points": [[80, 280], [240, 180], [460, 250]], "size": 16, "spacing": 3,
             "smooth": {"count": 30, "tolerance": 0.5}},
            {"id": "ribbon", "points": [[80, 120], [240, 60], [460, 140]], "size": 10,
             "ribbon": {"width": 14, "tip_width": 2}},
        ],
    })
    result = build(config, tmp_path / "out.pptx")
    assert result["ribbons"] == 1
    assert result["characters"] == 8
    shapes = _shapes(tmp_path / "out.pptx")
    assert shapes[-1].name == "ribbon / ribbon"


# ---------------------------------------------------------------------------
# Natural-language entry (no workflow JSON written by the user)
# ---------------------------------------------------------------------------

def test_scene_workflow_natural_language_plan():
    from scene_workflow import plan_from_request

    plan = plan_from_request("把 dot 的填充改成深红，把 card 右移 12 px、上移 8 px，然后接受基线",
                             SIMPLE_SCENE)
    assert plan["ops"] == [
        {"op": "fill", "id": "dot", "rgb": "CC3344"},
        {"op": "move", "id": "card", "dx": 12.0, "dy": -8.0},
    ]
    assert "accept" in plan
    conflict = plan_from_request("场景里 dot 冲突时保留本地", SIMPLE_SCENE)
    assert conflict["resolve"]["choices"] == [{"property": "*", "choice": "keep_local"}]
    with pytest.raises(ValueError):
        plan_from_request("帮我看看这个场景", SIMPLE_SCENE)


def test_scene_workflow_natural_language_request_runs_end_to_end(tmp_path):
    source = _write(tmp_path / "base.scene-ir.json", SIMPLE_SCENE)
    assert _route("把 dot 的填充改成深红，把 card 右移 12 px") == "scene_workflow"
    destination = tmp_path / "out"
    state = run_request("把 dot 的填充改成深红，把 card 右移 12 px、上移 8 px，然后接受基线",
                        sources=[str(source)], destination=str(destination))
    assert state["status"] == "succeeded"
    assert state["metadata"]["route"] == "scene_workflow"
    report = json.loads((destination / "result.json").read_text(encoding="utf-8"))
    assert report["mode"] == "scene_workflow_guarded"
    assert "accept" in report["steps"]
    assert report["accepted_bundle"] == "accepted-1"
    assert (destination / "accepted-1" / "manifest.json").is_file()


def test_xanes_reference_comparison_routes_to_origin_lens():
    assert _route("用 xanes-data.csv 的 XANES 数据画图，以 Ag foil 为参考突出差异") == "origin_lens"
    # A non-XANES "按填充模型改色" deck request stays on localized_style_edit.
    assert _route("按填充模型改色 PPTX 里的原子") == "localized_style_edit"
