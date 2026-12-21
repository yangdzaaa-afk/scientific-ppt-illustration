# SPDX-License-Identifier: MIT
"""Batch exact text substitutions in ordinary Word and PowerPoint paragraphs."""

import re
from bisect import bisect_right
from collections import Counter
from copy import copy, deepcopy
from hashlib import sha256
from io import BytesIO
from itertools import accumulate, groupby
from pathlib import Path
from zipfile import ZipFile

from lxml import etree
from native_scripts import SPACE, A, W, _align, scientific_segments, segments
from office_output import (
    EDITOR,
    core_properties,
    metadata,
    serialize,
    username,
    write,
    xml,
)

PARTS = {
    ".docx": re.compile(
        r"word/(?:document|header\d+|footer\d+|footnotes|endnotes)\.xml"
    ),
    ".pptx": re.compile(r"ppt/(?:slides/slide|notesSlides/notesSlide)\d+\.xml"),
}
WORD_PROTECTED = {
    W + s for s in ("ins", "del", "moveTo", "moveFrom", "fldSimple", "hyperlink")
}


def _plain(text):
    return "".join(value for value, _ in segments(text))


def _rules(request):
    if not isinstance(request, list):
        raise TypeError("Provide a replacements list")
    rules = {}
    alternatives = {}
    for row in request:
        if not isinstance(row, dict) or row.keys() - {
            "find",
            "replace",
            "expected",
            "match",
        }:
            raise ValueError(
                "Each replacement uses find, replace, optional expected and match"
            )
        old, new, expected = (
            row.get("find"),
            row.get("replace", ""),
            row.get("expected"),
        )
        if not isinstance(old, str) or not old or not isinstance(new, str):
            raise ValueError("Use a nonempty find string and a replacement string")
        if any(ord(char) < 32 for char in old + new):
            raise ValueError("Text replacements must stay within one line")
        if expected is not None and (type(expected) is not int or expected < 0):
            raise ValueError("expected must be a nonnegative match count")
        mode = row.get("match", "substring")
        if mode not in ("substring", "whole_word", "chemical_formula"):
            raise ValueError("match must be substring, whole_word or chemical_formula")
        key = (
            "".join(value for value, _ in scientific_segments(old))
            if mode == "chemical_formula" else _plain(old)
        )
        if mode == "chemical_formula":
            key = key.replace("−", "-")
        if key in alternatives:
            raise ValueError(f"Duplicate search text {old!r}")
        group = f"rule{len(rules)}"
        pieces = tuple(scientific_segments(new))
        etree.Element("text").text = new
        rules[group] = (old, pieces, expected)
        literal = re.escape(key)
        if mode == "chemical_formula":
            literal = literal.replace(r"\-", "[-−]")
            # Match explicit formula spellings, including charge and radical
            # marks. CJK prose can adjoin a formula without a space.
            alternatives[key] = (
                rf"(?<![A-Za-z0-9_+−\-•·∙*]){literal}"
                rf"(?![A-Za-z0-9_+−\-•·∙*^]|[\])][0-9+−\-•·∙*^])"
            )
        else:
            alternatives[key] = rf"(?<!\w){literal}(?!\w)" if mode == "whole_word" else literal
        alternatives[key] = f"(?P<{group}>{alternatives[key]})"
    pattern = (
        re.compile(
            "|".join(alternatives[key] for key in sorted(alternatives, key=len, reverse=True))
        )
        if rules
        else None
    )
    return rules, pattern


def _field_runs(root):
    """Protect Word field instructions and cached results, even across paragraphs."""
    depth, protected = 0, set()
    for run in root.iter(W + "r"):
        if depth:
            protected.add(run)
        for field in run.findall(W + "fldChar"):
            protected.add(run)
            kind = field.get(W + "fldCharType")
            if kind == "begin":
                depth += 1
            elif kind == "end":
                depth = max(0, depth - 1)
    return protected


def _editable(run, ns, protected):
    if run.tag != ns + "r" or run in protected:
        return False
    text = run.find(ns + "t")
    props = run.find(ns + "rPr")
    if props is not None and any(
        node.tag in (W + "rPrChange", A + "hlinkClick", A + "hlinkMouseOver")
        for node in props
    ):
        return False
    return (
        text is not None
        and bool(text.text)
        and all(node is text or node is props for node in run)
    )


def _fragment(run, ns, value, baseline=None, replacement=False):
    node = deepcopy(run)
    leaf = node.find(ns + "t")
    leaf.text = value
    if value != value.strip():
        leaf.set(SPACE, "preserve")
    if replacement:
        props = node.find(ns + "rPr")
        if baseline:
            if props is None:
                props = leaf.makeelement(ns + "rPr")
                node.insert(0, props)
            _align(props, ns, baseline)
        elif props is not None:
            # New ordinary text starts at the usual baseline, even when the
            # first character of the matched term was set in script.
            if ns == A and "baseline" in props.attrib:
                props.set("baseline", "0")
            elif ns == W and (align := props.find(W + "vertAlign")) is not None:
                align.set(W + "val", "baseline")
    return node


def replace_run_ranges(paragraph, runs, ns, strings, matches, render):
    """Splice ordered (start, end, value) spans while retaining untouched runs."""
    ends = list(accumulate(map(len, strings)))
    output = []

    def keep(start, stop):
        while start < stop:
            index = bisect_right(ends, start)
            offset = ends[index] - len(strings[index])
            end = min(ends[index], stop)
            if start == offset and end == ends[index]:
                output.append(runs[index])
            else:
                output.append(
                    _fragment(
                        runs[index], ns, strings[index][start - offset : end - offset]
                    )
                )
            start = end

    cursor = 0
    for start, end, value in matches:
        keep(cursor, start)
        style = runs[bisect_right(ends, start)]
        output.extend(render(style, value))
        cursor = end
    keep(cursor, ends[-1])
    first = paragraph.index(runs[0])
    paragraph[first : first + len(runs)] = output


def _editable_groups(root, ns):
    protected = _field_runs(root) if ns == W else set()
    # Snapshot paragraphs because Word may nest a textbox inside a paragraph.
    for paragraph in list(root.iter(ns + "p")):
        if ns == W and any(p.tag in WORD_PROTECTED for p in paragraph.iterancestors()):
            continue
        for editable, runs in groupby(list(paragraph), key=lambda run: _editable(run, ns, protected)):
            if editable:
                yield paragraph, list(runs)


def _edit_part(root, ns, rules, pattern, edit):
    counts = Counter()

    def render(style, group):
        return [_fragment(style, ns, value, level, replacement=True)
                for value, level in rules[group][1]]

    for paragraph, runs in _editable_groups(root, ns):
        strings = [run.findtext(ns + "t") for run in runs]
        matches = list(pattern.finditer(_plain("".join(strings))))
        if matches:
            counts.update(rules[m.lastgroup][0] for m in matches)
            if edit:
                replace_run_ranges(paragraph, runs, ns, strings,
                                   [(m.start(), m.end(), m.lastgroup) for m in matches], render)
    return counts


def count_terms(source, queries):
    """Scan editable text once, counting each query independently of the others."""
    if not queries:
        return []
    patterns = [_rules([row])[1] for row in queries]
    totals = [0] * len(patterns)
    suffix = Path(source).suffix.lower()
    if suffix not in PARTS:
        raise ValueError("Supply a DOCX or PPTX")
    ns = W if suffix == ".docx" else A
    main = "word/document.xml" if suffix == ".docx" else "ppt/presentation.xml"
    with ZipFile(source) as archive:
        names = archive.namelist()
        if main not in names or len(names) != len(set(names)):
            raise ValueError("Missing main Office document part or duplicate package parts")
        for name in names:
            if PARTS[suffix].fullmatch(name):
                for _, runs in _editable_groups(xml(archive.read(name)), ns):
                    text = _plain("".join(run.findtext(ns + "t") for run in runs))
                    for i, pattern in enumerate(patterns):
                        totals[i] += sum(1 for _ in pattern.finditer(text))
    return totals


def _picture_part(archive, slide, name, changes=None, size=None):
    """Resolve one named slide picture, never an embedded object's preview."""
    from origin_package import A, P, R, relationships, xml as read_xml

    part = "ppt/presentation.xml"
    pages = list(read_xml(archive, part).find(P + "sldIdLst"))
    if (
        type(slide) is not int
        or not 1 <= slide <= len(pages)
        or not isinstance(name, str)
        or not name
    ):
        raise ValueError("Select an existing slide and named picture")
    page, kind = relationships(archive, part)[pages[slide - 1].get(R + "id")]
    if kind != "slide":
        raise ValueError("Missing presentation slide")
    root = (
        xml(changes[page])
        if changes is not None and page in changes
        else read_xml(archive, page)
    )
    matches = []
    for picture in root.iter(P + "pic"):
        identity = picture.find(P + "nvPicPr/" + P + "cNvPr")
        if identity is not None and identity.get("name") == name:
            matches.append(picture)
    if len(matches) != 1 or any(
        parent.tag in (P + "oleObj", P + "graphicFrame")
        for parent in matches[0].iterancestors()
    ):
        raise ValueError("Select one existing standalone slide picture")
    image = matches[0].find(P + "blipFill/" + A + "blip")
    if (
        image is None
        or image.get(R + "link")
        or any(
            n.tag.endswith("}svgBlip") for n in image.iter() if isinstance(n.tag, str)
        )
    ):
        raise ValueError("Use an embedded raster picture")
    target, kind = relationships(archive, page).get(
        image.get(R + "embed"), (None, None)
    )
    if kind != "image":
        raise ValueError("Missing slide image")
    if size is not None:
        from figure_panels import _set_box, contain

        picture = matches[0]
        transform = picture.find(P + "spPr/" + A + "xfrm")
        crop = picture.find(P + "blipFill/" + A + "srcRect")
        fill = picture.find(P + "blipFill/" + A + "stretch/" + A + "fillRect")
        if (
            transform is None
            or transform.get("rot", "0") != "0"
            or picture.getparent().tag != P + "spTree"
            or fill is None
            or fill.attrib
            or (crop is not None and crop.attrib)
            or picture.xpath(
                ".//*[@noMove='1' or @noResize='1' or @noMove='true' or @noResize='true']"
            )
        ):
            raise ValueError(
                "Fit only unlocked top-level, unrotated and uncropped pictures"
            )
        identity = picture.find(P + "nvPicPr/" + P + "cNvPr").get("id")
        if any(
            n.get("id") == identity
            for tag in ("stCxn", "endCxn")
            for n in root.iter(A + tag)
        ):
            raise ValueError("Picture has attached connectors")
        off, ext = transform.find(A + "off"), transform.find(A + "ext")
        box = [
            int(n.get(k)) for n, k in ((off, "x"), (off, "y"), (ext, "cx"), (ext, "cy"))
        ]
        placed = contain(size, box)
        if min(map(round, placed[2:])) < 1:
            raise ValueError("Invalid picture dimensions")
        _set_box(transform, placed)
        changes[page] = serialize(root)
    return target


def _private_images(archive, images, base, suffix, changes):
    """Refresh selected private raster parts while preserving inline drawing geometry."""
    from origin_package import R, relationships
    from PIL import Image

    requests = {}
    names = set(archive.namelist())
    folder = "ppt" if suffix == ".pptx" else "word"
    for entry in images:
        if suffix == ".pptx":
            if not isinstance(entry, dict) or set(entry) - {"fit"} != {
                "slide",
                "name",
                "source",
                "expected_sha256",
            }:
                raise ValueError("Select a named slide picture and pin its old SHA256")
            entry = entry.copy()
            if entry.get("fit", "contain") != "contain":
                raise ValueError("Use fit=contain or omit fit")
            entry["part"] = _picture_part(archive, entry["slide"], entry["name"])
        elif not isinstance(entry, dict) or entry.keys() != {
            "part",
            "source",
            "expected_sha256",
        }:
            raise ValueError("Each image requires part, source and expected_sha256")
        part = entry["part"]
        if (
            not isinstance(part, str)
            or not re.fullmatch(
                folder + r"/media/[^/]+\.(?:png|jpe?g)", part, re.IGNORECASE
            )
            or part not in names
            or part in requests
        ):
            raise ValueError("Supply an existing unique PNG or JPEG part")
        requests[part] = entry
    use = Counter()
    for name in names:
        if not name.endswith(".rels") or "/_rels/" not in name:
            continue
        owner = name.replace("/_rels/", "/")[:-5]
        owner_xml = None
        for rid, (part, kind) in relationships(archive, owner).items():
            if part not in requests:
                continue
            if kind != "image" or owner not in names:
                raise ValueError(f"{part}: invalid image relationship")
            if owner_xml is None:
                owner_xml = Counter(
                    value
                    for node in xml(archive.read(owner)).iter()
                    for attr, value in node.attrib.items()
                    if attr.startswith(R)
                )
            use[part] += owner_xml[rid]
    updates = {}
    for part, entry in requests.items():
        if use[part] != 1:
            raise ValueError(
                f"{part}: expected one picture reference, found {use[part]}"
            )
        original = archive.read(part)
        if sha256(original).hexdigest() != entry["expected_sha256"]:
            raise ValueError(f"{part}: source image fingerprint changed")
        path = Path(entry["source"])
        data = (base / path).read_bytes()
        fmt = "PNG" if Path(part).suffix.lower() == ".png" else "JPEG"
        with Image.open(BytesIO(original)) as old, Image.open(BytesIO(data)) as new:
            if old.format != fmt or new.format != fmt:
                raise ValueError(f"{part}: retain the original image format")
            if suffix == ".pptx" and entry.get("fit") == "contain":
                _picture_part(archive, entry["slide"], entry["name"], changes, new.size)
            elif abs(new.width * old.height / (new.height * old.width) - 1) > 0.005:
                raise ValueError(
                    f"{part}: image aspect changed. Fit it to the existing frame first."
                )
            new.verify()
        if data != original:
            updates[part] = data
    return updates


def edit_text(source, request, output=None, *, base=None):
    """Apply literal text changes and optional private picture updates without Office."""
    source = Path(source).resolve(strict=True)
    suffix = source.suffix.lower()
    if suffix not in PARTS:
        raise ValueError("Supply a DOCX or PPTX")
    if output is not None:
        output = Path(output).resolve()
        if output.suffix.lower() != suffix or output == source:
            raise ValueError("Use a new output path with the same extension")
        if output.exists():
            raise FileExistsError(output)
    images = request.get("images", []) if isinstance(request, dict) else []
    if not isinstance(images, list):
        raise ValueError("Image changes require an images list")
    if isinstance(request, dict) and not request.keys() <= {"images", "replacements"}:
        raise ValueError("Use replacements and optional images")
    rules, pattern = _rules(
        request.get("replacements", []) if isinstance(request, dict) else request
    )
    if not rules and not images:
        raise ValueError("Provide replacements or images")
    updated, parts = {}, {}
    totals = Counter({old: 0 for old, _, _ in rules.values()})
    with ZipFile(source) as archive:
        names = archive.namelist()
        if len(set(names)) != len(names):
            raise ValueError("Duplicate Office package parts")
        main = "word/document.xml" if suffix == ".docx" else "ppt/presentation.xml"
        if main not in names:
            raise ValueError("Missing main Office document part")
        for name in names:
            if pattern is None or not PARTS[suffix].fullmatch(name):
                continue
            root = xml(archive.read(name))
            counts = _edit_part(
                root, W if suffix == ".docx" else A, rules, pattern, output is not None
            )
            if counts:
                parts[name] = dict(counts)
                totals.update(counts)
                if output is not None:
                    updated[name] = serialize(root)
        for old, _, expected in rules.values():
            if expected is not None and totals[old] != expected:
                raise ValueError(
                    f"{old!r}: expected {expected} matches, found {totals[old]}"
                )
        image_updates = (
            _private_images(archive, images, Path(base or source.parent), suffix, updated) if images else {}
        )
        if output is not None:
            updated.update(image_updates)
        if updated:
            if any(name.lower().startswith("_xmlsignatures/") for name in names):
                raise ValueError("Signed document requires an unsigned working copy")
            changed_parts = sorted(updated)
            core = "docProps/core.xml"
            if core in names:
                root = core_properties(archive)
                editor = root.find(EDITOR)
                if editor is None:
                    editor = etree.SubElement(root, EDITOR)
                editor.text = username()
                updated[core] = serialize(root)
            else:
                updated.update(
                    (name, data)
                    for name, data in metadata(archive).items()
                    if name in {core, "_rels/.rels", "[Content_Types].xml"}
                )
            buffer = BytesIO()
            with ZipFile(buffer, "w") as dest:
                dest.comment = archive.comment
                for info in archive.infolist():
                    name = info.filename
                    data = updated[name] if name in updated else archive.read(info)
                    dest.writestr(copy(info), data)
                for name in sorted(updated.keys() - set(names)):
                    dest.writestr(name, updated[name])
            # Read the changed members back before publishing.
            with ZipFile(buffer) as check:
                for name, expected in updated.items():
                    if check.read(name) != expected:
                        raise ValueError(f"{name}: package verification failed")
            write(buffer.getvalue(), output, edited=False)
        elif output is not None:
            changed_parts = []
            write(source.read_bytes(), output, edited=False)
        else:
            changed_parts = []
    return {
        "replacements": dict(totals),
        "parts": parts,
        "images": sorted(image_updates),
        "changed_parts": changed_parts,
        "output": str(output) if output else None,
    }
