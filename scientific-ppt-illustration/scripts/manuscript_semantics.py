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
from zipfile import BadZipFile, ZipFile

from lxml import etree

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
OFFICE = "{urn:schemas-microsoft-com:office:office}"
VML = "{urn:schemas-microsoft-com:vml}"
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"

_CAPTION = re.compile(
    r"^\s*(Figure|Fig\.?|Table|Scheme|Equation|Eq\.?)(?:(?<=\.)\s*|\s+)"
    # A range at the start of a sentence ("Figure S1-S3 show ...") is not a
    # caption declaration. Keep a hyphen followed by an actual caption title.
    r"(S?\d+[A-Za-z]?|[A-Z])\s*(?:[.:：、|｜]|-(?!\s*S?\d)(?!(?-i:[a-z])\b))", re.IGNORECASE
)
_HEADING = re.compile(r"^(?:第\s*[一二三四五六七八九十百千万0-9]+\s*[章节篇]|"
                      r"(\d+(?:\.\d+){0,4})\.?\s+(?=[A-Z\u3400-\u9fff]))")
_REF_ITEM = re.compile(r"^(?:\[\d+\]|\(\d+\)|\d+[.)])\s*\D")
_AUTHOR = re.compile(r"^(?:authors?|作者(?:信息)?)\s*[:：]", re.IGNORECASE)
_CAP = "[A-Z\u00C0-\u00D6\u00D8-\u00DE]"
_NAME = rf"(?:{_CAP}[\w.'-]*\s+){{1,3}}{_CAP}[\w'-]*[\d,*†‡§¶¹²³]*"
_BYLINE = re.compile(rf"^{_NAME}(?:(?:,\s*(?:and\s+)?|\s+(?:and|&)\s+){_NAME})+$")
_KEYWORDS = re.compile(
    r"^\s*(?:key\s*words?|keywords?|关键词)\s*[:：—–-]", re.IGNORECASE
)
_ABSTRACT = re.compile(r"^\s*(?:abstract|摘要)\s*[:：]?\s*$", re.IGNORECASE)
_CORRESPONDING = re.compile(
    r"^[\s*†‡§¶#]*(?:correspond(?:ing authors?|ence)?\b|to whom correspondence\b)",
    re.IGNORECASE,
)
_AFFILIATION = re.compile(
    r"^(?:department of|school of|institute of|faculty of|college of|center for|"
    r"centre for|state key laboratory|key laboratory|laboratory of|division of|"
    r"graduate school of|university of|institute for|national laboratory)\b",
    re.IGNORECASE,
)
_MARKER = re.compile(r"^[\s*†‡§¶#]*\d*[a-z]?\s*")
_FRONT_STRIP = {
    "abstract": r"^(?:abstract|摘要)\s*[:：]\s*",
    "keywords": r"^(?:key\s*words?|keywords?|关键词)\s*[:：—–-]\s*",
    "author": r"^(?:authors?|作者(?:信息)?)\s*[:：]\s*",
    "corresponding_author": r"^[\s*†‡§¶#]*(?:corresponding authors?|correspondence)"
                            r"\s*[:：.]?\s*",
}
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


def _nested_textbox(node, container):
    """Text inside a floating text box belongs to its own paragraph, not the anchor."""
    for parent in node.iterancestors():
        if parent is container:
            return False
        if parent.tag == W + "txbxContent":
            return True
    return False


def _visible_text(node, *, scripts=False, excluded=(), ranges=None, baseline_equations=False):
    """Return visible text, excluding deleted and moved-from revisions."""
    blocked = {W + "del", W + "moveFrom"}
    result = []
    offset = 0
    for child in node.iter():
        marker = ranges is not None and child.tag in {W+"fldSimple", W+"fldChar"} and child in excluded
        if not marker and child.tag not in {W + "t", W + "tab", W + "br", W + "cr", M + "t"}:
            continue
        if any(parent.tag in blocked for parent in child.iterancestors()):
            continue
        if node.tag == W + "p" and not _visible_in(child, node):
            continue
        if _nested_textbox(child, node):
            continue
        if marker:
            text = ""
        elif child.tag == W + "tab":
            text = "\t"
        elif child.tag in {W + "br", W + "cr"}:
            text = "\n"
        else:
            text = child.text or ""
            if baseline_equations and child not in excluded:
                from word_ref_audit import _baseline
                if child.tag==M+"t" or (child.tag==W+"t" and not _baseline(child.getparent())):
                    text="\ufffc"*len(text)  # keep source offsets, not a numeric citation
            if scripts and child.tag == W + "t":
                from formula_identity_text import script_chars
                run = child.getparent()
                align = run.find(W + "rPr/" + W + "vertAlign") if run is not None else None
                if align is not None:
                    text = script_chars(text, align.get(W + "val"))
        result.append(text)
        if ranges is not None:
            mask=excluded.get(child,0)
            if mask:
                for kind,spans in ranges.items():
                    if mask & kind:
                        if spans and spans[-1][1]==offset:spans[-1][1]+=len(text)
                        else:spans.append([offset,offset+len(text)])
            offset += len(text)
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
            elif prop.tag in {
                W + s for s in ("keepNext", "keepLines", "widowControl", "pageBreakBefore")
            }:
                values[prop.tag[len(W):]] = _enabled(prop)
            elif prop.tag in {W+s for s in ("vanish","webHidden","specVanish","vertAlign","position","rStyle")}:
                name=prop.tag[len(W):]
                values["caption_guard."+name]=(_enabled(prop) if name in ("vanish","webHidden","specVanish") else
                    True if name=="rStyle" else prop.get(W+"val")!={"vertAlign":"baseline","position":"0"}[name])
            elif prop.tag == W + "outlineLvl":
                values["outlineLvl"] = prop.get(W + "val")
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


def _affiliation(text):
    return bool(_AFFILIATION.match(_MARKER.sub("", text, count=1)))


def _role(text, style, has_math, has_picture, standalone_math=False, outline_level=None):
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
    if _CORRESPONDING.match(text):
        return "corresponding_author", 0.95, "correspondence marker"
    if _affiliation(text):
        return "affiliation", 0.9, "institutional prefix"
    if _ABSTRACT.match(text):
        return "abstract_heading", 0.97, "abstract marker"
    if re.match(r"^(abstract|摘要)\s*[:：]\s*\S", lower) or style_name in {"abstract", "摘要"}:
        return "abstract", 0.97, "abstract text"
    if _KEYWORDS.match(text):
        return "keywords", 0.97, "keywords marker"
    if re.fullmatch(r"(?:references|bibliography|参考文献)\s*[:：]?", lower):
        return "references_heading", 0.98, "bibliography heading"
    if _AUTHOR.match(text) or style_name in {"author", "authors", "作者"}:
        return "author", 0.90, "author marker or style"
    if style_name in {"title", "document title", "标题"} or style_id in {"title", "documenttitle"}:
        return "title", 0.95, "paragraph style"
    if _BYLINE.fullmatch(text):
        return "author", 0.90, "byline"
    if level := re.fullmatch(r"(?:heading|标题)\s*([1-9])", style_name or style_id):
        return f"heading{level[1]}", 0.98, "heading style"
    if outline_level is not None and 0 <= int(outline_level) <= 8:
        return f"heading{int(outline_level) + 1}", 0.90, "outline level"
    if re.fullmatch(r"(?:introduction|background|results(?: and discussion)?|discussion|conclusions?|"
                    r"methods(?: and materials)?|materials and methods|experimental(?: section| methods| procedures)?|"
                    r"author contributions?|data availability(?: statement)?|conflicts? of interest|competing interests?|"
                    r"supp(?:orting|lementary) information|supplementary materials?|"
                    r"references|bibliography|"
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


def _field_keyword(code):
    stripped = code.strip()
    if stripped.startswith("="):
        return "FORMULA"
    match = re.match(r"(ADDIN\s+\S+|[A-Za-z][A-Za-z0-9_.]*)", stripped)
    return " ".join(match[1].split()).upper() if match else ""


def _fields_report(root):
    """List field instructions and cached values in document order."""
    paragraphs = {p: i for i, p in enumerate(root.iter(W + "p"), 1)}

    def paragraph_of(node):
        return paragraphs.get(next(node.iterancestors(W + "p"), None))

    entries, stack, serial = [], [], 0
    for node in root.iter():
        tag = node.tag
        if tag == W + "fldSimple":
            code = node.get(W + "instr", "")
            value = "".join(t.text or "" for t in node.iter(W + "t"))
            entries.append({
                "_order": serial, "paragraph": paragraph_of(node),
                "keyword": _field_keyword(code), "code": " ".join(code.split())[:160],
                "value": value[:120],
            })
            serial += 1
        elif tag == W + "fldChar":
            action = node.get(W + "fldCharType")
            if action == "begin":
                stack.append({
                    "order": serial, "paragraph": paragraph_of(node),
                    "code": [], "value": [], "seen": False,
                })
                serial += 1
            elif action == "separate" and stack:
                stack[-1]["seen"] = True
            elif action == "end" and stack:
                item = stack.pop()
                code, value = "".join(item["code"]), "".join(item["value"])
                entries.append({
                    "_order": item["order"], "paragraph": item["paragraph"],
                    "keyword": _field_keyword(code), "code": " ".join(code.split())[:160],
                    "value": value[:120],
                })
                if stack and stack[-1]["seen"]:
                    stack[-1]["value"].append(value)
        elif stack and tag == W + "instrText" and not stack[-1]["seen"]:
            stack[-1]["code"].append(node.text or "")
        elif stack and tag == W + "t" and stack[-1]["seen"]:
            stack[-1]["value"].append(node.text or "")
    entries.sort(key=lambda row: row["_order"])
    return [
        {key: value for key, value in row.items() if key != "_order"}
        for row in entries
    ]


def _ole_kind(prog_id):
    name = prog_id.casefold()
    if "mathtype" in name or "equation" in name or name.startswith(("dsmt", "mteq")):
        return "mathtype"
    if "chemdraw" in name:
        return "chemdraw"
    if "origin" in name:
        return "origin"
    if name.startswith("excel."):
        return "excel_sheet"
    if name.startswith("word.document"):
        return "word_document"
    if name.startswith("powerpoint"):
        return "powerpoint_slide"
    if name.startswith("package"):
        return "package"
    return "ole" if name else "unknown"


def _ole_report(root):
    """Inventory embedded OLE objects with their programmatic identifiers."""
    paragraphs = {p: i for i, p in enumerate(root.iter(W + "p"), 1)}
    rows = []
    for order, node in enumerate(root.iter(W + "object"), 1):
        ole = node.find(".//" + OFFICE + "OLEObject")
        prog = ole.get("ProgID", "") if ole is not None else ""
        parent = next(node.iterancestors(W + "p"), None)
        linked = ole is not None and (
            ole.get("Type", "").casefold() == "link" or ole.get("Link") is not None
        )
        preview = (
            any(True for _ in node.iter(VML + "imagedata"))
            or any(True for _ in node.iter(A + "blip"))
        )
        rows.append({
            "index": order, "paragraph": paragraphs.get(parent),
            "kind": _ole_kind(prog), "prog_id": prog,
            "linked": linked, "preview": preview,
        })
    return rows


def _text_boxes_report(root):
    """Inventory floating text boxes separately from the main text flow."""
    rows = []
    for order, content in enumerate(root.iter(W + "txbxContent"), 1):
        text = "".join(t.text or "" for t in content.iter(W + "t"))
        rows.append({"index": order, "text": text})
    return rows


def _document_relationships(archive):
    part = "word/_rels/document.xml.rels"
    if part not in archive.namelist():
        return {}
    root = etree.fromstring(archive.read(part))
    return {
        node.get("Id"): (node.get("Target", ""), node.get("TargetMode", ""))
        for node in root.findall(REL + "Relationship")
    }


def _hyperlinks(root, relationships=None):
    """List hyperlink runs with resolved external targets when available."""
    relationships = relationships or {}
    paragraphs = {p: i for i, p in enumerate(root.iter(W + "p"), 1)}
    rows = []
    for order, node in enumerate(root.iter(W + "hyperlink"), 1):
        rid = node.get(R + "id")
        target = relationships.get(rid, ("", ""))[0] if rid else ""
        text = "".join(
            item.text or ""
            for item in node.iter(W + "t")
            if not any(parent.tag in {W + "del", W + "moveFrom"} for parent in item.iterancestors())
        )
        parent = next(node.iterancestors(W + "p"), None)
        rows.append({
            "index": order, "paragraph": paragraphs.get(parent),
            "text": text, "target": target, "anchor": node.get(W + "anchor") or "",
        })
    return rows


def _paragraphs(root, styles, cascade, default, *, citation_scope=True):
    rows = []
    from caption_source_scope import DIRECTORY, LITERATURE, UNCERTAIN_DIRECTORY, managed_nodes, local_object_text, only_directory_text
    excluded, unclosed = managed_nodes(root) if citation_scope else ({}, {})
    provisional_directory=any(mask & DIRECTORY for mask in unclosed.values())
    native_prefixes = None
    bibliography_sections = {}
    abstract_block = False
    for number, paragraph in enumerate(root.iter(W + "p"), 1):
        ranges={LITERATURE:[],DIRECTORY:[]}
        if provisional_directory:ranges[UNCERTAIN_DIRECTORY]=[]
        text = _visible_text(paragraph, excluded=excluded, ranges=ranges if excluded else None)
        source_scope={key:ranges[kind] for kind,key in ((LITERATURE,"managed_citation_ranges"),(DIRECTORY,"directory_result_ranges"))
                      if ranges[kind]}
        local=local_object_text({"text":text,**source_scope}) if ranges[DIRECTORY] else text
        if citation_scope and "(" in text and "eq" in text.lower():
            ordinary=_visible_text(paragraph,excluded=excluded,baseline_equations=True)
            if ordinary!=text:source_scope["equation_citation_text"]=ordinary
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
        ancestors = list(paragraph.iterancestors())
        container = (
            "text_box" if any(a.tag == W + "txbxContent" for a in ancestors)
            else "table_cell" if any(a.tag == W + "tc" for a in ancestors)
            else "body"
        )
        outline = effective.get("outlineLvl")
        outline = outline if isinstance(outline, str) and outline.isdigit() else None
        # An entire native TOC result is generated directory text, never the
        # article's caption/heading. Retain the original display in row["text"].
        role_text=local if ranges[DIRECTORY] else text
        if container == "text_box":
            role, confidence, basis = "text_box", 0.90, "inside text box"
        elif not has_math and not has_picture and only_directory_text(text,ranges[DIRECTORY]):
            role,confidence,basis=("directory_cache",0.0,"possible native TOC result; scope unverified") if ranges.get(UNCERTAIN_DIRECTORY) else (
                "directory_cache",1.0,"stored native TOC result")
        else:
            role, confidence, basis = _role(
                role_text, semantic_style, has_math, has_picture,
                standalone_math=has_math and not plain_text.strip(),
                outline_level=outline,
            )
        native_caption=None
        if (container=="body" and role!="directory_cache" and paragraph.getparent().tag==W+"body" and not _CAPTION.match(text)
                and (semantic_style.get("id") or "").casefold()=="caption"
                and (semantic_style.get("name") or "").casefold() in ("caption","题注")
                and (paragraph.find(W+"fldSimple") is not None or paragraph.find(W+"r/"+W+"fldChar") is not None)
                and not any(effective.get("caption_guard."+k) for k in ("vanish","webHidden","specVanish","vertAlign","position","rStyle"))):
            from native_caption_labels import saved_prefixes,declaration
            if native_prefixes is None:native_prefixes=saved_prefixes(root)
            native_caption=declaration(text,native_prefixes.get(paragraph))
            if native_caption and source_scope:
                if not ranges[DIRECTORY]:local=local_object_text({"text":text,**source_scope})
                if local[:native_caption["prefix_end"]]!=text[:native_caption["prefix_end"]]:native_caption=None
            if native_caption:role,confidence,basis=native_caption["kind"],0.98,native_caption["basis"]
        # A heading in a data cell may delimit entries inside that cell, not
        # in the following article paragraph or a sibling cell. A table in
        # the actual References section still inherits that surrounding scope.
        owners = [a for a in ancestors if a.tag in (W+"tc", W+"body")] or [root]
        bibliography = next((bibliography_sections[a] for a in owners if a in bibliography_sections), False)
        if role == "references_heading":
            bibliography_sections[owners[0]] = bibliography = True
        elif role in {"text_box","directory_cache"}:
            pass
        elif bibliography and _REF_ITEM.match(role_text.strip()) and basis == "section numbering":
            role, confidence, basis = "reference_item", 0.95, "numbered bibliography"
        elif role.startswith("heading") or role in {"acknowledgement", "abstract_heading"}:
            bibliography_sections[owners[0]] = bibliography = False
        elif bibliography and role == "body" and (_REF_ITEM.match(role_text.strip()) or _attr(props, "numPr/numId")):
            role, confidence, basis = "reference_item", 0.95, "numbered bibliography"
        # Strong evidence only: a bibliography paragraph style or a numbered
        # reference in the recognized references section, never just a year or DOI.
        bib_entry = role!="directory_cache" and ((semantic_style.get("name") or "").casefold() in
                     {"reference", "references", "bibliography", "参考文献"}
                     or bibliography and role == "reference_item" and
                     (_REF_ITEM.match(role_text.strip()) or _attr(props, "numPr/numId")))
        if bib_entry and container!="text_box" and role!="references_heading":
            role,confidence,basis="reference_item",0.95,"bibliography style or numbered reference-section entry"
            native_caption=None
        elif ranges[LITERATURE] and role in {"Figure","Table","Scheme","Equation"}:
            # Formatting must not apply caption typography to a literature
            # title merely because its field cache begins with "Figure 7.".
            if not ranges[DIRECTORY]:local=local_object_text({"text":text,**source_scope})
            if not _CAPTION.match(local) and not native_caption:
                role,confidence,basis=_role(local, semantic_style, has_math, has_picture, outline_level=outline)
        if container == "body" and role!="directory_cache" and text.strip():
            if role == "abstract_heading":
                abstract_block = True
            elif role == "body" and abstract_block:
                role, confidence, basis = "abstract", 0.88, "in abstract block"
            else:
                abstract_block = False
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
            **({"native_caption":native_caption} if native_caption else {}),
            **source_scope,
            **({"bibliography_entry":True} if bib_entry else {}),
            **({"unclosed_citation_field":True} if unclosed.get(paragraph,0)&LITERATURE else {}),
            **({"unverified_directory_field":True} if unclosed.get(paragraph,0)&DIRECTORY else {}),
            **({"identity_text": _visible_text(paragraph, scripts=True)}
               if paragraph.find(".//" + W + "vertAlign") is not None else {}),
            "style_name": style.get("name"), "role": role,
            "confidence": confidence, "basis": basis,
            "container": container,
            "numbering": {"num_id": num_id, "level": level} if num_id else None,
            "objects": {"has_math": has_math, "has_picture": has_picture},
            "format": format_info, "run_format": _run_format(paragraph, effective, cascade),
        })
    _front_matter_heuristics(rows)
    # Mark the same uncertain boundary for extraction, journal counts and
    # tracked formatting. Preserve the original text and role evidence.
    tail = []
    for row in reversed(rows):
        if row["container"] != "body" or not row["text"].strip():
            continue
        if row["basis"] != "in abstract block":
            break
        tail.append(row)
    if len(tail) > 1:
        for row in tail:
            row["uncertain_abstract_end"] = True
    return rows


def _front_matter_heuristics(rows):
    """Classify a leading display paragraph and its byline when Word styles are absent."""
    body_rows = [r for r in rows if r["container"] == "body" and r["role"]!="directory_cache" and r["text"].strip()]
    if not body_rows or any(r["role"] == "title" for r in body_rows):
        return
    first = body_rows[0]
    if first["role"] != "body":
        return
    text = first["text"].strip()
    following_rows = [r for r in body_rows[1:] if r["role"] == "body"]
    sizes = Counter(
        size for r in following_rows for size in r["run_format"]["sizes_pt"]
    )
    body_size = sizes.most_common(1)[0][0] if sizes else None
    first_sizes = first["run_format"]["sizes_pt"]
    largest = max(first_sizes) if first_sizes else None
    following = body_rows[1]["role"] if len(body_rows) > 1 else None
    front_follows = following in {
        "author", "affiliation", "corresponding_author", "abstract", "abstract_heading", "keywords",
    }
    display = (
        largest is not None and body_size is not None
        and largest >= body_size * 1.15 and len(text) <= 300
    )
    if (display and (first["run_format"]["all_bold"] or front_follows)) or (
        front_follows and len(text) <= 250
        and not text.endswith((".", "。", "!", "?", "！", "？"))
        and (first["run_format"]["all_bold"] or display)
    ):
        first["role"], first["confidence"], first["basis"] = (
            "title", 0.72, "leading display paragraph"
        )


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


_FRONT_ROLES = ("title", "running_title", "subtitle", "author", "affiliation",
                "corresponding_author", "abstract", "keywords")
_FRONT_NAMES = {"摘要": "abstract", "关键词": "keywords", "关键字": "keywords",
                "论文标题": "title", "文稿标题": "title", "标题": "title", "题目": "title",
                "副标题": "subtitle", "运行标题": "running_title", "短标题": "running_title",
                "作者": "author", "通讯作者": "corresponding_author", "通信作者": "corresponding_author",
                "作者单位": "affiliation", "所属单位": "affiliation"}
_FRONT_TOKEN = "(?:" + "|".join(map(re.escape, sorted(_FRONT_NAMES, key=len, reverse=True))) + ")"
_FRONT_SEP = r"(?:以及|还有|和|与|及|、|,|，|/)"
_FRONT_DOC = r"(?:这份|这个|这篇|该|已保存的?)?(?:word(?:文档|稿件)?|docx(?:文档)?|论文|文稿|稿件|文档|附件)"
_FRONT_VERB = r"(?:提取|抽取|读取|列出|识别|解析|返回|只要|仅需|只需要|只给我|只需)"
_FRONT_PREFIX = rf"(?:请|帮我|请帮我)?(?:从{_FRONT_DOC}(?:全文|全稿|全篇)?(?:中|里)?[,，]?)?(?:(?:仅|只)(?:读)?(?:需|要)?)?{_FRONT_VERB}(?:{_FRONT_DOC}(?:(?:全文|全稿|全篇)(?=中|里|的))?(?:中|里)?的?)?"
_FRONT_SUFFIX = r"(?:[,，;；](?:只读|不改稿|不修改(?:原稿|文件|文档|原件)|不要修改(?:原稿|文件|文档|原件)|不写文件|(?:不要|不需要|不必|无需|不用|不)(?:输出|返回|提取)?(?:全文结构|全文|正文|其他内容)))*[。.!]?"


def requested_front_fields(request):
    """A whole, explicitly bounded read; never narrow a full structure request."""
    text = re.sub(r"\s+", "", request).strip()
    match = re.fullmatch(_FRONT_PREFIX + rf"(?P<roles>{_FRONT_TOKEN}(?:{_FRONT_SEP}{_FRONT_TOKEN})*)" + _FRONT_SUFFIX,
                         text, re.I)
    if match:
        return tuple(dict.fromkeys(_FRONT_NAMES[token] for token in re.findall(_FRONT_TOKEN, match["roles"])))
    return ()


def unbound_front_request(request):
    """Do not turn a partly understood field selection into a full-text disclosure."""
    text = re.sub(r"\s+", "", request)
    # A document *mentioned* as the full source is not authority to return it;
    # "提取全文，包括摘要" is, while "从全文中提取摘要" is a selection.
    full = (r"(?:全文结构|文档结构|论文结构|完整结构|段落角色|完整索引|全文索引|全文内容|"
            r"完整内容|所有内容|全部内容|全篇内容|所有段落|全部段落|"
            r"(?:全文|全稿|全篇)(?=$|[。，,;；、.!]|包括|包含|以及|和))")
    if re.search(r"(?:仅|只)(?:输出|返回|显示|列出|给我|需(?:要)?)" + _FRONT_TOKEN, text):
        return True  # explicit narrow output plus an unbound extra clause
    if re.search(full, text) and not re.search(
            r"(?:不要|不需(?:要)?|无需|不必|不)(?:再)?(?:提取|返回|输出|读取|检查)?" + full, text):
        return False
    return bool(re.search(_FRONT_VERB, text, re.I) and re.search(_FRONT_TOKEN, text, re.I))


def check_readonly_docx(source):
    """Cheap envelope check only. Do not enumerate paragraphs or read other stories here."""
    path = Path(source)
    if path.suffix.lower() != ".docx":
        raise ValueError("Attach a saved DOCX manuscript, not a PDF, PPTX or renamed input")
    try:
        with ZipFile(path) as archive:
            entries = [item for item in archive.infolist() if item.filename == "word/document.xml"]
            if len(entries) != 1 or not entries[0].file_size or entries[0].flag_bits & 1:
                raise ValueError("The DOCX must contain one readable Word main-document part")
            # Stop at the Word root; the executor subsequently verifies the actual document.
            with archive.open(entries[0]) as part:
                first = next(etree.iterparse(part, events=("start",), resolve_entities=False,
                                             no_network=True), None)
                if first is None or first[1].tag != W + "document":
                    raise ValueError("The DOCX main part is not a Word document")
    except (BadZipFile, etree.XMLSyntaxError) as exc:
        raise ValueError("The supplied DOCX is not a readable Word package") from exc


_ABSTRACT_END_REVIEW = ("Multiple unmarked paragraphs follow an abstract heading up to the end of the main story. "
                        "Confirm its end or use an explicit abstract style.")


_TABLE_FRONT_REVIEW = ("Front-matter-like text was found in a table cell only. "
                       "Confirm the exact cell if this is a front-page layout table; "
                       "table data is not manuscript-level metadata by default.")


def table_front_candidate(row):
    """A cell label/style identifies its contents, not their document-level ownership."""
    return row.get("container") == "table_cell" and row["role"] in _FRONT_ROLES


def _front_matter(paragraphs, roles):
    result = {role: [] for role in roles}
    for row in paragraphs:
        role = row["role"]
        if role in result and not table_front_candidate(row):
            pattern = _FRONT_STRIP.get(role, r"^(?:abstract|摘要|keywords?|关键词|authors?|作者(?:信息)?)\s*[:：]\s*")
            result[role].append(re.sub(pattern, "", row["text"].strip(), flags=re.IGNORECASE))
    return result


def build_index(source, *, front_fields=(), native_refs=False, revision_preflight=False):
    path, data, archive = _archive(source)
    with archive:
        root = etree.fromstring(archive.read("word/document.xml"))
        styles = _styles(archive)
        paragraphs = _paragraphs(root, styles, *_cascade(archive), citation_scope=not front_fields)
        if front_fields:
            if not isinstance(front_fields, (list, tuple)) or any(k not in _FRONT_ROLES for k in front_fields):
                raise ValueError("Unknown front-matter field selection")
            selected = _front_matter(paragraphs, front_fields)
            review = {row["role"]: _TABLE_FRONT_REVIEW for row in paragraphs
                      if table_front_candidate(row) and row["role"] in selected and not selected[row["role"]]}
            if "abstract" in selected and any(row.get("uncertain_abstract_end") for row in paragraphs):
                selected["abstract"] = []
                review["abstract"] = _ABSTRACT_END_REVIEW + " The uncertain range is not returned."
            return {"schema": "scientific-manuscript-front-fields-v1", "source": str(path),
                    "source_sha256": hashlib.sha256(data).hexdigest(), "requested_fields": list(selected),
                    "front_matter": selected, "not_identified": [k for k, v in selected.items() if not v and k not in review],
                    **({"needs_review": review} if review else {}),
                    "scope": "selected authored front matter; no rewriting, Word field refresh or full structural audit"}
        tables = _tables(root, paragraphs)
        from word_tables import table_position_review
        table_review = table_position_review(root.find(W+"body"))
        fields = _fields_report(root)
        refs = {}
        if revision_preflight:
            from word_revision_inventory import inspect
            refs["submission_markup"] = inspect(archive, root)
        if native_refs:
            from word_ref_audit import inspect_local_refs
            refs["native_word_references"] = inspect_local_refs(root)
        embedded = _ole_report(root)
        hyperlinks = _hyperlinks(root, _document_relationships(archive))
        text_boxes = _text_boxes_report(root)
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
                                  "moveFrom", "moveTo", "txbxContent", "hyperlink", "object", "sdt",
                                  "bookmarkStart", "commentReference", "sectPr")
        }
        counts = Counter(etree.QName(n).localname for n in root.iter() if n.tag in tracked_tags)
    role_counts = Counter(row["role"] for row in paragraphs if row["text"].strip())

    return {
        "schema": "scientific-manuscript-semantics-v1",
        "source": str(path),
        "source_sha256": hashlib.sha256(data).hexdigest(),
        "paragraphs": paragraphs,
        "front_matter": _front_matter(paragraphs, _FRONT_ROLES),
        **({"front_matter_review": {"abstract": _ABSTRACT_END_REVIEW + " Full index retains provisional role candidates, not a confirmed abstract."}}
           if any(row.get("uncertain_abstract_end") for row in paragraphs) else {}),
        "tables": tables,
        **({"table_position_review":table_review} if table_review else {}),
        "fields": fields, **refs,
        "embedded_objects": embedded,
        "hyperlinks": hyperlinks,
        "text_boxes": text_boxes,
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
            "text_box_paragraph_count": sum(row["container"] == "text_box" for row in paragraphs),
            "field_count": len(fields),
            "embedded_object_count": len(embedded),
            "hyperlink_count": len(hyperlinks),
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
