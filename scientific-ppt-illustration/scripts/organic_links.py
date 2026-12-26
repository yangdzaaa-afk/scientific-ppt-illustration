# SPDX-License-Identifier: MIT
"""Slide-local bindings for electron overlays. No macros or Office callbacks."""

from copy import deepcopy
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from lxml import etree as ET
from pptx import Presentation
from pptx.oxml.ns import qn

from edit_native import _identity, _metadata, set_semantic_metadata
from office_output import write
from pptx_primitives import Canvas, U

KEY = "chemistry_overlay_v1"


def _box(shape):
    return [v / U for v in (shape.left, shape.top, shape.width, shape.height)]


def _digest(shape):
    import olefile

    def part(xpath, attr):
        node = shape._element.xpath(xpath)[0]
        return shape.part.related_part(node.get(qn(attr))).blob

    data = part(".//p:oleObj", "r:id")
    image = part(".//a:blip", "r:embed")
    with olefile.OleFileIO(BytesIO(data)) as obj:
        return sha256(obj.openstream("CONTENTS").read() + image).hexdigest()


def record(shape, item, drawing):
    """Keep the original atom order even if CDX atom numbering changes."""
    if any(p is None for p in drawing.atoms):
        raise ValueError("Use full structures for linked electron sites")

    def norm(x, y):
        return [round(x / drawing.width, 8), round(y / drawing.height, 8)]

    return dict(
        id=item["id"],
        shape=shape.shape_id,
        box=_box(shape),
        digest=_digest(shape),
        smiles=item["smiles"],
        points=[norm(*p) for p in drawing.atoms],
        radicals=[[i, *norm(x, y)] for i, x, y in drawing.radicals],
        glyphs=[
            [
                round(x / drawing.width, 6),
                round(y / drawing.height, 6),
                round(r / drawing.width, 6),
            ]
            for x, y, r in drawing.glyphs
        ],
        charges=[[i, *norm(x, y), r / drawing.width] for i, x, y, r in drawing.charges],
        hydrogens=item.get("hydrogens", []),
        sites=item.get("sites", []),
    )


def attach(canvas, records, spec, box, obstacles, scheme, prefix):
    """Bind the owner and each shape by slide-local IDs, independent of z order."""
    from organic_arrows import paint_step

    if not any(r["sites"] for r in records) and not any(
        spec.get(k) for k in ("arrows", "contacts", "transition_state")
    ):
        return
    recipe = dict(
        records=records,
        bounds=list(box),
        obstacles=obstacles,
        bond=scheme.bond_pt / 0.8,
        label=scheme.label_pt / 0.8,
        color=scheme.accent,
        prefix=str(prefix),
        arrows=spec.get("arrows", []),
        contacts=spec.get("contacts", []),
        transition_state=spec.get("transition_state", False),
    )
    start = len(canvas.slide.shapes)
    paint_step(canvas, recipe)
    marks = list(canvas.slide.shapes)[start:]
    recipe["marks"] = [s.shape_id for s in marks]
    if marks:
        set_semantic_metadata(marks[0], {KEY: recipe})


def node_overlay(canvas, item, drawing, box, scheme, name):
    if not (
        item.get("sites")
        or item.get("arrows")
        or item.get("transition_state")
        or item.get("contacts")
    ):
        return
    shape = canvas.slide.shapes[-1]
    p = item.get("padding", 0)
    x, y, w, h = box
    bounds = (max(0, x - p), max(0, y - p), w + 2 * p, h + 2 * p)
    attach(canvas, [record(shape, item, drawing)], item, bounds, [], scheme, name)


def _geometry_key(shape):
    return tuple(None if elem is None else tuple((c.tag, tuple(sorted(c.attrib.items()))) for c in elem.iter())
                 for tag in ("a:xfrm", "a:custGeom", "a:prstGeom")
                 for elem in [shape._element.spPr.find(qn(tag))])


def _geometry(target, source):
    """Update position/curve only. Preserve paint, identifiers, bylines and text."""
    changed = False
    for tag in ("a:xfrm", "a:custGeom"):
        a = target._element.spPr.find(qn(tag))
        b = source._element.spPr.find(qn(tag))
        if a is None and b is None:
            continue
        if a is None or b is None:
            raise ValueError("A linked annotation was converted to another shape")

        def value(node):
            return [(c.tag, sorted(c.attrib.items())) for c in node.iter()]

        if value(a) != value(b):
            a.getparent().replace(a, deepcopy(b))
            changed = True
    return changed


def relink(source, output=None, slide=None, *, expected_sha=None):
    """A missing output performs only the same frame/anchor checks in memory."""

    from organic_arrows import paint_step

    source = Path(source)
    output = Path(output) if output is not None else None
    if output is not None and (output.suffix.lower() != ".pptx" or output.exists() or output.is_symlink()):
        raise ValueError("Supply a new PPTX destination")
    raw = source.read_bytes()
    digest = sha256(raw).hexdigest()
    if expected_sha is not None and digest != expected_sha:
        raise ValueError("The selected mechanism PPTX has changed; bind the current source")
    with ZipFile(BytesIO(raw)) as pkg:
        names = pkg.namelist()
        if source.suffix.lower() != ".pptx" or len(names) != len(set(names)) or any(
                n.lower().startswith("_xmlsignatures/") or n.lower().endswith("vbaproject.bin") for n in names):
            raise ValueError("A regular unsigned, macro-free PPTX without duplicate parts is required")
        parser = ET.XMLParser(resolve_entities=False, no_network=True)
        types = ET.fromstring(pkg.read("[Content_Types].xml"), parser)
        main = types.xpath("//*[local-name()='Override' and @PartName='/ppt/presentation.xml']/@ContentType")
        if main != ["application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"] or any(
                "vbaproject" in str(v).lower() or "macroenabled" in str(v).lower() or "digital-signature" in str(v).lower()
                for v in types.xpath("//@ContentType")):
            raise ValueError("A regular unsigned, macro-free PPTX is required")
        if ET.fromstring(pkg.read("ppt/presentation.xml"), parser).find(qn("p:modifyVerifier")) is not None:
            raise ValueError("The presentation is write-protected; no change will be made")
    prs = Presentation(BytesIO(raw))
    if slide is not None and (type(slide) is not int or not 1 <= slide <= len(prs.slides)):
        raise ValueError(f"Select one existing slide (1–{len(prs.slides)})")
    parts = {}
    report = {"source_sha256": digest, "slide": slide, "linked": 0, "updated": 0, "shapes": 0}
    for i, pg in enumerate(prs.slides, 1):
        if slide is not None and i != slide:
            continue
        shapes = {s.shape_id: s for s in pg.shapes}
        if len(shapes) != len(pg.shapes):
            raise ValueError("Duplicate slide shape IDs prevent unambiguous binding")
        touched = False
        seen_marks = set()
        for parent in shapes.values():
            if not parent._element.xpath("./*/p:cNvPr"):
                continue
            identity = _identity(parent._element)
            if identity is None:
                continue
            meta = _metadata(identity)
            if KEY not in meta:
                continue
            data = meta[KEY]
            report["linked"] += 1
            ids = data["marks"]
            frames = [r["shape"] for r in data["records"]]
            if (not ids or ids[0] != parent.shape_id or len(ids) != len(set(ids)) or
                    seen_marks.intersection(ids) or len(frames) != len(set(frames)) or
                    any(k not in shapes or shapes[k]._element.tag != qn("p:sp") for k in ids)):
                raise ValueError(
                    "Linked electron annotations were removed, duplicated or grouped"
                )
            seen_marks.update(ids)
            original = deepcopy(data)
            moved = False
            for rec in data["records"]:
                frame = shapes.get(rec["shape"])
                if (
                    frame is None
                    or frame._element.tag != qn("p:graphicFrame")
                    or len(frame._element.xpath(".//p:oleObj[p:embed and @progId='ChemDraw.Document.6.0']")) != 1
                    or _digest(frame) != rec["digest"]
                ):
                    raise ValueError(
                        f"Slide {i}: linked structure or preview changed. Reassign atom anchors before updating"
                    )
                new = _box(frame)
                old = rec["box"]
                transforms = frame._element.xpath("./p:xfrm|.//p:pic/p:spPr/a:xfrm")
                crops = frame._element.xpath(".//p:pic/p:blipFill/a:srcRect|.//p:pic/p:blipFill/a:stretch/a:fillRect")
                if (any(abs(a - b) > 0.05 for a, b in zip(new[2:], old[2:]))
                        or any(int(n.get("rot", 0)) or any(n.get(k, "0").lower() not in ("0", "false")
                               for k in ("flipH", "flipV")) for n in transforms)
                        or any(int(n.get(k, 0)) for n in crops for k in ("l", "t", "r", "b"))):
                    raise ValueError(
                        "Reflow supports translation at the existing bond scale"
                    )
                if any(abs(a - b) > 0.005 for a, b in zip(old, new)):
                    moved = True
                    rec["box"] = new
            if not moved:
                continue
            scratch = Canvas(prs.slide_width / U, prs.slide_height / U)
            paint_step(scratch, data)
            prior = Canvas(prs.slide_width / U, prs.slide_height / U)
            paint_step(prior, original)
            for k, shape, before in zip(
                data["marks"], scratch.slide.shapes, prior.slide.shapes, strict=True
            ):
                old_key, new_key = _geometry_key(before), _geometry_key(shape)
                if old_key == new_key:
                    continue  # an unrelated mark can have its own hand-edited position
                if _geometry_key(shapes[k]) not in (old_key, new_key):
                    raise ValueError("A linked annotation was reshaped or moved manually; confirm its new anchors before relinking")
                if (
                    min(shape.left, shape.top) < 0
                    or shape.left + shape.width > prs.slide_width
                    or shape.top + shape.height > prs.slide_height
                ):
                    raise ValueError("Electronic annotation would exceed the slide")
                report["shapes"] += int(_geometry(shapes[k], shape))
            set_semantic_metadata(parent, meta)
            touched = True
            report["updated"] += 1
        if touched:
            parts[str(pg.part.partname).lstrip("/")] = ET.tostring(
                pg._element, encoding="UTF-8", xml_declaration=True, standalone=True
            )
    if not report["linked"]:
        raise ValueError("No linked electron overlays on the selected slides")
    if source.read_bytes() != raw:
        raise RuntimeError("The source changed during reflow")
    if output is None:
        return report
    buf = BytesIO()
    with ZipFile(BytesIO(raw)) as z, ZipFile(buf, "w") as new:
        for info in z.infolist():
            new.writestr(info, parts.get(info.filename, z.read(info)))
    if source.read_bytes() != raw:
        raise RuntimeError("The source changed during reflow")
    # Part-local geometry edit: do not reserialize unrelated slides or document metadata.
    write(buf.getvalue(), output, source=source, edited=False)
    return report
