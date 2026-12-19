# SPDX-License-Identifier: MIT
"""Fixed print geometry, shared anchors and compact, column-aligned metrics."""

from dataclasses import dataclass
from collections import defaultdict
from math import isfinite
from chemdraw_ole import shared, add_chemdraw
from chemical_layout import common_core
from organic_routes import _text, _put, PT, MUTED
from pptx_primitives import U
from edit_native import set_semantic_metadata


def page_size(config):
    if "size" in config and "print_mm" in config:
        raise ValueError("Choose either size or print_mm")
    if "print_mm" not in config:
        return config.get("size", [800, 450])
    w, h = config["print_mm"]
    if not all(
        type(v) in (float, int) and isfinite(v) and 25.4 <= v <= 1422.4 for v in (w, h)
    ):
        raise ValueError("Print dimensions must fit PowerPoint's 1–56 inch range")
    return [v * 90 / 25.4 for v in (w, h)]


@dataclass
class Entry:
    item: dict
    options: dict
    left: float
    right: float
    up: float
    down: float
    labels: list


def _series(page):
    if "groups" in page:
        if "entries" in page:
            raise ValueError("Provide either groups or entries")
        for group in page["groups"]:
            yield {**page, **group}
    elif page.get("group_by"):
        index = defaultdict(list)
        for e in page["entries"]:
            index[e[page["group_by"]]].append(e)
        for key, entries in index.items():
            yield {**page, "heading": str(key), "entries": entries}
    else:
        yield page


def _entries(page, scheme, caption):
    from organic_synthesis import _options

    entries = page["entries"]
    if not entries:
        raise ValueError("Empty scope group")
    core = page.get("core")
    if core == "auto":
        core = (*common_core([e["smiles"] for e in entries])[:2], False)
    mode = page.get("emphasis", "core" if page.get("highlight_core") else "none")
    if mode not in ("core", "changes", "none") or (mode != "none" and not core):
        raise ValueError("Choose core or changes with a specified scaffold")
    columns = page.get("metrics", ["yield_text", "selectivity_text", "footnote"])
    if not isinstance(columns, list) or any(
        not isinstance(col, str) or not col for col in columns
    ):
        raise ValueError("Provide a list of metric field names")
    for item in entries:
        if any(not isinstance(item.get(col, ""), str) for col in columns):
            raise ValueError("Supply each metric as a string, including its unit")
        opts = _options(item, page, scheme, core)
        d = shared(item["smiles"], **opts)
        if mode != "none":
            selected = set(d.core)
            if mode == "changes":
                selected = set(range(len(d.atoms))) - selected
            opts["highlight"] = sorted(selected | set(opts["highlight"]))
            d = shared(item["smiles"], **opts)
        f = scheme.bond_pt / d.bond / PT
        cx, cy = d.width / 2, d.height / 2
        if d.core:
            cx, cy = (sum(v) / len(v) for v in zip(*(d.atoms[i] for i in d.core)))
        labels = [_text(item.get("label", item["id"]), 500, caption, True)]
        for col in columns:
            labels.append(
                _text(
                    item.get(col, ""),
                    500,
                    caption,
                    False,
                    scheme.accent if col == "yield_text" else MUTED,
                )
            )
        if any(len(label.lines) > 1 for label in labels):
            raise ValueError(
                "Use short metric strings and move detailed conditions to the group heading"
            )
        yield Entry(
            item, opts, cx * f, (d.width - cx) * f, cy * f, (d.height - cy) * f, labels
        )


def _rows(page, scheme, width, caption):
    """Measure each column separately. A tall side chain only affects its row."""
    entries = list(_entries(page, scheme, caption))
    maxcols = page.get("columns", len(entries))
    if type(maxcols) != int or maxcols < 1:
        raise ValueError("Provide positive columns")
    colw = [
        max(l.width for l in labels) for labels in zip(*(e.labels for e in entries))
    ]
    labels_width = sum(colw) + max(0, sum(w > 0 for w in colw) - 1) * 1.5
    gap = 5
    limit = min(maxcols, len(entries), int(width / max(1, labels_width)))
    for n in range(limit, 0, -1):
        columns = [entries[k::n] for k in range(n)]
        ext = [(max(e.left for e in col), max(e.right for e in col)) for col in columns]
        minw = [max(a + b, labels_width) for a, b in ext]
        if sum(minw) + (n - 1) * gap <= width:
            break
    else:
        raise ValueError(
            "Increase print width or shorten metrics. Fixed bond scale does not fit"
        )
    extra = (width - sum(minw) - (n - 1) * gap) / n
    centers = []
    x = 0
    for (a, b), m in zip(ext, minw):
        cw = m + extra
        centers.append((x + cw / 2, x + (cw + a - b) / 2))
        x += cw + gap
    for i in range(0, len(entries), n):
        row = entries[i : i + n]
        up = max(e.up for e in row)
        down = max(e.down for e in row)
        h = up + down + caption * 1.4 / PT + 5
        yield h, up, down, row, centers, colw, labels_width


def render_plate(canvas, page, scheme):
    from organic_synthesis import _next

    w, h = canvas.presentation.slide_width / U, canvas.presentation.slide_height / U
    margin = 10
    width = w - 2 * margin
    caption = page.get("caption_pt", 6.5)
    title = _text(page.get("title", ""), width - 46, 8.5, True)
    note = _text(page.get("note", ""), width, 6, False, MUTED)
    if note.width > width or title.width > width - 46:
        raise ValueError("Long unbreakable plate title or footnote")
    bottom = h - margin - note.height - 3
    start = margin + title.height + 4
    pages = [[]]
    used = start
    ids = set()
    for group in _series(page):
        label = _text(group.get("heading", ""), width, 7.5, True, scheme.accent)
        if label.width > width:
            raise ValueError("Group heading exceeds plate width")
        rows = list(_rows(group, scheme, width, caption))
        for i, row in enumerate(rows):
            show = i == 0
            heading = label.height + 3 if label.lines else 0
            if used + row[0] + show * heading > bottom:
                if pages[-1]:
                    pages.append([])
                used = start
                show = True
            if show:
                used += heading
            if used + row[0] > bottom:
                raise ValueError("A row does not fit the print height")
            pages[-1].append((label if show else None, used, row))
            used += row[0] + 3
    if not pages[0]:
        raise ValueError("Provide at least one group")
    for idx, plan in enumerate(pages):
        if idx:
            _next(canvas)
        _put(canvas, "Title", title, margin, margin, True)
        if len(pages) > 1:
            _put(
                canvas,
                "Page",
                _text(f"{idx + 1} / {len(pages)}", 42, 6.5),
                w - 32,
                margin,
            )
        _put(canvas, "Note", note, margin, h - margin - note.height, True)
        for k, (section, top, row) in enumerate(plan):
            if section and section.lines:
                _put(
                    canvas,
                    f"Section {k + 1}",
                    section,
                    margin,
                    top - section.height - 3,
                    True,
                )
            _, up, down, entries, centers, colw, label_width = row
            for entry, (cx, anchor) in zip(entries, centers):
                item = entry.item
                key = item["id"]
                if not isinstance(key, str) or not key or key in ids:
                    raise ValueError("Unique compound IDs required")
                ids.add(key)
                name = "Compound " + key
                x, y = margin + anchor - entry.left, top + up - entry.up
                box = x, y, entry.left + entry.right, entry.up + entry.down
                shape = add_chemdraw(
                    canvas.slide,
                    name,
                    item["smiles"],
                    tuple(t * PT for t in box),
                    **entry.options,
                )
                set_semantic_metadata(
                    shape,
                    {
                        "role": "scope compound",
                        "id": key,
                        "core": list(shared(item["smiles"], **entry.options).core),
                    },
                )
                left = margin + cx - label_width / 2
                for j, (block, span) in enumerate(zip(entry.labels, colw)):
                    if span > 0:
                        _put(
                            canvas,
                            f"{name} / metric {j}",
                            block,
                            left + span / 2,
                            top + up + down + 2,
                        )
                        left += span + 1.5
