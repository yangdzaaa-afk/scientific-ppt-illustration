# SPDX-License-Identifier: MIT
"""Scene IR and crystal-structure routes through the unified entry.

P0 follow-up of the d6911e70 review:

* ``scene_compile`` gives ``scene_compiler.py`` a unified entry; the extended
  registry (26 kinds) makes the previously import-only scientific adapters
  reachable from a Scene IR JSON.
* ``crystal_structure`` turns a real CIF/POSCAR into an editable native crystal
  scene with VESTA colours, basis-axis labels and Miller planes.
* High-symmetry CIFs expand past the 16 KiB per-object metadata limit: the
  in-object record is a re-sealed compact form and the full record goes to a
  sidecar; low-symmetry structures keep the literal full record.
* Natural-language cross-domain misjudgements from the review are pinned:
  crystal requests no longer fall to reference reconstruction or XRD 晶面标注,
  a gradient arrow edit is not a plot fill, and a XANES reference-column zoom
  reaches ``origin_lens``.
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

HIGH_SYMMETRY_CIF = ROOT / "examples/data/r12-cod1000041-original.cif"       # Fm-3m, 192 operations
LOW_SYMMETRY_CIF = ROOT / "examples/data/r13-cod1011159-original.cif"       # R3, 9 expanded sites
P1_CIF = ROOT / "examples/data/r12-cod1000041-explicit-p1.cif"
EXAMPLE_SCENE = ROOT / "examples/scenes/microfluidic-splitter.json"
SLIDE_NS = {"p": "http://schemas.openxmlformats.org/presentationml/2006/main"}


def _route(text):
    return task_router.route(text)["route"]


def _scene_record(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Scene IR through the unified entry
# ---------------------------------------------------------------------------

def test_scene_compile_routes_scene_ir_json_to_editable_pptx(tmp_path):
    assert _route("用场景 JSON 编译出可编辑 PPTX") == "scene_compile"
    assert _route("把 Scene IR 编译成原生 PPTX") == "scene_compile"
    assert _route("编译场景 JSON") == "scene_compile"
    source = tmp_path / "splitter.json"
    source.write_text(EXAMPLE_SCENE.read_text(encoding="utf-8"), encoding="utf-8")
    out = tmp_path / "splitter.pptx"
    state = run_request("用场景 JSON 编译出可编辑 PPTX", sources=[source], destination=out)
    assert state["status"] == "succeeded", state.get("errors")
    report = state["artifacts"]["result_1"]["metadata"]["report"]
    assert report["mode"] == "scene_ir"
    assert report["object_count"] == 14
    # The extended registry is what makes the scientific adapters reachable.
    for kind in ("periodic_structure", "sphere_material", "curved_sweep",
                 "hollow_revolution", "spatial_sweep", "planar_shadows",
                 "shadow_feather", "cylinder_bonds", "label_scene",
                 "curve_arrow_scene", "variable_arrow_scene", "material",
                 "visual_region", "process_graph", "rendered_adsorption"):
        assert kind in report["generator_kinds"]
    deck = Presentation(out)
    assert len(deck.slides) == 1
    assert len(deck.slides[0].shapes) >= 1
    assert not list(out.parent.glob("*.sidecar.json"))


def test_scene_compile_rejects_a_non_scene_ir_json(tmp_path):
    source = tmp_path / "recipe.json"
    source.write_text(json.dumps({"slides": [{"components": []}]}), encoding="utf-8")
    state = run_request("编译场景 JSON", sources=[source], destination=tmp_path / "out.pptx")
    assert state["status"] == "failed"
    assert "Scene IR" in " ".join(str(node.get("error", "")) for node in state["nodes"])


def test_native_scene_route_still_accepts_a_visual_scenes_recipe(tmp_path):
    """The old visual_scenes JSON (components recipe) keeps its own semantics."""
    recipe = {"canvas": [400, 300],
              "slides": [{"components": [{"kind": "h_cell", "box": [20, 20, 360, 200]}]}]}
    source = tmp_path / "recipe.json"
    source.write_text(json.dumps(recipe), encoding="utf-8")
    state = run_request("用原生场景画一个 H 型电解池", sources=[source],
                        destination=tmp_path / "out.pptx")
    assert state["status"] == "succeeded", state.get("errors")
    assert Presentation(tmp_path / "out.pptx").slides


# ---------------------------------------------------------------------------
# Crystal structure route (real CIFs)
# ---------------------------------------------------------------------------

def test_crystal_structure_route_compiles_a_real_high_symmetry_cif(tmp_path):
    assert _route("用 VESTA 风格显示周期晶胞，标出晶轴和晶面") == "crystal_structure"
    assert _route("根据 CIF 绘制 TiO₂ 晶胞和配位多面体，保留可编辑的原生 PPT 对象") == "crystal_structure"
    request = "用 VESTA 风格显示这个 CIF 的周期晶胞，标出 (100) 晶面"
    out = tmp_path / "nacl.pptx"
    state = run_request(request, sources=[HIGH_SYMMETRY_CIF], destination=out)
    assert state["status"] == "succeeded", state.get("errors")
    report = state["artifacts"]["result_1"]["metadata"]["report"]
    assert report["structure"]["source_format"] == "cif1-expanded"
    assert report["structure"]["site_count"] == 8
    assert report["structure"]["elements"] == ["Cl", "Na"]
    assert report["request_options"]["planes"] == [
        {"hkl": [1, 0, 0], "offset": 0.5, "label": "(1 0 0)"}]
    # 192 symmetry aliases push the literal record past 16 KiB: the sidecar
    # carries the full record, the deck stays valid and editable.
    assert report["sidecar_required"] is True
    sidecar = out.with_suffix(".sidecar.json")
    assert sidecar.is_file()
    payload = _scene_record(sidecar)
    assert payload["schema"] == "spi-scene-sidecar-1"
    assert payload["source_sha256"] == report["source_sha256"]
    kind, identity, record = payload["records"][0]["kind"], payload["records"][0]["object"], payload["records"][0]["record"]
    assert (kind, identity) == ("periodic_structure", "crystal")
    # The full record holds the literal details (49 KB of aliases) and the
    # structure round-trips as the untouched source expansion.
    details = json.loads(record["source_details"])
    assert len(details["site_aliases"]) == 8
    from periodic_structure import PeriodicStructure
    restored = PeriodicStructure.from_record(record)
    assert len(restored.sites) == 8
    # The deck's in-object record is the re-sealed compact form.
    with zipfile.ZipFile(out) as archive:
        root = etree.fromstring(archive.read("ppt/slides/slide1.xml"))
    metadata_nodes = [node for node in root.iter()
                      if node.tag.endswith("}metadata") and node.text
                      and "periodic_structure" in node.text]
    assert metadata_nodes
    group = [n for n in metadata_nodes if json.loads(n.text).get("role") == "periodic_structure"]
    embedded = json.loads(group[0].text)
    assert embedded["record_form"] == "compact"
    assert embedded["source_details_sidecar_required"] is True
    compact_record = embedded["periodic_structure"]
    compact_details = json.loads(compact_record["source_details"])
    assert compact_details["omitted"] == "source_details"
    assert compact_details["source_details_sha256"] == embedded["source_details_sha256"]
    from periodic_structure import PeriodicStructure as PS
    assert len(PS.from_record(compact_record).sites) == 8
    assert len(Presentation(out).slides[0].shapes) >= 1


def test_crystal_structure_keeps_the_literal_record_when_it_fits(tmp_path):
    out = tmp_path / "quartz.pptx"
    state = run_request("用 VESTA 风格显示周期晶胞", sources=[LOW_SYMMETRY_CIF], destination=out)
    assert state["status"] == "succeeded", state.get("errors")
    report = state["artifacts"]["result_1"]["metadata"]["report"]
    assert report["structure"]["site_count"] == 9
    assert "sidecar_required" not in report
    assert not out.with_suffix(".sidecar.json").exists()
    with zipfile.ZipFile(out) as archive:
        root = etree.fromstring(archive.read("ppt/slides/slide1.xml"))
    groups = [json.loads(n.text) for n in root.iter()
              if n.tag.endswith("}metadata") and n.text and "periodic_structure" in n.text]
    role = [g for g in groups if g.get("role") == "periodic_structure"]
    assert role and role[0]["periodic_structure"]["source_format"] == "cif1-expanded"
    assert "record_form" not in role[0]


def test_crystal_structure_options_only_come_from_the_request(tmp_path):
    out = tmp_path / "cells"
    request = "根据这个 CIF 画 2×2×2 超胞，标出 (111) 晶面，方位角 40"
    state = run_request(request, sources=[P1_CIF], destination=out)
    assert state["status"] == "succeeded", state.get("errors")
    report = state["artifacts"]["result_1"]["metadata"]["report"]
    options = report["request_options"]
    assert options["supercell"] == [2, 2, 2]
    assert options["planes"][0]["hkl"] == [1, 1, 1]
    assert options["camera"]["azimuth"] == 40.0
    assert (out / "scenes.pptx").is_file() and (out / "scene.record.json").is_file()


# ---------------------------------------------------------------------------
# Natural-language misjudgement regressions from the review
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("request_text,expected", [
    ("根据 CIF 绘制 TiO₂ 晶胞和配位多面体，保留可编辑的原生 PPT 对象", "crystal_structure"),
    ("用 VESTA 风格显示周期晶胞，标出晶轴和晶面", "crystal_structure"),
    ("把电极周围的箭头改为渐变曲线，绕开标签", "localized_style_edit"),
    ("把 Ag K-edge XANES 的近边放大，以第4列 Ag foil 为参考突出差异", "origin_lens"),
    ("把三条 Ag K-edge XANES 近边放大，突出差异，保留 Origin 联动", "origin_lens"),
    ("把 Ag K-edge XANES 的近边放大，保留 Origin 联动", "origin_lens"),
])
def test_review_misjudgements_now_route_to_their_domain(request_text, expected):
    assert _route(request_text) == expected


@pytest.mark.parametrize("request_text,expected", [
    ("去掉figure3f的线条下渐变颜色", "figure_source_inspection"),
    ("去掉曲线的渐变填充", "figure_source_inspection"),
    ("把 XPS 曲线下的填充颜色改为浅蓝", "origin_spectra"),
    ("执行晶面标注", "origin_spectra"),
    ("把 TiO2 的 (101) 晶面标出来", "origin_spectra"),
    ("批量 VESTA 构型加入 SI", "vesta_batch_si"),
    ("这是 XRD 谱，标出晶面指数", "origin_spectra"),
    ("把 Ag K-edge XANES 放大", "microscopy"),   # bare zoom without any link/reference cue keeps its prior (catalog) route
])
def test_neighbouring_requests_keep_their_existing_route(request_text, expected):
    assert _route(request_text) == expected


def test_high_symmetry_sidecar_is_not_written_for_the_cheap_scene_compile(tmp_path):
    """A plain built-in Scene IR never creates a structure sidecar."""
    scene = {"schema_version": 1, "page": {"width": 600, "height": 400},
             "objects": [{"id": "box", "type": "rect",
                          "geometry": {"x": 10, "y": 10, "width": 100, "height": 50},
                          "style": {"fill": "AABBCC"}}]}
    source = tmp_path / "flat.json"
    source.write_text(json.dumps(scene), encoding="utf-8")
    out = tmp_path / "flat.pptx"
    state = run_request("编译场景 JSON", sources=[source], destination=out)
    assert state["status"] == "succeeded", state.get("errors")
    assert not out.with_suffix(".sidecar.json").exists()


def test_scene_compile_accepts_extended_types_visual_region_process_graph_texture(tmp_path):
    """The extended registry reaches the newer adapters through the unified entry."""
    scene = {
        "schema_version": 1, "page": {"width": 900, "height": 500},
        "parameters": {"w": 200, "h": 100, "pitch": 24},
        "objects": [
            {"id": "textured", "type": "visual_region",
             "geometry": {
                 "region": {"op": "polygon", "outer": [[0, 0], ["w", 0], ["w", "h"], [0, "h"]]},
                 "material": {"recipe": "metal"},
                 "textures": [{"id": "brush", "kind": "brushed", "color": "D5E5EF",
                               "seed": 2207, "spacing": "pitch", "width": 1.2}]},
             "style": {"fill": "6F919E"}},
            {"id": "graph", "type": "process_graph", "geometry": {
                "canvas": [900, 500],
                "nodes": [
                    {"instance_id": "feed", "source_id": "material:feed",
                     "outer": [[60, 190], [200, 190], [200, 270], [60, 270]],
                     "anchors": [["out", [200, 230]]], "fill": "E2EAF0"},
                    {"instance_id": "treat", "source_id": "stage:treatment",
                     "outer": [[360, 190], [520, 190], [520, 270], [360, 270]],
                     "anchors": [["in", [360, 230]]], "fill": "EAE2D8"}],
                "ports": [
                    {"port_id": "feed-out", "node_id": "feed", "anchor_id": "out",
                     "escape": [220, 230], "corridor_radius_px": 12},
                    {"port_id": "treat-in", "node_id": "treat", "anchor_id": "in",
                     "escape": [340, 230], "corridor_radius_px": 12}],
                "edges": [{"edge_id": "e1", "source_id": "author:e1", "source_port": "feed-out",
                           "target_port": "treat-in", "kind": "transport"}],
                "labels": [{"label_id": "feed-name", "source_id": "caption:feed-name", "text": "Feed",
                            "anchor": [60, 150], "fixed_top_left": [60, 150], "size": 12}]}},
        ],
    }
    source = tmp_path / "extended.json"
    source.write_text(json.dumps(scene), encoding="utf-8")
    out = tmp_path / "extended.pptx"
    state = run_request("用场景 JSON 编译出可编辑 PPTX", sources=[source], destination=out)
    assert state["status"] == "succeeded", state.get("errors")
    report = state["artifacts"]["result_1"]["metadata"]["report"]
    assert set(report["objects"]) == {"textured", "graph"}
    assert {"visual_region", "process_graph"}.issubset(set(report["generator_kinds"]))
    assert out.is_file() and out.stat().st_size > 0


def test_direct_scene_cli_exposes_and_executes_extended_sphere_material(tmp_path, capsys):
    import json
    from scene_compiler import main
    main(['--list-kinds'])
    discovery = json.loads(capsys.readouterr().out)
    assert discovery['registry'] == 'extended' and 'sphere_material' in discovery['kinds']
    main(['--registry', 'core', '--list-kinds'])
    core = json.loads(capsys.readouterr().out)
    assert core['registry'] == 'core' and 'sphere_material' not in core['kinds']
    scene = {'schema_version': 1, 'page': {'width': 400, 'height': 250}, 'objects': [
        {'id': 'sphere', 'type': 'sphere_material', 'geometry': {'frame': {'center': [120, 100], 'radius': 32},
         'material': {'material': 'metal', 'base_rgb': 'B88763', 'opacity': 25},
         'appearance': {'kind': 'native_metal', 'shadow': True}}}]}
    source, out = tmp_path/'scene.json', tmp_path/'result.pptx'
    source.write_text(json.dumps(scene))
    import subprocess
    process = subprocess.run([sys.executable, str(ROOT/'scripts/scene_compiler.py'),
                              '--scene', str(source), '--output', str(out)],
                             capture_output=True, text=True, timeout=60)
    assert process.returncode == 0, process.stderr
    from pptx import Presentation
    sphere, = Presentation(out).slides[0].shapes
    assert len(sphere.shapes) == 2
    body = next(s for s in sphere.shapes if s.name.endswith('3D body'))
    assert [n.get('val') for n in body._element.xpath('.//a:solidFill/a:srgbClr/a:alpha')] == ['25000']


def test_direct_extended_cli_preserves_large_structure_sidecar_and_existing_files(tmp_path):
    from crystal_scene import load_structure, build_scene
    from scene_compiler import main
    struct = load_structure(HIGH_SYMMETRY_CIF)
    src = tmp_path / 'crystal.json'
    src.write_text(json.dumps(build_scene(struct)))
    out = tmp_path / 'crystal.pptx'
    side = out.with_suffix('.sidecar.json')
    side.write_bytes(b'user-file')
    with pytest.raises(FileExistsError):
        main(['--scene', str(src), '--output', str(out)])
    assert side.read_bytes() == b'user-file' and not out.exists() and not out.with_suffix('.scene.json').exists()
    side.unlink()
    main(['--scene', str(src), '--output', str(out)])
    assert out.is_file() and out.with_suffix('.scene.json').is_file()
    saved = json.loads(side.read_text())
    assert saved['schema'] == 'spi-scene-sidecar-1'
    assert saved['records'][0]['kind'] == 'periodic_structure'
