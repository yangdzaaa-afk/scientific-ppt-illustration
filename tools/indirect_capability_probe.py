#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Verify the tier-B ("indirect") capabilities with concrete unified-entry tasks.

`docs/entry-coverage.json` classifies a capability as ``B_indirect`` when its
implementation script is inside the import closure of some route handler. That
only proves the module can be imported, not that any of its functions run for a
real task. This probe builds one concrete task per tier-B capability, runs it in
a fresh subprocess through ``scientific_ppt.run_request``, and records which
functions defined in the capability's own implementation modules are actually
entered while the task executes (``sys.monitoring`` PY_START events, with a
``sys.setprofile`` fallback for Python < 3.12).

Verdicts (per capability, literal definition):

* ``executed``      - at least one function defined in one of the capability's
                      implementation modules was entered during the run;
* ``imported_only`` - no such function was entered, but at least one
                      implementation module was imported (already loaded or
                      imported lazily by the run);
* ``not_reached``   - no function entered and no implementation module imported.

``core_executed`` additionally answers the harder question "did the capability's
characteristic module(s) run?", where the characteristic modules are curated per
capability below and exclude shared helpers that other capabilities own.

Usage:
    python tools/indirect_capability_probe.py                 # run all probes + write reports
    python tools/indirect_capability_probe.py --only C001,C004
    python tools/indirect_capability_probe.py --check         # verify reports without running
    python tools/indirect_capability_probe.py --record-supplement C029  # refresh only this later cohort

The worker mode is internal: ``--worker <capability-id> --work <fresh dir>``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SKILL = REPO / "scientific-ppt-illustration"
SCRIPTS = SKILL / "scripts"
AUDIT = REPO / "docs" / "entry-coverage.json"
OUT_JSON = REPO / "docs" / "indirect-capability-verification.json"
OUT_MD = REPO / "docs" / "indirect-capability-verification.md"
SCHEMA = "indirect-capability-verification-v1"
VERDICTS = ("executed", "imported_only", "not_reached")
FEATURE_LEVELS = ("yes", "partial", "no")
WORKER_TIMEOUT = 150


# --------------------------------------------------------------------------
# Fixtures (run-time generated; nothing binary is committed)
# --------------------------------------------------------------------------
def _write_json(path: Path, value) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


def _deck_two_rects(path: Path) -> Path:
    """Two plain rectangles + one connector-like flow, used for merge/reconnect."""
    from PIL import Image
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
    from pptx.util import Mm, Pt

    prs = Presentation()
    img = path.parent / "old.png"
    Image.new("RGB", (160, 80), "green").save(img)
    for index in range(2):
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        for name, x, y, w, h in [
            ("wall", 5, 10, 60, 60), ("fixed", 90, 10, 10, 10),
            ("hole", 20, 20, 20, 15), ("anode", 120, 25, 20, 10),
        ]:
            shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Mm(x), Mm(y), Mm(w), Mm(h))
            shape.name = name
            shape.line.width = Pt(1)
            shape.line.color.rgb = RGBColor.from_string("304050")
        cx = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Mm(15), Mm(25), Mm(80), Mm(25))
        cx.name = "flow"
        label = slide.shapes.add_textbox(Mm(10), Mm(75), Mm(60), Mm(8))
        label.name = "gas_label"
        for t in ["O", "2"]:
            run = label.text_frame.paragraphs[0].add_run()
            run.text = t
            run.font.name = "Arial"
            run.font.size = Pt(12 + index)
            run.font.color.rgb = RGBColor.from_string("123456")
            if t == "2":
                run._r.get_or_add_rPr().set("baseline", "-25000")
        if not index:
            slide.shapes.add_picture(str(img), Mm(10), Mm(95), Mm(80), Mm(40)).name = "overview"
    prs.save(path)
    return path


def _deck_labelled_panels(path: Path) -> Path:
    """Three mixed-aspect panels + companion labels, used for a reflow task."""
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Mm, Pt

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    specs = [
        ("wide", 5, 20, 80, 30, 11, "Calibri"),
        ("tall", 90, 20, 30, 80, 9, "Times New Roman"),
        ("square", 125, 20, 40, 40, 10, "Arial"),
    ]
    for name, x, y, w, h, size, face in specs:
        shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Mm(x), Mm(y), Mm(w), Mm(h))
        shape.name = name
        paragraph = shape.text_frame.paragraphs[0]
        first = paragraph.add_run()
        first.text = name + " "
        first.font.size, first.font.name = Pt(size), face
        sub = paragraph.add_run()
        sub.text = "2"
        sub.font.size, sub.font.name = Pt(size), face
        sub._r.get_or_add_rPr().set("baseline", "-25000")
    for name, text, runs in [
        ("wide_label", "a) Wide", [("Wide", 10, "Times New Roman")]),
        ("tall_label", "b) Tall", [("Tall", 9, "Calibri"), ("second line", 9, "Calibri")]),
        ("square_label", "c) Square", [("Square", 8, "Arial")]),
    ]:
        box = slide.shapes.add_textbox(Mm(5), Mm(12), Mm(30), Mm(5))
        box.name = name
        frame = box.text_frame
        frame.paragraphs[0].text = ""
        for index, (_, size, face) in enumerate(runs):
            paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
            run = paragraph.add_run()
            run.text = text if index == 0 else runs[index][0]
            run.font.size, run.font.name = Pt(size), face
    legend = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Mm(5), Mm(150), Mm(35), Mm(12))
    legend.name = "legend"
    run = legend.text_frame.paragraphs[0].add_run()
    run.text = "Legend"
    run.font.size, run.font.name = Pt(7), "Calibri"
    prs.save(path)
    return path


def _deck_atoms(path: Path, count: int = 24) -> Path:
    """One slide with `count` plain ovals named "O / N" for the named-atom edit."""
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Mm

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    for i in range(1, count + 1):
        shape = slide.shapes.add_shape(
            MSO_SHAPE.OVAL, Mm(8 + (i % 8) * 20), Mm(8 + (i // 8) * 20), Mm(12), Mm(12)
        )
        shape.name = f"O / {i}"
        shape.fill.solid()
        shape.fill.fore_color.rgb = RGBColor.from_string("8899AA")
        shape.line.fill.background()
    prs.save(path)
    return path


def _deck_colour(path: Path, color: str) -> Path:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Mm

    prs = Presentation()
    for _ in range(2):
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        for n, name in enumerate(["Cu/1", "Cu/2", "Ag/1"]):
            obj = slide.shapes.add_shape(MSO_SHAPE.OVAL, Mm(10 + n * 20), Mm(10), Mm(10), Mm(10))
            obj.name = name
            obj.fill.solid()
            obj.fill.fore_color.rgb = RGBColor.from_string(color)
    prs.save(path)
    return path


# --------------------------------------------------------------------------
# Scenario builders: each returns one concrete run_request call
# --------------------------------------------------------------------------
def _simple_scene_ir():
    return {
        "schema_version": 1, "page": {"width": 900, "height": 500},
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


def sc_scene_workflow(work: Path) -> dict:
    """scene_workflow route: diff -> guarded finite update -> analyze."""
    folder = work / "workflow"
    folder.mkdir(parents=True, exist_ok=True)
    _write_json(folder / "base.scene-ir.json", _simple_scene_ir())
    spec = _write_json(folder / "workflow.json", {
        "scene": "base.scene-ir.json",
        "ops": [{"op": "fill", "id": "dot", "rgb": "CC3344"},
                {"op": "move", "id": "card", "dx": 12, "dy": -8}],
    })
    return {"request": "场景工作流：对比并应用有限更新", "sources": [spec],
            "destination": work / "flow-out"}


def sc_scene_workflow_conflict(work: Path) -> dict:
    """scene_workflow route (conflict): explicit B/A/C/D resolution + accept."""
    folder = work / "conflict"
    folder.mkdir(parents=True, exist_ok=True)
    _write_json(folder / "base.scene-ir.json", _simple_scene_ir())
    from zipfile import ZipFile
    from lxml import etree
    from scene_compiler import SceneCompiler

    baseline = folder / "baseline.pptx"
    SceneCompiler().compile(_simple_scene_ir()).canvas.save(baseline)
    ns = {"p": "http://schemas.openxmlformats.org/presentationml/2006/main",
          "a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
    with ZipFile(baseline) as src, ZipFile(folder / "edited.pptx", "x") as dst:
        for info in src.infolist():
            data = src.read(info)
            if info.filename == "ppt/slides/slide1.xml":
                root = etree.fromstring(data)
                color, = root.xpath('//p:sp[p:nvSpPr/p:cNvPr[@name="dot"]]/p:spPr/a:solidFill/a:srgbClr', namespaces=ns)
                color.set("val", "8899AA")
                data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            dst.writestr(info, data)
    spec = _write_json(folder / "workflow.json", {
        "scene": "base.scene-ir.json",
        "baseline_pptx": "baseline.pptx", "edited_pptx": "edited.pptx",
        "accept": {"actor": "reviewer", "reason": "Explicitly accept resolved fixture"},
        "ops": [{"op": "fill", "id": "dot", "rgb": "CC3344"}],
        "resolve": {"actor": "reviewer", "reason": "Explicit conflict on dot fill",
                    "choices": [{"property": "fill_rgb", "choice": "take_source"}]},
    })
    return {"request": "场景工作流：冲突解析与接受基线", "sources": [spec],
            "destination": work / "conflict-out"}


def sc_path_text(work: Path) -> dict:
    """path_text_edit route with smooth resampling and a variable-width ribbon."""
    folder = work / "path-text"
    folder.mkdir(parents=True, exist_ok=True)
    config = _write_json(folder / "path-text.json", {
        "page": [600, 400],
        "labels": [
            {"id": "flow", "text": "CO2 flow",
             "points": [[80, 280], [240, 180], [460, 250]], "size": 16, "spacing": 3,
             "smooth": {"count": 30, "tolerance": 0.5}},
            {"id": "ribbon", "points": [[80, 120], [240, 60], [460, 140]], "size": 10,
             "ribbon": {"width": 14, "tip_width": 2}},
        ],
    })
    return {"request": "沿折线排布可编辑路径文字", "sources": [config],
            "destination": work / "path-text.pptx"}


def sc_h_cell(work: Path) -> dict:
    return {"request": "画个H 型池示意图", "destination": work / "out"}


def sc_scene_ir(work: Path) -> dict:
    """scene_compile route: a Scene IR JSON using extended scientific adapters."""
    scene = {
        "schema_version": 1,
        "page": {"width": 900, "height": 500},
        "parameters": {"w": 480, "h": 175, "hole_x": 185, "pitch": 24, "gap": 38,
                       "grain_pitch": 82},
        "theme": {"dk1": "1B3448", "lt1": "FFFFFF", "accent1": "00585B", "accent2": "E877A4",
                  "accent3": "3A7CA5"},
        "objects": [
            {"id": "metal", "type": "sphere_material",
             "geometry": {"frame": {"center": [300, 250], "radius": 60},
                          "material": {"material": "metal", "base_rgb": "3A7CA5"}}},
            {"id": "bead", "type": "sphere_material",
             "geometry": {"frame": {"center": [150, 120], "radius": 34},
                          "material": {"material": "metal", "base_rgb": "B88763"},
                          "appearance": {"kind": "native_metal", "shadow": True,
                                         "shadow_opacity": 30}}},
            {"id": "curved", "type": "region",
             "geometry": {"op": "curve", "tolerance": 0.5,
                          "commands": [["M", 560, 300], ["C", 640, 240, 720, 260, 760, 330],
                                        ["C", 800, 400, 680, 450, 560, 400], ["Z"]]},
             "style": {"fill": "accent1"}},
            {"id": "ribbon", "type": "path",
             "geometry": {"commands": [["M", 60, 380], ["L", 200, 330], ["L", 340, 420]],
                          "smooth": {"tolerance": 0.5},
                          "ribbon": {"width": 16, "tip_width": 2}},
             "style": {"fill": "E877A4"}},
            {"id": "themed", "type": "rect",
             "geometry": {"x": 720, "y": 60, "width": 120, "height": 60},
             "style": {"fill": "accent2"}},
            {"id": "worlded", "type": "ellipse",
             "geometry": {"x": 700, "y": 160, "width": 110, "height": 110},
             "style": {"fill": {"stops": [[0, "lt1", 100], [100, "accent3", 100]],
                                "world": {"center": [0.4, 0.35], "radius": 0.8}}}},
            {"id": "slab", "type": "material",
             "geometry": {"frame": {"kind": "plane", "center": [520, 250], "size": [120, 80]},
                          "material": {"material": "ceramic", "base_rgb": "C8C2B8"}}},
            {"id": "label", "type": "text",
             "geometry": {"x": 40, "y": 20, "width": 400, "height": 40, "text": "Scene IR compile"}},
            {"id": "native3d", "type": "rect",
             "geometry": {"x": 100, "y": 100, "width": 200, "height": 100},
             "native3d": {"depth": 12, "bevel_top": [2, 2], "bevel_bottom": [2, 2],
                          "rotation": [10, 20, 0], "material": "metal"}},
            {"id": "callouts", "type": "label_scene", "geometry": {
                "canvas": [440, 280],
                "obstacles": [{"id": "porous-plate", "source_id": "device:plate",
                               "outer": [[20, 20], [420, 20], [420, 260], [20, 260]],
                               "holes": [[[160, 85], [280, 85], [280, 205], [160, 205]]]},
                              {"id": "feed-port", "source_id": "device:feed",
                               "outer": [[170, 80], [180, 80], [180, 120], [170, 120]]}],
                "forbidden": [{"id": "legend", "source_id": "device:legend",
                               "outer": [[335, 30], [415, 30], [415, 65], [335, 65]]}],
                "labels": [{"id": "pore-callout", "source_id": "device:pore", "text": "Pore",
                            "anchor": [220, 145], "preferred": ["N", "S", "E", "W"],
                            "font": {"family": "sans"}, "size": 10, "leader_anchor": [166, 145],
                            "min_gap": 3, "max_candidates": 32}],
                "routes": [{"id": "feed-link", "source_id": "device:feed", "target_id": "device:plate",
                            "source_ports": [{"point": [185, 100]}],
                            "target_ports": [{"point": [270, 100], "arrow_tip": [280, 100],
                                              "obstacle_id": "porous-plate"}],
                            "clearance": 2.5, "tolerance": 0.1, "width": 1.2,
                            "max_nodes": 260, "max_visibility_edges": 30000,
                            "max_search_states": 30000}]}},
            {"id": "textured", "type": "visual_region",
             "geometry": {
                 "region": {"op": "difference",
                            "a": {"op": "polygon", "outer": [[0, 0], ["w", 0], ["w", "h"], [0, "h"]]},
                            "b": {"op": "polygon", "outer": [["hole_x", 35], ["hole_x + 75", 35], ["hole_x + 75", "h - 30"], ["hole_x", "h - 30"]]}},
                 "material": {"recipe": "metal", "roughness": 0.24, "light_direction": [-0.6, -0.3, 1]},
                 "textures": [{"id": "brush", "kind": "brushed", "color": "D5E5EF", "seed": 2207,
                               "angle_degrees": 9, "spacing": "pitch", "width": 1.2, "jitter": 0.25}]},
             "style": {"fill": "6F919E", "stroke": None}},
            {"id": "grain", "type": "visual_region",
             "geometry": {
                 "region": {"op": "difference",
                            "a": {"op": "polygon", "outer": [[0, 0], ["w", 0], ["w", "h"], [0, "h"]]},
                            "b": {"op": "polygon", "outer": [["w * 0.76", "h * 0.3"], ["w + 5", "h * 0.3"], ["w + 5", "h * 0.7"], ["w * 0.76", "h * 0.7"]]}},
                 "material": {"recipe": "ceramic", "roughness": 0.48, "light_direction": [-0.5, -0.4, 1]},
                 "textures": [{"id": "grains", "kind": "grain", "color": "876A45", "seed": 779,
                               "angle_degrees": 17, "spacing": "grain_pitch", "width": 1.5}]},
             "style": {"fill": "DDCFAC", "stroke": None}},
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
                "edges": [{"edge_id": "e1", "source_id": "author:e1",
                           "source_port": "feed-out", "target_port": "treat-in", "kind": "transport"}],
                "labels": [{"label_id": "feed-name", "source_id": "caption:feed-name", "text": "Feed",
                            "anchor": [60, 150], "fixed_top_left": [60, 150],
                            "preferred": ["N", "S", "E", "W"], "size": 12}]}},
            {"id": "smooth", "type": "svg_path",
             "geometry": {"d": "M-70 0C-70 -40 -30 -70 0 -70C30 -70 70 -40 70 0C70 40 30 70 0 70C-30 70 -70 40 -70 0Z"},
             "transform": {"translate": [760, 300]},
             "style": {"fill": "9AB7C6", "stroke": "3C5A68", "line_width": 1.5}},
            {"id": "adsorption", "type": "rendered_adsorption",
             "geometry": {"x": 560, "y": 360, "width": 200, "height": 140,
                          "atoms": [{"key": "S1", "role": "support", "xyz": [0, 0, 0]},
                                    {"key": "A1", "role": "adsorbate", "xyz": [0, 1.1, 0]}],
                          "connections": [["S1", "A1", "bond"]]}},
            {"id": "outline", "type": "region",
             "geometry": {"op": "stroke", "points": [[100, 100], [300, 100], [300, 300]],
                          "width": 12, "cap": "round", "join": "round"},
             "style": {"fill": "3366AA"}},
            {"id": "grow", "type": "region",
             "geometry": {"op": "offset", "distance": 8, "join": "round",
                          "input": {"op": "polygon",
                                    "outer": [[500, 100], [700, 100], [700, 300], [500, 300]]}},
             "style": {"fill": "CC5533"}},
            {"id": "stroked", "type": "rect",
             "geometry": {"x": 600, "y": 80, "width": 180, "height": 90},
             "style": {"fill": "DDE6EC", "stroke": "223344", "line_width": 2,
                       "line_cap": "round", "line_join": "round", "miter_limit": 8}},
            {"id": "shadowed", "type": "planar_shadows", "geometry": {
                "receiver": {"origin": [0, 0, 0], "u": [1, 0, 0], "v": [0, 0, -1]},
                "domain": [{"outer": [[-4, -3], [4, -3], [4, 3], [-4, 3]]}],
                "occluders": [{"id": "sheet", "source": "probe", "vertices": [[-1, 1, -1], [1, 1, -1], [1, 1, 1], [-1, 1, 1]], "faces": [[0, 1, 2, 3]]}],
                "camera": {"azimuth": 0, "elevation": 45, "origin": [450, 380], "scale": 40},
                "light": {"directions": [[-0.3, 0.8, 0.6]]},
                "style": {"rgb": "233344", "opacity": 0.4}}},
        ],
    }
    source = _write_json(work / "scene-ir.json", scene)
    return {"request": "用场景 JSON 编译出可编辑 PPTX", "sources": [source],
            "destination": work / "scene-out.pptx"}


def sc_scene_sweep(work: Path) -> dict:
    """scene_compile route with a curved_sweep Scene IR (bend + tube)."""
    scene = {
        "schema_version": 1, "page": {"width": 900, "height": 500},
        "objects": [{"id": "sweep", "type": "curved_sweep", "geometry": {
            "sweep": {"cubics": [[[-4, 0], [-2, 2], [2, -2], [4, 0]]], "radius": 0.32},
            "camera": {"origin": [450, 250], "scale": 40, "azimuth": 25, "elevation": 8}}}],
    }
    source = _write_json(work / "sweep-scene.json", scene)
    return {"request": "用场景 JSON 编译出可编辑 PPTX", "sources": [source],
            "destination": work / "sweep-out.pptx"}


def sc_scene_mesh(work: Path) -> dict:
    """scene_compile route with a mesh_scene Scene IR example."""
    source = work / "mesh-polyhedra.json"
    shutil.copyfile(SKILL / "examples/scenes/mesh-polyhedra.json", source)
    return {"request": "用场景 JSON 编译出可编辑 PPTX", "sources": [source],
            "destination": work / "mesh-out.pptx"}


def sc_mesh_visible_edges(work: Path) -> dict:
    task = sc_scene_mesh(work)
    path = task["sources"][0]
    scene = json.loads(path.read_text("utf8"))
    geometry = next(obj["geometry"] for obj in scene["objects"] if obj["type"] == "mesh_scene")
    geometry.pop("seam_width", None)
    geometry["opaque_visibility"] = {"mode": "local_depth", "edge_mode": "features"}
    scene["objects"].append({
        "id": "analytic", "type": "mesh_scene", "geometry": {
            "camera": {"azimuth": 0, "elevation": 0, "origin": [200, 200], "scale": 50},
            "opaque_visibility": {"mode": "local_depth", "edge_mode": "features"},
            "layers": [
                {"name": "Rear", "vertices": [[-2,-2,0],[2,-2,0],[2,2,0],[-2,2,0]],
                 "faces": [[0,1,2,3]]},
                {"name": "Front", "vertices": [[-.5,-3,1],[.5,-3,1],[.5,3,1],[-.5,3,1]],
                 "faces": [[0,1,2,3]], "fill": "BC7964"}]}})
    _write_json(path, scene)
    return task


def sc_local_radial(work: Path) -> dict:
    scene = {"schema_version": 1, "page": {"width": 400, "height": 300}, "objects": []}
    for i, (kind, reach) in enumerate((("r80", .8), ("r25", .25), ("r50s", .5), ("linear", None))):
        fill = {"stops": [[0, "lt1", 100], [100, "accent3", 100]]}
        if reach is None:
            fill["angle"] = 30
        else:
            fill["world"] = {"center": [.4, .35], "radius": reach,
                             "scale": [.5, .5] if kind == "r50s" else [1, 1]}
        scene["objects"].append({"id": kind, "type": "ellipse",
                                 "geometry": {"x": 90*i, "y": 15, "width": 80, "height": 80},
                                 "style": {"fill": fill}})
    return {"request": "用场景 JSON 编译出可编辑 PPTX", "sources": [_write_json(work/"field.json", scene)],
            "destination": work/"local-radial.pptx"}


def sc_scene_mesh_processing(work: Path) -> dict:
    """scene_compile route with the mesh-processing Scene IR example."""
    source = work / "mesh-processing.json"
    shutil.copyfile(SKILL / "examples/scenes/mesh-processing.json", source)
    return {"request": "用场景 JSON 编译出可编辑 PPTX", "sources": [source],
            "destination": work / "mesh-processing-out.pptx"}


def sc_crystal(work: Path) -> dict:
    """crystal_structure route: a real CIF compiled as a periodic structure scene."""
    source = SKILL / "examples/data/r12-cod1000041-original.cif"
    return {"request": "用 VESTA 风格显示这个 CIF 的周期晶胞，标出 (100) 晶面",
            "sources": [source], "destination": work / "crystal-out.pptx"}


def sc_scene_components(work: Path) -> dict:
    """native_scene with multi-phase / particle / solvation components."""
    kinds = ["core_shell", "honeycomb", "solvation", "cof", "heterojunction",
             "double_layer", "mesoporous", "polyhedron"]
    config = _write_json(work / "scene.json", {"slides": [{"components": [{"kind": k}]} for k in kinds]})
    return {"request": "生成原生场景幻灯片", "sources": [config], "destination": work / "out"}


def sc_site_views(work: Path) -> dict:
    src = work / "scene.json"
    shutil.copyfile(SKILL / "assets" / "site-mechanism-example.json", src)
    return {"request": "site_views 单原子位点机理对比", "sources": [src], "destination": work / "out"}


def sc_recon_surface(work: Path) -> dict:
    """reference_figure_reconstruction with spheres, gradient paths and labels."""
    import hashlib
    from PIL import Image

    image = work / "bounds.png"
    Image.new("RGB", (500, 300), "white").save(image)
    spec = {
        "source": image.name,
        "sha256": hashlib.sha256(image.read_bytes()).hexdigest(),
        "width_mm": 100,
        "objects": [
            {"kind": "surface", "id": "patch",
             "corners_px": [[155, 90], [445, 124], [328, 258], [36, 196]],
             "diameters_px": [32, 39], "colors": [["397B96"] * 10 for _ in range(7)]},
            {"kind": "path", "id": "fade",
             "path_px": [["M", 40, 60], ["L", 105, 63], ["L", 105, 37], ["Z"]],
             "fill": {"stops": [[0, "E38747", 0], [100, "E38747", 95]]}},
            {"kind": "sphere", "id": "marker", "box_px": [87, 31, 38, 38], "fill": "E38747"},
            {"kind": "path", "id": "arrow", "path_px": [["M", 130, 50], ["Q", 186, 10, 242, 58]],
             "arrow": True, "stroke": "293B4D", "dash": "dash"},
            {"kind": "label", "role": "equation", "id": "variable", "box_px": [249, 32, 64, 38],
             "text": "E_c", "size_pt": 14, "italic": True},
            {"kind": "label", "id": "index", "box_px": [20, 104, 42, 26], "text": "A",
             "size_pt": 10, "rotation": -90},
        ],
    }
    config = _write_json(work / "spec.json", spec)
    return {"request": "把参考图拆成可编辑 PPT", "sources": [config], "destination": work / "out"}


def _cube_text() -> str:
    values = []
    for i in range(3):
        for j in range(3):
            for k in range(3):
                values.append(str((i - 1) ** 2 + (j - 1) ** 2 + (k - 1) ** 2))
    return "\n".join([
        "cube field", "generated regression", "0 0 0 0", "3 1 0 0",
        "3 0 1 0", "3 0 0 1", *values,
    ])


def sc_render3d_field(work: Path) -> dict:
    """rendered_3d_scene: explicit atoms + connections + Cube isosurface."""
    layers = [
        {"kind": "atoms", "atoms": [
            {"key": "A", "xyz": [0, 0, 0], "radius": .25, "color": "7A8790"},
            {"key": "B", "xyz": [1.4, 0, 0], "radius": .20, "color": "D17A3A"},
        ]},
        {"kind": "connections", "connections": [{"a": "A", "b": "B", "order": 1, "radius": .05}]},
        {"kind": "orbital", "cube_text": _cube_text(), "levels": [1.5],
         "colors": ["#6A9BCB"], "field_role": "caller-declared orbital-like field"},
    ]
    config = _write_json(work / "scene.json", {"width": 480, "height": 360, "layers": layers})
    return {"request": "三维构型等值面", "sources": [config], "destination": work / "surface.png"}


def sc_micro_profile(work: Path) -> dict:
    """microscopy config: line profiles over a 16-bit TIFF (micro_profiles.study)."""
    import numpy as np
    from PIL import Image

    folder = work / "micro"
    folder.mkdir(parents=True, exist_ok=True)
    values = np.arange(48 * 50, dtype=np.uint16).reshape(48, 50)
    Image.fromarray(values).save(folder / "source.tif")
    job = {
        "mode": "profile", "source": "source.tif", "roi": [6, 5, 32, 32],
        "paths": [
            {"name": "A", "start": [8, 21], "end": [34, 21], "color": "#0E7655"},
            {"name": "B", "start": [23, 32], "end": [23, 9]},
        ],
        "step": 0.2, "unit": "nm", "centered": True,
    }
    config = _write_json(folder / "job.json", job)
    return {"request": "根据显微图配置生成线扫描轮廓", "sources": [config], "destination": work / "out"}


def sc_field_neb(work: Path) -> dict:
    """field_panels: descriptor + NEB path + derived free-energy jobs, assembled."""
    folder = work / "fields"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "d.csv").write_text("x,y,z\n1,0,1\n0,0,2\n1,1,3\n0,1,4\n", encoding="utf-8")
    (folder / "e.csv").write_text("d,E,B\n0,2,2\n1,4,5\n2,1,1\n", encoding="utf-8")
    jobs = [
        {"id": "d", "mode": "descriptor", "source": "d.csv", "x": "x", "y": "y", "z": "z",
         "axes": ["A", "B"]},
        {"id": "e", "mode": "neb", "source": "e.csv", "coordinate": "d", "energy_eV": "E"},
        {"id": "f", "mode": "free_energy", "source": "e.csv", "step": "d", "paths": ["E", "B"],
         "half_width": 0.2, "axes": ["Path", "G (eV)"]},
    ]
    config = _write_json(folder / "job.json", {"jobs": jobs})
    return {"request": "准备 NEB 能量路径", "sources": [config], "destination": work / "out",
            "assemble": True}


def sc_palette(work: Path) -> dict:
    """paper_visual_consistency with a bound multi-deck palette job."""
    folder = work / "palette"
    folder.mkdir(parents=True, exist_ok=True)
    _deck_colour(folder / "a.pptx", "AABBCC")
    _deck_colour(folder / "b.pptx", "00585B")
    spec = {
        "entities": [{"id": "Cu", "role": "catalyst"}, {"id": "Ag", "role": "catalyst"}],
        "existing": {"Cu": "#00585B", "Ag": "#FF9900"},
        "documents": {
            name: {"source": name, "palette_bindings": [{
                "entity": "Cu", "select": {"prefix": "Cu/"}, "except": {"names": ["Cu/2"]},
                "expected": 2,
            }]} for name in ("a.pptx", "b.pptx")
        },
    }
    config = _write_json(folder / "job.json", spec)
    return {"request": "跨图统一配色", "sources": [config], "destination": work / "out"}


def sc_style_audit(work: Path) -> dict:
    src = _deck_colour(work / "deck.pptx", "AABBCC")
    return {"request": "只检查配色，不要修改", "sources": [src]}


def sc_pdf_review(work: Path) -> dict:
    import pymupdf

    pdf = work / "manuscript.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 100), "Figure 1. Adsorption energy of Cu single atoms.", fontsize=10)
    page.insert_text((72, 130), "Table 1. Binding energies (eV).", fontsize=8)
    doc.save(pdf)
    doc.close()
    return {"request": "检查投稿 PDF 的印刷质量", "sources": [pdf]}


def sc_reflow(work: Path) -> dict:
    src = _deck_labelled_panels(work / "panels.pptx")
    operations = [{
        "slide": 1,
        "reflow": {
            "region_mm": [0, 5, 160, 100], "gap_mm": 3, "columns": 2, "relabel": True,
            "label_pt": 9, "text_font": "Arial", "print_width_mm": 170,
            "panels": [
                {"name": "wide", "label": "wide_label"},
                {"name": "tall", "label": "tall_label"},
                {"name": "square", "label": "square_label"},
            ],
        },
    }]
    return {"request": "不改颜色，只重新排一下面板", "sources": [src],
            "destination": work / "reflowed.pptx", "operations": operations}


def sc_iteration_preview(work: Path) -> dict:
    """iteration_preview route: real PowerPoint renders the changed deck once."""
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Mm

    folder = work / "preview"
    folder.mkdir(parents=True, exist_ok=True)
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    obj = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Mm(20), Mm(20), Mm(60), Mm(40))
    obj.fill.solid()
    obj.fill.fore_color.rgb = RGBColor(0x33, 0x44, 0x55)
    deck.save(folder / "candidate.pptx")
    config = _write_json(folder / "decks.json", {
        "decks": [{"source": "candidate.pptx", "slides": [1], "width_px": 800}]})
    return {"request": "用缓存的预览批量检查修改后的图稿", "sources": [config],
            "destination": work / "preview-out", "allow_host": True}


def sc_geom_merge(work: Path) -> dict:
    src = _deck_two_rects(work / "geometry.pptx")
    operations = [
        {"slide": 1, "name": "wall", "merge": {"with": {"name": "hole"}, "operation": "difference"}},
        {"slide": 1, "name": "flow",
         "reconnect": {"start": {"name": "anode", "site": 1}, "end": {"name": "fixed", "site": 3}}},
    ]
    return {"request": "只修改图稿第1页：把 wall 和 hole 合并成一个形状，并重连 flow", "sources": [src],
            "destination": work / "geometry-out.pptx", "operations": operations}


def sc_atom_edit(work: Path) -> dict:
    src = _deck_atoms(work / "atoms.pptx", 24)
    return {"request": "把24个氧原子改为#CC3344，保留O/2不变", "sources": [src],
            "destination": work / "atoms-out.pptx"}


def sc_research_talk(work: Path) -> dict:
    """research_talk: source-linked talk built from a docx/csv/png fixture."""
    from docx import Document
    from PIL import Image
    from pptx import Presentation

    sys.path.insert(0, str(SCRIPTS))
    from manuscript_objects import apply

    root = work / "talk"
    data = root / "data"
    data.mkdir(parents=True)
    doc = Document()
    doc.add_paragraph("@fig")
    doc.save(data / "blank.docx")
    apply(
        data / "blank.docx",
        {"objects": [{"anchor": "@fig", "kind": "Figure", "id": "cell", "caption": "O_{2} scan."}]},
        data / "paper.docx",
    )
    (data / "data.csv").write_text("T\n298\n", encoding="utf8")
    _write_json(data / "bindings.json", {
        "sources": {"run": "data.csv"},
        "documents": {"main": {"source": "paper.docx"}},
        "objects": {"figure": {
            "inputs": ["run"],
            "word": {"document": "main", "bookmark": "cell"},
            "origin": {"panel": "1/plot", "deck": "donor.pptx"},
        }},
    })
    Image.new("RGB", (160, 90), "white").save(root / "image.png")
    template = Presentation()
    template.slides.add_slide(template.slide_layouts[6])
    template.save(root / "template.pptx")
    config = {
        "mode": "literature", "template": "template.pptx", "bindings": "data/bindings.json",
        "citations": {"figure": "Author (2025)"},
        "artwork": {"figure": {"source": "image.png", "label": "O_{2}"}},
        "slides": [{
            "section": "results",
            "bullets": [{"object": "figure", "scope": "paragraph"}],
            "artwork": ["figure"],
            "notes": "Read conditions.",
        }],
    }
    request = _write_json(root / "request.json", config)
    return {"request": "按配置编排学术汇报", "sources": [request], "destination": work / "talk-out",
            "allow_host": True}


def _deck_style(path: Path, *, fonts=("Arial", "Arial"), sizes=(10, 10),
                rgb=(0, 127, 135)) -> Path:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Mm, Pt

    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    for i in range(2):
        box = slide.shapes.add_textbox(Mm(10 + i * 70), Mm(10), Mm(50), Mm(10))
        box.name = f"panel_{i}_label"
        run = box.text_frame.paragraphs[0].add_run()
        run.text = f"Panel {i}"
        run.font.name = fonts[i]
        run.font.size = Pt(sizes[i])
        run.font.color.rgb = RGBColor(*rgb)
    deck.save(path)
    return path


def sc_template_style(work: Path) -> dict:
    """template_style route: learn a template profile from one deck, apply it to another."""
    folder = work / "style"
    folder.mkdir(parents=True, exist_ok=True)
    template = _deck_style(folder / "template.pptx", rgb=(0, 127, 135))
    target = _deck_style(folder / "target.pptx", fonts=("Calibri", "Calibri"), sizes=(12, 12))
    roles = _write_json(folder / "roles.json", [{
        "role": "labels", "slides": [1], "select": {"suffix": "_label"},
        "fields": ["font", "font_pt", "text_rgb"],
    }])
    return {"request": "从模板学习并套用模板样式到目标 PPT",
            "sources": [template, roles, target], "destination": work / "styled.pptx"}


def sc_figure_contract(work: Path) -> dict:
    """figure_contract route: freeze a figure task contract from a request JSON."""
    folder = work / "contract"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "reference.pptx").write_bytes(b"reference-v1")
    request = _write_json(folder / "contract-request.json", {
        "task": "重建催化剂机理 Scheme", "delivery_mode": "Hybrid", "verification": "scientific",
        "scope": {"include": ["scheme", "catalyst_surface"], "exclude": ["data_audit"]},
        "constraints": ["保留三维材质和深度关系", "避免整页图片"],
        "sources": ["reference.pptx"], "outputs": ["out/figure.pptx"],
        "panels": [{"id": "surface", "role": "catalyst_surface", "source": "reference.pptx",
                    "box_mm": [10, 20, 80, 50]}],
    })
    return {"request": "为这次图稿修改生成任务契约，锁定范围和视觉约束",
            "sources": [request], "destination": work / "frozen.json"}


def sc_optical_window(work: Path) -> dict:
    # The author supplies the section and the height fraction (not a volume
    # fraction). Do not supply precomputed layers, colors of stops or z order.
    inserts = [{"name": name, "slot": slot, "fill": "886644",
                "commands": [["M", x, 25], ["L", x+10, 25], ["L", x+10, 135],
                             ["L", x, 135], ["Z"]]}
               for name, slot, x in (("Rear", "behind_liquid", 30), ("Probe", "interior", 70))]
    src = _write_json(work / "optical-window.json", {
        "schema_version": 1, "page": {"width": 470, "height": 310},
        "objects": [{"type": "optical_vessel", "id": "Cell", "geometry": {
            "section": {"kind": "window", "outer": [0, 0, 180, 160], "inner": [12, 16, 168, 144]},
            "view": {"origin": [80, 46], "scale": 1},
            "liquid": {"level": .625, "color": "2B768A", "opacity": .32},
            "glass": {"tint": "9AD9E2", "front_alpha": .08}, "inserts": inserts}}]})
    return {"request": "按这份场景方案原样生成可编辑的 PPT", "sources": [src],
            "destination": work / "optical-window.pptx"}


def sc_progressive_catalog(work):
    from indirect_discovery_checks import REQUEST
    return {"request": REQUEST["C080"], "sources": [_deck_atoms(work / "oxygen.pptx", 6)],
            "destination": work / "chosen.pptx"}


def sc_technique_lookup(work):
    from indirect_discovery_checks import REQUEST
    spec = _write_json(work / "taper.json", {"page": [210,140], "labels": [{"id":"transfer",
        "points":[[20,68],[178,68]], "color":"B86C37", "ribbon":{"width":18,"tip_width":4,"samples":6}}]})
    return {"request": REQUEST["C108"], "sources":[spec], "destination":work / "taper.pptx"}


SCENARIOS = {
    "progressive_catalog": sc_progressive_catalog,
    "technique_lookup": sc_technique_lookup,
    "optical_window": sc_optical_window,
    "h_cell": sc_h_cell,
    "template_style": sc_template_style,
    "figure_contract": sc_figure_contract,
    "scene_ir": sc_scene_ir,
    "scene_workflow": sc_scene_workflow,
    "scene_workflow_conflict": sc_scene_workflow_conflict,
    "path_text": sc_path_text,
    "scene_mesh": sc_scene_mesh,
    "mesh_visible_edges": sc_mesh_visible_edges,
    "local_radial": sc_local_radial,
    "scene_mesh_processing": sc_scene_mesh_processing,
    "scene_sweep": sc_scene_sweep,
    "crystal": sc_crystal,
    "scene_components": sc_scene_components,
    "site_views": sc_site_views,
    "recon_surface": sc_recon_surface,
    "render3d_field": sc_render3d_field,
    "micro_profile": sc_micro_profile,
    "field_neb": sc_field_neb,
    "palette": sc_palette,
    "style_audit": sc_style_audit,
    "pdf_review": sc_pdf_review,
    "reflow": sc_reflow,
    "iteration_preview": sc_iteration_preview,
    "geom_merge": sc_geom_merge,
    "atom_edit": sc_atom_edit,
    "research_talk": sc_research_talk,
}


# --------------------------------------------------------------------------
# Capability table: id -> (scenario, characteristic modules, static note)
# "characteristic modules" are curated subsets of the capability's own
# implementation scripts (scripts/*.py in docs/entry-coverage.json) that carry
# the capability's headline feature; shared helpers owned by other capabilities
# are left out.
# --------------------------------------------------------------------------
PROBES = {
    "C001": ("h_cell", ["pptx_primitives"]),
    "C002": ("scene_ir", ["svg_paths", "scene_svg_paths", "path_geometry", "contour_geometry"]),
    "C003": ("scene_ir", ["planar_geometry", "scene_regions"]),
    "C004": ("scene_ir", ["native3d"]),
    "C005": ("scene_ir", ["native3d"]),
    "C006": ("scene_mesh", ["spatial_geometry", "scene_mesh", "mesh_visibility", "scene_diff_mesh"]),
    "C007": ("h_cell", ["pptx_primitives"]),
    "C008": ("scene_ir", ["native3d"]),
    "C009": ("scene_ir", ["native3d", "material_compiler"]),
    "C010": ("scene_ir", ["advanced_drawingml", "planar_shadows", "scene_planar_shadows",
                         "shadow_feather", "scene_shadow_feather"]),
    "C011": ("scene_ir", ["advanced_drawingml"]),
    "C012": ("scene_ir", ["advanced_drawingml"]),
    "C013": ("scene_ir", ["scientific_components", "projected_illustration", "route_paths",
                        "curve_arrows", "scene_label", "scene_curve_arrows",
                        "curve_route_planner", "variable_arrows", "scene_variable_arrows"]),
    "C014": ("h_cell", ["pptx_primitives"]),
    "C015": ("h_cell", ["scientific_components"]),
    "C018": ("scene_ir", ["svg_paths", "scene_svg_paths", "svg_import", "svg_transforms",
                                "svg_paint", "svg_clip", "compile_svg", "structure_data",
                                "periodic_structure", "scene_periodic_structure",
                                "structure_chemistry", "vesta_palette"]),
    "C019": ("scene_ir", ["rendered_structures", "rendered_fields", "rendered_structure",
                                "ball_stick_scene", "cylinder_bonds", "structure_styles",
                                "structure_chemistry", "structure_data", "vesta_palette"]),
    "C020": ("scene_ir", ["font_metrics", "label_layout", "route_paths", "scene_label",
                        "scene_curve_arrows", "curve_route_planner", "crystal_annotations"]),
    "C021": ("scene_ir", ["advanced_drawingml"]),
    "C022": ("scene_sweep", ["sweep_geometry", "spatial_geometry", "curved_sweep",
                                "scene_curved_sweep", "hollow_revolution", "scene_hollow_revolution",
                                "hollow_surface", "scene_hollow_surface", "curved_color_field"]),
    "C024": ("scene_ir", ["procedural_texture", "grain_texture", "surface_texture",
                               "projected_illustration"]),
    "C026": ("scene_ir", ["path_algorithms", "path_geometry", "path_regions",
                            "planar_geometry", "scene_regions"]),
    # path_algorithms via path_text smooth/ribbon task; path_geometry via curve region
    "C027": ("scene_ir", ["optical_layers", "material_compiler", "scene_material",
                           "sphere_material", "scene_sphere_material", "visual_region",
                           "scene_visual", "procedural_texture", "surface_texture"]),
    "C028": ("scene_ir", ["projected_illustration"]),
    "C080": ("progressive_catalog", ["query_capabilities"]),
    "C108": ("technique_lookup", ["query_capabilities","scientific_ppt"]),
    "C029": ("optical_window", ["optical_layers", "scene_optical"]),
    "C031": ("render3d_field", ["cube_data", "volume_geometry", "mesh_processing"]),
    "C032": ("h_cell", ["scientific_components"]),
    "C033": ("scene_ir", ["scene_layout", "scene_compiler"]),
    "C036": ("geom_merge", ["native_connections"]),
    "C037": ("scene_ir", ["native3d"]),
    "C038": ("scene_ir", ["pptx_primitives"]),
    "C039": ("h_cell", ["edit_native"]),
    "C043": ("scene_ir", ["scientific_process_graph"]),
    "C047": ("scene_workflow_conflict", ["edit_native", "scene_diff", "scene_update",
                         "scene_baseline", "scene_versions", "scene_resolution"]),
    "C048": ("scene_mesh_processing", ["projected_illustration", "mesh_processing"]),
    "C051": ("scene_sweep", ["native_color_field", "oblique_tube_surface",
                                "curved_color_field", "hollow_surface"]),
    "C053": ("scene_ir", ["path_algorithms"]),
    "C055": ("micro_profile", ["micro_profiles", "visual_micro", "origin_figures"]),
    "C056": ("geom_merge", ["planar_geometry"]),
    "C061": ("scene_ir", ["native3d"]),
    "C062": ("scene_ir", ["spatial_geometry"]),
    "C063": ("h_cell", ["font_metrics"]),
    "C064": ("mesh_visible_edges", ["mesh_visibility", "scene_mesh", "scene_diff_mesh"]),
    "C065": ("mesh_visible_edges", ["mesh_visibility", "scene_mesh", "scene_diff_mesh"]),
    "C070": ("crystal", ["crystal_geometry", "crystal_annotations", "periodic_structure",
                         "scene_periodic_structure", "vesta_palette", "structure_chemistry"]),
    "C071": ("scene_ir", ["label_layout", "route_paths"]),
    "C072": ("field_neb", ["scalar_fields", "cube_data"]),
    "C077": ("scene_ir", ["scene_compiler", "scene_layout", "scene_regions", "scene_svg_paths",
                          "scene_mesh", "mesh_processing", "scene_diff", "scene_diff_mesh",
                          "scene_update", "scene_baseline", "scene_versions", "mesh_visibility",
                          "scene_visual", "visual_region", "scene_curve_arrows",
                          "curve_route_planner", "scene_curved_sweep", "scene_hollow_revolution",
                          "scene_planar_shadows", "scene_ball_stick"]),
    "C079": ("atom_edit", ["edit_native", "scene_diff", "scene_diff_mesh", "scene_update",
                           "scene_baseline", "scene_versions"]),
    "C082": ("recon_surface", ["projected_illustration"]),
    "C083": ("scene_ir", ["projected_illustration"]),
    "C085": ("local_radial", ["pptx_primitives"]),
    "C086": ("scene_mesh", ["spatial_geometry"]),
    "C087": ("scene_ir", ["planar_geometry"]),
    "C088": ("scene_mesh", ["spatial_geometry", "oblique_tube_surface", "curved_sweep",
                                "scene_curved_sweep"]),
    "C090": ("scene_components", ["material_architectures"]),
    "C101": ("scene_ir", ["drawingml", "query_capabilities"]),
    "C102": ("template_style", ["template_profile", "paper_pdf_style", "publication_styles",
                                "figure_styles"]),
    "C105": ("atom_edit", ["edit_native"]),
    "C109": ("scene_ir", ["pptx_primitives", "spatial_geometry", "scene_compiler",
                          "scene_mesh", "path_geometry", "mesh_visibility"]),
    "C111": ("scene_ir", ["rendered_structures", "scene_rendered_structures"]),
    "C112": ("scene_ir", ["rendered_structures", "adsorption_scene"]),
    "C120": ("research_talk", ["research_talk", "academic_talk"]),
    "C129": ("iteration_preview", ["iteration_preview", "office_session", "figure_panels"]),
    "C130": ("figure_contract", ["figure_task_contract", "semantic_registry",
                                 "powerpoint_visual_review", "reference_reconstruction"]),
}

# Curated judgement after measurement: did the capability's headline feature
# really run in its probe task? "yes" / "partial" / "no" with the evidence.
FEATURES = {
    "C001": ("yes", "Canvas 形状/文字/分组/圆柱原生绘制执行"),
    "C002": ("yes", "scene_compile：svg_path 节点执行 svg_paths.parse_svg_path（SVG d 解析）+ scene_svg_paths 适配器 + Canvas.path"),
    "C003": ("yes", "scene_compile：region 表达式（union/difference/offset/stroke）执行 scene_regions + planar_geometry 布尔"),
    "C004": ("yes", "scene_compile：native3d 旋转对象（scene_ir 场景 native3d 节点）"),
    "C005": ("yes", "scene_compile：native3d 倒角/深度"),
    "C006": ("yes", "scene_mesh：mesh_scene 场景编译执行 scene_mesh/spatial_geometry"),
    "C007": ("yes", "fill_node/gradient/paint 渐变填充执行"),
    "C008": ("yes", "scene_compile：native3d material 节点"),
    "C009": ("yes", "scene_compile：native3d + material 节点（material_compiler）"),
    "C010": ("yes", "scene_compile：planar_shadows 场景节点执行 planar_shadows/scene_planar_shadows/shadow_feather"),
    "C011": ("yes", "scene_compile：advanced_drawingml 描边/填充路径"),
    "C012": ("yes", "scene_compile：line_cap/line_join/miter_limit → set_stroke"),
    "C013": ("yes", "scene_compile：scene_curve_arrows/scene_label/scene_variable_arrows 适配器"),
    "C014": ("yes", "Canvas.group 分组对象树执行"),
    "C015": ("yes", "scientific_components.transparent_vessel 分层遮挡执行"),
    "C018": ("yes", "scene_compile：scene_svg_paths/scene_periodic_structure 适配器"),
    "C019": ("yes", "scene_compile：scene_ball_stick/scene_cylinder_bonds/scene_rendered_structure"),
    "C020": ("yes", "scene_compile：scene_label/scene_curve_arrows/font_metrics"),
    "C021": ("yes", "scene_compile：advanced_drawingml 参数化几何/描边"),
    "C022": ("yes", "scene_sweep：curved_sweep 场景节点执行 curved_sweep/scene_curved_sweep/scene_hollow_*"),
    "C024": ("yes", "scene_compile：visual_region 的 brushed/grain 纹理执行 procedural_texture/grain_texture"),
    "C026": ("yes", "scene_compile：region curve 节点执行 path_geometry.flatten_path；path 节点的 ribbon/smooth 执行 path_algorithms.simplify_polyline/variable_width_outline；path_regions 布尔与 planar_geometry 同场景执行"),
    "C027": ("yes", "scene_compile：sphere_material/material 节点执行 material_compiler/scene_material/scene_sphere_material"),
    "C028": ("yes", "scene_compile：sphere_material 的 appearance=native_metal 执行 projected_illustration.native_metal_sphere + contact_shadow（接触阴影）"),
    "C031": ("yes", "cube_data.parse_cube/CubeData + rendered_fields.cube_surfaces 等值面执行"),
    "C032": ("yes", "scientific_components 装置组件执行"),
    "C033": ("yes", "scene_compile：Scene IR 锚点布局执行 scene_layout/scene_compiler"),
    "C036": ("yes", "native_connections 连接位点计算执行（reconnect 操作）"),
    "C037": ("yes", "scene_compile：native3d 节点（旋转/颜色变换路径）"),
    "C038": ("yes", "scene_compile：Scene IR theme 方案执行 Canvas.apply_theme（写 clrScheme），主题槽填充（accent1/lt1）经 theme_color 生成 schemeClr"),
    "C039": ("yes", "scene_compile 场景：edit_native.set_semantic_metadata 语义元数据写入 + Canvas.apply_theme；批量编辑保护计数在 atom_edit 类任务执行（见 C079/C105/C130）"),
    "C043": ("yes", "scene_compile：process_graph 节点经 scientific_process_graph.prepare_process_graph/emit_process_graph"),
    "C047": ("yes", "scene_workflow 路由（resolve 冲突协议）：scene_resolution.preview_resolution/resolve_report/apply_resolution + scene_baseline.seed_bundle/inspect_acceptance/accept_bundle + scene_versions.inspect_save + scene_update.create_update_plan/apply_update 全部执行"),
    "C048": ("yes", "scene_compile：mesh-processing 示例执行 mesh_processing.process_mesh/inspect_mesh"),
    "C051": ("yes", "scene_sweep：curved_sweep 场景节点执行 native_color_field"),
    "C053": ("yes", "scene_compile：path 节点的 ribbon 选项执行 path_algorithms.variable_width_outline（闭合变宽轮廓）与 simplify_polyline"),
    "C055": ("yes", "visual_micro.run + micro_profiles.study/lines/draw 等执行"),
    "C056": ("yes", "PolygonRegion 多孔/多岛布尔与 to_geometry 执行"),
    "C061": ("yes", "scene_compile：native3d 节点（组合坐标系路径）"),
    "C062": ("yes", "scene_compile：spatial_geometry 相机/投影执行"),
    "C063": ("yes", "font_metrics 字体解析与文本度量执行"),
    "C064": ("yes", "scene_mesh：mesh_scene 场景编译执行 scene_mesh"),
    "C065": ("yes", "scene_mesh：mesh_scene 场景编译执行 scene_mesh"),
    "C070": ("yes", "crystal_structure：crystal_scene → periodic_structure（VESTA 配色/Miller 面）"),
    "C071": ("yes", "scene_compile：label_scene 节点经 label_layout/route_paths 布置标签与连线"),
    "C072": ("yes", "scalar_fields 20 个函数执行（NEB/free_energy 面板）；cube_data 见 C031"),
    "C077": ("yes", "scene_compile：scene_compiler/scene_registry 26 种生成器"),
    "C079": ("yes", "edit_native._batch_edit/_apply_batch_values/patch_pptx 等批量局部改色执行"),
    "C082": ("yes", "reference_figure_reconstruction→figure_reconstruction._draw→projected_illustration.sphere 执行（径向渐变高光椭圆 + gloss）；SphereAppearance.validate 同步执行"),
    "C083": ("yes", "scene_compile：sphere_material 的 appearance=native_metal 执行 native_metal_sphere + contact_shadow（接触面阴影）"),
    "C085": ("yes", "scene_compile：历史人工评级：形状本地径向渐变与线性渐变。center 控制焦点；radius/等比 scale 控制停点分布，不代表任意变换。"),
    "C086": ("yes", "scene_mesh：spatial_geometry 执行"),
    "C087": ("yes", "scene_compile：region 的 stroke/offset 表达式执行 planar_geometry.stroke_to_region/offset"),
    "C088": ("yes", "scene_mesh/scene_sweep：curved_sweep 场景节点执行 oblique_tube_surface/curved_sweep"),
    "C090": ("yes", "material_architectures.core_shell_section_paths/honeycomb_centers 执行"),
    "C101": ("yes", "scene_compile：native3d 节点的参数校验执行 drawingml.validate_scene/validate_bevel/validate_camera_fov/validate_rotation"),
    "C102": ("yes", "template_style 路由执行 template_profile.learn/apply_profile + figure_styles 11 个函数（学习并套用模板样式）"),
    "C105": ("yes", "edit_native.read_inventory/patch_pptx 局部修改执行"),
    "C109": ("yes", "scene_compile：scene_compiler/scene_registry + pptx_primitives"),
    "C111": ("yes", "scene_compile：scene_rendered_structures 适配器"),
    "C112": ("yes", "scene_compile：rendered_adsorption 节点执行 rendered_structures.render_adsorption_png（吸附成键渲染）"),
    "C120": ("yes", "research_talk.build/compile_plan + academic_talk.build 执行并产出 talk.pptx"),
    "C129": ("yes", "iteration_preview：真实 PowerPoint 批量导出预览 page-1.png 并写 cache key"),
    "C130": ("yes", "figure_contract 路由执行 figure_task_contract.prepare 等契约冻结函数并产出 frozen.json"),
}

# Reason + recommendation per capability (used in the per-row note and in the
# imported_only / not_reached sections).
NOTES = {
    "C001": "h_cell 装置场景（experimental_device_scene→visual_scenes）真实执行 pptx_primitives 15 个函数（Canvas.rect/ellipse/path/cylinder/text/group、color、el、fill_node、gradient、paint）。",
    "C002": "scene_compile 场景：svg_path 节点（d 字符串 + 变换）执行 svg_paths.parse_svg_path（SVG path d 全命令解析）与 scene_svg_paths 适配器；region curve 节点执行 path_geometry.flatten_path（曲线展平）；contour_geometry 未执行。",
    "C003": "scene_compile 场景：region 节点的布尔/偏移/描边表达式执行 scene_regions 与 planar_geometry；此前只执行布尔差集。",
    "C004": "scene_compile 场景：native3d 节点（depth/bevel/rotation/material）经 SceneCompiler 编译，native3d 函数执行；此前 h_cell 任务只导入 native3d。",
    "C005": "同 C004：scene_compile 的 native3d 节点执行 depth/bevel。",
    "C006": "scene_mesh 任务：mesh_scene Scene IR（mesh-polyhedra.json）经 scene_compile 编译，scene_mesh + spatial_geometry 执行；此前统一入口无 Scene IR 任务。",
    "C007": "h_cell 任务执行 fill_node/gradient/paint（渐变填充与描边），功能已真实执行。",
    "C008": "同 C004：scene_compile 的 native3d material 节点执行。",
    "C009": "同 C004 + material：scene_compile 场景同时带 native3d 与 material 节点，material_compiler 执行。",
    "C010": "scene_compile 场景：planar_shadows 节点执行 planar_shadows/scene_planar_shadows/shadow_feather/scene_shadow_feather；此前这些模块未导入。",
    "C011": "scene_compile 场景：advanced_drawingml 的 _checked_fill/set_stroke 由 scene_compiler 调用。",
    "C012": "scene_compile 场景：带 line_cap/line_join/miter_limit 的对象触发 advanced_drawingml.set_stroke。",
    "C013": "scene_compile 场景：扩展注册表注册 scene_curve_arrows/scene_label/scene_variable_arrows 适配器并执行；此前箭头规划模块全部未触达。",
    "C014": "h_cell 任务执行 Canvas.group（原生分组对象树），功能已真实执行。",
    "C015": "h_cell 任务执行 scientific_components.transparent_vessel/Component.polyline（透明容器分层遮挡）。",
    "C018": "scene_compile 场景：scene_svg_paths/scene_periodic_structure 适配器随扩展注册表执行；此前只调到 rendered_structures 通用函数。",
    "C019": "scene_compile 场景：scene_ball_stick/scene_cylinder_bonds/scene_rendered_structure 适配器执行；此前球棍与柱键场景未执行。",
    "C020": "scene_compile 场景：scene_label/scene_curve_arrows（字体度量 font_metrics）适配器执行；此前 label_layout/route_paths/scene_label 未导入。",
    "C021": "scene_compile 场景：advanced_drawingml 描边/填充路径执行。",
    "C022": "scene_sweep 任务：curved_sweep Scene IR（cubics+radius）经 scene_compile 编译，curved_sweep/scene_curved_sweep/scene_hollow_revolution/scene_hollow_surface 执行。",
    "C024": "scene_compile 场景：visual_region 节点的 brushed 与 grain 纹理分别执行 procedural_texture/grain_texture；surface_texture（UV 色素）未接入 Scene IR。",
    "C026": "scene_compile 场景：region 节点的 curve 表达式（op=curve + tolerance）经 path_geometry.flatten_path 展平；path 节点的 ribbon/smooth 经 path_algorithms.variable_width_outline/simplify_polyline 生成变宽轮廓；同场景 path_regions 布尔与 planar_geometry 执行。",
    "C027": "scene_compile 场景：sphere_material + material 节点执行 material_compiler/scene_material/scene_sphere_material；此前材质/光学层模块均未导入。",
    "C028": "scene_compile 场景：sphere_material 的 appearance={kind:native_metal} 经 scene_sphere_material 调用 projected_illustration.native_metal_sphere（零挤出倒角球）并生成独立的 contact_shadow 接触阴影椭圆。",
    "C031": "rendered_3d_scene 等值面任务执行 cube_data.parse_cube/CubeData 13 个函数 + rendered_fields.cube_surfaces；volume_geometry、mesh_processing 未执行。",
    "C032": "h_cell 装置场景执行 scientific_components（transparent_vessel/Component/polyline），功能已真实执行。",
    "C033": "scene_compile 场景：Scene IR 的 scene_layout 锚点/布局与 scene_compiler 执行；此前仅导入未执行。",
    "C036": "几何编辑任务（重连 flow 连接线到 anode/fixed）执行 native_connections._site/connection_sites/preset_connection_sites。",
    "C037": "scene_compile 场景：native3d 节点经 SceneCompiler 编译，native3d 函数执行；此前仅导入未执行。",
    "C038": "scene_compile 场景：Scene IR theme 方案（dk1/lt1/accent1/…) 执行 pptx_primitives.Canvas.apply_theme 写入 clrScheme；随后 accent1/lt1 等主题槽填充经 theme_color/schemeClr 保持主题相对。",
    "C039": "scene_compile 场景执行 edit_native.set_semantic_metadata 语义元数据写入（scene_id/scene_type/source_sha256）；批量编辑的 expected/except 保护计数在 localized_style_edit 任务执行（见 C079/C105/C130）。",
    "C043": "scene_compile 场景：process_graph 节点（节点/端口/边/标签/条件）经 scientific_process_graph 准备并发射；新增 Scene IR 适配器 scene_process_graph.py。",
    "C047": "scene_workflow 路由（resolve 冲突协议）：编译基线→模拟手工编辑→scene_resolution.preview_resolution/resolve_report/apply_resolution 显式 B/A/C/D 决策（keep_local/take_source）→scene_versions.inspect_save 保存差分→scene_baseline.seed_bundle/inspect_acceptance/accept_bundle 逐项接受 token 生成 accepted-1 bundle；scene_update.create_update_plan/apply_update 在 guarded 轮次执行。",
    "C048": "scene_compile 场景：mesh-processing 示例（clean + merge_coplanar）执行 mesh_processing 的清理/合并/质量检查；projected_illustration 不在该任务执行路径。",
    "C051": "scene_sweep 任务：curved_sweep Scene IR 编译执行 native_color_field；此前渐变色场/斜管/中空曲面模块未导入。",
    "C053": "scene_compile 场景：path 节点的 ribbon/smooth 选项经 path_algorithms.variable_width_outline（变宽闭合轮廓）与 simplify_polyline 执行；该能力在 WORKSPACE AUDIT 中由 C 档升为 B 档（path_algorithms 进入 scene_compiler 闭包），故补入本探测集。",
    "C055": "microscopy 任务（mode=profile）执行 visual_micro.run/make/positive 与 micro_profiles.study/lines/draw/write_graphs/caption；origin_figures 未触达（需 Origin）。",
    "C056": "布尔差集经 planar_geometry.PolygonRegion（含多孔/多岛 to_geometry）真实执行。",
    "C061": "scene_compile 场景：native3d 节点经 SceneCompiler 编译，native3d 函数执行；此前仅导入未执行。",
    "C062": "scene_compile 场景：spatial_geometry 相机/投影函数执行；此前仅导入期默认预算构造。",
    "C063": "h_cell 装置标注执行 font_metrics（font_face/available_fonts/_font_data/_has_glyph 等）；同一任务不触达标签布局。",
    "C064": "scene_mesh 任务：mesh_scene 场景编译执行 scene_mesh；此前 mesh_visibility/scene_mesh/scene_diff_mesh 未导入。",
    "C065": "同 C064：mesh_scene 场景编译执行 scene_mesh。",
    "C070": "crystal_structure 任务：真实高对称 CIF（Fm-3m NaCl，192 操作）经 crystal_scene → periodic_structure Scene IR → SceneCompiler 编译；crystal_geometry/periodic_structure/scene_periodic_structure/vesta_palette 执行。",
    "C071": "scene_compile 场景：label_scene 节点（labels + routes + 障碍多边形）执行 label_layout/route_paths；此前统一入口无标签/网络布局任务。",
    "C072": "field_panels 的 descriptor/NEB/free_energy 任务执行 scalar_fields 20 个函数（ScalarGrid2D、ColorScale、draw_heatmap/draw_axes 等）；cube_data 由 rendered_3d_scene 等值面任务执行（见 C031）。",
    "C077": "scene_compile 场景：scene_compiler + 扩展注册表 26 种生成器（scene_layout/scene_mesh/scene_regions/scene_svg_paths/…）。此前仅 scene_diff/scene_baseline 两个辅助函数。",
    "C079": "atom_edit 任务（按元素名批量改色、排除 O/2、expected 计数）执行 edit_native._batch_edit/_apply_batch_values/patch_pptx 等 18 个函数；scene_diff/update/baseline/versions 未触达。",
    "C082": "reference_figure_reconstruction→figure_reconstruction._draw→projected_illustration.sphere 执行（径向渐变高光椭圆 + gloss + SphereAppearance.validate 外观校验）。",
    "C083": "scene_compile 场景：sphere_material 的 native_metal 外观执行 projected_illustration.native_metal_sphere + contact_shadow（接触面椭圆阴影），接触面边界由倒角球体与阴影叠合表达。",
    "C085": "形状本地径向场：读取原生焦点、半径及等比缩放对应的渐变停点与线性角度；不支持旋转或非等比变换，不是共享页面坐标场。",
    "C086": "scene_mesh 任务：mesh_scene 场景编译执行 spatial_geometry。",
    "C087": "scene_compile 场景：region 节点的 stroke / offset 表达式执行 planar_geometry.stroke_to_region/offset（多重描边与内外偏移）；此前只执行布尔合并。",
    "C088": "scene_mesh/scene_sweep 任务：curved_sweep 场景节点执行 oblique_tube_surface/curved_sweep。",
    "C090": "native_scene 组件任务（core_shell、honeycomb 等 8 种组件）执行 material_architectures.core_shell_section_paths/honeycomb_centers/_radial_face/_validated_center。",
    "C101": "scene_compile 场景：native3d 节点（rotation/bevel/camera）执行 drawingml.validate_scene/validate_bevel/validate_camera_fov/validate_rotation 枚举校验；validate_native3d 兼容入口未调用。",
    "C102": "工作区并发新增的 template_style 路由（未提交，ws14）任务：从模板学习并套用模板样式到目标 PPT → template_profile.learn/apply_profile + figure_styles 11 个函数执行，产出 styled.pptx；另一路 publication_pdf_review→paper_pdf_style.style（PDF 风格线索）可用，paper_pdf_style/publication_styles 未在本任务执行。审计快照 4934008 为 B 档，探针运行时 tier_now=A_route。",
    "C105": "atom_edit 任务执行 edit_native 的清单读取/局部批量修改（编辑辅助的执行面）；能力描述中的判断/验证规范仍由 agent 执行。",
    "C109": "scene_compile 场景：scene_compiler + scene_registry + pptx_primitives 执行。此前只执行 pptx_primitives 低层 Canvas API。",
    "C111": "scene_compile 场景：scene_rendered_structures 适配器执行；此前只调到 rendered_structures 通用原子/键/相机函数。",
    "C112": "scene_compile 场景：rendered_adsorption 节点（support/site/adsorbate 原子 + 键）执行 rendered_structures.render_adsorption_png；分型键（surface_bond/coordination 等）在 connections 中声明后才走该分支。",
    "C120": "research_talk 任务（allow_host=True，但 build 为纯 python-pptx，不启动 Office 进程）执行 research_talk.build/compile_plan 与 academic_talk.build，产出 talk.pptx。审计快照 4934008 为 B 档（路由未声明 C120），探针运行时 tier_now=A_route（research_talk 已补声明）。",
    "C129": "iteration_preview 任务（allow_host=True）：真实 PowerPoint 渲染 800px 预览 page-1.png，写预览缓存 key 与 preview.json；iteration_preview/office_session/figure_panels 均执行。",

    "C130": "工作区并发新增的 figure_contract 路由（未提交，ws14）任务：为这次图稿修改生成任务契约，锁定范围和视觉约束 → figure_task_contract.prepare/_normalise_panel 等 5 个函数执行，产出 frozen.json（schema scientific-ppt-figure-task-v1）；edit_native/audit_pptx/reference_reconstruction/semantic_registry/powerpoint_visual_review 不在该任务执行路径。审计快照 4934008 为 B 档，探针运行时 tier_now=A_route。",
}


# --------------------------------------------------------------------------
# Audit data
# --------------------------------------------------------------------------
# The 63 tier-B ids assigned for this verification: the `tier == "B_indirect"`
# set of docs/entry-coverage.json at audit commit 4934008.  The working tree
# may move on (concurrently wired routes promote some of them to A_route and
# shrink the live B tier); the report keeps covering these 63 and records
# each capability's live tier at probe time in `tier_now` / `route_now`.
AUDIT_SNAPSHOT = "4934008"
ASSIGNED_TIER_B = (
    "C001", "C002", "C003", "C004", "C005", "C006", "C007", "C008", "C009", "C010",
    "C011", "C012", "C013", "C014", "C015", "C018", "C019", "C020", "C021", "C022",
    "C024", "C026", "C027", "C028", "C031", "C032", "C033", "C036", "C037", "C038",
    "C039", "C043", "C047", "C048", "C051", "C053", "C055", "C056", "C061", "C062",
    "C063", "C064", "C065", "C070", "C071", "C072", "C077", "C079", "C082", "C083",
    "C085", "C086", "C087", "C088", "C090", "C101", "C102", "C105", "C109", "C111",
    "C112", "C120", "C129", "C130",
)


# Later entrants have their own dated receipts: they do not alter either the
# membership or the environment/acceptance counts of the frozen 64-row run.
SUPPLEMENTAL_AUDITS = {"C029": "8453e44", "C080": "8369e02", "C108": "8369e02"}


def _supplement_path(cap_id):
    return OUT_JSON.with_name(f"indirect-capability-{cap_id}.json")


def _audit_capabilities() -> dict[str, dict]:
    data = json.loads(AUDIT.read_text(encoding="utf-8"))
    return {cap["id"]: cap for cap in data["capabilities"]}


def assigned_rows() -> list[dict]:
    """Rows for the assigned capabilities, with live tier/route annotations."""
    caps = _audit_capabilities()
    rows = []
    for cap_id in sorted(set(ASSIGNED_TIER_B) | SUPPLEMENTAL_AUDITS.keys()):
        cap = caps[cap_id]
        modules = [Path(s).stem for s in cap["implementation_scripts"] if s.endswith(".py")]
        rows.append({
            "id": cap_id, "name": cap["name"], "category": cap["category"],
            "status": cap["status"], "modules": modules,
            "tier_at_audit": "B_indirect", "tier_now": cap.get("tier"),
            "routes_now": list(cap.get("routes_any") or []),
        })
    return rows


def live_tier_b_ids() -> list[str]:
    return sorted(cid for cid, cap in _audit_capabilities().items() if cap.get("tier") == "B_indirect")


def _module_file(module: str) -> Path:
    return (SCRIPTS / f"{module}.py").resolve()


# --------------------------------------------------------------------------
# Worker: one fresh subprocess per capability
# --------------------------------------------------------------------------
def _norm(path: str | os.PathLike) -> str:
    return os.path.normcase(os.path.abspath(os.fspath(path)))


def _is_function(code, name: str) -> bool:
    """True for real functions/methods/lambdas, excluding module and class bodies.

    Class bodies (e.g. dataclass definitions run at import time) fire PY_START
    too, but their code object lacks CO_OPTIMIZED; comprehension/genexpr code
    inside a function carries ``<locals>`` in its qualified name.
    """
    return bool(code.co_flags & 0x01) and not name.startswith("<") and "<locals>" not in name


def _during_import() -> bool:
    """True when the current call stack is inside a module import.

    The bottom frame is the worker's own ``<module>`` frame and is ignored;
    any other ``<module>`` frame (the module being imported) or an importlib
    frame means the call happens as an import side effect, not for the task.
    """
    frame = sys._getframe(1)
    frames = []
    while frame is not None:
        frames.append(frame)
        frame = frame.f_back
    for frame in frames[:-1]:
        code = frame.f_code
        if code.co_name == "<module>" or "importlib" in code.co_filename:
            return True
    return False


def _start_monitor(target_files: dict[str, str]):
    """Return (hits, import_hits, stop).

    ``hits`` maps module stem -> set of function qualnames entered while the
    task runs; ``import_hits`` maps the same for functions that only ran as a
    side effect of importing a module (e.g. default-budget dataclass
    ``__post_init__`` at module import time).
    """
    hits: dict[str, set[str]] = {}
    import_hits: dict[str, set[str]] = {}

    def record(code, module):
        name = getattr(code, "co_qualname", None) or code.co_name
        if not _is_function(code, name):
            return
        bucket = import_hits if _during_import() else hits
        bucket.setdefault(module, set()).add(name)

    if hasattr(sys, "monitoring"):
        mon = sys.monitoring
        tool = mon.COVERAGE_ID
        try:
            mon.use_tool_id(tool, "ws13-probe")
        except ValueError:
            tool = mon.PROFILER_ID
            mon.use_tool_id(tool, "ws13-probe")

        def on_start(code, offset):
            module = target_files.get(_norm(code.co_filename)) if code.co_filename else None
            if module is None:
                return mon.DISABLE
            record(code, module)
            return None

        mon.register_callback(tool, mon.events.PY_START, on_start)
        mon.set_events(tool, mon.events.PY_START)

        def stop():
            mon.set_events(tool, 0)
            mon.register_callback(tool, mon.events.PY_START, None)
            mon.free_tool_id(tool)

        return hits, import_hits, stop

    def profiler(frame, event, arg):  # pragma: no cover - Python < 3.12 fallback
        if event != "call":
            return
        code = frame.f_code
        module = target_files.get(_norm(code.co_filename))
        if module is not None:
            record(code, module)

    sys.setprofile(profiler)

    def stop_profile():  # pragma: no cover
        sys.setprofile(None)

    return hits, import_hits, stop_profile


def _loaded_module_files() -> set[str]:
    loaded = set()
    for module in list(sys.modules.values()):
        origin = getattr(module, "__file__", None)
        if origin:
            try:
                loaded.add(_norm(origin))
            except (OSError, ValueError):
                pass
    return loaded


def _snapshot():
    # Commit ids alone do not distinguish a developer's uncommitted fixes.
    digest = hashlib.sha256()
    for path in sorted([Path(__file__).resolve(), REPO/"tools/indirect_discovery_checks.py", AUDIT, *SCRIPTS.glob("*.py")]):
        digest.update(str(path.relative_to(REPO)).encode("utf8") + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def _optical_window_assertions(path, calls):
    """Independently read actual DrawingML paint, physical bounds and layer order."""
    from zipfile import ZipFile
    from lxml import etree as E
    if not ({"prepare_optical", "emit_optical"} <= set(calls.get("optical_layers", ()))
            and "register_optical_vessel" in calls.get("scene_optical", ())):
        raise ValueError("expected optical plan, emission and scene-adapter calls")
    with ZipFile(path) as z:
        if any(n.startswith(("ppt/media/", "ppt/embeddings/")) for n in z.namelist()):
            raise ValueError("optical output contains non-native media")
        root = E.fromstring(z.read("ppt/slides/slide1.xml"))
    ns = root.nsmap
    group, = root.findall("p:cSld/p:spTree/p:grpSp", ns)
    xf = group.find("p:grpSpPr/a:xfrm", ns)
    # This fixture has page-space child coordinates (no unverified group transform).
    if (xf.find("a:off", ns).attrib != xf.find("a:chOff", ns).attrib
            or xf.find("a:ext", ns).attrib != xf.find("a:chExt", ns).attrib):
        raise ValueError("unexpected group coordinate transform")
    shapes = group.findall("p:sp", ns)
    names = [sh.find("p:nvSpPr/p:cNvPr", ns).get("name") for sh in shapes]
    roles = ["rear_wall", "insert_behind_liquid_Rear", "liquid_bulk",
             "insert_interior_Probe", "liquid_front", "front_wall"]
    at = [names.index("Cell / " + name) for name in roles]
    if at != sorted(at) or len(names) != len(set(names)):
        raise ValueError("optical source roles have ambiguous identity or wrong front/back order")
    if not all(sh.find("p:spPr/a:custGeom/a:pathLst/a:path", ns) is not None for sh in shapes):
        raise ValueError("expected editable native path geometry")
    bulk = shapes[at[2]].find("p:spPr", ns)
    def pair(prop, tag, attrs):
        node = prop.find("a:xfrm/a:" + tag, ns)
        return tuple(int(node.get(k)) for k in attrs)
    bounds = pair(bulk, "off", ("x","y")) + pair(bulk, "ext", ("cx","cy"))
    # 144 - .625 * (144 - 16) = 64; translated by +46 gives page y=110.
    if bounds != tuple(v*10160 for v in (92,110,156,80)):
        raise ValueError("saved liquid position/height differs from the authored cavity and level")
    liquid_path, = bulk.findall("a:custGeom/a:pathLst/a:path", ns)
    w, h = int(liquid_path.get("w")), int(liquid_path.get("h"))
    if (w <= 0 or h <= 0 or [E.QName(cmd).localname for cmd in liquid_path] !=
            ["moveTo", "lnTo", "lnTo", "lnTo", "close"] or
            [(int(pt.get("x")), int(pt.get("y"))) for pt in liquid_path.findall("*/a:pt", ns)]
            != [(0, 0), (w, 0), (w, h), (0, h)]):
        raise ValueError("saved liquid path does not fill the declared rectangle")
    def stops(prop):
        return [(c.get("val"), int(c.find("a:alpha", ns).get("val")))
                for c in prop.findall("a:gradFill/a:gsLst/a:gs/a:srgbClr", ns)]
    liquid, glass = stops(bulk), stops(shapes[at[-1]].find("p:spPr", ns))
    if (not liquid or liquid[0] != ("2B768A",32000) or not glass or
            glass != [("9AD9E2", a) for a in (16000, 2800, 2400, 12000)]):
        raise ValueError("saved liquid or front-glass native gradient opacity differs")
    return {"native_paths": len(shapes), "ordered_roles": roles, "liquid_box_emu": list(bounds),
            "liquid_first_stop": list(liquid[0]), "front_glass_stops": [list(st) for st in glass]}


def _base_revision():
    try:
        base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, timeout=5,
                              capture_output=True, text=True, check=False)
        return base.stdout.strip() if base.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def _runtime_evidence(result, state, destination):
    """Distinguish a traced entry, a produced artifact and a tested feature."""
    if result["run_status"] != "succeeded" or result["node_errors"]:
        errors = " ".join([str(result.get("error") or ""), *result["node_errors"]]).lower()
        boundary = any(x in errors for x in ("requires desktop powerpoint", "require windows desktop powerpoint",
                                              "optional requirements-", "requires optional", "no module named"))
        return ("environment_blocked" if boundary else "failed"), "no", errors or result["run_status"]
    if not state:
        return "failed", "no", "missing unified-entry state"
    artifact = state.get("artifacts", {}).get("result_1", {})
    path = Path(artifact["path"]) if artifact.get("path") else None
    if destination is not None and (not path or not path.is_file() or path.stat().st_size == 0
            or not (path == destination or destination in path.parents)):
        return "missing_artifact", "no", "expected a nonempty new output at the requested destination"
    if not result["characteristic_executed"]:
        return "feature_not_reached", "no", "no characteristic module executed"
    cap_id = result["id"]
    if cap_id in ("C080","C108"):
        from indirect_discovery_checks import ROUTE, artifact as reopen, digest, validate
        checks=result["artifact_checks"]
        src=state["artifacts"]["source_1"]
        if (result["route"]!=ROUTE[cap_id] or checks["source_before"]!=src["sha256"] or
                checks["source_before"]!=digest(Path(src["path"])) or digest(path)!=artifact["sha256"] or
                artifact["metadata"]["host_started"] is not False):
            return "feature_assertion_failed","no","source/route/output binding or host boundary mismatch"
        if cap_id=="C080":checks["original_native"]=reopen(cap_id, Path(src["path"]))
        checks["native"]=reopen(cap_id,path)
        validate(cap_id,checks,result["entered_functions"])
        result["source_base_revision"]=_base_revision()
        if not result["source_base_revision"]:
            return "feature_assertion_failed","no","record this supplemental audit from an identifiable source checkout"
        result["module_sha256"]={m:digest(_module_file(m)) for m in result["implementation_modules"]}
        if cap_id=="C108":result["linked_module_sha256"]={"path_algorithms":digest(_module_file("path_algorithms"))}
        result["catalog_sha256"]=digest(SKILL/"assets"/("capabilities.json" if cap_id=="C080" else "techniques.json"))
        return "verified","yes",("cold scoped discovery and freshness-checked warm reuse; reopened five native fills and the protected O / 3"
                if cap_id=="C080" else "explicit technique CLI hit and category miss; separate unified execution entered the advertised function and emitted its 12-vertex taper")
    if cap_id == "C029":
        src = destination.parent / "optical-window.json"
        bound = artifact.get("metadata", {}).get("report", {}).get("authored_native_export", {})
        if (bound.get("input_sha256") != hashlib.sha256(src.read_bytes()).hexdigest() or
                bound.get("emitted_scene_types") != {"optical_vessel": 1} or
                artifact.get("sha256") != hashlib.sha256(path.read_bytes()).hexdigest()):
            return "feature_assertion_failed", "no", "source binding, typed emission or saved artifact digest mismatch"
        result["artifact_checks"] = dict(_optical_window_assertions(path, result["entered_functions"]),
                                         source_sha256=bound["input_sha256"])
        result["source_base_revision"] = _base_revision()
        result["optical_module_sha256"] = {
            module: hashlib.sha256(_module_file(module).read_bytes()).hexdigest() for module in PROBES[cap_id][1]
        }
        return "verified", "yes", "reopened native optical paths: source liquid level/opacity, transparent front glass and two electrode depth slots"
    if cap_id == "C129":
        from PIL import Image

        preview = destination / "deck-01" / "page-1.png"
        manifest = json.loads((preview.parent / "preview.json").read_text("utf8"))
        with Image.open(preview) as picture:
            picture.load()
            valid = picture.format == "PNG" and picture.width == 800 and picture.height > 0
        if (not valid or manifest.get("files", {}).get(preview.name) != hashlib.sha256(preview.read_bytes()).hexdigest()
                or not manifest.get("cache_key")):
            return "feature_assertion_failed", "no", "preview PNG size or cache record did not match"
        return "verified", "yes", "reopened 800 px page-1 PNG matches recorded cache key and digest"
    if cap_id == "C047":
        from pptx import Presentation

        receipt = json.loads(path.read_text("utf8"))
        accepted = destination / "accepted-1" / "baseline.pptx"
        if receipt.get("accepted_bundle") != "accepted-1" or not accepted.is_file():
            return "feature_assertion_failed", "no", "no accepted resolved baseline"
        shapes = {obj.name: obj for obj in Presentation(accepted).slides[0].shapes}
        if str(shapes["dot"].fill.fore_color.rgb) != "CC3344" or shapes["card"].left != 100*10160:
            return "feature_assertion_failed", "no", "accepted edit or independent object position changed"
        return "verified", "yes", "accepted explicit take-source result; reopened fill and protected card position matched"
    if cap_id in ("C064", "C065"):
        from edit_native import read_inventory

        calls = set(result["entered_functions"].get("mesh_visibility", []))
        required = {"prepare_opaque_scene", "emit_opaque_scene", "_visible_edges", "_segment_intervals"}
        records = [shape.get("metadata", {}) for slide in read_inventory(path)["slides"]
                   for shape in slide["shapes"]]
        visible = [r for r in records if r.get("role") == "visible_source_edge" and r.get("visible_intervals")]
        if not any(r.get("opaque_visibility_source") == ["Rear", 0, 1] and
                   r["visible_intervals"] == [[0., .375], [.625, 1.]] for r in visible):
            return "feature_assertion_failed", "no", "analytic occluder failed to hide the central quarter of rear edge"
        if not required <= calls or not visible or not any("silhouette" in r.get("categories", []) for r in visible):
            return "feature_assertion_failed", "no", "missing opaque visibility trace or native silhouette edges"
        return "verified", "yes", "reopened rear edge excludes analytic .375–.625 occluded interval; native outline edges carry silhouette categories"
    if cap_id == "C085":
        from pptx import Presentation

        shapes = {obj.name: obj._element for obj in Presentation(path).slides[0].shapes}
        for name, end in (("r80", 80000), ("r25", 25000), ("r50s", 25000)):
            grad = shapes[name].xpath("./p:spPr/a:gradFill")[0]
            rect = grad.xpath(".//a:fillToRect")[0]
            if ([int(rect.attrib[key]) for key in ("l","t","r","b")] != [40000,35000,60000,65000]
                    or [int(n.get("pos")) for n in grad.xpath("./a:gsLst/a:gs")] != [0,end]
                    or [n.get("val") for n in grad.xpath("./a:gsLst/a:gs/a:schemeClr")] != ["lt1","accent3"]):
                return "feature_assertion_failed", "no", "local radial focus, effective stop reach or theme colors differ"
        if int(shapes["linear"].xpath(".//a:gradFill/a:lin")[0].get("ang")) != 1800000:
            return "feature_assertion_failed", "no", "linear gradient angle changed"
        return "verified", "yes", "reopened native local radial centers, 0.8/0.25 reaches and uniform scale; linear 30° control"
    if cap_id == "C105":
        from pptx import Presentation

        colors = {shape.name: str(shape.fill.fore_color.rgb) for shape in Presentation(path).slides[0].shapes}
        expected = {f"O / {i}": ("8899AA" if i == 2 else "CC3344") for i in range(1, 25)}
        if colors != expected:
            return "feature_assertion_failed", "no", "reopened native fills do not match selected and protected atoms"
        return "verified", "yes", "23 native fills changed; the excluded O / 2 retained its original fill"
    return "executed_not_fully_asserted", "partial", "entry and characteristic module executed; no independent feature oracle"


def _accepted(result):
    return result.get("run_status") == "succeeded" and result.get("runtime_verdict") in {"verified", "executed_not_fully_asserted"}


def worker(cap_id: str, work: Path) -> int:
    work = work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    rows = {row["id"]: row for row in assigned_rows()}
    row = rows[cap_id]
    scenario, core = PROBES[cap_id]
    sys.path.insert(0, str(SCRIPTS))
    import scientific_ppt  # imported before monitoring: only calls made by the task count

    task = SCENARIOS[scenario](work)
    sources = [str(p) for p in task.get("sources", [])]
    destination = task.get("destination")
    target_files = {}
    for module in row["modules"]:
        path = _module_file(module)
        if path.is_file():
            target_files[_norm(path)] = module

    discovery=None
    if cap_id in ("C080","C108"):
        from indirect_discovery_checks import observe
        discovery=observe(cap_id,task,SCRIPTS,_start_monitor)
    if cap_id=="C108":
        target_files[_norm(_module_file("path_algorithms"))]="path_algorithms"
    hits, import_hits, stop = _start_monitor(target_files)
    started = time.perf_counter()
    state = None
    error = None
    try:
        state = scientific_ppt.run_request(
            task["request"], sources=sources,
            destination=str(destination) if destination is not None else None,
            operations=task.get("operations"), allow_host=bool(task.get("allow_host", False)),
            assemble=bool(task.get("assemble", False)),
        )
    except Exception as exc:  # noqa: BLE001 - recorded as evidence
        error = f"{type(exc).__name__}: {exc}"
    elapsed = round(time.perf_counter() - started, 3)
    stop()
    if cap_id=="C108":
        discovery["linked_execution"]={"path_algorithms":sorted(hits.pop("path_algorithms", ()))}
        import_hits.pop("path_algorithms", None)
        del target_files[_norm(_module_file("path_algorithms"))]
    loaded = _loaded_module_files()

    status = state["status"] if state else "exception"
    route = state["metadata"].get("route") if state else None
    node_errors = [n.get("error") for n in state["nodes"] if n.get("error")] if state else []
    missing = state.get("action_registry", {}).get("missing_parameters") if state else None

    entered = {module: sorted(names) for module, names in sorted(hits.items()) if names}
    import_time = {module: sorted(names) for module, names in sorted(import_hits.items()) if names}
    imported = [m for m in target_files.values() if _norm(_module_file(m)) in loaded]
    executed = sorted(entered)
    if executed:
        verdict = "executed"
    elif imported:
        verdict = "imported_only"
    else:
        verdict = "not_reached"
    core_executed = [m for m in core if m in entered]
    result = {
        "id": cap_id, "name": row["name"], "category": row["category"], "status": row["status"],
        "tier_at_audit": row["tier_at_audit"], "tier_now": row["tier_now"],
        "routes_now": row["routes_now"],
        "scenario": scenario,
        "task": {
            "request": task["request"],
            "sources": [Path(p).name for p in sources],
            "destination": Path(destination).name if destination is not None else None,
            "allow_host": bool(task.get("allow_host", False)),
            "assemble": bool(task.get("assemble", False)),
            "operations": bool(task.get("operations")),
        },
        "route": route,
        "run_status": status,
        "node_errors": node_errors,
        "missing_parameters": missing,
        "error": error,
        "seconds": elapsed,
        "implementation_modules": row["modules"],
        "characteristic_modules": core,
        "entered_functions": entered,
        "import_time_functions": import_time,
        "modules_executed": executed,
        "modules_imported_not_executed": sorted(m for m in imported if m not in entered),
        "modules_not_imported": sorted(m for m in row["modules"] if m not in imported),
        "verdict": verdict,
        "characteristic_executed": core_executed,
        "characteristic_missing": [m for m in core if m not in entered],
        **({"historical_feature_rating": FEATURES[cap_id][0], "historical_basis": FEATURES[cap_id][1]}
           if cap_id in FEATURES else {"tier_source_revision": SUPPLEMENTAL_AUDITS[cap_id]}),
        "snapshot": _snapshot(),
        **({"artifact_checks":discovery} if discovery is not None else {}),
    }
    try:
        verdict, level, basis = _runtime_evidence(result, state, destination)
    except Exception as exc:
        verdict, level, basis = "feature_assertion_failed", "no", f"{type(exc).__name__}: {exc}"
    artifact = ((state or {}).get("artifacts") or {}).get("result_1", {})
    actual = Path(artifact["path"]) if artifact.get("path") else None
    result["observed_artifact"] = ({"name": actual.name, "bytes": actual.stat().st_size,
                                    "sha256": artifact.get("sha256")} if actual and actual.is_file() else None)
    result.update(runtime_verdict=verdict, feature_evidence=level, feature_evidence_basis=basis)
    (work / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if _accepted(result) else 2


# --------------------------------------------------------------------------
# Parent: run workers, assemble reports
# --------------------------------------------------------------------------
def run_probes(work_root: Path, only: list[str] | None = None) -> list[dict]:
    rows = {row["id"]: row for row in assigned_rows()}
    ids = sorted(rows) if not only else sorted(only)
    results = []
    for cap_id in ids:
        work = (work_root / cap_id).resolve()
        if work.exists():
            raise FileExistsError(f"Refusing to reuse probe folder: {work}")
        work.mkdir(parents=True)
        command = [sys.executable, str(Path(__file__).resolve()), "--worker", cap_id, "--work", str(work)]
        started = time.perf_counter()
        # A worker can be interrupted by the environment's temp-dir guard
        # (intermittent, not a capability failure); retry once in a fresh
        # sibling directory before recording a worker error.
        for attempt in range(2):
            if attempt:
                work = (work_root / f"{cap_id}-retry{attempt}").resolve()
                if work.exists():
                    raise FileExistsError(work)
                work.mkdir(parents=True)
                command = [sys.executable, str(Path(__file__).resolve()), "--worker", cap_id, "--work", str(work)]
            try:
                done = subprocess.run(command, capture_output=True, text=True, timeout=WORKER_TIMEOUT,
                                      cwd=str(REPO))
                outcome = "ok" if done.returncode == 0 else "worker_error"
                detail = (done.stderr or done.stdout or "").strip()[-600:]
            except subprocess.TimeoutExpired:
                outcome, detail = "timeout", f"worker exceeded {WORKER_TIMEOUT} s"
            result_file = work / "result.json"
            if result_file.is_file():
                break
        if result_file.is_file():
            result = json.loads(result_file.read_text(encoding="utf-8"))
        else:
            result = {
                "id": cap_id, "name": rows[cap_id]["name"], "category": rows[cap_id]["category"],
                "status": rows[cap_id]["status"],
                "tier_at_audit": rows[cap_id]["tier_at_audit"], "tier_now": rows[cap_id]["tier_now"],
                "routes_now": rows[cap_id]["routes_now"],
                "scenario": PROBES[cap_id][0],
                "task": {"request": None, "sources": [], "destination": None,
                         "allow_host": False, "assemble": False, "operations": False},
                "route": None, "run_status": outcome, "node_errors": [], "missing_parameters": None,
                "error": detail, "seconds": round(time.perf_counter() - started, 3),
                "implementation_modules": rows[cap_id]["modules"],
                "characteristic_modules": PROBES[cap_id][1],
                "entered_functions": {}, "import_time_functions": {}, "modules_executed": [],
                "modules_imported_not_executed": [], "modules_not_imported": list(rows[cap_id]["modules"]),
                "verdict": "not_reached", "characteristic_executed": [],
                "characteristic_missing": list(PROBES[cap_id][1]),
                "snapshot": _snapshot(), "runtime_verdict": outcome,
                **({"historical_feature_rating": FEATURES[cap_id][0], "historical_basis": FEATURES[cap_id][1]}
                   if cap_id in FEATURES else {"tier_source_revision": SUPPLEMENTAL_AUDITS[cap_id]}),
                "feature_evidence": "no", "feature_evidence_basis": detail or outcome,
            }
        result["note"] = result["feature_evidence_basis"]
        results.append(result)
        extra = f" error={str(result.get('error'))[:240]}" if result["run_status"] in {"worker_error", "timeout"} else ""
        print(f"{cap_id} {result['verdict']:<13} {result['run_status']:<10} "
              f"route={result['route']} executed={result['modules_executed']}{extra}", flush=True)
    return results


def _counts(entries: list[dict]) -> dict:
    counts = {v: sum(1 for e in entries if e["verdict"] == v) for v in VERDICTS}
    counts["total"] = len(entries)
    counts["characteristic_executed"] = sum(1 for e in entries if e["characteristic_executed"])
    counts["characteristic_missing"] = sum(1 for e in entries if not e["characteristic_executed"])
    counts["executed_characteristic_missing"] = sum(
        1 for e in entries if e["verdict"] == "executed" and not e["characteristic_executed"])
    for level in FEATURE_LEVELS:
        counts["feature_" + level] = sum(1 for e in entries if e.get("feature_evidence") == level)
    return counts


def _with_notes(entries: list[dict]) -> list[dict]:
    for entry in entries:
        if not entry.get("note"):
            entry["note"] = NOTES.get(entry["id"], "")
    return entries


def runtime_summary(entries):
    """Do not conflate entered functions, successful jobs and verified features."""
    counts = {}
    for name in ("run_status", "runtime_verdict"):
        values = [e.get(name) for e in entries]
        counts[name] = {v: values.count(v) for v in sorted({v for v in values if v})}
    return counts


def build_report(entries: list[dict]) -> dict:
    _with_notes(entries)
    counts = _counts(entries)
    live_caps = _audit_capabilities()
    tier_now_counts: dict[str, int] = {}
    for cap in live_caps.values():
        tier_now_counts[cap["tier"]] = tier_now_counts.get(cap["tier"], 0) + 1
    live_routes = json.loads(AUDIT.read_text(encoding="utf-8")).get("summary", {})
    report = {
        "schema": SCHEMA,
        "source_audit": "docs/entry-coverage.json",
        "audit_snapshot": AUDIT_SNAPSHOT,
        "tier": "B_indirect",
        "tier_now_counts": tier_now_counts,
        "routes_now_counts": {
            "declared": live_routes.get("routes_declared"),
            "executable": live_routes.get("routes_executable"),
            "run_request": live_routes.get("routes_run_request"),
        },
        "method": {
            "runner": "tools/indirect_capability_probe.py",
            "execution": "fresh subprocess per capability; scientific_ppt.run_request(request, sources, destination, operations, allow_host, assemble)",
            "instrumentation": "sys.monitoring PY_START on the capability's own implementation scripts (scripts/*.py from docs/entry-coverage.json); sys.setprofile fallback (<3.12); class bodies and import-time calls are excluded",
            "verdicts": {
                "executed": ">=1 function defined in an implementation module of the capability entered while the task ran",
                "imported_only": "no such function entered, but >=1 implementation module was imported",
                "not_reached": "no function entered and no implementation module imported",
            },
            "feature_evidence": {
                "yes": "runtime and artifact checks passed, including an explicit feature-specific output assertion",
                "partial": "task produced its result and exercised a characteristic module; full feature not independently asserted",
                "no": "failed, blocked, absent artifact, failed feature assertion, or missing characteristic trace; inspect runtime_verdict",
            },
            "characteristic_modules": "curated subset of implementation scripts that carries the capability's headline feature; shared helper modules owned by other capabilities are excluded",
        },
        "summary": counts,
        "observed_runtime": runtime_summary(entries),
        "capabilities": entries,
    }
    return report


def _cell(text) -> str:
    return "—" if text in (None, "") else str(text).replace("|", "\\|").replace("\n", " ")


def _task_label(entry: dict) -> str:
    task = entry["task"]
    parts = [f"「{task['request']}」"] if task.get("request") else ["—"]
    if task.get("sources"):
        parts.append("源：" + "、".join(task["sources"]))
    if task.get("allow_host"):
        parts.append("allow_host")
    if task.get("assemble"):
        parts.append("assemble")
    if task.get("operations"):
        parts.append("operations")
    return " ".join(parts)


def _functions_label(entry: dict) -> str:
    if not entry["entered_functions"]:
        return "—"
    pieces = []
    for module, names in entry["entered_functions"].items():
        shown = names[:4]
        more = len(names) - len(shown)
        pieces.append(f"{module}: " + ", ".join(f"`{n}`" for n in shown)
                      + (f" 等 {len(names)} 个" if more > 0 else ""))
    return "；".join(pieces)


def _import_time_label(entry: dict) -> str:
    extra = entry.get("import_time_functions") or {}
    if not extra:
        return ""
    return " 导入期仅构造默认值：" + "、".join(f"{m}({len(v)})" for m, v in extra.items()) + "。"


LEVEL_LABELS = {"yes": "yes（功能已执行）", "partial": "partial（部分执行）", "no": "no（未执行到功能）"}


def render_markdown(report: dict) -> str:
    entries = report["capabilities"]
    s = report["summary"]
    lines = []
    add = lines.append
    add("# 统一入口间接导入能力逐项验证（WS13 / review P0）")
    add("")
    add(
        "**结论**：`docs/entry-coverage.json` 把快照中的能力归为 B 档（`B_indirect`），依据只是它们的实现脚本落在某条路由执行链的"
        f"**导入闭包**里。本报告为这 {s['total']} 条能力各构造一个真实统一入口任务（`scientific_ppt.run_request`），在干净子进程里用 "
        "`sys.monitoring` 记录能力实现模块中被真正进入的函数，逐条给出判定："
        f"**executed {s['executed']} 条 / imported_only {s['imported_only']} 条 / not_reached {s['not_reached']} 条**（合计 {s['total']}）。"
        "按「该能力标题功能是否真的跑了」的功能证据口径："
        f"**yes {s['feature_yes']} 条 / partial {s['feature_partial']} 条 / no {s['feature_no']} 条**——"
        f"其中 {s['feature_yes']} 条通过本轮专门功能产物断言，"
        f"{s['feature_partial'] + s['feature_no']} 条尚无完整的本轮功能断言。"
    )
    add("")
    context = report.get("run_context") or {}
    if context.get("source_revision"):
        add(f"**本轮范围**：源码 `{context['source_revision'][:12]}`；{context['platform']}，Python {context['python']}。"
            f"另行比对 {context['independent_file_size_and_sha256_matches']} 个实际产物的字节数和 SHA-256。"
            "此计数不是图稿视觉质量或宿主渲染的鉴定。")
        add("")
    add("**后续新增 B 档（不并入以上旧快照计数）**：[C029 光学窗实跑记录](indirect-capability-C029.json)。[C080 冷、热发现与定向编辑](indirect-capability-C080.json)；[C108 显式技法检索与另行统一执行](indirect-capability-C108.json)。"
        "单项补测单列；不要将它的运行日期或验收结果套用到旧批次的 64 项。")
    add("")
    actual = runtime_summary(entries)
    add("**实跑结果**：" + "，".join(f"{k} {v}" for k, v in actual["run_status"].items()) + "。")
    rules = {"verified": "功能产物断言通过", "executed_not_fully_asserted": "产物已生成、未充分断言功能",
             "environment_blocked": "环境阻塞", "failed": "运行失败", "missing_artifact": "缺所需产物",
             "feature_not_reached": "未触发所需算法", "feature_assertion_failed": "功能产物断言失败"}
    add("**证据分级**：" + "，".join(f"{rules.get(k, k)} {v}" for k, v in actual["runtime_verdict"].items()) + "。")
    add("partial 不是功能失效，也不是已全面验收；历史人工标签只作对照。")
    add("")
    promoted = [e for e in entries if e.get("tier_now") not in (None, "B_indirect")]
    if promoted:
        detail = "、".join(
            f"`{e['id']}`（{e.get('tier_now')}，路由 " + "/".join(f"`{r}`" for r in (e.get("routes_now") or [])) + "）"
            for e in promoted)
        add(
            f"**审计快照与并发变化**：本报告覆盖审计快照 `{report.get('audit_snapshot', AUDIT_SNAPSHOT)}` 的 B 档能力（含后续进入闭包的 C053）。"
            f"探针运行时工作区 `docs/entry-coverage.json` 已被并发接线更新（声明路由 {report.get('routes_now_counts', {}).get('declared', '—')} 条、可执行 {report.get('routes_now_counts', {}).get('executable', '—')} 条、"
            f"tier B {report.get('tier_now_counts', {}).get('B_indirect', '—')} 条）：{detail} 已升为 A 档，其余 {s['total'] - len(promoted)} 条仍为 B 档。"
            "第 3 节「当前档位」列是探针运行时读取的 `tier_now`；C102、C130 的任务已改用新路由 `template_style`、`figure_contract`，"
            "C129 的 `iteration_preview` 路由需要 Windows PowerPoint，是否实际渲染见本轮该行记录，C120 走既有 `research_talk` 路由。"
        )
        add("")
    add("## 1. 方法")
    add("")
    add("- 能力清单：审计快照（`git 4934008:docs/entry-coverage.json`）中 `tier == \"B_indirect\"` 的集合再加上工作区新进入闭包的 `C053`（写入探针常量 `ASSIGNED_TIER_B`，共 %d 条）；实现模块取工作区 `docs/entry-coverage.json` 同一条目的 `implementation_scripts`（`scripts/*.py`）。" % len(ASSIGNED_TIER_B))
    add("- 探针：`tools/indirect_capability_probe.py`。每条能力在**独立子进程**里先 `import scientific_ppt`（不计入执行），再生成输入、启动 `sys.monitoring` 的 `PY_START` 事件（只回调该能力实现脚本的代码对象，其余代码返回 `DISABLE` 零开销跳过），调用一次 `run_request`，记录任务期间被进入的函数（`模块: 函数限定名`）与运行结束时已导入的实现模块。Python < 3.12 回退到 `sys.setprofile`。")
    add("- 只统计真正的函数/方法/lambda：类体（dataclass 定义等）与导入期副作用（例如模块导入时构造默认预算触发的 `Budget.__post_init__`）不计入 `entered_functions`，单独记录在 JSON 的 `import_time_functions`。")
    add("- 判定口径（字面）：`executed` = ≥1 个实现模块中的函数在任务期间被进入；`imported_only` = 无函数进入但 ≥1 个实现模块已导入；`not_reached` = 既无函数进入也未导入任何实现模块。`run_request` 的 `succeeded` / `needs_input` / `failed` 记录在 `run_status`。")
    add("- **本轮功能证据**：`yes` = 独立产物断言通过；`partial` = 运行及产物正常但没有充分功能断言；`no` = 失败、环境阻塞、缺产物、缺特征调用或断言不通过。旧人工评级单列，不自动沿用。")
    add("- **特征模块**：按 `assets/capabilities.json` 的标题/描述圈定的实现脚本子集（写入探针 `PROBES` 表），用于在模块层面区分「该能力自己的模块跑了」与「只是共用底座（如 `pptx_primitives`、`font_metrics`、`edit_native` 的基础编辑、`drawingml.finite_numbers`）被调用」。")
    add("- 除 C129 外不启动 Origin / PowerPoint / VESTA：其余任务走纯 Python/OOXML 路径（`research_talk` 需要 `allow_host=True` 参数，但其 `build` 是纯 python-pptx，不启动 Office 进程）。C129 需通过 PowerPoint 渲染 `page-1.png` 并读回尺寸及缓存哈希，无此宿主则计为环境阻塞而非通过。")
    add("- 输入全部在临时目录运行时生成（python-pptx / python-docx / Pillow / pymupdf / numpy / PyVista 离屏），不提交二进制样本。")
    add("")
    add("## 2. 汇总")
    add("")
    add("| 判定 | 数量 |")
    add("| --- | --- |")
    for verdict in VERDICTS:
        add(f"| {verdict} | {s[verdict]} |")
    add(f"| 合计 | {s['total']} |")
    add("")
    add("| 本轮功能证据 | 数量 |")
    add("| --- | --- |")
    add(f"| yes（功能已执行） | {s['feature_yes']} |")
    add(f"| partial（部分执行） | {s['feature_partial']} |")
    add(f"| no（未执行到功能） | {s['feature_no']} |")
    add("")
    add("| 特征模块（capabilities.json 标题功能所在模块） | 数量 |")
    add("| --- | --- |")
    add(f"| 特征模块已执行 | {s['characteristic_executed']} |")
    add(f"| 特征模块未执行 | {s['characteristic_missing']} |")
    add(f"| 其中：字面 executed 但仅共用/辅助模块执行 | {s['executed_characteristic_missing']} |")
    add("")
    peripheral = [e["id"] for e in entries if e["verdict"] == "executed" and not e["characteristic_executed"]]
    if peripheral:
        add("字面 `executed` 但**特征模块一个都没执行**（只调到共用底座或辅助函数，不能据此认为能力功能可用）：" + "、".join(peripheral) + "。")
        add("")
    executed_but_no = [e["id"] for e in entries if e["verdict"] == "executed" and e.get("feature_evidence") == "no"]
    if executed_but_no:
        add("进入过实现函数但本轮未通过功能验收（详见该行运行状态与原因）：" + "、".join(executed_but_no) + "。")
        add("")

    add("## 3. 逐项验证（%d 条，按能力 id 排序）" % len(ASSIGNED_TIER_B))
    add("")
    add("| 能力 | 名称 | 类别 / 状态 | 当前档位 | 判定 | 功能证据 | 特征模块 | 执行到的实现函数（模块: 函数） | 统一入口任务 | 路由 | run_request 状态 | 备注 |")
    add("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for e in entries:
        char = "是" if e["characteristic_executed"] else "否"
        if e["characteristic_executed"] and e["characteristic_missing"]:
            char = "部分（" + "、".join(e["characteristic_executed"]) + "）"
        note = (e.get("note") or "") + _import_time_label(e)
        if e.get("node_errors"):
            note += " 节点错误：" + "；".join(str(x) for x in e["node_errors"])[:200]
        tier_now = e.get("tier_now") or "—"
        if tier_now != "B_indirect" and e.get("routes_now"):
            tier_now = f"{tier_now}（{'、'.join(e['routes_now'])}）"
        lines.append("| " + " | ".join([
            f"`{e['id']}`", _cell(e["name"]), f"{e['category']} / {e['status']}", _cell(tier_now),
            e["verdict"], e.get("feature_evidence", "—"), char,
            _functions_label(e), _cell(_task_label(e)), _cell(e["route"] or "—"),
            _cell(e["run_status"]), _cell(note),
        ]) + " |")
    add("")

    for verdict, title in (("imported_only", "imported_only（实现模块被导入，但任务期间没有任何函数执行）"),
                           ("not_reached", "not_reached（任务既未执行也未导入该能力的任何实现模块）")):
        subset = [e for e in entries if e["verdict"] == verdict]
        number = 4 if verdict == "imported_only" else 5
        add(f"## {number}. {title}：{len(subset)} 条")
        add("")
        if not subset:
            add("（无）")
            add("")
            continue
        add("| 能力 | 名称 | 任务 / 路由 / 状态 | 已导入但未执行的模块 | 未导入的模块 | 原因与建议 |")
        add("| --- | --- | --- | --- | --- | --- |")
        for e in subset:
            lines.append("| " + " | ".join([
                f"`{e['id']}`", _cell(e["name"]),
                _cell(f"{_task_label(e)} → {e['route'] or '—'} / {e['run_status']}"),
                _cell("、".join(e["modules_imported_not_executed"]) or "—"),
                _cell("、".join(e["modules_not_imported"]) or "—"),
                _cell(e.get("note") or ""),
            ]) + " |")
        add("")

    add("## 6. 对 P1 路由工作的输入")
    add("")
    gaps = sorted([e for e in entries if e.get("feature_evidence") in ("partial", "no")],
                  key=lambda e: e["id"])
    add(f"功能证据为 partial / no 的 {len(gaps)} 条（按能力 id）：")
    add("")
    add("| 能力 | 名称 | 当前档位 | 判定 | 功能证据 | 未执行的特征模块 | 建议 |")
    add("| --- | --- | --- | --- | --- | --- | --- |")
    for e in gaps:
        add("| " + " | ".join([
            f"`{e['id']}`", _cell(e["name"]), _cell(e.get("tier_now") or "—"), e["verdict"],
            e.get("feature_evidence", "—"),
            _cell("、".join(e["characteristic_missing"]) or "—"), _cell(e.get("note") or ""),
        ]) + " |")
    add("")
    add("`docs/indirect-capability-verification.json` 的 `capabilities[]` 给出每条的 `entered_functions`、`import_time_functions`、`modules_executed`、`modules_imported_not_executed`、`modules_not_imported`、`characteristic_missing`、`feature_evidence` 与 `note`。")
    add("")
    add("## 7. 复现")
    add("")
    add("```sh")
    add("python tools/indirect_capability_probe.py            # 重跑全部并重写两份报告")
    add("python tools/indirect_capability_probe.py --only C001,C004")
    add("python tools/indirect_capability_probe.py --record-supplement C029  # 单独重跑这项后续新增能力")
    add("python tools/indirect_capability_probe.py --check    # 只校验已提交报告")
    add("python -m pytest scientific-ppt-illustration/tests/test_indirect_capability_report.py -q")
    add("```")
    add("")
    return "\n".join(lines)


def write_reports(report: dict) -> None:
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_markdown(report), encoding="utf-8")


def _save_run(entries):
    """No averaging of historical counts with a later independently run capability."""
    main_rows = [e for e in entries if e["id"] in ASSIGNED_TIER_B]
    if main_rows:
        if sorted(e["id"] for e in main_rows) != sorted(ASSIGNED_TIER_B):
            raise ValueError("refusing to overwrite the main report with an incomplete batch")
        write_reports(build_report(main_rows))
    for row in entries:
        if row["id"] in SUPPLEMENTAL_AUDITS and row.get("runtime_verdict") == "verified":
            _write_json(_supplement_path(row["id"]), row)


def _supplement_ids(problems):
    """Count a supplemental row only if its own dated run has verifiable fields."""
    valid = set()
    for cap_id, tier_rev in SUPPLEMENTAL_AUDITS.items():
        try:
            r = json.loads(_supplement_path(cap_id).read_text(encoding="utf8"))
            art, checks = r["observed_artifact"], r["artifact_checks"]
            if cap_id in ("C080","C108"):
                from indirect_discovery_checks import FILENAMES, REQUEST, ROUTE, validate
                source,output=FILENAMES[cap_id]
                task=r["task"];modules=r["implementation_modules"];core=PROBES[cap_id][1]
                if (r["id"]!=cap_id or r["scenario"]!=PROBES[cap_id][0] or r["tier_source_revision"]!=tier_rev or
                        r["tier_at_audit"]!="B_indirect" or r["tier_now"]!="B_indirect" or r["verdict"]!="executed" or
                        r["runtime_verdict"]!="verified" or r["run_status"]!="succeeded" or r["feature_evidence"]!="yes" or
                        r["node_errors"] or r["route"]!=ROUTE[cap_id] or r["characteristic_modules"]!=core or
                        not set(core)<=set(r["characteristic_executed"]) or not set(core)<=set(r["entered_functions"]) or
                        "historical_feature_rating" in r or set(r["module_sha256"])!=set(modules) or
                        not re.fullmatch("[0-9a-f]{40}", r["source_base_revision"]) or
                        not all(re.fullmatch("[0-9a-f]{64}",x) for x in [r["snapshot"],r["catalog_sha256"],art["sha256"],*r["module_sha256"].values()]) or
                        task!={"request":REQUEST[cap_id],"sources":[source],"destination":output,"allow_host":False,"assemble":False,"operations":False} or
                        art["name"]!=output or art["bytes"]<=0):
                    raise ValueError("missing task, trace, tier or native-output evidence")
                if cap_id=="C108" and not re.fullmatch("[0-9a-f]{64}",r["linked_module_sha256"]["path_algorithms"]):
                    raise ValueError("missing linked implementation provenance")
                validate(cap_id,checks,r["entered_functions"])
                valid.add(cap_id)
                continue
            if (r["id"] != cap_id or r["tier_source_revision"] != tier_rev or
                    not re.fullmatch("[0-9a-f]{64}", checks["source_sha256"]) or
                    not all(re.fullmatch("[0-9a-f]{64}", r["optical_module_sha256"][m]) for m in PROBES[cap_id][1]) or
                    checks["front_glass_stops"] != [["9AD9E2", a] for a in (16000, 2800, 2400, 12000)] or
                    checks["ordered_roles"] != ["rear_wall", "insert_behind_liquid_Rear", "liquid_bulk",
                                                "insert_interior_Probe", "liquid_front", "front_wall"] or
                    r["route"] != "scene_compile" or r["scenario"] != PROBES[cap_id][0] or
                    r["tier_at_audit"] != "B_indirect" or
                    r["tier_now"] not in {"A_route", "B_indirect", "C_script_only", "D_planned_or_no_script"} or
                    r["run_status"] != "succeeded" or
                    r["runtime_verdict"] != "verified" or r["feature_evidence"] != "yes" or
                    not re.fullmatch("[0-9a-f]{64}", r["snapshot"]) or art["bytes"] <= 0 or
                    not re.fullmatch("[0-9a-f]{64}", art["sha256"]) or
                    not set(PROBES[cap_id][1]) <= set(r["characteristic_executed"]) or
                    not {"prepare_optical", "emit_optical"} <= set(r["entered_functions"]["optical_layers"]) or
                    checks["liquid_first_stop"] != ["2B768A", 32000] or
                    checks["liquid_box_emu"] != [934720, 1117600, 1584960, 812800]):
                raise ValueError("missing source, call or saved-artifact proof")
            valid.add(cap_id)
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            problems.append(f"{cap_id}: invalid supplemental evidence: {exc}")
    return valid


def check_reports() -> int:
    """Lightweight consistency check used by tests and --check."""
    report = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    entries = report["capabilities"]
    problems = []
    report_ids = [e["id"] for e in entries]
    if report_ids != sorted(ASSIGNED_TIER_B):
        problems.append("report ids differ from the assigned tier-B ids (audit snapshot %s)" % AUDIT_SNAPSHOT)
    live_b = live_tier_b_ids()
    missing_live = sorted(set(live_b) - set(report_ids) - _supplement_ids(problems))
    if missing_live:
        problems.append("live tier-B capabilities not covered by the report: " + ", ".join(missing_live))
    for e in entries:
        if e.get("tier_at_audit") != "B_indirect":
            problems.append(f"{e['id']}: tier_at_audit must be B_indirect")
        if e.get("tier_now") not in ("B_indirect", "A_route", "C_script_only", "D_planned_or_no_script"):
            problems.append(f"{e['id']}: bad tier_now {e.get('tier_now')!r}")
        if e["verdict"] not in VERDICTS:
            problems.append(f"{e['id']}: bad verdict {e['verdict']}")
        if e["verdict"] == "executed" and (not e["modules_executed"] or not e["entered_functions"]):
            problems.append(f"{e['id']}: executed without evidence")
        if e["verdict"] == "imported_only" and (e["modules_executed"] or not e["modules_imported_not_executed"]):
            problems.append(f"{e['id']}: imported_only inconsistent")
        if e["verdict"] == "not_reached" and (e["modules_executed"] or e["modules_imported_not_executed"]):
            problems.append(f"{e['id']}: not_reached inconsistent")
        if "runtime_verdict" in e:
            expected = {"verified": "yes", "executed_not_fully_asserted": "partial"}.get(e["runtime_verdict"], "no")
            if expected != e.get("feature_evidence") or (expected != "no" and e["run_status"] != "succeeded"):
                problems.append(f"{e['id']}: runtime result contradicts feature evidence")
        if e.get("feature_evidence") not in FEATURE_LEVELS:
            problems.append(f"{e['id']}: bad feature_evidence")
    counts = _counts(entries)
    if any("runtime_verdict" in e for e in entries) and report.get("observed_runtime") != runtime_summary(entries):
        problems.append("observed runtime counts differ from the per-capability rows")
    if counts != report["summary"]:
        problems.append("summary counts do not match rows")
    md = OUT_MD.read_text(encoding="utf-8")
    for verdict in VERDICTS:
        if f"| {verdict} | {counts[verdict]} |" not in md:
            problems.append(f"markdown summary count missing for {verdict}")
    for level in FEATURE_LEVELS:
        label = LEVEL_LABELS[level]
        if f"| {label} | {counts['feature_' + level]} |" not in md:
            problems.append(f"markdown feature count missing for {level}")
    for cap_id in report_ids:
        if f"| `{cap_id}` |" not in md:
            problems.append(f"markdown row missing for {cap_id}")
    if problems:
        print("\n".join(problems))
        return 1
    print("Stored historical batch (not a live acceptance run):", counts)
    print("Separately recorded later tier-B receipts:", ", ".join(sorted(SUPPLEMENTAL_AUDITS)))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--worker", help=argparse.SUPPRESS)
    parser.add_argument("--work", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--only", help="comma separated capability ids (debug subset; does not write reports)")
    parser.add_argument("--workroot", type=Path, help="directory for worker temp dirs")
    parser.add_argument("--record-supplement", choices=sorted(SUPPLEMENTAL_AUDITS),
                        help="run and store only this later tier-B receipt, without relabelling the old batch")
    parser.add_argument("--check", action="store_true", help="check the committed reports without running probes")
    parser.add_argument("--assemble-from", help="comma separated workroot dirs: rebuild reports from the "
                                                "existing per-capability result.json files (no probes run)")
    args = parser.parse_args(argv)

    if args.worker:
        return worker(args.worker, args.work)
    if args.check:
        return check_reports()

    only = [item.strip() for item in args.only.split(",") if item.strip()] if args.only else None
    if only:
        unknown = sorted(set(only) - set(PROBES))
        if unknown:
            parser.error("unknown capability ids: " + ", ".join(unknown))
    if args.record_supplement:
        if only or args.assemble_from:
            parser.error("--record-supplement requires one fresh run")
        only = [args.record_supplement]
    rows = set(ASSIGNED_TIER_B) | SUPPLEMENTAL_AUDITS.keys()
    if set(PROBES) != rows:
        parser.error("PROBES table does not match the assigned tier-B ids: missing=%s extra=%s"
                     % (sorted(rows - set(PROBES)), sorted(set(PROBES) - rows)))
    if set(FEATURES) != set(ASSIGNED_TIER_B) or set(NOTES) != set(ASSIGNED_TIER_B):
        parser.error("FEATURES/NOTES tables must cover exactly the assigned tier-B ids")
    if not set(live_tier_b_ids()) <= rows:
        parser.error("live tier-B capabilities outside the measured cohorts: %s"
                     % sorted(set(live_tier_b_ids()) - rows))
    for cap_id in ASSIGNED_TIER_B:
        if FEATURES[cap_id][0] not in FEATURE_LEVELS:
            parser.error(f"{cap_id}: bad FEATURES level {FEATURES[cap_id][0]!r}")
    if args.assemble_from:
        # Rebuild reports from already-computed worker results (a worker that
        # was interrupted by the environment guard can be re-run with --only
        # into another workroot; this assembles the union without re-running).
        roots = [Path(item.strip()) for item in args.assemble_from.split(",") if item.strip()]
        entries = []
        missing = []
        for cap_id in sorted(rows):
            for root in roots:
                candidate = root / cap_id / "result.json"
                if candidate.is_file():
                    entries.append(json.loads(candidate.read_text(encoding="utf-8")))
                    break
            else:
                missing.append(cap_id)
        if missing:
            parser.error("missing result.json for: " + ", ".join(missing))
        current_rows = {row["id"]: row for row in assigned_rows()}
        for entry in entries:
            entry["note"] = entry.get("feature_evidence_basis", "")
            if not entry.get("runtime_verdict") or entry.get("snapshot") != _snapshot():
                parser.error("Cannot assemble stale or legacy evidence; rerun the selected probes")
            # the capability's implementation list may have grown since the
            # worker ran (e.g. a new adapter was registered); reconcile the
            # module sets with the current audit so evidence stays consistent.
            row = current_rows[entry["id"]]
            modules = list(row["modules"])
            entered = set(entry.get("entered_functions") or {})
            executed = sorted(m for m in entered if m in modules)
            imported_not_executed = sorted(m for m in entry.get("modules_imported_not_executed", []) if m in modules)
            entry["implementation_modules"] = modules
            entry["modules_executed"] = executed
            entry["modules_imported_not_executed"] = imported_not_executed
            entry["modules_not_imported"] = sorted(m for m in modules
                                                   if m not in executed and m not in imported_not_executed)
            entry["characteristic_modules"] = list(PROBES[entry["id"]][1])
            entry["characteristic_executed"] = [m for m in PROBES[entry["id"]][1] if m in executed]
            entry["characteristic_missing"] = [m for m in PROBES[entry["id"]][1] if m not in executed]
        _save_run(entries)
        print(json.dumps(_counts(entries), ensure_ascii=False))
        return 0 if all(_accepted(row) for row in entries) else 2
    own_root = args.workroot is None
    workroot = args.workroot or Path(tempfile.mkdtemp(prefix="ws13-probe-"))
    workroot.mkdir(parents=True, exist_ok=True)
    try:
        entries = run_probes(workroot, only)
    finally:
        if own_root:
            shutil.rmtree(workroot, ignore_errors=True)
    exit_code = 0 if all(_accepted(row) for row in entries) else 2
    if not only or args.record_supplement:
        _save_run(entries)
        if args.record_supplement and entries[0].get("runtime_verdict") != "verified":
            return 2
    if not only:
        print(json.dumps(_counts(entries), ensure_ascii=False))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
