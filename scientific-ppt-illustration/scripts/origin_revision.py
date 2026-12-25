# SPDX-License-Identifier: MIT
"""Scope edits to approved layers and compare the rest of each embedded graph."""

from origin_changes import by_layer, expand, masked, split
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
        try:
            by_layer(split(patch, embedded=True))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{key}: unsupported embedded edit: {exc}") from exc
    return {"mode": mode, "states": states, "pins": pins, "edits": edits}


def edit(op, g, patch, verify):
    for item in by_layer(split(patch, embedded=True)).values():
        patch_graph(g, item, verify, op)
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
    edits = masked(by_layer(split(patch))) if patch else {}
    result = []
    for i, l in enumerate(graph):
        l.activate()
        edit = edits.get(i, {})
        style = edit.get("style", {})
        contours = {spec["index"] for spec in edit.get("contours", [])}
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
            # Non-contours expose zero levels. Use the indexed layer property
            # rather than reading the active layer's first contour repeatedly.
            if (
                j not in contours
                and "levels" not in edit
                and p.layer.GetNumProp(f"plot{j + 1}.cmap.numcolors") > 0
            ):
                values["levels"] = p.zlevels
                values["palette"] = p.colormap
            if "group_palette" in edit:
                # Only the colors of the named group are intentionally mutable.
                # Membership, every non-color style and the exact ordered palette
                # are independently verified across the actual save/reopen.
                if j < len(edit["group_palette"]["datasets"]) and p.name == edit["group_palette"]["datasets"][j]:
                    values.pop("color")
            series.append(
                (
                    p.name,
                    p.group,
                    {k: v for k, v in values.items() if k not in plots.get(j, {})},
                )
            )
        labels = []
        y_label = "YR" if links(l)[0] and l.label("YR") else "YL"
        for obj in l.obj.GraphObjects:
            name = obj.Name
            axis = "x" if name == "XB" else "y" if name == y_label else None
            title = name in {"XB", "XT", "YL", "YR"}
            content = None if axis and "title" in edit.get(axis, {}) else obj.Text
            fields = ["show", "color", "rotate"]
            if not title or "font" not in style:
                fields.append("font")
            if not title or "title_pt" not in style:
                fields.append("fsize")
            auto_title = title and bool(style or edit.get("x") or edit.get("y"))
            if not (name.lower() == "legend" and "legend" in edit) and not auto_title:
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
                        "type",
                    )
                    if {
                        "thickness": "axis_pt",
                        "label.font": "font",
                        "label.pt": "tick_pt",
                    }.get(k)
                    not in style
                ]
            )
        geometry = [
            op.lt_float("layer." + k)
            for k in ("factor", "left", "top", "width", "height")
        ]
        ranges = [
            None if "range" in edit.get(axis, {}) else getattr(l, axis + "lim")
            for axis in ("x", "y")
        ]
        result.append((series, labels, axes, geometry, ranges))
    return result


def limits(layer, index, patch):
    edit = masked(by_layer(split(patch))).get(index, {}) if patch else {}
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
    edits = split(patch)
    axes = any(item.get(a) for item in edits for a in ("x", "y", "levels", "contours"))
    if not axes and (
        before["text"] != after["text"]
        or before["estimated_fonts"] != after["estimated_fonts"]
    ):
        raise ValueError("Unexpected rendered text change")
    if (
        not axes
        and not any("legend" in item for item in edits)
        and not any(
            "symbol_size" in p or "line_style" in p
            for item in edits
            for p in expand(item)
        )
    ) and before["geometry"] != after["geometry"]:
        raise ValueError("Unexpected change in rendered geometry")
