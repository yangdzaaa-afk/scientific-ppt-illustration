# SPDX-License-Identifier: MIT
"""Apply role-specific Word styles with reversible formatting revisions."""

from __future__ import annotations

import hashlib
import re
from copy import deepcopy
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.shared import Pt
from lxml import etree
from manuscript_constraints import by_role, correction, paragraph_values
from manuscript_semantics import (
    M,
    W,
    _cascade,
    _properties,
    _ABSTRACT_END_REVIEW,
    _TABLE_FRONT_REVIEW,
    table_front_candidate,
    build_index,
    run_properties,
)
from manuscript_spec import load_spec

_PARTS = ("word/document.xml", "word/styles.xml")
_ALIGN = {"left": WD_ALIGN_PARAGRAPH.LEFT, "center": WD_ALIGN_PARAGRAPH.CENTER,
          "right": WD_ALIGN_PARAGRAPH.RIGHT, "both": WD_ALIGN_PARAGRAPH.JUSTIFY}
_RUN = {"font_candidates": "rFonts", "size_pt": "sz", "bold": "b", "italic": "i"}
_PARA = {"alignment", "line_spacing", "first_line_indent_pt", "hanging_indent_pt",
         "before_pt", "after_pt"}
_PARA_FLAGS = {"keep_with_next": "keepNext", "keep_together": "keepLines",
               "widow_control": "widowControl", "page_break_before": "pageBreakBefore"}


def _format_style(style, rule):
    if not rule or rule.keys() - (_PARA | _RUN.keys() | _PARA_FLAGS.keys()):
        raise ValueError(f"Empty or unsupported formatting rule: {rule}")
    font, para = style.font, style.paragraph_format
    if "font_candidates" in rule:
        names = rule["font_candidates"]
        if not isinstance(names, list) or not names or not all(isinstance(n, str) and n.strip() for n in names):
            raise ValueError("Expected font candidates")
        font.name = names[0]
        style.element.rPr.rFonts.set(W + "eastAsia", names[0])
    for key in ("bold", "italic"):
        if key in rule:
            if type(rule[key]) is not bool:
                raise TypeError("Expected boolean font flags")
            setattr(font, key, rule[key])
    for key in _PARA_FLAGS:
        if key in rule:
            if type(rule[key]) is not bool:
                raise TypeError("Expected boolean paragraph flags")
            setattr(para, key, rule[key])
    for key in ("line_spacing", "size_pt", "before_pt", "after_pt", "first_line_indent_pt", "hanging_indent_pt"):
        if key in rule and (type(rule[key]) not in (int, float) or not 0 <= rule[key] <= 1000
                            or (key in ("line_spacing", "size_pt") and rule[key] == 0)):
            raise ValueError(f"Invalid {key}")
    if "size_pt" in rule:
        font.size = Pt(rule["size_pt"])
    if "alignment" in rule:
        para.alignment = _ALIGN[rule["alignment"]]
    if "line_spacing" in rule:
        para.line_spacing = float(rule["line_spacing"])
    if "before_pt" in rule:
        para.space_before = Pt(rule["before_pt"])
    if "after_pt" in rule:
        para.space_after = Pt(rule["after_pt"])
    if "first_line_indent_pt" in rule and "hanging_indent_pt" in rule:
        raise ValueError("Conflicting indents")
    if "first_line_indent_pt" in rule:
        para.first_line_indent = Pt(rule["first_line_indent_pt"])
    if "hanging_indent_pt" in rule:
        para.left_indent = Pt(rule["hanging_indent_pt"])
        para.first_line_indent = -para.left_indent


def _protected(root, *, field_boundaries=None):
    """Track field depth across paragraphs and whitelist only direct plain runs."""
    blocked, safe = {}, {}
    depth = 0
    tags = {W + name for name in (
        "drawing", "object", "pict", "vertAlign", "position", "rStyle", "ins", "del", "moveFrom",
        "moveTo", "fldSimple", "instrText", "sdt", "hyperlink", "pPrChange", "rPrChange", "sectPr",
        "footnoteReference", "endnoteReference", "bookmarkStart", "bookmarkEnd", "sym",
    )}
    for i, p in enumerate(root.iter(W + "p"), 1):
        entered = depth
        if p.getparent().tag != W + "body":
            blocked[i] = "nested"
        safe[i] = []
        if depth:
            blocked[i] = "field"
        for node in p.iter():
            if node.tag == W + "r" and node.getparent() is p:
                fonts = node.find(W + "rPr/" + W + "rFonts")
                symbol = fonts is not None and any(v.lower() in {"symbol", "wingdings", "webdings"}
                                                   for v in fonts.attrib.values())
                if symbol:
                    blocked.setdefault(i, "symbol")
                if (not depth and not symbol and node.find(W + "t") is not None
                        and all(c.tag in {W + "t", W + "rPr"} for c in node)
                        and not any(child.tag in tags for child in node.iter())):
                    safe[i].append(node)
            if node.tag == W + "fldChar":
                if next(node.iterancestors(W + "p")) is not p:
                    continue
                blocked[i] = "field"
                event = node.get(W + "fldCharType")
                depth += (event == "begin") - (event == "end")
                if depth < 0:
                    raise ValueError("Field ends before it starts")
            elif node.tag in tags or node.tag in {M + "oMath", M + "oMathPara"}:
                blocked.setdefault(i, etree.QName(node).localname)
        if field_boundaries is not None and (entered or depth):
            field_boundaries.add(i)
    if depth:
        raise ValueError("Unclosed Word field")
    return blocked, safe


def _format_run(run, rule):
    """Apply only character properties in mixed content, leaving its base style intact."""
    from docx.text.run import Run

    native = Run(run, None)
    props = run.get_or_add_rPr()
    if "font_candidates" in rule:
        fonts = props.get_or_add_rFonts()
        for name in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme"):
            fonts.attrib.pop(W + name, None)
        native.font.name = rule["font_candidates"][0]
        fonts.set(W + "eastAsia", rule["font_candidates"][0])
    if "size_pt" in rule:
        native.font.size = Pt(rule["size_pt"])
    for flag in ("bold", "italic"):
        if flag in rule:
            setattr(native.font, flag, rule[flag])


def _clear_overrides(props, rule):
    for key, tag in _RUN.items():
        if key in rule and (node := props.find(W + tag)) is not None:
            props.remove(node)
    for key, tag in _PARA_FLAGS.items():
        if key in rule and (node := props.find(W + tag)) is not None:
            props.remove(node)
    if "alignment" in rule and (jc := props.find(W + "jc")) is not None:
        props.remove(jc)
    for key, tag, attributes in (
        ("line_spacing", "spacing", ("line", "lineRule")),
        ("before_pt", "spacing", ("before", "beforeLines", "beforeAutospacing")),
        ("after_pt", "spacing", ("after", "afterLines", "afterAutospacing")),
        ("first_line_indent_pt", "ind", ("firstLine", "hanging", "firstLineChars", "hangingChars")),
        ("hanging_indent_pt", "ind", ("firstLine", "hanging", "left", "start", "firstLineChars", "hangingChars")),
    ):
        if key in rule and (node := props.find(W + tag)) is not None:
            for name in attributes:
                node.attrib.pop(W + name, None)
            if not node.attrib:
                props.remove(node)


def _xml(node):
    return etree.tostring(node, method="c14n", exclusive=True)


def _verify(original, candidate, changed, created, effects_part=None):
    """Reject just this pass in memory and compare every document node and package part."""
    parts = (*_PARTS, effects_part) if effects_part else _PARTS
    with ZipFile(BytesIO(original)) as before, ZipFile(BytesIO(candidate)) as after:
        if before.namelist() != after.namelist() or any(
                before.read(k) != after.read(k) for k in before.namelist() if k not in parts):
            raise ValueError("Unexpected package change")
        for part in parts:
            old, new = (etree.fromstring(z.read(part)) for z in (before, after))
            if part != "word/document.xml":
                installed = []
                for node in list(new.findall(W + "style")):
                    if node.get(W + "styleId") in created:
                        installed.append(node.get(W + "styleId"))
                        new.remove(node)
                if len(installed) != len(created) or set(installed) != created:
                    raise ValueError(f"Generated native styles missing or duplicated in {part}")
            else:
                for tag in ("pPrChange", "rPrChange"):
                    for mark in list(new.iter(W + tag)):
                        key = mark.get(W + "id")
                        if key not in changed:
                            continue
                        props = mark.getparent()
                        if changed[key]:
                            props.getparent().replace(props, deepcopy(mark[0]))
                        else:
                            props.getparent().remove(props)
            if _xml(old) != _xml(new):
                raise ValueError(f"Formatting reversal mismatch in {part}")


def _direct_spacing_requested(request):
    """An explicit paragraph-spacing value is not a request to edit style definitions."""
    text=re.sub(r"\s+"," ",(request or "").casefold())
    text=re.sub(r"(?:保留|保持|不改动|不修改)\s*(?:已有|原有|原|作者)?\s*样式(?:定义)?(?:不变)?"
                r"|(?:preserve|retain|keep) (?:the )?(?:existing |author.s )?style definitions?(?: unchanged)?","",text)
    if re.search(r"样式|style|(?:不要|不改|不设|禁止|不使用|保持原|do not |keep original )[^，,;；。]{0,12}(?:行距|spacing)",text):
        return None
    values={"单":1.,"双":2.,"两":2.,"single":1.,"double":2.}
    cn=r"(?:段落(?:行距)?|正文行距)\s*(?:采用|设为|改为|调整为|使用|用)?\s*(单|双|两|[0-9]+(?:[.][0-9]+)?)\s*倍(?:行距)?"
    en=r"paragraph (?:line )?spacing (?:to |at |of |is )?(single|double|[0-9]+(?:[.][0-9]+)?)"
    picked={values[t] if t in values else float(t) for t in re.findall(cn,text)+re.findall(en,text)}
    return picked.pop() if len(picked)==1 else None


def _local_text_spacing(p):
    """Only ordinary runs, intact local field triplets and native math; never edit their contents."""
    allowed={W+k for k in ("rPr","t","instrText","fldChar")}
    field, evidence = None, False
    for child in p:
        if child.tag==W+"pPr":
            if child.find(W+"sectPr") is not None or child.find(W+"pPrChange") is not None:return False
        elif child.tag==W+"r":
            if any(n.tag not in allowed for n in child) or child.find(W+"rPr/"+W+"rPrChange") is not None:return False
            props=child.find(W+"rPr")
            if props is not None and any(n.tag in {W+"rStyle",W+"position",W+"vanish",W+"specVanish"} for n in props):return False
            fonts=child.find(W+"rPr/"+W+"rFonts")
            if fonts is not None and any(v.casefold() in {"symbol","wingdings","webdings"} for v in fonts.attrib.values()):return False
            for n in child:
                if n.tag==W+"instrText":
                    if field!="code":return False
                    evidence |= bool((n.text or "").strip())
                elif n.tag==W+"t" and field=="result":
                    evidence |= bool(n.text)
                elif n.tag==W+"fldChar":
                    event=n.get(W+"fldCharType")
                    if event=="begin" and field is None:field,evidence="code",False
                    elif event=="separate" and field=="code" and evidence:field,evidence="result",False
                    elif event=="end" and field=="result" and evidence:field,evidence=None,False
                    else:return False
        elif child.tag==M+"oMath":
            if field is not None:return False
            for n in child.iter():
                if n.tag.startswith(M):continue
                if (not n.tag.startswith(W) or n.tag==W+"rPrChange" or
                        (n.tag!=W+"rPr" and next(n.iterancestors(W+"rPr"),None) is None)):
                    return False
        else:return False
    return field is None


def apply_styles(source, spec, destination, *, profile=None, allow_host=False, request_text=None, explicit_front_roles=()):
    source, destination = Path(source), Path(destination)
    if destination.suffix.lower() != ".docx" or destination.exists() or destination.is_symlink():
        raise ValueError("Supply a new DOCX path")
    if request_text and ("行号" in request_text or "逐行编号" in request_text):
        from word_line_start import apply as apply_numbering, requested
        if requested(request_text):
            return apply_numbering(source,spec,destination,request_text,allow_host)
    selected = load_spec(spec, name=profile)
    rules = by_role(selected)
    for role, fields in selected.get("roles", {}).items():
        if fields.keys() - (_PARA | _RUN.keys() | _PARA_FLAGS.keys()):
            raise ValueError(f"Unsupported formatting rule for {role}")
    index = build_index(source)
    if explicit_front_roles:
        rows = index["paragraphs"]
        if "abstract" in explicit_front_roles and any(row.get("uncertain_abstract_end") for row in rows):
            raise ValueError("abstract: " + _ABSTRACT_END_REVIEW)
        nested_only = ({r["role"] for r in rows if table_front_candidate(r) and r["text"].strip()}
                       - {r["role"] for r in rows if r["container"] == "body" and r["text"].strip()})
        if unresolved := nested_only.intersection(explicit_front_roles):
            raise ValueError(", ".join(sorted(unresolved)) + ": " + _TABLE_FRONT_REVIEW)
    raw = source.read_bytes()
    if hashlib.sha256(raw).hexdigest() != index["source_sha256"]:
        raise ValueError("Source changed during inspection")
    layout = None
    if "layout" in selected:
        from manuscript_semantics import _paragraphs, _styles
        from word_layout import apply_layout

        raw, layout = apply_layout(raw, selected["layout"])
        with ZipFile(BytesIO(raw)) as archive:
            index["paragraphs"] = _paragraphs(etree.fromstring(archive.read(_PARTS[0])),
                                              _styles(archive), *_cascade(archive))
    document = Document(BytesIO(raw))
    with ZipFile(BytesIO(raw)) as archive:
        cascade, _ = _cascade(archive)
    root = document.element
    field_boundaries=set()
    blocked, safe = _protected(root, field_boundaries=field_boundaries)
    styles = {style.style_id: style for style in document.styles if style.type == WD_STYLE_TYPE.PARAGRAPH}
    default = document.styles.default(WD_STYLE_TYPE.PARAGRAPH)
    used = {s.style_id for s in document.styles}
    fresh = {}
    effects = None
    effects_loaded = False
    permit_spacing=_direct_spacing_requested(request_text)
    def load_effects():
        nonlocal effects, effects_loaded
        if not effects_loaded:
            from word_generated_styles import linked
            with ZipFile(BytesIO(raw)) as src:
                effects = linked(src, document.styles.element)
            effects_loaded = True
            if effects:
                used.update(effects.reserved)
        return effects

    revisions = {}
    serial = max((int(e.get(W + "id")) for e in root.iter() if (e.get(W + "id") or "").isdigit()), default=0)
    date = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    def mark(props, previous, existed):
        key = str(serial + len(revisions) + 1)
        change = OxmlElement("w:" + etree.QName(props).localname + "Change")
        for attr, value in (("id", key), ("author", "Scientific PPT Illustration"), ("date", date)):
            change.set(W + attr, value)
        change.append(previous)
        props.append(change)
        revisions[key] = existed

    applied = []
    matched = 0
    validated = set()
    for row, p in zip(index["paragraphs"], list(root.iter(W + "p")), strict=True):
        i, role = row["paragraph"], row["role"]
        if role in rules and row.get("uncertain_abstract_end"):
            blocked[i] = _ABSTRACT_END_REVIEW
            continue
        if not row["text"].strip() or role not in rules or table_front_candidate(row):
            continue
        matched += 1
        base = styles.get(row["style_id"]) if row["style_id"] else default
        if base is None:
            blocked[i] = "unknown style"
            continue
        fields = rules[role]
        actual = paragraph_values(row)
        rule = {k: value for k, constraint in fields.items() if k in _PARA
                and (value := correction(actual[k], constraint)) is not None}
        if p.getparent().tag != W + "body" or p.find(W + "pPr/" + W + "pPrChange") is not None:
            continue
        inherited = cascade.get(None, {}) | cascade.get(base.style_id, {})
        effective = inherited | _properties(p)
        for key, tag in _PARA_FLAGS.items():
            if key not in fields:
                continue
            constraint = fields[key]
            want = constraint["value"]
            if type(want) is not bool:
                raise ValueError(f"Expected a boolean for {key}")
            if constraint.get("conflict") or constraint["strength"] != "required":
                continue
            current = effective.get(tag)
            if key == "widow_control" and current is None:
                current = True
            if bool(current) != want:
                rule[key] = want
        heading = re.fullmatch(r"heading([1-9])", role)
        desired_outline = str(int(heading[1]) - 1) if heading else None
        outline_needed = desired_outline is not None and effective.get("outlineLvl") != desired_outline
        changes = {}
        for run in safe[i]:
            observed = run_properties(run, effective, cascade)
            changes[run] = {k: value for k, constraint in fields.items() if k in _RUN
                            and (value := correction(observed[k], constraint)) is not None}
        if not rule and not outline_needed and not any(changes.values()):
            continue
        if i not in blocked and changes:
            # A single native style may repair every run, but never flatten
            # multiple legal sizes or fonts in the same paragraph.
            for field in fields.keys() & _RUN.keys():
                targets = [change.get(field) for change in changes.values()]
                target = targets[0]
                if target is not None and all(v == target for v in targets):
                    rule[field] = target
                    for change in changes.values():
                        del change[field]
            fixed = fields.get("size_pt")
            if (rule and fixed and fixed["kind"] == "fixed" and fixed["strength"] == "required"
                    and not fixed.get("conflict") and "size_pt" not in rule
                    and not any("size_pt" in change for change in changes.values())):
                rule["size_pt"] = fixed["value"]
        count = 0
        for run, change in changes.items():
            if not change:
                continue
            signature = repr(change)
            if signature not in validated:
                _format_style(Document().styles["Normal"], change)
                validated.add(signature)
            existed = run.rPr is not None
            previous = deepcopy(run.get_or_add_rPr())
            if rule and i not in blocked:
                _clear_overrides(run.rPr, rule)
            _format_run(run, change)
            if _xml(run.rPr) != _xml(previous):
                mark(run.rPr, previous, existed)
                count += 1
        # A primary-only author style cannot be mirrored in the effects part.
        # For an expressly authorized absolute line height, retain the style
        # and change just the same paragraph's direct spacing, not any payload.
        if (permit_spacing is not None and set(rule)=={"line_spacing"}
                and rule["line_spacing"]==permit_spacing and fields["line_spacing"]["kind"]=="fixed"
                and not outline_needed and not count and i not in field_boundaries
                and blocked.get(i) in {None,"field","vertAlign","oMath","instrText"}
                and _local_text_spacing(p)
                and (variant:=load_effects()) and variant.primary_only_custom_base(base.style_id)):
            from docx.text.paragraph import Paragraph
            existed = p.pPr is not None
            props = p.get_or_add_pPr()
            previous = deepcopy(props)
            Paragraph(p,None).paragraph_format.line_spacing = permit_spacing
            mark(props,previous,existed)
            applied.append({"paragraph":i,"role":role,"retained_style":base.style_id,
                            "direct_paragraph_spacing":permit_spacing,"protected_content":blocked.get(i),
                            "scope":"paragraph only; author style definitions unchanged"})
            continue
        if i in blocked or (not rule and not outline_needed):
            if count:
                applied.append({"paragraph": i, "role": role, "plain_runs": count,
                                "preserved": blocked.get(i),
                                "deferred": sorted(rule.keys() & (_PARA | set(_PARA_FLAGS)))})
            continue
        key = role, base.style_id, repr(sorted(rule.items()))
        if key not in fresh:
            load_effects()
            name = "SPI " + re.sub("[^a-zA-Z0-9]", "", role) + " " + str(len(fresh) + 1)
            while name in document.styles or name.replace(" ", "") in used or (effects and name.casefold() in effects.names):
                name += "X"
            style = document.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
            if style.style_id in used:
                raise ValueError("Style ID conflict")
            used.add(style.style_id)
            style.base_style = base
            native = dict(rule)
            for flag, toggle in (("bold", "b"), ("italic", "i")):
                if flag in native and inherited.get(toggle):
                    native[flag] = not native[flag]
            if native:
                _format_style(style, native)
            if desired_outline is not None and inherited.get("outlineLvl") != desired_outline:
                ppr = style.element.get_or_add_pPr()
                level = ppr.find(W + "outlineLvl")
                if level is None:
                    level = OxmlElement("w:outlineLvl")
                    ppr.insert_element_before(
                        level, "w:divId", "w:cnfStyle", "w:rPr", "w:sectPr", "w:pPrChange"
                    )
                level.set(W + "val", desired_outline)
            if effects:
                effects.append(style.element)
            fresh[key] = style.style_id
        existed = p.pPr is not None
        props = p.get_or_add_pPr()
        previous = deepcopy(props)
        props.get_or_add_pStyle().val = fresh[key]
        _clear_overrides(props, rule)
        if desired_outline is not None:
            direct = props.find(W + "outlineLvl")
            if direct is not None:
                props.remove(direct)
        mark(props, previous, existed)
        for run in p.findall(W + "r"):
            if changes.get(run):
                continue
            props = run.find(W + "rPr")
            if props is not None:
                previous = deepcopy(props)
                _clear_overrides(props, rule)
                if _xml(props) != _xml(previous):
                    mark(props, previous, True)
        applied.append({"paragraph": i, "role": role, "style": fresh[key]})
    if not matched and not layout and not selected.get("constraints") and not selected.get("policies"):
        raise ValueError("No unprotected paragraphs match the supplied role rules")
    buf = BytesIO()
    with ZipFile(BytesIO(raw)) as src, ZipFile(buf, "w") as dst:
        if len(set(src.namelist())) != len(src.namelist()) or not set(_PARTS) <= set(src.namelist()):
            raise ValueError("Expected unique DOCX parts including native styles")
        if any(k.startswith("_xmlsignatures/") for k in src.namelist()):
            raise ValueError("Cannot preserve a package signature after editing")
        for key in src.namelist():
            if key == _PARTS[0] or (key == _PARTS[1] and fresh):
                element = root if key == _PARTS[0] else document.styles.element
                data = etree.tostring(element, encoding="UTF-8", xml_declaration=True, standalone=True)
            elif fresh and effects and key == effects.path:
                data = etree.tostring(effects.root, encoding="UTF-8", xml_declaration=True, standalone=True)
            else:
                data = src.read(key)
            dst.writestr(deepcopy(src.getinfo(key)), data)
    _verify(raw, buf.getvalue(), revisions, set(fresh.values()), effects.path if effects else None)
    candidate = buf.getvalue() if revisions else raw
    refreshed = bool(layout and selected["layout"].get("refresh_chapter_toc"))
    if layout and layout["toc"] and request_text is not None:
        from word_chapter_toc import explicit_refresh
        if explicit_refresh(request_text)!=refreshed:
            raise ValueError("Chapter TOC refresh needs both an explicit refresh_chapter_toc rule and a separate affirmative request; no fields were updated")
    if refreshed:
        if not allow_host:
            raise ValueError("An explicit chapter TOC refresh requires --allow-host; no fields were updated")
        from word_layout import refresh_toc

        candidate = refresh_toc(candidate)
        layout["toc_updated"] = True
    Document(BytesIO(candidate))
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("xb") as out:
        out.write(candidate)
    return {"applied": applied, "protected": blocked, "revisions": len(revisions),
            "matched_paragraphs": matched, "unchanged": hashlib.sha256(candidate).hexdigest() == index["source_sha256"],
            "reversal_verified": not layout, "format_reversal_verified": not refreshed, "layout": layout,
            "review_required": True, "spec": selected["name"],
            "source_sha256": index["source_sha256"], "profile": selected.get("provenance")}


def journal_review_bundle(main, supplement, stage, request, *, local_style=None, style_source=None):
    """Format the main candidate and jointly check it with an untouched SI copy.

    The caller publishes the fresh staging directory only after every check succeeds.
    Paths saved in the report are relative to its final directory, not scratch files.
    """
    import json
    from shutil import copyfile

    from journal_library import lint_profile, profile
    from manuscript_lint import lint

    from journal_document_roles import verify_pair
    verify_pair(main, supplement)  # Also guard direct/other journal candidate writers.
    typography = local_style if local_style is not None else profile(request, part="main")
    checks = {p: lint_profile(request, part=p) for p in ("main", "si")}
    if not typography or not all(checks.values()):
        raise ValueError("No authorized formatting and joint review profiles for this scope")
    output, si = stage / "main.docx", stage / "SI.docx"
    formatted = apply_styles(main, None, output, profile=typography, request_text=request,
                             explicit_front_roles=local_style.get("roles", ()) if local_style else ())
    if style_source:
        formatted["typography_source"] = {"kind": "explicit_local_preference_not_journal_rule", **style_source}
    copyfile(supplement, si)
    from caption_bindings import journal_ref_roles
    native = journal_ref_roles(request)
    joint = lint(output, spec=checks["main"], companion=si, companion_spec=checks["si"],
                 native_refs="main" in native, companion_native_refs="si" in native)
    joint["source"], joint["companion"]["source"] = output.name, si.name
    report = {
        "schema": "scientific-journal-review-bundle-v1",
        "scope": "format main only; preserve SI byte-for-byte; review both with separate rules",
        "input_roles": {"main": {"name": Path(main).name, "sha256": formatted["source_sha256"]},
                        "si": {"name": Path(supplement).name, "sha256": joint["companion"]["source_sha256"]}},
        "format": formatted, "lint": joint, "review_required": True, "visual_validation": "not_run",
        "files": {"formatted_main": output.name, "unchanged_si": si.name, "joint_lint_report": "journal-review.json"},
    }
    if "submission_markup" in joint:
        report["review_copy"] = {"submission_readiness": "not_certified", "role": "formatted_review_candidate",
            "track_changes_setting": joint["submission_markup"]["track_changes_setting"],
            "unresolved_revision_elements": joint["submission_markup"]["unresolved_revision_elements"],
            "scope": "Track Changes off or no markup shown is not acceptance/rejection; SI remains unchanged."}
    (stage / "journal-review.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report
