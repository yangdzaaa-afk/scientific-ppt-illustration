# SPDX-License-Identifier: MIT
"""Build a deterministic semantic index for an authored DOCX manuscript.

The index is deliberately read-only.  It records XML evidence alongside a
bounded role classification so later formatting and lint passes can explain
why a paragraph or table was selected.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from lxml import etree

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"

_CAPTION = re.compile(
    r"^\s*(Figure|Fig\.?|Table|Scheme|Equation|Eq\.?)\s+"
    r"(S?\d+[A-Za-z]?|[A-Z])\s*[.:：、-]", re.IGNORECASE
)
_HEADING = re.compile(r"^\s*(?:第\s*[一二三四五六七八九十百千万0-9]+\s*[章节篇]|"
                     r"\d+(?:\.\d+){0,4})\s*\S+")
_REF_ITEM = re.compile(r"^\s*(?:\[[0-9]+\]|[0-9]+[.)])\s+\S+")
_KEYWORDS = re.compile(r"^\s*(?:keywords?|关键词)\s*[:：]", re.IGNORECASE)
_ABSTRACT = re.compile(r"^\s*(?:abstract|摘要)\s*[:：]?\s*$", re.IGNORECASE)
_CAPTION_KIND = {
    "figure": "Figure", "fig": "Figure", "table": "Table",
    "scheme": "Scheme", "equation": "Equation", "eq": "Equation",
}


def _archive(source):
    path = Path(source).resolve(strict=True)
    if path.suffix.lower() != ".docx":
        raise ValueError("Supply a DOCX file")
    data = path.read_bytes()
    return path, data, ZipFile(BytesIO(data))


def _visible_text(node):
    """Return visible text, excluding deleted and moved-from revisions."""
    blocked = {W + "del", W + "moveFrom"}
    result = []
    for child in node.iter():
        if child.tag not in {W + "t", W + "tab", W + "br", W + "cr", M + "t"}:
            continue
        if any(parent.tag in blocked for parent in child.iterancestors()):
            continue
        if node.tag == W + "p" and not _visible_in(child, node):
            continue
        if child.tag == W + "tab":
            result.append("\t")
        elif child.tag in {W + "br", W + "cr"}:
            result.append("\n")
        else:
            result.append(child.text or "")
    return "".join(result)


def _attr(node, path, name="val"):
    if node is None:
        return None
    current = node
    for part in path.split("/"):
        current = current.find(W + part)
        if current is None:
            return None
    return current.get(W + name)


def _styles(archive):
    if "word/styles.xml" not in archive.namelist():
        return {}
    root = etree.fromstring(archive.read("word/styles.xml"))
    result = {}
    for node in root.findall(W + "style"):
        identity = node.get(W + "styleId")
        if not identity or node.get(W + "type") != "paragraph":
            continue
        result[identity] = {
            "id": identity,
            "name": _attr(node, "name"),
            "based_on": _attr(node, "basedOn"),
            "font": _attr(node, "rPr/rFonts", "ascii"),
            "east_asia": _attr(node, "rPr/rFonts", "eastAsia"),
            "size_pt": (int(_attr(node, "rPr/sz")) / 2
                        if (_attr(node, "rPr/sz") or "").isdigit() else None),
            "alignment": _attr(node, "pPr/jc"),
        }
    return result


def _visible_in(node, paragraph):
    for parent in node.iterancestors():
        if parent.tag in {W + "del", W + "moveFrom"}:
            return False
        if parent.tag == W + "p":
            return parent is paragraph and not any(
                p.tag in {W + "del", W + "moveFrom"} for p in parent.iterancestors())
    return False


def _enabled(node):
    return node is not None and node.get(W + "val", "1").casefold() not in {"0", "false", "off"}


def _points(twips):
    return int(twips) / 20 if twips and twips.lstrip("-").isdigit() else None


def _run_format(paragraph):
    runs = [node for node in paragraph.iter(W + "r") if _visible_in(node, paragraph)]
    if not runs:
        return {"fonts": [], "sizes_pt": [], "bold": False, "italic": False}
    fonts, sizes = [], []
    bold = italic = False
    for run in runs:
        props = run.find(W + "rPr")
        if props is None:
            continue
        font = props.find(W + "rFonts")
        for key in ("ascii", "hAnsi", "eastAsia", "cs"):
            if font is not None and font.get(W + key):
                fonts.append(font.get(W + key))
        size = props.find(W + "sz")
        if size is not None and (size.get(W + "val") or "").isdigit():
            sizes.append(int(size.get(W + "val")) / 2)
        bold = bold or _enabled(props.find(W + "b"))
        italic = italic or _enabled(props.find(W + "i"))
    return {"fonts": sorted(set(fonts)), "sizes_pt": sorted(set(sizes)),
            "bold": bold, "italic": italic}


def _role(text, style, has_math, has_picture, standalone_math=False):
    lower = text.casefold()
    style_name = (style.get("name") or "").casefold()
    if standalone_math:
        return "equation", 0.98, "contains standalone OMML"
    match = _CAPTION.match(text)
    if match:
        return _CAPTION_KIND[match[1].casefold().rstrip(".")], 0.98, "caption prefix"
    style_id = (style.get("id") or "").casefold()
    if "title" in style_name or style_id in {"title", "documenttitle"}:
        return "title", 0.95, "paragraph style"
    if "heading" in style_name or _HEADING.match(text):
        level = re.search(r"([1-9])", style_name)
        return (f"heading{level.group(1)}" if level else "heading", 0.92,
                "heading style or section numbering")
    if _ABSTRACT.match(text):
        return "abstract_heading", 0.97, "abstract marker"
    if _KEYWORDS.match(text):
        return "keywords", 0.97, "keywords marker"
    if "reference" in style_name or _REF_ITEM.match(text):
        return "reference_item", 0.88, "reference style or numbering"
    if has_picture and not text.strip():
        return "figure_body", 0.85, "standalone image"
    if lower.startswith(("acknowledg", "致谢")):
        return "acknowledgement", 0.75, "acknowledgement marker"
    return "body", 0.45, "default paragraph role"


def _paragraphs(root, styles):
    rows = []
    for number, paragraph in enumerate(root.iter(W + "p"), 1):
        text = _visible_text(paragraph)
        props = paragraph.find(W + "pPr")
        style_id = _attr(props, "pStyle")
        style = dict(styles.get(style_id, {"id": style_id}))
        has_math = any(_visible_in(n, paragraph) for n in paragraph.iter(M + "oMath"))
        has_picture = any(_visible_in(n, paragraph) for n in paragraph.iter(A + "blip"))
        plain_text = "".join(
            node.text or ""
            for node in paragraph.iter(W + "t")
            if _visible_in(node, paragraph)
            and not any(parent.tag == M + "oMath" for parent in node.iterancestors())
        )
        role, confidence, basis = _role(
            text, style, has_math, has_picture,
            standalone_math=has_math and not plain_text.strip(),
        )
        num_id = _attr(props, "numPr/numId")
        level = _attr(props, "numPr/ilvl")
        format_info = {
            "alignment": _attr(props, "jc"),
            "before_pt": _points(_attr(props, "spacing", "before")),
            "after_pt": _points(_attr(props, "spacing", "after")),
            "line": _attr(props, "spacing", "line"),
            "line_rule": _attr(props, "spacing", "lineRule"),
            "left": _attr(props, "ind", "left"),
            "first_line": _attr(props, "ind", "firstLine"),
        }
        rows.append({
            "paragraph": number, "text": text, "style_id": style_id,
            "style_name": style.get("name"), "role": role,
            "confidence": confidence, "basis": basis,
            "numbering": {"num_id": num_id, "level": level} if num_id else None,
            "objects": {"has_math": has_math, "has_picture": has_picture},
            "format": format_info, "run_format": _run_format(paragraph),
        })
    return rows


def _tables(root, paragraphs):
    body = root.find(W + "body")
    if body is None:
        return []
    result = []
    for index, table in enumerate(body.findall(W + "tbl"), 1):
        rows = table.findall(W + "tr")
        cells = [row.findall(W + "tc") for row in rows]
        widths = []
        merges = 0
        for row in cells:
            width = 0
            for cell in row:
                span = cell.find(W + "tcPr/" + W + "gridSpan")
                width += int(span.get(W + "val", "1")) if span is not None else 1
                if cell.find(W + "tcPr/" + W + "vMerge") is not None:
                    merges += 1
            widths.append(width)
        headers = [_visible_text(cell) for cell in cells[0]] if cells else []
        style_node = table.find(W + "tblPr/" + W + "tblStyle")
        style_id = style_node.get(W + "val") if style_node is not None else None
        has_borders = (table.find(".//" + W + "tblBorders") is not None
                       or bool(style_id and style_id.casefold() != "normal table"))
        result.append({
            "index": index, "rows": len(rows),
            "columns": max(widths, default=0), "row_widths": widths,
            "headers": headers, "merged_cells": merges,
            "style_id": style_id, "has_borders": has_borders,
            "kind": "layout" if not has_borders and len(rows) <= 2 else "data",
        })
    return result


def build_index(source):
    path, data, archive = _archive(source)
    with archive:
        root = etree.fromstring(archive.read("word/document.xml"))
        styles = _styles(archive)
        paragraphs = _paragraphs(root, styles)
        tables = _tables(root, paragraphs)
    role_counts = Counter(row["role"] for row in paragraphs if row["text"].strip())
    return {
        "schema": "scientific-manuscript-semantics-v1",
        "source": str(path),
        "source_sha256": hashlib.sha256(data).hexdigest(),
        "paragraphs": paragraphs,
        "tables": tables,
        "styles": list(styles.values()),
        "role_counts": dict(sorted(role_counts.items())),
        "summary": {
            "paragraph_count": len(paragraphs),
            "nonempty_paragraph_count": sum(bool(row["text"].strip()) for row in paragraphs),
            "table_count": len(tables),
            "image_paragraph_count": sum(row["objects"]["has_picture"] for row in paragraphs),
            "equation_paragraph_count": sum(row["objects"]["has_math"] for row in paragraphs),
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    report = build_index(args.source)
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
