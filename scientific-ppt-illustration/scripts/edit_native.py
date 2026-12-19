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
    root = _parse(members["ppt/presentation.xml"])
    relations = _parse(members["ppt/_rels/presentation.xml.rels"])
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
        slides.append((index, part, _parse(members[part])))
    return data, infos, members, comment, slides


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
    return {}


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


def _shapes(slide):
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
                   "text": None,
                   "fill": _fill_summary(node),
                   "metadata": _metadata(identity),
                   "alt_text": identity.get("descr", "")}
            body = node.find("p:txBody", N)
            row["text"] = ("\n".join("".join(p.xpath(".//a:t/text()", namespaces=N))
                                     for p in body.findall("a:p", N))
                           if body is not None else None)
            yield row, node
            if _local(node) == "grpSp":
                yield from visit(node, parents + [{"shape_id": shape_id, "name": name}])

    yield from visit(tree, [])


def read_inventory(pptx):
    """Inventory slides in presentation order, including nested shape identities."""
    data, _, _, _, slides = _load(pptx)
    return {"source_sha256": hashlib.sha256(data).hexdigest(),
            "bounds_coordinates": "parent-local EMU; inherited transforms are not resolved",
            "slides": [{"slide": index, "part": part,
                        "shapes": [row for row, _ in _shapes(root)]}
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
        for run in runs:
            copy = deepcopy(run)
            props = copy.find("a:rPr", N)
            if props is not None:
                props.attrib.pop("baseline", None)
                if props.find("a:hlinkClick",N) is not None:
                    raise ValueError("Choose one text run to preserve links")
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


def _edit(shape, row, operation):
    fields = set(operation) - {"slide", "shape_id", "name", "semantic_id", "within"}
    if not fields or fields - {"fill_rgb", "opacity", "move_mm", "text", "formula", "run"}:
        raise ValueError("Expected fill_rgb, opacity, move_mm, text or formula fields")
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
            rgb = operation["fill_rgb"]
            if not isinstance(rgb, str) or not re.fullmatch(r"#?[0-9a-fA-F]{6}", rgb):
                raise ValueError("fill_rgb must be a six-digit hexadecimal color")
            color.set("val", rgb.lstrip("#").upper())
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
        if row["parent_path"]:
            raise ValueError("move_mm supports top-level shapes only; nested coordinates need a scene transform")
        if _local(shape) == "cxnSp":
            raise ValueError("Move connected endpoints explicitly; connector routing is not handled here")
        references = shape.getroottree().xpath("//a:stCxn | //a:endCxn", namespaces=N)
        if any(reference.get("id") == str(row["shape_id"]) for reference in references):
            raise ValueError("Shape has attached connectors; update and validate their endpoints together")
        move = operation["move_mm"]
        if not isinstance(move, (tuple, list)) or len(move) != 2:
            raise ValueError("move_mm must contain dx and dy")
        dx, dy = (_number(value, "move_mm") for value in move)
        transform = shape.find("p:grpSpPr/a:xfrm", N) if row["group"] else shape.find("p:spPr/a:xfrm", N)
        if transform is None:
            raise ValueError("Shape has no explicit native transform")
        offset = transform.find("a:off", N)
        if offset is None:
            raise ValueError("Shape has no explicit position")
        offset.set("x", str(int(offset.get("x")) + round(dx * EMU_PER_MM)))
        offset.set("y", str(int(offset.get("y")) + round(dy * EMU_PER_MM)))
    if fields & {"text","run","formula"}:
        _replace_runs(shape,operation)


def patch_pptx(source, destination, operations, expected_sha256=None):
    """Apply validated targeted edits to a new file; return a traceable report.

    Each operation has a 1-based slide number and one or more identifying
    selectors (shape_id, name, semantic_id). Selectors must resolve to exactly
    one shape. ``opacity`` is 0–100 opacity, not UI transparency. Moving a
    component does not update separate connectors or scene source parameters.
    """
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
    data, infos, members, comment, slides = _load(source)
    source_hash = hashlib.sha256(data).hexdigest()
    if expected_sha256 is not None and expected_sha256 != source_hash:
        raise ValueError("Source SHA256 conflict: inspect the user's latest edits before patching")
    input_audit = audit(source)
    if input_audit["errors"]:
        raise ValueError("Source failed structural audit: " + repr(input_audit["errors"]))
    by_index = {index: (part, root) for index, part, root in slides}
    changed = set()
    changes = []
    for operation in operations:
        if not isinstance(operation, dict):
            raise ValueError("Each operation must be an object")
        slide = operation.get("slide")
        if isinstance(slide, bool) or not isinstance(slide, int) or slide not in by_index:
            raise ValueError("slide must be an existing 1-based slide number")
        selectors = {key: operation[key] for key in ("shape_id", "name", "semantic_id") if key in operation}
        if not selectors:
            raise ValueError("Specify shape_id, name or semantic_id")
        if "shape_id" in selectors and (isinstance(selectors["shape_id"], bool) or
                not isinstance(selectors["shape_id"], int) or selectors["shape_id"] <= 0):
            raise ValueError("shape_id must be a positive integer")
        if any(not isinstance(selectors[key], str) or not selectors[key]
               for key in ("name", "semantic_id") if key in selectors):
            raise ValueError("name and semantic_id selectors must be nonempty strings")
        part, root = by_index[slide]
        group = operation.get("within")
        if "within" in operation and (not isinstance(group,str) or not group):
            raise ValueError("within must name an enclosing group")
        matches = [(row, shape) for row, shape in _shapes(root)
                   if (not group or any(parent["name"]==group for parent in row["parent_path"]))
                   and all((row["metadata"].get("id") if key == "semantic_id" else row[key]) == value
                          for key, value in selectors.items())]
        if len(matches) != 1:
            raise ValueError(f"Selectors must match one shape on slide {slide}; found {len(matches)}")
        row, shape = matches[0]
        _edit(shape, row, operation)
        changed.add(part)
        changes.append({"slide": slide, "shape_id": row["shape_id"], "name": row["name"],
                        "fields": sorted(set(operation) - {"slide", "shape_id", "name", "semantic_id", "within"})})
    replacements = {part: E.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
                    for _, part, root in slides if part in changed}
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".native-patch-", dir=destination.parent) as folder:
        candidate = Path(folder) / "candidate.pptx"
        with ZipFile(candidate, "w") as output:
            output.comment = comment
            for info in infos:
                output.writestr(info, replacements.get(info.filename, members[info.filename]))
        from office_output import metadata, write
        with ZipFile(candidate) as saved:
            extra = metadata(saved)
        if extra:
            write(candidate.read_bytes(), candidate, overwrite=True, source=source)
            changed.update(extra)
        check = audit(candidate)
        if check["errors"]:
            raise RuntimeError("Patched output failed structural audit: " + repr(check["errors"]))
        from pptx import Presentation
        Presentation(candidate)  # Read only: do not serialize the package through the library.
        if hashlib.sha256(source.read_bytes()).hexdigest() != source_hash:
            raise RuntimeError("Source changed during patching; no destination was published")
        os.link(candidate, destination)  # Atomic create without replacing an existing path.
    return {"source_sha256": source_hash,
            "output_sha256": hashlib.sha256(destination.read_bytes()).hexdigest(),
            "changed_parts": sorted(changed), "changes": changes,
            "untouched_parts": "Original uncompressed member bytes retained",
            "validation": {"selected_ooxml_audit": "pass", "warnings": check["warnings"],
                           "python_pptx_read": "pass", "powerpoint": "not performed"},
            "limitations": "Not general round-trip scene reconciliation; dependent connectors, labels and source parameters are not inferred."}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    inventory = commands.add_parser("inventory")
    inventory.add_argument("pptx")
    patch = commands.add_parser("patch")
    patch.add_argument("source")
    patch.add_argument("destination")
    patch.add_argument("--operations", required=True, type=Path, help="JSON array of targeted edits")
    patch.add_argument("--expected-sha256")
    args = parser.parse_args(argv)
    if args.command == "inventory":
        value = read_inventory(args.pptx)
    else:
        value = patch_pptx(args.source, args.destination,
                           json.loads(args.operations.read_text(encoding="utf-8")), args.expected_sha256)
    print(json.dumps(value, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
