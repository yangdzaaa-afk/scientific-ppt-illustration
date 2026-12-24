# SPDX-License-Identifier: MIT
"""Apply explicit document layout rules while retaining original package parts."""

import re
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.shared import Mm
from lxml import etree
from manuscript_semantics import _CAPTION, M, W, _visible_text
from word_tables import three_line


def field(p, code):
    for kind in ("begin", "separate", "end"):
        n = OxmlElement("w:fldChar")
        n.set(W + "fldCharType", kind)
        p.add_run()._r.append(n)
        if kind == "begin":
            n.set(W + "dirty", "true")
            instr = OxmlElement("w:instrText")
            instr.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            instr.text = " " + code + " "
            p.add_run()._r.append(instr)


def protected(root):
    tags = (
        "instrText",
        "drawing",
        "object",
        "pict",
        "gridSpan",
        "vMerge",
        "hMerge",
        "vertAlign",
        "fldSimple",
        "bookmarkStart",
        "bookmarkEnd",
        "commentRangeStart",
        "commentRangeEnd",
        "commentReference",
        "rPrChange",
        "pPrChange",
        "sectPrChange",
        "ins",
        "del",
        "moveFrom",
        "moveTo",
        "hyperlink",
        "footnoteReference",
        "endnoteReference",
    )
    watched = {W + tag for tag in tags} | {M + "oMath"}
    return [
        etree.tostring(n, method="c14n", exclusive=True)
        for n in root.iter()
        if n.tag in watched
    ]


def refresh_toc(data):
    """Update the table of contents only, on a staged copy in private Word."""
    from office_session import word_session

    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "contents.docx"
        path.write_bytes(data)
        with word_session() as word:
            doc = word.Documents.Open(
                str(path), ReadOnly=False, AddToRecentFiles=False, Visible=False
            )
            try:
                if not doc.TablesOfContents.Count:
                    raise ValueError("No native TOC found")
                tracking = doc.TrackRevisions
                doc.TrackRevisions = False
                for toc in doc.TablesOfContents:
                    toc.Update()
                    doc.Repaginate()
                    toc.UpdatePageNumbers()
                    if not toc.Range.Text.strip() or not toc.Range.Fields.Count:
                        raise ValueError("No chapter entries in the updated TOC")
                doc.TrackRevisions = tracking
                doc.Save()
            finally:
                doc.Close(False)
        updated = path.read_bytes()
    before, after = (Document(BytesIO(buf)) for buf in (data, updated))
    for tag in [
        W + "tbl",
        W + "drawing",
        W + "object",
        M + "oMath",
        W + "vertAlign",
        W + "sectPr",
        W + "commentReference",
        W + "footnoteReference",
        W + "endnoteReference",
        W + "ins",
        W + "del",
        W + "pPrChange",
        W + "rPrChange",
    ]:
        if len(list(before.element.iter(tag))) != len(list(after.element.iter(tag))):
            raise ValueError("Unexpected document object change after TOC update")

    def citations(d):
        # Long citation payloads may span several instrText runs.
        codes, stack = [], []
        for node in d.element.iter(W + "fldChar", W + "instrText", W + "fldSimple"):
            if node.tag == W + "fldSimple":
                codes.append(node.get(W + "instr", ""))
            elif node.tag == W + "instrText" and stack:
                stack[-1].append(node.text or "")
            elif node.get(W + "fldCharType") == "begin":
                stack.append([])
            elif node.get(W + "fldCharType") == "end" and stack:
                codes.append("".join(stack.pop()))
        return [s.strip() for s in codes if re.match(r"\s*(ADDIN|CITATION|BIBLIOGRAPHY|REF)\b", s, re.IGNORECASE)]

    if citations(before) != citations(after):
        raise ValueError("Citation field changed during TOC update")
    with ZipFile(BytesIO(data)) as src, ZipFile(BytesIO(updated)) as dst:
        for part in src.namelist():
            if part.startswith("word/embeddings/") and (part not in dst.namelist() or src.read(part) != dst.read(part)):
                raise ValueError("Embedded object changed during TOC update")
    return updated


def _pagination(doc, rules):
    if (not isinstance(rules, dict) or rules.keys() - {"keep_captions", "widow_control", "center_figures"}
            or any(type(value) is not bool for value in rules.values())):
        raise ValueError("Invalid pagination rules")
    changed = []
    for number, p in enumerate(doc.paragraphs, 1):
        node = p._p
        if node.find(W + "pPr/" + W + "pPrChange") is not None:
            continue
        original = etree.tostring(node)
        fmt = p.paragraph_format
        if "widow_control" in rules:
            fmt.widow_control = rules["widow_control"]
        picture = node.find(".//" + W + "drawing") is not None and not _visible_text(node).strip()
        if picture and rules.get("center_figures"):
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if rules.get("keep_captions"):
            following = node.getnext()
            if following is not None and picture and following.tag == W + "p":
                caption = _CAPTION.match(_visible_text(following))
                if caption and caption[1].casefold().startswith(("fig", "scheme")):
                    fmt.keep_with_next = True
            if caption := _CAPTION.match(_visible_text(node)):
                fmt.keep_together = True
                if following is not None and following.tag == W + "tbl" and caption[1].casefold() == "table":
                    fmt.keep_with_next = True
        if original != etree.tostring(node):
            changed.append(number)
    return changed


def _section_page(section, spec):
    if "page_mm" in spec:
        width, height = spec["page_mm"]
        if not all(type(v) in (int, float) and 20 <= v <= 550 for v in (width, height)):
            raise ValueError("Invalid page dimensions")
        section.page_width, section.page_height = Mm(width), Mm(height)
        section._sectPr.find(W + "pgSz").set(W + "orient", "landscape" if width > height else "portrait")
    prop = section._sectPr
    if "columns" in spec:
        count = spec["columns"]
        if type(count) is not int or not 1 <= count <= 12:
            raise ValueError("Invalid column count")
        cols = prop.find(W + "cols")
        if cols is None:
            cols = OxmlElement("w:cols")
            prop.insert_element_before(cols, "w:formProt", "w:vAlign", "w:docGrid", "w:sectPrChange")
        if cols.find(W + "col") is not None:
            raise ValueError("Preserve custom column widths")
        cols.set(W + "num", str(count))
    if "line_numbers" in spec:
        step = spec["line_numbers"]
        if type(step) is not int or not 0 <= step <= 100:
            raise ValueError("Invalid line number step")
        numbers = prop.find(W + "lnNumType")
        if numbers is None and step:
            numbers = OxmlElement("w:lnNumType")
            prop.insert_element_before(numbers, "w:pgNumType", "w:cols", "w:docGrid", "w:sectPrChange")
        if step:
            numbers.set(W + "countBy", str(step))
            numbers.set(W + "restart", "continuous")
        elif numbers is not None:
            prop.remove(numbers)


def apply_layout(raw, rules):
    if not rules or rules.keys() - {"sections", "tables", "chapters", "toc", "pagination"}:
        raise ValueError("Unknown or empty layout rules")
    doc = Document(BytesIO(raw))
    root = doc.element
    before = protected(root)
    text = _visible_text(root)
    report = {"tables": [], "sections": [], "chapters": [], "toc": None}
    if "pagination" in rules:
        report["pagination"] = _pagination(doc, rules["pagination"])
    seen = set()
    for spec in rules.get("sections", []):
        i = spec["index"]
        if (
            type(i) is not int
            or i in seen
            or not 1 <= i <= len(doc.sections)
            or spec.keys()
            - {"index", "margins_mm", "header", "footer", "page_number", "start",
               "line_numbers", "page_mm", "columns"}
        ):
            raise ValueError("Use distinct one-based sections")
        seen.add(i)
        section = doc.sections[i - 1]
        _section_page(section, spec)
        if "margins_mm" in spec:
            for side, v in zip(
                ("top", "right", "bottom", "left"), spec["margins_mm"], strict=True
            ):
                if type(v) not in (float, int) or not 0 <= v <= 100:
                    raise ValueError("Invalid margins")
                setattr(section, side + "_margin", Mm(v))
        if ("page_mm" in spec or "margins_mm" in spec) and (
            (section.left_margin or 0) + (section.right_margin or 0) >= (section.page_width or Mm(210))
            or (section.top_margin or 0) + (section.bottom_margin or 0) >= (section.page_height or Mm(297))
        ):
            raise ValueError("No printable area")
        for kind in ("header", "footer"):
            number = kind == "footer" and spec.get("page_number")
            if kind not in spec and not number:
                continue
            area = getattr(section, kind)
            if area.is_linked_to_previous and i > 1 and kind not in spec:
                if any(
                    re.search(r"\bPAGE\b", n.text or "", re.IGNORECASE)
                    for n in area._element.iter(W + "instrText")
                ):
                    continue
                if area.tables or any(p._p.findall(W + "r") for p in area.paragraphs):
                    raise ValueError(
                        "Supply the independent footer text or add numbering on its owner"
                    )
            area.is_linked_to_previous = False
            if kind in spec and spec[kind] not in [p.text for p in area.paragraphs]:
                p = area.paragraphs[-1]
                if len(p.runs) or len(p._p.findall(W + "hyperlink")):
                    p = area.add_paragraph()
                p.add_run(spec[kind])
            if number and not any(
                re.search(r"\bPAGE\b", n.text or "", re.IGNORECASE)
                for n in area._element.iter(W + "instrText")
            ):
                p = area.paragraphs[-1]
                if p.runs:
                    p = area.add_paragraph()
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                field(p, "PAGE")
        if "start" in spec:
            if type(spec["start"]) is not int or spec["start"] < 1:
                raise ValueError("Invalid page number")
            prop = section._sectPr
            n = prop.find(W + "pgNumType")
            if n is None:
                n = OxmlElement("w:pgNumType")
                prop.insert_element_before(n, "w:cols", "w:docGrid", "w:sectPrChange")
            n.set(W + "start", str(spec["start"]))
        report["sections"].append(i)
    for spec in rules.get("tables", []):
        i = spec["index"]
        if (
            type(i) is not int
            or not 1 <= i <= len(doc.tables)
            or i in report["tables"]
            or spec.keys()
            - {
                "index",
                "header_rows",
                "keep_rows",
                "numeric_columns",
                "rule_pt",
                "header_rule_pt",
            }
        ):
            raise ValueError("Use distinct top-level table indices")
        three_line(
            doc.tables[i - 1]._tbl, **{k: v for k, v in spec.items() if k != "index"}
        )
        report["tables"].append(i)
    for spec in rules.get("chapters", []):
        i, level = spec["paragraph"], spec["level"]
        if (
            type(i) is not int
            or type(level) is not int
            or not 1 <= i <= len(doc.paragraphs)
            or not 1 <= level <= 9
            or i in report["chapters"]
            or spec.keys() - {"paragraph", "level", "text", "page_break"}
        ):
            raise ValueError("Invalid chapter selector")
        p = doc.paragraphs[i - 1]
        if not p.text.strip() or p.text != spec["text"] or protected(p._p):
            raise ValueError("Chapter heading changed or contains protected markup")
        p.style = doc.styles[f"Heading {level}"]
        p.paragraph_format.keep_with_next = True
        if spec.get("page_break", False):
            p.paragraph_format.page_break_before = True
        report["chapters"].append(i)
    if "toc" in rules:
        level = rules["toc"]
        if type(level) is not int or not 1 <= level <= 9:
            raise ValueError("Select TOC levels 1 to 9")
        if not any(
            re.match(r"\s*TOC\b", n.text or n.get(W + "instr", ""), re.IGNORECASE)
            for n in root.iter()
            if n.tag in {W + "instrText", W + "fldSimple"}
        ):
            p = doc.add_paragraph()
            root.body.insert(0, p._p)
            field(p, f'TOC \\o "1-{level}" \\h \\z \\u')
            report["toc"] = "inserted"
        else:
            report["toc"] = "preserved"
    buf = BytesIO()
    doc.save(buf)
    out = BytesIO()
    with ZipFile(BytesIO(raw)) as old, ZipFile(buf) as new, ZipFile(out, "w") as dest:
        if any(k.startswith("_xmlsignatures/") for k in old.namelist()):
            raise ValueError("Cannot preserve digital signatures")
        for k in dict.fromkeys(old.namelist() + new.namelist()):
            use = k in {
                "word/document.xml",
                "word/_rels/document.xml.rels",
                "[Content_Types].xml",
            } or (
                re.fullmatch(r"word/(header|footer)\d+\.xml", k) and k in new.namelist()
            )
            z = new if use or k not in old.namelist() else old
            dest.writestr(deepcopy(z.getinfo(k)), z.read(k))
    result = Document(BytesIO(out.getvalue()))
    after = protected(result.element)
    if report["toc"] == "inserted":
        after = after[1:]
    if before != after or text != _visible_text(result.element):
        raise ValueError("Body text, fields or protected structures changed")
    return out.getvalue(), report
