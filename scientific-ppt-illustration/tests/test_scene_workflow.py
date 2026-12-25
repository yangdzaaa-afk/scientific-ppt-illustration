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


def _real_edited_deck(folder, identity="dot", *, rgb=None, dx=0):
    """Inputs made independently of the workflow (mimic a saved native edit)."""
    from scene_compiler import SceneCompiler
    base, latest = folder / "original.pptx", folder / "edited.pptx"
    SceneCompiler().compile(SIMPLE_SCENE).canvas.save(base)
    ns = {"p": "http://schemas.openxmlformats.org/presentationml/2006/main",
          "a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
    with zipfile.ZipFile(base) as src, zipfile.ZipFile(latest, "x") as dest:
        for info in src.infolist():
            content = src.read(info)
            if info.filename == "ppt/slides/slide1.xml":
                root = etree.fromstring(content)
                shape, = root.xpath("//p:sp[p:nvSpPr/p:cNvPr[@name=$name]]", name=identity, namespaces=ns)
                if rgb:
                    shape.find("p:spPr/a:solidFill/a:srgbClr", ns).set("val", rgb)
                if dx:
                    off = shape.find("p:spPr/a:xfrm/a:off", ns)
                    off.set("x", str(int(off.get("x")) + dx * 10160))
                content = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            dest.writestr(info, content)
    return base, latest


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
    real_base, real_edit = _real_edited_deck(tmp_path, "label", dx=20)
    originals = [path.read_bytes() for path in (real_base, real_edit)]
    spec = _write(tmp_path / "workflow.json", {
        "scene": "base.json", "baseline_pptx": real_base.name, "edited_pptx": real_edit.name,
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
    assert report["steps"] == ["load_baseline", "use_edited", "diff", "manual", "plan",
                               "apply", "analyze"]
    assert report["workflow"]["plan"]["status"] == "ready"
    assert report["workflow"]["manual"]["changed"] == ["label"]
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
    assert shapes["label"].left == 140 * 10160
    assert [path.read_bytes() for path in (real_base, real_edit)] == originals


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
    real_base, real_edit = _real_edited_deck(tmp_path, rgb="8899AA")
    _write(tmp_path / "base.json", SIMPLE_SCENE)
    spec = _write(tmp_path / "workflow.json", {
        "scene": "base.json", "baseline_pptx": real_base.name, "edited_pptx": real_edit.name,
        "accept": {"actor": "reviewer", "reason": "Explicit acceptance of the resolved deck"},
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
    real_base, real_edit = _real_edited_deck(tmp_path, rgb="8899AA")
    _write(tmp_path / "base.json", SIMPLE_SCENE)
    spec = _write(tmp_path / "workflow.json", {
        "scene": "base.json", "baseline_pptx": real_base.name, "edited_pptx": real_edit.name,
        "accept": {"actor": "reviewer", "reason": "Explicit acceptance of the resolved deck"},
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
    assert conflict["resolve"]["choices"] == [{"scene_id": "dot", "property": "*", "choice": "keep_local"}]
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


def test_xanes_reference_comparison_does_not_add_an_unrequested_lens():
    assert _route("用 xanes-data.csv 的 XANES 数据画图，以 Ag foil 为参考突出差异") == "scientific_data_plot"
    # A non-XANES "按填充模型改色" deck request stays on localized_style_edit.
    assert _route("按填充模型改色 PPTX 里的原子") == "localized_style_edit"


# File-level production regressions; read back the actual editable candidate.
@pytest.mark.parametrize("suffix,accepted", [("，只预览", False), ("，只预览，不要保存基线", False),
                                            ("，然后保存基线", True)])
def test_plain_edit_does_not_move_unrequested_objects(tmp_path, suffix, accepted):
    source = _write(tmp_path / "base.scene-ir.json", SIMPLE_SCENE)
    original = source.read_bytes()
    out = tmp_path / "result"
    state = run_request("把 dot 的填充改成浅蓝" + suffix, sources=[source], destination=out)
    assert state["status"] == "succeeded"
    report = json.loads((out / "result.json").read_text())
    assert report["workflow"]["manual"]["changed"] == []
    assert (out / "accepted-1").exists() is accepted
    decks = [out / report["candidate"]] + ([out / "accepted-1" / "baseline.pptx"] if accepted else [])
    before = {s.name: s for s in _shapes(out / "work" / "baseline.pptx")}
    for deck in decks:
        after = {s.name: s for s in _shapes(deck)}
        assert str(after["dot"].fill.fore_color.rgb) == "A8D5E8"
        for identity in ("card", "label"):
            assert etree.tostring(after[identity]._element, method="c14n") == etree.tostring(
                before[identity]._element, method="c14n")
    assert source.read_bytes() == original


@pytest.mark.parametrize("control", ["保存基线", "接受为基线", "只预览，不要保存基线"])
def test_scene_lifecycle_stage_is_not_a_separate_edit_route(tmp_path, control):
    from scientific_ppt import plan_request
    src = _write(tmp_path / "base.scene-ir.json", SIMPLE_SCENE)
    request = "把 dot 的填充改成浅蓝，然后" + control
    plan = plan_request(request, sources=[src])
    assert plan["route"]["route"] == "scene_workflow" and not plan.get("unsupported_chain")
    assert list(tmp_path.iterdir()) == [src]  # advisory discovery does not accept/write anything


@pytest.mark.parametrize("extra", ["导出 PDF", "对 Word 主文进行期刊格式审校"])
def test_scene_lifecycle_does_not_swallow_a_separate_deliverable(tmp_path, extra):
    from scientific_ppt import plan_request
    src = _write(tmp_path / "base.scene-ir.json", SIMPLE_SCENE)
    original = src.read_bytes()
    request = "把 dot 的填充改成浅蓝，然后保存基线，然后" + extra
    plan = plan_request(request, sources=[src])
    chain = plan["unsupported_chain"]
    assert [s["route"] for s in chain[:2]] == ["scene_workflow", "scene_workflow"]
    assert len(chain) == 3 and chain[2]["request"] == extra and chain[2]["route"] != "scene_workflow"
    dst = tmp_path / "out"
    result = run_request(request, sources=[src], destination=dst)
    assert result["status"] == "needs_input" and not dst.exists() and src.read_bytes() == original


@pytest.mark.parametrize("kind", ["unbound", "saved PPTX", "structured workflow", "malformed JSON"])
def test_baseline_control_needs_plain_scene_not_an_unrelated_source(tmp_path, kind):
    from scene_workflow import bound_control_stages
    src = None
    if kind == "saved PPTX":
        src = tmp_path / "draft.pptx"; Presentation().save(src)
    elif kind == "structured workflow":
        src = _write(tmp_path / "workflow.json", {"scene": "scene.json", "ops": []})
    elif kind == "malformed JSON":
        src = tmp_path / "broken.json"; src.write_text("{")
    assert not bound_control_stages(src, ["把 dot 的填充改成浅蓝", "保存基线"])


def test_baseline_control_is_not_a_substring_or_a_global_save_route(tmp_path):
    from scene_workflow import bound_control_stages
    from scientific_ppt import plan_request
    src = _write(tmp_path / "base.scene-ir.json", SIMPLE_SCENE)
    parts = ["把 dot 的填充改成浅蓝", "把 label 的文字改成“保存基线”", "保存基线并导出 PDF", "把本图保存为PNG"]
    assert not bound_control_stages(src, parts)
    plan = plan_request("生成化学结构，然后保存基线", sources=[src])
    assert plan["route"]["route"] != "scene_workflow"


def test_all_objects_update_and_physical_units(tmp_path):
    src = _write(tmp_path / "base.scene-ir.json", SIMPLE_SCENE)
    out = tmp_path / "result"
    state = run_request("把 dot 的填充改成浅蓝而不是红色，把 card 右移 12 mm，把 label 的文字改成保存基线",
                        sources=[src], destination=out)
    assert state["status"] == "succeeded"
    after = {s.name: s for s in _shapes(out / "updated.pptx")}
    assert after["card"].left == 100 * 10160 + 12 * 36000
    assert str(after["dot"].fill.fore_color.rgb) == "A8D5E8"
    assert after["label"].text == "保存基线"
    assert not (out / "accepted-1").exists()
    assert not (out / "accepted-0").exists()


@pytest.mark.parametrize("request_text", [
    "把 dot 的填充改成浅蓝，把 unknown 右移 12 px",
    "把 dot 的填充改成浅蓝，把 card 右移 12 furlongs",
    "把 dot 的填充改成红色或绿色",
    "把 dot 的填充改成浅蓝，冲突时保留本地",
    "把 dot 的填充改成浅蓝，只预览，然后接受基线",
])
def test_incomplete_or_conflicting_language_never_commits(tmp_path, request_text):
    src = _write(tmp_path / "base.scene-ir.json", SIMPLE_SCENE)
    original = src.read_bytes()
    out = tmp_path / "out"
    state = run_request(request_text, sources=[src], destination=out)
    assert state["status"] != "succeeded"
    assert not (out / "updated.pptx").exists()
    assert not (out / "accepted-1").exists()
    assert src.read_bytes() == original


def test_quoted_text_is_not_an_accept_or_move_command(tmp_path):
    src = _write(tmp_path / "base.scene-ir.json", SIMPLE_SCENE)
    out = tmp_path / "out"
    state = run_request("把 label 的文字改成“审查，保存基线，把 card 右移 8 px”", sources=[src], destination=out)
    assert state["status"] == "succeeded"
    after = {s.name: s for s in _shapes(out / "updated.pptx")}
    assert after["label"].text == "审查，保存基线，把 card 右移 8 px"
    assert after["card"].left == 100 * 10160
    assert not (out / "accepted-1").exists()


def test_real_conflict_refusal_propagates_and_resolution_does_not_autoaccept(tmp_path):
    base, edited = _real_edited_deck(tmp_path, rgb="8899AA")
    _write(tmp_path / "base.scene-ir.json", SIMPLE_SCENE)
    spec = {"scene": "base.scene-ir.json", "baseline_pptx": base.name, "edited_pptx": edited.name,
            "ops": [{"op": "fill", "id": "dot", "rgb": "CC3344"}]}
    w = _write(tmp_path / "workflow.json", spec)
    first = run_request("场景工作流", sources=[w], destination=tmp_path / "blocked")
    assert first["status"] == "failed"
    assert not (tmp_path / "blocked" / "updated.pptx").exists()

    spec["resolve"] = {"actor": "tester", "reason": "keep the real edit",
                       "choices": [{"scene_id": "dot", "property": "fill_rgb", "choice": "keep_local"}]}
    w = _write(w, spec)
    out = tmp_path / "resolved"
    state = run_request("场景工作流", sources=[w], destination=out)
    assert state["status"] == "succeeded"
    assert not (out / "accepted-0").exists() and not (out / "accepted-1").exists()
    assert str(next(s for s in _shapes(out / "resolved.pptx") if s.name == "dot").fill.fore_color.rgb) == "8899AA"


def test_real_deck_without_scene_requests_the_missing_input(tmp_path):
    _, edited = _real_edited_deck(tmp_path, rgb="8899AA")
    out = tmp_path / "out"
    state = run_request("把 dot 的填充改成浅蓝", sources=[edited], destination=out)
    assert state["status"] == "needs_input"
    assert "Scene IR" in str(state["action_registry"]["missing_parameters"])
    assert not out.exists()

def test_production_workflow_does_not_accept_unreviewed_manual_override(tmp_path):
    base, edited = _real_edited_deck(tmp_path, "card", dx=7)
    scene = _write(tmp_path / "scene.json", SIMPLE_SCENE)
    originals = [v.read_bytes() for v in (scene, base, edited)]
    spec = {"scene": scene.name, "baseline_pptx": base.name, "edited_pptx": edited.name,
            "ops": [{"op": "fill", "id": "dot", "rgb": "CC3344"}],
            "accept": {"actor": "tester", "reason": "accept requested edit only"}}
    w = _write(tmp_path / "workflow.json", spec)
    first = tmp_path / "first"
    assert run_request("场景工作流", sources=[w], destination=first)["status"] == "failed"
    assert (first / "acceptance.preview.json").is_file()
    assert not (first / "accepted-1").exists()
    spec["accept"]["reviewed_override_ids"] = ["card"]
    spec["accept"]["reviewed_edited_sha256"] = json.loads((first / "acceptance.preview.json").read_text())["workflow_edited_sha256"]
    w = _write(w, spec)
    out = tmp_path / "reviewed"
    assert run_request("场景工作流", sources=[w], destination=out)["status"] == "succeeded"
    shapes = {s.name: s for s in _shapes(out / "accepted-1" / "baseline.pptx")}
    assert shapes["card"].left == (100 + 7) * 10160 and str(shapes["dot"].fill.fore_color.rgb) == "CC3344"
    assert [v.read_bytes() for v in (scene, base, edited)] == originals


def test_readonly_acceptance_constraint_overrides_structured_spec(tmp_path):
    src = _write(tmp_path / "base.json", SIMPLE_SCENE)
    spec = _write(tmp_path / "workflow.json", {"scene": src.name,
                  "ops": [{"op": "fill", "id": "dot", "rgb": "CC3344"}],
                  "accept": {"actor": "reviewer", "reason": "previous structured request"}})
    out = tmp_path / "out"
    state = run_request("场景工作流：只预览，不要保存基线", sources=[spec], destination=out)
    assert state["status"] == "succeeded"
    assert (out / "updated.pptx").is_file() and not (out / "accepted-1").exists()


def test_scene_accepts_real_baseline_edit_pair_as_sources(tmp_path):
    base, edited = _real_edited_deck(tmp_path, identity="card", dx=9)
    src = _write(tmp_path / "scene.json", SIMPLE_SCENE)
    before = edited.read_bytes()
    out = tmp_path / "out"
    incomplete = run_request("把 dot 的填充改成浅蓝", sources=[src, edited], destination=out)
    assert incomplete["status"] == "needs_input" and not out.exists()
    state = run_request("把 dot 的填充改成浅蓝", sources=[src, base, edited], destination=out)
    assert state["status"] == "succeeded"
    shapes = {s.name: s for s in _shapes(out / "updated.pptx")}
    assert shapes["card"].left == 109 * 10160 and str(shapes["dot"].fill.fore_color.rgb) == "A8D5E8"
    assert edited.read_bytes() == before


def test_missing_candidate_can_never_be_reported_as_succeeded(tmp_path, monkeypatch):
    import scene_update
    src = _write(tmp_path / "scene.json", SIMPLE_SCENE)
    out = tmp_path / "out"
    monkeypatch.setattr(scene_update, "apply_update", lambda *a, **kw: None)
    state = run_request("把 dot 的填充改成浅蓝", sources=[src], destination=out)
    assert state["status"] == "failed"
    assert not (out / "result.json").exists() and not (out / "updated.pptx").exists()


def test_scene_bundle_does_not_create_directory_named_like_a_deck(tmp_path):
    src = _write(tmp_path / "scene.json", SIMPLE_SCENE)
    out = tmp_path / "candidate.pptx"
    state = run_request("把 dot 的填充改成浅蓝", sources=[src], destination=out)
    assert state["status"] == "failed" and not out.exists()
