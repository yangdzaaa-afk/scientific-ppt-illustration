# SPDX-License-Identifier: MIT
"""Author exact inline Word revisions without touching the tracking setting."""

from collections import defaultdict
from datetime import datetime, timezone
from difflib import SequenceMatcher
from itertools import count, groupby

from lxml import etree

from native_scripts import W, scientific_segments
from office_output import username, xml
from office_text import (
    WORD_PROTECTED,
    _editable,
    _field_runs,
    _fragment,
    replace_run_ranges,
)


def _segments(root):
    protected = _field_runs(root)
    blocked = WORD_PROTECTED | {W + "txbxContent", W + "sdt", W + "customXml"}
    for paragraph in root.find(W + "body").iter(W + "p"):
        if any(parent.tag in blocked for parent in paragraph.iterancestors()):
            continue

        def editable(run):
            return _editable(run, W, protected) and not any(
                child.tag in {W + "vanish", W + "webHidden", W + "specVanish"}
                for child in run.iter()
            )

        for allowed, group in groupby(paragraph, editable):
            if allowed:
                runs = tuple(group)
                yield paragraph, runs, "".join(r.findtext(W + "t") for r in runs)


def _comment(root, comments, identity):
    if not isinstance(identity, str) or not identity.isdecimal():
        raise ValueError("Use a numeric Word comment ID as a string")

    def one(part, tag):
        nodes = [n for n in part.iter(W + tag) if n.get(W + "id") == identity]
        if len(nodes) != 1:
            raise ValueError(f"Comment {identity}: expected one {tag}")
        return nodes[0]

    one(comments, "comment")
    one(root, "commentReference")
    start = one(root, "commentRangeStart")
    end = one(root, "commentRangeEnd")
    paragraph = start.getparent()
    if paragraph.tag != W + "p" or end.getparent() is not paragraph:
        raise ValueError("Choose a single-paragraph comment range")
    return tuple(paragraph[paragraph.index(start) + 1 : paragraph.index(end)])


def _locate(row, segments, root, comments, *, caption=None):
    actions = {"replace", "before", "after"}
    if (
        not isinstance(row, dict)
        or "anchor" not in row
        or row.keys() - actions - {"anchor", "comment", "figure_caption", "script_origin"}
        or ("figure_caption" in row and (caption is None or "comment" in row))
        or len(row.keys() & actions) != 1
    ):
        raise ValueError(
            "Use anchor, optional comment and one of replace, before or after"
        )
    action = next(iter(row.keys() & actions))
    anchor, value = row["anchor"], row[action]
    if "script_origin" in row and (action != "replace" or not isinstance(row["script_origin"], str)
            or not 1 <= len(row["script_origin"]) <= 240 or not isinstance(value, str) or not 1 <= len(value) <= 240):
        raise ValueError("Scientific baseline correction requires bounded old and new replacement literals")
    if (
        not isinstance(anchor, str)
        or not anchor
        or not isinstance(value, str)
        or (not value and action != "replace")
        or any(ord(c) < 32 for c in anchor + value)
    ):
        raise ValueError("Use a nonempty anchor and a single line of text")
    selected = _comment(root, comments, row["comment"]) if "comment" in row else None
    matches = []
    for paragraph, runs, text in segments:
        if caption is not None and paragraph is not caption[0]:continue
        if selected is not None and runs != selected:
            continue
        start = text.find(anchor)
        if start < 0 or (selected is not None and text != anchor):
            continue
        if matches or text.find(anchor, start + 1) >= 0:
            raise ValueError(f"{anchor!r}: ambiguous tracked edit")
        matches.append((paragraph, runs, start, start + len(anchor), action))
    if not matches:
        raise ValueError(
            f"{anchor!r}: expected one editable span or matching comment selection"
        )
    if caption:
        from word_caption_revision import require_target
        p,r,s,e,_=matches[0];require_target(root,p,r,s,e,caption[1])
    return matches[0]


def _slice(runs, start, end):
    if start >= end:
        return
    offset = 0
    for run in runs:
        text = run.findtext(W + "t")
        stop = offset + len(text)
        if stop > start and offset < end:
            yield _fragment(run, W, text[max(start - offset, 0) : end - offset])
        offset = stop


def _replacement(old, text, action, paragraph, get_tables, *, script_origin=None):
    """Carry over unchanged spans and explicit native index formatting."""
    if not text:
        return []
    parts = list(scientific_segments(text))
    if action == "replace" and (script_origin is not None or any(level for _, level in parts)):
        from word_scripted_replacement import replacement
        return replacement(old, parts, paragraph, get_tables(), script_origin=script_origin)
    if action != "replace":
        style = old[-1] if action == "after" else old[0]
        return [
            _fragment(style, W, value, level, replacement=True)
            for value, level in parts
        ]
    original = "".join(run.findtext(W + "t") for run in old)
    if text == original:
        raise ValueError("Tracked replacement leaves the same text")
    result = []
    diff = SequenceMatcher(None, original, text, autojunk=False)
    for op, start, end, left, right in diff.get_opcodes():
        if op == "equal":
            result.extend(_slice(old, start, end))
        elif op in ("replace", "insert"):
            middle = list(_slice(old, start, end))
            # Replacing a single index keeps its baseline. New material spanning
            # multiple styles needs explicit scientific notation for new indices.
            if len(middle) == 1:
                result.append(_fragment(middle[0], W, text[left:right]))
            else:
                # For an insertion inside or next to a word, inherit the adjacent
                # run, not the start of the entire selection (which may be an
                # unrelated italic word or carry a different journal-format history).
                pos = min(start, len(original)-1)
                style = middle[0] if middle else next(_slice(old, pos, pos+1))
                result.append(_fragment(style, W, text[left:right], replacement=True))
    return result


def track(root, archive, rows, floor):
    if not isinstance(rows, list) or not rows:
        raise ValueError("tracked_edits must be a nonempty list")
    comments = None
    if any(isinstance(row, dict) and "comment" in row for row in rows):
        if "word/comments.xml" not in archive.namelist():
            raise ValueError("No Word comments found")
        comments = xml(archive.read("word/comments.xml"))
    segments = list(_segments(root))
    groups = defaultdict(list)
    report = []
    for i, row in enumerate(rows):
        caption=None
        if isinstance(row,dict) and "figure_caption" in row:
            from word_caption_revision import select
            caption=select(archive,root,row["figure_caption"])
        paragraph, runs, start, end, action = _locate(row, segments, root, comments,caption=caption)
        groups[paragraph, runs].append((start, end, (i, action)))
        report.append({**row, "revisions": []})
    largest = max(
        (int(n.get(W + "id")) for n in root.iter() if n.get(W + "id", "").isdecimal()),
        default=-1,
    )
    identity = count(max(floor, largest) + 1)
    author = username()
    date = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def revision(kind, parts, index):
        key = str(next(identity))
        node = etree.Element(
            W + kind, {W + "id": key, W + "author": author, W + "date": date}
        )
        node.extend(parts)
        if kind == "del":
            for leaf in node.iter(W + "t"):
                leaf.tag = W + "delText"
        report[index]["revisions"].append({"kind": kind, "id": key})
        return node

    tables=None
    def get_tables():
        nonlocal tables
        if tables is None:
            from word_literal_revision import _style_tables
            tables=_style_tables(archive)
        return tables

    for (paragraph, runs), matches in groups.items():
        matches.sort()
        if any(a[1] > b[0] for a, b in zip(matches, matches[1:])):
            raise ValueError("Tracked anchors overlap")

        def render(_, match):
            start, end, (i, action) = match
            old = list(_slice(runs, start, end))
            new = _replacement(old, rows[i][action], action, paragraph, get_tables, script_origin=rows[i].get("script_origin"))
            if action == "replace":
                removed = revision("del", old, i)
                return [removed, revision("ins", new, i)] if new else [removed]
            inserted = revision("ins", new, i)
            return [inserted, *old] if action == "before" else [*old, inserted]

        strings = [r.findtext(W + "t") for r in runs]
        replace_run_ranges(
            paragraph, runs, W, strings, [(m[0], m[1], m) for m in matches], render, revision_ids=identity
        )
    return report
