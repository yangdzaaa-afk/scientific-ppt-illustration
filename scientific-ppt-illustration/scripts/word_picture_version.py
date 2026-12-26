# SPDX-License-Identifier: MIT
"""Compare saved image resources at retained Word drawing IDs; never render or fetch links."""
from collections import Counter
from zipfile import BadZipFile
from zlib import error as CompressionError

from lxml import etree
from native_chart_evidence import PackageEvidence
from native_scripts import W, protected_runs
from office_pictures import A, PIC, R, WP, ordinary_inline_docpr, word_drawing_id

_MAIN = "word/document.xml"
_IMAGE_REL = R[1:-1] + "/image"
_TYPES = {"image/png": (b"\x89PNG\r\n\x1a\n",), "image/jpeg": (b"\xff\xd8\xff",),
          "image/tiff": (b"II*\x00", b"MM\x00*"), "image/gif": (b"GIF87a", b"GIF89a"),
          "image/bmp": (b"BM",)}
_DPI = "{http://schemas.microsoft.com/office/drawing/2010/main}useLocalDpi"
_BOUNDARY = ("Saved embedded raster bytes at retained, unique main-story inline drawing ID/name pairs. "
             "Part names or relationship IDs alone are not changes. Does not bind a caption, compare "
             "appearance, cropping, represented science or external content; no application opened.")


def _ordinary_blip(drawing):
    path = WP+"inline/"+A+"graphic/"+A+"graphicData/"+PIC+"pic/"+PIC+"blipFill/"+A+"blip"
    rows = drawing.findall(path)
    if len(rows) != 1:
        raise ValueError("unproved_picture_source")
    blip = rows[0]
    if blip.get(R+"link") is not None or any(n.tag.endswith("}AlternateContent") for n in drawing.iter()
                                             if isinstance(n.tag, str)):
        raise ValueError("linked_or_alternative_representation_not_compared")
    # Common Word authoring metadata is not an alternate image. An unknown
    # extension can carry an SVG, another resource or an alternative rendering.
    for exts in blip.findall(A+"extLst"):
        if any(e.tag != A+"ext" or len(e) != 1 or e[0].tag != _DPI or e[0].attrib.keys() != ["val"]
               or e[0].get("val") not in {"0","1","true","false"} or len(e[0]) for e in exts):
            raise ValueError("linked_or_alternative_representation_not_compared")
    if any(n.tag.endswith("}svgBlip") for n in blip.iter() if isinstance(n.tag,str)):
        raise ValueError("linked_or_alternative_representation_not_compared")
    return blip


def snapshot(archive, root, nodes, media):
    """Reuse the version comparison's media hashes and one relationship/field inventory."""
    pictures = [d for d in nodes if d.tag == W+"drawing" and any(
        g.get("uri") == PIC[1:-1] or g.find(PIC+"pic") is not None for g in d.iter(A+"graphicData"))]
    if not pictures:
        return {}, []
    props = list(root.iter(WP+"docPr"))
    ids = Counter(word_drawing_id(p.get("id")) for p in props)
    bad_names = {p.get("name") for p in props if word_drawing_id(p.get("id")) is None}
    names = archive.namelist()
    reader = PackageEvidence(archive.read, set(names), lambda part: archive.getinfo(part).file_size)
    duplicate = len(names) != len(reader.names)
    try:
        blocked = protected_runs(root)
    except ValueError:
        blocked = None
    found, pending, parts, paragraphs = {}, [], {}, {}
    for occurrence, drawing in enumerate(pictures, 1):
        p = next(drawing.iterancestors(W+"p"), None)
        if p not in paragraphs:
            paragraphs[p] = ordinary_inline_docpr(p)
        pr = paragraphs[p]
        fact = {"occurrence": occurrence}
        if pr is None or pr.getparent().getparent() is not drawing:
            pending.append(dict(fact, reason="not_one_ordinary_inline_picture")); continue
        key = word_drawing_id(pr.get("id")), pr.get("name")
        fact.update(drawing_id=key[0], name=key[1])
        if key[0] is None or ids[key[0]] != 1 or key[1] in bad_names:
            pending.append(dict(fact, reason="unproved_saved_drawing_identity")); continue
        try:
            if blocked is None or drawing.getparent() in blocked:
                raise ValueError("field_or_revision_scope_not_compared")
            if duplicate:
                raise ValueError("duplicate_package_parts")
            blip = _ordinary_blip(drawing)
            part = reader._target(_MAIN, blip.get(R+"embed"), _IMAGE_REL)
            if part not in parts:
                mime = reader._type(part)
                if part not in media or mime not in _TYPES:
                    raise ValueError("unsupported_internal_raster_part")
                # media already hashes these exact package bytes. Read only the signature here.
                with archive.open(part) as image:
                    if not image.read(8).startswith(_TYPES[mime]):
                        raise ValueError("unsupported_internal_raster_signature")
                parts[part] = {"part": part, "sha256": media[part], "content_type": mime}
            found[key] = parts[part]
        except (ValueError, KeyError, OSError, BadZipFile, RuntimeError, etree.LxmlError, CompressionError) as exc:
            pending.append(dict(fact, reason=str(exc) if type(exc) is ValueError else "unreadable_picture_relationship"))
    return found, pending


def changes(before, after):
    old, old_pending = before
    new, new_pending = after
    if not (old or new or old_pending or new_pending):
        return {}
    def identity(key):
        return {"drawing_id": key[0], "name": key[1]}
    pending = [dict(row, version=role) for role, rows in (("before",old_pending), ("after",new_pending))
               for row in rows]
    changes = []
    for key in old.keys() & new.keys():
        if old[key]["sha256"] != new[key]["sha256"]:
            changes.append(dict(identity(key), kind="different_saved_image_bytes", before=old[key], after=new[key]))
    changes.sort(key=lambda row: row["drawing_id"])
    # New IDs and regenerated names are not stable evidence that two specific images replaced one another.
    for role, slots, other in (("before",old,new), ("after",new,old)):
        for key in sorted(slots.keys() - other.keys()):
            pending.append(dict(identity(key), version=role, reason="no_verified_counterpart_with_same_id_and_name"))
    a = [k for k in old if k in new]
    b = [k for k in new if k in old]
    if a != b:
        changes.append({"kind":"relative_order_of_retained_picture_slots",
                        "before":[identity(k) for k in a], "after":[identity(k) for k in b]})
    return {"picture_binding_changes": changes, "unverified_picture_bindings": pending,
            "picture_binding_scope": _BOUNDARY}
