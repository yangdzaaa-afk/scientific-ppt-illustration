# SPDX-License-Identifier: MIT
"""Local native edits for apparatus drawings, reaction arrows and image insets."""

from copy import deepcopy
from math import cos, isfinite, radians, sin
from types import SimpleNamespace
from lxml import etree as E
from edit_native import (
    N,
    _check_group_members,
    _identity,
    _number,
    _select,
    _shapes,
    SELECTORS,
)
from origin_package import P, A, R
from figure_panels import contain, _set_box, EMU


MAX_COORDINATE = 27273042316900  # DrawingML coordinate range in EMU.


def _target(rows, spec, slide):
    if not isinstance(spec, dict) or spec.keys() - (SELECTORS - {"slide"}):
        raise ValueError("Use a shape selector")
    return _select(rows, spec, slide)


def _editable(node):
    if node.xpath(
        ".//p:ph|.//*[@noEditPoints='1' or @noEditPoints='true' or @noMove='1' or @noMove='true' or @noResize='1' or @noResize='true']",
        namespaces=N,
    ):
        raise ValueError("Select an unlocked object without a placeholder")


def _connector_transform(node):
    _editable(node)
    geom = node.find("p:spPr/a:prstGeom", N)
    xf = node.find("p:spPr/a:xfrm", N)
    if (
        geom is None
        or geom.get("prst") not in ("line", "straightConnector1", "bentConnector3")
        or xf is None
        or int(xf.get("rot", "0"))
        or node.xpath(
            ".//a:sp3d|.//a:scene3d|.//*[@noConnect='1' or @noConnect='true']",
            namespaces=N,
        )
    ):
        raise ValueError("Select a straight or elbow 2D connector")
    return xf


def _endpoint(row, shape, index, delta=(0, 0)):
    from native_connections import _site

    xf = shape.find("p:spPr/a:xfrm", N)
    if row["type"] != "sp" or not row["bounds_emu"] or xf is None:
        raise ValueError("Select a 2D shape with explicit bounds")
    if shape.find("p:nvSpPr/p:nvPr/p:ph", N) is not None:
        raise ValueError("Select an explicit endpoint shape without a placeholder")
    x, y, width, height = row["bounds_emu"]
    angle = int(xf.get("rot", "0")) / 60000
    proxy = SimpleNamespace(
        _element=shape,
        left=x + delta[0],
        top=y + delta[1],
        width=width,
        height=height,
        rotation=angle,
    )
    return _site(proxy, index, parent_local=True)


def _connector_box(points):
    (x, y), (u, v) = points
    if (x, y) == (u, v):
        raise ValueError("Connector endpoints coincide")
    if max(abs(x), abs(y), abs(u), abs(v), abs(u - x), abs(v - y)) > MAX_COORDINATE:
        raise ValueError("Connector exceeds DrawingML coordinate limits")
    return [min(x, u), min(y, v), abs(u - x), abs(v - y)]


def _set_endpoints(xf, points):
    (x, y), (u, v) = points
    _set_box(xf, _connector_box(points))
    xf.set("flipH", "1" if u < x else "0")
    xf.set("flipV", "1" if v < y else "0")


def _reconnect(node, rows, slide, spec):
    if (
        not isinstance(spec, dict)
        or set(spec) != {"start", "end"}
        or node.tag != P + "cxnSp"
    ):
        raise ValueError("Choose a native connector and two attachment sites")
    xf = _connector_transform(node)
    props = node.find("p:nvCxnSpPr/p:cNvCxnSpPr", N)
    points = []
    for i, (key, tag) in enumerate([("start", "stCxn"), ("end", "endCxn")]):
        request = spec[key]
        if not isinstance(request, dict) or "site" not in request:
            raise ValueError("Supply a selector with a zero-based site")
        index = request["site"]
        target, shape = _target(
            rows, {k: v for k, v in request.items() if k != "site"}, slide
        )
        points.append(_endpoint(target, shape, index))
        ref = props.find(A + tag)
        if ref is None:
            ref = E.Element(A + tag)
            prior = props.find(A + "cxnSpLocks")
            props.insert(i + int(prior is not None), ref)
        ref.set("id", str(target["shape_id"]))
        ref.set("idx", str(index))
    _set_endpoints(xf, points)
    return {"endpoints_emu": points}


def _flipped(transform, axis):
    return transform.get("flip" + axis) in {"1", "true"}


def _group_delta(node, xy):
    """Undo the ancestor groups' linear maps on a displacement vector."""
    dx, dy = xy
    groups = list(node.iterancestors(P + "grpSp"))
    for group in reversed(groups):
        properties = group.find("p:grpSpPr", N)
        if properties is None or properties.find("a:scene3d", N) is not None:
            raise ValueError("Connected movement requires 2D group transforms")
        if group.xpath(
            "./p:nvGrpSpPr/p:cNvGrpSpPr/a:grpSpLocks[@noMove='1' or @noMove='true']",
            namespaces=N,
        ):
            raise ValueError("Connected movement requires unlocked groups")
        xf = properties.find("a:xfrm", N)
        outer = xf.find("a:ext", N) if xf is not None else None
        inner = xf.find("a:chExt", N) if xf is not None else None
        if outer is None or inner is None:
            raise ValueError("Connected movement requires explicit group coordinates")
        ow, oh, iw, ih = (
            int(entry.get(axis, 0)) for entry in (outer, inner) for axis in ("cx", "cy")
        )
        if min(ow, oh, iw, ih) <= 0 or max(ow, oh, iw, ih) > MAX_COORDINATE:
            raise ValueError("Connected movement requires valid group extents")
        angle = radians(int(xf.get("rot", "0")) / 60000)
        dx, dy = dx * cos(angle) + dy * sin(angle), -dx * sin(angle) + dy * cos(angle)
        dx *= (-1 if _flipped(xf, "H") else 1) * iw / ow
        dy *= (-1 if _flipped(xf, "V") else 1) * ih / oh
    if not all(isfinite(n) and abs(n) <= MAX_COORDINATE for n in (dx, dy)):
        raise ValueError("Local movement exceeds DrawingML coordinate limits")
    return round(dx), round(dy)


def _read_endpoints(xf):
    off, ext = xf.find(A + "off"), xf.find(A + "ext")
    if off is None or ext is None:
        raise ValueError("Connector needs a native offset and extent")
    x, y = (int(off.get(key)) for key in ("x", "y"))
    width, height = (int(ext.get(key)) for key in ("cx", "cy"))
    dx, dy = width if _flipped(xf, "H") else 0, height if _flipped(xf, "V") else 0
    return [(x + dx, y + dy), (x + width - dx, y + height - dy)]


def move_inset_marker(root, slide, spec):
    """Move only the native sampling marker, preserving the separate zoom window."""
    if not isinstance(spec, dict) or set(spec) != {"marker", "window", "delta_mm"}:
        raise ValueError("Supply marker, window and delta_mm")
    rows = list(_shapes(root))
    marker, _ = _target(rows, spec["marker"], slide)
    window, node = _target(rows, spec["window"], slide)
    if marker["type"] != "sp" or marker.get("geometry") != "ellipse":
        raise ValueError("Select a native ellipse marker, not a picture or OLE frame")
    if (marker["shape_id"] == window["shape_id"] or window["type"] == "cxnSp"
            or not window["bounds_emu"] or any(
                p["shape_id"] == window["shape_id"] for p in marker["parent_path"])):
        raise ValueError("Select a separate magnified window with explicit bounds")
    if marker["parent_path"] == window["parent_path"] and marker["bounds_emu"] and any(
            a >= b for a, b in zip(marker["bounds_emu"][2:], window["bounds_emu"][2:])):
        raise ValueError("Expected the marker to be smaller than the magnified window")
    frozen = E.tostring(node)
    report = move_connected(root, slide, [{"select": spec["marker"], "delta_mm": spec["delta_mm"]}])
    if E.tostring(node) != frozen:
        raise ValueError("Zoom window changed during marker movement")
    report["fields"] = ["move_inset_marker"]
    report["fixed_window"] = {"shape_id": window["shape_id"], "bounds_emu": window["bounds_emu"]}
    report["zoom_data"] = "unchanged; review correspondence to marked region"
    return report


def move_connected(root, slide, specs):
    """Move selected shapes and repair incident connectors in one slide transaction."""
    if not isinstance(specs, list) or not specs:
        raise ValueError("List connected moves with select and delta_mm")
    rows = list(_shapes(root))
    by_id = {row["shape_id"]: (row, node) for row, node in rows}
    if len(by_id) != len(rows):
        raise ValueError("Duplicate shape IDs make connector attachment ambiguous")
    shifted = {}
    moves = []
    for spec in specs:
        if not isinstance(spec, dict) or set(spec) != {"select", "delta_mm"}:
            raise ValueError("Each connected move needs select and delta_mm")
        row, node = _target(rows, spec["select"], slide)
        _editable(node)
        shape_id = row["shape_id"]
        if shape_id in shifted:
            raise ValueError("Select each moved shape once")
        xf = node.find("p:spPr/a:xfrm", N)
        if row["type"] != "sp" or not row["bounds_emu"] or xf is None:
            raise ValueError(
                "Connected movement requires native shapes with explicit bounds"
            )
        if (
            node.find("p:spPr/a:scene3d", N) is not None
            or node.find("p:spPr/a:sp3d", N) is not None
        ):
            raise ValueError("Connected movement supports 2D shapes")
        user_delta = spec["delta_mm"]
        if (
            not isinstance(user_delta, list)
            or len(user_delta) != 2
            or any(
                type(value) not in (int, float)
                or not -MAX_COORDINATE / EMU <= value <= MAX_COORDINATE / EMU
                for value in user_delta
            )
        ):
            raise ValueError(
                "delta_mm needs two slide-plane offsets within DrawingML limits"
            )
        x, y, width, height = row["bounds_emu"]
        delta = _group_delta(node, tuple(n * EMU for n in user_delta))
        if delta == (0, 0):
            raise ValueError("Connected movement must change the native position")
        nx, ny = x + delta[0], y + delta[1]
        if max(abs(nx), abs(ny), abs(nx + width), abs(ny + height)) > MAX_COORDINATE:
            raise ValueError("Moved shape exceeds DrawingML coordinate limits")
        shifted[shape_id] = delta
        moves.append(
            {
                "shape_id": shape_id,
                "name": row["name"],
                "delta_mm": user_delta,
                "delta_parent_emu": list(delta),
                "before_emu": row["bounds_emu"],
                "after_emu": [nx, ny, width, height],
            }
        )

    plans = []
    known_connectors = {n for r, n in rows if r["type"] == "cxnSp"}
    affected = set()
    for ref in root.iter(A + "stCxn", A + "endCxn"):
        try:
            shape_id = int(ref.get("id", ""))
        except ValueError:
            continue
        if shape_id not in shifted:
            continue
        connector = next(ref.iterancestors(P + "cxnSp"), None)
        if connector not in known_connectors or ref.getparent() is not connector.find(
            "p:nvCxnSpPr/p:cNvCxnSpPr", N
        ):
            raise ValueError("An affected connector has no editable native identity")
        affected.add(connector)
    edited_ids = {
        str(row["shape_id"])
        for row, node in rows
        if row["shape_id"] in shifted or node in affected
    }
    if any(
        target.get("spid") in edited_ids
        for target in root.findall(".//p:animMotion//p:spTgt", N)
    ):
        raise ValueError(
            "Connected movement requires a separate edit for existing motion paths"
        )
    for row, node in rows:
        if node not in affected:
            continue
        try:
            xf = _connector_transform(node)
            previous = _read_endpoints(xf)
            points = previous[:]
            attachments = []
            for index, tag in enumerate(("stCxn", "endCxn")):
                refs = node.findall("p:nvCxnSpPr/p:cNvCxnSpPr/a:" + tag, N)
                if not refs:
                    attachments.append(None)
                    continue
                if len(refs) != 1:
                    raise ValueError("Ambiguous connector endpoint")
                ref = refs[0]
                shape_id, site = int(ref.get("id", "-1")), int(ref.get("idx", "-1"))
                if shape_id not in by_id:
                    raise ValueError("Dangling connector endpoint")
                target, shape = by_id[shape_id]
                if shape.getparent() is not node.getparent():
                    raise ValueError(
                        "Connector and endpoints must share the same parent"
                    )
                points[index] = _endpoint(
                    target, shape, site, shifted.get(shape_id, (0, 0))
                )
                attachments.append({"shape_id": shape_id, "site": site})
            _connector_box(points)
        except ValueError as error:
            raise ValueError(f"{row['name']}: {error}") from error
        plans.append(
            (
                xf,
                points,
                {
                    "shape_id": row["shape_id"],
                    "name": row["name"],
                    "attachments": attachments,
                    "before_emu": previous,
                    "after_emu": points,
                },
            )
        )

    for move in moves:
        _, node = by_id[move["shape_id"]]
        _set_box(node.find("p:spPr/a:xfrm", N), move["after_emu"])
    for xf, points, _ in plans:
        _set_endpoints(xf, points)
    return {
        "slide": slide,
        "fields": ["move_connected"],
        "moves": moves,
        "connectors": [report for _, _, report in plans],
    }


def _point(node, spec):
    if not isinstance(spec, dict) or set(spec) != {"path", "point", "from", "to"}:
        raise ValueError("Specify one-based path, point and old/new coordinate pairs")
    paths = node.findall("p:spPr/a:custGeom/a:pathLst/a:path", N)

    def select(items, key):
        n = spec[key]
        if type(n) is not int or not 1 <= n <= len(items):
            raise ValueError("Invalid path or point index")
        return items[n - 1]

    path = select(paths, "path")
    pt = select(path.findall("*/a:pt", N), "point")
    for pair in (spec["from"], spec["to"]):
        if (
            not isinstance(pair, list)
            or len(pair) != 2
            or not all(type(v) is int and abs(v) <= 2147483647 for v in pair)
        ):
            raise ValueError("Use integer coordinates in native path units")
    if [pt.get(k) for k in ("x", "y")] != list(map(str, spec["from"])):
        raise ValueError("Path point changed or uses a geometry guide")
    for k, v in zip(("x", "y"), spec["to"], strict=True):
        pt.set(k, str(v))
    return {"point": spec}


def _merge(root, node, row, rows, slide, spec):
    from path_regions import region_boolean, prepare_native
    from planar_geometry import PolygonRegion

    if not isinstance(spec, dict) or set(spec) != {"with", "operation"}:
        raise ValueError("Supply a second rectangle and an operation")
    other, second = _target(rows, spec["with"], slide)
    if node is second:
        raise ValueError("Choose two distinct rectangles")
    _check_group_members(root, [node, second])

    def rectangle(info, obj):
        _editable(obj)
        xf = obj.find("p:spPr/a:xfrm", N)
        geom = obj.find("p:spPr/a:prstGeom", N)
        if (
            obj.tag != P + "sp"
            or geom is None
            or geom.get("prst") != "rect"
            or not info["bounds_emu"]
            or info["text"]
            or info["metadata"]
            or info["alt_text"]
            or obj.xpath(
                ".//a:hlinkClick|.//a:hlinkMouseOver|.//a:sp3d|.//a:scene3d|.//a:fld",
                namespaces=N,
            )
            or any(
                xf.get(k, "0") not in ("0", "false") for k in ("rot", "flipH", "flipV")
            )
        ):
            raise ValueError(
                "Merge only plain unrotated rectangles without content or semantic bindings"
            )
        x, y, w, h = [n / 10160 for n in info["bounds_emu"]]
        return PolygonRegion(((x, y), (x + w, y), (x + w, y + h), (x, y + h)))

    result = prepare_native(
        region_boolean(
            spec["operation"], rectangle(row, node), rectangle(other, second)
        )
    )
    if not result.bounds:
        raise ValueError("The result is empty")
    left, top, right, bottom = result.bounds
    w, h = right - left, bottom - top
    geom = E.Element(A + "custGeom")
    for tag in ("avLst", "gdLst", "ahLst", "cxnLst"):
        E.SubElement(geom, A + tag)
    E.SubElement(geom, A + "rect", l="l", t="t", r="r", b="b")
    path = E.SubElement(
        E.SubElement(geom, A + "pathLst"),
        A + "path",
        w=str(round(w * 1000)),
        h=str(round(h * 1000)),
    )
    for cmd, *args in result.commands:
        step = E.SubElement(path, A + {"M": "moveTo", "L": "lnTo", "Z": "close"}[cmd])
        if args:
            E.SubElement(
                step,
                A + "pt",
                x=str(round((args[0] - left) * 1000)),
                y=str(round((args[1] - top) * 1000)),
            )
    props = node.find(P + "spPr")
    props.replace(props.find(A + "prstGeom"), geom)
    _set_box(props.find(A + "xfrm"), [a * 10160 for a in (left, top, w, h)])
    second.getparent().remove(second)
    return {"consumed_id": other["shape_id"], "operation": spec["operation"]}


def _inset(root, node, row, spec, size):
    if (
        not isinstance(spec, dict)
        or set(spec) != {"name", "roi", "box_mm"}
        or node.tag != P + "pic"
    ):
        raise ValueError("Select an embedded picture and give name, roi and box_mm")
    name = spec["name"]
    if (
        not isinstance(name, str)
        or not name.strip()
        or any(ord(c) < 32 for c in name)
        or any(r["name"] == name for r, _ in _shapes(root))
    ):
        raise ValueError("Choose a distinct inset name")

    def rect(key, unit, limit):
        coords = spec[key]
        if not isinstance(coords, list) or len(coords) != 4:
            raise ValueError("Use x,y,width,height")
        box = [round(unit * _number(n, key)) for n in coords]
        if (
            min(box) < 0
            or min(box[2:]) <= 0
            or any(box[i] + box[i + 2] > limit[i] for i in (0, 1))
        ):
            raise ValueError("Invalid inset bounds")
        return box

    l, t, w, h = rect("roi", 100000, [100000] * 2)
    slot = rect("box_mm", EMU, size)
    clone = deepcopy(node)
    xf = clone.find("p:spPr/a:xfrm", N)
    fill = clone.find(P + "blipFill")
    blip = fill.find(A + "blip")
    crop = fill.find(A + "srcRect")
    stretch = fill.find(A + "stretch")
    if (
        row["metadata"]
        or not row["bounds_emu"]
        or blip is None
        or xf is None
        or not blip.get(R + "embed")
        or blip.get(R + "link")
        or stretch is None
        or any(child.attrib for child in stretch)
        or any(xf.get(k, "0") not in ("0", "false") for k in ("rot", "flipH", "flipV"))
        or (crop is not None and crop.attrib)
        or clone.xpath(
            ".//a:hlinkClick|.//a:hlinkMouseOver|.//a:videoFile|.//a:audioFile|.//*[@noCrop='1' or @noCrop='true']",
            namespaces=N,
        )
    ):
        raise ValueError(
            "Choose an uncropped, unlinked image without semantic bindings"
        )
    if crop is None:
        crop = E.Element(A + "srcRect")
        stretch.addprevious(crop)
    crop.attrib.update(
        {
            k: str(v)
            for k, v in zip("ltrb", (l, t, 100000 - l - w, 100000 - t - h), strict=True)
        }
    )
    identity = _identity(clone)
    new_id = max(int(n.get("id")) for n in root.iter(P + "cNvPr")) + 1
    identity.set("id", str(new_id))
    identity.set("name", name)
    identity.set("descr", name)
    for ext in identity.findall(A + "extLst"):
        identity.remove(ext)
    box = contain((row["bounds_emu"][2] * w, row["bounds_emu"][3] * h), slot)
    _set_box(xf, box)
    node.addnext(clone)
    return {"inset_id": new_id, "box_emu": list(map(round, box)), "roi": spec["roi"]}


def geometry(root, slide, row, node, key, spec, size):
    _editable(node)
    if key == "path_point":
        return _point(node, spec)
    if row["parent_path"]:
        raise ValueError("Use a top-level object")
    if key == "inset":
        return _inset(root, node, row, spec, size)
    rows = [pair for pair in _shapes(root) if not pair[0]["parent_path"]]
    if key == "merge":
        return _merge(root, node, row, rows, slide, spec)
    return _reconnect(node, rows, slide, spec)
