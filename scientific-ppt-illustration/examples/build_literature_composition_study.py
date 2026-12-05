# SPDX-License-Identifier: MIT
"""Original, repeatable same-source surface/parameter-chart composition study.

Run from any directory with the geometry environment:
    python -B build_literature_composition_study.py --out-dir /new/private/output

This is an authored learning exercise, not a paper reconstruction or held-out
test. The rectangular (u,v) chart is a separate parameter-domain view: neither
a physical unrolling nor an isometric camera magnification. Its pigment hole
does not perforate the opaque solid. No chemistry, pores or data are inferred.
Only existing runtime APIs are composed here; no default registry is changed.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
from hashlib import sha256
import importlib.metadata
import json
from math import hypot
from pathlib import Path
import platform
import sys
from time import perf_counter
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "examples"))

from lxml import etree
from pptx import Presentation
from shapely.geometry import LineString, MultiPoint, Point, Polygon, box
from shapely.ops import unary_union

from audit_pptx import audit
from edit_native import _identity, _metadata, set_semantic_metadata
from font_metrics import resolve_font
from oblique_tube_surface import ObliqueTube
from path_regions import fill_path, prepare_native
from planar_geometry import PolygonRegion
from pptx_primitives import Canvas
from scene_compiler import PreparedGeometry, SceneCompiler, default_registry
from scene_curve_arrows import external_curve_geometry, register_curve_arrow_scene
from spatial_geometry import Camera
from surface_coordinates import SurfaceMap
from surface_shading import SurfaceStyle
from surface_texture import UVMark, emit_surface_texture, prepare_surface_texture
from surface_texture_cases import NS, analytic, decode_path, inspect_mapping

PAGE = (1200, 800)
SOURCE_ID = "concept:patch-P"
MARK_ID = "patch-P"
SITE_UV = (.35, .18)
CHART = {"view_kind": "parameter-domain view", "x": 820., "y": 300.,
         "width": 310., "height": 205., "u_bounds": (.24, .74), "v_bounds": (.05, .30),
         "mapping": "x=x0+w*(u-u0)/(u1-u0); y=y0+h*(v1-v)/(v1-v0)",
         "length_preserving": False, "area_preserving": False,
         "camera_magnification": False, "physical_unrolling": False}
LIMITS = {"recursive_shapes": 160, "path_commands": 2500, "gradient_stops": 700}
LEARNING = ["DOI 10.1038/s41565-025-01866-8 Fig.2a/4a",
            "DOI 10.1007/s11426-024-2039-0 Fig.1a"]
CHANGE = {"kind": "declared UV source edit", "field": "patch-P hole u interval",
          "A": (.46, .54), "B": (.42, .58),
          "expected": "Both saved views show the wider pigment opening and reduced pigment area; source IDs, exterior ring, camera and chart mapping stay fixed."}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return sha256(canonical(value).encode()).hexdigest()


def write(path, value):
    with Path(path).open("x", encoding="utf-8") as handle:
        json.dump(value, handle, indent=2, ensure_ascii=False, allow_nan=False)
        handle.write("\n")


def cases():
    """Only the declared hole edit/background vary; all geometry is authored."""
    for name, interval, background in (("A", CHANGE["A"], "FFFFFF"),
                                        ("B", CHANGE["B"], "EDF3F6")):
        left, right = interval
        yield {"name": name, "background": background,
               "tube": ObliqueTube(7.8, .72, 1.0),
               "camera": Camera(azimuth=34, elevation=24, origin=(355, 390), scale=60),
               "mark": UVMark(MARK_ID, SOURCE_ID,
                   ((.30, .09), (.68, .09), (.68, .26), (.30, .26)),
                   holes=(((left, .15), (left, .20), (right, .20), (right, .15)),),
                   color="285868", opacity=32),
               "style": SurfaceStyle(base="93B8BE", light=(-.3, .65, 1), specular=.18, shininess=24)}


def chart_point(uv):
    u, v = uv; u0, u1 = CHART["u_bounds"]; v0, v1 = CHART["v_bounds"]
    return (CHART["x"] + CHART["width"]*(u-u0)/(u1-u0),
            CHART["y"] + CHART["height"]*(v1-v)/(v1-v0))


def binding(mark, plan):
    return {"mark_id": mark.mark_id, "source_id": mark.source_id,
            "study_mark_sha256": digest(asdict(mark)), "source_digest": plan.source_digest}


def text_rows(case):
    values = [
        ("title", "One surface source, two explicit views", (44, 24), 24),
        ("subtitle", "Original composition study | authored pigment geometry, no measured microstructure", (44, 76), 13),
        ("variant", f"Variant {case['name']} | hole u = {case['mark'].holes[0][0][0]:.2f} to {case['mark'].holes[0][2][0]:.2f}", (44, 116), 12),
        ("view-a", "A  Surface projection", (58, 178), 16),
        ("view-b", "B  UV chart detail / separate scale", (790, 178), 16),
        ("relation", "Source association", (612, 252), 12),
        ("v-coordinate", "v: circumference turns (0.05 to 0.30)", (820, 260), 11),
        ("u-coordinate", "u: axial fraction (0.24 to 0.74)", (820, 520), 11),
        ("detail-identity", "Selected region P", (790, 562), 12),
        ("detail-scope-1", "Parameter-domain view; not length/area preserving.", (790, 596), 11),
        ("detail-scope-2", "Not a camera zoom or a physical unrolling.", (790, 632), 11),
        ("source-identity", "Gold dots share UV(0.35, 0.18); marker radii are schematic.", (44, 640), 12),
        ("hole-scope", "One pigment opening; the opaque tube remains solid.", (44, 677), 12),
        ("arrow-scope", "Callout arrow denotes association, not reaction or transport.", (44, 710), 11),
        ("learning", "; ".join(LEARNING), (44, 751), 8.5),
    ]
    return [{"id": identity, "source_id": "text:"+identity, "text": text,
             "anchor": list(position), "fixed_top_left": list(position),
             "font": {"family": "sans"}, "size": size, "min_gap": 0}
            for identity, text, position, size in values]


def compose(case):
    canvas = Canvas(*PAGE)
    canvas.rect("Background", 0, 0, *PAGE, case["background"])
    mark = case["mark"]
    plan = prepare_surface_texture(case["tube"], case["camera"], (mark,), style=case["style"])
    footprint = unary_union([fill_path(layer.commands, tolerance=.02).as_polygon_region().to_geometry()
                             for layer in (plan.body.layers[0], plan.body.layers[-1])])
    footprint = footprint.convex_hull.simplify(.2, preserve_topology=True).buffer(.8, join_style=2)
    specimen = emit_surface_texture(canvas, "Specimen", plan)
    linked = binding(mark, plan)
    for shape in specimen.shapes:
        meta = _metadata(_identity(shape._element))
        if meta.get("mark_id") == MARK_ID:
            set_semantic_metadata(shape, {**meta, **linked, "view_kind": "surface-projection"})
    x, y = SurfaceMap(plan.tube, plan.camera).evaluate(*SITE_UV).projected
    attachment_exit = (x, footprint.bounds[1]-22)
    attachment = canvas.path("Surface association / attachment",
        (("M", x, y), ("L", *attachment_exit)), None, "8F7049", 1.2)
    set_semantic_metadata(attachment, {**linked, "role": "source-association-attachment",
        "source_uv": SITE_UV, "start": (x, y), "exit": attachment_exit,
        "permitted_own_body_corridor_radius_px": 1.0,
        "meaning": "Explicit callout from the selected UV point, not reaction or transport; no whole-body obstacle exemption"})
    site = canvas.ellipse("Surface site P", x-4, y-4, 8, 8, "D69B43", "FFFFFF", .7)
    set_semantic_metadata(site, {**linked, "role": "shared-UV-site", "uv": SITE_UV})
    carrier = canvas.group("Carrier view", [specimen, attachment, site])
    set_semantic_metadata(carrier, {**linked, "view_kind": "surface-projection", "site_uv": SITE_UV})

    parts = [canvas.rect("UV detail / chart domain", CHART["x"], CHART["y"],
                         CHART["width"], CHART["height"], "F8FAFA", "9BACB2")]
    region = PolygonRegion.from_geometry(Polygon(tuple(map(chart_point, mark.outer)),
                                                 tuple(tuple(map(chart_point, h)) for h in mark.holes)))
    detail_plan = prepare_native(region, min_feature=.04, max_path_commands=100)
    pigment = canvas.path("UV detail / pigment", detail_plan.commands, (mark.color, mark.opacity))
    set_semantic_metadata(pigment, {**linked, "role": "full-source-pigment-region",
                                    "view_kind": CHART["view_kind"], "chart": CHART,
                                    "source_outer": mark.outer, "source_holes": mark.holes})
    parts.append(pigment)
    cx, cy = chart_point(SITE_UV)
    point = canvas.ellipse("UV detail / site P", cx-4, cy-4, 8, 8, "D69B43", "FFFFFF", .7)
    set_semantic_metadata(point, {**linked, "role": "shared-UV-site", "uv": SITE_UV,
                                  "view_kind": CHART["view_kind"]})
    parts.append(point)
    detail = canvas.group("UV detail", parts)
    set_semantic_metadata(detail, {**linked, "view_kind": CHART["view_kind"], "chart": CHART})

    # The true convex body footprint, conservatively simplified/inflated as in
    # the established composition example, protects all labels and the callout.
    body = PolygonRegion.from_geometry(footprint)
    chart_obstacle = PolygonRegion.from_geometry(box(CHART["x"]-.5, CHART["y"]-.5,
        CHART["x"]+CHART["width"]+.5, CHART["y"]+CHART["height"]+.5))
    labels = text_rows(case) + [{"id": "site-caption", "source_id": SOURCE_ID,
        "text": "P: one shared UV site", "anchor": [x, y], "preferred": ["S", "SW", "W"],
        "min_gap": 125, "font": {"family": "sans"}, "size": 14}]
    routes = [{"id": "association", "source_id": "view:surface", "target_id": "view:chart",
        "source_ports": [{"point": list(attachment_exit)}],
        "target_ports": [{"point": [CHART["x"]-24, CHART["y"]+60]}],
        "source_direction": [0, -1], "target_direction": [1, 0],
        "width": 2, "clearance": 6, "head_length": 10, "head_width": 8,
        "smoothing": 4, "lead_length": 32, "curve_tolerance": .08,
        "strategies": [{"routing_margin": 0}, {"routing_margin": 8}],
        "max_nodes": 500, "max_visibility_edges": 250000, "max_search_states": 50000,
        "max_curve_evaluations": 50000, "max_curve_samples": 256,
        "max_curve_segments": 64, "max_curve_commands": 512, "ink": "8F7049"}]
    geometry = external_curve_geometry(canvas=list(PAGE), obstacle_regions=[
        ("surface", "view:surface", body), ("chart", "view:chart", chart_obstacle)], labels=labels, routes=routes)
    registry = default_registry()
    register_curve_arrow_scene(registry, PreparedGeometry, font_faces={"sans": resolve_font("Arial")})
    compiler = SceneCompiler(registry=registry)
    scene = {"schema_version": 1, "page": {"width": PAGE[0], "height": PAGE[1]}, "objects": [
        {"id": "Annotations", "type": "curve_arrow_scene", "geometry": geometry,
         "style": {"stroke": None, "text_color": "294653"}}]}
    prepared = compiler.prepare(scene)[3][0].geometry.payload
    if prepared.unplaced or dict(prepared.labels.diagnostics).get("unplaced"):
        raise ValueError("Study requires every declared label and callout to be placed")
    compiled = compiler.compile(scene)
    annotation = compiled.objects["Annotations"]._element
    next_id = max(int(p.get("id")) for p in canvas.slide._element.xpath(".//p:cNvPr"))+1
    for node in annotation.xpath(".//p:cNvPr"):
        node.set("id", str(next_id)); next_id += 1
    canvas.slide.shapes._spTree.append(annotation)
    set_semantic_metadata(annotation, {**_metadata(_identity(annotation)), **linked,
        "callout_meaning": "source association; not reaction or transport",
        "all_fixed_explanations_are_routing_obstacles": True})
    canvas.group("Composition study", [s for s in canvas.slide.shapes if s.name != "Background"])
    return canvas, plan, {"annotation_scene": scene, "routing_reservations": dict(prepared.routing.reservations),
        "source_attachment": {"source_uv": SITE_UV, "exit": attachment_exit,
            "corridor_radius_px": 1.0, "only_permitted_body_crossing": "straight selected-point-to-exit attachment"},
        "routing_measured": dict(prepared.routing.measured), "unplaced": list(prepared.unplaced),
        "auto_label_count": 1, "fixed_label_count": len(text_rows(case)),
        "font_scope": "Local FreeType/RAQM estimates; PowerPoint typography pending"}


def shapes(tree):
    return {n.get("name"): n.getparent().getparent() for n in tree.xpath(".//p:cNvPr", namespaces=NS)}


def metadata(shape):
    rows = shape.xpath("./*[1]/*[1]/a:extLst/a:ext/*[local-name()='metadata']", namespaces=NS)
    if not rows:
        rows = shape.xpath("./*[1]/*[1]//*[local-name()='metadata']")
    return json.loads(rows[0].text) if rows else {}


def native_box(shape):
    tr = shape.find("p:spPr/a:xfrm", NS)
    off, ext = tr.find("a:off", NS), tr.find("a:ext", NS)
    corners = [(int(off.get("x"))/10160, int(off.get("y"))/10160),
               ((int(off.get("x"))+int(ext.get("cx")))/10160,
                (int(off.get("y"))+int(ext.get("cy")))/10160)]
    for group in shape.iterancestors("{"+NS["p"]+"}grpSp"):
        tr = group.find("p:grpSpPr/a:xfrm", NS)
        o, e, co, ce = (tr.find("a:"+n, NS) for n in ("off", "ext", "chOff", "chExt"))
        if tr.get("rot") or tr.get("flipH") or tr.get("flipV"):
            raise AssertionError("Study oracle does not accept rotated/flipped native groups")
        corners = [(int(o.get("x"))/10160+(x-int(co.get("x"))/10160)*int(e.get("cx"))/int(ce.get("cx")),
                    int(o.get("y"))/10160+(y-int(co.get("y"))/10160)*int(e.get("cy"))/int(ce.get("cy")))
                   for x, y in corners]
    return (*corners[0], *corners[1])


def rings(commands):
    result = []; current = []
    for op, *p in commands:
        if op == "Z": result.append(tuple(current)); current = []
        elif op in ("M", "L"): current.append(tuple(p))
        else: raise AssertionError("Expected native polygon, not a curve")
    return result


def curve_ink(shaft, head):
    points = []; current = None
    for op, *p in decode_path(shaft):
        if op == "M": current = tuple(p); points.append(current)
        elif op == "C":
            controls = (current, p[:2], p[2:4], p[4:6])
            for index in range(1, 257):
                t = index/256; q = 1-t
                points.append(tuple(q**3*controls[0][k]+3*q*q*t*controls[1][k]+3*q*t*t*controls[2][k]+t**3*controls[3][k] for k in (0, 1)))
            current = tuple(p[-2:])
        else: raise AssertionError("Callout shaft must retain cubic geometry")
    width = int(shaft.find("p:spPr/a:ln", NS).get("w"))/10160
    return unary_union([LineString(points).buffer(width/2+.004, quad_segs=64),
                        Polygon([r[1:] for r in decode_path(head) if r[0] in ("M", "L")]).buffer(.004)])


def inspect_saved(path, case, plan):
    """Inspect actual ZIP/XML, not metadata-to-metadata self comparison."""
    with ZipFile(path) as archive:
        assert archive.testzip() is None
        xml = archive.read("ppt/slides/slide1.xml")
        assert not any(n.startswith("ppt/media/") for n in archive.namelist())
    tree = etree.fromstring(xml); named = shapes(tree); mark = case["mark"]
    projected = inspect_mapping(xml, plan, dense=17)
    actual_rings = rings(decode_path(named["UV detail / pigment"]))
    assert len(actual_rings) == 2, "Saved chart lost the pigment opening"
    def inverse(point):
        x, y = point; u0, u1 = CHART["u_bounds"]; v0, v1 = CHART["v_bounds"]
        return (u0+(x-CHART["x"])/CHART["width"]*(u1-u0),
                v1-(y-CHART["y"])/CHART["height"]*(v1-v0))
    uv_rings = [tuple(map(inverse, ring)) for ring in actual_rings]
    source = Polygon(mark.outer, mark.holes); saved = Polygon(uv_rings[0], uv_rings[1:])
    assert saved.is_valid and len(saved.interiors) == 1
    mismatch = source.symmetric_difference(saved).area
    assert mismatch < 2e-6, "Saved detail geometry is no longer the same source UV region"
    expected_binding = binding(mark, plan)
    for name in ("UV detail", "UV detail / pigment", "UV detail / site P", "Surface site P",
                 "Specimen / texture:patch-P:0", "Carrier view", "Annotations"):
        meta = metadata(named[name])
        assert all(meta.get(k) == v for k, v in expected_binding.items()), "Source binding changed: "+name
    assert metadata(named["UV detail"])["chart"] == json.loads(canonical(CHART))
    site_errors = {}
    for name, expected in (("Surface site P", analytic(plan.tube, plan.camera, *SITE_UV)[0]),
                           ("UV detail / site P", chart_point(SITE_UV))):
        x0, y0, x1, y1 = native_box(named[name])
        error = hypot((x0+x1)/2-expected[0], (y0+y1)/2-expected[1])
        assert error < .00015, "Saved source-site marker moved: "+name
        site_errors[name] = error
    # Independent analytic convex projection, independent of prepared paths.
    source_body = MultiPoint([analytic(plan.tube, plan.camera, u, i/2048)[0]
                              for u in (0, 1) for i in range(2048)]).convex_hull
    texts = {name: box(*native_box(shape)) for name, shape in named.items()
             if shape.findall("p:txBody//a:t", NS)}
    for name, frame in texts.items():
        assert frame.intersection(source_body).area < 1e-7, "Text overlaps body: "+name
        for second, other in texts.items():
            if name < second:
                assert frame.intersection(other).area < 1e-7, "Text frames overlap: "+name+" / "+second
    arrow = curve_ink(named["Annotations/edge:association/shaft"], named["Annotations/edge:association/head"])
    assert arrow.intersection(source_body).area < 1e-7, "Callout crosses source body"
    assert all(arrow.intersection(frame).area < 1e-7 for frame in texts.values()), "Callout crosses fixed/automatic text"
    chart_geom = box(CHART["x"], CHART["y"], CHART["x"]+CHART["width"], CHART["y"]+CHART["height"])
    assert arrow.intersection(chart_geom).area < 1e-7, "Association head crosses chart domain"
    attach = decode_path(named["Surface association / attachment"])
    assert len(attach) == 2 and [row[0] for row in attach] == ["M", "L"]
    expected_site = analytic(plan.tube, plan.camera, *SITE_UV)[0]
    assert hypot(attach[0][1]-expected_site[0], attach[0][2]-expected_site[1]) < .0008, "Callout attachment is not on actual source P"
    curve_start = decode_path(named["Annotations/edge:association/shaft"])[0][1:]
    assert hypot(attach[1][1]-curve_start[0], attach[1][2]-curve_start[1]) < .001, "Attachment does not meet external C1 path"
    attachment_line = LineString([row[1:] for row in attach])
    first_curve = decode_path(named["Annotations/edge:association/shaft"])[1]
    outward = (attach[1][1]-attach[0][1], attach[1][2]-attach[0][2])
    tangent = (first_curve[1]-curve_start[0], first_curve[2]-curve_start[1])
    tangent_cosine = sum(a*b for a,b in zip(outward,tangent))/(hypot(*outward)*hypot(*tangent))
    assert tangent_cosine > .9999, "Source attachment and external shaft direction disagree"
    controls_x = (curve_start[0], first_curve[1], first_curve[3], first_curve[5])
    first_x_samples = [sum(weight*x for weight,x in zip(((1-t)**3,3*(1-t)**2*t,3*(1-t)*t*t,t**3),controls_x))
                       for t in (index/256 for index in range(257))]
    assert source_body.covers(Point(attach[0][1:])), "Attachment must start on its own solid"
    assert Point(attach[1][1:]).distance(source_body) > 10, "Attachment exit is not outside its own body"
    assert attachment_line.intersection(source_body).geom_type == "LineString", "Attachment must leave its own convex body once"
    attach_width = int(named["Surface association / attachment"].find("p:spPr/a:ln", NS).get("w"))/10160
    assert attach_width <= 1.2+.0001
    attachment_ink = attachment_line.buffer(attach_width/2+.004)
    assert all(attachment_ink.intersection(frame).area < 1e-7 for frame in texts.values()), "Attachment crosses text"
    stats = {"recursive_shapes": len(tree.xpath(".//p:sp | .//p:grpSp | .//p:cxnSp | .//p:pic | .//p:graphicFrame", namespaces=NS)),
             "path_commands": len(tree.xpath(".//a:pathLst/a:path/*", namespaces=NS)),
             "gradient_stops": len(tree.xpath(".//a:gs", namespaces=NS)), "media": 0}
    assert all(stats[k] <= v for k, v in LIMITS.items()), stats
    hole_u = [u for u, v in uv_rings[1]]
    return {"same_source_binding": expected_binding, "view_kind": CHART["view_kind"],
        "full_source_uv_area": source.area, "chart_saved_uv_area": saved.area,
        "chart_uv_symmetric_difference": mismatch, "chart_holes": 1,
        "chart_hole_u_width": max(hole_u)-min(hole_u), "site_errors_px": site_errors,
        "surface_projection": projected, "cost": stats,
        "callout_body_clearance_px": arrow.distance(source_body),
        "attachment_source_error_px": hypot(attach[0][1]-expected_site[0], attach[0][2]-expected_site[1]),
        "attachment_own_body_corridor_radius_px": 1.0,
        "attachment_shaft_tangent_cosine": tangent_cosine,
        "first_cubic_left_excursion_px_measured": max(0.,curve_start[0]-min(first_x_samples)),
        "callout_text_clearance_px": min(arrow.distance(p) for p in texts.values()),
        "all_native_text_frames_checked": len(texts),
        "scope": "Saved OOXML/independent source formulas and finite cubic samples; no PowerPoint pixels or typography calibration"}


def negative_files(path, out, case, plan):
    """Persist four deliberately broken native files; each must be detected."""
    result = []
    with ZipFile(path) as archive:
        members = [(info, archive.read(info.filename)) for info in archive.infolist()]
    for kind in ("detail-moved", "wrong-source-id", "hole-deleted", "attachment-misbound"):
        tree = etree.fromstring(dict((info.filename, data) for info, data in members)["ppt/slides/slide1.xml"])
        detail = shapes(tree)["UV detail / pigment"]
        if kind == "detail-moved":
            off = detail.find("p:spPr/a:xfrm/a:off", NS); off.set("x", str(int(off.get("x"))+101600))
        elif kind == "wrong-source-id":
            value = metadata(detail); value["source_id"] = "concept:unrelated-patch"
            set_semantic_metadata(detail, value)
        elif kind == "attachment-misbound":
            attachment = shapes(tree)["Surface association / attachment"]
            point = attachment.find("p:spPr/a:custGeom/a:pathLst/a:path/a:moveTo/a:pt", NS)
            point.set("x", str(int(point.get("x"))+12000))
        else:
            native_path = detail.find("p:spPr/a:custGeom/a:pathLst/a:path", NS)
            seen_close = False
            for node in list(native_path):
                if seen_close: native_path.remove(node)
                elif node.tag.endswith("}close"): seen_close = True
        target = out / (case["name"]+"-negative-"+kind+".pptx")
        with ZipFile(target, "x") as archive:
            for info, data in members:
                archive.writestr(info, etree.tostring(tree) if info.filename == "ppt/slides/slide1.xml" else data)
        try:
            inspect_saved(target, case, plan)
        except AssertionError as error:
            result.append({"file": target.name, "mutation": kind, "detected": True, "reason": str(error)})
        else:
            raise AssertionError("The saved-OOXML source association oracle missed "+kind)
    return result


def build(out):
    out = Path(out).expanduser().absolute()
    out.mkdir(parents=True, exist_ok=False)  # Preserve old output, including dangling symlinks.
    started = perf_counter(); results = []; material_signatures = []
    for case in cases():
        canvas, plan, notes = compose(case)
        path = out/("literature-composition-"+case["name"]+".pptx")
        canvas.save(path)
        native = audit(path, require_native=True)
        assert not native["errors"] and not native["warnings"], native
        report = inspect_saved(path, case, plan)
        record = {"variant": case["name"], "background": case["background"],
                  "tube": asdict(case["tube"]), "camera": asdict(case["camera"]),
                  "style": asdict(case["style"]), "mark": asdict(case["mark"]),
                  "selected_site_uv": SITE_UV, "chart": CHART, "predeclared_change": CHANGE,
                  "source_domains": {"detail": "complete original UV mark, including its hole",
                    "surface": "integer-turn copies clipped to the explicit guarded visible chart",
                    "visible_uv_domain": plan.uv_domain, "clipped_marks": plan.clipped_marks},
                  "texture_plan": plan.record(), **notes}
        write(out/(case["name"]+"-parameters.json"), record)
        write(out/(case["name"]+"-audit.json"), native)
        write(out/(case["name"]+"-source-oracle.json"), report)
        # Python reserialization is useful structural evidence, never Office evidence.
        resave = out/("literature-composition-"+case["name"]+"-python-resaved.pptx")
        with resave.open("xb") as handle:
            Presentation(path).save(handle)
        resave_audit = audit(resave, require_native=True)
        assert not resave_audit["errors"] and not resave_audit["warnings"], resave_audit
        write(out/(case["name"]+"-python-resave-audit.json"), resave_audit)
        assert inspect_saved(resave, case, plan) == report
        negative = negative_files(path, out, case, plan)
        targets = {"root": "Composition study", "surface_group": "Carrier view",
            "pigment": "Specimen / texture:patch-P:0", "detail_group": "UV detail",
            "detail_pigment": "UV detail / pigment", "site": "Surface site P",
            "automatic_label": "Annotations/labels/label:site-caption",
            "callout_shaft": "Annotations/edge:association/shaft", "callout_head": "Annotations/edge:association/head",
            "actions": ["Move Composition study +12,-6 logical px in a new copy",
                "Recolor only the selected pigment E3A964; keep the gap and other leaves",
                "Move UV detail in a separate copy; source metadata does not automatically reroute",
                "Save and independently reopen; inspect solid body/pigment opening and parameter-view label"],
            "PowerPoint": "not run; main session serial qualification required"}
        results.append({"variant": case["name"], "file": path.name, "oracle": report,
                        "negative_saved_files": negative, "targets": targets})
        with ZipFile(path) as archive:
            tree = etree.fromstring(archive.read("ppt/slides/slide1.xml"))
        material_signatures.append([(name, etree.tostring(shape.find("p:spPr", NS), method="c14n").decode())
            for name, shape in shapes(tree).items() if name.startswith("Specimen / material /")])
        print(json.dumps({"ready": str(path), "variant": case["name"], "cost": report["cost"],
                          "targets": targets}, ensure_ascii=False), flush=True)
    a, b = [row["oracle"] for row in results]
    assert b["chart_hole_u_width"] > a["chart_hole_u_width"]+.07
    assert b["chart_saved_uv_area"] < a["chart_saved_uv_area"]
    assert b["surface_projection"]["native_pigment_area_px2"] < a["surface_projection"]["native_pigment_area_px2"]
    assert material_signatures[0] and material_signatures[0] == material_signatures[1], "Source edit changed unrelated native material geometry/style"
    module_files = {str(Path(m.__file__).resolve().relative_to(ROOT)): sha256(Path(m.__file__).read_bytes()).hexdigest()
                    for m in tuple(sys.modules.values()) if getattr(m, "__file__", None)
                    and Path(m.__file__).resolve().is_relative_to(ROOT) and Path(m.__file__).is_file()}
    manifest = {"schema": 1, "kind": "original-same-source-multiscale-composition-learning-study",
        "not_a_paper_reproduction": True, "not_held_out": True,
        "scientific_scope": "Authored pigment geometry on one opaque linear frustum; no inferred chemistry, measured microstructure or physical pore",
        "learning_references": LEARNING, "source_generator_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "runtime": {"python": sys.executable, "version": platform.python_version(),
            "packages": {n: importlib.metadata.version(n) for n in ("python-pptx", "lxml", "shapely", "Pillow")}},
        "runtime_module_sha256": module_files, "page": PAGE, "limits": LIMITS,
        "predeclared_source_change": CHANGE, "source_change_verified_in_both_saved_views": True,
        "unchanged_saved_material_spPr_sha256": digest(material_signatures[0]),
        "variants": results, "generated_seconds": perf_counter()-started,
        "remaining": ["PowerPoint appearance and native edits/save/reopen not run", "Local font metrics are not PowerPoint glyph calibration",
            "Gradient display interpolation is uncalibrated", "UV chart is not length/area preserving or a projected camera crop",
            "A pigment aperture is not a hole in the solid", "Only the existing restricted ObliqueTube domain; no universal multiscale API"],
        "files": {p.name: {"sha256": sha256(p.read_bytes()).hexdigest(), "bytes": p.stat().st_size}
                  for p in sorted(out.iterdir()) if p.is_file()}}
    write(out/"benchmark-manifest.json", manifest)
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps({"manifest": str(args.out_dir/"benchmark-manifest.json"),
                      "variants": len(build(args.out_dir)["variants"])}, ensure_ascii=False))
