# SPDX-License-Identifier: MIT
"""Locate embedded scientific illustrations and isolate selected shared pictures."""

import posixpath
import re
from copy import deepcopy

from native_scripts import W
from office_output import serialize, xml
from origin_package import A, P, R, relationships

WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
PIC = "{http://schemas.openxmlformats.org/drawingml/2006/picture}"


def ordinary_inline_docpr(p):
    """Identify the original metadata element, not a display name or media alias."""
    if p is None or p.tag!=W+"p" or p.getparent() is None or p.getparent().tag!=W+"body":return None
    # A floating anchor, text box, OLE preview, multiple pictures or a diagram
    # embedded inside text cannot be inferred to be the caption's figure.
    children=[n for n in p if n.tag not in (W+"pPr",W+"bookmarkStart",W+"bookmarkEnd")]
    content=[n for r in children for n in r if n.tag!=W+"rPr" and not (n.tag==W+"t" and not (n.text or "").strip())]
    if any(r.tag!=W+"r" for r in children) or len(content)!=1 or content[0].tag!=W+"drawing":return None
    if any(n.tag in {W+k for k in ("vanish","webHidden","specVanish","rPrChange")} for r in children for n in r.iter()):
        return None
    drawing=content[0];inline=drawing.find(WP+"inline")
    if inline is None or len(drawing)!=1:return None
    graphics=inline.findall(A+"graphic")
    if len(graphics)!=1 or len(graphics[0].findall(A+"graphicData"))!=1:return None
    graphic=graphics[0].find(A+"graphicData")
    if graphic is None or graphic.get("uri")!=PIC[1:-1] or len(graphic)!=1 or graphic[0].tag!=PIC+"pic":
        return None  # a chart, OLE preview or group with one picture is not an ordinary picture
    props=inline.findall(WP+"docPr")
    if len(props)!=1:return None
    pr=props[0];blips=list(inline.iter(A+"blip"))
    if len(blips)!=1 or blips[0].getparent().tag!=PIC+"blipFill":return None
    return pr if (pr.get("name") or "").strip() else None


def word_drawing_id(raw):
    """Bounded unsigned XML integer; compare numeric, not lexical identities."""
    if not isinstance(raw,str):return None
    raw=raw.strip(" \t\r\n")
    if not re.fullmatch(r"[+-]?[0-9]+",raw):return None
    digits=raw.lstrip("+-").lstrip("0")
    if not digits:return 0
    if raw.startswith("-") or len(digits)>10:return None
    value=int(digits)
    return value if value<=4294967295 else None


def _word(root, spec):
    if "drawing_id" in spec:
        wanted=spec["drawing_id"];name=spec.get("name")
        if (type(wanted) is not int or not 0<=wanted<=4294967295 or not isinstance(name,str)
                or not name.strip() or {"bookmark","slide","part"}.intersection(spec)):
            raise ValueError("Pair an exact Word drawing name with a valid main-story drawing ID")
        hits=[]
        for prop in root.iter(WP+"docPr"):
            identity=word_drawing_id(prop.get("id"))
            if identity==wanted:hits.append(prop)
            elif identity is None and prop.get("name")==name:
                raise ValueError("A same-name drawing has a missing or unsupported ID")
        if len(hits)!=1 or hits[0].get("name")!=name:
            raise ValueError("No unique saved Word drawing ID/name pair in the main document part")
        pr=hits[0];inline=pr.getparent();p=next(pr.iterancestors(W+"p"),None)
        if ordinary_inline_docpr(p) is not pr:
            raise ValueError("Numbered edit requires one ordinary inline picture at the verified occurrence")
        from native_scripts import protected_runs
        if next(pr.iterancestors(W+"r"),None) in protected_runs(root):
            raise ValueError("A field or revision owns this picture occurrence")
        if (any(n.get("hidden","0") not in ("0","false","off") for n in inline.iter(WP+"docPr",PIC+"cNvPr"))
                or any(n.get("noSelect","0") not in ("0","false","off") for n in inline.iter(A+"picLocks",A+"graphicFrameLocks"))):
            raise ValueError("The saved Word drawing is hidden or locked against selection")
        images=list(inline.iter(A+"blip"))
    elif "bookmark" in spec:
        from manuscript_objects import _structure

        nodes, _, _, bookmarks = _structure(root)
        target = bookmarks.get(spec["bookmark"].casefold())
        if not target:
            raise ValueError("Unknown or ambiguous image bookmark")
        images = [n for n in nodes[target[1] + 1 : target[2]] if n.tag == A + "blip"]
    else:
        matches = [
            n.getparent()
            for n in root.iter(WP + "docPr")
            if n.get("name") == spec["name"]
        ]
        if len(matches) != 1 or matches[0].tag not in (WP + "inline", WP + "anchor"):
            raise ValueError("Select one named Word drawing")
        images = list(matches[0].iter(A + "blip"))
    if (
        len(images) != 1
        or images[0].getparent().tag != PIC + "blipFill"
        or any(
            n.tag
            in {
                W + "del",
                W + "moveFrom",
                W + "object",
                W + "txbxContent",
                W + "ins",
                W + "moveTo",
            }
            or (isinstance(n.tag, str) and n.tag.endswith("}AlternateContent"))
            for n in images[0].iterancestors()
        )
    ):
        raise ValueError("Select one ordinary Word picture")
    return images[0]


def _slide(archive, number):
    main = "ppt/presentation.xml"
    pages = list(xml(archive.read(main)).find(P + "sldIdLst"))
    if type(number) is not int or not 1 <= number <= len(pages):
        raise ValueError("Select an existing slide and named picture")
    page, kind = relationships(archive, main)[pages[number - 1].get(R + "id")]
    if kind != "slide":
        raise ValueError("Missing presentation slide")
    return page


def _ppt(root, name):
    matches = []
    for picture in root.iter(P + "pic"):
        identity = picture.find(P + "nvPicPr/" + P + "cNvPr")
        if identity is not None and identity.get("name") == name:
            matches.append(picture)
    if len(matches) != 1 or any(
        n.tag in (P + "oleObj", P + "graphicFrame")
        or (isinstance(n.tag, str) and n.tag.endswith("}AlternateContent"))
        for n in matches[0].iterancestors()
    ):
        raise ValueError("Select one existing standalone slide picture")
    return matches[0].find(P + "blipFill/" + A + "blip")


def locate(archive, spec, changes=None):
    """Resolve against the original package, retaining prior edits to the owner XML."""
    selector = spec.get("bookmark", spec.get("name"))
    if not isinstance(selector, str) or not selector.strip():
        raise ValueError("Select a named picture or bookmark")
    ppt = "slide" in spec
    if ppt and "drawing_id" in spec:raise ValueError("drawing_id is a Word-only picture identity")
    owner = _slide(archive, spec["slide"]) if ppt else "word/document.xml"
    root = xml(changes[owner] if changes and owner in changes else archive.read(owner))
    image = _ppt(root, spec["name"]) if ppt else _word(root, spec)
    if (
        image is None
        or image.get(R + "link")
        or any(
            n.tag.endswith("}svgBlip") for n in image.iter() if isinstance(n.tag, str)
        )
    ):
        raise ValueError("Use an embedded raster picture")
    part, kind = relationships(archive, owner).get(image.get(R + "embed"), (None, None))
    if kind != "image":
        raise ValueError("Missing embedded image")
    return owner, root, image, part


def isolate(archive, spec, changes, reserved, original):
    """Fork the media and relationship of one occurrence. Leave other users intact."""
    owner, root, image, part = locate(archive, spec, changes)
    if part != original:
        raise ValueError("Target image occurrence changed")
    folder, name = posixpath.split(owner)
    rels_path = posixpath.join(folder, "_rels", name + ".rels")
    rels = xml(changes[rels_path] if rels_path in changes else archive.read(rels_path))
    current = [r for r in rels if r.get("Id") == image.get(R + "embed")]
    if len(current) != 1:
        raise ValueError("Ambiguous picture relationship")
    taken = {r.get("Id") for r in rels}
    number = 1
    while f"rId{number}" in taken:
        number += 1
    rid = f"rId{number}"
    ext = posixpath.splitext(part)[1]
    prefix = posixpath.dirname(part) + "/image"
    number = 1
    while (new := f"{prefix}{number}{ext}").casefold() in reserved:
        number += 1
    reserved.add(new.casefold())
    fresh = deepcopy(current[0])
    fresh.set("Id", rid)
    fresh.set("Target", posixpath.relpath(new, folder))
    rels.append(fresh)
    image.set(R + "embed", rid)
    changes[owner] = serialize(root)
    changes[rels_path] = serialize(rels)
    # Some Office producers declare media per part instead of by extension.
    ct = "[Content_Types].xml"
    types = xml(changes[ct] if ct in changes else archive.read(ct))
    declared = [n for n in types if n.get("PartName") == "/" + part]
    if declared:
        node = deepcopy(declared[0])
        node.set("PartName", "/" + new)
        types.append(node)
        changes[ct] = serialize(types)
    elif not any(
        n.get("Extension", "").casefold() == ext[1:].casefold() for n in types
    ):
        raise ValueError("Missing image content type")
    return new
