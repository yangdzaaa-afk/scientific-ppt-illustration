# SPDX-License-Identifier: MIT
"""Insert a trusted, independently saved ChemDraw drawing into one existing frame."""

import argparse
from collections import Counter
from copy import copy, deepcopy
from io import BytesIO
from pathlib import Path
from struct import unpack_from
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from check_chemdraw import inspect_presentation, verify_expected
from chemdraw_measure import SCALE_NS, describe
from office_output import serialize, write
from origin_package import digest, relationships
from pptx import Presentation
from pptx.oxml.ns import qn


def frame_info(path, key):
    page, name = key.split("/", 1)
    slide = Presentation(path).slides[int(page) - 1]
    (frame,) = [
        f
        for f in slide._element.xpath(".//p:graphicFrame")
        if f.xpath("./p:nvGraphicFramePr/p:cNvPr")[0].get("name") == name
    ]
    if frame.xpath("ancestor::p:grpSp"):
        raise ValueError("Choose an ungrouped drawing")

    def part(nodes, tag):
        (rid,) = {n.get(qn(tag)) for n in nodes}
        return str(slide.part.rels[rid].target_part.partname).lstrip("/")

    objects = frame.xpath(".//p:oleObj")
    return (
        slide,
        frame,
        objects,
        part(objects, "r:id"),
        part(frame.xpath(".//p:oleObj/p:pic/p:blipFill/a:blip"), "r:embed"),
    )


def identity_review(before, after, keys):
    """Report new same-slide matches by saved structure; never transfer facts by proximity."""
    findings = []
    for key in keys:
        old, new = before[key].get("smiles"), after[key].get("smiles")
        if not old or not new or old == new:
            continue
        matches = sorted(k for k, row in after.items() if k != key
                         and k.partition("/")[0] == key.partition("/")[0]
                         and row.get("smiles") == new)
        findings.append({"object": key, "same_structure_on_slide": matches,
                         "check": "结构已变；核对绑定编号、条件及数据。同一结构可有不同工况，不自动合并或改值。"})
    return {"structure_review": findings, "review_required": True} if findings else {}


def transplant(
    source, key, donor, spec, bond_pt=None, *, generated=False, placement=None,
    donor_key="1/Revised", review=None,
):
    before = inspect_presentation(source, edited=True)
    if key not in before:
        raise ValueError("Unknown drawing")
    verify_expected(inspect_presentation(donor, edited=True), {donor_key: spec})
    slide, frame, objects, ole, emf = frame_info(source, key)
    _, _, fresh, new_ole, new_emf = frame_info(donor, donor_key)
    with ZipFile(source) as src, ZipFile(donor) as other:
        uses = Counter()
        for part in src.namelist():
            if part.endswith(".rels") and "/_rels/" in part:
                uses.update(
                    v[0]
                    for v in relationships(
                        src, part.replace("/_rels/", "/")[:-5]
                    ).values()
                )
        if uses[ole] != 1 or uses[emf] != 1 or not emf.lower().endswith(".emf"):
            raise ValueError("Require private OLE and EMF parts")
        for rid in {
            objects[0].get(qn("r:id")),
            frame.xpath(".//a:blip")[0].get(qn("r:embed")),
        }:
            if any(
                not any(parent == frame for parent in n.iterancestors())
                for n in slide._element.xpath(".//*[@r:id or @r:embed]")
                if rid in (n.get(qn("r:id")), n.get(qn("r:embed")))
            ):
                raise ValueError("Shared frame relationship")
        data = other.read(new_ole)
        image = other.read(new_emf)
        if image[40:44] != b" EMF":
            raise ValueError("Expected native EMF")
        l, t, r, b = unpack_from("<4i", image, 24)
        w, h = (r - l) * 360, (b - t) * 360
        if min(w, h) <= 0:
            raise ValueError("Invalid preview")
        scale = min(frame.cx / w, frame.cy / h)
        if generated:
            metrics = fresh[0].getparent()
            while metrics.tag != qn("p:graphicFrame"):
                metrics = metrics.getparent()
            native = metrics.find(".//" + SCALE_NS + "drawing")
            if native is None:
                raise ValueError("Missing display measurements")
            # Reuse the measured vector dimensions. Keep the old centre and
            # shared scale when possible, fitting a larger replacement uniformly.
            w, h = float(native.get("width")), float(native.get("height"))
            scale = min(frame.cx / w, frame.cy / h, metrics.cx / w, metrics.cy / h)
        elif bond_pt is not None:
            import olefile

            with olefile.OleFileIO(BytesIO(data)) as storage:
                _, dims = describe(storage.openstream("CONTENTS").read())
            if not dims["bond"] or not 0 < bond_pt <= dims["bond"] * scale + 1e-5:
                raise ValueError("Requested bond length does not fit")
            scale = bond_pt / dims["bond"]
        cx, cy = round(w * scale), round(h * scale)
        x, y = (
            frame.x + round((frame.cx - cx) / 2),
            frame.y + round((frame.cy - cy) / 2),
        )
        if generated and placement:
            x, y, cx, cy = placement
        frame.x, frame.y, frame.cx, frame.cy = x, y, cx, cy
        for obj in objects:
            obj.set("progId", fresh[0].get("progId"))
            for attr, value in (("imgW", cx), ("imgH", cy)):
                obj.set(attr, str(value))
        for xf in frame.xpath(".//p:pic/p:spPr/a:xfrm"):
            xf.find(qn("a:off")).attrib.update({"x": str(x), "y": str(y)})
            xf.find(qn("a:ext")).attrib.update({"cx": str(cx), "cy": str(cy)})
        for node in frame.findall(".//" + SCALE_NS + "drawing"):
            ext = node.getparent()
            ext.getparent().remove(ext)
        if generated:
            identity = frame.find("./" + qn("p:nvGraphicFramePr") + "/" + qn("p:cNvPr"))
            ext = identity.find(qn("a:extLst"))
            if ext is None:
                from lxml.etree import SubElement

                ext = SubElement(identity, qn("a:extLst"))
            ext.append(deepcopy(native.getparent()))
        changes = {
            ole: data,
            emf: image,
            str(slide.part.partname).lstrip("/"): serialize(slide._element),
        }
        buf = BytesIO()
        with ZipFile(buf, "w") as out:
            for info in src.infolist():
                out.writestr(
                    copy(info),
                    changes[info.filename]
                    if info.filename in changes
                    else src.read(info),
                )
    result = buf.getvalue()
    after = inspect_presentation(BytesIO(result), edited=True)
    verify_expected(after, {key: spec})
    if before.keys() != after.keys() or any(
        before[k] != after[k] for k in before if k != key
    ):
        raise ValueError("Unexpected secondary drawing change")
    if review is not None:
        review.update(identity_review(before, after, [key]))
    return result


def _retain(slide, frame, data, mol, core, scheme, smiles):
    """Keep the common atoms stationary if the new extent has room."""
    from dataclasses import replace
    import numpy as np
    from rdkit import Chem
    from chemdraw_ole import shared
    from chemdraw_measure import records

    meta = frame.find(".//" + SCALE_NS + "drawing")
    props, marked = {}, set()
    atom = -1
    for stack, t, v in records(data):
        if len(stack) == 1:
            props[t] = v
        if t == 0x8004:
            atom += 1
        if t == 0x301 and stack[-1][0] == 0x8004 and v == b"\x04\x00":
            marked.add(atom)
    if 0x300 in props and len(props[0x300]) == 20:
        scheme = replace(scheme, accent=props[0x300][-6::2].hex().upper())
    if 0x805 in props and int.from_bytes(props[0x805], "little") >= 65536:
        ratio = scheme.bond_pt / (int.from_bytes(props[0x805], "little") / 65536)
        scaled = {
            name: int.from_bytes(props[tag], "little") / 65536 * ratio
            for name, tag in (
                ("bold_pt", 0x806),
                ("hash_pt", 0x809),
                ("margin_pt", 0x808),
            )
            if tag in props
        }
        if 0x804 in props:
            scaled["spacing"] = int.from_bytes(props[0x804], "little") / 1000
        if 0x803 in props:
            scaled["angle"] = int.from_bytes(props[0x803], "little") / 65536
        if 0x100 in props and len(props[0x100]) > 10:
            scaled["font"] = props[0x100][10:].decode("ascii")
        scheme = replace(scheme, **scaled)
    d = shared(smiles, scheme=scheme, core=core)
    match = mol.GetSubstructMatch(Chem.MolFromSmarts(core[0]))
    highlight = [new for prev, new in zip(match, d.core) if prev in marked]
    if meta.get("centerX") is None or meta.get("centerY") is None:
        return scheme, highlight, None
    centroid = np.array([frame.x, frame.y]) + np.array([frame.cx, frame.cy]) * [
        float(meta.get("centerX")) / float(meta.get("width")),
        float(meta.get("centerY")) / float(meta.get("height")),
    ]
    pts = np.array([d.atoms[i] for i in d.core])
    unit = scheme.bond_pt * 12700
    target = (
        centroid
        + (np.mean(core[1], axis=0) * [1, -1] - pts.mean(axis=0) / d.bond) * unit
    )
    x, y = map(round, target)
    w, h = round(d.width / d.bond * unit), round(d.height / d.bond * unit)
    prs = slide.part.package.presentation_part.presentation
    clear = x >= 0 and y >= 0 and x + w <= prs.slide_width and y + h <= prs.slide_height
    for shape in slide.shapes:
        if shape._element == frame:
            continue
        if (
            x < shape.left + shape.width
            and x + w > shape.left
            and y < shape.top + shape.height
            and y + h > shape.top
        ):
            clear = False
            break
    return scheme, highlight, (x, y, w, h) if clear else None


def substitute(source, key, smiles, output, *, match=None, keep_core=False):
    """Replace one identified structure and its private vector preview without activation."""
    from chemdraw_ole import SchemeScale, add_chemdraw

    source, output = Path(source), Path(output)
    if (
        source.suffix.lower() != ".pptx"
        or output.suffix.lower() != ".pptx"
        or output.exists()
    ):
        raise ValueError("Supply an existing PPTX and a new PPTX path")
    signature = digest(source.read_bytes())
    original = inspect_presentation(source, edited=True, metrics=True)
    if key not in original:
        raise ValueError("Unknown ChemDraw object")
    if match:
        verify_expected(original, {key: {"smiles": match}})
    display = original[key]["display"]
    fields = ("bond_pt", "label_pt", "line_pt")
    if not all(k in display for k in fields) or display["distortion"] > 0.02:
        raise ValueError("Use a measured undistorted molecule or provide an edited CDX")
    scheme = SchemeScale(*(display[k] for k in fields))
    doc = Presentation()
    slide = doc.slides.add_slide(doc.slide_layouts[6])
    core = None
    placement = None
    highlight = []
    if keep_core:
        from chemical_layout import common_core
        from rdkit import Chem
        import olefile

        old_slide, old_frame, _, part, _ = frame_info(source, key)
        with ZipFile(source) as z, olefile.OleFileIO(BytesIO(z.read(part))) as storage:
            original_cdx = storage.openstream("CONTENTS").read()
            molecules = Chem.MolsFromCDXML(original_cdx)
        if len(molecules) != 1 or not molecules[0].GetNumConformers():
            raise ValueError("A single molecule with existing coordinates is required")
        core = common_core([smiles], previous=molecules[0])
        if display["source"] == "drawing":
            scheme, highlight, placement = _retain(
                old_slide, old_frame, original_cdx, molecules[0], core, scheme, smiles
            )
    add_chemdraw(
        slide,
        "Revised",
        smiles,
        (0, 0, 4032, 4032),
        scheme=scheme,
        core=core,
        highlight=highlight,
    )
    with TemporaryDirectory() as tmp:
        donor = Path(tmp) / "donor.pptx"
        doc.save(donor)
        result = transplant(
            source, key, donor, {"smiles": smiles}, generated=True, placement=placement
        )
    if digest(source.read_bytes()) != signature:
        raise RuntimeError("Source changed during edit")
    saved = inspect_presentation(BytesIO(result), edited=True, metrics=True)
    row = saved[key]
    write(result, output, source=source)
    return {
        **identity_review(original, saved, [key]),
        "object": key,
        "display": row["display"],
        "fit_scale": round(row["display"]["bond_pt"] / scheme.bond_pt, 5),
    }


def update(source, key, cdx, output, expected, bond_pt=None):
    source, cdx = Path(source), Path(cdx)
    if cdx.suffix.lower() != ".cdx" or Path(output).suffix.lower() != ".pptx":
        raise ValueError("Require CDX input and a new PPTX output")
    original = digest(source.read_bytes())
    content = cdx.read_bytes()
    row, _ = describe(content)
    verify_expected({key: row}, {key: expected})
    with TemporaryDirectory() as tmp:
        from office_session import powerpoint_session

        native = Path(tmp) / "drawing.cdx"
        native.write_bytes(content)
        donor = Path(tmp) / "donor.pptx"
        with powerpoint_session() as app:
            doc = app.Presentations.Add(False)
            try:
                slide = doc.Slides.Add(1, 12)
                obj = slide.Shapes.AddOLEObject(
                    0, 0, FileName=str(native), Link=False, DisplayAsIcon=False
                )
                obj.Name = "Revised"
                doc.SaveAs(str(donor), 24)
            finally:
                doc.Saved = True
                doc.Close()
                obj = slide = doc = None
        review = {}
        result = transplant(source, key, donor, expected, bond_pt, review=review)
        if digest(source.read_bytes()) != original:
            raise ValueError("Source changed during edit")
        write(result, output, source=source)
        return review


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("source", "key", "cdx", "output"):
        parser.add_argument(k)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--smiles")
    group.add_argument("--text")
    parser.add_argument("--bond-pt", type=float)
    a = parser.parse_args()
    review = update(
        a.source,
        a.key,
        a.cdx,
        a.output,
        {"smiles": a.smiles} if a.smiles else {"text": a.text},
        a.bond_pt,
    )
    if review:
        import json
        print(json.dumps(review, ensure_ascii=False))
