# SPDX-License-Identifier: MIT
"""Inspect Origin objects without activation. Replace only private OLE/EMF pairs."""

import posixpath
from collections import Counter
from hashlib import sha256
from io import BytesIO
from math import isfinite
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
    seen = set()
    for r in xml(z, path):
        rid = r.get("Id")
        if not rid or rid in seen:
            raise ValueError(f"{path}: ambiguous relationship ID")
        seen.add(rid)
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


MC="{http://schemas.openxmlformats.org/markup-compatibility/2006}"


def _alternate_slot(a,b):
    if a.find(P+"nvGraphicFramePr/"+P+"cNvPr").get("id") != b.find(P+"nvGraphicFramePr/"+P+"cNvPr").get("id"):
        return False
    def branches(frame):
        return {node.getparent():node for node in frame.iterancestors()
                if node.tag in (MC+"Choice",MC+"Fallback") and node.getparent().tag==MC+"AlternateContent"}
    x,y=branches(a),branches(b)
    return any(w in y and v is not y[w] for w,v in x.items())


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
            named_frames = {}
            for obj in xml(z, part).iter(P + "oleObj"):
                prog = obj.get("progId", "")
                if not prog.lower().startswith("origin"):
                    continue
                frame = next(obj.iterancestors(P + "graphicFrame"))
                name = frame.find(".//" + P + "cNvPr").get("name")
                key = f"{page}/{name}"
                visited = named_frames.setdefault(key, set())
                if frame not in visited:
                    if any(not _alternate_slot(prior,frame) for prior in visited):
                        raise ValueError(f"{key}: multiple displayed Origin frames share this name; use a unique frame name")
                    visited.add(frame)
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


def _canvas(z):
    node = xml(z, "ppt/presentation.xml").find(P + "sldSz")
    return int(node.get("cx")), int(node.get("cy"))


def _plot_box(nxt, spec, canvas):
    """Fit a measured donor layer to a known row, with a uniform scale."""

    def rectangle(value):
        if (
            not isinstance(value, list)
            or len(value) != 4
            or not all(type(n) in (int, float) and isfinite(n) for n in value)
        ):
            raise ValueError("Specify four finite coordinates for each plot rectangle")
        if min(value[:2]) < 0 or min(value[2:]) <= 0:
            raise ValueError(
                "Plot rectangles need nonnegative origins and positive sizes"
            )
        return value

    left, top, width, height = rectangle(spec.get("donor_plot"))
    if left + width > 1 or top + height > 1:
        raise ValueError("donor_plot must lie within the original Origin frame")
    x, y, slot_width, slot_height = rectangle(spec.get("target_plot_mm"))
    page_width, page_height = [n / 36000 for n in canvas]
    if x + slot_width > page_width + 1e-9 or y + slot_height > page_height + 1e-9:
        raise ValueError("Target plot rectangle exceeds the slide")
    donor_width, donor_height = nxt["box_mm"][2:]
    frame_height = slot_height / height
    frame_width = frame_height * donor_width / donor_height
    plotted_width = frame_width * width
    if plotted_width > slot_width + 1e-9:
        raise ValueError("Donor plot is too wide at the requested height")
    frame_x = x + (slot_width - plotted_width) / 2 - frame_width * left
    frame_y = y - frame_height * top
    offset_x, offset_y, size_x, size_y = [
        round(n * 36000) for n in (frame_x, frame_y, frame_width, frame_height)
    ]
    if (
        min(offset_x, offset_y) < 0
        or min(size_x, size_y) < 1
        or offset_x + size_x > canvas[0]
        or offset_y + size_y > canvas[1]
    ):
        raise ValueError("Aligned Origin frame exceeds the slide")
    return [offset_x, offset_y, size_x, size_y]


def move_box(z, fresh, changes, prev, nxt, key, new, *, aligned=None):
    """Update the existing frame and alternate preview transforms together."""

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

    if aligned is None and _canvas(z) != _canvas(fresh):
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
    donor_transform = incoming.find(P + "xfrm")
    for transform in [old.find(P + "xfrm"), *old.iter(A + "xfrm")]:
        for tag in (A + "off", A + "ext"):
            attributes = donor_transform.find(tag).attrib
            if aligned is not None:
                axes, values = (
                    (("x", "y"), aligned[:2])
                    if tag == A + "off"
                    else (("cx", "cy"), aligned[2:])
                )
                attributes = dict(zip(axes, map(str, values)))
            transform.find(tag).attrib.update(attributes)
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


def _private_references(z, selected, inventory, equivalent_blips):
    """A picture or group can share the same rId; one relationship isn't one displayed owner."""
    by_part={}
    for key in selected:
        row=inventory[key]
        wanted=by_part.setdefault(row["slide_part"], {})
        for role in ("ole","emf"):
            wanted[row[role]]=(key,role,row)
    for part,wanted in by_part.items():
        rels=relationships(z,part)
        rids={rid:wanted[target] for rid,(target,_) in rels.items() if target in wanted}
        for node in xml(z,part).iter():
            for attr,rid in node.attrib.items():
                if not attr.startswith(R) or rid not in rids:continue
                key,role,row=rids[rid]
                if (role=="emf" and node.tag==A+"blip" and attr==R+"embed" and equivalent_blips
                        and (part,node.getroottree().getpath(node)) in equivalent_blips):
                    continue  # Attested branch of this same display slot, not an ordinary second picture.
                if role=="ole" and node.tag==P+"oleObj" and attr==R+"id":
                    owner=node
                elif role=="emf" and node.tag==A+"blip" and attr==R+"embed":
                    owner=next(node.iterancestors(P+"oleObj"),None)
                else:
                    owner=None
                frame=next(owner.iterancestors(P+"graphicFrame"),None) if owner is not None else None
                ident=frame.find(P+"nvGraphicFramePr/"+P+"cNvPr") if frame is not None else None
                if (ident is None or ident.get("name")!=key.split("/",1)[1] or owner.get("progId")!=row["progId"]
                        or rels.get(owner.get(R+"id"))!=(row["ole"],"oleObject")):
                    raise ValueError(f"{key}: shared {role} reference outside selected Origin frame; use a private OLE and preview")


def private_targets(z, selected, inventory, *, paired_previews=False, coverage=None):
    """Require both a private package part and a single rendered owner of each selected pair."""
    private = {role:Counter(row[role] for row in inventory.values()) for role in ("ole","emf")}
    uses = Counter()
    for name in z.namelist():
        if name.endswith(".rels") and "/_rels/" in name:
            part=name.replace("/_rels/","/")[:-5]
            uses.update(v[0] for v in relationships(z,part).values())
    for key in selected:
        for role in ("ole","emf"):
            target=inventory[key][role]
            if uses[target]!=1 or private[role][target]!=1:
                raise ValueError(f"{key}: shared {role}, isolate before replacing")
    from origin_alternate_views import attest
    equivalent_blips = set()
    extra = attest(z, selected, inventory, private=True, same_part_occurrences=equivalent_blips, coverage=coverage)
    _private_references(z,selected,inventory,equivalent_blips)
    if any(extra.values()) and not paired_previews:
        raise ValueError("Selected Origin slot has a separate alternate preview; use a verified fixed-frame pair replacement")
    return extra


def replace(base, donor, pairs, output, *, donor_box=False, reuse_source=False):
    """Replace private OLE/EMF pairs, optionally fitting a measured plot rectangle."""
    if not isinstance(pairs, dict) or not pairs:
        raise ValueError("Supply distinct replacement panels")
    alignments = {}
    selected = {}
    for key, value in pairs.items():
        if isinstance(value, dict):
            if donor_box or value.keys() != {"donor", "donor_plot", "target_plot_mm"}:
                raise ValueError(
                    "Use donor, donor_plot and target_plot_mm without --donor-box"
                )
            alignments[key] = value
            value = value["donor"]
        if not isinstance(value, str):
            raise ValueError("Supply a donor key of the form slide/object")
        selected[key] = value
    if not reuse_source and len(set(selected.values())) != len(selected):
        raise ValueError("Supply distinct replacement panels")
    source, other = scan(base), scan(donor)
    if selected.keys() - source.keys() or set(selected.values()) - other.keys():
        raise ValueError(
            "Origin panel key not found in base or donor. Use inspect for current keys."
        )
    changes = {}
    target_boxes = {}
    with ZipFile(base) as z, ZipFile(donor) as fresh:
        extra = private_targets(z,selected,source,paired_previews=True)
        from origin_alternate_views import attest
        attest(fresh,selected.values(),other)
        for k, new in selected.items():
            prev, nxt = source[k], other[new]
            if extra[k] and (donor_box or k in alignments):
                raise ValueError(f"{k}: separate alternate preview requires fixed-frame replacement, not a reflow")
            w, h = prev["box_mm"][2:]
            nw, nh = nxt["box_mm"][2:]
            if prev["progId"] != nxt["progId"] or (
                not donor_box
                and k not in alignments
                and abs(w * nh / (h * nw) - 1) > 0.003
            ):
                raise ValueError(f"{k}: incompatible class or aspect, reflow first")
            if donor_box:
                move_box(z, fresh, changes, prev, nxt, k, new)
                target_boxes[k] = nxt["box_mm"]
            elif k in alignments:
                aligned = _plot_box(nxt, alignments[k], _canvas(z))
                move_box(z, fresh, changes, prev, nxt, k, new, aligned=aligned)
                target_boxes[k] = [n / 36000 for n in aligned]
            for asset in extra[k]:
                changes[asset] = fresh.read(nxt["emf"])
            for role in ("ole", "emf"):
                target = prev[role]
                changes[target] = fresh.read(nxt[role])
        from office_zip import rewrite

        out = BytesIO()
        rewrite(z, out, changes)
        result = scan(out)
        with ZipFile(out) as check:
            if attest(check, selected, result, private=True) != extra:
                raise ValueError("Alternate Origin preview ownership changed")
        if result.keys() != source.keys():
            raise ValueError("Origin object identities changed")
        for k, row in result.items():
            expected = other[selected[k]] if k in selected else source[k]
            if row["box_mm"] != target_boxes.get(k, source[k]["box_mm"]):
                raise ValueError(f"{k}: failed geometry round trip")
            if any(row[key] != expected[key] for key in ("ole_sha256", "emf_sha256")):
                raise ValueError(f"{k}: failed round trip")
        from office_output import write

        write(out.getvalue(), output, source=base)
    return result


def repair_preview_ids(path, *, page_mm=None):
    """Normalize Origin preview IDs and optionally restore the exact canvas size."""
    from tempfile import NamedTemporaryFile

    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        dest = Path(tmp.name)
    try:
        with ZipFile(path) as z, ZipFile(dest, "w") as out:
            for info in z.infolist():
                data = z.read(info)
                if page_mm is not None and info.filename == "ppt/presentation.xml":
                    root = xml(z, info.filename)
                    size = root.find(P + "sldSz")
                    for key, mm in zip(("cx", "cy"), page_mm, strict=True):
                        size.set(key, str(round(mm * 36000)))
                    size.set("type", "custom")
                    data = ET.tostring(
                        root, encoding="UTF-8", xml_declaration=True, standalone=True
                    )
                elif info.filename.startswith(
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
