# SPDX-License-Identifier: MIT
"""Bounded transactions for graph pages, grouped series and linked axis ranges."""

import itertools
import math
import re

from origin_projects import group_members, index, links, number

PROPERTIES = {"color", "line_pt", "line_style", "symbol_size"}
ACTIONS = {"x", "y", "legend", "plots", "groups", "levels", "contours", "style", "group_palette"}


def split(config, *, embedded=False):
    """Accept the original single-layer format, or a list of scoped changes."""
    if not isinstance(config, dict):
        raise TypeError("Expected edit object")
    if "changes" in config:
        if config.keys() - ({"changes"} if embedded else {"graph", "changes"}):
            raise ValueError("Use graph and changes only in an edit transaction")
        items = config["changes"]
        if not isinstance(items, list) or not 1 <= len(items) <= 256:
            raise ValueError("Supply 1–256 graph changes")
    else:
        items = [config]
    result = []
    for item in items:
        permitted = ACTIONS | {"layer", "linked"}
        if embedded:
            permitted.discard("style")
        else:
            permitted.update(("graph", "style_source", "style_fields"))
        if not isinstance(item, dict) or item.keys() - permitted:
            raise ValueError("Unknown or unsupported edit option")
        if "style_fields" in item and "style_source" not in item:
            raise ValueError("style_fields requires style_source")
        layer = item.get("layer", 0)
        if (
            type(layer) is not int
            or layer < 0
            or type(item.get("linked", False)) is not bool
        ):
            raise ValueError("Invalid layer or linked flag")
        if not (item.keys() & (ACTIONS | {"style_source"})):
            raise ValueError("Empty edit")
        part = dict(item)
        if "graph" in config:
            if part.get("graph", config["graph"]) != config["graph"]:
                raise ValueError("Conflicting graph selector")
            part["graph"] = config["graph"]
        if "graph" in part and (
            not isinstance(part["graph"], str) or not part["graph"].strip()
        ):
            raise ValueError("Supply a graph short name")
        result.append(part)
    return result


def agree_group_palette(config, colors, source_sha256):
    """An attached style patch is a selector, never permission to override the requested edit."""
    if not isinstance(config, dict):
        raise ValueError("A requested group palette requires an Origin patch object")
    config = dict(config)
    if "source_sha256" in config and config.pop("source_sha256") != source_sha256:
        raise ValueError("The supplied group-palette patch belongs to a different Origin project")
    items = split(config)
    if (len(items) != 1 or "group_palette" not in items[0]
            or items[0].keys() - {"graph", "layer", "linked", "group_palette"}):
        raise ValueError("The supplied patch must contain only the requested single native group palette")
    # Validate dataset names, shape, member count, unlinked layer and RGB syntax
    # using the same contract as the executor before normalising case.
    by_layer(items)
    if [c.upper() for c in items[0]["group_palette"]["colors"]] != list(colors):
        raise ValueError("The patch palette does not match the requested colors in order")
    return items[0] | {"source_sha256": source_sha256}


def expand(item):
    plots = list(item.get("plots", []))
    for group in item.get("groups", []):
        if group.keys() - {"index", "datasets", "members"}:
            raise ValueError("Unknown group field")
        start, names, styles = (group.get(k) for k in ("index", "datasets", "members"))
        if (
            type(start) is not int
            or start < 0
            or not isinstance(names, list)
            or len(names) < 2
            or not isinstance(styles, list)
            or len(names) != len(styles)
        ):
            raise ValueError(
                "Provide the first plot index and matching group datasets and members"
            )
        for j, style in enumerate(styles):
            if not isinstance(style, dict) or style.keys() - PROPERTIES:
                raise ValueError("Unsupported group style")
            if style:
                plots.append(
                    {"index": start + j, "dataset": names[j], "group": names, **style}
                )
        if not any(styles):
            raise ValueError("No changes to group")
    return plots


def by_layer(items):
    """Merge distinct properties only. Disallow order-dependent overrides."""
    result = {}
    for item in items:
        i = item.get("layer", 0)
        entry = result.setdefault(i, {"layer": i, "linked": item.get("linked", False)})
        if entry["linked"] != item.get("linked", False):
            raise ValueError("Conflicting layer link flag")
        for key in item.keys() & (ACTIONS - {"plots", "groups", "contours"}):
            if key in entry:
                if (
                    key not in {"x", "y", "style"}
                    or entry[key].keys() & item[key].keys()
                ):
                    raise ValueError("Duplicate edit for " + key)
                entry[key] = entry[key] | item[key]
            else:
                entry[key] = item[key]
        for key, specs in [
            ("plots", expand(item)),
            ("contours", item.get("contours", [])),
        ]:
            if specs:
                entry.setdefault(key, []).extend(specs)
    for item in result.values():
        if "group_palette" in item:
            palette = item["group_palette"]
            if (not isinstance(palette, dict) or set(palette) != {"datasets", "colors"}
                    or not isinstance(palette["datasets"], list)
                    or not all(isinstance(name, str) and name.strip() for name in palette["datasets"])
                    or not isinstance(palette["colors"], list)
                    or not len(palette["datasets"]) == len(palette["colors"]) >= 2
                    or any(not isinstance(c, str) or not re.fullmatch("#[a-fA-F0-9]{6}", c)
                           for c in palette["colors"])):
                raise ValueError("group_palette needs ordered dataset names and one #RRGGBB per curve")
            if (item["layer"] != 0 or item.get("linked") or item.get("plots")
                    or "levels" in item or "contours" in item):
                raise ValueError("Use group_palette alone for plot properties on one unlinked layer")
        if "levels" in item and "contours" in item:
            raise ValueError("Use either levels or contours")
        for key in ("plots", "contours"):
            seen = set()
            for spec in item.get(key, []):
                j = spec.get("index")
                if type(j) is not int or j < 0 or j in seen or "dataset" not in spec:
                    raise ValueError("Duplicate or incomplete plot selector")
                seen.add(j)
    return result


def descendants(graph, start, axis):
    """Layer numbers exposed by Origin are 1-based, configuration uses zero."""
    children = {}
    for i, l in enumerate(graph):
        parent, xlink, ylink = links(l)
        if xlink if axis == "x" else ylink:
            if not 1 <= parent <= len(graph):
                raise ValueError("Unknown axis link parent")
            children.setdefault(parent - 1, []).append(i)
    found = set()
    todo = list(children.get(start, ()))
    while todo:
        i = todo.pop()
        if i == start or i in found:
            raise ValueError("Cycle in linked axes")
        found.add(i)
        todo.extend(children.get(i, ()))
    return found


def range_matches(actual, requested):
    """Check the saved two endpoints, not closeness to the axis' coordinate origin."""
    if len(actual) < 2:
        return False
    low, high = requested
    first, last = actual[:2]
    if not (all(math.isfinite(v) for v in (low, high, first, last)) and low < high and first < last):
        return False
    span = high - low
    # Allow normal host readback noise or a few representable steps on e.g.
    # a timestamp, but never a substantial fraction of the selected window.
    # Preserve the pre-existing endpoint check near zero on very wide ranges.
    return all(math.isclose(v, target, rel_tol=1e-6, abs_tol=1e-12) and
               abs(v - target) <= max(span * 1e-6, min(4 * math.ulp(target), span * .001))
               for v, target in ((first, low), (last, high)))


def followers(graph, start, axis, opts, verify):
    """Validate every affected linked scale, including custom and chained links."""
    if "range" not in opts:
        if "followers" in opts:
            raise ValueError("followers requires range")
        return
    children = descendants(graph, start, axis)
    expected = {}
    for spec in opts.get("followers", []):
        if not isinstance(spec, dict) or set(spec) != {"layer", "range"}:
            raise ValueError("Expected linked layer number and final range")
        i = spec["layer"]
        index(graph, i)
        if i in expected:
            raise ValueError("Duplicate linked layer")
        lo, hi = (number(v, -1e30, 1e30) for v in spec["range"])
        if lo >= hi:
            raise ValueError("Invalid linked range")
        expected[i] = (lo, hi)
    if expected.keys() != children:
        raise ValueError(
            f"Declare expected {axis} followers for layers {sorted(children)}"
        )
    if verify:
        for i, limits in expected.items():
            l = graph[i]
            l.activate()
            if not range_matches(getattr(l, axis + "lim"), limits):
                raise ValueError(f"Unexpected linked {axis} range in layer {i}")
        graph[start].activate()


def masked(items):
    """Also exclude inherited ranges that are separately checked after reopening."""
    masks = {i: dict(item) for i, item in items.items()}
    for item in items.values():
        for axis in ("x", "y"):
            for spec in item.get(axis, {}).get("followers", []):
                dest = masks.setdefault(spec["layer"], {})
                dest[axis] = dest.get(axis, {}) | {"range": spec["range"]}
    return masks


def contour(plots, spec, verify):
    if spec.keys() - {"index", "dataset", "levels", "minors", "group"}:
        raise ValueError("Unknown contour property")
    i = spec["index"]
    p = index(plots, i)
    if p.name != spec["dataset"] or group_members(plots, i) != spec.get("group", []):
        raise ValueError("Contour binding or group changed")
    set_levels(p, spec["levels"], spec.get("minors", 0), verify=verify)


def set_levels(p, levels, minors, *, verify=False):
    """Use the same native major/minor scale for new graphs and revisions."""
    edges = [number(v, -1e30, 1e30) for v in levels]
    if (
        type(minors) is not int
        or not 0 <= minors <= 99
        or not 2 <= len(edges) <= 4096
        or (len(edges) - 1) * (1 + minors) > 4096
        or any(a >= b for a, b in itertools.pairwise(edges))
    ):
        raise ValueError("Expected increasing levels and bounded minor count")
    z = p.zlevels
    if len(z.get("levels", [])) < 2:
        raise ValueError("Select a contour plot")
    if not verify:
        p.zlevels = {"levels": edges, "minors": minors}
    elif (
        z["minors"] != minors
        or len(z["levels"]) != len(edges)
        or any(
            not math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-12)
            for a, b in zip(z["levels"], edges)
        )
    ):
        raise ValueError("Contour read-back mismatch")
