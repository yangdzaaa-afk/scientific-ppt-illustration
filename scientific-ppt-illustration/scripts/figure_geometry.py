# SPDX-License-Identifier: MIT
"""Local native edits for apparatus drawings, reaction arrows and image insets."""

from copy import deepcopy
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


def _reconnect(node, rows, slide, spec):
    from native_connections import _site

    if (
        not isinstance(spec, dict)
        or set(spec) != {"start", "end"}
        or node.tag != P + "cxnSp"
    ):
        raise ValueError("Choose a native connector and two attachment sites")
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
        if target["type"] != "sp" or not target["bounds_emu"]:
            raise ValueError("Select a 2D shape with explicit bounds")
        x, y, w, h = target["bounds_emu"]
        angle = int(shape.find("p:spPr/a:xfrm", N).get("rot", "0")) / 60000
        points.append(
            _site(
                SimpleNamespace(
                    _element=shape, left=x, top=y, width=w, height=h, rotation=angle
                ),
                index,
            )
        )
        ref = props.find(A + tag)
        if ref is None:
            ref = E.Element(A + tag)
            prior = props.find(A + "cxnSpLocks")
            props.insert(i + int(prior is not None), ref)
        ref.set("id", str(target["shape_id"]))
        ref.set("idx", str(index))
    (x, y), (u, v) = points
    if points[0] == points[1]:
        raise ValueError("Connector endpoints coincide")
    _set_box(xf, [min(x, u), min(y, v), abs(u - x), abs(v - y)])
    xf.set("flipH", "1" if u < x else "0")
    xf.set("flipV", "1" if v < y else "0")
    return {"endpoints_emu": points}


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
