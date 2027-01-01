# SPDX-License-Identifier: MIT
"""Authored process semantics and native tapered transport envelopes."""
from collections import defaultdict
from math import atan2, degrees, hypot, sqrt

from drawingml import finite_numbers
from scientific_process_graph import KINDS

RELATIONS = frozenset(KINDS) | {"electron_transfer", "proton_transfer", "adsorption",
                                "desorption", "diffusion", "energy_transfer", "photoexcitation"}
TRANSPORT = {"transport", "diffusion", "adsorption", "desorption", "recycle"}


def check_basis(edges, objects, basis):
    """Compare explicit claims with the agent's independent source annotations.

    A source locator is not proof of a lookup. Do not infer a relationship
    from layout, enforce a preferred direction, or rewrite any source edge.
    """
    if not isinstance(basis, dict):
        raise ValueError("relation_basis must map relation IDs to source annotations")
    by_id = {edge["id"]: edge for edge in edges}
    issues = []
    fields = ("type", "source", "target", "species", "condition", "step")
    for key, row in basis.items():
        if key not in by_id or not isinstance(row, dict) or set(row) - {*fields, "locator"}:
            raise ValueError(f"{key}: expected a named relation and a source annotation")
        if (not {"locator", "source", "target", "type"} <= row.keys()
                or any(not isinstance(x, str) or not x.strip() for x in row.values())
                or row["type"] not in RELATIONS or row["source"] not in objects
                or row["target"] not in objects or row["source"] == row["target"]):
            raise ValueError(f"{key}: supply locator, known endpoints and relationship type")
        edge = by_id[key]
        # Names are exact, not fuzzy. Do not generalise evidence to a different step.
        scope = [k for k in ("species", "condition", "step") if edge.get(k, "") != row.get(k, "")]
        geometry = [k for k in ("type", "source", "target") if edge[k] != row[k]]
        if (edge["type"] == row["type"] == "association"
                and {edge["source"], edge["target"]} == {row["source"], row["target"]}):
            geometry = []
        differing = scope or geometry
        if differing:
            issues.append(dict(id=key, locator=row["locator"], fields=differing,
                               risk="different_evidence_scope" if scope else "declared_relation_conflict",
                               drawn={k: edge.get(k) for k in fields if k in edge},
                               basis={k: row[k] for k in fields if k in row},
                               check=("核对条件是否适用，不据此判错。" if scope else
                                      "图中关系与所列依据不一致。核对原始出处和复刻范围，不自动改图。")))
    return issues


def trace_relations(edges, objects, *, basis=None):
    """Index authored steps without deriving stoichiometry or a mechanism from appearance."""
    graph = defaultdict(lambda: {"incoming": [], "outgoing": [], "associated": []})
    steps = defaultdict(list)
    risks = check_basis(edges, objects, basis) if basis is not None else []
    by_id = {}
    directions = {}
    for edge in edges:
        key, a, b, kind = (edge[k] for k in ("id", "source", "target", "type"))
        if key in by_id:
            raise ValueError(f"Duplicate relation ID {key}")
        by_id[key] = edge
        for attr in ("step", "species", "condition"):
            if attr in edge and (not isinstance(edge[attr], str) or (attr != "condition" and not edge[attr].strip())):
                raise ValueError(f"{key}: {attr} must be text")
        if "step" in edge:
            steps[edge["step"]].append(key)
        if kind == "association":
            graph[a]["associated"].append(key)
            graph[b]["associated"].append(key)
        else:
            graph[a]["outgoing"].append(key)
            graph[b]["incoming"].append(key)
            context = (kind, edge.get("condition", ""), edge.get("species", ""), edge.get("step", ""))
            directions[a, b, context] = key
        roles = [objects.get(endpoint, {}).get("role") for endpoint in (a, b)]
        if kind in ("electron_transfer", "proton_transfer"):
            species = kind.split("_")[0]
            if roles[0] == species+"_acceptor" or roles[1] == species+"_donor":
                risks.append({"risk": "check_transfer_direction", "id": key,
                              "type": kind, "source": a, "target": b, "roles": roles,
                              "check": "Check the donor and acceptor for this step; preserve the depicted direction unless a correction is supported."})
        if kind in ("adsorption", "desorption"):
            expected = 1 if kind == "adsorption" else 0
            if roles[1-expected] in ("surface_site", "active_site") and roles[expected] in ("bulk", "solution", "gas"):
                risks.append({"risk": "check_surface_direction", "id": key,
                              "type": kind, "source": a, "target": b, "roles": roles,
                              "check": "Check whether the stated step binds at or leaves the site."})
    # The same check runs on the original plan and after a local edit.
    # An association is not a reversible process, even if drawn twice.
    for (a, b, context), key in directions.items():
        if a < b and (b, a, context) in directions:
            risks.append({"risk": "confirm_reverse_process", "endpoints": [a, b],
                          "ids": [key, directions[b, a, context]],
                          "check": "Check for an intended reverse process. Keep both directions until resolved."})
    branches = {name: row["outgoing"] for name, row in graph.items() if len(row["outgoing"]) > 1}
    junctions = {name: row["incoming"] for name, row in graph.items() if len(row["incoming"]) > 1}
    carriers = []
    for step, keys in steps.items():
        electrons = [key for key in keys if by_id[key]["type"] == "electron_transfer"]
        protons = [key for key in keys if by_id[key]["type"] == "proton_transfer"]
        if electrons and protons:
            carriers.append({"step": step, "electrons": electrons, "protons": protons,
                             "shared_targets": sorted({by_id[k]["target"] for k in electrons}
                                                      & {by_id[k]["target"] for k in protons})})
    return {"nodes": dict(graph), "steps": dict(steps), "branches": branches, "junctions": junctions,
            "electron_proton_steps": carriers}, risks


def review_declared(spec):
    """Read stated relationships before styling; pixels are not evidence of a mechanism."""
    rows, edges = spec.get("objects"), spec.get("relations")
    if not isinstance(rows, list) or not isinstance(edges, list):
        raise ValueError("Expected objects and relations lists")
    objects = {}
    for item in rows:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or item["id"] in objects:
            raise ValueError("Expected distinct object IDs")
        objects[item["id"]] = item
    for edge in edges:
        if (not isinstance(edge, dict) or any(not isinstance(edge.get(k), str) or not edge[k].strip()
                                             for k in ("id", "source", "target", "type"))
                or edge["type"] not in RELATIONS or edge["source"] not in objects or edge["target"] not in objects):
            raise ValueError("Expected a declared relation and named endpoints")
    graph, risks = trace_relations(edges, objects, basis=spec.get("relation_basis"))
    return relation_brief(graph, risks)


def relation_brief(graph, risks):
    """Keep actionable conflicts visible even if a long geometry report is elided."""
    result = {"scope": "Declared relations only; no scientific verification or automatic reversal.",
              "directed": sum(len(n["outgoing"]) for n in graph["nodes"].values()),
              "undirected": sum(len(n["associated"]) for n in graph["nodes"].values()) // 2}
    if risks:
        result.update(review_count=len(risks), review=risks[:6])
        conflicts = [x["id"] for x in risks if x.get("risk") == "declared_relation_conflict"]
        if conflicts:
            result["conflicting_relations"] = conflicts
    if graph["electron_proton_steps"]:
        result["cooccurrence"] = {
            "steps": [r["step"] for r in graph["electron_proton_steps"][:6]],
            "meaning": "A shared step label does not establish simultaneous or concerted transfer."}
    return result


def resolve_labels(objects, edges, report):
    """One source for each label. Keep explicit user text separate."""
    by_key = {e["id"]: e for e in edges}
    for item in objects.values():
        if "relation_field" not in item:
            continue
        field = item.pop("relation_field")
        edge = by_key.get(item.get("anchor_id"))
        if (item["kind"] != "label" or field not in ("condition", "species", "step")
                or not edge or not edge.get(field) or "text" in item):
            raise ValueError(f"{item['id']}: bind one available relation field instead of literal text")
        item["text"] = edge[field]
        report.setdefault("linked_labels", {})[item["id"]] = field


def trail_width(edge):
    if "trail" not in edge:
        return 0
    trail = edge["trail"]
    if (edge["type"] not in TRANSPORT or not isinstance(trail, dict)
            or set(trail) - {"width_px", "opacity", "mode"} or trail.get("mode", "flow") not in ("flow", "diffusion")):
        raise ValueError("Use a flow or diffusion trail on a transport relation")
    width, alpha = trail.get("width_px"), trail.get("opacity", 45)
    finite_numbers([width, alpha], "transport trail")
    if width <= 0 or not 0 < alpha <= 100:
        raise ValueError("Trail width and opacity must be positive, opacity at most 100")
    return width


def transport_shapes(edge, line, color, region, obstacles):
    """Draw two translucent native layers along the shaft. Positions use arc length."""
    from shapely.geometry import Polygon, box

    width = trail_width(edge)
    if not width:
        return []
    key = edge["id"]
    trail = edge["trail"]
    spread = trail.get("mode", "diffusion" if edge["type"] == "diffusion" else "flow") == "diffusion"
    alpha = trail.get("opacity", 45)
    x0, y0 = line.coords[0]
    x1, y1 = line.coords[-1]
    angle = degrees(atan2(y1-y0, x1-x0))
    if not line.is_simple or line.length < width:
        raise ValueError(f"{key}: shorten the trail width or increase the endpoint separation")
    samples = []
    for i in range(41):
        t = i/40
        x, y = line.interpolate(t, normalized=True).coords[0]
        a = line.interpolate(max(0, t-.015), normalized=True)
        b = line.interpolate(min(1, t+.015), normalized=True)
        length = a.distance(b)
        if length <= 1e-8:
            raise ValueError(f"{key}: degenerate trail tangent")
        # These are illustrative envelopes. They never encode a diffusivity or measured flux.
        # Taper the last few percent so the arrowhead remains legible at print size.
        taper = sqrt(max(.0025, min(1., (1-t)/.095)))
        radius = width/2*(.10+.90*sqrt(t) if spread else .03+.97*t*t)*taper
        samples.append((x, y, (a.y-b.y)*radius/length, (b.x-a.x)*radius/length))
    x, y, w, h = region
    canvas = box(x, y, x+w, y+h)
    layers = []
    for suffix, factor, opacity in (("halo", 1, alpha*.35), ("core", .64, alpha)):
        left = [(x+dx*factor, y+dy*factor) for x, y, dx, dy in samples]
        right = [(x-dx*factor, y-dy*factor) for x, y, dx, dy in reversed(samples)]
        boundary = left + right
        shape = Polygon(boundary)
        if not shape.is_valid or not canvas.covers(shape) or any(shape.intersects(g) for g in obstacles.values()):
            raise ValueError(f"{key}: trail intersects itself, an object or the page boundary")
        # Smooth the interior samples with midpoint quadratics inside the same chord envelope.
        path = [["M", *left[0]]]
        for side in (left, right):
            if side is right:
                path.append(["L", *side[0]])
            for p, q in zip(side[1:-1], side[2:]):
                path.append(["Q", *p, (p[0]+q[0])/2, (p[1]+q[1])/2])
            path.append(["L", *side[-1]])
        path.append(["Z"])
        stops = ([[0, color, opacity], [72, color, opacity*.28], [92, color, 0], [100, color, 0]]
                 if spread else [[0, color, 0], [75, color, opacity*.75], [92, color, opacity], [100, color, 0]])
        layers.append(dict(id=f"{key}/trail/{suffix}", role="diffusion" if spread else "flow",
                           kind="path", path_px=path, fill={"angle": angle, "stops": stops}))
    return layers
