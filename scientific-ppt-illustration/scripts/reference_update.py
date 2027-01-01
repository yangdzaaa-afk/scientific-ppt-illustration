# SPDX-License-Identifier: MIT
"""Refresh a local dependency set in a previously reconstructed scientific slide."""
from __future__ import annotations

import io
import json
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET

from audit_pptx import validate_delivery_mode
from drawingml import finite_numbers
from edit_native import EMU_PER_MM, N, _patch_input, _replace_runs, _shapes, set_semantic_metadata
from figure_reconstruction import _box, _draw, _points, visual_risks
from native_scripts import scientific_segments
from office_zip import rewrite
from pptx_primitives import Canvas, U
from reference_relations import trace_relations
from reference_scene import _bounds, _connect, _geometry, _place, label_risks


def _geometry_signature(shape):
    """Ignore prefix declarations and attribute order when checking hand-edited paths."""
    geometry = shape.find("p:spPr/a:custGeom/a:pathLst", N)
    if geometry is None:
        return None
    return [(node.tag, sorted(node.attrib.items())) for node in geometry.iter()]


def _drawing(canvas, item, region, scale):
    _draw(canvas, item, region, scale, "", None)
    return canvas.slide.shapes[-1]._element


def _replace_path(shape, generated, previous, name):
    if _geometry_signature(shape) != _geometry_signature(previous):
        raise ValueError(f"{name}: path was manually edited, keep the original or supply a reviewed route")
    props = shape.find("p:spPr", N)
    for tag in ("a:xfrm", "a:custGeom"):
        current = props.find(tag, N)
        if current is None or (tag == "a:xfrm" and any(current.get(k) for k in ("rot", "flipH", "flipV"))):
            raise ValueError(f"{name}: unsupported manual path transform")
        props.replace(current, deepcopy(generated.find("p:spPr/"+tag, N)))
    if previous.find("p:spPr/a:gradFill/a:lin", N) is not None:
        grad = props.find("a:gradFill/a:lin", N)
        if grad is None or grad.get("ang") != previous.find("p:spPr/a:gradFill/a:lin", N).get("ang"):
            raise ValueError(f"{name}: manual trail gradient direction conflict")
        grad.set("ang", generated.find("p:spPr/a:gradFill/a:lin", N).get("ang"))


def _position(shape, frame, region, scale):
    x, y, w, h = _box(frame, region)
    xf = shape.find("p:spPr/a:xfrm", N)
    if xf is None:
        raise ValueError("Expected an explicit native shape transform")
    for tag, keys, values in (("off", ("x", "y"), (x-region[0], y-region[1])), ("ext", ("cx", "cy"), (w, h))):
        for k, value in zip(keys, values):
            xf.find("a:"+tag, N).set(k, str(round(value*scale*U)))


def _index(root, report, region, scale, original):
    rows, manual, extras = {}, set(), {}
    expected = {row["annotation"]["id"]: row for row in report["objects"]}
    for row, shape in _shapes(root):
        key = row["metadata"].get("id")
        if key not in expected:
            if row["bounds_emu"] and not row["parent_path"]:
                x, y, w, h = (v/(scale*U) for v in row["bounds_emu"])
                if w > 0 and h > 0:
                    from shapely.geometry import box
                    extras[f"extra-{row['shape_id']}"] = box(x+region[0], y+region[1], x+region[0]+w, y+region[1]+h)
            continue
        if (key in rows or row["parent_path"] or not row["bounds_emu"] or
                row["metadata"].get("source_sha256") != report["sha256"]):
            raise ValueError(f"{key}: ambiguous or incompatible object identity")
        record = expected[key]
        if row["bounds_emu"] != record["bounds_emu"]:
            manual.add(key)
            x, y, w, h = (v/(scale*U) for v in row["bounds_emu"])
            if original[key]["kind"] != "path":
                original[key]["box_px"] = [x+region[0], y+region[1], w, h]
        rows[key] = row, shape
    if set(expected) != set(rows):
        raise ValueError("Missing source identities in edited slide")
    return rows, manual, extras


def _refresh(root, report, changes, *, ink=None, redraw_edges=(), replace_labels=()):
    scene, region = report["scene"], report["region_px"]
    scale = report["width_mm"]*EMU_PER_MM/U/region[2]
    original = {r["annotation"]["id"]: deepcopy(r["annotation"]) for r in report["objects"]}
    rows, manual, extras = _index(root, report, region, scale, original)
    items = deepcopy(original)
    moves = changes.get("move_px", {})
    updates = changes.get("relations", {})
    if (not isinstance(moves, dict) or not isinstance(updates, dict)
            or set(changes) - {"move_px", "relations", "expected_sha256", "visual_review", "preview_layout"}):
        raise ValueError("Provide move_px and/or declared relation changes")
    for key, delta in moves.items():
        if key not in items or items[key]["kind"] == "path" or not isinstance(delta, list) or len(delta) != 2:
            raise ValueError(f"{key}: move a known boxed object by [dx, dy]")
        finite_numbers(delta, "move_px")
        rect = items[key]["box_px"]
        rect[0] += delta[0]
        rect[1] += delta[1]
        _box(rect, region)
    edges = {e["id"]: {k: v for k, v in e.items() if k != "path_px"} for e in scene["relations"]}
    reroute = {key for key, e in edges.items() if {e["source"], e["target"]} & (set(moves) | manual)}
    reroute.update(redraw_edges)
    for key, delta in updates.items():
        if key not in edges or not isinstance(delta, dict) or not delta or set(delta)-{
                "source", "target", "condition", "species", "step", "bend"}:
            raise ValueError(f"{key}: unknown relation or invalid update")
        if any(k in delta and (not isinstance(delta[k], str) or not delta[k].strip())
               for k in ("source", "target", "condition", "species", "step")):
            raise ValueError(f"{key}: expected nonempty text values")
        if set(delta) & {"source", "target", "bend"}:
            reroute.add(key)
        edges[key].update(delta)
    # A moved obstacle can affect an otherwise unrelated shaft or its wider trail.
    from reference_relations import trail_width
    for key in set(moves) | manual:
        item = items[key]
        if item["kind"] == "path" or item.get("role") in ("background", "decoration"):
            continue
        geometry = _geometry(item, _bounds(item, region), scale)
        for name, e in edges.items():
            if name not in reroute:
                clearance = max(trail_width(e)/2, e.get("width_pt", 1.5)*1.25/scale)
                if _shaft(items[name]["path_px"]).distance(geometry) < clearance:
                    reroute.add(name)
    # Respect manual moves of both nodes and auto-placed labels on a reviewed deck.
    if not moves and not reroute and not updates and not replace_labels:
        raise ValueError("No explicit changes or moved endpoints to refresh")
    # Reroute all lanes that share ports, never unrelated branches.
    pairs = {frozenset((e["source"], e["target"])) for e in [*edges.values(), *scene["relations"]]
             if e["id"] in reroute}
    reroute.update(k for k, e in edges.items() if frozenset((e["source"], e["target"])) in pairs)
    regenerated = reroute | {k for k, v in scene.get("trail_links", {}).items() if v in reroute}
    if regenerated & manual:
        raise ValueError(f"Manually repositioned path conflict: {sorted(regenerated & manual)}")
    auto = set(scene.get("auto_labels", [])) - manual - set(moves)
    anchors = scene.get("anchors", {})
    reflow = {k for k, v in anchors.items() if k in auto and v in (reroute | set(moves) | manual)}
    reflow.update(auto.intersection(replace_labels))
    for key, field in scene.get("linked_labels", {}).items():
        edge = anchors[key]
        if field in updates.get(edge, {}):
            if rows[key][0]["text"] != "".join(t for t, _ in scientific_segments(original[key]["text"])):
                raise ValueError(f"{key}: linked label text was manually edited")
            items[key]["text"] = updates[edge][field]
            if key in auto:
                reflow.add(key)
    available = {k: v for k, v in items.items() if k not in regenerated | reflow}
    bounds = {k: _bounds(v, region) for k, v in available.items()}
    geometry = {k: _geometry(available[k], b, scale) for k, b in bounds.items()
                if available[k].get("role") not in ("background", "decoration")}
    for key, edge in edges.items():
        if key in geometry:
            line = _shaft(items[key]["path_px"])
            geometry[key] = line.buffer(max(trail_width(edge)/2, 1.25*items[key]["width_pt"]/scale), quad_segs=3)
    geometry.update(extras)
    if ink is not None:
        geometry["<preview-ink>"] = ink
    plan = {"relations": [], "risks": []}
    _connect([e for k, e in edges.items() if k in reroute], available, bounds, geometry, scale, region, plan)
    for key in regenerated:
        items[key] = available[key]
    if reflow:
        for k in reflow:
            parent = anchors[k]
            if parent in edges and parent not in reroute:
                line = _shaft(items[parent]["path_px"])
                mid = line.interpolate(.5, normalized=True)
                bounds[parent] = [mid.x, mid.y, 0, 0]
                geometry[parent] = line.buffer(1.25*items[parent]["width_pt"]/scale)
        free = {k: dict(items[k], anchor_id=anchors[k]) for k in reflow}
        _place(free, bounds, geometry, region, scale)
        for k, item in free.items():
            items[k]["box_px"] = item["box_px"]
    for key, edge in edges.items():
        edge["path_px"] = items[key]["path_px"]
    scene["relations"] = list(edges.values())
    scene["mechanism"], scene["risks"] = trace_relations(
        scene["relations"], items, basis=scene.get("relation_basis"))
    scene["label_boxes"] = {k: items[k]["box_px"] for k in anchors}
    scene["auto_labels"] = sorted(auto)
    changed = {k for k, item in items.items() if item != original[k]} | set(updates)
    canvas = Canvas(region[2]*scale, region[3]*scale, portable=True) if regenerated else None
    for key in sorted(changed):
        row, shape = rows[key]
        metadata = row["metadata"]
        item = items[key]
        if key in regenerated:
            current = _drawing(canvas, item, region, scale)
            prev = _drawing(canvas, original[key], region, scale)
            _replace_path(shape, current, prev, key)
        elif item.get("box_px") != original[key].get("box_px"):
            _position(shape, item["box_px"], region, scale)
        if item.get("text") != original[key].get("text"):
            _replace_runs(shape, {"formula": item["text"]})
        if key in edges:
            metadata["relation"] = {k: v for k, v in edges[key].items()
                                    if k in ("source", "target", "type", "condition", "species", "step")}
        metadata["source_box_px"] = _points(item["path_px"], region) if item["kind"] == "path" else item["box_px"]
        set_semantic_metadata(shape, metadata)
    for record in report["objects"]:
        key = record["annotation"]["id"]
        record["annotation"] = items[key]
        record["source_box_px"] = _bounds(items[key], region)
    return {"changed": sorted(changed), "routed": sorted(reroute), "manual_positions": sorted(manual),
            "pinned_labels": sorted(set(anchors)-auto)}


def _shaft(path):
    from shapely.geometry import LineString
    if len(path) == 2 and path[1][0] == "Q":
        _, x, y = path[0]
        _, cx, cy, u, v = path[1]
        return LineString([((1-t)**2*x+2*(1-t)*t*cx+t*t*u, (1-t)**2*y+2*(1-t)*t*cy+t*t*v)
                           for t in (i/48 for i in range(49))])
    return LineString([p[1:] for p in path])


def refresh(pptx, report, changes, output):
    """Apply source-pixel moves and reviewed relation edits without regenerating the deck."""
    pptx, output = Path(pptx), Path(output)
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    if isinstance(report, (str, Path)):
        report = json.loads(Path(report).read_text("utf-8-sig"))
    if isinstance(changes, (str, Path)):
        changes = json.loads(Path(changes).read_text("utf-8-sig"))
    if (not isinstance(report, dict) or report.get("workflow") != "reference_figure_reconstruction"
            or not isinstance(changes, dict) or type(changes.get("visual_review", False)) is not bool
            or type(changes.get("preview_layout", True)) is not bool):
        raise ValueError("Supply a reconstruction report and target changes")
    report = deepcopy(report)
    if report.get("component_groups"):
        raise ValueError("Use edit_native for grouped edits or rebuild the reviewed component plan")
    from figure_revision import _ensure_closed

    _ensure_closed([pptx])
    try:
        data = pptx.read_bytes()
    except PermissionError as exc:
        raise ValueError("The deck is open or locked; close it and retry") from exc
    digest = sha256(data).hexdigest()
    if digest != changes.get("expected_sha256", report["figure_sha256"]):
        raise ValueError("Source changed. Inspect the modified deck and bind expected_sha256 to that copy")
    members, pages = _patch_input(data, [{"slide": 1}])
    _, part, root = pages[0]
    from edit_native import _parse
    size = _parse(members["ppt/presentation.xml"]).find("p:sldSz", N)
    w, h = report["region_px"][2:]
    expected = report["width_mm"]*EMU_PER_MM
    if abs(int(size.get("cx"))-expected) > 1 or abs(int(size.get("cy"))-expected*h/w) > 1:
        raise ValueError("Slide size no longer matches this reconstruction")
    update = _refresh(root, report, changes)
    actual = {row["metadata"].get("id"): row for row, _ in _shapes(root)}
    for record in report["objects"]:
        row = actual[record["annotation"]["id"]]
        record.update(bounds_emu=row["bounds_emu"], shape_id=row["shape_id"])
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp)/"result"
        stage.mkdir()
        target = stage/"figure.pptx"
        payload = ET.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
        with ZipFile(io.BytesIO(data)) as package:
            rewrite(package, target, {part: payload})
        gate = validate_delivery_mode(target, report["delivery_mode"], require_split=True)
        if gate["errors"]:
            raise ValueError(f"Refreshed slide failed validation: {gate['errors']}")
        review = None
        feedback = {"status": "not_run"}
        if changes.get("visual_review"):
            from preview_layout import review_drawing
            affected = set(update["changed"]) | set(update["routed"])
            review = review_drawing(target, report, feedback, affected=affected,
                                    check_layout=changes.get("preview_layout", True))
            if feedback["status"] == "applied":
                extra = set(feedback["layout"]["changed"])
                update["changed"] = sorted(extra | set(update["changed"]))
                update["routed"] = sorted(set(update["routed"]) | {
                    e["id"] for e in report["scene"]["relations"] if e["id"] in extra})
                checked = validate_delivery_mode(target, report["delivery_mode"], require_split=True)
                if checked["errors"]:
                    raise ValueError(f"Preview repair failed validation: {checked['errors']}")
        composition = report["scene"].get("composition")
        if composition and "previews" in composition:
            composition.setdefault("ranked_figure_sha256", report["figure_sha256"])
            composition["selection_basis"] = "prior_build_before_refresh"
        report.update(figure_sha256=sha256(target.read_bytes()).hexdigest(),
                      refresh={**update, "source_sha256": digest, "slide_part": part},
                      powerpoint_review=review, powerpoint_validation=(review or {}).get("powerpoint_reopen", "not_run"),
                      delivery_status="draft_pending_visual_review")
        items = [record["annotation"] for record in report["objects"]]
        risks = visual_risks(items)+label_risks(items)+report["scene"]["risks"]
        layout = feedback.get("layout", {})
        if layout.get("before") and layout.get("status") != "applied":
            risks.append({"risk": "preview_occlusion", "objects": layout["before"]})
        report["quality_gate"].update(reference_visual_comparison="not_run", region_differences=None,
                                      label_feedback=feedback, visual_risks=risks)
        if "required_labels" in report:
            from figure_reconstruction import verify_required_labels
            report["quality_gate"]["native_labels"] = verify_required_labels(
                target, report["required_labels"], report["sha256"])
        (stage/"reconstruction.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf8")
        if sha256(pptx.read_bytes()).hexdigest() != digest:
            raise ValueError("Input changed during refresh")
        if output.exists() or output.is_symlink():
            raise FileExistsError(output)
        stage.rename(output)
    return report
