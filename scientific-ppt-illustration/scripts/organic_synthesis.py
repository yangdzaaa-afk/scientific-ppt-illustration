# SPDX-License-Identifier: MIT
"""Compose editable chemistry figures. All reaction claims are caller supplied."""

from dataclasses import replace
from math import ceil
from pathlib import Path

from chemdraw_ole import STYLES, add_chemdraw, shared
from organic_routes import MUTED, PT, _put, _text, highlight_scheme, render_routes
from pptx_primitives import Canvas, U


def _next(canvas):
    prs = canvas.presentation
    canvas.slide = prs.slides.add_slide(prs.slide_layouts[6])


def _header(canvas, page, number, total):
    w, h = canvas.presentation.slide_width / U, canvas.presentation.slide_height / U
    title = _text(page["title"], w - 116, 18, True)
    note = _text(page.get("note", ""), w - 56, 9, False, MUTED)
    if title.width > w - 116 or note.width > w - 56:
        raise ValueError("Header or note too wide")
    if number:
        _put(canvas, "Title", title, 28, 18, True)
        _put(canvas, "Note", note, 28, h - 17 - note.height, True)
        if total > 1:
            _put(
                canvas,
                "Page",
                _text(f"{number} / {total}", 62, 9, False, MUTED),
                w - 54,
                22,
            )
    return 28, 30 + title.height, w - 56, h - 60 - title.height - note.height


def _options(item, page, scheme, core):
    return {
        "scheme": highlight_scheme(item, page, scheme),
        "core": core,
        "hydrogens": item.get("hydrogens", ()),
        "circled": item.get("circled", ()),
        "near": item.get("near", ()),
        "square_planar": item.get("square_planar", ()),
        "rotation": item.get("rotation", page.get("rotation", 0)),
        "layout": item.get("layout", page.get("layout", "auto")),
        "abbreviations": item.get("abbreviations", page.get("abbreviations", ())),
        "highlight": item.get("highlight", ()),
    }


def render_scope(canvas, page, scheme):
    """Align the same atoms, not bounding boxes. Use asymmetric ink envelopes."""
    from chemical_layout import common_core

    entries = page["entries"]
    if not entries or len({e["id"] for e in entries}) != len(entries):
        raise ValueError("Provide a nonempty series with unique IDs")
    core = page.get("core")
    if core == "auto":
        core = (*common_core([e["smiles"] for e in entries])[:2], False)
    rows = []
    left = right = above = below = 0
    for item in entries:
        options = _options(item, page, scheme, core)
        if page.get("highlight_core"):
            if not core:
                raise ValueError("highlight_core needs a scaffold")
            indices = shared(item["smiles"], **options).core
            options["highlight"] = sorted(set(indices) | set(options["highlight"]))
        d = shared(item["smiles"], **options)
        factor = scheme.bond_pt / d.bond / PT
        cx, cy = d.width / 2, d.height / 2
        if d.core:
            cx, cy = (
                sum(axis) / len(axis) for axis in zip(*(d.atoms[i] for i in d.core))
            )
        x, y, w, h = cx * factor, cy * factor, d.width * factor, d.height * factor
        left, right, above, below = (
            max(left, x),
            max(right, w - x),
            max(above, y),
            max(below, h - y),
        )
        rows.append((item, options, x, y, w, h))
    ox, oy, width, height = _header(canvas, page, 0, 0)
    requested = page.get("columns", len(rows))
    if type(requested) != int or requested < 1:
        raise ValueError("columns must be a positive integer")
    for cols in range(
        min(requested, len(rows), int(width / (left + right + 12))), 0, -1
    ):
        cw = width / cols
        labels = []
        for item, *_ in rows:
            legend = _text(item.get("label", item["id"]), cw - 9, 10, True)
            metrics = "   ".join(
                item[k]
                for k in ("yield_text", "selectivity_text", "footnote")
                if item.get(k)
            )
            extra = _text(metrics, cw - 9, 9, False, scheme.accent)
            labels.append((legend, extra))
        if max(b.width for pair in labels for b in pair) <= cw - 9:
            break
    else:
        raise ValueError(
            "Structure or label too wide at this scale. Increase page width or reduce bond_pt"
        )
    label_h = max(b.height for b, _ in labels)
    metric_h = max(b.height for _, b in labels)
    rh = above + below + label_h + metric_h + 8
    nr = int((height + 9) / (rh + 9))
    if nr < 1:
        raise ValueError("Increase slide height to fit one row at this scale")
    pages = ceil(len(rows) / (nr * cols))
    # Balance rows across continuations, avoiding a final orphan row.
    nr = ceil(len(rows) / (pages * cols))
    count = nr * cols
    for k in range(pages):
        if k:
            _next(canvas)
        _header(canvas, page, k + 1, pages)
        chunk = rows[k * count : (k + 1) * count]
        used = ceil(len(chunk) / cols)
        pitch = height / used
        for seq, (item, options, x, y, w, h) in enumerate(chunk):
            row, col = divmod(seq, cols)
            n = min(cols, len(chunk) - row * cols)
            cx = ox + width / 2 + (col - (n - 1) / 2) * cw
            top = oy + pitch * (row + 0.5) - rh / 2
            box = cx + (left - right) / 2 - x, top + above - y, w, h
            name = "Compound " + item["id"]
            add_chemdraw(
                canvas.slide,
                name,
                item["smiles"],
                tuple(t * PT for t in box),
                **options,
            )
            legend, extra = labels[k * count + seq]
            baseline = top + above + below + 6
            _put(canvas, name + " / caption", legend, cx, baseline)
            _put(canvas, name + " / data", extra, cx, baseline + label_h)


def build(config, output, *, root=Path(".")):
    output = Path(output)
    if output.suffix.lower() != ".pptx" or not config["pages"]:
        raise ValueError("Specify pages and a new .pptx file")
    if "print_mm" in config:
        from organic_print import page_size

        size = page_size(config)
    else:
        size = config.get("size", [800, 450])
    colors = {}
    if "semantic_palette" in config:
        from semantic_palette import palette_colors

        source = config["semantic_palette"]
        colors = palette_colors(Path(root) / source if isinstance(source, str) else source)
    canvas = Canvas(*size, portable=True)
    for index, page in enumerate(config["pages"]):
        if index:
            _next(canvas)
        name = page.get("style", config.get("style", "journal"))
        if name not in STYLES:
            raise ValueError(f"Unknown style. Use {list(STYLES)}")
        scheme = replace(
            STYLES[name], **{**config.get("settings", {}), **page.get("settings", {})}
        )
        kind = page["kind"]
        if kind in ("cycle", "route", "network", "mechanism", "panels"):
            from organic_electrons import resolve_page
            from organic_links import node_overlay

            page = resolve_page(page, config.get("electron_style", "compact"))
        page = dict(page, _palette_colors=colors)
        if kind == "plate":
            from organic_print import render_plate

            render_plate(canvas, page, scheme)
        elif kind == "scope":
            render_scope(canvas, page, scheme)
        elif kind in ("route", "cycle", "network"):
            render_routes(canvas, page, scheme, node_overlay=node_overlay)
        elif kind == "panels":
            panels = page["panels"]
            if not panels:
                raise ValueError("Provide at least one route or cycle")
            height = canvas.presentation.slide_height / U / len(panels)
            for i, panel in enumerate(panels):
                first = len(canvas.slide.shapes)
                local = STYLES[panel["style"]] if "style" in panel else scheme
                scale = replace(local, **panel.get("settings", {}))
                render_routes(
                    canvas,
                    dict(panel, _palette_colors=colors),
                    scale,
                    band=(i * height, height),
                    node_overlay=node_overlay,
                )
                for shape in list(canvas.slide.shapes)[first:]:
                    shape.name = f"Panel {i + 1} / " + shape.name
        elif kind == "biomolecules":
            from organic_biomolecules import render_biomolecules

            render_biomolecules(canvas, page, scheme)
        elif kind == "projections":
            from organic_projections import render_projections

            render_projections(canvas, page, scheme)
        elif kind == "mechanism":
            from organic_arrows import render_mechanism

            render_mechanism(canvas, page, scheme)
        else:
            raise ValueError(f"Unknown organic page {kind}")
    output.parent.mkdir(exist_ok=True, parents=True)
    canvas.save(output)
    slides = canvas.presentation.slides
    return {
        "slides": len(slides),
        "molecules": sum(len(s._element.xpath(".//p:oleObj")) for s in slides),
    }
