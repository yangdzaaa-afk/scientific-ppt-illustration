# SPDX-License-Identifier: MIT
"""Read exactly the saved Origin copy enclosed by a named Word main-story bookmark."""
from hashlib import sha256
import re
from struct import error as StructError
from zipfile import BadZipFile
from zlib import error as CompressionError

from lxml import etree
from manuscript_semantics import OFFICE, VML, W
from native_chart_evidence import PackageEvidence
from origin_package import MC, R, contents

_MAIN = "word/document.xml"
_REL = R[1:-1] + "/"
_CLASS = re.compile(r"Origin(?:Pro)?(?:[0-9]+)?\.Graph(?:\.\d+)?", re.I)
_OLE_TYPE = "application/vnd.openxmlformats-officedocument.oleObject"


def bookmarked(archive, root, names):
    from manuscript_objects import _structure
    nodes, order, _, marks = _structure(root)
    names_in_zip = archive.namelist()
    reader = PackageEvidence(archive.read, set(names_in_zip), lambda k: archive.getinfo(k).file_size)
    from native_scripts import protected_runs
    blocked = None
    results, cache = {}, {}
    for name in names:
        if name not in marks:
            results[name] = {"state": "unresolved_bookmark"}
            continue
        _, start, end = marks[name]
        scope = nodes[start+1:end]
        objects = [n for n in scope if n.tag == W+"object"]
        if not any(o.get("ProgID", "").lower().startswith("origin")
                   for n in objects for o in n.iter(OFFICE+"OLEObject")):
            results[name] = {"state": "no_enclosed_origin"}
            continue
        obj = objects[0]
        if blocked is None:
            try:
                blocked = protected_runs(root)
            except ValueError:
                blocked = False  # Malformed field scope: do not infer the displayed object.
        run = next(obj.iterancestors(W+"r"), None)
        if (blocked is False or run is None or run in blocked or len(objects) != 1 or any(order.get(n, end) >= end for n in obj.iter())
                or any(n.tag in (W+"ins", W+"moveTo", W+"fldSimple", MC+"AlternateContent")
                       for n in obj.iterancestors())
                or any(n.tag == MC+"AlternateContent" for n in obj.iter())):
            results[name] = {"state": "ambiguous_or_managed_object_scope"}
            continue
        if obj not in cache:
            try:
                if len(reader.names) != len(names_in_zip):
                    raise ValueError("duplicate_package_parts")
                cache[obj] = _read_object(reader, obj)
            except (KeyError, OSError, BadZipFile, ValueError, RuntimeError,
                    etree.LxmlError, CompressionError, StructError, ImportError) as exc:
                # Never interpret a missing/linked/invalid source as changed data.
                reason = str(exc) if type(exc) is ValueError else "unreadable_saved_origin_copy"
                cache[obj] = {"state": "unverified", "reason": reason}
        results[name] = cache[obj]
    return results


def _read_object(reader, obj):
    oles, shapes = obj.findall(OFFICE+"OLEObject"), obj.findall(VML+"shape")
    if (len(oles) != 1 or len(shapes) != 1 or len(list(obj.iter(OFFICE+"OLEObject"))) != 1
            or len(list(obj.iter(VML+"imagedata"))) != 1):
        raise ValueError("unsupported_word_ole_representation")
    ole, shape = oles[0], shapes[0]
    if not _CLASS.fullmatch(ole.get("ProgID", "")):
        raise ValueError("unsupported_origin_class")
    if ole.get("Type", "").lower() != "embed" or ole.get("Link") is not None:
        raise ValueError("linked_or_unknown_origin_not_inspected")
    if not shape.get("id") or shape.get("id") != ole.get("ShapeID"):
        raise ValueError("origin_preview_shape_not_bound")
    images = shape.findall(VML+"imagedata")
    if len(images) != 1 or images[0].get("src") or ole.get("DrawAspect", "Content") != "Content":
        raise ValueError("unsupported_origin_preview")
    part = reader._target(_MAIN, ole.get(R+"id"), _REL+"oleObject")
    if reader._type(part) != _OLE_TYPE:
        raise ValueError("unexpected_ole_content_type")
    payload = contents(reader._read(part, 32*1024**2))
    if not payload.startswith(b"CPYUA"):
        raise ValueError("unrecognized_saved_origin_project")
    preview = reader._target(_MAIN, images[0].get(R+"id"), _REL+"image")
    mime = reader._type(preview) or ""
    if not mime.startswith("image/"):
        raise ValueError("unexpected_preview_content_type")
    image = reader._read(preview, 16*1024**2)
    emf = mime.lower() in {"image/emf", "image/x-emf"}
    if not image or (emf and image[40:44] != b" EMF"):
        raise ValueError("invalid_saved_preview")
    if not emf:
        known = (mime == "image/png" and image.startswith(b"\x89PNG\r\n\x1a\n")
                 or mime == "image/jpeg" and image.startswith(b"\xff\xd8")
                 or mime in {"image/wmf", "image/x-wmf"} and image[:4] in
                 {b"\xd7\xcd\xc6\x9a", b"\x01\x00\x09\x00", b"\x02\x00\x09\x00"})
        if not known:
            raise ValueError("unsupported_saved_preview")
    return {"state": "saved_copy", "prog_id": ole.get("ProgID"),
            "contents_sha256": sha256(payload).hexdigest(),
            "preview_sha256": sha256(image).hexdigest(), "preview_type": mime,
            "emf": emf}


def compare_copy(fact, graph):
    result = {"word": fact, "status": "unverified"}
    if (fact["state"] != "saved_copy" or graph is None
            or not _CLASS.fullmatch(graph.get("progId", ""))):
        return result
    same = fact["contents_sha256"] == graph["contents_sha256"]
    preview = ("same" if fact["preview_sha256"] == graph["emf_sha256"] else "different"
               ) if fact["emf"] else "different_format_not_compared"
    result.update(expected_contents_sha256=graph["contents_sha256"],
                  expected_emf_sha256=graph["emf_sha256"], contents_equal=same,
                  emf_comparison=preview, status="saved_contents_match")
    if not same or preview == "different":
        result["status"] = "different_saved_copy_or_preview"
    return result
