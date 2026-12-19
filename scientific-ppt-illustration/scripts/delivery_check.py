# SPDX-License-Identifier: MIT
"""Check publication deliverables and preserve scientific content and native bindings."""

import argparse
import json
import re
import struct
from pathlib import Path
from zipfile import ZipFile

from lxml import etree as ET
from office_output import VENDOR, boilerplate, metadata, username
from origin_package import digest

SIGNATURE = re.compile(
    r"(?i)\b(?:python(?:-pptx|-docx)?|openpyxl|pypdf|xlsxwriter|matplotlib)\b"
)
DC = "{http://purl.org/dc/elements/1.1/}"


def generated_png(path):
    """Set properties on a new PNG without recompressing pixels or losing its DPI."""
    import zlib
    from tempfile import TemporaryDirectory

    buf = path.read_bytes()
    if not buf.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Invalid PNG")
    from PIL import Image

    with Image.open(path) as source:
        owners = [source.info.get("Author"), source.getexif().get(315)]
        if any(str(name or "").strip() for name in owners):
            return
    offset = 8
    data = bytearray(buf[:offset])
    while offset < len(buf):
        size, tag = struct.unpack_from(">I4s", buf, offset)
        end = offset + size + 12
        if end > len(buf):
            raise ValueError("Invalid PNG chunk")
        payload = buf[offset + 8 : end - 4]
        key = payload.partition(b"\0")[0].lower()
        if tag == b"IHDR":
            data.extend(buf[offset:end])
            value = b"Author\0\0\0\0\0" + username().encode("utf8")
            data.extend(
                struct.pack(">I", len(value))
                + b"iTXt"
                + value
                + struct.pack(">I", zlib.crc32(b"iTXt" + value))
            )
        elif tag not in (b"tEXt", b"iTXt", b"zTXt") or key not in (
            b"author",
            b"software",
            b"generator",
        ):
            data.extend(buf[offset:end])
        offset = end
    with TemporaryDirectory(dir=path.parent) as tmp:
        candidate = Path(tmp) / "page.png"
        candidate.write_bytes(data)
        require(candidate, publication=True)
        candidate.replace(path)


def new_cdx(data):
    """Set creator and editor on a fresh, untagged CDX document only."""
    from chemdraw_measure import records

    def authors(buf):
        return [
            (tag, value)
            for stack, tag, value in records(buf)
            if len(stack) == 1 and tag in (1, 4)
        ]

    if authors(data):
        raise ValueError("Use a fresh CDX document")
    name = b"\0\0" + username().encode("utf8")
    if len(name) > 65534:
        raise ValueError("CDX author length")
    props = b"".join(struct.pack("<HH", tag, len(name)) + name for tag in (1, 4))
    tagged = data[:28] + props + data[28:]
    if authors(tagged) != [(1, name), (4, name)]:
        raise ValueError("Invalid CDX author fields")
    return tagged


def flagged(text):
    return bool(VENDOR.search(text) or SIGNATURE.search(text))


def author_svg(root, *, new=False):
    retained = False
    for child in list(root.iter()):
        if isinstance(child, ET._Comment):
            if flagged(child.text or ""):
                child.getparent().remove(child)
            continue
        if not isinstance(child.tag, str):
            continue
        if ET.QName(child).localname == "metadata":
            for node in list(child.iterdescendants()):
                if isinstance(node.tag, str) and ET.QName(node).localname.lower() in {
                    "creator",
                    "producer",
                    "creatortool",
                    "author",
                    "generator",
                }:
                    if ET.QName(node).localname.lower() in {"author", "creator"}:
                        value = "".join(node.itertext()).strip()
                        if len(node) or (value and (not new or not boilerplate(value))):
                            retained = True
                            continue
                    node.getparent().remove(node)
    if retained:
        return
    node = ET.SubElement(root, "{http://www.w3.org/2000/svg}metadata")
    ET.SubElement(node, DC + "creator").text = username()


def description(data):
    if (
        len(data) < 88
        or data[40:44] != b" EMF"
        or struct.unpack_from("<I", data, 48)[0] != len(data)
    ):
        raise ValueError("Invalid EMF")
    size = struct.unpack_from("<I", data, 4)[0]
    count, start = struct.unpack_from("<II", data, 60)
    if (
        size > len(data)
        or size % 4
        or size < 88
        or (count and (start < 88 or start + count * 2 > size))
    ):
        raise ValueError("Invalid EMF header")
    return data[start : start + 2 * count].decode("utf-16-le")


def author_emf(data):
    description(data)
    old = struct.unpack_from("<I", data, 4)[0]
    count, pos = struct.unpack_from("<II", data, 60)
    text = ("Origin\0" + username() + "\0\0").encode("utf-16-le")
    header = bytearray(data[:old])
    if count:
        header[pos : pos + 2 * count] = bytes(2 * count)
    # Keep extension fields and any pixel format block at their original offsets.
    if len(header) < 108:
        header.extend(bytes(108 - len(header)))
    start = len(header)
    header.extend(text)
    header.extend(bytes(-len(header) % 4))
    struct.pack_into("<I", header, 4, len(header))
    struct.pack_into("<I", header, 48, len(data) + len(header) - old)
    struct.pack_into("<II", header, 60, len(text) // 2, start)
    result = bytes(header) + data[old:]
    if description(result) != "Origin\0" + username() + "\0\0":
        raise ValueError("EMF metadata mismatch")
    return result


def audit(path, *, publication=False):
    suffix = path.suffix.lower()
    data = path.read_bytes()
    if not data:
        raise ValueError(f"Empty file: {path.name}")
    issues = []
    fields = []
    owners = []
    scope = "properties"
    if suffix in {".pptx", ".docx", ".xlsx"}:
        with ZipFile(path) as z:
            if z.testzip():
                raise ValueError("Corrupt Office part")
            issues.extend(metadata(z, edited=False))
            for n in z.namelist():
                if (n.startswith("docProps/") or "/theme/" in n) and n.endswith(".xml"):
                    root = ET.fromstring(
                        z.read(n), ET.XMLParser(no_network=True, resolve_entities=False)
                    )
                    for el in root.iter():
                        if not isinstance(el.tag, str):
                            continue
                        if (
                            n == "docProps/core.xml"
                            and ET.QName(el).localname == "creator"
                        ):
                            owners.append(el.text)
                        if ET.QName(el).localname in (
                            "creator",
                            "lastModifiedBy",
                            "Application",
                            "Company",
                            "Manager",
                        ):
                            fields.append(el.text or "")
                        fields.extend(v for k, v in el.attrib.items() if k == "name")
                if "/embeddings/" in n and n.endswith(".bin"):
                    body = z.read(n).replace(b"\0", b"").lower()
                    if any(
                        x in body
                        for x in (
                            b"chatgpt",
                            b"openai",
                            b"walnut exporter",
                            b"python-pptx",
                            b"python-docx",
                        )
                    ):
                        issues.append("review native payload " + n)
            if suffix == ".pptx" and any(
                n.startswith("ppt/fonts/") for n in z.namelist()
            ):
                from font_pack import inspect

                inspect(z)
    elif suffix in {".png", ".tif", ".tiff", ".jpg", ".jpeg"}:
        from PIL import Image

        with Image.open(path) as im:
            im.load()
            info = im.getexif()
            fields.extend(str(info.get(i, "")) for i in (270, 305, 315, 700))
            fields.extend(
                str(v)
                for k, v in im.info.items()
                if k.lower()
                in ("author", "software", "comment", "generator", "xml:com.adobe.xmp")
            )
            owners = [im.info.get("Author"), info.get(315)]
    elif suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(path)
        if reader.is_encrypted:
            raise ValueError("Encrypted PDF")
        if not reader.pages:
            raise ValueError("Missing PDF pages")
        info = reader.metadata or {}
        fields.extend(
            str(info.get(k, "")) for k in ("/Creator", "/Producer", "/Author")
        )
        owners = [info.get("/Author")]
        for item in [reader.root_object, *reader.pages]:
            if "/Metadata" in item:
                fields.append(item["/Metadata"].get_data().decode("utf8", "ignore"))
    elif suffix == ".svg":
        root = ET.fromstring(
            data, ET.XMLParser(resolve_entities=False, no_network=True)
        )
        fields.extend(
            " ".join(x.itertext()) for x in root.xpath("//*[local-name()='metadata']")
        )
        fields.extend(c.text or "" for c in root.xpath("//comment()"))
        owners = [
            "".join(x.itertext())
            for x in root.xpath(
                "//*[local-name()='metadata']//*[local-name()='creator' or local-name()='author']"
            )
        ]
    elif suffix == ".emf":
        text = description(data)
        fields.append(text)
        owners = text.split("\0")
    elif suffix in (".opju", ".opj", ".cdx"):
        scope = "native header and exposed strings only"
        if suffix == ".cdx" and not data.startswith(b"VjCD0100"):
            raise ValueError("Invalid CDX")
        if suffix in (".opju", ".opj") and not data.startswith(b"CPY"):
            raise ValueError("Invalid Origin project")
        raw = data.replace(b"\0", b"").lower()
        if any(
            k in raw
            for k in (
                b"chatgpt",
                b"openai",
                b"walnut exporter",
                b"python-pptx",
                b"python-docx",
                b"generated by python",
            )
        ):
            issues.append("review native strings")
    elif suffix in {".csv", ".tsv", ".txt", ".json"}:
        scope = "text header"
        text = data.decode("utf-8-sig")
        if suffix == ".json":
            obj = json.loads(text)
            if isinstance(obj, dict):
                fields.extend(
                    str(v)
                    for k, v in obj.items()
                    if k.casefold()
                    in ("generator", "application", "author", "creator", "producer")
                )
        fields.extend(
            re.findall(
                r"(?im)^\s*#\s*(?:generator|created by|author)\s*[:=]?\s*(.*)$", text
            )
        )
    else:
        raise ValueError("Unsupported delivery type: " + suffix)
    if any(flagged(v) for v in fields):
        issues.append("review generator fields")
    if (
        publication
        and (owners or suffix in {".svg", ".emf"})
        and not any(str(owner or "").strip() for owner in owners)
    ):
        issues.append("missing creator")
    return {"name": path.name, "sha256": digest(data), "scope": scope, "review": issues}


def require(path, *, publication=False):
    report = audit(path, publication=publication)
    if report["review"]:
        raise ValueError(f"{path.name}: {report['review']}")
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("files", nargs="+", type=Path)
    cli.add_argument("--publication", action="store_true")
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    reports = [audit(p, publication=args.publication) for p in args.files]
    if args.out:
        with args.out.open("x", encoding="utf8") as stream:
            json.dump(reports, stream, ensure_ascii=False, indent=2)
    print(
        len(reports), "files", sum(bool(row["review"]) for row in reports), "for review"
    )
    if any(row["review"] for row in reports):
        raise SystemExit(1)
