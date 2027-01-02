# SPDX-License-Identifier: MIT
# Copyright (c) 2026 scientific-ppt-illustration contributors
"""Conservative PPTX inventory and targeted edits that retain other package parts.

Only selected native shapes are changed. This is not a scene reconciler: it does
not infer user intent, regenerate components, reroute connectors or update a
scene source. PowerPoint display/edit validation remains a separate operation.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import io
import json
import math
import os
from pathlib import Path
import posixpath
import re
import tempfile
import time
from zipfile import ZipFile

from lxml import etree as E

from audit_pptx import audit

N = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}
META_URI = "urn:scientific-ppt-illustration:metadata:v1"
META_NS = "urn:scientific-ppt-illustration:semantic"
EMU_PER_MM = 36000
IDENTITY_PATHS = {
    "sp": "p:nvSpPr/p:cNvPr", "grpSp": "p:nvGrpSpPr/p:cNvPr",
    "cxnSp": "p:nvCxnSpPr/p:cNvPr", "pic": "p:nvPicPr/p:cNvPr",
    "graphicFrame": "p:nvGraphicFramePr/p:cNvPr",
}
FILL_TAGS = {"noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill"}
SELECTORS = {"slide", "shape_id", "name", "semantic_id", "within", "within_semantic_id", "metadata",
             "text_equals", "text_contains", "role"}
# Only fields whose entire write footprint is local to these property subtrees
# in _edit/_edit_line/_replace_runs; never infer this for structural commands.
_LOCAL_SCALAR_PARTS = (({"fill_rgb","opacity"},"p:spPr/a:solidFill"),
                       ({"line_rgb","line_pt"},"p:spPr/a:ln"),
                       ({"text","formula","run"},"p:txBody"))
_LOCAL_SCALARS = frozenset().union(*(keys for keys,_ in _LOCAL_SCALAR_PARTS))
BATCH_SELECTORS = SELECTORS | {"name_prefix", "name_suffix", "name_contains", "element"}
RGB = re.compile(r"#?[0-9a-fA-F]{6}")


def _local(node):
    return E.QName(node).localname if isinstance(node.tag, str) else ""


def _parse(data):
    return E.fromstring(data, E.XMLParser(resolve_entities=False, no_network=True))


def _load(path):
    data = Path(path).read_bytes()
    with ZipFile(io.BytesIO(data)) as package:
        infos = package.infolist()
        if len({info.filename for info in infos}) != len(infos):
            raise ValueError("Duplicate ZIP members are not supported")
        members = {info.filename: package.read(info.filename) for info in infos}
        comment = package.comment
    slides = [(index, part, _parse(members[part]))
              for index, part in _slide_order(members, members.__getitem__)]
    return data, infos, members, comment, slides


def _slide_order(members, read):
    root = _parse(read("ppt/presentation.xml"))
    relations = _parse(read("ppt/_rels/presentation.xml.rels"))
    by_id = {node.get("Id"): node for node in relations}
    slides = []
    for index, entry in enumerate(root.findall("p:sldIdLst/p:sldId", N), 1):
        relation = by_id[entry.get("{" + N["r"] + "}id")]
        if relation.get("TargetMode") == "External":
            raise ValueError("Slide cannot use an external relationship")
        target = relation.get("Target", "")
        part = (posixpath.normpath(target).lstrip("/") if target.startswith("/") else
                posixpath.normpath(posixpath.join("ppt", target)))
        if part not in members:
            raise ValueError("Missing slide part: " + part)
        slides.append((index, part))
    return slides


def _identity(shape):
    return shape.find(IDENTITY_PATHS[_local(shape)], N)


def _metadata(identity):
    for extension in identity.findall("a:extLst/a:ext", N):
        if extension.get("uri") == META_URI:
            value = extension.find("{" + META_NS + "}metadata")
            if value is not None:
                try:
                    result = json.loads(value.text or "{}")
                except (TypeError, ValueError):
                    return {"unparsed": value.text}
                return result if isinstance(result, dict) else {"unparsed": value.text}
    # Earlier editable spheres describe their material layers in alt text.
    description = identity.get("descr", "")
    if description.startswith("{") and "sphere_material_layer" in description:
        try:
            value = json.loads(description)
        except ValueError:
            return {}
        if isinstance(value, dict) and value.get("kind") == "sphere_material_layer":
            return {key: value[key] for key in ("kind", "role") if isinstance(value.get(key), str)}
    return {}


def _semantic_ids(metadata):
    """Explicit author ID and Scene IR identity, not generated names or geometry."""
    source = metadata.get("metadata")
    svg_id = (source.get("source_id") if metadata.get("scene_id") and isinstance(source, dict)
              and source.get("source_tag") else None)
    # Authored SVG IDs survive import in the generator metadata. Repeated <use>
    # instances intentionally have the same source_id: unique/scope guards apply.
    return list(dict.fromkeys(value for value in (metadata.get("scene_id"), metadata.get("id"),
                                                   "svg:"+svg_id if isinstance(svg_id,str) and svg_id.strip() else None)
                              if isinstance(value, str) and value.strip()))


def _semantic_role(metadata):
    role = metadata.get("role")
    if isinstance(role, str) and role.strip():
        return role
    # SceneCompiler retains the author's role under its explicit node wrapper.
    # Do not search arbitrary nested JSON or infer a role from color/name.
    authored = metadata.get("metadata")
    if metadata.get("scene_id") and isinstance(authored, dict):
        role = authored.get("role")
        if isinstance(role, str) and role.strip():
            return role
    return None


def set_semantic_metadata(shape, metadata):
    """Store a small JSON mapping in this tool's extension; retain alt text.

    ``shape`` may be a python-pptx shape or a native shape XML element. Metadata
    is for identification, not an executable scene language or scientific proof.
    """
    if not isinstance(metadata, dict):
        raise ValueError("metadata must be a JSON object")
    encoded = json.dumps(metadata, ensure_ascii=False, allow_nan=False, sort_keys=True)
    if len(encoded.encode("utf-8")) > 16384:
        raise ValueError("Keep in-object metadata below 16 KiB; use a sidecar for scenes")
    node = getattr(shape, "_element", shape)
    if _local(node) not in IDENTITY_PATHS:
        raise ValueError("Expected a supported PowerPoint shape")
    identity = _identity(node)
    if identity is None:
        raise ValueError("Shape has no native identity")
    extensions = identity.find("a:extLst", N)
    if extensions is None:
        extensions = E.SubElement(identity, "{" + N["a"] + "}extLst")
    for old in list(extensions):
        if old.get("uri") == META_URI:
            extensions.remove(old)
    extension = E.SubElement(extensions, "{" + N["a"] + "}ext", uri=META_URI)
    E.SubElement(extension, "{" + META_NS + "}metadata").text = encoded
    return shape


def _simple_stop_opacity(stop):
    """Return 0..100 opacity only for one explicit RGB and at most one literal alpha."""
    if len(stop)!=1 or stop[0].tag!="{"+N["a"]+"}srgbClr" or not re.fullmatch(r"[0-9a-fA-F]{6}",stop[0].get("val","")):
        return None
    color=stop[0]
    if len(color)==0:
        return 100
    if (len(color)!=1 or color[0].tag!="{"+N["a"]+"}alpha" or len(color[0])
            or set(color[0].attrib)!={"val"} or not re.fullmatch(r"[0-9]{1,6}",color[0].get("val",""))):
        return None
    value=int(color[0].get("val"))
    return value/1000 if value<=100000 else None


def _fill_summary(shape):
    """Describe explicit fill encoding without resolving themes or inheritance."""
    properties = shape.find("p:spPr", N)
    if properties is None:
        properties = shape.find("p:grpSpPr", N)
    fills = ([child for child in properties if _local(child) in FILL_TAGS]
             if properties is not None else [])
    if not fills and _local(shape) == "pic":
        picture_fill = shape.find("p:blipFill", N)
        if picture_fill is not None:
            fills = [picture_fill]
    summary = {"type": _local(fills[0]) if len(fills) == 1 else
               ("inherited" if not fills else "ambiguous"),
               "color_type": None, "color_value": None, "rgb": None, "transforms": [],
               "locally_editable_rgb": False}
    if len(fills) == 1 and _local(fills[0]) == "gradFill":
        summary["stops"] = [
            {"index": index, "position": int(stop.get("pos")), "opacity": _simple_stop_opacity(stop),
             "rgb": stop[0].get("val") if len(stop) == 1 and _local(stop[0]) == "srgbClr" else None}
            for index, stop in enumerate(fills[0].findall("a:gsLst/a:gs", N), 1)
        ]
    if len(fills) != 1 or _local(fills[0]) != "solidFill":
        return summary
    choices = [child for child in fills[0] if isinstance(child.tag, str)]
    if len(choices) != 1:
        return summary
    color = choices[0]
    summary["color_type"] = _local(color)
    summary["color_value"] = color.get("val")
    summary["transforms"] = [{"type": _local(child), "attributes": dict(child.attrib)}
                             for child in color if isinstance(child.tag, str)]
    if _local(color) == "srgbClr":
        summary["rgb"] = color.get("val")
        summary["locally_editable_rgb"] = bool(re.fullmatch(r"[0-9a-fA-F]{6}", color.get("val", "")))
    return summary


def _entries(slide):
    tree = slide.find("p:cSld/p:spTree", N)
    if tree is None:
        return

    def visit(parent, parents):
        for node in parent:
            if _local(node) not in IDENTITY_PATHS:
                continue
            identity = _identity(node)
            if identity is None:
                continue
            shape_id = int(identity.get("id"))
            name = identity.get("name", "")
            yield node, parents
            if _local(node) == "grpSp":
                parent = {"shape_id": shape_id, "name": name}
                identities = _semantic_ids(_metadata(identity))
                if identities:
                    parent["semantic_ids"] = identities
                yield from visit(node, parents + [parent])

    yield from visit(tree, [])


def _shape_text(node):
    body = node.find("p:txBody", N)
    if body is None:
        return None
    return "\n".join("".join(p.xpath(".//a:t/text()", namespaces=N))
                     for p in body.findall("a:p", N))


def _shape_row(node, parents):
    identity = _identity(node)
    shape_id = int(identity.get("id"))
    name = identity.get("name", "")
    transform = (node.find("p:grpSpPr/a:xfrm", N) if _local(node) == "grpSp"
                 else node.find("p:spPr/a:xfrm", N))
    if transform is None:
        transform = node.find("p:xfrm", N)
    bounds = None
    if transform is not None:
        offset, extent = transform.find("a:off", N), transform.find("a:ext", N)
        if offset is not None and extent is not None:
            bounds = [int(offset.get("x")), int(offset.get("y")),
                      int(extent.get("cx")), int(extent.get("cy"))]
    row = {"shape_id": shape_id, "name": name, "type": _local(node),
           "parent_path": deepcopy(parents), "group": _local(node) == "grpSp",
           "bounds_emu": bounds,
           "text": _shape_text(node),
           "fill": _fill_summary(node),
           "metadata": _metadata(identity),
           "alt_text": identity.get("descr", "")}
    identities = _semantic_ids(row["metadata"])
    if identities:
        row["semantic_id"] = identities[0]
        row["semantic_ids"] = identities
    role = _semantic_role(row["metadata"])
    if role is not None:
        row["semantic_role"] = role
    body = node.find("p:txBody", N)
    if body is not None and body.xpath(".//a:rPr[@baseline]", namespaces=N):
        from formula_identity_text import drawing_identity_text
        row["identity_text"] = drawing_identity_text(body, "{" + N["a"] + "}")
    if row["type"] == "graphicFrame":
        ole = node.find(".//p:oleObj", N)
        if ole is not None:
            row["ole"] = {"prog_id": ole.get("progId", ""),
                          "linked": ole.find("p:link", N) is not None}
    geometry = node.find("p:spPr/a:prstGeom", N)
    if geometry is not None:
        row["geometry"] = geometry.get("prst")
    line = node.find("p:spPr/a:ln", N)
    if line is not None:
        row["line"] = {
            "width_pt": int(line.get("w")) / 12700 if line.get("w") else None,
            "rgb": line.find("a:solidFill/a:srgbClr", N).get("val")
            if line.find("a:solidFill/a:srgbClr", N) is not None else None,
        }
    return row, node


def _shapes(slide):
    for node, parents in _entries(slide):
        yield _shape_row(node, parents)


class _SlideIndex:
    """Filter by identity and labels before inspecting shape styles."""

    def __init__(self, root):
        self.entries = list(_entries(root))
        self.names, self.ids = {}, {}
        self.metadata = {}
        self.texts = {}
        for entry in self.entries:
            identity = _identity(entry[0])
            self.names.setdefault(identity.get("name", ""), []).append(entry)
            self.ids.setdefault(int(identity.get("id")), []).append(entry)

    def candidates(self, op):
        items = self.entries
        if type(op.get("shape_id")) is int:
            items = self.ids.get(op["shape_id"], ())
        elif isinstance(op.get("name"), str):
            items = self.names.get(op["name"], ())
        else:
            wanted = _metadata_filter(op["metadata"]) if "metadata" in op else {}
            if wanted or "semantic_id" in op or "role" in op:
                if not self.metadata:
                    self.metadata = {node: _metadata(_identity(node)) for node, _ in items}
                items = [(node, parents) for node, parents in items if
                         all(self.metadata[node].get(k) == value for k, value in wanted.items())
                         and ("semantic_id" not in op or op["semantic_id"] in _semantic_ids(self.metadata[node]))
                         and ("role" not in op or op["role"] == _semantic_role(self.metadata[node]))]
        for node, parents in items:
            if "text_equals" in op or "text_contains" in op:
                if node not in self.texts:
                    self.texts[node] = _shape_text(node)
                text = self.texts[node]
                if "text_equals" in op and text != op["text_equals"]:
                    continue
                if "text_contains" in op and op["text_contains"] not in (text or ""):
                    continue
            yield _shape_row(node, parents)


def _metadata_filter(value):
    if not isinstance(value, dict) or not value or any(
        not isinstance(k, str) or not k or type(v) not in (str, int, bool)
        for k, v in value.items()
    ):
        raise ValueError("metadata must map field names to exact text, integer or boolean values")
    return value


def _metadata_matches(row, selector):
    return all(
        type(row["metadata"].get(key)) is type(value) and row["metadata"][key] == value
        for key, value in selector.items()
    )


def read_inventory(pptx, *, slide=None, metadata=None):
    """Inventory slides in presentation order, including nested shape identities."""
    data = Path(pptx).read_bytes()
    criterion = _metadata_filter(metadata) if metadata is not None else {}
    with ZipFile(io.BytesIO(data)) as package:
        names = set(package.namelist())
        if len(names) != len(package.infolist()):
            raise ValueError("Duplicate ZIP members are not supported")
        order = _slide_order(names, package.read)
        if slide is not None and (type(slide) is not int or not 1 <= slide <= len(order)):
            raise ValueError("slide must be an existing 1-based slide number")
        slides = [(index, part, _parse(package.read(part))) for index, part in order
                  if slide is None or slide == index]
    def records(root):
        for node, parents in _entries(root):
            if criterion and not _metadata_matches({"metadata": _metadata(_identity(node))}, criterion):
                continue
            yield _shape_row(node, parents)[0]
    return {"source_sha256": hashlib.sha256(data).hexdigest(),
            "bounds_coordinates": "parent-local EMU; inherited transforms are not resolved",
            "slides": [{"slide": index, "part": part,
                        "shapes": list(records(root))}
                       for index, part, root in slides]}


def _number(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(label + " must be a finite number")
    return value


def _replace_runs(shape, operation):
    """Edit one run in a rich label or rewrite a uniformly styled formula."""
    from native_scripts import normalize_runs, scientific_segments

    body = shape.find("p:txBody", N)
    paragraphs = body.findall("a:p", N) if body is not None else []
    runs = paragraphs[0].findall("a:r", N) if len(paragraphs) == 1 else []
    if not runs or any(_local(n) not in {"r", "pPr", "endParaRPr"} for n in paragraphs[0]):
        raise ValueError("Expected one paragraph of ordinary editable text")
    if "formula" in operation:
        if "text" in operation or "run" in operation:
            raise ValueError("Choose either formula or a single text run")
        formula = operation["formula"]
        if not isinstance(formula, str) or not formula.strip() or any(c in formula for c in "\n\r\t"):
            raise ValueError("formula must be a nonempty line")
        # Disallow changing a selectively styled/hyperlinked paragraph by accident.
        templates = []
        unstyled_base = runs[0].find("a:rPr", N) is None
        for run in runs:
            copy = deepcopy(run)
            props = copy.find("a:rPr", N)
            if props is not None:
                previous_baseline = props.attrib.pop("baseline", None)
                if props.find("a:hlinkClick",N) is not None:
                    raise ValueError("Choose one text run to preserve links")
                # This writer inserts exactly an rPr+baseline for a scripted
                # run cloned from a base with no rPr. Its inverse is no rPr,
                # not an allegedly different empty style. Only strip our two
                # native levels when no other property/child remains.
                if (unstyled_base and previous_baseline in ("-25000", "30000")
                        and not props.attrib and not len(props)):
                    copy.remove(props)
            copy.find("a:t",N).text = ""
            templates.append(copy)
        if len({E.tostring(t,method="c14n") for t in templates}) != 1:
            raise ValueError("Mixed formatting. Select a run instead")
        replacements = []
        for value, level in scientific_segments(formula):
            copy = deepcopy(templates[0])
            copy.find("a:t",N).text = value
            if level:
                props = copy.find("a:rPr",N)
                if props is None:
                    props = E.Element("{"+N["a"]+"}rPr")
                    copy.insert(0, props)
                props.set("baseline",str(level))
            replacements.append(copy)
        para = paragraphs[0]
        idx = para.index(runs[0])
        para[idx:idx+len(runs)] = replacements
        return
    value = operation.get("text")
    if not isinstance(value, str) or any(c in value for c in "\n\r\t"):
        raise ValueError("text must be one plain line")
    index = operation.get("run", 1 if len(runs)==1 else None)
    if type(index) is not int or not 1<=index<=len(runs):
        raise ValueError("Rich text requires a one-based run number")
    target = runs[index-1]
    text = target.find("a:t",N)
    if text is None:
        raise ValueError("Text run has no text node")
    text.text = value
    # Leave neighbours, including existing script formatting, untouched.
    wrapper = E.Element("wrapper")
    wrapper.append(deepcopy(target))
    normalize_runs(wrapper)
    idx = paragraphs[0].index(target)
    paragraphs[0][idx:idx+1] = list(wrapper)


def _rgb(value, field):
    if not isinstance(value, str) or not RGB.fullmatch(value):
        raise ValueError(f"{field} must be a six-digit hexadecimal color")
    return value.lstrip("#").upper()


def _edit_gradient(shape, change):
    if _local(shape) != "sp" or not isinstance(change, list) or not change:
        raise ValueError("gradient_stops requires a native shape and a nonempty edit list")
    stops = shape.findall("p:spPr/a:gradFill/a:gsLst/a:gs", N)
    seen = set()
    for entry in change:
        if not isinstance(entry, dict) or set(entry) not in ({"index", "rgb"}, {"index", "opacity"}):
            raise ValueError("Each gradient stop requires a one-based index and either rgb or opacity")
        index = entry["index"]
        if type(index) is not int or not 1 <= index <= len(stops) or index in seen:
            raise ValueError("Expected a unique existing gradient stop index")
        seen.add(index)
        stop = stops[index - 1]
        if len(stop) != 1 or _local(stop[0]) != "srgbClr":
            raise ValueError("Selected gradient stop must have an explicit RGB color")
        if "rgb" in entry:
            stop[0].set("val", _rgb(entry["rgb"], "gradient stop rgb"))
            continue
        if _simple_stop_opacity(stop) is None:
            raise ValueError("Stop opacity edits require explicit RGB with no transforms or one literal alpha")
        opacity = _number(entry["opacity"], "gradient stop opacity")
        if not 0 <= opacity <= 100:
            raise ValueError("Gradient stop opacity must be in [0, 100]")
        color = stop[0]
        encoded = round(opacity * 1000)
        if len(color):
            color[0].set("val", str(encoded))
        elif encoded != 100000:
            E.SubElement(color, "{" + N["a"] + "}alpha", val=str(encoded))


def _sphere_record(node, kind):
    from sphere_material import MODEL

    try:
        record = json.loads(_identity(node).get("descr", ""))
    except ValueError as error:
        raise ValueError("Expected an intact native sphere description") from error
    if not isinstance(record, dict) or record.get("kind") != kind or record.get("model") != MODEL:
        raise ValueError("Expected a supported native sphere material record")
    return record


def _recolor_atom(shape, row, color):
    """Recompute the selected atom's RGB stations from its own lighting recipe."""
    from dataclasses import asdict, replace
    from sphere_material import SphereFrame, SphereMaterial, prepare_sphere, _json

    # Both native bond renderers use emit_sphere for the atom, but give its
    # group a renderer-specific identity. Accept these two producers only; the
    # exact sphere plan, actual layers and displayed stops are checked below.
    if not row["group"] or row["metadata"].get("kind") not in {"ball_stick_atom", "cylinder_bond_atom"}:
        raise ValueError("atom_rgb requires one native ball_stick_atom or cylinder_bond_atom group")
    record = _sphere_record(shape, "sphere_material_component")
    frame = SphereFrame.from_record(record.get("frame"))
    material = SphereMaterial.from_record(record.get("material"))
    old = prepare_sphere(frame, material)
    def source_encoding(plan):
        # Git may check out identical recipe text with different line endings.
        # Retain the original encoding's fingerprint for reversible recoloring.
        source = plan.source
        if not isinstance(record.get("source"), dict):
            raise ValueError("Invalid atom material source")
        pinned = record["source"].get("recipe_sha256")
        if source["recipe_sha256"] != pinned:
            from material_compiler import RECIPE_PATH

            raw = RECIPE_PATH.read_bytes()
            lf = raw.replace(b"\r\n", b"\n")
            if (hashlib.sha256(raw).hexdigest() != source["recipe_sha256"]
                    or pinned not in {hashlib.sha256(data).hexdigest()
                                      for data in (lf, lf.replace(b"\n", b"\r\n"))}):
                raise ValueError("Atom lighting recipe differs from its recorded plan")
            source["recipe_sha256"] = pinned
            return replace(plan, canonical_source=_json(source))
        return plan

    old = source_encoding(old)
    if record.get("plan_sha256") != old.sha256:
        raise ValueError(
            "Atom lighting recipe matches, but this runtime cannot reproduce the recorded sphere plan "
            "exactly. Use the original generator/runtime or regenerate a separate candidate from "
            "the source structure; no recoloring was applied."
        )
    new = source_encoding(prepare_sphere(frame, replace(material, base_rgb=_rgb(color, "atom_rgb"))))
    layers = {layer.role: layer for layer in old.layers}
    targets = {layer.role: layer for layer in new.layers}
    edits = []
    for child in shape.findall("p:sp", N):
        info = _sphere_record(child, "sphere_material_layer")
        role = info.get("role")
        if role not in layers or info.get("plan_sha256") != old.sha256:
            raise ValueError("Unknown, duplicated or mismatched sphere layer")
        original = layers.pop(role).fill.stops
        updated = targets[role].fill.stops
        actual = _fill_summary(child).get("stops", [])
        if len(actual) != len(original) or len(updated) != len(original):
            raise ValueError("Atom gradient stations were modified")
        changes = []
        for stop, (pos, rgb, _), (next_pos, next_rgb, _) in zip(actual, original, updated, strict=True):
            if (stop["position"] != round(pos * 1000) or pos != next_pos
                    or (stop["rgb"] or "").upper() != rgb.upper()):
                raise ValueError("Atom gradient was manually edited; inspect individual gradient_stops")
            if rgb != next_rgb:
                changes.append({"index": stop["index"], "rgb": next_rgb})
        if changes:
            _edit_gradient(child, changes)
            edits.append({"shape_id": int(_identity(child).get("id")), "role": role,
                          "changed_stops": len(changes)})
        info["plan_sha256"] = new.sha256
        _identity(child).set("descr", _json(info))
    if layers:
        raise ValueError("Missing native sphere material layers")
    record.update(material=asdict(new.material), source=new.source, plan_sha256=new.sha256)
    _identity(shape).set("descr", _json(record))
    return {"previous_rgb": material.base_rgb, "base_rgb": new.material.base_rgb, "layers": edits}


def _edit_line(shape, fields, operation):
    line = shape.find("p:spPr/a:ln", N)
    if _local(shape) not in {"sp", "cxnSp"} or line is None or line.find("a:noFill", N) is not None:
        raise ValueError("Line edits require a visible explicit native stroke")
    if "line_pt" in fields:
        points = _number(operation["line_pt"], "line_pt")
        if not 1 / 12700 <= points <= 20116800 / 12700:
            raise ValueError("line_pt exceeds DrawingML stroke width limits")
        line.set("w", str(round(points * 12700)))
    if "line_rgb" in fields:
        color = line.find("a:solidFill/a:srgbClr", N)
        if color is None:
            raise ValueError("line_rgb requires an explicit solid RGB stroke")
        color.set("val", _rgb(operation["line_rgb"], "line_rgb"))


def _edit_layer(shape, fields, operation):
    siblings = [child for child in shape.getparent()
                if isinstance(child.tag, str) and _local(child) in IDENTITY_PATHS and _identity(child) is not None]
    if "rename" in fields:
        name = operation["rename"]
        if not isinstance(name, str) or not name.strip() or any(ord(c) < 32 for c in name):
            raise ValueError("Use a nonempty, single-line shape name")
        if any(other is not shape and _identity(other).get("name") == name for other in siblings):
            raise ValueError("Choose a distinct name in this layer")
        _identity(shape).set("name", name)
    if "z_order" in fields:
        options = {"back", "backward", "forward", "front"}
        order = operation["z_order"]
        if not isinstance(order, str) or order not in options:
            raise ValueError("z_order must be back, backward, forward or front")
        i = siblings.index(shape)
        if order == "back" and i:
            siblings[0].addprevious(shape)
        elif order == "backward" and i:
            siblings[i - 1].addprevious(shape)
        elif order == "forward" and i < len(siblings) - 1:
            siblings[i + 1].addnext(shape)
        elif order == "front" and i < len(siblings) - 1:
            siblings[-1].addnext(shape)


def _group_scale(shape):
    """Return page-to-local scale for unrotated nested group coordinates."""
    sx = sy = 1.0
    for group in (ancestor for ancestor in shape.iterancestors()
                   if _local(ancestor) == "grpSp"):
        transform = group.find("p:grpSpPr/a:xfrm", N)
        if transform is None or transform.get("rot", "0") not in {"0", "0.0"}:
            raise ValueError("Nested move requires unrotated group transforms")
        if transform.get("flipH", "0") not in {"0", "false"} or transform.get("flipV", "0") not in {"0", "false"}:
            raise ValueError("Nested move does not support flipped group transforms")
        extent = transform.find("a:ext", N)
        child_extent = transform.find("a:chExt", N)
        if extent is None or child_extent is None:
            raise ValueError("Nested move requires explicit group child extents")
        ex, ey = (int(extent.get(key)) for key in ("cx", "cy"))
        cx, cy = (int(child_extent.get(key)) for key in ("cx", "cy"))
        if min(ex, ey, cx, cy) <= 0:
            raise ValueError("Nested move requires positive group extents")
        sx *= ex / cx
        sy *= ey / cy
    return sx, sy


def _guard_group_move_links(group):
    """Only rigid translations whose connector and attached node move together."""
    root = group.getroottree().getroot()
    p = '{' + N['p'] + '}'
    a = '{' + N['a'] + '}'
    def key(raw):
        return int(raw) if raw and raw.isascii() and raw.isdigit() else None

    # Include nested groups. An external connector attached to even a deeply
    # nested child stays in its old frame; the inverse is equally unsafe.
    inside = {key(n.get('id')) for n in group.iter(p + 'cNvPr')}
    inside.discard(None)
    id_counts = None
    for ref in root.iter(a + 'stCxn', a + 'endCxn'):
        target = key(ref.get('id'))
        owner_inside = group in ref.iterancestors(p + 'grpSp')
        if owner_inside != (target in inside):
            raise ValueError('Group move crosses an attached connector boundary; no implicit rerouting')
        if owner_inside:
            owner = next(ref.iterancestors(p + 'cxnSp'), None)
            if (owner is None or ref.getparent() is not owner.find('p:nvCxnSpPr/p:cNvCxnSpPr', N)
                    or key(ref.get('idx')) is None):
                raise ValueError('Group has an unresolved internal connector endpoint')
            # Only resolved unique shape IDs can prove an internal link.
            if id_counts is None:
                from collections import Counter
                id_counts = Counter(key(n.get('id')) for n in root.iter(p + 'cNvPr'))
            if id_counts[target] != 1:
                raise ValueError('Group has an ambiguous internal connector endpoint')


def _edit(shape, row, operation):
    fields = set(operation) - SELECTORS
    if not fields or fields - {"fill_rgb", "opacity", "gradient_stops", "line_pt", "line_rgb",
                               "move_mm", "text", "formula", "run", "rename", "z_order"}:
        raise ValueError("Expected a supported native appearance, position, name, layer or text edit")
    if fields & {"rename", "z_order"}:
        _edit_layer(shape, fields, operation)
    if "gradient_stops" in fields:
        _edit_gradient(shape, operation["gradient_stops"])
    if fields & {"line_pt", "line_rgb"}:
        _edit_line(shape, fields, operation)
    if "fill_rgb" in fields or "opacity" in fields:
        if _local(shape) != "sp":
            raise ValueError("Fill updates support native p:sp shapes only")
        properties = shape.find("p:spPr", N)
        if properties is None:
            raise ValueError("Shape has no native properties")
        if not _fill_summary(shape)["locally_editable_rgb"]:
            raise ValueError("Fill updates require an explicit RGB solid fill; gradients, theme colors, inherited and picture fills are preserved by refusal")
        color = properties.find("a:solidFill/a:srgbClr", N)
        if "fill_rgb" in fields:
            color.set("val", _rgb(operation["fill_rgb"], "fill_rgb"))
        if "opacity" in fields:
            opacity = _number(operation["opacity"], "opacity")
            if not 0 <= opacity <= 100:
                raise ValueError("opacity must be in [0, 100]")
            # An explicit opacity edit replaces alpha composition only. All
            # tint, shade, luminance and other color transforms remain intact.
            for child in list(color):
                if _local(child) in {"alpha", "alphaMod", "alphaOff"}:
                    color.remove(child)
            if opacity != 100:
                E.SubElement(color, "{" + N["a"] + "}alpha", val=str(round(opacity * 1000)))
    if "move_mm" in fields:
        # Cylinder-bond paths are clipped to the source topology, not attached
        # PowerPoint connectors. Moving an atom/rod alone detaches the drawing.
        if _metadata(_identity(shape)).get("kind") in ("cylinder_bond_atom","cylinder_bond_side"):
            raise ValueError("A single source-bound molecular atom or rod cannot be translated without recomputing its bonds and occlusion; move the complete molecule or revise the original coordinates")
        if _local(shape) == "cxnSp":
            raise ValueError("Move connected endpoints explicitly; connector routing is not handled here")
        if _local(shape) == "cxnSp":
            raise ValueError("Move connected endpoints explicitly; connector routing is not handled here")
        references = shape.getroottree().xpath("//a:stCxn | //a:endCxn", namespaces=N)
        if any(reference.get("id") == str(row["shape_id"]) for reference in references):
            raise ValueError("Shape has attached connectors; use move_connected to update its endpoints")
        if row["group"]:
            _guard_group_move_links(shape)
        move = operation["move_mm"]
        if not isinstance(move, (tuple, list)) or len(move) != 2:
            raise ValueError("move_mm must contain dx and dy")
        dx, dy = (_number(value, "move_mm") for value in move)
        delta = None
        if row["group"]:
            from panel_child_frames import oriented_group_delta
            delta = oriented_group_delta(shape, dx, dy)
        if delta is None:
            scale_x, scale_y = _group_scale(shape)
            delta = (round(dx * EMU_PER_MM / scale_x), round(dy * EMU_PER_MM / scale_y))
        transform = shape.find("p:grpSpPr/a:xfrm", N) if row["group"] else shape.find("p:spPr/a:xfrm", N)
        if (transform is None and _local(shape) == "graphicFrame"
                and shape.find("a:graphic/a:graphicData/{http://schemas.openxmlformats.org/drawingml/2006/chart}chart", N) is not None):
            # PowerPoint stores a native chart frame's position directly in p:xfrm.
            # Deliberately do not treat an embedded Origin OLE or preview as a chart.
            transform = shape.find("p:xfrm", N)
        if transform is None:
            raise ValueError("Shape has no explicit native transform")
        offset = transform.find("a:off", N)
        if offset is None:
            raise ValueError("Shape has no explicit position")
        offset.set("x", str(int(offset.get("x")) + delta[0]))
        offset.set("y", str(int(offset.get("y")) + delta[1]))
    if fields & {"text","run","formula"}:
        _replace_runs(shape,operation)


def _select(rows, operation, slide):
    selectors = {key: operation[key] for key in ("shape_id", "name", "semantic_id") if key in operation}
    metadata = _metadata_filter(operation["metadata"]) if "metadata" in operation else {}
    semantic_filters = {key for key in ("text_equals", "text_contains", "role")
                        if key in operation}
    if not selectors and not metadata and not semantic_filters:
        raise ValueError("Specify shape_id, name, semantic_id, text, role or metadata")
    if "shape_id" in selectors and (type(selectors["shape_id"]) is not int or selectors["shape_id"] <= 0):
        raise ValueError("shape_id must be a positive integer")
    if any(not isinstance(selectors[key], str) or not selectors[key]
           for key in ("name", "semantic_id") if key in selectors):
        raise ValueError("name and semantic_id selectors must be nonempty strings")
    group = operation.get("within")
    if "within" in operation and (not isinstance(group, str) or not group):
        raise ValueError("within must name an enclosing group")
    group_id = operation.get("within_semantic_id")
    if "within_semantic_id" in operation and (not isinstance(group_id, str) or not group_id):
        raise ValueError("within_semantic_id must identify an enclosing group")
    for key in ("text_equals", "text_contains", "role"):
        if key in operation and (not isinstance(operation[key], str) or not operation[key]):
            raise ValueError(f"{key} must be a nonempty string")
    matches = [(row, shape) for row, shape in rows
               if (not group or any(parent["name"] == group for parent in row["parent_path"]))
               and (not group_id or any(group_id in parent.get("semantic_ids", ()) for parent in row["parent_path"]))
               and _metadata_matches(row, metadata)
               and ("text_equals" not in operation or row.get("text") == operation["text_equals"])
               and ("text_contains" not in operation or operation["text_contains"] in (row.get("text") or ""))
               and ("role" not in operation or _semantic_role(row["metadata"]) == operation["role"])
               and all((value in _semantic_ids(row["metadata"]) if key == "semantic_id" else row[key] == value)
                       for key, value in selectors.items())]
    if len(matches) != 1:
        raise ValueError(f"Selectors must match one shape on slide {slide}; found {len(matches)}")
    return matches[0]


def _select_many(rows, selector, slide, expected):
    """Select a declared batch by identity or explicit semantic name.

    A batch always carries an expected count.  This prevents a broad phrase
    such as ``O`` from silently recoloring a different number of objects after
    a user has edited the presentation.  ``element`` only accepts the explicit
    native atom-name form ``Element / integer`` and never guesses from RGB.
    """
    if not isinstance(selector, dict) or not selector:
        raise ValueError("style_batch requires one nonempty select object")
    if selector.keys() - BATCH_SELECTORS:
        raise ValueError("style_batch selector contains an unsupported field")
    if type(expected) is not int or expected < 1:
        raise ValueError("style_batch requires a positive expected count")
    for key in ("name", "name_prefix", "name_suffix", "name_contains", "within", "within_semantic_id",
                "semantic_id", "text_equals", "text_contains", "role", "element"):
        if key in selector and (not isinstance(selector[key], str) or not selector[key].strip()):
            raise ValueError(f"{key} must be nonempty text")
    if "shape_id" in selector and (type(selector["shape_id"]) is not int or selector["shape_id"] <= 0):
        raise ValueError("shape_id must be a positive integer")
    metadata = _metadata_filter(selector["metadata"]) if "metadata" in selector else {}
    element = selector.get("element", "").strip().casefold()
    matches = []
    for row, node in rows:
        name = row["name"]
        parents = {parent["name"] for parent in row["parent_path"]}
        if "name" in selector and name != selector["name"]:
            continue
        if "name_prefix" in selector and not name.startswith(selector["name_prefix"]):
            continue
        if "name_suffix" in selector and not name.endswith(selector["name_suffix"]):
            continue
        if "name_contains" in selector and selector["name_contains"] not in name:
            continue
        if "shape_id" in selector and row["shape_id"] != selector["shape_id"]:
            continue
        if "within" in selector and selector["within"] not in parents:
            continue
        if "within_semantic_id" in selector and not any(selector["within_semantic_id"] in parent.get("semantic_ids", ()) for parent in row["parent_path"]):
            continue
        if "semantic_id" in selector and selector["semantic_id"] not in _semantic_ids(row["metadata"]):
            continue
        if metadata and not _metadata_matches(row, metadata):
            continue
        if "text_equals" in selector and row.get("text") != selector["text_equals"]:
            continue
        if "text_contains" in selector and selector["text_contains"] not in (row.get("text") or ""):
            continue
        if "role" in selector and _semantic_role(row["metadata"]) != selector["role"]:
            continue
        if element and (
            row["type"] != "sp"
            or re.fullmatch(r"" + re.escape(element) + r"\s*/\s*[1-9][0-9]*", name.casefold()) is None
        ):
            continue
        matches.append((row, node))
    if len(matches) != expected:
        raise ValueError(
            f"style_batch expected {expected} shapes on slide {slide}; found {len(matches)}"
        )
    return matches


def _apply_batch_values(row, node, values):
    """Apply native and figure-style fields through their existing validators."""
    if not isinstance(values, dict) or not values:
        raise ValueError("batch_edit requires a nonempty set/style object")
    if values.keys() & BATCH_SELECTORS:
        raise ValueError("batch_edit values cannot contain selectors")
    style_fields = {key: value for key, value in values.items()
                    if key in {"font", "font_pt", "text_rgb", "fill_rgb", "line_pt", "line_rgb"}}
    native_fields = {key: value for key, value in values.items()
                     if key not in style_fields}
    if style_fields:
        from figure_styles import apply_style

        apply_style(row, node, style_fields)
    if native_fields:
        _edit(node, row, native_fields)


def _batch_edit(root, slide, spec, *, legacy_name="batch_edit"):
    """Apply one explicit edit set within the patch's private working copy."""
    allowed = {"select", "select_expected", "except", "except_expected", "expected", "style", "set", "edit"}
    if not isinstance(spec, dict) or spec.keys() - allowed:
        raise ValueError(f"{legacy_name} uses select, expected and style/set/edit")
    keys = spec.keys() & {"style", "set", "edit"}
    if len(keys) != 1:
        raise ValueError(f"{legacy_name} requires exactly one of style/set/edit")
    if "except_expected" in spec and "except" not in spec:
        raise ValueError(f"{legacy_name} except_expected requires except")
    values = spec[keys.pop()]
    if not isinstance(values, dict) or not values:
        raise ValueError(f"{legacy_name} requires a nonempty style/set/edit object")
    rows = list(_shapes(root))
    expected = spec.get("expected")
    if type(expected) is not int or expected < 1:
        raise ValueError(f"{legacy_name} requires a positive expected count")
    except_expected = spec.get("except_expected", 1)
    if type(except_expected) is not int or except_expected < 1:
        raise ValueError(f"{legacy_name} except_expected must be a positive integer")
    # ``expected`` describes the final set that will be edited.  Callers that
    # need to pin the pre-exclusion selector count can provide
    # ``select_expected`` explicitly.  The default derives it from the number
    # of explicitly excluded objects, avoiding a contradictory double guard.
    select_expected = spec.get(
        "select_expected",
        expected + except_expected if "except" in spec else expected,
    )
    if type(select_expected) is not int or select_expected < 1:
        raise ValueError(f"{legacy_name} select_expected must be a positive integer")
    matches = _select_many(rows, spec.get("select"), slide, select_expected)
    excluded_ids = set()
    if "except" in spec:
        excluded_pairs = _select_many(rows, spec["except"], slide, except_expected)
        excluded_ids = {row["shape_id"] for row, _ in excluded_pairs}
        excluded = {id(node) for _, node in excluded_pairs}
        if not excluded.issubset({id(node) for _, node in matches}):
            raise ValueError(f"{legacy_name} except must be a subset of select")
        matches = [(row, node) for row, node in matches if id(node) not in excluded]
    if len(matches) != expected:
        raise ValueError(
            f"{legacy_name} expected {expected} editable shapes after exclusion; found {len(matches)}"
        )
    # The parsed slide is private to patch_pptx. A rejected row discards the
    # entire in-memory candidate before any output is opened.
    changes = []
    for row, node in matches:
        _apply_batch_values(row, node, values)
        changes.append({"shape_id": row["shape_id"], "name": row["name"], "fields": sorted(values)})
    return {
        "slide": slide,
        "fields": sorted(values),
        "count": len(changes),
        "selected_count": select_expected,
        "excluded_count": len(excluded_ids),
        "excluded_shape_ids": sorted(excluded_ids),
        "shape_ids": [item["shape_id"] for item in changes],
        "objects": changes,
    }


def _style_batch(root, slide, spec):
    """Backward-compatible alias for the general batch editor."""
    return _batch_edit(root, slide, spec, legacy_name="style_batch")


def _semantic_bind(root, slide, spec):
    """Persist explicit scientific identity metadata on selected objects."""
    if not isinstance(spec, dict) or spec.keys() - {"select", "expected", "metadata"}:
        raise ValueError("semantic_bind uses select, expected and metadata")
    metadata = _metadata_filter(spec.get("metadata"))
    rows = list(_shapes(root))
    matches = _select_many(rows, spec.get("select"), slide, spec.get("expected"))
    trial_root = deepcopy(root)
    trial_matches = _select_many(list(_shapes(trial_root)), spec["select"], slide, spec["expected"])
    for row, node in trial_matches:
        set_semantic_metadata(node, {**row["metadata"], **metadata})
    changes = []
    for row, node in matches:
        merged = {**row["metadata"], **metadata}
        set_semantic_metadata(node, merged)
        changes.append({"shape_id": row["shape_id"], "name": row["name"], "metadata": merged})
    return {
        "slide": slide,
        "fields": ["metadata"],
        "count": len(changes),
        "shape_ids": [item["shape_id"] for item in changes],
        "objects": changes,
    }


def _check_group_members(root, nodes):
    ids = {item.get("id") for node in nodes for item in node.findall(".//p:cNvPr", N)}
    for node in nodes:
        if (_local(node) not in {"sp", "pic", "cxnSp", "grpSp"}
                or node.xpath(".//p:ph | .//p:graphicFrame | .//a:grpFill | "
                              ".//*[@noGrp='1' or @noGrp='true']", namespaces=N)):
            raise ValueError("Group only unlocked native shapes and images with independent fills")
    if any(n.get("spid") in ids for n in root.iter() if "spid" in n.attrib):
        raise ValueError("Preserve existing animation targets and references")
    for ref in root.xpath("//a:stCxn | //a:endCxn", namespaces=N):
        owner = ref.getparent().getparent().find("p:cNvPr", N)
        inside = owner is not None and owner.get("id") in ids
        if inside != (ref.get("id") in ids):
            raise ValueError("A connector crosses the group boundary")


def _make_group(root, slide, spec):
    if not isinstance(spec, dict) or "name" not in spec:
        raise ValueError("Group requires a name and selected members")
    rows = list(_shapes(root))
    if spec.keys() == {"name", "members"}:
        members = spec["members"]
        if not isinstance(members, list) or any(
            not isinstance(s, dict) or s.keys() - (SELECTORS - {"slide"}) for s in members
        ):
            raise ValueError("Group members must be a list of shape selectors")
        matches = [_select(rows, member, slide) for member in members]
    elif spec.keys() == {"name", "metadata", "expected"}:
        metadata = _metadata_filter(spec["metadata"])
        matches = [(r, s) for r, s in rows if _metadata_matches(r, metadata)]
        if type(spec["expected"]) is not int or len(matches) != spec["expected"]:
            raise ValueError("Group metadata count differs from expected")
    else:
        raise ValueError("Use members or metadata with expected for grouping")
    nodes = [node for _, node in matches]
    if len(nodes) < 2 or len(set(nodes)) != len(nodes):
        raise ValueError("Select at least two distinct group members")
    parent = nodes[0].getparent()
    if any(node.getparent() is not parent for node in nodes):
        raise ValueError("All group members must share one parent")
    nodes.sort(key=parent.index)
    first = parent.index(nodes[0])
    if parent.index(nodes[-1]) != first + len(nodes) - 1:
        raise ValueError("Group members must be contiguous in stacking order")
    _check_group_members(root, nodes)
    boxes = [r["bounds_emu"] for r, _ in matches]
    if None in boxes:
        raise ValueError("Group members need explicit native bounds")
    left, top = min(b[0] for b in boxes), min(b[1] for b in boxes)
    width = max(b[0] + b[2] for b in boxes) - left
    height = max(b[1] + b[3] for b in boxes) - top
    if width <= 0 or height <= 0:
        raise ValueError("The new group must have a nonempty frame")
    p, a = "{" + N["p"] + "}", "{" + N["a"] + "}"
    identity = 1 + max(int(n.get("id")) for n in root.iter(p + "cNvPr"))
    if identity > 4294967295:
        raise ValueError("No available native group ID")
    group = E.Element(p + "grpSp")
    nv = E.SubElement(group, p + "nvGrpSpPr")
    E.SubElement(nv, p + "cNvPr", id=str(identity))
    E.SubElement(nv, p + "cNvGrpSpPr")
    E.SubElement(nv, p + "nvPr")
    xfrm = E.SubElement(E.SubElement(group, p + "grpSpPr"), a + "xfrm")
    for offset, extent in (("off", "ext"), ("chOff", "chExt")):
        E.SubElement(xfrm, a + offset, x=str(left), y=str(top))
        E.SubElement(xfrm, a + extent, cx=str(width), cy=str(height))
    parent.insert(first, group)
    _edit_layer(group, {"rename"}, {"rename": spec["name"]})
    group.extend(nodes)
    return {"slide": slide, "shape_id": identity, "name": spec["name"], "fields": ["group"],
            "member_ids": [int(_identity(node).get("id")) for node in nodes]}


def _ungroup(root, group):
    if _local(group) != "grpSp":
        raise ValueError("ungroup requires a native group")
    _check_group_members(root, [group])
    identity = _identity(group)
    if any(ref.get("id") == identity.get("id")
           for ref in root.xpath("//a:stCxn | //a:endCxn", namespaces=N)):
        raise ValueError("Cannot remove a group that is a connector endpoint")
    props = group.find("p:grpSpPr", N)
    xfrm = group.find("p:grpSpPr/a:xfrm", N)
    if (group.attrib or len(identity) or set(identity.attrib) - {"id", "name"}
            or xfrm is None or xfrm.attrib or len(props) != 1 or props.attrib
            or group.xpath("./p:nvGrpSpPr/*[not(self::p:cNvPr) and (* or @*)]", namespaces=N)
            or any(_local(n) not in {"nvGrpSpPr", "grpSpPr", "sp", "pic", "grpSp", "cxnSp"}
                   for n in group)):
        raise ValueError("Only plain groups without extra properties or semantic records can be ungrouped")
    for outer, inner in (("off", "chOff"), ("ext", "chExt")):
        a, b = xfrm.find("a:" + outer, N), xfrm.find("a:" + inner, N)
        if a is None or b is None or a.attrib != b.attrib:
            raise ValueError("Ungroup requires an identity group transform")
    nodes = [n for n in group if _local(n) in IDENTITY_PATHS]
    if not nodes:
        raise ValueError("Cannot ungroup an empty group")
    for node in nodes:
        group.addprevious(node)
    group.getparent().remove(group)
    return [int(_identity(node).get("id")) for node in nodes]


def _fit_group(root, shape, row, box):
    """Fit a top-level assembly by changing only its outer viewport."""
    if not row["group"] or row["parent_path"] or not row["bounds_emu"]:
        raise ValueError("fit_mm requires a top-level group with explicit bounds")
    if not isinstance(box, (tuple, list)) or len(box) != 4:
        raise ValueError("fit_mm requires [left, top, width, height] in millimetres")
    x, y, width, height = (round(_number(v, "fit_mm") * EMU_PER_MM) for v in box)
    before = row["bounds_emu"]
    if min(width, height, *before[2:]) <= 0:
        raise ValueError("Group and fit dimensions must be positive")
    _check_group_members(root, [shape])
    transform = shape.find("p:grpSpPr/a:xfrm", N)
    if int(transform.get("rot", "0")) % 21600000 or transform.find("a:chExt", N) is None:
        raise ValueError("fit_mm requires an unrotated group with a child coordinate system")
    scale = min(width / before[2], height / before[3])
    cx, cy = round(before[2] * scale), round(before[3] * scale)
    if not cx or not cy:
        raise ValueError("Target frame collapses group dimensions")
    left, top = x + (width - cx) // 2, y + (height - cy) // 2
    transform.find("a:off", N).attrib.update({"x": str(left), "y": str(top)})
    transform.find("a:ext", N).attrib.update({"cx": str(cx), "cy": str(cy)})
    return {"before_emu": before, "after_emu": [left, top, cx, cy]}


def _patch_input(data, operations):
    """Parse selected pages. Reflow alone needs access to EMF preview metrics."""
    selected = set()
    for op in operations:
        if not isinstance(op, dict):
            raise ValueError("Each operation must be an object")
        if type(op.get("slide")) is not int:
            raise ValueError("slide must be an existing 1-based slide number")
        selected.add(op["slide"])
    with ZipFile(io.BytesIO(data)) as package:
        names = set(package.namelist())
        if len(names) != len(package.infolist()):
            raise ValueError("Duplicate ZIP members are not supported")
        if any(n.lower().startswith("_xmlsignatures/") for n in names):
            raise ValueError("Signed presentation requires an unsigned working copy")
        order = _slide_order(names, package.read)
        if not selected <= set(range(1, len(order) + 1)):
            raise ValueError("slide must be an existing 1-based slide number")
        if len({part for _, part in order}) != len(order):
            raise ValueError("Multiple slides share one drawing part")
        pages = [(number, part, _parse(package.read(part)))
                 for number, part in order if number in selected]
        required = {"ppt/presentation.xml", "docProps/core.xml"} & names
        if any("reflow" in op for op in operations):
            required.update(name for name in names if name.lower().endswith((".rels", ".emf")))
        return {name: package.read(name) for name in required}, pages


def _scalar_state(shape,fields):
    if not fields or not fields<=_LOCAL_SCALARS:
        return None
    result=[]
    for keys,path in _LOCAL_SCALAR_PARTS:
        if fields & keys:
            node=shape.find(path,N)
            result.append(None if node is None else E.tostring(node,with_tail=False))
    return tuple(result)


def _file_sha256(path):
    digest=hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda:stream.read(1024*1024),b""):
            digest.update(block)
    return digest.hexdigest()


def patch_pptx(source, destination, operations, expected_sha256=None):
    """Apply validated targeted edits to a new file; return a traceable report.

    Each operation has a 1-based slide number. Selectors identify a single
    shape, except when creating a group from an explicit set of members.
    ``opacity`` is 0–100 opacity, not UI transparency. Moving a
    component does not update separate connectors or scene source parameters.
    """
    total_started = time.perf_counter()
    timings = {}
    destination = Path(destination).expanduser()
    if destination.is_symlink():
        raise FileExistsError(destination)
    source, destination = Path(source).expanduser().resolve(), destination.resolve()
    if source.suffix.lower() != ".pptx" or destination.suffix.lower() != ".pptx":
        raise ValueError("Source and destination must be PPTX files")
    if source == destination:
        raise ValueError("Write to a new destination; the source is never overwritten")
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    if not isinstance(operations, list) or not operations:
        raise ValueError("operations must be a nonempty list")
    started = time.perf_counter()
    data = source.read_bytes()
    source_hash = hashlib.sha256(data).hexdigest()
    timings["source_read_ms"] = round((time.perf_counter() - started) * 1000, 3)
    if expected_sha256 is not None and expected_sha256 != source_hash:
        raise ValueError("Source SHA256 conflict: inspect the user's latest edits before patching")
    started = time.perf_counter()
    members, slides = _patch_input(data, operations)
    timings["selected_slide_parse_ms"] = round((time.perf_counter() - started) * 1000, 3)
    started = time.perf_counter()
    input_audit = audit(io.BytesIO(data))
    script_warnings = [
        error for error in input_audit["errors"]
        if "Unicode script characters in text" in error
    ]
    structural_errors = [
        error for error in input_audit["errors"] if error not in script_warnings
    ]
    if structural_errors:
        raise ValueError("Source failed structural audit: " + repr(structural_errors))
    timings["input_audit_ms"] = round((time.perf_counter() - started) * 1000, 3)
    by_index = {index: (part, root) for index, part, root in slides}
    changed = set()
    chart_parts = {}
    changes = []
    checked_unchanged = []
    indexes = {}
    started = time.perf_counter()
    for operation in operations:
        slide = operation["slide"]
        part, root = by_index[slide]
        fields = set(operation) - SELECTORS
        if fields & {"reflow", "group", "stack"}:
            indexes.pop(part, None)
        if operation.keys()=={"slide","chart_line_rgb"}:
            if len(operations)!=1:raise ValueError("One chart series only; no combined edits")
            from saved_chart_line import inspect as inspect_line
            receipt,blob=inspect_line(data,operation["chart_line_rgb"],apply=True)
            if receipt["slide"]!=slide:raise ValueError("Resolved chart slide differs from the bound operation")
            cp=receipt["changed_part"];chart_parts[cp]=blob;changed.add(cp)
            changes.append({**receipt,"fields":["chart_line_rgb"]});continue
        if operation.keys() == {"slide", "stack"}:
            from figure_styles import stack

            changes.append(stack(root, slide, operation["stack"]))
            changed.add(part)
            continue
        if operation.keys() == {"slide", "reflow"}:
            from figure_reflow import reflow

            page = _parse(members["ppt/presentation.xml"]).find("p:sldSz", N)
            size = [int(page.get(axis)) for axis in ("cx", "cy")]
            changes.append(reflow(root, slide, size, operation["reflow"], package=(part, members)))
            changed.add(part)
            continue
        if operation.keys() == {"slide", "style_batch"}:
            changes.append(_style_batch(root, slide, operation["style_batch"]))
            changed.add(part)
            indexes.pop(part, None)
            continue
        if operation.keys() == {"slide", "batch_edit"}:
            changes.append(_batch_edit(root, slide, operation["batch_edit"]))
            changed.add(part)
            indexes.pop(part, None)
            continue
        if operation.keys() == {"slide", "semantic_bind"}:
            changes.append(_semantic_bind(root, slide, operation["semantic_bind"]))
            changed.add(part)
            indexes.pop(part, None)
            continue
        if operation.keys() == {"slide", "group"}:
            changes.append(_make_group(root, slide, operation["group"]))
            changed.add(part)
            continue
        if operation.keys() == {"slide", "move_inset_marker"}:
            from figure_geometry import move_inset_marker

            if len(operations) != 1:
                raise ValueError("Use one isolated marker move to preserve the fixed window")
            changes.append(move_inset_marker(root, slide, operation["move_inset_marker"]))
            changed.add(part)
            continue
        if operation.keys() == {"slide", "move_connected"}:
            from figure_geometry import move_connected

            changes.append(move_connected(root, slide, operation["move_connected"]))
            changed.add(part)
            continue
        if part not in indexes:
            indexes[part] = _SlideIndex(root)
        row, shape = _select(indexes[part].candidates(operation), operation, slide)
        if fields & {"ungroup", "rename", "merge", "inset", "replace_panel"}:
            indexes.pop(part)
        elif fields in ({"atom_rgb"},{"portable_sphere_rgb"}):
            indexes[part].metadata.clear()
        elif fields & {"text", "run", "formula", "style"}:
            indexes[part].texts.pop(shape, None)
        change = {"slide": slide, "shape_id": row["shape_id"], "name": row["name"],
                  "fields": sorted(fields)}
        if len(fields) == 1 and fields <= {"inset", "path_point", "merge", "reconnect"}:
            from figure_geometry import geometry

            page = _parse(members["ppt/presentation.xml"]).find("p:sldSz", N)
            size = [int(page.get(axis)) for axis in ("cx", "cy")]
            key = next(iter(fields))
            change.update(geometry(root, slide, row, shape, key, operation[key], size))
        elif fields == {"style"}:
            from figure_styles import apply_style

            change.update(apply_style(row, shape, operation["style"]))
        elif fields in ({"atom_rgb"},{"portable_sphere_rgb"}):
            from sphere_portable import marked,recolor
            if "portable_sphere_rgb" in fields or marked(shape,members["ppt/presentation.xml"]):
                if slide!=1:raise ValueError("Portable sphere receipt is scoped to its one issued slide")
                if "atom_rgb" in fields and row["metadata"].get("kind") not in {"ball_stick_atom","cylinder_bond_atom"}:
                    raise ValueError("atom_rgb requires one issued atom, not a standalone sphere")
                change.update(recolor(members["ppt/presentation.xml"],root,row["shape_id"],
                                      _rgb(operation[next(iter(fields))],next(iter(fields)))))
            else:
                change.update(_recolor_atom(shape, row, operation["atom_rgb"]))
        elif fields == {"replace_panel"}:
            from panel_refresh import replace_group

            change.update(replace_group(root, row, shape, operation["replace_panel"]))
        elif fields == {"fit_mm"}:
            change.update(_fit_group(root, shape, row, operation["fit_mm"]))
        elif fields == {"ungroup"} and operation["ungroup"] is True:
            change["member_ids"] = _ungroup(root, shape)
        else:
            # Run the real writer and *all* eligibility checks. A matching
            # display string/color is not enough (runs, baseline, alpha, etc.).
            # Compare the complete affected properties, not unrelated freeform paths.
            before = _scalar_state(shape,fields)
            _edit(shape, row, operation)
            # Editing an independently located physical detail can preserve overlap
            # while breaking registration. Never move its neighbours automatically.
            if "move_mm" in fields and row.get("bounds_emu"):
                metadata = row.get("metadata") or {}
                inner = metadata.get("metadata") if isinstance(metadata, dict) else None
                if (isinstance(inner, dict) and inner.get("physical_surface")
                        and _shape_row(shape, row["parent_path"])[0]["bounds_emu"] != row["bounds_emu"]):
                    change["review_required"] = True
                    script_warnings.append(
                        f"Slide {slide} shape {row['shape_id']}: recheck physical registration and adjacent "
                        "interfaces after this move. Overlap alone does not verify alignment.")
            if before is not None and before == _scalar_state(shape,fields):
                checked_unchanged.append(change)
                continue
        changed.add(part)
        changes.append(change)
    timings["apply_operations_ms"] = round((time.perf_counter() - started) * 1000, 3)
    started = time.perf_counter()
    replacements = {part: E.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
                    for _, part, root in slides if part in changed}
    replacements.update(chart_parts)
    timings["serialize_slides_ms"] = round((time.perf_counter() - started) * 1000, 3)
    from office_output import EDITOR, serialize, username

    core_part = "docProps/core.xml"
    if changed and not chart_parts and core_part in members:
        core = _parse(members[core_part])
        editor = core.find(EDITOR)
        author = username()
        if editor is None or editor.text != author:
            if editor is None:
                editor = E.SubElement(core, EDITOR)
            editor.text = author
            replacements[core_part] = serialize(core)
            changed.add(core_part)
    destination.parent.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix=".native-patch-", dir=destination.parent) as folder:
        candidate = Path(folder) / "candidate.pptx"
        from office_zip import rewrite

        if changes:
            with ZipFile(io.BytesIO(data)) as original:
                rewrite(original, candidate, replacements, verified=True)
        else:
            # The caller still requested a new file. Preserve even ZIP metadata
            # and original editor; audit/reopen and no-overwrite publication below
            # are identical to the changed-file path.
            candidate.write_bytes(data)
        check = audit(candidate)
        check["warnings"].extend(script_warnings)
        structural_errors = [
            error for error in check["errors"]
            if "Unicode script characters in text" not in error
        ]
        if structural_errors:
            raise RuntimeError("Patched output failed structural audit: " + repr(structural_errors))
        from pptx import Presentation
        Presentation(candidate)  # Read only: do not serialize the package through the library.
        output_hash=_file_sha256(candidate)  # final audited inode; link it, do not reserialize
        if not changes and output_hash!=source_hash:
            raise RuntimeError("Unchanged copy differs from the frozen source")
        if _file_sha256(source) != source_hash:
            raise RuntimeError("Source changed during patching; no destination was published")
        os.link(candidate, destination)  # Atomic create without replacing an existing path.
    timings["zip_write_validation_publish_ms"] = round((time.perf_counter() - started) * 1000, 3)
    timings["total_ms"] = round((time.perf_counter() - total_started) * 1000, 3)
    return {"source_sha256": source_hash,
            "output_sha256": output_hash,
            "changed_parts": sorted(changed), "changes": changes,
            **({"checked_unchanged": checked_unchanged,
                "file_effect": "edited_copy" if changes else "byte_identical_copy"} if checked_unchanged else {}),
            "untouched_parts": "Original uncompressed member bytes retained",
            "validation": {"selected_ooxml_audit": "pass", "warnings": check["warnings"],
                           "python_pptx_read": "pass", "powerpoint": "not performed"},
            "timings_ms": timings,
            "limitations": "Connected moves update qualified native endpoints. Labels and source parameters require their own edits. Timings cover this local patch process and exclude model reasoning, external Office startup and PowerPoint visual inspection."}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    inventory = commands.add_parser("inventory")
    inventory.add_argument("pptx")
    inventory.add_argument("--slide", type=int)
    inventory.add_argument("--metadata", type=json.loads)
    inventory.add_argument("--panel-hashes", action="store_true", help="Fingerprint raster pictures and native group content")
    patch = commands.add_parser("patch")
    patch.add_argument("source")
    patch.add_argument("destination")
    patch.add_argument("--operations", required=True, type=Path, help="JSON array of targeted edits")
    patch.add_argument("--expected-sha256")
    args = parser.parse_args(argv)
    if args.command == "inventory":
        value = read_inventory(args.pptx, slide=args.slide, metadata=args.metadata)
        if args.panel_hashes:
            from panel_refresh import inventory as panels
            for item in value["slides"]:
                selected = {r["shape_id"] for r in item["shapes"] if not r["parent_path"]}
                item["artwork"] = list(panels(args.pptx, item["slide"], selected=selected).values())
    else:
        value = patch_pptx(args.source, args.destination,
                           json.loads(args.operations.read_text(encoding="utf-8")), args.expected_sha256)
    print(json.dumps(value, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
