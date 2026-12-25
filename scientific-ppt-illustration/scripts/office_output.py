# SPDX-License-Identifier: MIT
"""Preserve original authorship on revision. Set local properties for new work."""

import argparse
import getpass
import os
import re
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile

from lxml import etree as ET

APPS = {
    "ppt/presentation.xml": "PowerPoint",
    "word/document.xml": "Word",
    "xl/workbook.xml": "Excel",
}
CORE = "{http://schemas.openxmlformats.org/package/2006/metadata/core-properties}"
DC = "{http://purl.org/dc/elements/1.1/}"
EXT = "{http://schemas.openxmlformats.org/officeDocument/2006/extended-properties}"
DML = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
DEFAULTS = {
    "theme": "Office Theme",
    "clrScheme": "Office",
    "fontScheme": "Office",
    "fmtScheme": "Office",
}
VENDOR = re.compile(
    r"(?i)(?:chat\s*gpt|openai|walnut\s*exporter|(?:^|\W)(?:codex|gpt(?:[- ]?\d\w*)?)(?:\W|$))"
)


def username():
    """Explicit byline for publishable copies, never a replacement for an original author."""
    label = os.environ.get("SPI_AUTHOR", "").strip()
    if label:
        if len(label) > 128 or any(ord(c) < 32 for c in label):
            raise ValueError("SPI_AUTHOR must be a single short byline")
        return label
    if os.name == "nt":
        import ctypes

        buf = ctypes.create_unicode_buffer(257)
        size = ctypes.c_uint(len(buf))
        if ctypes.windll.advapi32.GetUserNameW(buf, ctypes.byref(size)):
            return buf.value
    return getpass.getuser()


def xml(data):
    return ET.fromstring(data, ET.XMLParser(resolve_entities=False, no_network=True))


def serialize(root):
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True, standalone=True)


AUTONOTE = re.compile(
    r"(?i)^\s*(?:(?:this\s+)?(?:file|presentation|document|workbook|slide|chart|figure)?\s*"
    r"(?:was\s+)?(?:auto(?:matically)?[- ]?)?(?:created|generated|produced|written|exported|made)"
    r"\s+(?:by|with|using|via|from)\s+(?:the\s+)?(?:python(?:[- ](?:pptx|docx|script))?|openpyxl|xlsxwriter|pypdf|chatgpt|openai|walnut exporter)"
    r"|(?:python(?:[- ](?:pptx|docx|script))?|openpyxl|xlsxwriter)[ -](?:generated|created|exported)"
    r"|(?:本(?:文件|文档|演示文稿|幻灯片|图表|图))?\s*(?:由|使用|通过)?\s*(?:python(?:[- ](?:pptx|docx))?|openpyxl|chatgpt)\s*(?:脚本)?\s*(?:自动)?(?:生成|创建|制作|导出))"
    r"(?:\s+(?:library|file|presentation|document|workbook|v?\d[\w.-]*))?[\s。.!！;；]*$"
)


def boilerplate(value):
    return bool(AUTONOTE.fullmatch(value) or VENDOR.fullmatch(value.strip()))


def notes(value):
    return "\n".join(s for s in value.split("\n") if not boilerplate(s))


def clear_runs(paragraph):
    # A single credit can span several rich-text runs. Keep user runs and styling.
    chunks = [[]]
    for node in paragraph.iter():
        if not isinstance(node.tag, str):
            continue
        local = ET.QName(node).localname
        if local in ("br", "cr"):
            chunks.append([])
        if local == "t" or (node is paragraph and local == "text" and node.text):
            chunks[-1].append(node)
    changed = False
    for spans in chunks:
        value = "".join(span.text or "" for span in spans)
        if not value or notes(value) == value:
            continue
        keep = []
        for line in value.splitlines(keepends=True):
            keep.extend([not boilerplate(line)] * len(line))
        offset = 0
        for span in spans:
            content = span.text or ""
            span.text = "".join(c for j, c in enumerate(content, offset) if keep[j])
            offset += len(content)
        changed = True
    return changed


CREATOR = DC + "creator"
CREATED = "{http://purl.org/dc/terms/}created"
EDITOR = CORE + "lastModifiedBy"


def core_properties(z):
    if "docProps/core.xml" not in z.namelist():
        return ET.Element(CORE + "coreProperties")
    return xml(z.read("docProps/core.xml"))


def attachment(name):
    return "/embeddings/" in name and name.lower().endswith((".xlsx", ".docx", ".pptx"))


def source_properties(path):
    """Keep each attachment's own history, keyed by its package path."""
    with ZipFile(path) as z:
        children = {
            n: source_properties(BytesIO(z.read(n)))
            for n in z.namelist()
            if attachment(n)
        }
        return core_properties(z), children


def preserve_origin(root, source, *, embedded=False):
    """A native Save As or library round trip may already have changed these fields."""
    changed = False
    for tag in (CREATOR, CREATED, EDITOR) if embedded else (CREATOR, CREATED):
        old, current = source.findall(tag), root.findall(tag)
        if [(n.text, n.attrib) for n in old] == [(n.text, n.attrib) for n in current]:
            continue
        for n in current:
            root.remove(n)
        for n in old:
            root.append(deepcopy(n))
        changed = True
    return changed


def properties(name, data, app, user, *, new=False, original=None, edited=True):
    core = name == "docProps/core.xml"
    ext = name == "docProps/app.xml"
    theme = "/theme/" in name and name.endswith(".xml")
    custom = name == "docProps/custom.xml"
    note = name.endswith(".xml") and (
        name.startswith(
            ("ppt/notesSlides/", "ppt/comments/", "word/comments", "xl/comments")
        )
        or "/comments/" in name
    )
    if not (core or ext or theme or custom or note):
        return data
    if not edited and core and original is not None:
        root = xml(data)
        return (
            serialize(root) if preserve_origin(root, original, embedded=True) else data
        )
    if not edited and (core or note):
        return data
    root = xml(data)
    dirty = False
    if note:
        for p in root.xpath("//*[local-name()='p' or local-name()='text']"):
            dirty |= clear_runs(p)
        return serialize(root) if dirty else data
    fields = {}
    if core:
        if original is not None:
            dirty |= preserve_origin(root, original)
        fields[EDITOR] = user
        if new:
            fields[CREATOR] = user
    elif ext:
        fields = {EXT + "Application": "Microsoft Office " + app}
    for tag, value in fields.items():
        nodes = root.findall(tag)
        if not nodes:
            nodes = [ET.SubElement(root, tag)]
        for node in nodes:
            if node.text != value:
                node.text = value
                dirty = True
    for node in root.iter():
        if not isinstance(node.tag, str):
            continue
        if theme:
            for tag, default in DEFAULTS.items():
                if node.tag == DML + tag and (
                    not node.get("name") or VENDOR.search(node.get("name"))
                ):
                    node.set("name", default)
                    dirty = True
            continue
        if node.tag in fields or node.tag in (CREATOR, CREATED, EDITOR):
            continue
        if node.text and notes(node.text) != node.text:
            node.text = notes(node.text)
            dirty = True
        if custom and VENDOR.search(node.get("name", "")):
            node.set("name", "Property" + node.get("pid", ""))
            dirty = True
    return serialize(root) if dirty else data


def metadata(z, *, new=False, original=None, edited=True, preserved_workbooks=()):
    names = set(z.namelist())
    # Unmodified chart workbooks copied from selected native panels must
    # retain their original bytes (including workbook provenance). This
    # scoped option cannot exclude any top-level Office properties or OLE.
    if any(n not in names or not re.fullmatch(r'ppt/embeddings/figure-data[1-9][0-9]*\.xlsx',n) for n in preserved_workbooks):
        raise ValueError('Only imported native panel workbook parts can be preserved')
    if len(names) != len(z.namelist()):
        raise ValueError("Duplicate package entries")
    app = next((a for part, a in APPS.items() if part in names), None)
    if not app:
        return {}
    user = username()
    origin, children = original if original is not None else (None, {})
    changes = {}
    for n in names:
        if n in preserved_workbooks:continue
        if not (
            n.startswith(
                (
                    "docProps/",
                    "ppt/notesSlides/",
                    "ppt/comments/",
                    "word/comments",
                    "xl/comments",
                )
            )
            or "/theme/" in n
            or "/comments/" in n
            or attachment(n)
        ):
            continue
        data = z.read(n)
        if "/embeddings/" in n:
            out = package(data, original=children.get(n), edited=False)
        else:
            out = properties(
                n, data, app, user, new=new, original=origin, edited=edited
            )
        if out != data:
            changes[n] = out
    # Support producers that omit core or extended properties.
    missing = {"docProps/core.xml", "docProps/app.xml"} - names
    if not edited and origin is None:
        missing.discard("docProps/core.xml")
    if missing and {"_rels/.rels", "[Content_Types].xml"} <= names:
        rels = xml(z.read("_rels/.rels"))
        types = xml(z.read("[Content_Types].xml"))
        for n in sorted(missing):
            core = n.endswith("core.xml")
            root = ET.Element(CORE + "coreProperties" if core else EXT + "Properties")
            changes[n] = properties(
                n, serialize(root), app, user, new=new, original=origin, edited=edited
            )
            rel = "http://schemas.openxmlformats.org/" + (
                "package/2006/relationships/metadata/core-properties"
                if core
                else "officeDocument/2006/relationships/extended-properties"
            )
            ct = "application/vnd.openxmlformats-" + (
                "package.core-properties+xml"
                if core
                else "officedocument.extended-properties+xml"
            )
            if not any(r.get("Type") == rel for r in rels):
                i = 1
                while any(r.get("Id") == f"rId{i}" for r in rels):
                    i += 1
                ET.SubElement(
                    rels,
                    "{" + ET.QName(rels).namespace + "}Relationship",
                    Id=f"rId{i}",
                    Type=rel,
                    Target=n,
                )
            if not any(x.get("PartName") == "/" + n for x in types):
                ET.SubElement(
                    types,
                    "{" + ET.QName(types).namespace + "}Override",
                    PartName="/" + n,
                    ContentType=ct,
                )
        changes["_rels/.rels"] = serialize(rels)
        changes["[Content_Types].xml"] = serialize(types)
    if (
        origin is not None
        and "docProps/core.xml" in missing
        and "docProps/core.xml" not in changes
        and preserve_origin(core_properties(z), origin, embedded=not edited)
    ):
        raise ValueError("Cannot restore missing original author or creation date")
    if changes and any(n.lower().startswith("_xmlsignatures/") for n in names):
        raise ValueError("Signed document requires an unsigned working copy")
    return changes


def package(data, *, new=False, original=None, edited=True, preserved_workbooks=()):
    if new and original is not None:
        raise ValueError("Choose new document or revision")
    with ZipFile(BytesIO(data)) as z:
        changes = metadata(z, new=new, original=original, edited=edited, preserved_workbooks=preserved_workbooks)
        if not changes:
            return data
        from office_zip import rewrite

        buffer = BytesIO()
        rewrite(z, buffer, changes)
        return buffer.getvalue()


def write(data, target, overwrite=False, *, new=False, source=None, edited=True, preserved_workbooks=()):
    target = Path(target)
    if (
        edited
        and source is None
        and overwrite
        and target.is_file()
        and target.stat().st_size
    ):
        source = target
    original = source_properties(source) if edited and source is not None else None
    data = (
        data if not edited else package(data, new=new, original=original, edited=edited, preserved_workbooks=preserved_workbooks)
    )
    with ZipFile(BytesIO(data)) as result:
        if edited and metadata(result, new=new, original=original, preserved_workbooks=preserved_workbooks):
            raise ValueError("Office output property verification failed")
        if original is not None and preserve_origin(
            core_properties(result), original[0]
        ):
            raise ValueError("Original author or creation date changed")
    if not overwrite:
        with target.open("xb") as stream:
            stream.write(data)
        return
    with NamedTemporaryFile(dir=target.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(data)
            stream.close()
            tmp.replace(target)
        finally:
            stream.close()
            tmp.unlink(missing_ok=True)


def save(document, target, overwrite=False, *, source=None, new=None, preserved_workbooks=()):
    """Use source for a reserialized revision, particularly when a library drops fields."""
    if new is None:
        # Never infer a new document from a name alone.
        props = getattr(document, "core_properties", None)
        if props is not None:
            factory = (props.author, props.last_modified_by, props.comments) in {
                ("", "Steve Canny", "generated using python-pptx"),
                ("python-docx", "", "generated by python-docx"),
            }
        else:
            props = getattr(document, "properties", None)
            factory = (
                getattr(props, "creator", None) == "openpyxl"
                and not props.lastModifiedBy
            )
        new = (
            source is None
            and factory
            and not (
                overwrite and Path(target).is_file() and Path(target).stat().st_size
            )
        )
    stream = BytesIO()
    document.save(stream)
    write(stream.getvalue(), target, overwrite, new=new, source=source, preserved_workbooks=preserved_workbooks)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if (
        args.source.suffix.lower() not in {".pptx", ".docx", ".xlsx"}
        or args.source.suffix.lower() != args.output.suffix.lower()
    ):
        parser.error("Use matching Office document extensions")
    write(args.source.read_bytes(), args.output, source=args.source)
