# SPDX-License-Identifier: MIT
"""Repack selected scientific panels in place on an existing slide XML tree."""

from math import isfinite
import re

from lxml import etree

from edit_native import N, _select, _shapes
from figure_panels import EMU, _scale_text_and_strokes, _set_box, contain, position_ole
from origin_layout import pack
from origin_package import A, P, R


def _number(value, field, lower=0):
    if type(value) not in (int, float) or not isfinite(value) or value < lower:
        raise ValueError(f"Invalid {field}")
    return value


def _weights(values, count):
    if values is None:
        return [1] * count
    if not isinstance(values, list) or len(values) != count:
        raise ValueError("Provide one weight per column")
    return [_number(value, "column weight", 0.0001) for value in values]


def _transform(node):
    if node.tag == P + "graphicFrame":
        return node.find(P + "xfrm")
    props = "grpSpPr" if node.tag == P + "grpSp" else "spPr"
    return node.find(P + props + "/" + A + "xfrm")


def _validate_member(row, node, root):
    box = row["bounds_emu"]
    if (
        not box
        or min(box[2:]) <= 0
        or int(_transform(node).get("rot", 0)) % 21600000
        or node.xpath(
            ".//p:ph | .//*[@noMove='1' or @noResize='1' or @noMove='true' or @noResize='true']",
            namespaces=N,
        )
    ):
        raise ValueError(
            f"{row['name']}: select an unlocked, unrotated panel with explicit bounds"
        )
    if node.tag == P + "graphicFrame":
        objects = list(node.iter(P + "oleObj"))
        if not objects or any(
            not obj.get("progId", "").lower().startswith(("origin", "chemdraw"))
            or obj.find(P + "embed") is None
            or not obj.get(R + "id")
            for obj in objects
        ):
            raise ValueError("Select embedded Origin or ChemDraw frames")
    elif (
        node.tag not in {P + "grpSp", P + "sp", P + "pic", P + "cxnSp"}
        or node.find(".//" + P + "graphicFrame") is not None
    ):
        raise ValueError(
            "Use native artwork, pictures or separate top-level OLE frames"
        )
    ids = {n.get("id") for n in node.iter(P + "cNvPr")}
    if any(n.get("spid") in ids for n in root.iter() if "spid" in n.attrib):
        raise ValueError("An animated panel requires a separate motion revision")


def _panel(spec, rows, slide, root, used):
    allowed = {
        "name",
        "shape_id",
        "semantic_id",
        "metadata",
        "label",
        "also",
        "span",
        "break_before",
    }
    if (
        not isinstance(spec, dict)
        or spec.keys() - allowed
        or type(spec.get("break_before", False)) is not bool
    ):
        raise ValueError(
            "Each panel needs a selector and optional label, also, span or break_before"
        )

    def select(selector):
        row, node = _select(rows, selector, slide)
        if node in used:
            raise ValueError(f"{row['name']}: selected more than once")
        used.add(node)
        _validate_member(row, node, root)
        return row, node

    members = [select(spec)]
    also = spec.get("also", [])
    if not isinstance(also, list) or any(not isinstance(n, str) or not n for n in also):
        raise ValueError("also must list companion object names")
    members.extend(select({"name": name}) for name in also)
    label = select({"name": spec["label"]}) if "label" in spec else None
    if label and (label[1].tag != P + "sp" or not label[0]["text"]):
        raise ValueError("Choose a native text shape as the panel label")
    boxes = [row["bounds_emu"] for row, _ in members]
    x, y = min(b[0] for b in boxes), min(b[1] for b in boxes)
    width = max(b[0] + b[2] for b in boxes) - x
    height = max(b[1] + b[3] for b in boxes) - y
    span = spec.get("span", 1)
    if type(span) is not int or not 1 <= span <= 100:
        raise ValueError("Invalid column span")
    return {
        "members": members,
        "box": [x, y, width, height],
        "label": label,
        "span": span,
        "break_before": spec.get("break_before", False),
    }


def _grid(items, columns, weights, region, gap, label_height):
    rows = pack(items, columns)
    x, y, width, height = region
    unit = (width - (columns - 1) * gap) / sum(weights)
    row_height = (height - (len(rows) - 1) * gap) / len(rows)
    if unit <= 0 or row_height <= label_height:
        return None
    slots, scales = [], []
    for i, row in enumerate(rows):
        for col, span, item in row:
            left = x + sum(weights[:col]) * unit + col * gap
            top = y + i * (row_height + gap)
            w = sum(weights[col : col + span]) * unit + (span - 1) * gap
            body = [left, top + label_height, w, row_height - label_height]
            placed = contain(item["box"][2:], body)
            scales.append(placed[2] / item["box"][2])
            slots.append((placed, [left, top, w, label_height]))
    # Prefer the largest worst-case scale so one wide plot cannot starve its peers.
    return (min(scales), sum(scales)), columns, slots


def _layout(items, size, spec):
    region = spec.get("region_mm", [0, 0, size[0] / EMU, size[1] / EMU])
    if not isinstance(region, list) or len(region) != 4:
        raise ValueError("region_mm requires left, top, width and height")
    region = [round(_number(n, "region_mm") * EMU) for n in region]
    if min(region[2:]) <= 0 or any(region[i] + region[i + 2] > size[i] for i in (0, 1)):
        raise ValueError("Panel region exceeds the slide")
    gap = _number(spec.get("gap_mm", 2), "gap_mm") * EMU
    label_height = 0
    if any(item["label"] for item in items):
        label_height = (
            _number(spec.get("label_height_mm", 4.5), "label_height_mm", 0.1) * EMU
        )
    weights = spec.get("column_weights")
    count = spec.get("columns")
    if count is None and isinstance(weights, list):
        count = len(weights)
    minimum = max(item["span"] for item in items)
    if count is not None:
        if type(count) is not int or not minimum <= count <= 100:
            raise ValueError("Choose 1–100 columns covering the widest span")
        counts = [count]
    else:
        counts = range(minimum, min(100, sum(item["span"] for item in items)) + 1)
    plans = [
        _grid(items, n, _weights(weights, n), region, gap, label_height) for n in counts
    ]
    best = max((plan for plan in plans if plan), key=lambda p: p[0], default=None)
    if not best:
        raise ValueError("No space for the specified gaps and labels")
    return best[1:]


def _position(row, node, box, placed):
    source = row["bounds_emu"]
    factor = placed[2] / box[2]
    bounds = [round(placed[i] + (source[i] - box[i]) * factor) for i in (0, 1)]
    bounds.extend(round(n * factor) for n in source[2:])
    if min(bounds[2:]) <= 0:
        raise ValueError("Panel member collapsed at native precision")
    if node.tag == P + "graphicFrame":
        position_ole(node, bounds)
    else:
        _set_box(_transform(node), bounds)
        if abs(factor - 1) > 1e-9:
            _scale_text_and_strokes(node, factor)
    return {
        "name": row["name"],
        "shape_id": row["shape_id"],
        "type": row["type"],
        "before_emu": source,
        "after_emu": bounds,
    }


def panel_mark(text):
    match = re.match(r"^(?:\(([A-Za-z])\)|([A-Za-z])[.)]?)(?=\s|$)", text or "")
    return (match[1] or match[2]) if match else None


def _label(row, node, slot, index, spec):
    original = panel_mark(row["text"])
    mark = original
    if spec.get("relabel"):
        if not original or index >= 26:
            raise ValueError(
                "Automatic numbering requires single-letter panel prefixes and at most 26 panels"
            )
        mark = chr((65 if original.isupper() else 97) + index)
        if node.find("p:txBody/a:p/a:fld", N) is not None:
            raise ValueError("Cannot renumber a label containing a field")
        offset = row["text"].index(original)
        for run in node.findall("p:txBody/a:p/a:r/a:t", N):
            value = run.text or ""
            if offset < len(value):
                if value[offset] != original:
                    raise ValueError("Unexpected field in the panel label")
                run.text = value[:offset] + mark + value[offset + 1 :]
                break
            offset -= len(value)
        else:
            raise ValueError("Expected an editable panel letter")
    if "label_pt" in spec or "font" in spec:
        for run in node.findall("p:txBody/a:p/a:r", N):
            props = run.find(A + "rPr")
            if props is None:
                props = etree.Element(A + "rPr")
                run.insert(0, props)
            if "label_pt" in spec:
                props.set("sz", str(round(spec["label_pt"] * 100)))
            if "font" in spec:
                latin = props.find(A + "latin")
                if latin is None:
                    latin = etree.Element(A + "latin")
                    following = props.xpath(
                        "./a:ea|./a:cs|./a:sym|./a:hlinkClick|./a:hlinkMouseOver|./a:extLst",
                        namespaces=N,
                    )
                    props.insert(
                        props.index(following[0]) if following else len(props), latin
                    )
                latin.set("typeface", spec["font"])
    _set_box(_transform(node), slot)
    return {
        "name": row["name"],
        "shape_id": row["shape_id"],
        "previous_mark": original,
        "mark": mark,
    }


def reflow(root, slide, size, spec):
    allowed = {
        "panels",
        "region_mm",
        "gap_mm",
        "columns",
        "column_weights",
        "relabel",
        "label_pt",
        "font",
        "label_height_mm",
    }
    if (
        not isinstance(spec, dict)
        or spec.keys() - allowed
        or not isinstance(spec.get("panels"), list)
        or not spec["panels"]
        or type(spec.get("relabel", False)) is not bool
    ):
        raise ValueError("Supply an ordered list of panels for reflow")
    if "label_pt" in spec and _number(spec["label_pt"], "label_pt", 1) > 4000:
        raise ValueError("Label size exceeds PowerPoint limits")
    if "font" in spec and (
        not isinstance(spec["font"], str) or not spec["font"].strip()
    ):
        raise ValueError("Specify a label font family")
    rows = [(r, n) for r, n in _shapes(root) if not r["parent_path"]]
    used = set()
    items = [_panel(panel, rows, slide, root, used) for panel in spec["panels"]]
    if spec.get("relabel") and any(not item["label"] for item in items):
        raise ValueError("Every renumbered panel needs its own label")
    owners = {}
    for i, item in enumerate(items):
        for _, node in item["members"]:
            for identity in node.iter(P + "cNvPr"):
                owners[identity.get("id")] = i
        if item["label"]:
            owners[str(item["label"][0]["shape_id"])] = ("label", i)
    for ref in root.xpath("//a:stCxn|//a:endCxn", namespaces=N):
        identity = ref.getparent().getparent().find(P + "cNvPr")
        if identity is None or owners.get(identity.get("id")) != owners.get(
            ref.get("id")
        ):
            raise ValueError("Connector crosses a reflow boundary")
    columns, slots = _layout(items, size, spec)
    results = []
    for index, (item, (placed, slot)) in enumerate(zip(items, slots, strict=True)):
        changes = [_position(r, n, item["box"], placed) for r, n in item["members"]]
        result = {"name": changes[0]["name"], "members": changes, "span": item["span"]}
        if item["label"]:
            result["label"] = _label(*item["label"], slot, index, spec)
        results.append(result)
    return {"slide": slide, "fields": ["reflow"], "columns": columns, "panels": results}
