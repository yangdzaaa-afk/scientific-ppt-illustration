# SPDX-License-Identifier: MIT
"""Scope edits to approved layers and compare the rest of each embedded graph."""

from origin_projects import links, patch_graph


def scope(cfg, panels, selected, blocked):
    mode = cfg.get("mode", "revision")
    if mode not in {"plan", "draft", "revision", "final"}:
        raise ValueError("Invalid revision mode")
    states = cfg.get("states", {})
    pins = cfg.get("pins", {})
    edits = cfg.get("edits", {})
    for entries in (states, pins, edits):
        if not isinstance(entries, dict) or entries.keys() - panels.keys():
            raise ValueError("Unknown revision panel")
    for k, v in pins.items():
        if v != panels[k]["contents_sha256"]:
            raise ValueError(f"{k}: authoritative embedded project changed")
    for k, v in states.items():
        if v not in {"approved", "pending", "draft", "revision", "plan", "final"}:
            raise ValueError(f"{k}: invalid state")
        if v in {"approved", "pending", "plan", "final"}:
            blocked.add(k)
        if mode == "final" and v in {"draft", "pending", "plan"}:
            raise ValueError(f"{k}: unresolved panel blocks publication")
        if v == "draft" and mode != "draft":
            blocked.add(k)
    if mode == "final" and cfg.get("pending"):
        raise ValueError("Resolve pending data before publication")
    if edits and ("style" in cfg or "roles" in cfg):
        raise ValueError("Separate graph edits from typography revisions")
    if edits and set(edits) != selected:
        raise ValueError("Specify exactly the edit keys as targets or omit targets")
    for key, patch in edits.items():
        if not isinstance(patch, dict) or patch.keys() - {
            "layer",
            "plots",
            "x",
            "y",
            "legend",
            "linked",
        }:
            raise ValueError(f"{key}: unsupported embedded edit")
        if not (patch.keys() & {"plots", "legend", "x", "y"}):
            raise ValueError(f"{key}: empty patch")
    return {"mode": mode, "states": states, "pins": pins, "edits": edits}


def edit(op, g, patch, verify):
    patch_graph(g, patch, verify, op)
    g[0].activate()
    if not verify:
        op.lt_exec("doc -uw;")


def structure(op, g):
    """Order is significant, including repeated bindings in separate layers."""
    layers = []
    for i, layer in enumerate(g):
        layer.activate()
        layers.append(
            {
                "layer": i,
                "links": list(links(layer)),
                "plots": [
                    {
                        "index": j,
                        "dataset": p.name,
                        "group": p.group,
                        "color_id": p.get_int("color"),
                        "line_pt": p.get_float("line.width"),
                        "line_style": p.get_int("line.type"),
                    }
                    for j, p in enumerate(layer.plot_list())
                ],
            }
        )
    g[0].activate()
    return layers


def invariants(op, graph, patch):
    """Exclude only the requested native properties. Keep untargeted labels in place."""
    result = []
    for i, l in enumerate(graph):
        l.activate()
        edit = patch if i == patch.get("layer", 0) else {}
        plots = {p["index"]: p for p in edit.get("plots", [])}
        series = []
        for j, p in enumerate(l.plot_list()):
            values = {
                "line_pt": p.get_float("line.width"),
                "line_style": p.get_int("line.type"),
                "color": p.get_int("color"),
                "symbol_size": p.get_float("symbol.size"),
                "symbol": p.get_int("symbol.kind"),
            }
            series.append(
                (
                    p.name,
                    p.group,
                    {k: v for k, v in values.items() if k not in plots.get(j, {})},
                )
            )
        labels = []
        for obj in l.obj.GraphObjects:
            if not obj.Text or obj.GetNumProp("show") != 1:
                continue
            name = obj.Name
            axis = "x" if name == "XB" else "y" if name in {"YL", "YR"} else None
            content = None if axis and "title" in edit.get(axis, {}) else obj.Text
            fields = ["font", "fsize", "color", "rotate"]
            if not (name.lower() == "legend" and "legend" in edit) and not axis:
                fields += ["left", "top"]
            labels.append((name, content, [obj.GetNumProp(k) for k in fields]))
        axes = []
        for axis in ("x", "y", "x2", "y2"):
            axes.append(
                [
                    op.lt_float("layer." + axis + "." + k)
                    for k in (
                        "thickness",
                        "ticklength",
                        "label.font",
                        "label.pt",
                        "label.bold",
                        "reverse",
                    )
                ]
            )
        geometry = [op.lt_float("layer." + k) for k in ("factor", "left", "top", "width", "height")]
        result.append((series, labels, axes, geometry, limits(l, i, patch)))
    return result


def limits(layer, index, patch):
    edit = patch if index == patch.get("layer", 0) else {}
    return [
        None if "range" in edit.get(axis, {}) else getattr(layer, axis + "lim")
        for axis in ("x", "y")
    ]


def check_render_change(before, after, patch):
    if (
        not before["runs"]
        or not after["runs"]
        or not before["count"]
        or not after["count"]
    ):
        raise ValueError("Empty edited preview")
    axes = any(patch.get(a) for a in ("x", "y"))
    if not axes and (
        before["text"] != after["text"]
        or before["estimated_fonts"] != after["estimated_fonts"]
    ):
        raise ValueError("Unexpected rendered text change")
    if (
        not axes
        and "legend" not in patch
        and not any("symbol_size" in p or "line_style" in p for p in patch.get("plots", []))
    ) and before["geometry"] != after["geometry"]:
        raise ValueError("Unexpected change in rendered geometry")
