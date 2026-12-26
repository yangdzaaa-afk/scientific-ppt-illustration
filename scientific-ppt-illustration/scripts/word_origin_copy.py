# SPDX-License-Identifier: MIT
"""Read saved Word main-story Origin objects without activating OLE or retrieving linked data."""
from collections import Counter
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


def _origin_object(node):
    return node.tag == W+"object" and any(
        o.get("ProgID", "").lower().startswith("origin") for o in node.iter(OFFICE+"OLEObject"))


class _WordCopyReader:
    """Open only the relationships of ordinary in-scope saved Word objects."""
    def __init__(self, archive, root):
        from native_scripts import protected_runs
        names = archive.namelist()
        self.reader = PackageEvidence(archive.read, set(names), lambda k: archive.getinfo(k).file_size)
        self.duplicate_parts = len(self.reader.names) != len(names)
        self.cache = {}
        try:
            self.blocked = protected_runs(root)
        except ValueError:
            self.blocked = None  # Malformed field scope: do not infer the displayed object.

    def read(self, obj):
        if obj in self.cache:
            return self.cache[obj]
        run = next(obj.iterancestors(W+"r"), None)
        if (self.blocked is None or run is None or obj.getparent() is not run or run in self.blocked
                or any(n.tag in {W+"ins", W+"moveTo", W+"fldSimple", MC+"AlternateContent"}
                       for n in obj.iterancestors())
                or any(n.tag == MC+"AlternateContent" for n in obj.iter())):
            return {"state": "ambiguous_or_managed_object_scope"}
        try:
            if self.duplicate_parts:
                raise ValueError("duplicate_package_parts")
            fact = _read_object(self.reader, obj)
        except (KeyError, OSError, BadZipFile, ValueError, RuntimeError,
                etree.LxmlError, CompressionError, StructError, ImportError) as exc:
            # Never interpret a missing/linked/invalid source as changed data.
            reason = str(exc) if type(exc) is ValueError else "unreadable_saved_origin_copy"
            fact = {"state": "unverified", "reason": reason}
        self.cache[obj] = fact
        return fact


def bookmarked(archive, root, names):
    from manuscript_objects import _structure
    nodes, order, _, marks = _structure(root)
    results, reader = {}, None
    for name in names:
        if name not in marks:
            results[name] = {"state": "unresolved_bookmark"}
            continue
        _, start, end = marks[name]
        objects = [n for n in nodes[start+1:end] if n.tag == W+"object"]
        if not any(_origin_object(n) for n in objects):
            results[name] = {"state": "no_enclosed_origin"}
        elif len(objects) != 1 or any(order.get(n, end) >= end for n in objects[0].iter()):
            results[name] = {"state": "ambiguous_or_managed_object_scope"}
        else:
            if reader is None:
                reader = _WordCopyReader(archive, root)
            results[name] = reader.read(objects[0])
    return results


def version_snapshot(archive, root, nodes):
    objects = [n for n in nodes if _origin_object(n)]
    if not objects:
        return {}, []
    # Native IDs must be independently unique, including against *non*-Origin
    # objects/shapes in this main story. Do not match captions, names or ordinal.
    ids = Counter(n.get("ObjectID") for n in nodes if n.tag == OFFICE+"OLEObject")
    shapes = Counter(n.get("id") for n in nodes if n.tag == VML+"shape")
    reader = _WordCopyReader(archive, root)
    slots, unresolved = {}, []
    for ordinal, obj in enumerate(objects, 1):
        oles = obj.findall(OFFICE+"OLEObject")
        oid = oles[0].get("ObjectID") if len(oles) == 1 else None
        sid = oles[0].get("ShapeID") if len(oles) == 1 else None
        shape = obj.find(VML+"shape")
        fact = reader.read(obj)
        if (not oid or not oid.strip() or not sid or not sid.strip() or ids[oid] != 1
                or shapes[sid] != 1 or shape is None or shape.get("id") != sid
                or fact["state"] == "ambiguous_or_managed_object_scope"):
            unresolved.append({"occurrence": ordinal, "object_id": oid, "shape_id": sid,
                               "reason": "unproved_saved_slot", "evidence": fact})
        else:
            slots[(oid, sid)] = fact
    return slots, unresolved


def version_changes(before, after):
    left, old_missing = before
    right, new_missing = after
    changes, unverified = [], []
    def identity(key):
        return {"object_id": key[0], "shape_id": key[1]}
    for role, slots, missing in (("before", left, old_missing), ("after", right, new_missing)):
        unverified.extend(dict(row, version=role) for row in missing)
        for key, fact in slots.items():
            if fact["state"] != "saved_copy":
                unverified.append(dict(identity(key), version=role, evidence=fact))
    for key in dict.fromkeys((*left, *right)):
        old, new = left.get(key), right.get(key)
        if old is None or new is None:
            # The ID may simply have been regenerated. Never say which unmatched
            # copy became another, or infer that its scientific values changed.
            role, fact = ("before", old) if old is not None else ("after", new)
            changes.append(dict(identity(key), kind="saved_identity_in_one_version",
                                version=role, evidence=fact))
        elif old["state"] == new["state"] == "saved_copy":
            delta = [k for k in ("contents_sha256", "preview_sha256", "preview_type", "prog_id")
                     if old[k] != new[k]]
            if delta:
                changes.append(dict(identity(key), kind="saved_copy", components=delta,
                                    before={k:old[k] for k in delta}, after={k:new[k] for k in delta}))
    old_order = [key for key in left if key in right]
    new_order = [key for key in right if key in left]
    if old_order != new_order:
        changes.append({"kind": "relative_order_of_retained_slots",
                        "before": [identity(k) for k in old_order], "after": [identity(k) for k in new_order]})
    return {"origin_copy_changes": changes, "unverified_origin_copies": unverified}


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
