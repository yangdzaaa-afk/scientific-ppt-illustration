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
from manuscript_semantics import _CAPTION, A, M, W, _visible_text
from word_tables import three_line, select_table

WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
PIC = "{http://schemas.openxmlformats.org/drawingml/2006/picture}"
FIGURE_URI = "http://schemas.openxmlformats.org/drawingml/2006/picture"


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


def protected(root, omit_drawings=frozenset()):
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
    result, drawings = [], 0
    for n in root.iter():
        if n.tag == W + "drawing":
            if drawings in omit_drawings:
                drawings += 1
                continue
            drawings += 1
        if n.tag in watched:
            result.append(etree.tostring(n, method="c14n", exclusive=True))
    return result


def refresh_toc(data):
    """Update the table of contents only, on a staged copy in private Word."""
    from office_session import word_session
    from word_chapter_toc import chapter_toc_scope

    saved=Document(BytesIO(data)).element
    if chapter_toc_scope(saved.body)!={"chapter":1,"caption":0}:
        raise ValueError("chapter_toc_refresh_scope: only one verified chapter TOC and no caption directories may be refreshed")
    from word_revision_inventory import inspect
    with ZipFile(BytesIO(data)) as archive:
        markup=inspect(archive,saved)
        if (markup["unresolved_revision_elements"] or markup["track_changes_setting"] not in {"off","absent"}
                or any(n.get(W+"fldLock","off") not in {"0","off","false"}
                       for n in saved.iter(W+"fldChar",W+"fldSimple"))):
            raise ValueError("chapter_toc_refresh_scope: existing revisions, tracking or locked fields require manual Word review")

    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "contents.docx"
        path.write_bytes(data)
        with word_session() as word:
            doc = word.Documents.Open(
                str(path), ReadOnly=False, AddToRecentFiles=False, Visible=False
            )
            try:
                if doc.TablesOfContents.Count!=1 or doc.TablesOfFigures.Count:
                    raise ValueError("Word did not confirm exactly one chapter TOC without any table of figures")
                if doc.TrackRevisions:
                    raise ValueError("Chapter TOC refresh will not disable collaborative Track Changes")
                for toc in doc.TablesOfContents:
                    toc.Update()
                    doc.Repaginate()
                    toc.UpdatePageNumbers()
                    if not toc.Range.Text.strip() or not toc.Range.Fields.Count:
                        raise ValueError("No chapter entries in the updated TOC")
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
            prop.insert_element_before(numbers, "w:pgNumType", "w:cols", "w:formProt", "w:vAlign", "w:noEndnote",
                                       "w:titlePg", "w:textDirection", "w:bidi", "w:rtlGutter", "w:docGrid", "w:printerSettings", "w:sectPrChange")
        if step:
            numbers.set(W + "countBy", str(step))
            numbers.set(W + "restart", "continuous")
        elif numbers is not None:
            prop.remove(numbers)


def _content_box(section):
    """Return printable width and height in EMU using Word's usual defaults if absent."""
    values = (section.page_width, section.page_height, section.left_margin,
              section.right_margin, section.top_margin, section.bottom_margin)
    page_w, page_h, left, right, top, bottom = (
        int(value) if value is not None else int(Mm(default))
        for value, default in zip(
            values, (210, 297, 25.4, 25.4, 25.4, 25.4), strict=True
        )
    )
    width, height = page_w - left - right, page_h - top - bottom
    width -= int(section.gutter or 0)
    cols = section._sectPr.find(W + "cols")
    if cols is not None:
        explicit = [int(c.get(W + "w")) * 635 for c in cols.findall(W + "col")
                    if c.get(W + "w")]
        count = int(cols.get(W + "num", "1"))
        if count < 1:
            raise ValueError("Invalid Word column count")
        if explicit and cols.get(W + "equalWidth", "1") in {"0", "false", "off"}:
            # Actual page layout is host-only. Fit to the narrowest declared
            # column rather than silently assuming the full page width.
            width = min(width, *explicit)
        elif count > 1:
            gutter = int(cols.get(W + "space", "720")) * 635
            width = (width - (count - 1) * gutter) // count
    if width <= 0 or height <= 0:
        raise ValueError("No printable area for figure layout")
    return width, height


def _picture_paragraph(paragraph):
    """Describe a paragraph holding only one unrotated inline picture, else explain why not."""
    props = paragraph.find(W + "pPr")
    if paragraph.find(".//" + W + "drawing") is None:
        return None, None
    if props is not None and props.find(W + "pPrChange") is not None:
        return None, "paragraph_format_revision"
    drawings = []
    for child in paragraph:
        if child.tag == W + "pPr":
            continue
        if child.tag in {
            W + "bookmarkStart", W + "bookmarkEnd", W + "commentRangeStart",
            W + "commentRangeEnd", W + "proofErr",
        }:
            continue
        if child.tag != W + "r":
            return None, "mixed_content"
        for node in child:
            if node.tag == W + "rPr":
                continue
            if node.tag == W + "drawing":
                drawings.append(node)
            elif node.tag == W + "lastRenderedPageBreak":
                continue
            else:
                return None, "mixed_content"
    if len(drawings) != 1:
        return None, "mixed_content"
    drawing = drawings[0]
    inlines = drawing.findall(WP + "inline")
    if len(drawing) != 1 or len(inlines) != 1:
        return None, "floating_or_complex_drawing"
    inline = inlines[0]
    graphic = inline.find(A + "graphic/" + A + "graphicData")
    if graphic is None or graphic.get("uri") != FIGURE_URI:
        return None, "not_picture"
    pictures = graphic.findall(PIC + "pic")
    if len(pictures) != 1:
        return None, "not_picture"
    picture = pictures[0]
    transform = picture.find(PIC + "spPr/" + A + "xfrm")
    extent = inline.find(WP + "extent")
    shape_extent = transform.find(A + "ext") if transform is not None else None
    if extent is None or shape_extent is None:
        return None, "unsupported_transform"
    try:
        cx, cy = int(extent.get("cx")), int(extent.get("cy"))
        sx, sy = int(shape_extent.get("cx")), int(shape_extent.get("cy"))
    except (TypeError, ValueError):
        return None, "unsupported_transform"
    if (cx, cy) != (sx, sy) or cx <= 0 or cy <= 0:
        return None, "inconsistent_extent"
    return {
        "drawing": drawing, "extent": extent, "shape_extent": shape_extent,
        "size": (cx, cy),
    }, None


def _drawing_signature(node):
    """Fingerprint a drawing while masking only its extent values."""
    copy = deepcopy(node)
    for item in copy.iter(WP + "extent", A + "ext"):
        if item.get("cx") is not None:
            item.set("cx", "0")
            item.set("cy", "0")
    return etree.tostring(copy, method="c14n", exclusive=True)


def _figure_plan(doc, root, rules):
    """Plan alignment and proportional down-scaling for body-level inline pictures."""
    if (not isinstance(rules, dict) or not rules
            or rules.keys() - {"align", "fit", "max_width_ratio", "max_height_ratio"}):
        raise ValueError("Invalid figure layout rules")
    if "align" in rules and rules["align"] not in ("left", "center", "right"):
        raise ValueError("Use left, center or right for figure alignment")
    if "fit" in rules and type(rules["fit"]) is not bool:
        raise ValueError("fit must be a boolean")
    for key in ("max_width_ratio", "max_height_ratio"):
        if key in rules and (
            type(rules[key]) not in (int, float) or not 0 < rules[key] <= 1
        ):
            raise ValueError("Figure fit ratios must be in (0, 1]")
    fit = rules.get("fit", "max_width_ratio" in rules or "max_height_ratio" in rules)
    if not fit and "align" not in rules:
        raise ValueError("Specify figure alignment or fit")
    width_ratio = rules.get("max_width_ratio", 1.0)
    height_ratio = rules.get("max_height_ratio", 1.0)
    plans, skipped, boxes = [], [], {}
    body = root.find(W + "body")
    drawings = {node: index for index, node in enumerate(root.iter(W + "drawing"))}
    section_index, number = 0, 0
    for child in body:
        if child.tag != W + "p":
            continue
        number += 1
        info, reason = _picture_paragraph(child)
        if info is None:
            if reason:
                skipped.append({"paragraph": number, "reason": reason})
        else:
            item = {"paragraph": number, "p": child, "align": None,
                    "resize": None, "ordinal": drawings[info["drawing"]]}
            if "align" in rules:
                current = child.find(W + "pPr/" + W + "jc")
                previous = current.get(W + "val") if current is not None else None
                if previous != rules["align"]:
                    item["align"] = rules["align"]
                    item["previous_alignment"] = previous
            if fit:
                section = doc.sections[min(section_index, len(doc.sections) - 1)]
                if section_index not in boxes:
                    boxes[section_index] = _content_box(section)
                content_width, content_height = boxes[section_index]
                cx, cy = info["size"]
                scale = min(
                    1.0, content_width * width_ratio / cx,
                    content_height * height_ratio / cy,
                )
                if scale < 1 - 1e-9:
                    nx, ny = max(1, round(cx * scale)), max(1, round(cy * scale))
                    item["resize"] = {
                        "extent": info["extent"], "shape_extent": info["shape_extent"],
                        "from": (cx, cy), "to": (nx, ny), "scale": scale,
                    }
                    item["signature"] = _drawing_signature(info["drawing"])
            if item["align"] is not None or item["resize"] is not None:
                plans.append(item)
        if child.find(W + "pPr/" + W + "sectPr") is not None:
            section_index += 1
    return plans, skipped


def _apply_figures(plans):
    for item in plans:
        if item["align"] is not None:
            props = item["p"].get_or_add_pPr()
            align = props.find(W + "jc")
            if align is None:
                align = OxmlElement("w:jc")
                props.insert_element_before(
                    align, "w:textDirection", "w:textAlignment", "w:textboxTightWrap",
                    "w:outlineLvl", "w:divId", "w:cnfStyle", "w:rPr", "w:sectPr", "w:pPrChange",
                )
            align.set(W + "val", item["align"])
        if item["resize"] is not None:
            resize = item["resize"]
            for key in ("cx", "cy"):
                resize["extent"].set(key, str(resize["to"][0 if key == "cx" else 1]))
                resize["shape_extent"].set(key, str(resize["to"][0 if key == "cx" else 1]))


def _figure_report(plans, skipped):
    return {
        "aligned": [
            {"paragraph": item["paragraph"], "alignment": item["align"],
             "previous": item["previous_alignment"]}
            for item in plans if item["align"] is not None
        ],
        "resized": [
            {"paragraph": item["paragraph"], "from_emu": list(item["resize"]["from"]),
             "to_emu": list(item["resize"]["to"]),
             "scale": round(item["resize"]["scale"], 6)}
            for item in plans if item["resize"] is not None
        ],
        "skipped": skipped,
    }


def _verify_resized(result, plans):
    drawings = list(result.element.iter(W + "drawing"))
    for item in plans:
        if item["resize"] is None:
            continue
        ordinal = item["ordinal"]
        if ordinal >= len(drawings):
            raise ValueError("Figure drawing moved after layout")
        drawing = drawings[ordinal]
        if _drawing_signature(drawing) != item["signature"]:
            raise ValueError("Unexpected change to figure drawing")
        extent = drawing.find(WP + "inline/" + WP + "extent")
        if extent is None or (int(extent.get("cx")), int(extent.get("cy"))) != item["resize"]["to"]:
            raise ValueError("Figure extent verification failed")


def _append_story_paragraph(story):
    paragraphs = story.paragraphs
    # A table-only story or a paragraph containing a field/content control
    # is not empty just because python-docx exposes no ordinary text runs.
    if not paragraphs or any(n.tag!=W+"pPr" for n in paragraphs[-1]._p) or paragraphs[-1]._p.getnext() is not None:
        return story.add_paragraph()
    return paragraphs[-1]


def _has_page_field(story):
    from word_page_fields import has_standalone_page
    return has_standalone_page(story)


def apply_layout(raw, rules):
    if not rules or rules.keys() - {"sections", "tables", "chapters", "toc", "refresh_chapter_toc", "pagination", "figures"}:
        raise ValueError("Unknown or empty layout rules")
    if "refresh_chapter_toc" in rules and ("toc" not in rules or type(rules["refresh_chapter_toc"]) is not bool):
        raise ValueError("refresh_chapter_toc requires a toc rule and an explicit boolean")
    doc = Document(BytesIO(raw))
    root = doc.element
    original_root = deepcopy(root)
    text = _visible_text(root)
    report = {"tables": [], "sections": [], "chapters": [], "toc": None}
    from word_section_stories import StoryScope, has_line
    stories = StoryScope(doc, rules.get("sections", []))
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
            part = stories.default_part(i,kind)
            satisfied = kind not in spec or (spec[kind] and has_line(part,spec[kind]))
            if satisfied and (not number or part is not None and _has_page_field(part.element)):
                continue  # Includes inherited labels/number fields, with no new story/link.
            stories.isolate_explicit_alias(doc,section,i,kind,part)
            area = getattr(section, kind)
            if area.is_linked_to_previous and i > 1 and part is not None:
                if not stories.initial_simple(i,kind,label_authorized=kind in spec):
                    raise ValueError("section_story_scope: 继承的页眉/页脚并非可安全独立替换的空白或单行文字；"
                                     "请在 Word 核对或在所属节明确处理，保留原有域、图像与修订。")
            area.is_linked_to_previous = False
            stories.remember(i,kind,area.part)
            if kind in spec and spec[kind] not in [p.text for p in area.paragraphs]:
                _append_story_paragraph(area).add_run(spec[kind])
            if number and not _has_page_field(area._element):
                p = _append_story_paragraph(area)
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
    # Plan against the final page dimensions, margins and column layout.
    figure_plans, figure_skipped = (
        _figure_plan(doc, root, rules["figures"]) if "figures" in rules else ([], [])
    )
    omitted = frozenset(item["ordinal"] for item in figure_plans if item["resize"] is not None)
    before = protected(original_root, omitted)
    if "figures" in rules:
        report["figures"] = _figure_report(figure_plans, figure_skipped)
    for spec in rules.get("tables", []):
        i = spec["index"]
        if (
            type(i) is not int
            or i < 1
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
            select_table(root.find(W+"body"), i), **{k: v for k, v in spec.items() if k != "index"}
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
    if figure_plans:
        _apply_figures(figure_plans)
    if "toc" in rules:
        level = rules["toc"]
        if type(level) is not int or not 1 <= level <= 9:
            raise ValueError("Select TOC levels 1 to 9")
        from word_chapter_toc import chapter_toc_scope
        scope=chapter_toc_scope(root.body)
        report["toc_scope"]={"existing_chapter":scope["chapter"],"preserved_caption_directories":scope["caption"]}
        if not scope["chapter"]:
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
        original = set(old.namelist())
        members = dict.fromkeys(old.namelist() + new.namelist())
        same_payloads = len(members) == len(original) == len(old.infolist())
        story_writes=stories.package_writes(doc,old,new)
        for k in members:
            use = k in {
                "word/document.xml",
                "word/_rels/document.xml.rels",
                "[Content_Types].xml",
            } or (
                re.fullmatch(r"word/(header|footer)\d+\.xml", k) and k in new.namelist()
            )
            use=story_writes.get(k,use)
            z = new if use or k not in old.namelist() else old
            data = z.read(k)
            if same_payloads and z is new and data != old.read(k):
                same_payloads = False
            dest.writestr(deepcopy(z.getinfo(k)), data)
    result = Document(BytesIO(out.getvalue()))
    if checked := stories.verify(result, _has_page_field):
        report["section_story_scope"]=checked
    if report["toc"] and not same_payloads:
        if chapter_toc_scope(result.element.body)!={"chapter":1,"caption":scope["caption"]}:
            raise ValueError("Saved chapter or caption directory inventory changed unexpectedly")
    after = protected(result.element, omitted)
    if report["toc"] == "inserted":
        after = after[1:]
    if before != after or text != _visible_text(result.element):
        raise ValueError("Body text, fields or protected structures changed")
    _verify_resized(result, figure_plans)
    # python-docx supplies fresh ZIP entry times even for identical XML. Only
    # reuse original bytes after verifying every selected payload and new member,
    # including header/footer stories, and after the normal protection checks.
    return (raw if same_payloads else out.getvalue()), report
