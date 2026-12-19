# SPDX-License-Identifier: MIT
"""Inspect Origin objects without activation. Replace only private OLE/EMF pairs."""

import posixpath
from collections import Counter
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from lxml import etree as ET

P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def digest(data):
    return sha256(data).hexdigest()


def xml(z, part):
    return ET.fromstring(
        z.read(part), ET.XMLParser(resolve_entities=False, no_network=True)
    )


def relationships(z, part):
    folder, name = posixpath.split(part)
    path = posixpath.join(folder, "_rels", name + ".rels")
    rels = {}
    for r in xml(z, path):
        if r.get("TargetMode") != "External":
            target = posixpath.normpath(posixpath.join(folder, r.get("Target"))).lstrip(
                "/"
            )
            rels[r.get("Id")] = (target, r.get("Type").split("/")[-1])
    return rels


def contents(data):
    import olefile

    with olefile.OleFileIO(BytesIO(data)) as obj:
        if not obj.exists("Contents"):
            raise ValueError("Missing Origin Contents stream")
        return obj.openstream("Contents").read()


def scan(path):
    """Return one record per visible shape identity, coalescing alternate markup."""
    rows = {}
    with ZipFile(path) as z:
        if len(z.namelist()) != len(set(z.namelist())):
            raise ValueError("Duplicate package parts")
        pres = "ppt/presentation.xml"
        slides = relationships(z, pres)
        for page, sid in enumerate(xml(z, pres).find(P + "sldIdLst"), 1):
            part = slides[sid.get(R + "id")][0]
            rels = relationships(z, part)
            for obj in xml(z, part).iter(P + "oleObj"):
                prog = obj.get("progId", "")
                if not prog.lower().startswith("origin"):
                    continue
                frame = next(obj.iterancestors(P + "graphicFrame"))
                name = frame.find(".//" + P + "cNvPr").get("name")
                key = f"{page}/{name}"
                if obj.find(P + "link") is not None:
                    raise ValueError(f"{key}: external Origin link")

                def resolve(rid, kind):
                    value, role = rels.get(rid, (None, None))
                    if not value or role != kind or value not in z.namelist():
                        raise ValueError(f"{key}: invalid embedded {kind}")
                    return value

                ole = resolve(obj.get(R + "id"), "oleObject")
                blip = obj.find(".//" + A + "blip")
                if blip is None:
                    # Office also writes a bare oleObj inside mc:Choice.
                    alternatives = [
                        n
                        for n in frame.iter(P + "oleObj")
                        if n.get(R + "id") == obj.get(R + "id")
                        and n.find(".//" + A + "blip") is not None
                    ]
                    if not alternatives:
                        raise ValueError(f"{key}: missing preview")
                    continue
                emf = resolve(blip.get(R + "embed"), "image")
                binary, preview = z.read(ole), z.read(emf)
                if not emf.lower().endswith(".emf") or preview[40:44] != b" EMF":
                    raise ValueError(f"{key}: expected EMF")
                off = frame.find(P + "xfrm/" + A + "off")
                ext = frame.find(P + "xfrm/" + A + "ext")
                box = [
                    int(node.get(k)) / 36000
                    for node, k in [(off, "x"), (off, "y"), (ext, "cx"), (ext, "cy")]
                ]
                row = dict(
                    ole=ole,
                    emf=emf,
                    progId=prog,
                    box_mm=box,
                    ole_sha256=digest(binary),
                    contents_sha256=digest(contents(binary)),
                    emf_sha256=digest(preview),
                    slide_part=part,
                )
                if key in rows and rows[key] != row:
                    raise ValueError(f"{key}: ambiguous name or inconsistent fallback")
                rows[key] = row
    return rows


def move_box(z, fresh, changes, prev, nxt, key, new):
    """Opt-in geometry from an already aligned donor on the same canvas."""

    def shape(root, panel):
        name = panel.split("/", 1)[1]
        candidates = [
            e
            for e in root.iter(P + "graphicFrame")
            if e.find(P + "nvGraphicFramePr/" + P + "cNvPr").get("name") == name
        ]
        if len(candidates) != 1 or candidates[0].getparent().tag != P + "spTree":
            raise ValueError("Expected a single top-level Origin frame")
        return candidates[0]

    def canvas(z):
        node = xml(z, "ppt/presentation.xml").find(P + "sldSz")
        return node.get("cx"), node.get("cy")

    if canvas(z) != canvas(fresh):
        raise ValueError("Donor canvas differs")
    part = prev["slide_part"]
    root = ET.fromstring(changes[part]) if part in changes else xml(z, part)
    old = shape(root, key)
    incoming = shape(xml(fresh, nxt["slide_part"]), new)
    donor_obj = next(incoming.iter(P + "oleObj"))
    for obj in old.iter(P + "oleObj"):
        for field in ("imgW", "imgH"):
            if donor_obj.get(field):
                obj.set(field, donor_obj.get(field))
    for transform in [old.find(P + "xfrm"), *old.iter(A + "xfrm")]:
        for tag in (A + "off", A + "ext"):
            transform.find(tag).attrib.update(
                incoming.find(P + "xfrm").find(tag).attrib
            )
    changes[part] = ET.tostring(
        root, encoding="UTF-8", xml_declaration=True, standalone=True
    )


def isolate_previews(path):
    """PowerPoint may coalesce identical preview media. Split them only in new builds."""
    rows = scan(path)
    counts = Counter(r["emf"] for r in rows.values())
    if max(counts.values(), default=0) < 2:
        return
    from tempfile import TemporaryDirectory

    from office_output import serialize, write

    with TemporaryDirectory(dir=path.parent) as folder:
        temp = Path(folder) / "isolated.pptx"
        with ZipFile(path) as z, ZipFile(temp, "w") as out:
            edits = {}
            serial = 0
            types = xml(z, "[Content_Types].xml")
            for row in rows.values():
                media = row["emf"]
                if counts[media] < 2:
                    continue
                counts[media] -= 1
                part = row["slide_part"]
                relfile = posixpath.join(
                    posixpath.dirname(part), "_rels", posixpath.basename(part) + ".rels"
                )
                if part not in edits:
                    edits[part] = xml(z, part)
                    edits[relfile] = xml(z, relfile)
                rels = edits[relfile]
                links = relationships(z, part)
                while True:
                    serial += 1
                    new = f"ppt/media/independent{serial}.emf"
                    rid = f"rIdPreview{serial}"
                    if new not in z.namelist() and rid not in links:
                        break
                changed = 0
                for frame in edits[part].iter(P + "graphicFrame"):
                    if not any(
                        links.get(o.get(R + "id")) == (row["ole"], "oleObject")
                        for o in frame.iter(P + "oleObj")
                    ):
                        continue
                    for blip in frame.iter(A + "blip"):
                        if links.get(blip.get(R + "embed")) == (media, "image"):
                            blip.set(R + "embed", rid)
                            changed += 1
                if not changed:
                    raise ValueError("Cannot separate shared preview")
                ET.SubElement(
                    rels,
                    rels[0].tag,
                    Id=rid,
                    Type=R[1:-1] + "/image",
                    Target="../media/" + posixpath.basename(new),
                )
                ET.SubElement(
                    types,
                    "{" + ET.QName(types).namespace + "}Override",
                    PartName="/" + new,
                    ContentType="image/x-emf",
                )
                out.writestr(new, z.read(media))
            edits["[Content_Types].xml"] = types
            for info in z.infolist():
                part = info.filename
                out.writestr(
                    info, serialize(edits[part]) if part in edits else z.read(part)
                )
        after = scan(temp)
        if (
            rows.keys() != after.keys()
            or len({r["emf"] for r in after.values()}) != len(rows)
            or any(rows[k] != (v | {"emf": rows[k]["emf"]}) for k, v in after.items())
        ):
            raise ValueError("Preview isolation failed")
        write(temp.read_bytes(), path, overwrite=True, source=path)


def replace(base, donor, pairs, output, *, donor_box=False, reuse_source=False):
    """Conservative update of same-aspect panels. Never touch shared parts."""
    source, other = scan(base), scan(donor)
    if not pairs or (not reuse_source and len(set(pairs.values())) != len(pairs)):
        raise ValueError("Supply distinct replacement panels")
    changes = {}
    with ZipFile(base) as z, ZipFile(donor) as fresh:
        uses = Counter()
        for name in z.namelist():
            if name.endswith(".rels") and "/_rels/" in name:
                part = name.replace("/_rels/", "/")[:-5]
                uses.update(v[0] for v in relationships(z, part).values())
        for k, new in pairs.items():
            prev, nxt = source[k], other[new]
            w, h = prev["box_mm"][2:]
            nw, nh = nxt["box_mm"][2:]
            if prev["progId"] != nxt["progId"] or (
                not donor_box and abs(w * nh / (h * nw) - 1) > 0.003
            ):
                raise ValueError(f"{k}: incompatible class or aspect, reflow first")
            if donor_box:
                move_box(z, fresh, changes, prev, nxt, k, new)
            for role in ("ole", "emf"):
                target = prev[role]
                if (
                    uses[target] != 1
                    or sum(x[role] == target for x in source.values()) != 1
                ):
                    raise ValueError(f"{k}: shared {role}, isolate before replacing")
                changes[target] = fresh.read(nxt[role])
        out = BytesIO()
        with ZipFile(out, "w") as dest:
            for info in z.infolist():
                data = (
                    changes[info.filename] if info.filename in changes else z.read(info)
                )
                dest.writestr(info, data)
        result = scan(out)
        for k, row in result.items():
            expected = other[pairs[k]] if k in pairs else source[k]
            if donor_box and row["box_mm"] != expected["box_mm"]:
                raise ValueError(f"{k}: failed geometry round trip")
            if any(row[key] != expected[key] for key in ("ole_sha256", "emf_sha256")):
                raise ValueError(f"{k}: failed round trip")
        from office_output import write

        write(out.getvalue(), output, source=base)
    return result


def repair_preview_ids(path):
    """PowerPoint writes id=0 for each nested OLE picture on some Windows builds."""
    from tempfile import NamedTemporaryFile

    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        dest = Path(tmp.name)
    try:
        with ZipFile(path) as z, ZipFile(dest, "w") as out:
            for info in z.infolist():
                data = z.read(info)
                if info.filename.startswith(
                    "ppt/slides/slide"
                ) and info.filename.endswith(".xml"):
                    root = xml(z, info.filename)
                    used = {int(n.get("id")) for n in root.iter(P + "cNvPr")}
                    changed = False
                    for obj in root.iter(P + "oleObj"):
                        if not obj.get("progId", "").lower().startswith("origin"):
                            continue
                        for node in obj.iter(P + "cNvPr"):
                            if node.get("id") == "0":
                                ident = max(used) + 1
                                used.add(ident)
                                node.set("id", str(ident))
                                changed = True
                    if changed:
                        data = ET.tostring(
                            root,
                            encoding="UTF-8",
                            xml_declaration=True,
                            standalone=True,
                        )
                out.writestr(info, data)
        if scan(path) != scan(dest):
            raise ValueError("Preview repair changed Origin content")
        from office_output import write

        write(dest.read_bytes(), path, overwrite=True, source=path)
    finally:
        dest.unlink(missing_ok=True)
