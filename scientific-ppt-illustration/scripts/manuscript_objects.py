# SPDX-License-Identifier: MIT
"""Inventory and author numbered scientific objects in a DOCX main story."""

import argparse
from collections import Counter, defaultdict
from copy import copy
from dataclasses import dataclass
from difflib import SequenceMatcher
from hashlib import sha256
from io import BytesIO
from itertools import groupby
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree

from native_scripts import M, W, scientific_segments
from office_output import EDITOR, core_properties, serialize, username, write, xml
from office_text import (
    WORD_PROTECTED,
    _editable,
    _field_runs,
    _fragment,
    replace_run_ranges,
)
from origin_package import R, relationships
from word_math import equation


MAIN = "word/document.xml"
KINDS = ("Figure", "Table", "Equation", "Scheme")
BOOKMARK = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,39}")
INSTRUCTION = re.compile(
    r'^\s*(SEQ|REF|PAGEREF)\s+(?:"([^"]+)"|([^\s\\]+))(.*)$', re.I | re.S
)
PICTURE = "{http://schemas.openxmlformats.org/drawingml/2006/main}blip"
IGNORED = {W + name for name in ("del", "moveFrom", "txbxContent")}
KINDS_BY_KEY = {kind.casefold(): kind for kind in KINDS}


@dataclass
class Field:
    node: object
    code: str
    value: str
    separator: object = None
    end: object = None

    def parsed(self):
        return _instruction(self.code)


def _instruction(code):
    match = INSTRUCTION.fullmatch(code)
    if match:
        return match[1].upper(), match[2] or match[3], match[4].strip()
    return None


def _visible(node):
    yield node
    for child in node:
        if child.tag not in IGNORED:
            yield from _visible(child)


def _text(node):
    return "".join(
        item.text or "" for item in _visible(node) if item.tag in {W + "t", M + "t"}
    )


def _structure(root, *, unfinished=None):
    # A complex field can span paragraphs and contain other fields. Collect
    # instruction and cached text by depth, keeping begin-element order.
    body = root.find(W + "body")
    if body is None:
        raise ValueError("Missing DOCX body")
    nodes = list(_visible(body))
    order = {node: i for i, node in enumerate(nodes)}
    fields, stack, starts, ends = [], [], [], {}
    for node in nodes:
        tag = node.tag
        if tag == W + "bookmarkStart":
            starts.append(node)
        elif tag == W + "bookmarkEnd":
            ends.setdefault(node.get(W + "id"), []).append(node)
        elif tag == W + "fldSimple":
            fields.append(Field(node, node.get(W + "instr", ""), _text(node)))
        elif tag == W + "fldChar":
            action = node.get(W + "fldCharType")
            if action == "begin":
                stack.append([node, [], [], None])
            elif stack and action == "separate":
                stack[-1][3] = node
            elif stack and action == "end":
                start, code, value, separator = stack.pop()
                fields.append(Field(start, "".join(code), "".join(value), separator, node))
                if stack and stack[-1][3] is not None:
                    stack[-1][2].extend(value)
        elif stack and tag == W + "instrText" and stack[-1][3] is None:
            stack[-1][1].append(node.text or "")
        elif stack and tag == W + "t" and stack[-1][3] is not None:
            stack[-1][2].append(node.text or "")
    if unfinished is not None:
        unfinished.extend(Field(start, "".join(code), "".join(value), separator)
                          for start,code,value,separator in stack)
    names = Counter((node.get(W + "name") or "").casefold() for node in starts)
    ids = Counter(node.get(W + "id") for node in starts)
    bookmarks = {}
    for node in starts:
        name, identity = node.get(W + "name"), node.get(W + "id")
        last = ends.get(identity, [])
        if (
            name
            and names[name.casefold()] == ids[identity] == len(last) == 1
            and order[node] < order[last[0]]
        ):
            bookmarks[name.casefold()] = (name, order[node], order[last[0]])
    fields.sort(key=lambda field: order[field.node])
    return nodes, order, fields, bookmarks


def _math_structure(node):
    """Qualified element names omit inherited namespace declarations and prefixes."""
    return [
        node.tag,
        sorted((key,value) for key,value in node.attrib.items()
               if not key.startswith(W+"rsid")),
        node.text if node.tag in {W+"t", M+"t"} else None,
        [_math_structure(child) for child in node if isinstance(child.tag,str)],
    ]


def _objects(root):
    nodes, order, fields, bookmarks = _structure(root)
    titles, refs, math = [], [], []
    paragraphs = {}
    for number, node in enumerate((node for node in nodes if node.tag == W + "p"), 1):
        paragraphs[node] = number

    def paragraph(node):
        parent = next(node.iterancestors(W + "p"), None)
        return paragraphs.get(parent)

    for field in fields:
        parsed = field.parsed()
        if not parsed:
            continue
        code, key, switches = parsed
        if code == "SEQ" and key.casefold() in KINDS_BY_KEY:
            position = order[field.node]
            aliases = [
                name
                for name, start, end in bookmarks.values()
                if start < position < end
            ]
            parent = next(field.node.iterancestors(W + "p"), None)
            titles.append(
                {
                    "kind": KINDS_BY_KEY[key.casefold()],
                    "bookmarks": aliases,
                    "paragraph": paragraph(field.node),
                    "number": field.value,
                    "caption": _text(parent) if parent is not None else "",
                    "switches": switches,
                }
            )
        elif code in {"REF", "PAGEREF"}:
            target = bookmarks.get(key.casefold())
            row = {
                "field": code,
                "target": key,
                "paragraph": paragraph(field.node),
                "value": field.value,
            }
            row["status"] = "found" if target else "missing_bookmark"
            # An ordinary REF returns bookmark text. Other switches can request
            # relative position, section context, or paragraph numbering.
            if target and code == "REF" and switches.lower() in {"", r"\h"}:
                expected = "".join(
                    n.text or ""
                    for n in nodes[target[1] + 1 : target[2]]
                    if n.tag == W + "t"
                )
                if field.value != expected:
                    row.update(status="stale_cache", bookmark_text=expected)
            refs.append(row)
    equation_index = defaultdict(int)
    for node in nodes:
        if node.tag == M + "oMath":
            position = order[node]
            parent_number = paragraph(node)
            equation_index[parent_number] += 1
            math.append(
                {
                    "paragraph": parent_number,
                    "ordinal": equation_index[parent_number],
                    "bookmarks": [
                        name
                        for name, start, end in bookmarks.values()
                        if start < position < end
                    ],
                    "text": _text(node),
                    "structure_sha256": sha256(json.dumps(
                        _math_structure(node), ensure_ascii=False, separators=(",", ":")
                    ).encode("utf-8")).hexdigest(),
                    "operators": [part.tag.removeprefix(M) for part in node.iter()
                                  if isinstance(part.tag, str) and part.tag.startswith(M)
                                  and part.tag.removeprefix(M) in
                                  {"f","sSub","sSup","sSubSup","sPre","m","eqArr","nary","rad","d"}],
                }
            )
    return {
        "objects": titles,
        "references": refs,
        "equations": math,
        "tables": [
            {"index": i, "headers": _headers(table)}
            for i, table in enumerate(root.find(W + "body").findall(W + "tbl"), 1)
        ],
    }


def _archive(source):
    source = Path(source).resolve(strict=True)
    if source.suffix.lower() != ".docx":
        raise ValueError("Supply a DOCX file")
    data = source.read_bytes()
    return source, data, ZipFile(BytesIO(data))


def _markup(root, archive):
    paragraph_numbers = {
        p: i for i, p in enumerate(root.find(W + "body").iter(W + "p"), 1)
    }

    def paragraph(node):
        return paragraph_numbers.get(next(node.iterancestors(W + "p"), None))

    revisions = [
        {
            "id": node.get(W + "id"),
            "kind": node.tag.removeprefix(W),
            "author": node.get(W + "author"),
            "paragraph": paragraph(node),
            "text": "".join(n.text or "" for n in node.iter(W + "t", W + "delText")),
        }
        for node in root.iter(W + "ins", W + "del", W + "moveFrom", W + "moveTo")
    ]
    anchors = defaultdict(list)
    for node in root.iter(W + "commentRangeStart", W + "commentReference"):
        i = paragraph(node)
        if i not in anchors[node.get(W + "id")]:
            anchors[node.get(W + "id")].append(i)
    comments = []
    if "word/comments.xml" in archive.namelist():
        selected = defaultdict(list)
        active = set()
        for item in _visible(root.find(W + "body")):
            if item.tag == W + "commentRangeStart":
                active.add(item.get(W + "id"))
            elif item.tag == W + "commentRangeEnd":
                active.discard(item.get(W + "id"))
            elif item.tag in (M + "t", W + "t", W + "p"):
                for key in active:
                    selected[key].append(
                        "\n" if item.tag == W + "p" else item.text or ""
                    )
        part = xml(archive.read("word/comments.xml"))
        comments = [
            {
                "id": node.get(W + "id"),
                "author": node.get(W + "author"),
                "text": _text(node),
                "paragraphs": anchors[node.get(W + "id")],
                "selection": "".join(selected[node.get(W + "id")]),
            }
            for node in part.findall(W + "comment")
        ]
    return {"tracked_revisions": revisions, "comments": comments}


def _notes(archive):
    notes = {}
    for kind, tag in (("footnotes", "footnote"), ("endnotes", "endnote")):
        part = f"word/{kind}.xml"
        if part not in archive.namelist():
            continue
        notes[kind] = [
            {"id": node.get(W + "id"), "text": _text(node)}
            for node in xml(archive.read(part)).findall(W + tag)
            if node.get(W + "type") in {None, "normal"}
        ]
    return notes


def inspect(source, *, origin_bookmarks=()):
    from manuscript_semantics import (
        _document_relationships,
        _fields_report,
        _hyperlinks,
        _ole_report,
        _text_boxes_report,
    )

    _, data, archive = _archive(source)
    with archive:
        root = xml(archive.read(MAIN))
        origin = {}
        if origin_bookmarks:
            from word_origin_copy import bookmarked
            origin["origin_bookmarks"] = bookmarked(archive, root, origin_bookmarks)
        return {
            "source_sha256": sha256(data).hexdigest(),
            **origin,
            **_objects(root),
            **_markup(root, archive),
            "fields": _fields_report(root),
            "embedded_objects": _ole_report(root),
            "hyperlinks": _hyperlinks(root, _document_relationships(archive)),
            "text_boxes": _text_boxes_report(root),
            "notes": _notes(archive),
        }


def paragraph_styles(source):
    """Report declared paragraph styles and their direct use in the main story."""
    _, data, archive = _archive(source)
    with archive:
        root = xml(archive.read(MAIN))
        definitions = _paragraph_styles(archive)
    counts = Counter(
        p.find(W + "pPr/" + W + "pStyle").get(W + "val")
        for p in _visible(root.find(W + "body"))
        if p.tag == W + "p" and p.find(W + "pPr/" + W + "pStyle") is not None
    )
    result = []
    for key, style in definitions.items():

        def attr(path, name="val"):
            node = style.find("/".join(W + k for k in path.split("/")))
            return node.get(W + name) if node is not None else None

        size = attr("rPr/sz")
        result.append(
            {
                "id": key,
                "name": attr("name"),
                "based_on": attr("basedOn"),
                "explicit_paragraph_count": counts[key],
                "font": attr("rPr/rFonts", "ascii"),
                "east_asia": attr("rPr/rFonts", "eastAsia"),
                "size_pt": int(size) / 2 if size and size.isdecimal() else None,
                "alignment": attr("pPr/jc"),
            }
        )
    return {"source_sha256": sha256(data).hexdigest(), "styles": result}


def _paragraph_styles(archive):
    if "word/styles.xml" not in archive.namelist():
        return {}
    styles = xml(archive.read("word/styles.xml")).findall(W + "style")
    ids = Counter(style.get(W + "styleId") for style in styles)
    return {
        style.get(W + "styleId"): style
        for style in styles
        if style.get(W + "type") == "paragraph"
        and style.get(W + "styleId")
        and ids[style.get(W + "styleId")] == 1
    }


def compare(source, revised):
    """Compare text, figures, tables, equations and review markup across Word versions."""

    from word_origin_copy import version_changes, version_snapshot
    import word_picture_version

    def snapshot(path):
        _, data, archive = _archive(path)
        with archive:
            root = xml(archive.read(MAIN))
            nodes, _, _, bookmarks = _structure(root)
            objects_report = _objects(root)
            text = [_text(p) for p in nodes if p.tag == W + "p"]
            objects = {
                name: {k: v for k, v in row.items() if k != "paragraph"}
                for row in objects_report["objects"]
                for name in row["bookmarks"]
            }
            media = {
                name: sha256(archive.read(name)).hexdigest()
                for name in archive.namelist()
                if name.startswith("word/media/") and not name.endswith("/")
            }
            markup = _markup(root, archive)
            tables = [
                {
                    "index": index,
                    "headers": _headers(table),
                    "rows": [
                        [_text(cell) for cell in row.findall(W + "tc")]
                        for row in table.findall(W + "tr")
                    ],
                }
                for index, table in enumerate(root.find(W + "body").findall(W + "tbl"), 1)
            ]
            return {
                "sha256": sha256(data).hexdigest(),
                "text": text,
                "objects": objects,
                "media": media,
                "pictures": word_picture_version.snapshot(archive, root, nodes, media),
                "origin": version_snapshot(archive, root, nodes),
                "equations": objects_report["equations"],
                "tables": tables,
                "references": objects_report["references"],
                "bookmarks": sorted(bookmarks),
                "revisions": markup["tracked_revisions"],
                "comments": markup["comments"],
            }

    before, after = snapshot(source), snapshot(revised)
    prior, final = before["text"], after["text"]
    return {
        "source_file": Path(source).name, "revised_file": Path(revised).name,
        "source_sha256": before["sha256"],
        "revised_sha256": after["sha256"],
        "byte_identical": before["sha256"] == after["sha256"],
        **version_changes(before["origin"], after["origin"]),
        **word_picture_version.changes(before["pictures"], after["pictures"]),
        "paragraph_changes": [
            {
                "action": tag,
                "before_start": i + 1,
                "after_start": j + 1,
                "before": prior[i:n],
                "after": final[j:m],
            }
            for tag, i, n, j, m in SequenceMatcher(
                None, prior, final, autojunk=False
            ).get_opcodes()
            if tag != "equal"
        ],
        "media_part_changes": [
            {
                "part": key,
                "before": before["media"].get(key),
                "after": after["media"].get(key),
            }
            for key in sorted(before["media"].keys() | after["media"].keys())
            if before["media"].get(key) != after["media"].get(key)
        ],
        "numbered_object_changes": [
            {"bookmark": key, "before": before["objects"].get(key), "after": after["objects"].get(key)}
            for key in sorted(before["objects"].keys() | after["objects"].keys())
            if before["objects"].get(key) != after["objects"].get(key)
        ],
        "table_changes": _indexed_changes(before["tables"], after["tables"]),
        "equation_changes": _equation_changes(before["equations"], after["equations"]),
        "reference_changes": _reference_changes(before["references"], after["references"]),
        "bookmark_changes": _list_changes(before["bookmarks"], after["bookmarks"]),
        "tracked_revision_changes": _list_changes(before["revisions"], after["revisions"]),
        "comment_changes": _keyed_changes(before["comments"], after["comments"],
                                           lambda row: row.get("id")),
    }


def _reference_changes(before, after):
    """A paragraph can reference one bookmark repeatedly; the key is not an occurrence ID."""
    def groups(rows):
        result = defaultdict(list)
        for row in rows:
            result[(row["paragraph"], row["field"], row["target"])].append(row)
        return result

    left, right = groups(before), groups(after)
    changes = []
    for key in sorted(left.keys() | right.keys(), key=str):
        old, new = left[key], right[key]
        if old == new:
            continue
        if max(len(old), len(new)) == 1:
            # Keep the established single-reference report.
            changes.append({"key": key, "before": next(iter(old), None), "after": next(iter(new), None)})
        else:
            # Raw inventory in saved field-start order. No persistent ID proves
            # which of two otherwise identical fields was unlinked or replaced.
            changes.append({"key": key, "comparison": "ordered_occurrences_not_paired",
                            "before": {"count": len(old), "occurrences": old},
                            "after": {"count": len(new), "occurrences": new}})
    return changes


def _equation_changes(before, after):
    def counts(rows):
        return Counter(name.casefold() for row in rows for name in row["bookmarks"])

    left,right = counts(before),counts(after)
    stable = {name for name in left.keys() | right.keys()
              if left[name] <= 1 and right[name] <= 1}

    def identity(row):
        for name in sorted(value.casefold() for value in row["bookmarks"]):
            if name in stable:
                return ("bookmark",name)
        return ("position",row["paragraph"],row["ordinal"])

    changes = _keyed_changes(before, after, identity)
    for change in changes:
        old,new = change["before"],change["after"]
        if old is not None and new is not None:
            if old["structure_sha256"] != new["structure_sha256"]:
                change["change"] = "structure"
            elif old["paragraph"] != new["paragraph"] or old["ordinal"] != new["ordinal"]:
                change["change"] = "position"
            else:
                change["change"] = "bookmark"
        else:
            change["change"] = "inserted" if old is None else "removed"
    return changes


def _indexed_changes(before, after):
    length = max(len(before), len(after))
    return [
        {"index": index + 1,
         "before": before[index] if index < len(before) else None,
         "after": after[index] if index < len(after) else None}
        for index in range(length)
        if (before[index] if index < len(before) else None)
        != (after[index] if index < len(after) else None)
    ]


def _keyed_changes(before, after, key):
    left = {key(row): row for row in before}
    right = {key(row): row for row in after}
    return [
        {"key": item, "before": left.get(item), "after": right.get(item)}
        for item in sorted(left.keys() | right.keys(), key=str)
        if left.get(item) != right.get(item)
    ]


def _list_changes(before, after):
    return _indexed_changes(before, after)


def responses(source, revised, entries):
    """Link original reviewer comments to authored responses and revised bookmarks."""
    if not isinstance(entries, list):
        raise ValueError("Supply a list of comment replies")
    before = inspect(source)
    _, data, archive = _archive(revised)
    with archive:
        nodes, _, _, bookmarks = _structure(xml(archive.read(MAIN)))
    paragraphs = {p: i for i, p in enumerate((n for n in nodes if n.tag == W + "p"), 1)}
    replies = []
    handled = set()
    for entry in entries:
        if (
            not isinstance(entry, dict)
            or set(entry) != {"comment", "bookmark", "reply"}
            or any(
                not isinstance(value, str) or not value.strip()
                for value in entry.values()
            )
        ):
            raise ValueError("Specify comment ID, revised bookmark and author reply")
        key = entry["comment"]
        corresponding = [c for c in before["comments"] if c["id"] == key]
        target = bookmarks.get(entry["bookmark"].casefold())
        result = dict(entry)
        if len(corresponding) == 1:
            result["original"] = corresponding[0]
        if target:
            contents = nodes[target[1] + 1 : target[2]]
            start = next(nodes[target[1]].iterancestors(W + "p"), None)
            first = next((n for n in contents if n in paragraphs), None)
            result["paragraph"] = paragraphs.get(start if start is not None else first)
            result["revised_selection"] = "".join(
                n.text or "" for n in contents if n.tag in {W + "t", M + "t"}
            )
        if len(corresponding) != 1:
            result["status"] = "missing_or_ambiguous_comment"
        elif not target:
            result["status"] = "missing_or_ambiguous_bookmark"
        else:
            handled.add(key)
            result["status"] = "linked"
        replies.append(result)
    return {
        "source_sha256": before["source_sha256"],
        "revised_sha256": sha256(data).hexdigest(),
        "responses": replies,
        "unlinked_comments": [c for c in before["comments"] if c["id"] not in handled],
    }


def media_part(source, bookmark):
    """Resolve a named Word bookmark surrounding a single embedded image."""
    _, _, archive = _archive(source)
    with archive:
        nodes, _, _, bookmarks = _structure(xml(archive.read(MAIN)))
        target = bookmarks.get(bookmark.casefold())
        if not target:
            raise ValueError(f"Unknown or ambiguous image bookmark {bookmark!r}")
        images = [
            node for node in nodes[target[1] + 1 : target[2]] if node.tag == PICTURE
        ]
        rels = relationships(archive, MAIN)
        rid = images[0].get(R + "embed") if len(images) == 1 else None
        if rid not in rels or rels[rid][1] != "image":
            raise ValueError(f"{bookmark}: select one embedded image")
        return rels[rid][0]


def _literal(template, text):
    return [
        _fragment(template, W, glyphs, baseline, replacement=True)
        for glyphs, baseline in scientific_segments(text)
    ]


def _field(template, code, cached):
    node = etree.Element(W + "fldSimple", {W + "instr": f" {code} "})
    node.extend(_literal(template, cached))
    return node


def _anchors(root, specs):
    """Resolve editable anchor locations before altering any paragraph."""
    pattern = re.compile("|".join(map(re.escape, sorted(specs, key=len, reverse=True))))
    matches = defaultdict(list)
    protected = _field_runs(root)
    for paragraph in root.iter(W + "p"):
        if any(n.tag in WORD_PROTECTED | IGNORED for n in paragraph.iterancestors()):
            continue
        for allowed, sequence in groupby(
            list(paragraph), key=lambda n: _editable(n, W, protected)
        ):
            if not allowed:
                continue
            runs = list(sequence)
            text = "".join(run.findtext(W + "t") for run in runs)
            for m in pattern.finditer(text):
                matches[m[0]].append((paragraph, runs, m.start(), m.end(), m[0]))
    for key in specs:
        if len(matches[key]) != 1:
            raise ValueError(
                f"{key!r}: expected one editable anchor, found {len(matches[key])}"
            )
    return {key: rows[0] for key, rows in matches.items()}


def _specs(request):
    if not isinstance(request, dict) or request.keys() - {
        "objects",
        "references",
        "equations",
        "tables",
        "revisions",
        "tracked_edits",
    }:
        raise ValueError("Provide objects, references, equations, or tables")
    specs = {}
    for group, required, optional in (
        ("objects", {"anchor", "id", "kind"}, {"caption", "prefix", "number"}),
        ("references", {"anchor", "target"}, set()),
        ("equations", {"anchor", "expression"}, {"id", "display"}),
    ):
        rows = request.get(group, [])
        if not isinstance(rows, list):
            raise ValueError(f"{group} must be a list")
        for row in rows:
            if not isinstance(
                row, dict
            ) or not required <= row.keys() <= required | optional | {
                "paragraph_style"
            }:
                raise ValueError(f"Invalid {group} entry")
            anchor = row["anchor"]
            if not isinstance(anchor, str) or not anchor or anchor in specs:
                raise ValueError("Each edit requires a distinct nonempty anchor")
            for key in ("id", "target"):
                if key in row and (
                    not isinstance(row[key], str) or not BOOKMARK.fullmatch(row[key])
                ):
                    raise ValueError(
                        "Use a Word bookmark name (letter then up to 39 letters, digits or underscores)"
                    )
            if group == "objects" and (
                row["kind"] not in KINDS
                or any(
                    not isinstance(row.get(key, ""), str)
                    for key in ("caption", "prefix")
                )
                or (
                    "number" in row
                    and (type(row["number"]) is not int or row["number"] < 1)
                )
            ):
                raise ValueError(
                    "Use a scientific object kind, optional title/prefix and positive cached number"
                )
            if "display" in row and row["display"] not in ("left", "center", "right"):
                raise ValueError("Use left, center or right for a display equation")
            specs[anchor] = (group, row)
    return specs


def _numbers(specs, anchors, order, fields):
    """Cache ordinary SEQ numbers. Require an explicit cache for complex counters."""
    counters = Counter()
    unsupported = set()
    events = []
    for field in fields:
        parsed = field.parsed()
        if parsed and parsed[0] == "SEQ" and parsed[1].casefold() in KINDS_BY_KEY:
            events.append((order[field.node], 0, parsed[1].casefold(), parsed[2], None))
    for marker, (group, row) in specs.items():
        if group == "objects":
            _, runs, start, _, _ = anchors[marker]
            offset = 0
            for run in runs:
                length = len(run.findtext(W + "t"))
                if start < offset + length:
                    events.append(
                        (
                            order[run],
                            start - offset,
                            row["kind"].casefold(),
                            None,
                            marker,
                        )
                    )
                    break
                offset += length
    numbers = {}
    for _, _, kind, switches, marker in sorted(events, key=lambda event: event[:2]):
        if marker is None:
            if switches.casefold() in {"", r"\* arabic", r"\n"}:
                counters[kind] += 1
            elif reset := re.fullmatch(
                r"\\r\s+(\d+)(?:\s+\\\*\s+ARABIC)?", switches, re.I
            ):
                counters[kind] = int(reset[1])
                unsupported.discard(kind)
            elif switches.casefold() != r"\c":
                unsupported.add(kind)
            continue
        row = specs[marker][1]
        if kind in unsupported and "number" not in row:
            raise ValueError(
                f"{marker}: set number to the current Word value for this sequence"
            )
        counters[kind] += 1
        numbers[marker] = str(row.get("number", counters[kind]))
    return numbers


def _headers(table):
    row = table.find(W + "tr")
    return [_text(cell) for cell in row.findall(W + "tc")] if row is not None else []


def _tables(root, rules):
    from word_tables import three_line, select_table, require_stable_grid

    if not isinstance(rules, list):
        raise ValueError("tables must be a list")
    body = root.find(W + "body")
    seen = set()
    for rule in rules:
        if not isinstance(rule, dict) or not {"index", "headers"} <= rule.keys() <= {
            "index",
            "headers",
            "header_rows",
            "numeric_columns",
            "rule_pt",
            "header_rule_pt",
            "merges",
            "keep_rows",
        }:
            raise ValueError(
                "Select the table by one-based index with its expected headers"
            )
        index = rule["index"]
        if type(index) is not int or index < 1 or index in seen:
            raise ValueError("Select distinct existing top-level tables")
        seen.add(index)
        table = select_table(body, index)
        if rule["headers"] != _headers(table):
            # A skipped protected header row is not proof the author renamed it.
            require_stable_grid(table)
            raise ValueError(f"Table {index}: headers changed")
        three_line(
            table, **{k: v for k, v in rule.items() if k not in {"index", "headers"}}
        )


def _equations(root, request):
    rows = request.get("equations", [])
    if not isinstance(rows, list):
        raise ValueError("equations must be a list")
    anchored = []
    replacements = {}
    for row in rows:
        if not isinstance(row, dict) or "bookmark" not in row:
            anchored.append(row)
            continue
        if row.keys() != {"bookmark", "expression"} or not isinstance(
            row["bookmark"], str
        ):
            raise ValueError("Replace an equation using bookmark and expression")
        name = row["bookmark"].casefold()
        if name in replacements:
            raise ValueError("Select each equation only once")
        replacements[name] = row["expression"]
    if replacements:
        nodes, _, _, bookmarks = _structure(root)
        for key, expression in replacements.items():
            target = bookmarks.get(key)
            math = (
                [n for n in nodes[target[1] + 1 : target[2]] if n.tag == M + "oMath"]
                if target
                else []
            )
            if len(math) != 1 or any(
                p.tag in WORD_PROTECTED for p in math[0].iterancestors()
            ):
                raise ValueError(f"{key}: select one editable bookmarked equation")
            math[0].getparent().replace(math[0], equation(expression))
    return dict(request, equations=anchored)


def _text_format_pair(root, rows):
    """Only let a paired text decision KEEP a simple run-format history on the retained text."""
    safe = {W+k for k in ("rFonts", "b", "bCs", "i", "iCs", "color", "sz", "szCs",
                           "smallCaps", "caps", "u", "strike", "dstrike", "vertAlign",
                           "spacing", "kern", "position", "lang", "rStyle", "highlight")}
    def signatures(node):
        result = set()
        for run in node:
            text_tag = W+("delText" if node.tag==W+"del" else "t")
            if (run.tag!=W+"r" or len(run.findall(W+"rPr"))>1 or len(run.findall(text_tag))!=1
                    or any(c.tag not in {W+"rPr",text_tag} or (c.tag==text_tag and len(c)) for c in run)):
                return None
            props = run.find(W+"rPr")
            if props is None: continue
            changes = props.findall(W+"rPrChange")
            if len(changes)>1 or any(c.tag not in safe and c not in changes for c in props):
                return None
            if any(len(c) for c in props if c not in changes):
                return None
            for c in changes:
                if (len(c)!=1 or c[0].tag!=W+"rPr" or not (c.get(W+"id") or "").isdecimal()
                        or not c.get(W+"author") or not c.get(W+"date")
                        or set(c.attrib)-{W+"id",W+"author",W+"date"}
                        or any(v.tag not in safe or len(v) for v in c[0])):
                    return None
                result.add((c.get(W+"author"), c.get(W+"date"),
                            etree.tostring(c[0],method="c14n",exclusive=True)))
        return result
    decisions = {(r.get("id"),r.get("kind")):r.get("action") for r in rows if isinstance(r,dict)
                 and isinstance(r.get("id"),str) and isinstance(r.get("kind"),str)}
    okay = set()
    for old in root.iter(W+"del"):
        new = old.getnext()
        if new is None or new.tag!=W+"ins" or old.getparent().tag!=W+"p": continue
        a,b = (old.get(W+"id"),"del"), (new.get(W+"id"),"ins")
        if (a not in decisions or decisions[a]!=decisions.get(b) or not old.get(W+"author")
                or old.get(W+"author")!=new.get(W+"author") or not old.get(W+"date")
                or old.get(W+"date")!=new.get(W+"date")): continue
        histories = signatures(old),signatures(new)
        # Fragmenting a run may create more copies of the same format history.
        # Do not resolve standalone format changes or silently drop a history.
        if histories[0] and histories[0]==histories[1]:
            okay.update((a,b))
    return okay


def _revision_edits(root, rows):
    if not isinstance(rows, list):
        raise ValueError("revisions must be a list")
    protected = _field_runs(root) if rows else set()
    seen = set()
    format_pairs = _text_format_pair(root, rows) if rows else set()
    # Limit decisions to simple inline text. A move or structural revision
    # has other anchors or properties that must be resolved by Word itself.
    for row in rows:
        if not isinstance(row, dict) or row.keys() != {"id", "kind", "action"}:
            raise ValueError("Use id, kind, and action to select a revision")
        identity, kind, action = row["id"], row["kind"], row["action"]
        if (
            not isinstance(identity, str)
            or not identity.isdecimal()
            or kind not in ("ins", "del")
            or action not in ("accept", "reject")
            or (identity, kind) in seen
        ):
            raise ValueError(
                "Use a distinct text insertion/deletion ID and accept or reject"
            )
        seen.add((identity, kind))
        matches = [n for n in root.iter(W + kind) if n.get(W + "id") == identity]
        if len(matches) != 1:
            raise ValueError(f"{kind} {identity}: expected one revision")
        node = matches[0]
        parent = node.getparent()
        if (
            parent.tag != W + "p"
            or any(p.tag in WORD_PROTECTED | IGNORED for p in parent.iterancestors())
            or any(
                run.tag != W + "r"
                or run in protected
                or any(
                    child.tag
                    not in {
                        W + "rPr",
                        W + "t",
                        W + "delText",
                        W + "tab",
                        W + "br",
                        W + "cr",
                    }
                    for child in run
                )
                or (run.find(".//" + W + "rPrChange") is not None and (identity,kind) not in format_pairs)
                for run in node
            )
        ):
            raise ValueError(
                f"{kind} {identity}: use Word for non-text revision decisions"
            )
        if (kind == "ins") == (action == "accept"):
            for text in node.iter(W + "delText"):
                text.tag = W + "t"
            i = parent.index(node)
            parent[i : i + 1] = list(node)
        else:
            parent.remove(node)


def _edit(root, request, archive):
    if not isinstance(request, dict):
        raise ValueError("Supply an object edit request")
    decisions = request.get("revisions", [])
    _revision_edits(root, decisions)
    tracked = []
    if "tracked_edits" in request:
        from word_tracked_edits import track

        floor = max((int(item["id"]) for item in decisions), default=-1)
        tracked = track(root, archive, request["tracked_edits"], floor)
    specs = _specs(_equations(root, request))
    _tables(root, request.get("tables", []))
    if not specs:
        if not tracked and not any(
            request.get(key) for key in ("equations", "tables", "revisions")
        ):
            raise ValueError("Supply at least one manuscript object edit")
        return tracked
    nodes, order, fields, bookmarks = _structure(root)
    anchors = _anchors(root, specs)
    styles = None
    for token, (_, row) in specs.items():
        if "paragraph_style" not in row and "display" not in row:
            continue
        paragraph, runs, start, end, _ = anchors[token]
        if (
            start
            or end != sum(len(r.findtext(W + "t")) for r in runs)
            or any(n.tag != W + "pPr" and n not in runs for n in paragraph)
        ):
            raise ValueError(
                "A display equation or paragraph style needs a dedicated editable paragraph"
            )
        if "paragraph_style" in row:
            if styles is None:
                styles = _paragraph_styles(archive)
            style = row["paragraph_style"]
            if not isinstance(style, str) or style not in styles:
                raise ValueError("Use an existing, unique paragraph style ID")
            from word_tables import _properties

            props = _properties(paragraph, "pPr")
            if props.find(W + "pPrChange") is not None:
                raise ValueError("Resolve the paragraph style revision first")
            ref = props.find(W + "pStyle")
            if ref is None:
                ref = etree.Element(W + "pStyle")
                props.insert(0, ref)
            ref.set(W + "val", style)
    numbers = _numbers(specs, anchors, order, fields)
    ids = [
        int(raw)
        for n in root.iter(W + "bookmarkStart", W + "bookmarkEnd")
        if (raw := n.get(W + "id", "")).isdigit()
    ]
    next_id = max(ids, default=-1) + 1
    target_labels = {}
    for key, (name, start, end) in bookmarks.items():
        content = [n.text or "" for n in nodes[start + 1 : end] if n.tag == W + "t"]
        if content:
            target_labels[key] = (name, "".join(content))
    used_names = {
        n.get(W + "name", "").casefold() for n in root.iter(W + "bookmarkStart")
    }
    allocated = {}
    for anchor, (group, row) in specs.items():
        if "id" not in row:
            continue
        identity = row["id"]
        normalized = identity.casefold()
        if normalized in used_names:
            raise ValueError(f"Bookmark already exists: {identity}")
        used_names.add(normalized)
        allocated[anchor] = str(next_id)
        next_id += 1
        if group == "objects":
            target_labels[normalized] = (
                identity,
                f"{row['kind']} {row.get('prefix', '')}{numbers[anchor]}",
            )
    for group, row in specs.values():
        if group == "references" and row["target"].casefold() not in target_labels:
            raise ValueError(f"No textual bookmark for REF target {row['target']!r}")

    def payload(template, anchor):
        group, row = specs[anchor]
        if group == "references":
            name, label = target_labels[row["target"].casefold()]
            return [_field(template, f"REF {name} \\h", label)]
        identity = allocated.get(anchor)
        content = (
            _literal(template, f"{row['kind']} {row.get('prefix', '')}")
            + [_field(template, f"SEQ {row['kind']} \\* ARABIC", numbers[anchor])]
            if group == "objects"
            else [equation(row["expression"])]
        )
        if group == "equations" and "display" in row:
            block = etree.Element(M + "oMathPara")
            props = etree.SubElement(block, M + "oMathParaPr")
            etree.SubElement(props, M + "jc", {M + "val": row["display"]})
            block.extend(content)
            content = [block]
        if identity is not None:
            content.insert(
                0,
                etree.Element(
                    W + "bookmarkStart", {W + "id": identity, W + "name": row["id"]}
                ),
            )
            content.append(etree.Element(W + "bookmarkEnd", {W + "id": identity}))
        if group == "objects" and row.get("caption"):
            content.extend(_literal(template, ". " + row["caption"]))
        return content

    groups = defaultdict(list)
    for paragraph, runs, start, end, anchor in anchors.values():
        groups[paragraph, tuple(runs)].append((start, end, anchor))
    for (paragraph, runs), matches in groups.items():
        strings = [run.findtext(W + "t") for run in runs]
        replace_run_ranges(paragraph, runs, W, strings, sorted(matches), payload)
    return tracked


def apply(source, request, output):
    source, data, archive = _archive(source)
    if Path(output).is_symlink():
        raise FileExistsError(output)
    target = Path(output).resolve()
    if target.suffix.lower() != ".docx" or target == source:
        raise ValueError("Write a new DOCX path")
    with archive:
        names = archive.namelist()
        if len(names) != len(set(names)) or any(
            n.lower().startswith("_xmlsignatures/") for n in names
        ):
            raise ValueError(
                "Use a DOCX package with unique parts and no digital signature"
            )
        root = xml(archive.read(MAIN))
        normalize = isinstance(request, dict) and request.get("normalize_scripts", False)
        if type(normalize) is not bool:
            raise ValueError("normalize_scripts must be a boolean")
        if isinstance(request, dict):
            request = {k: v for k, v in request.items() if k != "normalize_scripts"}
        tracked = _edit(root, request, archive) if request or not normalize else []
        if normalize:
            from manuscript_semantics import _cascade, _paragraphs, _styles
            from native_scripts import count_scripts, normalize_runs

            rows = _paragraphs(root, _styles(archive), *_cascade(archive))
            excluded = {r for p, row in zip(root.iter(W + "p"), rows, strict=True)
                        if row["role"] == "reference_item" for r in p.iter(W + "r")}
            changed = normalize_runs(root, excluded=excluded)
        result = _objects(root)
        if normalize:
            result["native_scripts"] = {"converted_runs": changed, "review_text_nodes": count_scripts(root)}
        if tracked:
            result["tracked_edits"] = tracked
        replacements = {MAIN: serialize(root)}
        if "docProps/core.xml" in names:
            core = core_properties(archive)
            editor = core.find(EDITOR)
            if editor is None:
                editor = etree.SubElement(core, EDITOR)
            editor.text = username()
            replacements["docProps/core.xml"] = serialize(core)
        out = BytesIO()
        with ZipFile(out, "w") as saved:
            saved.comment = archive.comment
            for info in archive.infolist():
                part = info.filename
                saved.writestr(
                    copy(info),
                    replacements[part] if part in replacements else archive.read(info),
                )
    if sha256(source.read_bytes()).digest() != sha256(data).digest():
        raise ValueError("Source changed while editing")
    write(out.getvalue(), target, edited=False)
    return result


def refresh(source, output):
    """Update scientific SEQ and valid cross-reference fields on a private Word copy."""
    from office_session import word_session

    source, data, archive = _archive(source)
    if Path(output).is_symlink():
        raise FileExistsError(output)
    output = Path(output).resolve()
    if output.suffix.lower() != ".docx" or output == source:
        raise ValueError("Write a new DOCX path")
    if output.exists():
        raise FileExistsError(output)
    with archive:
        names = archive.namelist()
        if len(names) != len(set(names)) or any(
            n.lower().startswith("_xmlsignatures/") for n in names
        ):
            raise ValueError(
                "Use a DOCX package with unique parts and no digital signature"
            )
    counts = Counter()
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        staged = Path(temp) / "manuscript.docx"
        staged.write_bytes(data)
        with word_session() as app:
            doc = app.Documents.Open(
                str(staged), ReadOnly=False, AddToRecentFiles=False, Visible=False
            )
            try:
                # Numbering must be current before Word evaluates REF results.
                for pass_codes in ({"SEQ"}, {"REF", "PAGEREF"}):
                    for field in doc.Fields:
                        parsed = _instruction(field.Code.Text)
                        if not parsed or parsed[0] not in pass_codes or field.Locked:
                            continue
                        code, key, _ = parsed
                        if code == "SEQ" and key.casefold() not in KINDS_BY_KEY:
                            continue
                        if code != "SEQ" and not doc.Bookmarks.Exists(key):
                            continue
                        if not field.Update():
                            raise ValueError(f"Word could not update {code} {key}")
                        counts[code] += 1
                    field = None
                doc.Save()
            finally:
                field = None
                doc.Close(False)
                del doc
        report = inspect(staged)
        if sha256(source.read_bytes()).digest() != sha256(data).digest():
            raise ValueError("Source changed during Word refresh")
        write(staged.read_bytes(), output, edited=False)
    return {"updated_fields": dict(counts), **report}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cli = parser.add_subparsers(dest="command", required=True)
    cli.add_parser("inspect").add_argument("source", type=Path)
    cli.add_parser("styles").add_argument("source", type=Path)
    delta = cli.add_parser("compare")
    delta.add_argument("source", type=Path)
    delta.add_argument("revised", type=Path)
    links = cli.add_parser("responses")
    links.add_argument("source", type=Path)
    links.add_argument("revised", type=Path)
    links.add_argument("request", type=Path)
    update = cli.add_parser("refresh")
    update.add_argument("source", type=Path)
    update.add_argument("output", type=Path)
    edit = cli.add_parser("apply")
    edit.add_argument("source", type=Path)
    edit.add_argument("request", type=Path)
    edit.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.command == "inspect":
        result = inspect(args.source)
    elif args.command == "styles":
        result = paragraph_styles(args.source)
    elif args.command == "compare":
        result = compare(args.source, args.revised)
    elif args.command == "responses":
        result = responses(
            args.source,
            args.revised,
            json.loads(args.request.read_text(encoding="utf-8-sig")),
        )
    elif args.command == "refresh":
        result = refresh(args.source, args.output)
    else:
        result = apply(
            args.source,
            json.loads(args.request.read_text(encoding="utf-8-sig")),
            args.output,
        )
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
