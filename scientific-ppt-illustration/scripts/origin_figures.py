# SPDX-License-Identifier: MIT
"""Build, inspect and patch editable Origin panels in publication decks."""

import argparse
import ctypes
import json
import math
import os
import re
import time
from pathlib import Path
from statistics import median

from origin_layout import geometry, place, plan, resolve
from origin_package import digest, replace, scan
from origin_profiles import paging, prepare_profiles, shared_style

PT = 72 / 25.4


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def dump(path, obj):
    Path(path).write_text(
        json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8"
    )


def apply_template(config, preset):
    """Infer the fallback from input type and intended use, never a filename or figure ID."""
    from copy import deepcopy

    cfg = deepcopy(config)
    spec = read(Path(__file__).resolve().parents[1] / "assets" / "origin-layout.json")
    preset = (
        dict(preset)
        if "preset" in cfg
        else {k: v for k, v in preset.items() if k != "colors"}
    )
    style = dict(preset.get("style", {}))
    metrics = spec["origin"].copy()
    for key, field in (
        ("tick_pt", "tickLabelPt"),
        ("title_pt", "axisTitlePt"),
        ("axis_pt", "axisThicknessPt"),
        ("line_pt", "lineWidthPt"),
        ("font", "fontFace"),
        ("colorbar_pt", "colorbarPt"),
    ):
        if "preset" in cfg and field in style:
            metrics[key] = style[field]
        style[field] = metrics[key]
    # Also cover raw panels mixed with existing OPJU or images.
    preset["style"] = style
    purpose = cfg.get("purpose", "auto")
    if purpose not in ("auto", "paper", "si", "presentation"):
        raise ValueError("purpose must be auto, paper, si or presentation")
    base = spec["figure"]
    for sheet in cfg["figures"]:
        panels = sheet["panels"]
        raw = all(
            "image" not in p
            and not p.get("template")
            and Path(p.get("source", "")).suffix.lower()
            in {".xlsx", ".csv", ".tsv", ".txt"}
            for p in panels
        )
        explicit = {}
        for field in ("project", "profile", "journal", "request"):
            for layer in (cfg, sheet):
                explicit.update(
                    {k: v for k, v in layer.get(field, {}).items() if v is not None}
                )
        geometry_keys = {"aspect", "frame_width", "frame_height"}
        canvas = explicit.get("page")
        wide = (
            purpose == "auto"
            and canvas
            and len(canvas) == 2
            and canvas[1] > 0
            and math.isclose(canvas[0] / canvas[1], 16 / 9, rel_tol=0.002)
        )
        if purpose == "presentation" or wide:
            sheet["projection"] = True
            layout = spec["presentation"].copy()
            if not raw:
                # A slide's label defaults must not re-font existing Origin pages.
                layout.pop("font", None)
            if "tick_pt" not in explicit:
                layout["min_tick_pt"] = 14
            if raw and not geometry_keys.intersection(explicit):
                layout["aspect"] = base["frame_width"] / base["frame_height"]
            if "width" in explicit or "height" in explicit:
                layout.pop("margin")
        elif raw:
            sheet["size_to_content"] = True
            layout = base.copy()
            units = sum(p.get("span", 1) for p in panels)
            suggested = min(spec["preferred_columns"], units)
            if len(panels) == units == 4 and suggested == 3:
                suggested = 2
            inherited = cfg.get("layout_defaults", {}) | sheet.get(
                "layout_defaults", {}
            )
            if explicit.get("width") and "columns" not in explicit:
                # Narrow publications can take fewer columns without shrinking text.
                suggested = min(
                    suggested,
                    max(
                        1,
                        int(
                            explicit["width"]
                            / (base["frame_width"] + spec["column_gap"])
                        ),
                    ),
                )
            layout["columns"] = max(suggested, max(p.get("span", 1) for p in panels))
            cols = explicit.get("columns", inherited.get("columns", layout["columns"]))
            if "gap" not in explicit and type(cols) is int and cols > 1:
                layout["column_gaps"] = [spec["column_gap"]] * (cols - 1)
            if "row_gap" in explicit:
                layout.pop("row_pitch")
            if "aspect" in explicit:
                layout.pop("frame_width")
                if "frame_width" in explicit:
                    layout.pop("frame_height")
        else:
            # Respect source dimensions, user templates and microscopy.
            continue
        if raw:
            layout.update(metrics)
        layout["labels"] = len(panels) > 1
        sheet["layout_defaults"] = (
            {k: v for k, v in layout.items() if k not in explicit}
            | cfg.get("layout_defaults", {})
            | sheet.get("layout_defaults", {})
        )
    # A style preset can provide type metrics without assigning the same colors to every plot.
    return cfg, preset


def content_page(panels, opts):
    """Size an unconstrained canvas around the actual graph margins and labels."""
    from origin_layout import pack

    cols = opts["columns"]
    rows = pack(panels, cols)
    fw = opts.get("frame_width") or opts["frame_height"] * opts["aspect"]
    fh = opts.get("frame_height") or fw / opts["aspect"]
    label = opts["label_pt"] / PT if opts.get("labels", True) else 0
    dx, dy = opts["label_offset"]
    left = right = top = bottom = 0
    for p in panels:
        l, t, r, b = p["frame"]
        sw, sh = p["size"]
        scale = fh / (b - t)
        left = max(left, l * scale)
        right = max(right, (sw - r) * scale)
        top = max(top, t * scale)
        bottom = max(bottom, (sh - b) * scale)
    if label:
        left = max(left, label * 0.45 - dx)
        top = max(top, label * 0.7 - dy)
    clear = opts["clearance"]
    gaps = opts.get("column_gaps", [opts.get("gap", clear)] * (cols - 1))
    width = fw * cols + left + right + sum(max(g, left + right + clear) for g in gaps)
    pitch = max(
        opts.get("row_pitch", 0), fh + top + bottom + opts.get("row_gap", clear)
    )
    height = fh + top + bottom + (len(rows) - 1) * pitch
    pad = 2 * (opts.get("margin", 0) + clear)
    page = [opts.get("width", width) + pad, opts.get("height", height) + pad]
    if opts.get("compact"):
        from origin_layout import compact_page

        return compact_page(panels, opts, page)
    return page


def options(config, page, panels):
    # Prefer observed source sizes. Without physical constraints, derive a working
    # canvas from the actual graph pages. Never assume a paper or journal size.
    units = sum(i.get("span", 1) for i in panels)
    cols = math.ceil(math.sqrt(units))
    settings = {}
    for key in ("project", "profile", "journal", "request"):
        settings[key] = config.get(key, {}) | page.get(key, {})
    settings["layout_defaults"] = page.get("layout_defaults", {})
    chosen, _ = resolve(settings)
    if "page" in chosen:
        return resolve(settings)
    if page.get("size_to_content"):
        return resolve(settings, {"page": content_page(panels, chosen)})
    cols = chosen.get("columns", cols)
    sizes = [
        [i["layer_mm"][1] * s / (i["frame"][3] - i["frame"][1]) for s in i["size"]]
        for i in panels
    ]
    width = median(p[0] for p in sizes) * cols
    height = median(p[1] for p in sizes) * math.ceil(units / cols)
    inset = 2 * chosen.get("margin", 0)
    if "frame_width" in chosen or "frame_height" in chosen:
        ratio = chosen.get("aspect", median(geometry(p)[0] for p in panels))
        fw = chosen.get("frame_width", chosen.get("frame_height", 0) * ratio)
        fh = chosen.get("frame_height", fw / ratio)
        width = max(width, fw * cols * 1.6)
        height = max(height, fh * len(panels) * 1.6)
    if "width" in chosen:
        if "frame_height" not in chosen and "frame_width" not in chosen:
            height *= chosen["width"] / width
        width = chosen["width"]
    return resolve(
        settings, {"page": [width + inset, chosen.get("height", height) + inset]}
    )


def fit_template(sheet):
    """Relax inherited dimensions only when real labels or a higher priority limit require it."""
    opts = sheet["options"]
    source = sheet["decision_sources"]
    if not sheet.get("layout_defaults"):
        return
    for fields in (("column_gaps", "row_pitch"), ("frame_width", "frame_height")):
        try:
            plan(sheet["panels"], opts)
            return
        except ValueError as exc:
            if not str(exc).startswith("No fit."):
                raise
        for key in fields:
            if source.get(key) == "layout_defaults":
                sheet.setdefault("relaxed_defaults", {})[key] = opts.pop(key)
                source.pop(key)
    plan(sheet["panels"], opts)


def redraw(op, items, settings):
    from origin_native import measure, reframe, reopen, verify_points, verify_table

    # Fit again after a changed native aspect, including ink from labels/colorbars.
    for attempt in range(5):
        result = plan(items, settings)
        changed = False
        for item in items:
            key = item["id"]
            frame = result["frames"][key]
            ratio = frame[2] / frame[3]
            if abs(geometry(item)[0] / ratio - 1) <= 0.0008:
                continue
            if "image" in item:
                continue
            if item.get("kind") == "ternary":
                from origin_specialty import fit_frame

                fit_frame(item, ratio)
                changed = True
                continue
            if "embedded_panel" in item:
                raise ValueError(
                    f"{key}: preserve the source aspect or edit a separate OPJU"
                )
            if attempt == 4:
                raise ValueError(f"{key}: layout did not converge")
            path = item["_project"]
            g = reopen(op, path, item["graph"])
            reframe(op, g, ratio)
            if item.get("drawing", {}).get("equal_units"):
                from origin_layers import equalize

                equalize(op, g[0], item["drawing"])
            if "legend_check" in item:
                from origin_legend import arrange

                arrange(op, g, item, path.parent)
            if not op.save(str(path)):
                raise ValueError("Origin reframe save failed")
            g = reopen(op, path, item["graph"])
            item.update(
                measure(op, g, item["_png"], item.get("layer", 0), item.get("drawing"))
            )
            if item.get("source_points"):
                verify_points(op, g, item)
            if "numbers_sha256" in item["check"]:
                verify_table(op, item["_source"], item)
            changed = True
        if not changed:
            return result


def transfer(graph, slide, item, state):
    seq = ctypes.windll.user32.GetClipboardSequenceNumber
    for _ in range(3):
        before = seq()
        if state[0] is not None and state[0] != before:
            raise RuntimeError("Clipboard changed outside this build")
        graph.copy_page("OLE", ratio=100)
        time.sleep(0.32)
        if seq() == before:
            continue
        state[0] = seq()
        shape = slide.Shapes.PasteSpecial(10).Item(1)
        if shape.Type != 7 or "Origin" not in shape.OLEFormat.ProgID:
            raise ValueError("Origin embedding failed")
        w, h = item["size"]
        if abs(shape.Width / shape.Height * h / w - 1) < 0.005:
            return shape
        shape.Delete()
    raise RuntimeError("No matching Origin graph on clipboard")


def open_clipboard(cb):
    # PowerPoint may keep the clipboard locked briefly after closing a deck.
    for i in range(8):
        try:
            cb.OpenClipboard()
            return
        except cb.error:
            if i == 7:
                raise
            time.sleep(0.04 * (i + 1))


def clipboard_snapshot():
    # Eagerly copy common by-value formats. An IDataObject proxy can point back
    # to the current clipboard and recurse on OleFlushClipboard.
    import win32clipboard as cb

    formats = [cb.CF_UNICODETEXT, cb.CF_DIB] + [
        cb.RegisterClipboardFormat(n)
        for n in ("HTML Format", "Rich Text Format", "PNG")
    ]
    open_clipboard(cb)
    try:
        return {
            fmt: cb.GetClipboardData(fmt)
            for fmt in formats
            if cb.IsClipboardFormatAvailable(fmt)
        }
    finally:
        cb.CloseClipboard()


def restore(snapshot, sequence):
    import win32clipboard as cb

    if not snapshot:
        return
    try:
        open_clipboard(cb)
        try:
            if ctypes.windll.user32.GetClipboardSequenceNumber() == sequence:
                cb.EmptyClipboard()
                for fmt, value in snapshot.items():
                    try:
                        cb.SetClipboardData(fmt, value)
                    except cb.error as exc:
                        print(
                            f"Warning: clipboard format {fmt} could not be restored: {exc}"
                        )
        finally:
            cb.CloseClipboard()
    except cb.error:
        print("Warning: could not restore clipboard")


def publish(op, folder, sheets):
    import win32com.client as wc
    from origin_native import reopen

    app = wc.Dispatch("PowerPoint.Application")
    pages = [p["options"]["page"] for p in sheets]
    if any(p != pages[0] for p in pages):
        raise ValueError("PowerPoint needs a common page size. Build separate decks.")
    doc = app.Presentations.Add(False)
    path = folder / "figures.pptx"
    seq = ctypes.windll.user32.GetClipboardSequenceNumber
    original = seq()
    state = [original]
    clip = {}
    try:
        clip = clipboard_snapshot()
        doc.PageSetup.SlideWidth, doc.PageSetup.SlideHeight = [x * PT for x in pages[0]]
        for i, sheet in enumerate(sheets, 1):
            slide = doc.Slides.Add(i, 12)
            opts = sheet["options"]
            tops = {}
            for item in sheet["panels"]:
                _, y, _, h = sheet["layout"]["frames"][item["id"]]
                tops[y] = min(tops.get(y, y), y - geometry(item)[1][1] * h)
            for j, item in enumerate(sheet["panels"]):
                key = item["id"]
                frame = sheet["layout"]["frames"][key]
                x, y, w, h = frame
                if "image" in item:
                    # Explicit microscopy or supplied artwork. No generated graph substitutes.
                    iw, ih = item["size"]
                    ratio = min(w / iw, h / ih)
                    box = [
                        x + (w - iw * ratio) / 2,
                        y + (h - ih * ratio) / 2,
                        iw * ratio,
                        ih * ratio,
                    ]
                    shape = slide.Shapes.AddPicture(
                        str(item["_source"]), False, True, *[a * PT for a in box]
                    )
                else:
                    g = reopen(op, item["_project"], item["graph"])
                    shape = transfer(g, slide, item, state)
                    box = place(item, frame)
                    shape.LockAspectRatio = -1
                    shape.Height = box[3] * PT
                    shape.Left, shape.Top = box[0] * PT, box[1] * PT
                    actual = shape.Width / PT
                    if abs(actual - box[2]) > 0.005 * box[2]:
                        raise ValueError(f"{key}: wrong pasted width")
                shape.Name = key
                item["page_box_mm"] = box
                if opts.get("labels", True):
                    font = opts.get("label_pt", 9)
                    text = item.get("label", chr(97 + j) if j < 26 else str(j + 1))
                    y0 = tops[y]
                    tag = slide.Shapes.AddTextbox(
                        1, x * PT, y0 * PT - font * 1.4, w * PT, font * 1.4
                    )
                    tag.Name = key + "_label"
                    tf = tag.TextFrame
                    tf.AutoSize = 0
                    tf.MarginLeft = tf.MarginRight = tf.MarginTop = tf.MarginBottom = 0
                    tf.TextRange.Text = text
                    tf.TextRange.Font.Name = opts.get("font", "Arial")
                    tf.TextRange.Font.Size = font
                    tf.TextRange.Font.Bold = -1
                    if "label_offset" in opts:
                        dx, dy = opts["label_offset"]
                        tag.Width = max(font, tf.TextRange.BoundWidth + 1)
                        tag.Left = (x + dx) * PT - tag.Width / 2
                        tag.Top = (y + dy) * PT - tag.Height / 2
                        tf.TextRange.ParagraphFormat.Alignment = 2
                        tf.VerticalAnchor = 3
                    if (
                        tf.TextRange.BoundWidth > w * PT
                        or tf.TextRange.BoundHeight > font * 1.45
                    ):
                        raise ValueError(f"{key}: label overflows reserved area")
        doc.SaveAs(str(path), 24)
    finally:
        doc.Saved = True
        doc.Close()
        if state[0] != original:
            restore(clip, state[0])
    from office_output import write
    from origin_package import isolate_previews, repair_preview_ids
    from tempfile import TemporaryDirectory

    # Only this freshly assembled deck is new. Revisions preserve their original author.
    with TemporaryDirectory(dir=folder) as tmp:
        initial = Path(tmp) / path.name
        write(path.read_bytes(), initial, new=True)
        initial.replace(path)
    repair_preview_ids(path)
    isolate_previews(path)
    # Keep the authoritative OLE/preview pair exactly as stored in the source deck.
    bound = {}
    for i, sheet in enumerate(sheets, 1):
        for p in sheet["panels"]:
            if "embedded_panel" in p:
                bound.setdefault(p["_source"], {})[f"{i}/{p['id']}"] = p[
                    "embedded_panel"
                ]
    if bound:
        with TemporaryDirectory(dir=folder) as d:
            for src, pairs in bound.items():
                candidate = Path(d) / "bound.pptx"
                replace(path, src, pairs, candidate, reuse_source=True)
                candidate.replace(path)
    rows = scan(path)
    expected = {
        f"{i}/{p['id']}"
        for i, s in enumerate(sheets, 1)
        for p in s["panels"]
        if "image" not in p
    }
    if set(rows) != expected:
        raise ValueError("Embedded panel mismatch")
    fresh = app.Presentations.Open(str(path), True, False, False)
    try:
        for i, sheet in enumerate(sheets, 1):
            slide = fresh.Slides(i)
            slide.Export(str(folder / f"page-{i}.png"), "PNG", 2200)
            from delivery_check import generated_png

            generated_png(folder / f"page-{i}.png")
            for item in sheet["panels"]:
                key = item["id"]
                if "image" not in item:
                    if slide.Shapes(key).Type != 7:
                        raise ValueError("Lost editable object")
                    item["embedded"] = rows[f"{i}/{key}"]
                    if (
                        "embedded_panel" in item
                        and item["embedded"]["contents_sha256"]
                        != item["check"]["contents_sha256"]
                    ):
                        raise ValueError("Authoritative OLE mismatch")
    finally:
        fresh.Close()


def check_render(sheet, preview):
    import numpy as np
    from PIL import Image

    with Image.open(preview) as im:
        mask = np.asarray(im.convert("RGB")).min(axis=2) < 228
    ph, pw = mask.shape
    w, h = sheet["options"]["page"]
    for item in sheet["panels"]:
        if "image" in item:
            continue
        x, y, a, b = sheet["layout"]["frames"][item["id"]]
        l, t, r, d = [
            round(z)
            for z in (x * pw / w, y * ph / h, (x + a) * pw / w, (y + b) * ph / h)
        ]

        # Record missing edges (including intentional open axes), never claim a pass.
        def edge(plane, start, end, col):
            band = plane[start + 3 : end - 3, max(0, col - 3) : col + 4]
            return bool(band.size and band.mean(axis=0).max() > 0.65)

        item["edges_ltrb"] = [
            edge(mask, t, d, l),
            edge(mask.T, l, r, t),
            edge(mask, t, d, r),
            edge(mask.T, l, r, d),
        ]
        if not mask[t:d, l:r].any():
            raise ValueError(f"Blank plot {item['id']}")


def build(config, folder, purpose=None):
    from origin_native import measure, prepare
    from origin_session import origin_session
    from PIL import Image

    config, folder = Path(config).resolve(), Path(folder).resolve()
    if config.suffix.lower() in {".csv", ".tsv", ".txt", ".xlsx"}:
        cfg = {"figures": [{"panels": [{"id": "panel1", "source": config.name}]}]}
    else:
        cfg = read(config)
    if purpose:
        cfg["purpose"] = purpose
    if "learn_from" in cfg:
        from paper_scope import apply, learn

        sample = config.parent / cfg["learn_from"]
        if sample.suffix.lower() == ".pptx":
            profile = learn([sample])
            cfg = apply(cfg, profile)
        elif sample.suffix.lower() == ".pdf":
            from paper_pdf_style import apply_to_request

            cfg = apply_to_request(cfg, sample)
        else:
            profile = read(sample)
            cfg = apply(cfg, profile)
    sheets = cfg["figures"]
    if not sheets or not all(s["panels"] for s in sheets):
        raise ValueError("No panels")
    preset = config.parent / cfg.get(
        "preset", Path.home() / ".codex/chart-presets/electrodesk.json"
    )
    defaults = read(preset) if preset.is_file() else {}
    if "preset" in cfg and not defaults:
        raise ValueError("Missing preset")
    native_only = folder.suffix.lower() == ".opju"
    devices = {}
    if cfg.get("font_devices"):
        if native_only:
            raise ValueError(
                "font_devices requires a PPTX build with rendered previews"
            )
        from device_fonts import load_devices

        devices = load_devices(cfg["font_devices"], config.parent)
    if native_only:
        if folder.exists():
            raise FileExistsError(folder)
        if len(sheets) != 1 or len(sheets[0]["panels"]) != 1:
            raise ValueError("A single OPJU target needs exactly one data panel")
    else:
        folder.mkdir(parents=True, exist_ok=False)
    if "style_source" in cfg:
        from origin_style import load_profile

        inherited = load_profile(read(config.parent / cfg["style_source"]))
        cfg["profile"] = inherited | cfg.get("profile", {})
    cfg, defaults = apply_template(cfg, defaults)
    if cfg.get("learned_pdf_style"):
        from origin_publication import ppt_type, targets

        inferred, family = ppt_type(
            [
                p
                for sheet in cfg["figures"]
                for p in sheet["panels"]
                if p.get("native_style")
            ]
        )
        if family:
            cfg.setdefault("profile", {}).setdefault("font", family)
        for sheet in cfg["figures"]:
            for item in sheet["panels"]:
                item["print_targets"] = targets(cfg, sheet, item) | inferred
    registry = prepare_profiles(cfg, defaults)
    if not native_only:
        dump(folder / "request.json", cfg)
    sheets = cfg["figures"]
    project_dir = folder / "projects"
    if not native_only:
        project_dir.mkdir()
    embedded_sources = {}
    source_hashes = {}
    measured = {}
    all_ids = set()
    with origin_session() as op:
        for sheet in sheets:
            items = sheet["panels"]
            opts, _ = resolve(
                {
                    k: cfg.get(k, {}) | sheet.get(k, {})
                    for k in (
                        "layout_defaults",
                        "project",
                        "profile",
                        "journal",
                        "request",
                    )
                }
            )
            for item in items:
                key = item["id"]
                if not re.fullmatch(r"[\w-]{1,80}", key) or key.lower() in all_ids:
                    raise ValueError("Provide unique short panel IDs")
                all_ids.add(key.lower())
                src = (
                    config.parent / item.get("image", item.get("source", ""))
                ).resolve()
                item["_source"] = src
                if src not in source_hashes:
                    source_hashes[src] = digest(src.read_bytes())
                item["source_sha256"] = source_hashes[src]
                if native_only:
                    from tempfile import TemporaryDirectory

                    if "image" in item or src.suffix.lower() in (".opj", ".opju"):
                        raise ValueError("Single OPJU output requires raw data")
                    folder.parent.mkdir(parents=True, exist_ok=True)
                    with TemporaryDirectory(dir=folder.parent) as d:
                        project = Path(d) / folder.name
                        appearance = opts | (
                            {"colors": item["colors"]} if "colors" in item else {}
                        )
                        prepare(
                            op,
                            item,
                            src,
                            project,
                            appearance,
                            defaults,
                            native_only=True,
                        )
                        op.new()
                        if digest(src.read_bytes()) != item["source_sha256"]:
                            raise ValueError("Source changed during build")
                        from delivery_check import require

                        require(project)
                        data = project.read_bytes()
                        with folder.open("xb") as output:
                            output.write(data)
                    return
                if "image" in item:
                    with Image.open(src) as im:
                        w, h = im.size
                    item.update(
                        size=[w, h],
                        frame=[0, 0, w, h],
                        ink=[0, 0, w, h],
                        layer_mm=[w * 25.4 / 300, h * 25.4 / 300],
                    )
                    continue
                project = project_dir / f"panel_{key}.opju"
                item["_project"], item["_png"] = project, project.with_suffix(".png")
                appearance = opts | (
                    {"colors": item["colors"]} if "colors" in item else {}
                )
                if "embedded_panel" in item:
                    from zipfile import ZipFile

                    from origin_native import reopen
                    from origin_package import contents

                    if src.suffix.lower() != ".pptx" or set(appearance).intersection(
                        {
                            "colors",
                            "title_pt",
                            "tick_pt",
                            "colorbar_pt",
                            "line_pt",
                            "axis_pt",
                            "font",
                        }
                    ):
                        raise ValueError(
                            "Reuse an embedded panel as-is, revise its source separately"
                        )
                    if src not in embedded_sources:
                        embedded_sources[src] = scan(src)
                    source_row = embedded_sources[src][item["embedded_panel"]]
                    if (
                        item.get("pin", source_row["contents_sha256"])
                        != source_row["contents_sha256"]
                    ):
                        raise ValueError(f"{key}: authoritative graph changed")
                    with ZipFile(src) as z:
                        project.write_bytes(contents(z.read(source_row["ole"])))
                    item["check"] = {
                        "status": "embedded source",
                        "contents_sha256": source_row["contents_sha256"],
                    }
                    token = (source_row["contents_sha256"], item.get("layer", 0))
                    if token in measured:
                        import shutil
                        from copy import deepcopy

                        prior, metrics = measured[token]
                        shutil.copyfile(prior, item["_png"])
                        item.update(deepcopy(metrics))
                        continue
                    g = reopen(op, project, None)
                else:
                    g, item["check"] = prepare(
                        op, item, src, project, appearance, defaults
                    )
                    if item.get("print_targets"):
                        from origin_publication import apply

                        apply(op, g, item, opts.get("frame_height", 35.65))
                metrics = measure(
                    op, g, item["_png"], item.get("layer", 0), item.get("drawing")
                )
                if "embedded_panel" in item:
                    measured[token] = item["_png"], metrics
                item.update(metrics)
            sheet["options"], sheet["decision_sources"] = options(cfg, sheet, items)
            if any(item.get("print_targets") for item in items):
                from origin_publication import record

                frame_height = sheet["options"].get("frame_height")
                if not frame_height:
                    frame_height = plan(items, sheet["options"])["layer_height"]
                for item in items:
                    if item.get("print_targets"):
                        record(item, frame_height)
        if all(sheet["decision_sources"]["page"] == "measured" for sheet in sheets):
            common = list(
                map(max, zip(*(sheet["options"]["page"] for sheet in sheets)))
            )
            for sheet in sheets:
                sheet["options"]["page"] = common
        sheets = paging(cfg, sheets)
        for sheet in sheets:
            fit_template(sheet)
        if cfg.get("consistent_style"):
            height = min(
                plan(s["panels"], s["options"])["layer_height"] for s in sheets
            )
            for sheet in sheets:
                o = sheet["options"]
                if not {"frame_width", "frame_height"}.intersection(o):
                    o["frame_height"] = height
                    sheet["decision_sources"]["frame_height"] = "common measured height"
        for sheet in sheets:
            opts = sheet["options"]
            if opts.get("labels", True) and "label_pt" not in opts:
                preliminary = plan(sheet["panels"], opts | {"labels": False})
                ticks = [
                    item["tick_pt"]
                    * item["layer_factor"]
                    * preliminary["layer_height"]
                    / item["layer_mm"][1]
                    for item in sheet["panels"]
                    if item.get("tick_pt", 0) > 0
                ]
                if ticks:
                    opts["label_pt"] = round(1.2 * median(ticks), 1)
                    sheet["decision_sources"]["label_pt"] = (
                        "estimated from final tick labels"
                    )
            sheet["layout"] = redraw(op, sheet["panels"], opts)
            for item in sheet["panels"]:
                if "image" in item:
                    continue
                item["project"] = item["_project"].relative_to(folder).as_posix()
                from delivery_check import generated_png, require

                generated_png(item["_png"])
                item["project_sha256"] = require(item["_project"])["sha256"]
                tick = (
                    item["tick_pt"]
                    * item["layer_factor"]
                    * sheet["layout"]["layer_height"]
                    / item["layer_mm"][1]
                )
                item["estimated_tick_pt"] = tick
                if "reverse_x" in item and item["reversed_x"] != item["reverse_x"]:
                    raise ValueError(f"{item['id']}: Origin X direction mismatch")
                if tick < sheet["options"].get("min_tick_pt", 0):
                    raise ValueError(
                        f"{item['id']}: estimated final tick {tick:.2f} pt below minimum"
                    )
        if cfg.get("consistent_style"):
            shared_style(sheets)
        publish(op, folder, sheets)
        for i, sheet in enumerate(sheets, 1):
            check_render(sheet, folder / f"page-{i}.png")
            if cfg.get("palette", {}).get("previews"):
                from origin_palette import preview_modes

                preview_modes(folder / f"page-{i}.png")
            for item in sheet["panels"]:
                for k in ("_project", "_source", "_png"):
                    item.pop(k, None)
        for source, expected in source_hashes.items():
            if digest(source.read_bytes()) != expected:
                raise ValueError("Source changed during build")
        from delivery_check import require

        if cfg.get("embed_fonts"):
            from tempfile import TemporaryDirectory

            from font_pack import embed

            with TemporaryDirectory(dir=folder) as tmp:
                packed = Path(tmp) / "embedded.pptx"
                extra = cfg["embed_fonts"]
                if extra is not True and not isinstance(extra, list):
                    raise ValueError(
                        "embed_fonts must be true or a list of family names"
                    )
                embed(folder / "figures.pptx", packed, () if extra is True else extra)
                packed.replace(folder / "figures.pptx")
        require(folder / "figures.pptx")
        font_check = {}
        if devices:
            from device_fonts import audit

            font_check["font_check"] = audit(
                folder / "figures.pptx", devices, origin=True
            )
        dump(
            folder / "index.json",
            dict(
                figures=sheets,
                series_colors=registry,
                **font_check,
                activation="not tested",
                edit_writeback="not tested",
                source_base=(
                    os.path.relpath(config.parent, folder)
                    if config.drive == folder.drive
                    else str(config.parent)
                ),
            ),
        )


def inventory(project):
    """List graph names, layers and dataset references in a disposable project."""
    import shutil
    import tempfile

    from origin_session import origin_session

    if project.suffix.lower() not in (".opj", ".opju"):
        raise ValueError("Expected .opj or .opju")
    found = []
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / project.name
        shutil.copyfile(project, path)
        with origin_session() as op:
            op.new()
            if not op.open(str(path)):
                raise ValueError("Origin could not open the project copy")
            for g in op.graph_list("p"):
                g.activate()
                layers = []
                for index, l in enumerate(g):
                    l.activate()
                    from origin_projects import group_members, links

                    plots = l.plot_list()
                    parent, xlink, ylink = links(l)
                    record = dict(
                        layer=index,
                        plots=[p.name for p in plots],
                        parent_layer=parent - 1 if parent else None,
                        x_link=xlink,
                        y_link=ylink,
                        groups=[
                            group_members(plots, i)
                            for i, p in enumerate(plots)
                            if p.group == 1
                        ],
                    )
                    if op.lt_float("layer.unit") != 7:
                        op.lt_exec("layer.unit=1;")
                        record["layer_percent"] = [
                            op.lt_float("layer." + k)
                            for k in ("left", "top", "width", "height")
                        ]
                        record["tick_pt"] = op.lt_float("layer.x.label.pt")
                    layers.append(record)
                found.append(dict(graph=g.name, layers=layers))
    return found


def compare(before, after):
    a, b = scan(before), scan(after)
    return {
        key: ["added"]
        if key not in a
        else ["removed"]
        if key not in b
        else [
            k
            for k in ("contents_sha256", "emf_sha256", "ole_sha256", "progId", "box_mm")
            if a[key][k] != b[key][k]
        ]
        for key in sorted(a.keys() | b.keys())
    }


def recover(folder, output):
    """Reopen only our own trusted embedded projects and compare with source values."""
    from zipfile import ZipFile

    import numpy as np
    from origin_native import recover_table, reopen, verify_axes
    from origin_package import contents
    from origin_session import origin_session

    folder, output = folder.resolve(), output.resolve()
    report = read(folder / "index.json")
    deck = folder / "figures.pptx"
    rows = scan(deck)
    output.mkdir(parents=True, exist_ok=False)
    checks = {}
    with origin_session() as op:
        with ZipFile(deck) as z:
            for i, sheet in enumerate(report["figures"], 1):
                for p in sheet["panels"]:
                    if "image" in p:
                        continue
                    name = p["id"]
                    if not re.fullmatch(r"[\w-]{1,80}", name):
                        raise ValueError("Invalid panel name")
                    key = f"{i}/{name}"
                    row = rows[key]
                    if row["contents_sha256"] != p["embedded"]["contents_sha256"]:
                        raise ValueError(
                            f"{key}: changed after build, review version before recovery"
                        )
                    project = output / f"embedded_{name}.opju"
                    binary = contents(z.read(row["ole"]))
                    if not binary.startswith(b"CPYUA"):
                        raise ValueError("Unsupported Origin storage")
                    with project.open("xb") as saved:
                        saved.write(binary)
                    if "numbers_sha256" not in p["check"]:
                        checks[key] = (
                            "stream extracted, external graph datasets unverified"
                        )
                        continue
                    src = folder / report["source_base"] / p["source"]
                    if digest(src.read_bytes()) != p["source_sha256"]:
                        raise ValueError(f"{key}: source changed")
                    verify_axes(reopen(op, project, p["graph"]), p)
                    data = recover_table(op, src, p)
                    np.savetxt(
                        output / f"values_{name}.csv", data, delimiter=",", fmt="%.17g"
                    )
                    checks[key] = dict(
                        compared=int(np.isfinite(data).sum()), equal=True
                    )
        dump(output / "verification.json", checks)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for name, args in [
        ("analyze", "config folder"),
        *((name, "config folder") for name in ("scenes", "micro", "fields")),
        ("layout", "config output"),
        ("edit", "project config output"),
        ("undo", "edited original output"),
        ("export", "project folder"),
        ("inventory", "project"),
        ("extract-style", "project output"),
        ("compare", "before after"),
        ("build", "config folder"),
        ("recover", "folder output"),
        ("review", "config output"),
        ("restyle", "config report folder"),
        ("inspect", "pptx"),
        ("replace", "base donor pairs output"),
    ]:
        p = sub.add_parser(name)
        if name == "export":
            p.add_argument("--formats", default="pdf,tif,png")
            p.add_argument("--width-mm", type=float, required=True)
            p.add_argument("--dpi", type=int, choices=(300, 600), default=600)
            p.add_argument("--graph")
            p.add_argument("--layout", action="store_true")
        if name == "analyze":
            p.add_argument(
                "--build",
                type=Path,
                help="Build the resulting request into a new directory",
            )
        if name in ("build", "analyze"):
            p.add_argument("--purpose", choices=["auto", "paper", "si", "presentation"])
        if name in ("inspect", "inventory"):
            p.add_argument("--summary", action="store_true")
        if name == "extract-style":
            p.add_argument("--graph")
            p.add_argument("--layer", type=int, default=0)
            p.add_argument("--include-colors", action="store_true")
        if name == "replace":
            p.add_argument("--donor-box", action="store_true")
        for field in args.split():
            p.add_argument(field, type=Path)
    a = parser.parse_args()
    if a.action in ("scenes", "micro", "fields"):
        from importlib import import_module

        import_module("visual_" + a.action).run(a.config, a.folder)
    elif a.action == "review":
        from origin_decks import review

        review(a.config, a.output)
    elif a.action == "restyle":
        from origin_decks import restyle

        restyle(a.config, a.report, a.folder)
    elif a.action == "analyze":
        from origin_analysis import analyze

        if a.purpose and not a.build:
            parser.error("--purpose needs --build for analyze")
        analyze(a.config, a.folder)
        if a.build:
            build(a.folder / "request.json", a.build, a.purpose)
    elif a.action == "layout":
        from origin_projects import layout

        layout(read(a.config), a.config.resolve().parent, a.output)
    elif a.action == "edit":
        from origin_projects import edit

        edit(a.project, read(a.config), a.output, base=a.config.resolve().parent)
    elif a.action == "undo":
        from origin_projects import undo

        undo(a.edited, a.original, a.output)
    elif a.action == "export":
        from origin_publication import export

        export(
            a.project,
            a.folder,
            a.formats.split(","),
            a.width_mm,
            a.dpi,
            a.graph,
            a.layout,
        )
    elif a.action == "inventory":
        result = inventory(a.project)
        if a.summary:
            result = [
                {
                    "graph": g.get("graph"),
                    "layers": len(g["layers"]),
                    "plots": sum(len(l["plots"]) for l in g["layers"]),
                }
                for g in result
            ]
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif a.action == "extract-style":
        from origin_style import extract

        extract(a.project, a.output, a.graph, a.layer, a.include_colors)
    elif a.action == "compare":
        print(json.dumps(compare(a.before, a.after), ensure_ascii=False, indent=2))
    elif a.action == "build":
        build(a.config, a.folder, a.purpose)
    elif a.action == "recover":
        recover(a.folder, a.output)
    elif a.action == "inspect":
        result = scan(a.pptx)
        if a.summary:
            result = {
                "panels": len(result),
                "slides": len({r["slide_part"] for r in result.values()}),
                "unique_projects": len({r["contents_sha256"] for r in result.values()}),
            }
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        if a.output.suffix.lower() != ".pptx":
            parser.error("Provide a new .pptx path")
        result = replace(
            a.base, a.donor, read(a.pairs), a.output, donor_box=a.donor_box
        )
        print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
