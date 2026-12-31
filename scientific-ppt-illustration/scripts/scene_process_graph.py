# SPDX-License-Identifier: MIT
"""Opt-in Scene IR adapter for typed scientific process graphs (C043).

`scientific_process_graph.py` is an author-declared graph API (nodes with
exact ink contours, named anchors, escape ports, typed edges, labels and
conditions) that had no JSON surface.  This adapter exposes it to Scene IR as
the ``process_graph`` type so the unified entry can compile one:

* geometry: ``nodes`` (instance/source_id/outer/holes/anchors/fill),
  ``ports``, ``edges``, ``labels``, optional ``conditions`` and ``options`` /
  ``budget`` / ``draw_nodes``; the local page is ``context``'s page.
* preparation delegates to ``scientific_process_graph.prepare_process_graph``
  (deterministic routing and label layout); emission calls
  ``emit_process_graph`` on the same Canvas object.
"""
from __future__ import annotations

from dataclasses import asdict
from hashlib import sha256
import json

from scientific_process_graph import (ProcessGraphOptions, ProcessGraphBudget,
    prepare_process_graph, emit_process_graph)

# The graph API needs a concrete Canvas for its page rectangle; the adapter
# uses a detached probe canvas of the declared page size, then emits on the
# real canvas (the same coordinates are page-local logical px).
def _points(values, label):
    if not isinstance(values, (list, tuple)) or len(values) < 3:
        raise ValueError(label + " requires at least three points")
    out = []
    for point in values:
        if not isinstance(point, (list, tuple)) or len(point) != 2:
            raise ValueError(label + " point requires two coordinates")
        out.append((float(point[0]), float(point[1])))
    return tuple(out)


def _region(entry):
    if not isinstance(entry, dict):
        raise ValueError("node contour must be an object")
    keys = set(entry) - {"outer", "holes", "parts", "source_id"}
    if keys:
        raise ValueError("unknown node contour fields: " + ", ".join(sorted(keys)))
    from planar_geometry import PolygonRegion
    if "parts" in entry:
        parts = entry["parts"]
        if not isinstance(parts, list) or not parts:
            raise ValueError("contour parts must be a nonempty list")
        polygons = []
        for part in parts:
            if not isinstance(part, dict):
                raise ValueError("contour part must be an object")
            outer = _points(part.get("outer"), "part outer")
            holes = tuple(_points(hole, "part hole") for hole in part.get("holes", []))
            polygons.append((outer, holes))
        return PolygonRegion(polygons)
    outer = _points(entry.get("outer"), "outer")
    holes = tuple(_points(hole, "hole") for hole in entry.get("holes", []))
    return PolygonRegion(outer, holes)


def _faces(font_faces):
    from font_metrics import resolve_font
    if isinstance(font_faces, dict) and "sans" in font_faces:
        return dict(font_faces)
    return {"sans": resolve_font("Arial", fallback_families=("Liberation Sans","DejaVu Sans"))}


def _parse(geometry, page):
    from scientific_process_graph import GraphNode, GraphPort, GraphEdge, GraphLabel, GraphCondition
    if not isinstance(geometry, dict):
        raise ValueError("process graph geometry must be an object")
    allowed = {"nodes", "ports", "edges", "labels", "conditions", "options", "budget", "draw_nodes"}
    if set(geometry) - allowed:
        raise ValueError("unknown process graph geometry fields: " + ", ".join(sorted(set(geometry) - allowed)))
    nodes = []
    for raw in geometry.get("nodes", []):
        if not isinstance(raw, dict):
            raise ValueError("node must be an object")
        if set(raw) - {"instance_id", "source_id", "contour", "outer", "holes", "anchors", "fill"}:
            raise ValueError("unknown node fields")
        contour = _region({k: raw[k] for k in ("outer", "holes", "parts") if k in raw} or raw.get("contour", {}))
        anchors = tuple((name, (float(point[0]), float(point[1]))) for name, point in raw.get("anchors", []))
        nodes.append(GraphNode(raw["instance_id"], raw["source_id"], contour, anchors, raw.get("fill", "E1EBEE")))
    ports = [GraphPort(item["port_id"], item["node_id"], item["anchor_id"],
                       (float(item["escape"][0]), float(item["escape"][1])),
                       float(item.get("corridor_radius_px", 12.0))) for item in geometry.get("ports", [])]
    for item in geometry.get("edges", []):
        if "directed" in item and item["directed"] is not (item["kind"] != "association"):
            raise ValueError("Direction conflicts with declared process relation kind")
    edges = [GraphEdge(item["edge_id"], item["source_id"], item["source_port"], item["target_port"],
                       item["kind"], item.get("ink")) for item in geometry.get("edges", [])]
    labels = []
    for raw in geometry.get("labels", []):
        label = dict(raw)
        for key in ("anchor", "fixed_top_left", "leader_anchor"):
            if label.get(key) is not None:
                label[key] = (float(label[key][0]), float(label[key][1]))
        label["preferred"] = tuple(label.get("preferred", ("N", "S", "E", "W")))
        labels.append(GraphLabel(**label))
    conditions = []
    for raw in geometry.get("conditions", []):
        item = dict(raw)
        for key in ("anchor", "fixed_top_left"):
            if item.get(key) is not None:
                item[key] = (float(item[key][0]), float(item[key][1]))
        item["preferred"] = tuple(item.get("preferred", ("N", "S")))
        conditions.append(GraphCondition(**item))
    options = ProcessGraphOptions(**geometry.get("options", {}))
    budget = ProcessGraphBudget(**geometry.get("budget", {}))
    draw_nodes = bool(geometry.get("draw_nodes", True))
    return nodes, ports, edges, labels, conditions, options, budget, draw_nodes


def register_process_graph_scene(registry, PreparedGeometry, *, kind="process_graph",
                                 font_faces=None, budget=None):
    """Register ``process_graph`` on a caller-owned registry."""
    def prepare(geometry, context):
        if not isinstance(geometry, dict):
            raise ValueError("process graph geometry must be an object")
        raw_canvas = geometry.get("canvas")
        if not isinstance(raw_canvas, (list, tuple)) or len(raw_canvas) != 2:
            raise ValueError("process graph geometry requires canvas [width, height]")
        page = (context.numeric(raw_canvas[0]), context.numeric(raw_canvas[1]))
        if min(page) <= 0 or max(page) > 10000:
            raise ValueError("process graph canvas must be positive and <= 10000")
        graph_geometry = {k: v for k, v in geometry.items() if k != "canvas"}
        nodes, ports, edges, labels, conditions, options, budget_obj, draw_nodes = _parse(graph_geometry, page)
        prepared = prepare_process_graph(nodes, ports, edges, labels, conditions,
                                         canvas=(page[0], page[1]), font_faces=_faces(font_faces),
                                         options=options, budget=budget_obj, draw_nodes=draw_nodes)
        if not prepared.ready:
            raise ValueError("process graph not ready: " + "; ".join(prepared.report.get("failures", [])))
        cost = dict(prepared.cost)
        bounds = (0.0, 0.0, page[0], page[1])
        payload = (prepared, page)
        return PreparedGeometry(payload, bounds, cost.get("commands", 0), max(1, cost.get("shapes", 1)))
    def emit(canvas, identity, payload, style):
        prepared, page = payload
        return emit_process_graph(canvas, identity, prepared)
    return registry.register(kind, prepare, emit)
