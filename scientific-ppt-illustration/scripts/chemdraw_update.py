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


def transplant(source, key, donor, spec, bond_pt=None, *, generated=False):
    before = inspect_presentation(source, edited=True)
    if key not in before:
        raise ValueError("Unknown drawing")
    verify_expected(inspect_presentation(donor, edited=True), {"1/Revised": spec})
    slide, frame, objects, ole, emf = frame_info(source, key)
    _, _, fresh, new_ole, new_emf = frame_info(donor, "1/Revised")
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
    return result


def substitute(source, key, smiles, output, *, match=None):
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
    add_chemdraw(slide, "Revised", smiles, (0, 0, 720, 540), scheme=scheme)
    with TemporaryDirectory() as tmp:
        donor = Path(tmp) / "donor.pptx"
        doc.save(donor)
        result = transplant(source, key, donor, {"smiles": smiles}, generated=True)
    if digest(source.read_bytes()) != signature:
        raise RuntimeError("Source changed during edit")
    row = inspect_presentation(BytesIO(result), edited=True, metrics=True)[key]
    write(result, output, source=source)
    return {
        "object": key,
        "display": row["display"],
        "fit_scale": round(row["display"]["bond_pt"] / scheme.bond_pt, 5),
    }


def update(source, key, cdx, output, expected, bond_pt=None):
    import win32com.client as wc

    source, cdx = Path(source), Path(cdx)
    if cdx.suffix.lower() != ".cdx" or Path(output).suffix.lower() != ".pptx":
        raise ValueError("Require CDX input and a new PPTX output")
    original = digest(source.read_bytes())
    content = cdx.read_bytes()
    row, _ = describe(content)
    verify_expected({key: row}, {key: expected})
    with TemporaryDirectory() as tmp:
        native = Path(tmp) / "drawing.cdx"
        native.write_bytes(content)
        donor = Path(tmp) / "donor.pptx"
        app = wc.Dispatch("PowerPoint.Application")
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
        result = transplant(source, key, donor, expected, bond_pt)
        if digest(source.read_bytes()) != original:
            raise ValueError("Source changed during edit")
        write(result, output, source=source)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("source", "key", "cdx", "output"):
        parser.add_argument(k)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--smiles")
    group.add_argument("--text")
    parser.add_argument("--bond-pt", type=float)
    a = parser.parse_args()
    update(
        a.source,
        a.key,
        a.cdx,
        a.output,
        {"smiles": a.smiles} if a.smiles else {"text": a.text},
        a.bond_pt,
    )
