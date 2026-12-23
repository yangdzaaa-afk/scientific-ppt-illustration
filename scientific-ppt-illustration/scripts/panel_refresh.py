# SPDX-License-Identifier: MIT
"""Fingerprint and refresh selected raster pictures or independent native groups."""

from collections import Counter
from io import BytesIO
from itertools import count
from pathlib import Path
from zipfile import ZipFile

from lxml import etree

from figure_panels import _remap_ids, _scale_text_and_strokes
from origin_package import A, P, R, digest, relationships, xml

DRAWINGS = {P + name for name in ("sp", "cxnSp", "grpSp")}
PROPERTIES = {P + name for name in ("nvGrpSpPr", "grpSpPr", "extLst")}


def _fingerprint(node):
    # Ignore the group's own name and position. A researcher can move or
    # rename a panel without authorizing a change to any of its contents.
    return digest(
        b"".join(
            etree.tostring(child, method="c14n", exclusive=True)
            for child in node
            if child.tag not in PROPERTIES
        )
    )


def _native(nodes):
    return all(
        node.tag in DRAWINGS
        and not any(
            el.tag in {P + "ph", P + "graphicFrame", P + "pic", P + "contentPart"}
            or any(attr.startswith(R) for attr in el.attrib)
            or (isinstance(el.tag, str) and el.tag.endswith("}AlternateContent"))
            for el in node.iter()
        )
        for node in nodes
    )


def inventory(path, slide, *, selected=None):
    """Read only the specified slide and requested raster parts, in presentation order."""
    from office_pictures import _slide

    with ZipFile(path) as package:
        if len(set(package.namelist())) != len(package.infolist()):
            raise ValueError("Ambiguous package entries")
        part = _slide(package, slide)
        tree = xml(package, part).find(P + "cSld/" + P + "spTree")
        rels, media, result = None, {}, {}
        for node in tree:
            if node.tag not in (P + "grpSp", P + "pic"):
                continue
            info = node.find(".//" + P + "cNvPr")
            key = int(info.get("id"))
            if selected is not None and key not in selected:
                continue
            if key in result:
                raise ValueError("Ambiguous panel shape ID")
            if node.tag == P + "pic":
                image = node.find(P + "blipFill/" + A + "blip")
                if (
                    image is None
                    or image.get(R + "link")
                    or any(
                        isinstance(n.tag, str) and n.tag.endswith("}svgBlip")
                        for n in image.iter()
                    )
                ):
                    continue
                if rels is None:
                    rels = relationships(package, part)
                target, kind = rels.get(image.get(R + "embed"), ("", ""))
                if kind != "image" or not target.lower().endswith(
                    (".png", ".jpg", ".jpeg")
                ):
                    continue
                if target not in media:
                    media[target] = digest(package.read(target))
                mode, pin = "image", media[target]
            else:
                nodes = [n for n in node if n.tag not in PROPERTIES]
                if not nodes or not _native(nodes):
                    continue
                mode, pin = "native", _fingerprint(node)
            result[key] = {
                "slide": slide,
                "name": info.get("name"),
                "shape_id": key,
                "kind": mode,
                "expected_sha256": pin,
            }
        return result


def _identities(nodes):
    from edit_native import _metadata

    for node in nodes:
        for identity in node.iter(P + "cNvPr"):
            role = _metadata(identity).get("id")
            key = (
                ("semantic", role)
                if isinstance(role, str) and role
                else ("name", identity.get("name"))
            )
            yield (identity.getparent().tag, *key), int(identity.get("id"))


def _stable_ids(root, old, new):
    original = list(_identities(old))
    donor = list(_identities(new))
    freq = Counter(k for k, _ in original)
    wanted = Counter(k for k, _ in donor)
    matches = {
        k: n for k, n in original if k[-1] and freq[k] == wanted[k] == 1 and n > 0
    }
    fresh = count(1 + max(int(n.get("id")) for n in root.iter(P + "cNvPr")))
    ids = [matches[k] if k in matches else next(fresh) for k, _ in donor]
    if max(ids, default=0) > 4294967295 or len(ids) != len(set(ids)):
        raise ValueError("Cannot allocate unambiguous PowerPoint shape IDs")
    return ids, len(matches)


def _donor(request):
    from office_pictures import _slide

    source = Path(request["native"])
    data = source.read_bytes()
    if source.suffix.lower() != ".pptx" or digest(data) != request["source_sha256"]:
        raise ValueError("Native donor fingerprint changed or file is not a PPTX")
    with ZipFile(BytesIO(data)) as archive:
        if len(archive.infolist()) != len(set(archive.namelist())):
            raise ValueError("Duplicate donor parts")
        page = xml(archive, _slide(archive, request.get("source_slide", 1)))
        dims = xml(archive, "ppt/presentation.xml").find(P + "sldSz")
        size = [int(dims.get(k)) for k in ("cx", "cy")]
    nodes = [
        n for n in page.find(P + "cSld/" + P + "spTree") if n.tag not in PROPERTIES
    ]
    if (
        not nodes
        or not _native(nodes)
        or min(size) <= 0
        or page.find(P + "timing") is not None
        or page.find(P + "cSld/" + P + "bg") is not None
    ):
        raise ValueError(
            "Use a self-contained native donor slide without media, placeholders, background or animations"
        )
    return nodes, size


def replace_group(root, row, group, request):
    """Replace drawing children in situ, preserving the outer object and z-order."""
    from edit_native import _check_group_members
    from figure_reflow import _validate_member
    from publication_layout import compact_group

    if (
        not isinstance(request, dict)
        or not {"native", "expected_sha256", "source_sha256"} <= request.keys()
        or request.keys()
        - {
            "native",
            "expected_sha256",
            "source_sha256",
            "compact_native",
            "source_slide",
        }
        or type(request.get("compact_native", False)) is not bool
    ):
        raise ValueError(
            "Pin the target contents and native slide source for replace_panel"
        )
    if not row["group"] or row["parent_path"]:
        raise ValueError("replace_panel requires an independent top-level native group")
    _validate_member(row, group, root)
    _check_group_members(root, [group])
    old = [n for n in group if n.tag not in PROPERTIES]
    xf = group.find(P + "grpSpPr/" + A + "xfrm")
    if not old or not _native(old) or xf.attrib:
        raise ValueError(
            "Replace only unrotated native groups with no embedded resources"
        )
    before = _fingerprint(group)
    if before != request["expected_sha256"]:
        raise ValueError(f"{row['name']}: panel content changed since registration")
    nodes, size = _donor(request)
    ids, retained = _stable_ids(root, old, nodes)
    _remap_ids(nodes, iter(ids))
    for n in old:
        group.remove(n)
    index = 2
    for child in nodes:
        group.insert(index, child)
        index += 1
    for tag, coord, dimensions in (
        ("chOff", ("x", "y"), [0, 0]),
        ("chExt", ("cx", "cy"), size),
    ):
        entry = xf.find(A + tag)
        if entry is None:
            entry = etree.SubElement(xf, A + tag)
        for name, value in zip(coord, dimensions, strict=True):
            entry.set(name, str(value))
    if request.get("compact_native"):
        box = compact_group(group, [0, 0, *size])
        if box:
            size = box[2:]
    target = row["bounds_emu"]
    # Pad the inner coordinate system instead of shrinking the outer window
    # on every revision when portrait and landscape donors alternate.
    factor = min(target[i + 2] / size[i] for i in (0, 1))
    off, extent = xf.find(A + "chOff"), xf.find(A + "chExt")
    for i, axis in enumerate(("x", "y")):
        full = round(target[i + 2] / factor)
        offset = int(off.get(axis)) - (full - size[i]) // 2
        if not 1 <= full <= 27273042316900 or round(size[i] * factor) < 1:
            raise ValueError("Native panel collapses at the current position")
        off.set(axis, str(offset))
        extent.set("c" + axis, str(full))
    for child in nodes:
        _scale_text_and_strokes(child, factor)
    return {
        "before_sha256": before,
        "after_sha256": _fingerprint(group),
        "source_sha256": request["source_sha256"],
        "before_emu": target,
        "after_emu": target,
        "retained_child_ids": retained,
        "drawing_count": len(ids),
    }
