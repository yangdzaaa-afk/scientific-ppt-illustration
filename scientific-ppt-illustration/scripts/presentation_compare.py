# SPDX-License-Identifier: MIT
"""Compare two PowerPoint revisions while preserving scientific object identity."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

from lxml import etree as ET

from edit_native import N, read_inventory
from office_output import xml
from origin_package import scan


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _media(path):
    with ZipFile(path) as archive:
        return {
            name: _digest(archive.read(name))
            for name in archive.namelist()
            if name.startswith("ppt/media/")
        }


def _timing(path):
    rows = {}
    with ZipFile(path) as archive:
        for name in archive.namelist():
            if not name.startswith("ppt/slides/slide") or not name.endswith(".xml"):
                continue
            root = xml(archive.read(name))
            timing = root.find("p:timing", N)
            rows[name] = _digest(ET.tostring(timing)) if timing is not None else None
    return rows


def _shape_snapshot(row):
    return {
        key: row.get(key)
        for key in ("shape_id", "name", "type", "parent_path", "text", "metadata", "bounds_emu")
    }


def _shape_styles(path):
    styles = {}
    with ZipFile(path) as archive:
        for name in archive.namelist():
            if not name.startswith("ppt/slides/slide") or not name.endswith(".xml"):
                continue
            root = xml(archive.read(name))
            for shape in root.xpath(".//p:sp|.//p:cxnSp|.//p:pic|.//p:graphicFrame", namespaces=N):
                identity = shape.find(".//p:cNvPr", N)
                if identity is None:
                    continue
                shape_id = identity.get("id")
                properties = shape.find("p:spPr", N)
                fill = None
                line = None
                if properties is not None:
                    fill_node = next((node for node in properties if ET.QName(node).localname.endswith("Fill")), None)
                    if fill_node is not None:
                        color = fill_node.find("a:srgbClr", N)
                        fill = {"type": ET.QName(fill_node).localname,
                                "rgb": color.get("val") if color is not None else None}
                    line_node = properties.find("a:ln", N)
                    if line_node is not None:
                        color = line_node.find("a:solidFill/a:srgbClr", N)
                        line = {"width_pt": round(int(line_node.get("w")) / 12700, 4) if line_node.get("w") else None,
                                "rgb": color.get("val") if color is not None else None}
                runs = []
                for run in shape.xpath(".//a:r", namespaces=N):
                    props = run.find("a:rPr", N)
                    latin = props.find("a:latin", N) if props is not None else None
                    color = props.find("a:solidFill/a:srgbClr", N) if props is not None else None
                    runs.append({"text": "".join(run.xpath(".//a:t/text()", namespaces=N)),
                                 "font": latin.get("typeface") if latin is not None else None,
                                 "size_pt": round(int(props.get("sz")) / 100, 4) if props is not None and props.get("sz") else None,
                                 "bold": props.get("b") if props is not None else None,
                                 "italic": props.get("i") if props is not None else None,
                                 "rgb": color.get("val") if color is not None else None})
                styles[(name, int(shape_id))] = {"fill": fill, "line": line, "runs": runs}
    return styles


def _snapshot(path):
    inventory = read_inventory(path)
    styles = _shape_styles(path)
    slides = {
        row["slide"]: [dict(_shape_snapshot(shape), style=styles.get((row["part"], shape["shape_id"])))
                        for shape in row["shapes"]]
        for row in inventory["slides"]
    }
    return {
        "sha256": inventory["source_sha256"],
        "slides": slides,
        "origin": _origin(path),
        "media": _media(path),
        "timing": _timing(path),
    }


def _origin(path):
    with ZipFile(path) as archive:
        root = xml(archive.read("ppt/presentation.xml"))
        if root.find("p:sldIdLst", N) is None:
            return {}
    return scan(path)


def _changes(before, after, key):
    left = {key(row): row for row in before}
    right = {key(row): row for row in after}
    return [
        {"key": item, "before": left.get(item), "after": right.get(item)}
        for item in sorted(left.keys() | right.keys(), key=str)
        if left.get(item) != right.get(item)
    ]


def compare(source, revised):
    source, revised = Path(source).resolve(strict=True), Path(revised).resolve(strict=True)
    if source.suffix.lower() != ".pptx" or revised.suffix.lower() != ".pptx":
        raise ValueError("Supply two PPTX files")
    before, after = _snapshot(source), _snapshot(revised)
    slide_numbers = sorted(set(before["slides"]) | set(after["slides"]))
    slide_changes = []
    for number in slide_numbers:
        rows = _changes(before["slides"].get(number, []), after["slides"].get(number, []),
                        lambda row: (row["shape_id"], tuple(p["shape_id"] for p in row["parent_path"])))
        if rows:
            slide_changes.append({"slide": number, "shapes": rows})
    return {
        "source_sha256": before["sha256"],
        "revised_sha256": after["sha256"],
        "slide_count": {"before": len(before["slides"]), "after": len(after["slides"])},
        "slide_changes": slide_changes,
        "origin_changes": _changes(before["origin"].values(), after["origin"].values(),
                                    lambda row: (row["slide_part"], row["ole"])),
        "media_changes": [
            {"part": name, "before": before["media"].get(name), "after": after["media"].get(name)}
            for name in sorted(set(before["media"]) | set(after["media"]))
            if before["media"].get(name) != after["media"].get(name)
        ],
        "animation_changes": [
            {"part": name, "before": before["timing"].get(name), "after": after["timing"].get(name)}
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
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", "utf8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
