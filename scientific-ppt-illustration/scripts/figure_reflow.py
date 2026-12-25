# SPDX-License-Identifier: MIT
"""Repack selected scientific panels in place on an existing slide XML tree."""

import re
from math import isfinite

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


def _typeface(props, family):
    """Set only the Latin typeface so sizes, baselines and colours stay intact."""
    latin = props.find(A + "latin")
    if latin is None:
        latin = etree.Element(A + "latin")
        following = props.xpath(
            "./a:ea|./a:cs|./a:sym|./a:hlinkClick|./a:hlinkMouseOver|./a:extLst",
            namespaces=N,
        )
        props.insert(props.index(following[0]) if following else len(props), latin)
    latin.set("typeface", family)


def _text_runs(node):
    """Yield every editable text run or field inside a shape, group or table cell."""
    for body in node.iter(P + "txBody"):
        for run in body.iter(A + "r", A + "fld"):
            if run.findtext(A + "t", "").strip():
                yield run


def _unify_font(node, family):
    """Apply one Latin family to all existing text runs without touching geometry."""
    count = 0
    for run in _text_runs(node):
        props = run.find(A + "rPr")
        if props is None:
            props = etree.Element(A + "rPr")
            run.insert(0, props)
        _typeface(props, family)
        count += 1
    return count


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
        "compact_native",
    }
    if (
        not isinstance(spec, dict)
        or spec.keys() - allowed
        or type(spec.get("break_before", False)) is not bool
        or type(spec.get("compact_native", False)) is not bool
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
    if spec.get("compact_native"):
        from publication_layout import compact_group

        if len(members) != 1 or not members[0][0]["group"]:
            raise ValueError("compact_native requires one standalone native group")
        row, group = members[0]
        box = compact_group(group, row["bounds_emu"])
        if box is not None:
            members[0] = (
                dict(row, original_bounds=row["bounds_emu"], bounds_emu=box),
                group,
            )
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


def _block(spec, rows, slide, root, used):
    if not isinstance(spec, dict) or "nested" not in spec:
        return _panel(spec, rows, slide, root, used)
    nested = spec["nested"]
    span = spec.get("span", 1)
    if (
        spec.keys() - {"nested", "columns", "column_weights", "span", "break_before"}
        or not isinstance(nested, list)
        or not nested
        or type(span) is not int
        or not 1 <= span <= 100
        or type(spec.get("break_before", False)) is not bool
    ):
        raise ValueError("Invalid nested panel block")
    items = [_panel(child, rows, slide, root, used) for child in nested]
    weights = spec.get("column_weights")
    count = spec.get("columns", len(weights) if isinstance(weights, list) else 1)
    if type(count) is not int or not max(c["span"] for c in items) <= count <= 100:
        raise ValueError("Choose a nested column count covering all spans")
    return {
        "nested": items,
        "columns": count,
        "weights": _weights(weights, count),
        "label": any(child["label"] for child in items),
        "span": span,
        "break_before": spec.get("break_before", False),
    }


def _grid(items, columns, weights, region, gap, label_height):
    from publication_layout import grid_items

    rows = pack(grid_items(items, columns), columns)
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
            if "nested" in item:
                nested = _grid(
                    item["nested"],
                    item["columns"],
                    item["weights"],
                    [left, top, w, row_height],
                    gap,
                    label_height,
                )
                if nested is None:
                    return None
                slots.extend(nested[2])
                scales.extend(
                    placed[2] / child["box"][2]
                    for child, (placed, _) in zip(
                        item["nested"], nested[2], strict=True
                    )
                )
                continue
            body = [left, top + label_height, w, row_height - label_height]
            placed = contain(item["box"][2:], body)
            if placed[3] + 0.5 < item.get("min_height", 0):
                return None
            scales.append(placed[2] / item["box"][2])
            slots.append((placed, [left, top, w, label_height]))
    # Prefer the largest worst-case scale so one wide plot cannot starve its peers.
    return (min(scales), sum(scales)), columns, slots


def _flow(items, region, gap, label_height, spec):
    from statistics import median

    from panel_flow import balanced

    if spec.get("column_weights") is not None:
        raise ValueError(
            "Use column_weights with grid flow, or let balanced flow set widths"
        )
    ratios = []
    for item in items:
        if "nested" not in item:
            ratios.append(item["box"][2] / item["box"][3])
            continue
        # Estimate the block's aspect, then use the existing nested grid inside it.
        rows = pack(item["nested"], item["columns"])
        weights = item["weights"]
        unit = median(
            child["box"][2] / child["box"][3] / sum(weights[col : col + span])
            for row in rows
            for col, span, child in row
        )
        ratio = sum(weights) * unit / len(rows)
        ratios.append(ratio)
        # Reserve both dimensions for the labels and any constrained inner plots.
        inner_label = label_height if item["label"] else 0
        inner_height = max(child.get("min_height", 0) for child in item["nested"])
        inner_unit = max(
            (
                child.get("min_height", 0) * child["box"][2] / child["box"][3]
                - (span - 1) * gap
            )
            / sum(weights[col : col + span])
            for row in rows
            for col, span, child in row
        )
        item["min_height"] = max(
            (len(rows) - 1) * (gap + inner_label) + len(rows) * inner_height,
            ((len(weights) - 1) * gap + sum(weights) * max(0, inner_unit)) / ratio,
        )
    row_gap = (
        _number(spec["row_gap_mm"], "row_gap_mm") * EMU if "row_gap_mm" in spec else gap
    )
    counts, boxes = balanced(
        [dict(item, aspect=aspect) for item, aspect in zip(items, ratios, strict=True)],
        region,
        gap,
        row_gap,
        label_height,
        spec.get("columns"),
    )
    slots = []
    for item, (body, label) in zip(items, boxes, strict=True):
        if "nested" not in item:
            slots.append((body, label))
            continue
        nested = _grid(
            item["nested"],
            item["columns"],
            item["weights"],
            [body[0], label[1], body[2], body[3] + label[3]],
            gap,
            label_height if item["label"] else 0,
        )
        if not nested:
            raise ValueError("No room for labels inside the nested block")
        slots.extend(nested[2])
    return max(counts), slots, counts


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
    if spec.get("flow") == "balanced":
        return _flow(items, region, gap, label_height, spec)
    if spec.get("flow", "grid") != "grid" or "row_gap_mm" in spec:
        raise ValueError(
            "Use grid or balanced flow. row_gap_mm requires balanced flow."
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
        raise ValueError("No space for the specified gaps and labels or tick size")
    return best[1], best[2], None


def _position(row, node, box, placed):
    source = row["bounds_emu"]
    factor = placed[2] / box[2]
    bounds = [round(placed[i] + (source[i] - box[i]) * factor) for i in (0, 1)]
    bounds.extend(round(n * factor) for n in source[2:])
    # Repeating a layout can flip a half-EMU tie after rounding the first size.
    if all(
        abs(before - after) <= 1 for before, after in zip(source, bounds, strict=True)
    ):
        bounds, factor = list(source), 1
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
        "before_emu": row.get("original_bounds", source),
        **({"compact_bounds_emu": source} if "original_bounds" in row else {}),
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
    family = spec.get("font") or spec.get("text_font")
    if "label_pt" in spec or family:
        for run in node.iter(A + "r", A + "fld"):
            props = run.find(A + "rPr")
            if props is None:
                props = etree.Element(A + "rPr")
                run.insert(0, props)
            if "label_pt" in spec:
                props.set("sz", str(round(spec["label_pt"] * 100)))
            if family:
                _typeface(props, family)
    _set_box(_transform(node), slot)
    report = {
        "name": row["name"],
        "shape_id": row["shape_id"],
        "previous_mark": original,
        "mark": mark,
    }
    if family:
        report["font"] = family
    if "label_pt" in spec:
        report["label_pt"] = spec["label_pt"]
    return report


def _origin_text(items, package, threshold):
    """Estimate final numeric type from the attached EMF without opening any OLE."""
    import posixpath

    from office_output import xml
    from origin_emf import tick_scale

    part, members = package
    folder, name = posixpath.split(part)
    path = posixpath.join(folder, "_rels", name + ".rels")
    if path not in members:
        return
    media = {
        link.get("Id"): posixpath.normpath(
            posixpath.join(folder, link.get("Target"))
        ).lstrip("/")
        for link in xml(members[path])
        if link.get("TargetMode") != "External"
        and link.get("Type", "").endswith("/image")
    }
    cache = {}
    for item in items:
        for row, node in item["members"]:
            if node.tag != P + "graphicFrame" or not any(
                obj.get("progId", "").lower().startswith("origin")
                for obj in node.iter(P + "oleObj")
            ):
                continue
            refs = {media.get(img.get(R + "embed")) for img in node.iter(A + "blip")}
            target = next(iter(refs)) if len(refs) == 1 else None
            if target not in cache:
                cache[target] = tick_scale(members.get(target, b""))
            scale = cache[target]
            item.setdefault("ticks", {})[row["shape_id"]] = scale
            if scale and threshold:
                minimum = threshold / scale["pt_per_mm"] * EMU
                item["min_height"] = max(
                    item.get("min_height", 0),
                    minimum * item["box"][3] / row["bounds_emu"][3],
                )


def _overlaps(moving, fixed):
    """Report fixed/moved collisions and cross-panel overlaps among moved objects.

    Members of one panel (artwork plus its inset, scale bar or key) are placed as a
    unit and may legitimately overlap. Any overlap between different panels, or
    between a label and another panel's objects, is reported for review only.
    """
    collisions = []
    for name, (x, y, right, bottom) in fixed:
        for item in moving:
            u, v, u_right, v_bottom = item["box"]
            if min(right, u_right) > max(x, u) and min(bottom, v_bottom) > max(y, v):
                collisions.append({"fixed": name, "moved": item["name"]})
    for position, first in enumerate(moving):
        for second in moving[position + 1 :]:
            if first["panel"] == second["panel"]:
                continue
            overlap_x = min(first["box"][2], second["box"][2]) - max(
                first["box"][0], second["box"][0]
            )
            overlap_y = min(first["box"][3], second["box"][3]) - max(
                first["box"][1], second["box"][1]
            )
            if overlap_x > 0 and overlap_y > 0:
                collisions.append(
                    {
                        "first": first["name"],
                        "second": second["name"],
                        "kind": "moved_overlap",
                        "area_mm2": round(overlap_x * overlap_y / EMU / EMU, 2),
                    }
                )
    return collisions


def _minimum_multiline_height_mm(node, label_pt):
    """Reserve explicit lines before placing artwork. Automatic wrapping and
    host font substitution still require a final native visual check.
    """
    body=node.find(P+"txBody")
    if body is None:
        return 0
    paragraphs=list(body.iterfind(A+"p"))
    counts=[1+len(list(par.iterfind(A+"br"))) for par in paragraphs]
    if sum(counts)<2:
        return 0
    props=body.find(A+"bodyPr")
    margins=sum(int(props.get(k,45720)) if props is not None else 45720 for k in ("tIns","bIns"))/EMU
    total=margins
    for par,lines in zip(paragraphs,counts):
        sizes=[float(x.get("sz"))/100 for x in par.iter() if x.get("sz") is not None]
        if not sizes and label_pt is None:
            raise ValueError("Specify label_pt for a multiline panel title whose font size is inherited")
        size=label_pt if label_pt is not None else max(sizes)
        line_pt=1.2*size
        pp=par.find(A+"pPr")
        extras=0.
        if pp is not None:
            for key in ("lnSpc","spcBef","spcAft"):
                spacing=pp.find(A+key)
                if spacing is not None and len(spacing):
                    row=spacing[0]
                    value=int(row.get("val"))
                    pts=value/100 if row.tag==A+"spcPts" else line_pt*value/100000
                    if key=="lnSpc":
                        line_pt=max(line_pt,pts)
                    else:
                        extras+=pts
        total+=(lines*line_pt+extras)*25.4/72
    # Font ascent/descent rounding varies slightly when hosts export to PDF.
    return total + 0.5


def reflow(root, slide, size, spec, *, package=None):
    allowed = {
        "panels",
        "region_mm",
        "gap_mm",
        "flow",
        "row_gap_mm",
        "columns",
        "column_weights",
        "relabel",
        "label_pt",
        "font",
        "label_height_mm",
        "min_tick_pt",
        "min_native_pt",
        "print_width_mm",
        "evidence_layout",
        "text_font",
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
    if "text_font" in spec and (
        not isinstance(spec["text_font"], str) or not spec["text_font"].strip()
    ):
        raise ValueError("Specify one Latin font family for panel text")
    working = dict(spec)
    evidence_report = None
    if "evidence_layout" in spec:
        from evidence_layout import plan as plan_evidence

        evidence = spec["evidence_layout"]
        if not isinstance(evidence, dict) or evidence.keys() - {
            "panels",
            "columns",
            "primary",
            "preserve_order",
        }:
            raise ValueError("evidence_layout must be an object")
        descriptors = evidence.get("panels")
        if not isinstance(descriptors, list) or not descriptors:
            raise ValueError("evidence_layout.panels must list panel IDs and roles")
        evidence_report = plan_evidence(
            descriptors,
            columns=evidence.get("columns", spec.get("columns", 2)),
            primary=evidence.get("primary", ()),
            preserve_order=evidence.get("preserve_order", False),
        )
        direct = {
            panel.get("name"): panel
            for panel in spec["panels"]
            if isinstance(panel, dict) and isinstance(panel.get("name"), str)
        }
        if len(direct) != len(spec["panels"]) or set(direct) != {
            row["id"] for row in evidence_report["panels"]
        }:
            raise ValueError("evidence_layout IDs must match direct panel names")
        working["panels"] = [direct[row["id"]] for row in evidence_report["panels"]]
        working["columns"] = evidence_report["columns"]
        if working.get("flow", "grid") == "grid":
            working.setdefault("column_weights", evidence_report["column_weights"])
    rows = [(r, n) for r, n in _shapes(root) if not r["parent_path"]]
    used = set()
    blocks = [_block(panel, rows, slide, root, used) for panel in working["panels"]]
    items = [item for block in blocks for item in block.get("nested", [block])]
    if spec.get("relabel") and any(not item["label"] for item in items):
        raise ValueError("Every renumbered panel needs its own label")
    from publication_layout import bind_evidence, choose, measure, projected

    if evidence_report is not None:
        bind_evidence(items, evidence_report)
    paper = _number(spec.get("print_width_mm", size[0] / EMU), "print_width_mm", 0.001)
    print_scale = paper * EMU / size[0]
    minimum = _number(spec.get("min_native_pt", 0), "min_native_pt")
    measure(items, print_scale, minimum, spec.get("label_pt"))
    threshold = _number(spec.get("min_tick_pt", 0), "min_tick_pt") / print_scale
    if package and any(
        node.tag == P + "graphicFrame" for item in items for _, node in item["members"]
    ):
        _origin_text(items, package, threshold)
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
    fixed_boxes = []
    for row, obj in rows:
        if obj not in used and row["bounds_emu"]:
            x, y, w, h = row["bounds_emu"]
            if not (x <= 0 and y <= 0 and x + w >= size[0] and y + h >= size[1]):
                fixed_boxes.append(row["bounds_emu"])
    configured_height = _number(spec.get("label_height_mm", 4.5), "label_height_mm", 0.1)
    required_height = max((_minimum_multiline_height_mm(item["label"][1], spec.get("label_pt"))
                           for item in items if item["label"]), default=0)
    if required_height > configured_height:
        working["label_height_mm"] = required_height
    columns, slots, counts, ranking = choose(
        blocks, items, size, working, fixed_boxes, print_scale, _layout
    )
    results = []
    font_runs = 0
    for index, (item, (placed, slot)) in enumerate(zip(items, slots, strict=True)):
        changes = [_position(r, n, item["box"], placed) for r, n in item["members"]]
        for change in changes:
            if change["shape_id"] in item.get("ticks", {}):
                scale = item["ticks"][change["shape_id"]]
                change["estimated_tick_pt"] = (
                    round(
                        scale["pt_per_mm"] * change["after_emu"][3] / EMU * print_scale,
                        2,
                    )
                    if scale
                    else None
                )
        result = {"name": changes[0]["name"], "members": changes, "span": item["span"]}
        estimate = projected(item, placed, print_scale)
        if estimate:
            result["print_estimate"] = estimate
        if "text_font" in spec:
            for _, node in item["members"]:
                font_runs += _unify_font(node, spec["text_font"])
        if item["label"]:
            result["label"] = _label(*item["label"], slot, index, spec)
            if "text_font" in spec and not spec.get("font"):
                font_runs += sum(1 for _ in _text_runs(item["label"][1]))
        results.append(result)
    owner_of = {}
    for index, item in enumerate(items):
        for _, node in item["members"]:
            owner_of[node] = index
        if item["label"]:
            owner_of[item["label"][1]] = index
    moving_boxes = []
    for moving, moved in rows:
        if moved in used:
            xf = _transform(moved)
            off, ext = xf.find(A + "off"), xf.find(A + "ext")
            u, v = int(off.get("x")), int(off.get("y"))
            moving_boxes.append(
                {
                    "name": moving["name"],
                    "panel": owner_of.get(moved),
                    "box": (u, v, u + int(ext.get("cx")), v + int(ext.get("cy"))),
                }
            )
    fixed_rects = []
    for fixed, obj in rows:
        if obj in used or not fixed["bounds_emu"]:
            continue
        x, y, w, h = fixed["bounds_emu"]
        if x <= 0 and y <= 0 and x + w >= size[0] and y + h >= size[1]:
            continue
        fixed_rects.append((fixed["name"], (x, y, x + w, y + h)))
    collisions = _overlaps(moving_boxes, fixed_rects)
    warnings = []
    if required_height > configured_height:
        warnings.append(f"Multiline label exceeds label_height_mm {configured_height:g}; "
                        f"reserved {required_height:.2f} mm for its explicit lines and margins")
    elif "label_pt" in spec and any(item["label"] for item in items):
        header_mm = spec.get("label_height_mm", 4.5)
        line_mm = spec["label_pt"] * 1.2 * 25.4 / 72
        if line_mm > header_mm:
            warnings.append(
                f"label_pt {spec['label_pt']:g} needs about {line_mm:.1f} mm of line height, "
                f"more than label_height_mm {header_mm:g}; raise label_height_mm to avoid crowding"
            )
    result = {
        "slide": slide,
        "fields": ["reflow"],
        "columns": columns,
        "panels": results,
    }
    if "text_font" in spec:
        result["text_font"] = {"font": spec["text_font"], "runs": font_runs}
    if required_height > configured_height:
        result["reserved_label_height_mm"] = required_height
    if warnings:
        result["warnings"] = warnings
    if counts:
        result.update(flow="balanced", row_counts=counts)
    if ranking:
        result.update(flow="publication", publication=ranking)
    if evidence_report is not None:
        # Report actual row/column assignments after spans and row breaks.
        row_number, col, last_top = 0, 0, None
        for descriptor, item, (_, header) in zip(
            evidence_report["panels"], items, slots, strict=True
        ):
            if round(header[1]) != last_top:
                row_number, col, last_top = row_number + 1, 0, round(header[1])
            descriptor.update(row=row_number, column=col + 1)
            col += item["span"]
        result["evidence_layout"] = evidence_report
    if collisions:
        result["possible_overlaps"] = collisions
    return result
