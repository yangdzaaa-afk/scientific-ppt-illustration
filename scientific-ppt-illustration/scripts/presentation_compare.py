# SPDX-License-Identifier: MIT
"""Compare two PowerPoint revisions while preserving scientific object identity."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

from lxml import etree as ET

from edit_native import FILL_TAGS, N, _load, _local, _shapes
from office_output import xml
from origin_package import scan


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _xml_digest(node):
    if node is None:
        return None
    return _digest(
        ET.tostring(node, method="c14n", exclusive=True, with_comments=False)
    )


def _shape_snapshot(row, node, layer):
    """Preserve direct style and geometry across native objects, including nested ones."""
    properties = node.find("p:spPr", N)
    if properties is None:
        properties = node.find("p:grpSpPr", N)
    fill = line = None
    if properties is not None:
        fill_node = next(
            (item for item in properties if _local(item) in FILL_TAGS), None
        )
        if fill_node is not None:
            solid = fill_node.find("a:srgbClr", N)
            fill = {
                "type": _local(fill_node),
                "rgb": solid.get("val") if solid is not None else None,
                "sha256": _xml_digest(fill_node),
            }
        line_node = properties.find("a:ln", N)
        if line_node is not None:
            rgb = line_node.find("a:solidFill/a:srgbClr", N)
            line = {
                "width_pt": int(line_node.get("w")) / 12700
                if line_node.get("w")
                else None,
                "rgb": rgb.get("val") if rgb is not None else None,
                "sha256": _xml_digest(line_node),
            }
    runs = []
    for run in node.findall("p:txBody/a:p/a:r", N):
        rpr = run.find("a:rPr", N)
        font = run.find("a:rPr/a:latin", N)
        color = run.find("a:rPr/a:solidFill/a:srgbClr", N)
        runs.append(
            {
                "text": run.findtext("a:t", namespaces=N),
                "font": font.get("typeface") if font is not None else None,
                "size_pt": int(rpr.get("sz")) / 100
                if rpr is not None and rpr.get("sz")
                else None,
                "bold": rpr.get("b") if rpr is not None else None,
                "italic": rpr.get("i") if rpr is not None else None,
                "rgb": color.get("val") if color is not None else None,
                "sha256": _xml_digest(rpr),
            }
        )
    material = node.find("p:spPr/a:sp3d", N)
    style = {
        "fill": fill,
        "line": line,
        "runs": runs,
        "material": material.get("prstMaterial") if material is not None else None,
        "shape_properties_sha256": _xml_digest(properties),
        "text_body_sha256": _xml_digest(node.find("p:txBody", N)),
        "scene_3d_sha256": _xml_digest(node.find("p:spPr/a:scene3d", N)),
        "theme_reference_sha256": _xml_digest(node.find("p:style", N)),
    }
    return dict(row, layer=layer, style=style)


def _snapshot(path):
    data, _, members, _, slides = _load(path)
    from native_chart_evidence import ChartEvidence
    sources=ChartEvidence(members.__getitem__,members,lambda k:len(members[k]))
    result = {"sha256": _digest(data), "slides": {}, "timing": {}, "slide_order": [],"charts":{}}
    ids = xml(members["ppt/presentation.xml"]).findall("p:sldIdLst/p:sldId", N)
    for sid, (number, part, root) in zip(ids, slides, strict=True):
        slide_id = int(sid.get("id"))
        if slide_id in result["slides"]:
            raise ValueError("Duplicate slide ID")
        result["slide_order"].append(slide_id)
        # Compare siblings by relative order so reordered layers are detected.
        layer = {}
        shapes = []
        for row, node in _shapes(root):
            parent = node.getparent()
            index = layer.get(parent, 0)
            shapes.append(_shape_snapshot(row, node, index))
            if fact:=sources.frame(node,part):
                result["charts"][slide_id,row["shape_id"]]={"slide":number,"slide_id":slide_id,"shape_id":row["shape_id"],
                                                          "name":row["name"],"source":fact}
            layer[parent] = index + 1
        result["slides"][slide_id] = {"number": number, "shapes": shapes}
        result["timing"][part] = _xml_digest(root.find("p:timing", N))
    result["origin"] = {key: dict(row, panel=key) for key, row in _origin(path).items()}
    result["media"] = {
        name: _digest(value)
        for name, value in members.items()
        if name.startswith("ppt/media/") and not name.endswith("/")
    }
    result["theme_parts"] = {
        name: _digest(value)
        for name, value in members.items()
        if name.startswith(("ppt/theme/", "ppt/slideMasters/", "ppt/slideLayouts/"))
    }
    if _digest(path.read_bytes()) != result["sha256"]:
        raise ValueError("Source changed during presentation comparison")
    return result


def _origin(path):
    with ZipFile(path) as archive:
        root = xml(archive.read("ppt/presentation.xml"))
        if root.find("p:sldIdLst", N) is None:
            return {}
    return scan(path)


def _changes(before, after, key):
    left = {key(row): row for row in before}
    right = {key(row): row for row in after}
    if len(left) != len(before) or len(right) != len(after):
        raise ValueError("Duplicate object identity in slide comparison")
    return [
        {"key": item, "before": left.get(item), "after": right.get(item)}
        for item in sorted(left.keys() | right.keys(), key=str)
        if left.get(item) != right.get(item)
    ]


def compare(source, revised):
    source, revised = (
        Path(source).resolve(strict=True),
        Path(revised).resolve(strict=True),
    )
    if source.suffix.lower() != ".pptx" or revised.suffix.lower() != ".pptx":
        raise ValueError("Supply two PPTX files")
    before, after = _snapshot(source), _snapshot(revised)
    slide_ids = list(dict.fromkeys(before["slide_order"] + after["slide_order"]))
    slide_changes = []
    empty = {"number": None, "shapes": []}
    for slide_id in slide_ids:
        left = before["slides"].get(slide_id, empty)
        right = after["slides"].get(slide_id, empty)
        rows = _changes(left["shapes"], right["shapes"], lambda row: row["shape_id"])
        if rows or left["number"] != right["number"]:
            slide_changes.append(
                {
                    "slide": right["number"] or left["number"],
                    "slide_id": slide_id,
                    "before_slide": left["number"],
                    "after_slide": right["number"],
                    "shapes": rows,
                }
            )
    from native_chart_evidence import changes as chart_delta
    chart_changes=[];unverified=[]
    for key in sorted(before["charts"].keys()|after["charts"].keys()):
        left=before["charts"].get(key);right=after["charts"].get(key)
        if changed:=chart_delta((left or {}).get("source"),(right or {}).get("source")):
            chart_changes.append({"slide_id":key[0],"shape_id":key[1],"components":changed,"before":left,"after":right})
        if any(v and v["source"]["state"]=="unverified" for v in (left,right)):
            unverified.append({"slide_id":key[0],"shape_id":key[1],"before":left,"after":right})
    return {
        **({"native_chart_changes":chart_changes,"unverified_native_chart_sources":unverified,
            "native_chart_boundary":"Saved classic chart definitions, series reference/cache XML, supported chart styles, and declared internal XLSX member payloads. Workbook changes do not establish which cells, numerical values or rendered figures changed. No recalculation, rendered equivalence, dependent Word image currency or external link resolution."}
           if before["charts"] or after["charts"] else {}),
        "source_sha256": before["sha256"],
        "revised_sha256": after["sha256"],
        "byte_identical": before["sha256"] == after["sha256"],
        "slide_count": {"before": len(before["slides"]), "after": len(after["slides"])},
        "slide_changes": slide_changes,
        "origin_changes": [
            {
                "key": key,
                "before": before["origin"].get(key),
                "after": after["origin"].get(key),
            }
            for key in sorted(before["origin"].keys() | after["origin"].keys())
            if before["origin"].get(key) != after["origin"].get(key)
        ],
        "theme_part_changes": [
            {
                "part": name,
                "before": before["theme_parts"].get(name),
                "after": after["theme_parts"].get(name),
            }
            for name in sorted(
                before["theme_parts"].keys() | after["theme_parts"].keys()
            )
            if before["theme_parts"].get(name) != after["theme_parts"].get(name)
        ],
        "media_changes": [
            {
                "part": name,
                "before": before["media"].get(name),
                "after": after["media"].get(name),
            }
            for name in sorted(set(before["media"]) | set(after["media"]))
            if before["media"].get(name) != after["media"].get(name)
        ],
        "animation_changes": [
            {
                "part": name,
                "before": before["timing"].get(name),
                "after": after["timing"].get(name),
            }
            for name in sorted(set(before["timing"]) | set(after["timing"]))
            if before["timing"].get(name) != after["timing"].get(name)
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("revised", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = compare(args.source, args.revised)
    if args.output:
        with args.output.open("x", encoding="utf-8") as output:
            output.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
