# SPDX-License-Identifier: MIT
"""Set local document properties during serialization. Never resave slide content."""

import argparse
import getpass
import os
import re
from copy import copy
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


def properties(name, data, app, user):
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
    root = xml(data)
    dirty = False
    if note:
        for p in root.xpath("//*[local-name()='p' or local-name()='text']"):
            dirty |= clear_runs(p)
        return serialize(root) if dirty else data
    fields = {}
    if core:
        fields = {DC + "creator": user, CORE + "lastModifiedBy": user}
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
        if node.tag in fields:
            continue
        if node.text and notes(node.text) != node.text:
            node.text = notes(node.text)
            dirty = True
        if custom and VENDOR.search(node.get("name", "")):
            node.set("name", "Property" + node.get("pid", ""))
            dirty = True
    return serialize(root) if dirty else data


def metadata(z):
    names = set(z.namelist())
    if len(names) != len(z.namelist()):
        raise ValueError("Duplicate package entries")
    app = next((a for part, a in APPS.items() if part in names), None)
    if not app:
        return {}
    user = username()
    changes = {}
    for n in names:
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
            or ("/embeddings/" in n and n.lower().endswith((".xlsx", ".docx", ".pptx")))
        ):
            continue
        data = z.read(n)
        if "/embeddings/" in n:
            out = package(data)
        else:
            out = properties(n, data, app, user)
        if out != data:
            changes[n] = out
    # Support producers that omit core or extended properties.
    missing = {"docProps/core.xml", "docProps/app.xml"} - names
    if missing and {"_rels/.rels", "[Content_Types].xml"} <= names:
        rels = xml(z.read("_rels/.rels"))
        types = xml(z.read("[Content_Types].xml"))
        for n in sorted(missing):
            core = n.endswith("core.xml")
            root = ET.Element(CORE + "coreProperties" if core else EXT + "Properties")
            changes[n] = properties(n, serialize(root), app, user)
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
    if changes and any(n.lower().startswith("_xmlsignatures/") for n in names):
        raise ValueError("Signed document requires an unsigned working copy")
    return changes


def package(data):
    with ZipFile(BytesIO(data)) as z:
        changes = metadata(z)
        if not changes:
            return data
        buffer = BytesIO()
        with ZipFile(buffer, "w") as out:
            out.comment = z.comment
            for info in z.infolist():
                name = info.filename
                out.writestr(
                    copy(info), changes.pop(name) if name in changes else z.read(info)
                )
            for name, value in changes.items():
                out.writestr(name, value)
        return buffer.getvalue()


def write(data, target, overwrite=False):
    target = Path(target)
    data = package(data)
    with ZipFile(BytesIO(data)) as result:
        if metadata(result):
            raise ValueError("Office output property verification failed")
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


def save(document, target, overwrite=False):
    user = username()
    if hasattr(document, "core_properties"):
        document.core_properties.author = user
        document.core_properties.last_modified_by = user
    elif hasattr(document, "properties"):
        document.properties.creator = user
        document.properties.lastModifiedBy = user
    stream = BytesIO()
    document.save(stream)
    write(stream.getvalue(), target, overwrite)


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
    write(args.source.read_bytes(), args.output)
