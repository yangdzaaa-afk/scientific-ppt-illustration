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
    r"(S?\d+[A-Za-z]?|[A-Z])\s*[.:：、|｜-]", re.IGNORECASE
)
_HEADING = re.compile(r"^(?:第\s*[一二三四五六七八九十百千万0-9]+\s*[章节篇]|"
                      r"(\d+(?:\.\d+){0,4})\.?\s+(?=[A-Z\u3400-\u9fff]))")
_REF_ITEM = re.compile(r"^(?:\[\d+\]|\(\d+\)|\d+[.)])\s*\D")
_AUTHOR = re.compile(r"^(?:authors?|作者(?:信息)?)\s*[:：]", re.IGNORECASE)
_NAME = r"(?:[A-Z][\w.'-]*\s+){1,3}[A-Z][\w'-]*[\d*†¹²³]*"
_BYLINE = re.compile(rf"^{_NAME}(?:(?:,\s*(?:and\s+)?|\s+(?:and|&)\s+){_NAME})+$")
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


def _properties(node, *, defaults=False, theme=None):
    values = {}
    if node is None:
        return values
    for key in ("pPr", "rPr"):
        path = W + key
        if defaults:
            path = W + key + "Default/" + path
        props = node.find(path)
        if props is None:
            continue
        for prop in props:
            if prop.tag in {W + "b", W + "i"}:
                values[prop.tag[len(W):]] = _enabled(prop)
            elif prop.tag in {W + s for s in ("rFonts", "sz", "spacing", "ind", "jc")}:
                for attr, value in prop.items():
                    values[prop.tag[len(W):] + "." + attr[len(W):]] = value
                if theme and prop.tag == W + "rFonts":
                    for key in ("ascii", "hAnsi", "eastAsia"):
                        name = theme.get(prop.get(W + key + "Theme"))
                        if name:
                            values["rFonts." + key] = name
    return values


def _cascade(archive):
    if "word/styles.xml" not in archive.namelist():
        return {}, None
    root = etree.fromstring(archive.read("word/styles.xml"))
    styles = {s.get(W + "styleId"): s for s in root.findall(W + "style") if s.get(W + "styleId")}
    default = next((key for key, s in styles.items() if s.get(W + "type") == "paragraph"
                    and s.get(W + "default") in {"1", "true"}), None)
    theme = {}
    if "word/theme/theme1.xml" in archive.namelist():
        colors = etree.fromstring(archive.read("word/theme/theme1.xml"))
        for font in ("major", "minor"):
            node = colors.find(".//" + A + font + "Font/" + A + "latin")
            if node is not None and node.get("typeface"):
                theme.update({font + key: node.get("typeface") for key in ("Ascii", "HAnsi")})
    resolved = {None: _properties(root.find(W + "docDefaults"), defaults=True, theme=theme)}
    for key in styles:
        visited, chain = set(), []
        current = key
        while current in styles and current not in visited:
            visited.add(current)
            chain.append(styles[current])
            current = _attr(styles[current], "basedOn")
        fmt = {}
        for node in reversed(chain):
            local = _properties(node, theme=theme)
            for toggle in ("b", "i"):
                if toggle in local:
                    local[toggle] = local[toggle] != fmt.get(toggle, False)
            fmt.update(local)
        resolved[key] = fmt
    return resolved, default


def run_properties(run, base, cascade):
    char = _attr(run, "rPr/rStyle")
    inherited = cascade.get(char, {}) if char else {}
    fmt = base | inherited
    for toggle in ("b", "i"):
        fmt[toggle] = base.get(toggle, False) != inherited.get(toggle, False)
    fmt.update(_properties(run))
    text = "".join(t.text or "" for t in run.findall(W + "t"))
    font = fmt.get("rFonts.ascii") or fmt.get("rFonts.hAnsi")
    if re.search(r"[\u3400-\u9fff]", text):
        font = fmt.get("rFonts.eastAsia") or font
    size = int(fmt["sz.val"]) / 2 if fmt.get("sz.val", "").isdigit() else None
    return {"font_candidates": font, "size_pt": size, "bold": fmt["b"], "italic": fmt["i"]}


def _run_format(paragraph, base, cascade):
    runs = [node for node in paragraph.iter(W + "r") if _visible_in(node, paragraph)]
    if not runs:
        return {"fonts": [], "sizes_pt": [], "bold": False, "italic": False}
    fonts, sizes = [], []
    bold, italic = [], []
    for run in runs:
        if run.find(W + "t") is None:
            continue
        fmt = run_properties(run, base, cascade)
        if fmt["font_candidates"]:
            fonts.append(fmt["font_candidates"])
        if fmt["size_pt"] is not None:
            sizes.append(fmt["size_pt"])
        bold.append(fmt["bold"])
        italic.append(fmt["italic"])
    return {"fonts": sorted(set(fonts)), "sizes_pt": sorted(set(sizes)),
            "bold": any(bold), "italic": any(italic), "all_bold": bool(bold) and all(bold)}


def _role(text, style, has_math, has_picture, standalone_math=False):
    text = text.strip()
    lower = text.casefold()
    style_name = (style.get("name") or "").casefold()
    if standalone_math:
        return "equation", 0.98, "contains standalone OMML"
    match = _CAPTION.match(text)
    if match:
        return _CAPTION_KIND[match[1].casefold().rstrip(".")], 0.98, "caption prefix"
    style_id = (style.get("id") or "").casefold()
    for role, pattern in (
        ("running_title", r"running (?:title|head)|short title|短标题|页眉标题"),
        ("subtitle", r"subtitle|副标题"),
        ("corresponding_author", r"correspond(?:ing authors?|ence(?: to)?)|通讯作者|通信作者"),
        ("affiliation", r"affiliations?|author affiliations?|作者单位|单位"),
    ):
        if re.fullmatch(pattern, style_name) or re.match(rf"^(?:{pattern})\s*[:：]", lower):
            return role, 0.97, "front matter marker or style"
    if re.match(r"^[*†\d\s]*(?:department of|school of|institute of|faculty of)\b", lower):
        return "affiliation", 0.9, "institutional prefix"
    if _ABSTRACT.match(text):
        return "abstract_heading", 0.97, "abstract marker"
    if re.match(r"^(abstract|摘要)\s*[:：]\s*\S", lower) or style_name in {"abstract", "摘要"}:
        return "abstract", 0.97, "abstract text"
    if _KEYWORDS.match(text):
        return "keywords", 0.97, "keywords marker"
    if re.fullmatch(r"(?:references|bibliography|参考文献)\s*[:：]?", lower):
        return "references_heading", 0.98, "bibliography heading"
    if _AUTHOR.match(text) or style_name in {"author", "authors", "作者"} or _BYLINE.fullmatch(text):
        return "author", 0.90, "author marker, style or byline"
    if style_name in {"title", "document title", "标题"} or style_id in {"title", "documenttitle"}:
        return "title", 0.95, "paragraph style"
    if level := re.fullmatch(r"(?:heading|标题)\s*([1-9])", style_name or style_id):
        return f"heading{level[1]}", 0.98, "heading style"
    if re.fullmatch(r"(?:introduction|results(?: and discussion)?|discussion|conclusions?|methods|"
                    r"materials and methods|experimental section|author contributions|data availability"
                    r"(?: statement)?|conflicts? of interest|supp(?:orting|lementary) information|"
                    r"引言|实验部分|结果与讨论|结论|补充材料)\s*[:：]?", lower):
        return "heading1", 0.96, "standard section name"
    if (style_name in {"reference", "references", "bibliography", "参考文献"}
            or (_REF_ITEM.match(text) and (text.startswith("[")
                or re.search(r"\b(?:19|20)\d\d\b|doi:|et al\.|\b[A-Z]\.\s+[A-Z]", text)))):
        return "reference_item", 0.88, "reference style or numbering"
    if ((section := _HEADING.match(text)) and len(text) < 120 and not text.endswith((".", "。", ";", "；"))
            and not re.match(r"(?:K|V|M|L|A|MHz|NMR|MPa|°C|H\s+NMR)\b", text[section.end():])):
        return f"heading{1 + (section[1] or '').count('.')}", 0.82, "section numbering"
    if has_picture and not text.strip():
        return "figure_body", 0.85, "standalone image"
    if lower.startswith(("acknowledg", "致谢")):
        return "acknowledgement", 0.75, "acknowledgement marker"
    return "body", 0.45, "default paragraph role"


def _paragraphs(root, styles, cascade, default):
    rows = []
    bibliography = False
    for number, paragraph in enumerate(root.iter(W + "p"), 1):
        text = _visible_text(paragraph)
        props = paragraph.find(W + "pPr")
        style_id = _attr(props, "pStyle")
        style = dict(styles.get(style_id, {"id": style_id}))
        effective = cascade.get(None, {}) | cascade.get(style_id or default or "", {}) | _properties(paragraph)
        has_math = any(_visible_in(n, paragraph) for n in paragraph.iter(M + "oMath"))
        has_picture = any(_visible_in(n, paragraph) for n in paragraph.iter(A + "blip"))
        plain_text = "".join(
            node.text or ""
            for node in paragraph.iter(W + "t")
            if _visible_in(node, paragraph)
            and not any(parent.tag == M + "oMath" for parent in node.iterancestors())
        )
        semantic_style = style
        seen = set()
        while (semantic_style.get("name") or "").startswith("SPI ") and semantic_style.get("based_on") in styles:
            parent = semantic_style["based_on"]
            if parent in seen:
                break
            seen.add(parent)
            semantic_style = styles[parent]
        role, confidence, basis = _role(
            text, semantic_style, has_math, has_picture,
            standalone_math=has_math and not plain_text.strip(),
        )
        if role == "references_heading":
            bibliography = True
        elif bibliography and _REF_ITEM.match(text.strip()) and basis == "section numbering":
            role, confidence, basis = "reference_item", 0.95, "numbered bibliography"
        elif role.startswith("heading") or role in {"acknowledgement", "abstract_heading"}:
            bibliography = False
        elif bibliography and role == "body" and (_REF_ITEM.match(text.strip()) or _attr(props, "numPr/numId")):
            role, confidence, basis = "reference_item", 0.95, "numbered bibliography"
        if rows and rows[-1]["role"] == "abstract_heading" and role == "body" and text.strip():
            role, confidence, basis = "abstract", 0.88, "follows abstract heading"
        num_id = _attr(props, "numPr/numId")
        level = _attr(props, "numPr/ilvl")
        format_info = {
            "alignment": effective.get("jc.val"),
            "before_pt": _points(effective.get("spacing.before")),
            "after_pt": _points(effective.get("spacing.after")),
            "line": effective.get("spacing.line"),
            "line_rule": effective.get("spacing.lineRule"),
            "left": effective.get("ind.left"),
            "first_line": effective.get("ind.firstLine"),
            "hanging": effective.get("ind.hanging"),
        }
        rows.append({
            "paragraph": number, "text": text, "style_id": style_id,
            "style_name": style.get("name"), "role": role,
            "confidence": confidence, "basis": basis,
            "numbering": {"num_id": num_id, "level": level} if num_id else None,
            "objects": {"has_math": has_math, "has_picture": has_picture},
            "format": format_info, "run_format": _run_format(paragraph, effective, cascade),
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
        paragraphs = _paragraphs(root, styles, *_cascade(archive))
        tables = _tables(root, paragraphs)
        ancillary = {}
        for story in ("footnote", "endnote", "comment"):
            part = "word/" + story + "s.xml"
            if part in archive.namelist():
                items = etree.fromstring(archive.read(part)).findall(W + story)
                ancillary[story] = [
                    {"id": item.get(W + "id"), "text": _visible_text(item)}
                    for item in items if item.get(W + "type") in {None, "normal"}
                ]
        tracked_tags = {
            W + name for name in ("fldSimple", "instrText", "ins", "del", "pPrChange", "rPrChange",
                                  "moveFrom", "moveTo", "txbxContent", "hyperlink", "object",
                                  "bookmarkStart", "commentReference", "sectPr")
        }
        counts = Counter(etree.QName(n).localname for n in root.iter() if n.tag in tracked_tags)
    role_counts = Counter(row["role"] for row in paragraphs if row["text"].strip())
    return {
        "schema": "scientific-manuscript-semantics-v1",
        "source": str(path),
        "source_sha256": hashlib.sha256(data).hexdigest(),
        "paragraphs": paragraphs,
        "front_matter": {
            role: [re.sub(r"^(?:abstract|摘要|keywords?|关键词|authors?|作者(?:信息)?)\s*[:：]\s*",
                          "", row["text"].strip(), flags=re.IGNORECASE)
                   for row in paragraphs if row["role"] == role]
            for role in ("title", "running_title", "subtitle", "author", "affiliation",
                         "corresponding_author", "abstract", "keywords")
        },
        "tables": tables,
        "ancillary": ancillary,
        "markup_counts": dict(counts),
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
