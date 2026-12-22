# SPDX-License-Identifier: MIT
"""Locate embedded scientific illustrations and isolate selected shared pictures."""

import posixpath
from copy import deepcopy

from native_scripts import W
from office_output import serialize, xml
from origin_package import A, P, R, relationships

WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
PIC = "{http://schemas.openxmlformats.org/drawingml/2006/picture}"


def _word(root, spec):
    if "bookmark" in spec:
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
