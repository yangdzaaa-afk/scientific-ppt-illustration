# SPDX-License-Identifier: MIT
"""Update explicitly bound panel letters without rewriting scientific text."""

from copy import copy
from io import BytesIO
from itertools import count, groupby
from zipfile import ZipFile
import re

from native_scripts import A, W
from office_output import serialize, write, xml
from office_text import _editable_groups, _fragment, _plain


def _slice(runs, ns, start, end, mark=None):
    """Collect source-run slices, optionally changing exactly one letter."""
    result = []
    offset = 0
    for run in runs:
        text = run.findtext(ns + "t")
        i = max(0, start - offset)
        j = min(len(text), end - offset)
        if i < j:
            value = text[i:j]
            if mark and offset + i <= mark[0] < offset + j:
                index = mark[0] - offset - i
                value = value[:index] + mark[1] + value[index + 1 :]
            result.append((run, value))
        offset += len(text)
    return result


def _fresh_ids(root):
    # Lazy: simple renumbering coalesces the existing runs and never needs a scan.
    yield from count(1 + max((int(n.get(W + "id")) for n in root.iter()
                              if (n.get(W + "id") or "").isdecimal()), default=-1))


def _splice(runs, ns, pieces, next_id):
    """Rejoin pieces from the same styled run, preserving its revision identity.

    Only a genuine caption reorder can split an original run into non-adjacent
    fragments. Preserve its first formatting revision and give later copies fresh
    IDs without changing their author, date, or previous properties.
    """
    out, seen = [], set()
    for run, parts in groupby(pieces, key=lambda pair: pair[0]):
        text = "".join(value for _, value in parts)
        node = _fragment(run, ns, text)
        if ns == W and run in seen:
            for change in node.iter(W + "rPrChange"):
                change.set(W + "id", str(next(next_id)))
        seen.add(run)
        out.append(node)
    paragraph = runs[0].getparent()
    at = paragraph.index(runs[0])
    paragraph[at:at + len(runs)] = out


def _groups(archive, ns, bookmark):
    parts = (
        ["word/document.xml"]
        if ns == W
        else [
            name
            for name in archive.namelist()
            if re.fullmatch("ppt/slides/slide[0-9]+[.]xml", name)
        ]
    )
    roots = {name: xml(archive.read(name)) for name in parts}
    scope = None
    if bookmark:
        if ns != W or not isinstance(bookmark, str):
            raise ValueError("Only Word mentions may be scoped to a bookmark")
        selected = [
            p
            for n in roots[parts[0]].iter(W + "bookmarkStart")
            if n.get(W + "name", "").casefold() == bookmark.casefold()
            for p in n.iterancestors(W + "p")
        ][:2]
        if len(selected) != 1:
            return roots, []
        scope = selected[0]
    entries = []
    for part, root in roots.items():
        for paragraph, runs in _editable_groups(root, ns):
            if ns == W and (
                any(p.tag == W + "sdt" for p in paragraph.iterancestors())
                or any(
                    run.find(W + "rPr/" + W + flag) is not None
                    for run in runs
                    for flag in ("vanish", "webHidden", "specVanish")
                )
            ):
                continue
            if scope is None or paragraph is scope:
                text = "".join(run.findtext(ns + "t") for run in runs)
                if len(text) == len(_plain(text)):
                    entries.append((part, paragraph, runs, _plain(text)))
    return roots, entries


def _locate(groups, template, letter):
    if (
        not isinstance(template, str)
        or template.count("{mark}") != 1
        or len(template.strip()) <= 6
        or any(ord(c) < 32 for c in template)
    ):
        raise ValueError("Include one {mark} and literal context for each panel")
    prefix, suffix = map(_plain, template.split("{mark}"))
    phrase = prefix + letter + suffix
    # Do not match Figure 1a in Figure 1ab, or 5 in 50.
    pattern = re.compile(
        (r"(?<![A-Za-z0-9])" if phrase[0].isalnum() else "")
        + re.escape(phrase)
        + (r"(?![A-Za-z0-9])" if phrase[-1].isalnum() else "")
    )
    return [
        (i, m.start(), m.end(), m.start() + len(prefix))
        for i, (_, _, _, text) in enumerate(groups)
        for m in pattern.finditer(text)
    ]


def update(source, destination, rules, old, new, order):
    """Apply a simultaneous permutation. Leave an ambiguous rule set untouched."""
    if destination is not None and (destination.exists() or destination.is_symlink()):
        raise FileExistsError(destination)
    ns = W if source.suffix.lower() == ".docx" else A
    if (
        not isinstance(rules, dict)
        or rules.keys() - {"mentions", "bookmark", "reorder"}
        or not isinstance(rules.get("mentions"), dict)
        or not rules["mentions"]
        or rules["mentions"].keys() - old.keys()
        or type(rules.get("reorder", False)) is not bool
    ):
        raise ValueError(
            "Supply declared panel mentions, optional bookmark and reorder"
        )
    reorder = rules.get("reorder", False)
    if reorder and (not rules.get("bookmark") or ns != W):
        raise ValueError("Reordering requires a Word caption bookmark")
    with ZipFile(source) as archive:
        names = archive.namelist()
        if len(set(names)) != len(names) or any(
            n.lower().startswith("_xmlsignatures/") for n in names
        ):
            raise ValueError("Use an unsigned Office working copy with unique parts")
        roots, groups = _groups(archive, ns, rules.get("bookmark"))
        positions = {}
        findings = []
        for key, template in rules["mentions"].items():
            hits = _locate(groups, template, old[key])
            if len(hits) != 1:
                findings.append(
                    {
                        "panel": key,
                        "matches": len(hits),
                        "reason": "missing_or_ambiguous_mention",
                    }
                )
            else:
                positions[key] = hits[0]
        sequence = sorted(positions, key=positions.get)
        targets = [key for key in order if key in positions] if reorder else sequence
        for left, right in zip(sequence, sequence[1:]):
            a, _, end, _ = positions[left]
            b, start, _, _ = positions[right]
            if a == b and end > start:
                findings.append({"reason": "overlapping_bindings"})
            elif reorder and (a != b or groups[a][3][end:start].strip()):
                findings.append({"reason": "caption_not_contiguous"})
        if destination is None:
            if reorder and not findings and sequence != targets:
                findings.append({"reason": "caption_order"})
            return {"review": findings, "changed_parts": [], "updated": []}
        if findings:
            destination.write_bytes(source.read_bytes())
            return {"review": findings, "changed_parts": [], "updated": []}
        pending = {}
        updated = []
        for slot, key in zip(sequence, targets, strict=True):
            g, start, end, _ = positions[slot]
            if slot == key and old[key] == new[key]:
                continue
            _, i, j, k = positions[key]
            # Reorder only within the verified editable caption group.
            fragments = _slice(groups[g][2], ns, i, j, (k, new[key]))
            pending.setdefault(g, []).append((start, end, fragments))
            updated.append({"panel": key, "from": old[key], "to": new[key]})
        changed = set()
        # Skip all previously used numeric IDs in the Word main-document part,
        # not just the current paragraph; allocate once across every edited group.
        next_id = _fresh_ids(roots["word/document.xml"]) if ns == W else None
        for g, edits in pending.items():
            part, p, runs, text = groups[g]
            out = []
            cursor = 0
            for start, end, fragments in edits:
                out.extend(_slice(runs, ns, cursor, start))
                out.extend(fragments)
                cursor = end
            out.extend(_slice(runs, ns, cursor, len(text)))
            _splice(runs, ns, out, next_id)
            changed.add(part)
        if changed:
            buf = BytesIO()
            with ZipFile(buf, "w") as package:
                package.comment = archive.comment
                for info in archive.infolist():
                    part = info.filename
                    package.writestr(
                        copy(info),
                        serialize(roots[part])
                        if part in changed
                        else archive.read(part),
                    )
            write(buf.getvalue(), destination, source=source)
        else:
            destination.write_bytes(source.read_bytes())
    with ZipFile(destination) as saved:
        _, groups = _groups(saved, ns, rules.get("bookmark"))
        for key, template in rules["mentions"].items():
            if len(_locate(groups, template, new[key])) != 1:
                findings.append({"panel": key, "reason": "check_final_reference"})
    if findings:
        destination.write_bytes(source.read_bytes())
        return {"review": findings, "changed_parts": [], "updated": []}
    return {"review": findings, "changed_parts": sorted(changed), "updated": updated}
