# SPDX-License-Identifier: MIT
"""Package editable TrueType faces as EOT streams in an editable PowerPoint copy."""

import argparse
import io
import json
import re
import struct
from copy import copy
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from device_fonts import A, P, slot, weight
from font_metrics import resolve_font
from lxml import etree as ET
from office_output import serialize, write
from origin_package import R, relationships, xml

PRES = "ppt/presentation.xml"
RELS = "ppt/_rels/presentation.xml.rels"
CT = "[Content_Types].xml"
MIME = "application/x-fontdata"
ROLES = {
    "Regular": "regular",
    "Bold": "bold",
    "Italic": "italic",
    "Bold Italic": "boldItalic",
}


def editable(flags):
    return flags & 0x20E in (0, 8)


def eot(face, chars):
    from fontTools.ttLib import TTFont

    with TTFont(face.path, fontNumber=face.index, recalcTimestamp=False) as font:
        os2 = font["OS/2"]
        if not editable(os2.fsType) or "glyf" not in font or "fvar" in font:
            raise ValueError(
                f"{face.family} {face.style}: requires editable static TrueType"
            )
        missing = sorted(
            ord(c)
            for c in chars
            if not c.isspace() and not font.getBestCmap().get(ord(c))
        )
        if missing:
            raise ValueError(f"{face.family}: missing U+{missing[0]:04X}")
        names = [font["name"].getDebugName(i) for i in (1, 2, 5, 4)]
        if not all(names):
            raise ValueError("Incomplete font naming table")
        stream = io.BytesIO()
        font.save(stream)
        raw = stream.getvalue()
        panose = os2.compile(font)[32:42]
        ranges = [getattr(os2, "ulUnicodeRange" + str(i), 0) for i in range(1, 5)]
        ranges.extend(getattr(os2, "ulCodePageRange" + str(i), 0) for i in (1, 2))
    with TTFont(io.BytesIO(raw)) as saved:
        checksum = saved["head"].checkSumAdjustment
    head = bytearray(
        struct.pack(
            "<4I10sBBIHH7I16x",
            0,
            len(raw),
            0x20001,
            0,
            panose,
            1,
            os2.fsSelection & 1,
            os2.usWeightClass,
            os2.fsType,
            0x504C,
            *ranges,
            checksum,
        )
    )
    for name in names + [""]:
        encoded = name.encode("utf-16-le")
        head += struct.pack("<HH", 0, len(encoded)) + encoded
    struct.pack_into("<I", head, 0, len(head) + len(raw))
    return bytes(head) + raw


def needed(z):
    out = {}
    for name in z.namelist():
        if not re.fullmatch(r"ppt/slides/slide\d+\.xml", name):
            continue
        for run in xml(z, name).iter(A + "r"):
            pr = run.find(A + "rPr")
            if pr is None:
                continue
            for c in run.findtext(A + "t", ""):
                if c.isspace():
                    continue
                role = slot(c)
                tag = pr.find(A + ("latin" if role == "symbol" else role))
                if tag is None:
                    continue
                family = tag.get("typeface")
                if family and not family.startswith("+"):
                    out.setdefault((family, weight(pr)), set()).add(c)
    return out


def inspect(z):
    root = xml(z, PRES)
    links = relationships(z, PRES)
    result = {}
    for entry in root.iter(P + "embeddedFont"):
        name = entry.find(P + "font").get("typeface")
        for style, role in ROLES.items():
            node = entry.find(P + role)
            if node is None:
                continue
            path, kind = links[node.get(R + "id")]
            data = z.read(path)
            if (
                kind != "font"
                or len(data) < 80
                or struct.unpack_from("<I", data)[0] != len(data)
                or data[34:36] != b"LP"
            ):
                raise ValueError(f"Broken font record {path}")
            result[name, style] = path
    return result


def embed(source, target, extra=()):
    with ZipFile(source) as z:
        if any(n.startswith("_xmlsignatures/") for n in z.namelist()):
            raise ValueError("Signed source")
        root = xml(z, PRES)
        rels = xml(z, RELS)
        types = xml(z, CT)
        existing = inspect(z)
        wanted = needed(z)
        for name in extra:
            wanted.setdefault((name, "Regular"), set())
        if not wanted:
            raise ValueError("No explicit faces. Provide a family with --family.")
        listing = root.find(P + "embeddedFontLst")
        if listing is None:
            listing = ET.Element(P + "embeddedFontLst")
            after = {
                "custShowLst",
                "photoAlbum",
                "custDataLst",
                "kinsoku",
                "defaultTextStyle",
                "modifyVerifier",
                "extLst",
            }
            root.insert(
                next(
                    (i for i, n in enumerate(root) if ET.QName(n).localname in after),
                    len(root),
                ),
                listing,
            )
        root.set("embedTrueTypeFonts", "1")
        if not existing:
            root.set("saveSubsetFonts", "0")
        parts = {}
        serial = 0
        for (name, style), chars in sorted(wanted.items()):
            if (name, style) in existing:
                continue
            face = resolve_font(name, style=style)
            data = eot(face, chars)
            while True:
                serial += 1
                rid = f"rIdType{serial}"
                path = f"ppt/fonts/font{serial}.fntdata"
                if path not in z.namelist() and not any(
                    r.get("Id") == rid for r in rels
                ):
                    break
            parts[path] = data
            ET.SubElement(
                rels, rels[0].tag, Id=rid, Type=R[1:-1] + "/font", Target=path[4:]
            )
            ET.SubElement(
                types,
                "{" + ET.QName(types).namespace + "}Override",
                PartName="/" + path,
                ContentType=MIME,
            )
            entry = next(
                (n for n in listing if n.find(P + "font").get("typeface") == name), None
            )
            if entry is None:
                entry = ET.SubElement(listing, P + "embeddedFont")
                ET.SubElement(entry, P + "font", typeface=name)
            order = ["font", *ROLES.values()]
            role = ROLES[style]
            idx = next(
                (
                    i
                    for i, n in enumerate(entry)
                    if order.index(ET.QName(n).localname) > order.index(role)
                ),
                len(entry),
            )
            entry.insert(idx, ET.Element(P + role, {R + "id": rid}))
        parts.update(
            {PRES: serialize(root), RELS: serialize(rels), CT: serialize(types)}
        )
        buf = io.BytesIO()
        with ZipFile(buf, "w", ZIP_DEFLATED) as out:
            for info in z.infolist():
                n = info.filename
                out.writestr(copy(info), parts.pop(n) if n in parts else z.read(n))
            for n, b in parts.items():
                out.writestr(n, b)
        with ZipFile(buf) as check:
            embedded = inspect(check)
            if not wanted.keys() <= embedded.keys():
                raise ValueError("Font read-back failed")
            for n in z.namelist():
                if n.startswith(
                    ("ppt/embeddings/", "ppt/media/", "ppt/slides/")
                ) and z.read(n) != check.read(n):
                    raise ValueError("Unexpected slide change")
    write(buf.getvalue(), target, source=source)
    return [f"{n} {s}" for n, s in sorted(embedded)]


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("target", type=Path)
    cli.add_argument("--family", action="append", default=[])
    opts = cli.parse_args()
    print(json.dumps(embed(opts.source, opts.target, opts.family), ensure_ascii=False))
