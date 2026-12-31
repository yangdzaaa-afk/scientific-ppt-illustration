# SPDX-License-Identifier: MIT
"""Build, inspect and patch editable Origin panels in publication decks."""

import argparse
import ctypes
import json
import math
import os
import re
import time
from contextlib import contextmanager, nullcontext
from pathlib import Path
from statistics import median

from figure_panels import artwork, contain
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


def figure_settings(config, sheet):
    """Resolve global and figure-specific values with the same order at every stage."""
    return {
        key: config.get(key, {}) | sheet.get(key, {})
        for key in (
            "publication_defaults",
            "layout_defaults",
            "project",
            "profile",
            "journal",
            "request",
        )
    }


def _balanced(config, sheet):
    flow = "grid"
    for settings in figure_settings(config, sheet).values():
        if settings.get("flow") is not None:
            flow = settings["flow"]
    return flow == "balanced"


def apply_template(config, preset):
    """Infer the fallback from input type and intended use, never a filename or figure ID."""
    from copy import deepcopy
    from publication_styles import apply as apply_publication_style

    cfg = deepcopy(config)
    apply_publication_style(cfg)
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
            if key != "font":
                cfg.get("publication_point_defaults", {}).pop(key, None)
            else:
                cfg.get("publication_defaults", {})["font"] = style[field]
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
            not artwork(p)
            and not p.get("template")
            and Path(p.get("source", "")).suffix.lower()
            in {".xlsx", ".csv", ".tsv", ".txt"}
            for p in panels
        )
        settings = figure_settings(cfg, sheet)
        explicit = {
            key: value
            for source in ("project", "profile", "journal", "request")
            for key, value in settings[source].items()
            if value is not None
        }
        geometry_keys = {"aspect", "frame_width", "frame_height"}
        canvas = explicit.get("page", settings["layout_defaults"].get("page"))
        wide = (
            purpose == "auto"
            and canvas
            and len(canvas) == 2
            and canvas[1] > 0
            and math.isclose(canvas[0] / canvas[1], 16 / 9, rel_tol=0.002)
        )
        layout = {}
        if _balanced(cfg, sheet):
            if raw and not settings["publication_defaults"]:
                layout.update(metrics)
        elif any("box_mm" in p for p in panels):
            if not canvas:
                raise ValueError("Set an explicit page in mm for box_mm panels")
        elif purpose == "presentation" or wide:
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
            layout = {key: value for key, value in base.items()
                      if key not in settings["publication_defaults"]}
            # A single panel letter can sit outside the axis corner. A long
            # caption needs a full row, otherwise centering clips the first word.
            if any(len(str(p.get("label") or "").strip()) > 1 for p in panels):
                layout.pop("label_offset", None)
            units = sum(p.get("span", 1) for p in panels)
            suggested = min(spec["preferred_columns"], units)
            if len(panels) == units == 4 and suggested == 3:
                suggested = 2
            inherited = cfg.get("layout_defaults", {}) | sheet.get(
                "layout_defaults", {}
            )
            width = explicit.get("width")
            if width is None and "page_width_mm" in settings["publication_defaults"]:
                width = settings["publication_defaults"]["page_width_mm"]
            if width and "columns" not in explicit:
                # Narrow publications can take fewer columns without shrinking text.
                suggested = min(
                    suggested,
                    max(
                        1,
                        int(width / (base["frame_width"] + spec["column_gap"])),
                    ),
                )
            layout["columns"] = max(suggested, max(p.get("span", 1) for p in panels))
            cols = explicit.get("columns", inherited.get("columns", layout["columns"]))
            if (
                "gap" not in explicit
                and not settings["publication_defaults"]
                and type(cols) is int
                and cols > 1
            ):
                layout["column_gaps"] = [spec["column_gap"]] * (cols - 1)
            if "row_gap" in explicit:
                layout.pop("row_pitch")
            if "aspect" in explicit:
                layout.pop("frame_width")
                if "frame_width" in explicit:
                    layout.pop("frame_height")
        if raw and layout and not settings["publication_defaults"]:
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
    dx, dy = opts.get("label_offset", (0, 0))
    left = right = top = bottom = 0
    for p in panels:
        l, t, r, b = p["frame"]
        sw, sh = p["size"]
        scale = fh / (b - t)
        left = max(left, l * scale)
        right = max(right, (sw - r) * scale)
        top = max(top, t * scale)
        bottom = max(bottom, (sh - b) * scale)
    if label and "label_offset" in opts:
        left = max(left, label * 0.45 - dx)
        top = max(top, label * 0.7 - dy)
    elif label:
        top += label * 1.45
    clear = opts["clearance"]
    gaps = opts.get(
        "column_gaps", [opts.get("gap", opts.get("min_gap", clear))] * (cols - 1)
    )
    width = fw * cols + left + right + sum(max(g, left + right + clear) for g in gaps)
    pitch = max(
        opts.get("row_pitch", 0), fh + top + bottom + opts.get("row_gap", clear)
    )
    height = fh + top + bottom + (len(rows) - 1) * pitch
    pad = 2 * (opts.get("margin", 0) + clear)
    page = [
        opts.get("page_width_mm", width + pad)
        if "width" not in opts
        else opts["width"] + pad,
        opts.get("height", height) + pad,
    ]
    if opts.get("compact"):
        from origin_layout import compact_page

        return compact_page(panels, opts, page)
    return page


def options(config, page, panels):
    # Prefer observed source sizes. Without physical constraints, derive a working
    # canvas from the actual graph pages. Never assume a paper or journal size.
    units = sum(i.get("span", 1) for i in panels)
    cols = math.ceil(math.sqrt(units))
    settings = figure_settings(config, page)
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
    available = chosen.get("width")
    publication_width = chosen.get("page_width_mm") if available is None else None
    if publication_width is not None:
        available = publication_width - inset
        if available <= 0:
            raise ValueError("Publication page width must exceed both margins")
    if available is not None:
        if "frame_height" not in chosen and "frame_width" not in chosen:
            height *= available / width
        width = available
    return resolve(
        settings,
        {
            "page": [
                publication_width or width + inset,
                chosen.get("height", height) + inset,
            ]
        },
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
    from origin_publication import apply, needs_change, pad_print_edges, tight_edges

    # Fit again after a changed native aspect, including ink from labels/colorbars.
    attempts = 8 if any(item.get("print_targets") for item in items) else 5
    for attempt in range(attempts):
        result = plan(items, settings)
        changed = False
        for item in items:
            key = item["id"]
            frame = result["frames"][key]
            ratio = frame[2] / frame[3]
            resize = abs(geometry(item)[0] / ratio - 1) > 0.0008
            restyle = needs_change(item, frame[3])
            edges = tight_edges(item) if item.get("print_targets") else None
            if artwork(item) or not (resize or restyle or edges):
                continue
            if resize and item.get("kind") == "ternary":
                from origin_specialty import fit_frame

                fit_frame(item, ratio)
                changed = True
                continue
            if "embedded_panel" in item:
                raise ValueError(
                    f"{key}: preserve the source aspect or edit a separate OPJU"
                )
            if attempt == attempts - 1:
                raise ValueError(f"{key}: layout did not converge")
            path = item["_project"]
            g = reopen(op, path, item["graph"])
            if resize:
                reframe(op, g, ratio)
            if restyle:
                apply(op, g, item, frame[3], adjust=True)
            if edges:
                pad_print_edges(op, g, edges)
            if item.get("drawing", {}).get("equal_units"):
                from origin_layers import equalize

                equalize(op, g[0], item["drawing"])
            if "legend_check" in item:
                from origin_legend import arrange

                g = arrange(op, g, item, path)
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
            if "pr_curve" in item:
                from origin_pr_curve import native as native_pr
                native_pr(op, g, item, verify=True)
            changed = True
        if not changed:
            return result


@contextmanager
def workbook_copy(graph, op):
    """Override saved page and session choices only for the private copy operation."""
    graph.activate()
    keys = ["page.savewks", "@SOW"]
    if op.lt_float("@V") >= 10.35:
        keys.extend(("@SOWA", "@SOWO"))
    previous = {key: op.lt_float(key) for key in keys}
    if not all(value in (0, 1, 2) for value in previous.values()):
        raise RuntimeError("Cannot verify Origin workbook embedding settings")
    try:
        op.lt_exec("".join(f"{key}=1;" for key in keys))
        if any(op.lt_float(key) != 1 for key in keys):
            raise RuntimeError("Origin did not enable full worksheet embedding")
        yield
    finally:
        op.lt_exec("".join(f"{key}={int(value)};" for key, value in reversed(previous.items())))


def transfer(graph, slide, item, state):
    import originpro as op

    with workbook_copy(graph, op):
        return _transfer(graph, slide, item, state)


def _transfer(graph, slide, item, state):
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
        if (shape := paste_origin(slide, item)) is not None:
            return shape
    raise RuntimeError("No matching Origin graph on clipboard")


def paste_origin(slide, item):
    shape = slide.Shapes.PasteSpecial(10).Item(1)
    if shape.Type != 7 or "Origin" not in shape.OLEFormat.ProgID:
        raise ValueError("Origin embedding failed")
    w, h = item["size"]
    if abs(shape.Width / shape.Height * h / w - 1) < 0.005:
        return shape
    shape.Delete()
    return None


def _origin_content_match(source, target, key):
    """Require the embedded Origin content to match the controlled source paste."""
    expected = source.get("contents_sha256")
    observed = target.get("contents_sha256")
    if not expected or not observed or expected != observed:
        raise ValueError(
            f"{key}: Origin graph fingerprint mismatch "
            f"(source={expected or 'missing'}, target={observed or 'missing'})"
        )


def _origin_row_match(source, target, key):
    _origin_content_match(source, target, key)
    for field in ("ole_sha256", "emf_sha256", "progId", "box_mm"):
        if source.get(field) != target.get(field):
            raise ValueError(f"{key}: Origin {field} changed after reopen")


def _stage_copy_fingerprints(stage, names, folder):
    """Read the reference objects pasted from the same clipboard generations."""
    from tempfile import TemporaryDirectory

    with TemporaryDirectory(dir=folder) as temp:
        path = Path(temp) / "origin-source-fingerprints.pptx"
        stage.SaveCopyAs(str(path), 24)
        rows = scan(path)
        if set(rows) != {f"1/{name}" for name in names.values()}:
            raise ValueError("Origin source fingerprint staging failed")
        return {key: rows[f"1/{name}"] for key, name in names.items()}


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


_COPY_FORMATS = ("HTML Format", "Rich Text Format", "PNG")


def _clipboard_formats(cb):
    """Inspect types only, while the clipboard is open. No delayed rendering."""
    fmt = 0
    extra = []
    while (fmt := cb.EnumClipboardFormats(fmt)):
        if fmt in (cb.CF_UNICODETEXT, cb.CF_DIB):
            continue
        if fmt in (1, 7, 16) and cb.IsClipboardFormatAvailable(cb.CF_UNICODETEXT):
            continue
        if fmt >= 49152:
            try:
                name = cb.GetClipboardFormatName(fmt) or ""
            except cb.error:
                name = ""
            if name in _COPY_FORMATS:
                continue
            if name.startswith("Chromium "):
                extra.append(fmt)
                continue
        # A custom format's name is application-controlled. Report only its ID.
        raise RuntimeError(f"Cannot preserve this clipboard format for an Origin transfer (format ID {fmt})")
    return extra


def clipboard_preflight():
    """Fail before acquiring PowerPoint. This never reads bytes or changes ownership."""
    import win32clipboard as cb

    open_clipboard(cb)
    try:
        _clipboard_formats(cb)
    finally:
        cb.CloseClipboard()


def clipboard_snapshot(*, strict=False):
    # Eagerly copy common by-value formats. An IDataObject proxy can point back
    # to the current clipboard and recurse on OleFlushClipboard.
    import win32clipboard as cb

    formats = [cb.CF_UNICODETEXT, cb.CF_DIB] + [
        cb.RegisterClipboardFormat(n) for n in _COPY_FORMATS
    ]
    open_clipboard(cb)
    try:
        # Never rely on an earlier preflight: the owner or formats can change.
        extra = _clipboard_formats(cb) if strict else []
        snapshot = {}
        for fmt in formats + extra:
            if fmt not in extra and not cb.IsClipboardFormatAvailable(fmt):
                continue
            try:
                data = cb.GetClipboardData(fmt)
            except cb.error:
                raise RuntimeError(f"Cannot back up clipboard format ID {fmt}") from None
            if strict and not isinstance(data, str if fmt == cb.CF_UNICODETEXT else bytes):
                raise RuntimeError(f"Cannot preserve a clipboard handle (format ID {fmt})")
            snapshot[fmt] = data
        return snapshot
    finally:
        cb.CloseClipboard()


def _release_paste_frames(error):
    # COM helpers in an unwound stack can still own slides/documents, even
    # after the caller has dropped its application proxy. Keep stack locations.
    import traceback

    seen = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        traceback.clear_frames(error.__traceback__)
        error = error.__cause__ or error.__context__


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
    if any(s["options"].get("strict_clipboard") for s in sheets):
        clipboard_preflight()

    # On Windows, quitting PowerPoint after several OLE pastes can tear down
    # the calling COM apartment, disconnecting the still-owned Origin server.
    # Keep ownership, PID checks and Quit together on a separate STA.
    from concurrent.futures import Future, ThreadPoolExecutor
    from threading import Event
    import pythoncom
    from win32com.client import Dispatch
    from office_session import powerpoint_session

    ready, done = Future(), Event()

    def host():
        try:
            with powerpoint_session() as app:
                # Pop the one-use stream on the receiving thread. The Future
                # must not keep a marshalled COM reference until after PID wait.
                ready.set_result([pythoncom.CoMarshalInterThreadInterfaceInStream(
                    pythoncom.IID_IDispatch, app._oleobj_)])
                done.wait()
        except BaseException as exc:
            if not ready.done():
                ready.set_exception(exc)
            raise

    with ThreadPoolExecutor(max_workers=1) as pool:
        task = pool.submit(host)
        app = failure = None
        try:
            app = Dispatch(pythoncom.CoGetInterfaceAndReleaseStream(
                ready.result().pop(), pythoncom.IID_IDispatch))
            return _publish_with_app(op, folder, sheets, app)
        except BaseException as error:
            failure = error
            _release_paste_frames(error)
            raise
        finally:
            app = None
            done.set()
            try:
                task.result()
            except BaseException as cleanup:
                if failure is None:
                    raise
                if failure is not cleanup and hasattr(failure, "add_note"):
                    failure.add_note(f"Private PowerPoint cleanup also failed: {cleanup}")


def _publish_with_app(op, folder, sheets, app):
    from origin_native import reopen

    reopened_projects = set()
    pages = [p["options"]["page"] for p in sheets]
    if any(p != pages[0] for p in pages):
        raise ValueError("PowerPoint needs a common page size. Build separate decks.")
    path = folder / "figures.pptx"
    seq = ctypes.windll.user32.GetClipboardSequenceNumber
    original = seq()
    state = [original]
    clip = (clipboard_snapshot(strict=True) if any(s["options"].get("strict_clipboard") for s in sheets)
            else clipboard_snapshot())
    source_fingerprints = {}
    stage = stage_slide = source_shape = slide = shape = tag = tf = None
    source_names = {}
    doc = app.Presentations.Add(False)
    try:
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
                shape = None
                if "native" in item:
                    box = contain(item["size"], frame)
                elif "image" in item:
                    box = contain(item["size"], frame)
                    shape = slide.Shapes.AddPicture(
                        str(item["_source"]), False, True, *[a * PT for a in box]
                    )
                else:
                    capture_source = "embedded_panel" not in item
                    if capture_source and stage is None:
                        stage = app.Presentations.Add(False)
                        stage_slide = stage.Slides.Add(1, 12)
                    g = reopen(op, item["_project"], item["graph"])
                    reopened_projects.add(key)
                    if item.get("native_line_group"):
                        from origin_series import native_line_group

                        native_line_group(op, g, item["native_line_group"], verify=True)
                    shape = transfer(g, slide, item, state)
                    if capture_source:
                        if seq() != state[0]:
                            raise RuntimeError(
                                "Clipboard changed before Origin reference paste"
                            )
                        source_shape = paste_origin(stage_slide, item)
                        if source_shape is None or seq() != state[0]:
                            raise RuntimeError(
                                "Origin reference paste did not match the graph"
                            )
                        source_shape.Name = source_names[f"{i}/{key}"] = (
                            f"Reference{len(source_names) + 1}"
                        )
                    box = place(item, frame)
                    shape.LockAspectRatio = -1
                    shape.Height = box[3] * PT
                    shape.Left, shape.Top = box[0] * PT, box[1] * PT
                    actual = shape.Width / PT
                    if abs(actual - box[2]) > 0.005 * box[2]:
                        raise ValueError(f"{key}: wrong pasted width")
                if shape is not None:
                    shape.Name = key
                item["page_box_mm"] = box
                if opts.get("labels", True) and item.get("label", True):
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
                    from native_scripts import scientific_segments

                    runs = list(scientific_segments(text))
                    tf.TextRange.Text = "".join(t for t, level in runs)
                    tf.TextRange.Font.Name = opts.get("font", "Arial")
                    tf.TextRange.Font.Size = font
                    tf.TextRange.Font.Bold = -1
                    start = 1
                    for value, level in runs:
                        length = len(value.encode("utf-16-le")) // 2
                        if level:
                            tf.TextRange.Characters(
                                start, length
                            ).Font.BaselineOffset = level / 100000
                        start += length
                    label_box = (
                        sheet["layout"]
                        .get("label_boxes_mm", {})
                        .get(key, item.get("box_mm"))
                    )
                    if label_box:
                        lx, ly, lw, _ = label_box
                        tag.Left, tag.Top, tag.Width = lx * PT, ly * PT, lw * PT
                        w = lw
                    elif "label_offset" in opts:
                        dx, dy = opts["label_offset"]
                        tag.Width = max(font, tf.TextRange.BoundWidth + 1)
                        tag.Left = (x + dx) * PT - tag.Width / 2
                        tag.Top = (y + dy) * PT - tag.Height / 2
                        tf.TextRange.ParagraphFormat.Alignment = 2
                        tf.VerticalAnchor = 3
                    if (
                        tf.TextRange.BoundWidth > w * PT
                        or tf.TextRange.BoundHeight > font * 1.45
                        or tf.TextRange.BoundLeft < -0.1
                        or tf.TextRange.BoundLeft + tf.TextRange.BoundWidth
                        > doc.PageSetup.SlideWidth + 0.1
                    ):
                        raise ValueError(f"{key}: label overflows reserved area")
        doc.SaveAs(str(path), 24)
        if stage is not None:
            source_fingerprints = _stage_copy_fingerprints(stage, source_names, folder)
    finally:
        try:
            if stage is not None:
                stage.Saved = True
                stage.Close()
        finally:
            stage = stage_slide = source_shape = None
            try:
                doc.Saved = True
                doc.Close()
            finally:
                doc = slide = shape = tag = tf = None
                if state[0] != original:
                    restore(clip, state[0])
    from tempfile import TemporaryDirectory

    from office_output import write
    from origin_package import isolate_previews, repair_preview_ids

    # Only this freshly assembled deck is new. Revisions preserve their original author.
    with TemporaryDirectory(dir=folder) as tmp:
        initial = Path(tmp) / path.name
        write(path.read_bytes(), initial, new=True)
        initial.replace(path)
    repair_preview_ids(path, page_mm=pages[0])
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
    if any("native" in p for sh in sheets for p in sh["panels"]):
        from figure_panels import assemble

        original = scan(path)
        assemble(path, sheets, fresh=False)
        if scan(path) != original:
            raise ValueError("Inserting native artwork changed an Origin object")
    rows = scan(path)
    expected = {
        f"{i}/{p['id']}"
        for i, s in enumerate(sheets, 1)
        for p in s["panels"]
        if not artwork(p)
    }
    if set(rows) != expected:
        raise ValueError("Embedded panel mismatch")
    for i, sheet in enumerate(sheets, 1):
        for item in sheet["panels"]:
            if artwork(item):
                continue
            key = f"{i}/{item['id']}"
            if key in source_fingerprints:
                _origin_content_match(source_fingerprints[key], rows[key], key)
                item["copy_fingerprint"] = {
                    "contents_sha256": source_fingerprints[key]["contents_sha256"],
                    "source_ole_sha256": source_fingerprints[key]["ole_sha256"],
                }
    fresh = app.Presentations.Open(str(path), True, False, False)
    try:
        for i, sheet in enumerate(sheets, 1):
            slide = fresh.Slides(i)
            slide.Export(str(folder / f"page-{i}.png"), "PNG", 2200)
            from delivery_check import generated_png

            generated_png(folder / f"page-{i}.png")
            for item in sheet["panels"]:
                key = item["id"]
                if not artwork(item):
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
    reopened = scan(path)
    if set(reopened) != set(rows):
        raise ValueError("Origin objects changed after PowerPoint reopen")
    for key in rows:
        _origin_row_match(rows[key], reopened[key], key)
    return reopened_projects


def check_render(sheet, preview):
    import numpy as np
    from PIL import Image

    with Image.open(preview) as im:
        mask = np.asarray(im.convert("RGB")).min(axis=2) < 228
    ph, pw = mask.shape
    w, h = sheet["options"]["page"]
    for item in sheet["panels"]:
        if artwork(item):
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


def _inherit_style(cfg, learned):
    """Fill only unassigned properties on each sheet, below all explicit scopes."""
    for sheet in cfg["figures"]:
        reserved = {
            key
            for obj in (cfg, sheet)
            for group in ("layout_defaults", "project", "profile", "journal", "request")
            for key, value in obj.get(group, {}).items()
            if value is not None
        }
        if {"frame_width", "frame_height"} <= reserved:
            reserved.add("aspect")
        for obj in (cfg, sheet):
            reserved.update(obj.get("publication_pt", {}))
        # Use project-level fallbacks so user profile/journal/request still win.
        for k, v in learned.items():
            if k not in reserved:
                sheet.setdefault("project", {})[k] = v


def _inherit_print_size(cfg, profile):
    """Read measured vector text at its final on-slide size, never as source points."""
    from origin_publication import ppt_type

    sizes, family = ppt_type([p for ex in profile["examples"] for p in ex["panels"]])
    if family:
        _inherit_style(cfg, {"font": family})
    if sizes:
        cfg["publication_pt"] = sizes | cfg.get("publication_pt", {})


def _request(config, purpose=None):
    if config.suffix.lower() in {".csv", ".tsv", ".txt", ".xlsx"}:
        cfg = {"figures": [{"panels": [{"id": "panel1", "source": config.name}]}]}
    else:
        cfg = read(config)
    if "semantic_palette" in cfg:
        from semantic_palette import apply_palette_to_config

        source = cfg["semantic_palette"]
        if isinstance(source, str):
            source = (config.parent / source).resolve(strict=True)
        cfg = apply_palette_to_config(cfg, source)
    if purpose:
        cfg["purpose"] = purpose
    if isinstance(cfg.get("journal"), str):
        cfg.setdefault("publication_style", cfg.pop("journal"))
    style_project = None
    author = None
    for sheet in cfg["figures"]:
        for panel in sheet["panels"]:
            panel.pop("_author_style", None)
            panel.pop("point_storage", None)
    if "learn_from" in cfg:
        from paper_scope import apply, learn

        sample = config.parent / cfg["learn_from"]
        if sample.suffix.lower() == ".pptx":
            profile = learn([sample])
            cfg = apply(cfg, profile)
            _inherit_print_size(cfg, profile)
        elif sample.suffix.lower() in (".opju", ".opj"):
            style_project = sample
        elif sample.suffix.lower() == ".pdf":
            from paper_pdf_style import apply_to_request

            explicit = dict(cfg.get("profile", {}))
            cfg = apply_to_request(cfg, sample)
            learned = cfg.get("profile", {})
            cfg["profile"] = explicit
            _inherit_style(cfg, learned)
        else:
            profile = read(sample)
            if profile.get("format") == "origin-author-style-1":
                author = profile
            elif profile.get("format") == "origin-style-1":
                from origin_style import load_profile

                _inherit_style(cfg, load_profile(profile))
            else:
                cfg = apply(cfg, profile)
                _inherit_print_size(cfg, profile)
    sheets = cfg["figures"]
    if not sheets or not all(s["panels"] for s in sheets):
        raise ValueError("No panels")
    preset = config.parent / cfg.get(
        "preset", Path.home() / ".codex/chart-presets/electrodesk.json"
    )
    defaults = read(preset) if preset.is_file() else {}
    if "preset" in cfg and not defaults:
        raise ValueError("Missing preset")
    if "style_source" in cfg:
        from origin_style import load_profile

        record = read(config.parent / cfg["style_source"])
        if record.get("format") == "origin-author-style-1":
            if author is not None:
                raise ValueError("Select one author style")
            author = record
        else:
            _inherit_style(cfg, load_profile(record))
    if author is not None:
        from origin_author_style import bind
        if style_project:
            raise ValueError("Extract the current graph first and combine styles with --preset")
        bind(cfg, author)
    return cfg, defaults, style_project


def _configure(cfg, defaults, *, portable=False, native_only=False):
    cfg, defaults = apply_template(cfg, defaults)
    if not portable:
        from origin_publication import targets

        for sheet in cfg["figures"]:
            for item in sheet["panels"]:
                goals = targets(cfg, sheet, item, use_preset=not native_only)
                if goals:
                    item["print_targets"] = goals
    return cfg, defaults, prepare_profiles(cfg, defaults)


@contextmanager
def _copy_group_worksheet(op):
    """OriginLab FAQ-843: copy the full worksheet, in this private session only."""
    saved = op.lt_float("@SOW")
    if saved not in (0, 1):
        raise RuntimeError("Cannot determine the private Origin worksheet copy setting")
    try:
        if saved != 1:
            op.lt_exec("@SOW=1;")
        if op.lt_float("@SOW") != 1:
            raise RuntimeError("Origin did not enable full worksheet embedding")
        yield
    finally:
        if saved != 1:
            op.lt_exec("@SOW=0;")
            if op.lt_float("@SOW") != 0:
                raise RuntimeError("Cannot restore the private Origin worksheet copy setting")


def build(config, folder, purpose=None, *, group_panel=None, preserve_group_sheet=False, polarization_binding=None):
    config, folder = Path(config).resolve(), Path(folder).resolve()
    if preserve_group_sheet and (group_panel is None or folder.suffix):
        raise ValueError("Full grouped worksheet copying requires an explicit new raw-data PPT bundle")
    cfg, defaults, style_project = _request(config, purpose)
    from polarization_sources import active as polarization_panel, EXT as polarization_tables
    from polarization_voltage import resolve as resolve_polarization
    bound_polar=polarization_binding or {}
    if bound_polar.get("raw_technique"):
        if config.suffix.lower() not in polarization_tables:raise ValueError("Expected one bound raw polarization source")
        cfg["figures"][0]["panels"][0]["technique"]=bound_polar["raw_technique"]
    from polarization_group import host_apply
    groups={r["id"]:r["native_line_group"] for r in bound_polar.get("panels",[]) if r.get("native_line_group")}
    if groups and folder.suffix.lower()!=".opju":raise ValueError("Bound native CV group delivery requires one new .opju file")
    for layout in cfg["figures"]:
        for panel in layout["panels"]:
            if polarization_panel(panel) and Path(panel.get("source","")).suffix.lower() in polarization_tables:
                group=groups.get(panel["id"]);host_apply(panel,group)
                resolve_polarization(panel,config.parent/panel["source"],defaults,bound_polar.get("requested_voltage_unit"),bare=bool(bound_polar.get("raw_technique")) and not group,time_options=bound_polar.get("gitt_display"),nyquist_options=bound_polar.get("nyquist_display"))
    if group_panel is not None:
        if (config.suffix.lower() not in {".csv", ".tsv", ".txt", ".xlsx"}
                or not isinstance(group_panel, dict) or set(group_panel)-{"reverse_x","sheet","colors"} != {"group_curves", "kind", "axes"}
                or ("sheet" in group_panel and (config.suffix.lower()!=".xlsx"
                    or not isinstance(group_panel["sheet"],str) or not group_panel["sheet"].strip() or len(group_panel["sheet"])>31))
                or ("reverse_x" in group_panel and type(group_panel["reverse_x"]) is not bool)
                or group_panel["kind"] != "line" or group_panel["group_curves"] != "require"
                or not isinstance(group_panel["axes"], list) or len(group_panel["axes"]) != 2
                or not all(isinstance(v, str) and v.strip() for v in group_panel["axes"])):
            raise ValueError("Expected an explicit raw shared-X native line-group specification")
        if "colors" in group_panel:
            from origin_series import check_line_group_palette
            from origin_native import table
            check_line_group_palette(group_panel["colors"])
            headers,_=table(config,group_panel)
            if len(group_panel["colors"])!=len(headers)-1:raise ValueError("Each grouped raw Y series needs one source-order color")
        cfg["figures"][0]["panels"][0].update(group_panel)
    sheets = cfg["figures"]
    native_only = folder.suffix.lower() == ".opju"
    panels = [p for s in sheets for p in s["panels"]]
    caption_facts = cfg.pop("caption_facts", None)
    if caption_facts is not None:
        from origin_caption_facts import collect, validate
        validate(caption_facts, panels, native_only)
    for p in panels:
        if "pr_curve" in p:
            from origin_pr_curve import _bound_curves
            if ("embedded_panel" in p or Path(p.get("source","")).suffix.lower() not in {".csv",".tsv",".txt",".xlsx"}):
                raise ValueError("PR connection contract only applies to fresh tabular threshold data, not saved artwork")
            _bound_curves(p)
        if len(p.keys() & {"image", "native", "source"}) != 1:
            raise ValueError(
                "Provide exactly one source, native or image for each panel"
            )
        if (
            "slide" in p
            and "native" not in p
            or "embedded_panel" in p
            and "source" not in p
        ):
            raise ValueError("Use slide with native and embedded_panel with source")
    if native_only and artwork(panels[0]):
        raise ValueError("Single OPJU output requires raw data")
    # Explicit whole-page placements can reuse existing embedded OLE and
    # vector preview pairs without opening Origin or touching the clipboard.
    portable = all(
        artwork(p)
        or ("embedded_panel" in p and ("box_mm" in p or _balanced(cfg, sheet)))
        for sheet in sheets
        for p in sheet["panels"]
    )
    if portable and style_project:
        raise ValueError("OPJU style learning needs a new Origin panel")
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
    if not portable:
        from origin_native import measure, prepare
        from origin_session import origin_session

    with nullcontext() if portable else origin_session() as op:
        if style_project:
            from origin_style import learn_project

            inherited = learn_project(
                op, style_project, cfg.get("learn_graph"), cfg.get("learn_layer", 0)
            )
            _inherit_style(cfg, inherited)
        cfg, defaults, registry = _configure(
            cfg, defaults, portable=portable, native_only=native_only
        )
        if polarization_binding is not None:
            from polarization_sources import require_effective
            require_effective(config,polarization_binding,[p for sheet in cfg["figures"] for p in sheet["panels"]])
        if not native_only:
            dump(folder / "request.json", cfg)
        sheets = cfg["figures"]
        project_dir = folder / "projects"
        if not native_only and not portable:
            project_dir.mkdir()
        embedded_sources = {}
        source_hashes = {}
        measured = {}
        scene_decks = {}
        all_ids = set()
        for sheet in sheets:
            items = sheet["panels"]
            opts, option_sources = resolve(figure_settings(cfg, sheet))
            for item in items:
                key = item["id"]
                if not re.fullmatch(r"[\w-]{1,80}", key) or key.lower() in all_ids:
                    raise ValueError("Provide unique short panel IDs")
                all_ids.add(key.lower())
                src = (
                    config.parent
                    / (
                        item.get("native")
                        or item.get("image")
                        or item.get("source", "")
                    )
                ).resolve()
                item["_source"] = src
                if src not in source_hashes:
                    source_hashes[src] = digest(src.read_bytes())
                item["source_sha256"] = source_hashes[src]
                if native_only:
                    from tempfile import TemporaryDirectory

                    if "embedded_panel" in item or src.suffix.lower() in (
                        ".opj",
                        ".opju",
                    ):
                        raise ValueError("Single OPJU output requires raw data")
                    folder.parent.mkdir(parents=True, exist_ok=True)
                    with TemporaryDirectory(dir=folder.parent) as d:
                        project = Path(d) / folder.name
                        appearance = opts | (
                            {"colors": item["colors"]} if "colors" in item else {}
                        )
                        prepared=prepare(
                            op,
                            item,
                            src,
                            project,
                            appearance,
                            defaults,
                            native_only=True,
                        )
                        if key in groups:
                            from polarization_group import verify_saved
                            verify_saved(op,prepared[0],item,groups[key])
                        op.new()
                        if digest(src.read_bytes()) != item["source_sha256"]:
                            raise ValueError("Source changed during build")
                        from delivery_check import require

                        require(project)
                        data = project.read_bytes()
                        with folder.open("xb") as output:
                            output.write(data)
                    if item.get("point_storage"):
                        return {"point_storage": item["point_storage"]}
                    return
                if "native" in item:
                    from figure_panels import slide_size

                    if src.suffix.lower() == ".json":
                        if src not in scene_decks:
                            from visual_scenes import run

                            scene_decks[src] = run(src, folder / "artwork" / key)
                        item["artwork_path"] = (
                            scene_decks[src].relative_to(folder).as_posix()
                        )
                        src = item["_source"] = scene_decks[src]
                    w, h = slide_size(src, item.get("slide", 1))
                    item.update(
                        size=[w, h],
                        frame=[0, 0, w, h],
                        ink=[0, 0, w, h],
                        layer_mm=[w / 36000, h / 36000],
                    )
                    continue
                if "image" in item:
                    from PIL import Image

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
                if not portable:
                    item["_project"], item["_png"] = (
                        project,
                        project.with_suffix(".png"),
                    )
                appearance = opts | (
                    {"colors": item["colors"]} if "colors" in item else {}
                )
                # The Figure's label font may differ from the pinned graph's font.
                if "embedded_panel" in item:
                    appearance.pop("font", None)
                if option_sources.get("font") == "publication_defaults" and (
                    item.get("template") or src.suffix.lower() in (".opj", ".opju")
                ):
                    appearance.pop("font")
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
                    if portable:
                        from origin_emf import tick_scale

                        token = source_row["emf_sha256"]
                        if token not in measured:
                            with ZipFile(src) as z:
                                measured[token] = tick_scale(z.read(source_row["emf"]))
                        item["preview_tick"] = measured[token]
                        w, h = source_row["box_mm"][2:]
                        item.update(
                            size=[w, h],
                            frame=[0, 0, w, h],
                            ink=[0, 0, w, h],
                            layer_mm=[w, h],
                            check={
                                "status": "embedded source",
                                "contents_sha256": source_row["contents_sha256"],
                            },
                        )
                        continue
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
                metrics = measure(
                    op, g, item["_png"], item.get("layer", 0), item.get("drawing")
                )
                if "embedded_panel" in item:
                    measured[token] = item["_png"], metrics
                item.update(metrics)
            sheet["options"], sheet["decision_sources"] = options(cfg, sheet, items)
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
                if o.get("flow") != "balanced" and not {
                    "frame_width",
                    "frame_height",
                }.intersection(o):
                    o["frame_height"] = height
                    sheet["decision_sources"]["frame_height"] = "common measured height"
        for sheet in sheets:
            opts = sheet["options"]
            if opts.get("labels", True) and "label_pt" not in opts:
                preliminary = plan(sheet["panels"], opts | {"labels": False})
                ticks = [
                    item["tick_pt"]
                    * item["layer_factor"]
                    * preliminary["frames"][item["id"]][3]
                    / item["layer_mm"][1]
                    for item in sheet["panels"]
                    if item.get("tick_pt", 0) > 0
                ]
                if ticks:
                    opts["label_pt"] = round(1.2 * median(ticks), 1)
                    sheet["decision_sources"]["label_pt"] = (
                        "estimated from final tick labels"
                    )
            sheet["layout"] = (
                plan(sheet["panels"], opts)
                if portable
                else redraw(op, sheet["panels"], opts)
            )
            for item in sheet["panels"]:
                if artwork(item):
                    continue
                height = sheet["layout"]["frames"][item["id"]][3]
                if portable:
                    metric = item.get("preview_tick")
                    if metric:
                        tick = metric["pt_per_mm"] * height
                        item["estimated_tick_pt"] = round(tick, 2)
                        if tick + 1e-7 < opts.get("min_tick_pt", 0):
                            raise ValueError(
                                f"{item['id']}: estimated final tick {tick:.2f} pt below minimum"
                            )
                    else:
                        item["estimated_tick_pt"] = None
                    continue
                if item.get("source_points"):
                    from origin_publication import record

                    record(item, height)
                item["project"] = item["_project"].relative_to(folder).as_posix()
                from delivery_check import generated_png, require

                generated_png(item["_png"])
                item["project_sha256"] = require(item["_project"])["sha256"]
                tick = (
                    item["tick_pt"]
                    * item["layer_factor"]
                    * height
                    / item["layer_mm"][1]
                )
                item["estimated_tick_pt"] = tick
                if "reverse_x" in item and item["reversed_x"] != item["reverse_x"]:
                    raise ValueError(f"{item['id']}: Origin X direction mismatch")
                if tick < sheet["options"].get("min_tick_pt", 0):
                    raise ValueError(
                        f"{item['id']}: estimated final tick {tick:.2f} pt below minimum"
                    )
        if (
            portable
            and cfg.get("consistent_style")
            and any(not artwork(p) for p in panels)
        ):
            raise ValueError(
                "Use measured grid placement to compare embedded project styles"
            )
        if cfg.get("consistent_style") and not portable:
            shared_style(sheets)
        reopened_projects = set()
        if portable:
            from figure_panels import assemble, render

            path = folder / "figures.pptx"
            assemble(path, sheets, fresh=True)
            copied = scan(path)
            for i, sheet in enumerate(sheets, 1):
                for p in sheet["panels"]:
                    if "embedded_panel" in p:
                        row = copied[f"{i}/{p['id']}"]
                        source = embedded_sources[p["_source"]][p["embedded_panel"]]
                        if any(
                            row[k] != source[k] for k in ("ole_sha256", "emf_sha256")
                        ):
                            raise ValueError("Embedded source changed")
                        p["embedded"] = row
            if cfg.get("render", False) or cfg.get("palette", {}).get("previews"):
                render(path, sheets)
        else:
            with _copy_group_worksheet(op) if preserve_group_sheet else nullcontext():
                reopened_projects = publish(op, folder, sheets) or set()
        for i, sheet in enumerate(sheets, 1):
            if not portable:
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
        delivered = require(folder / "figures.pptx")
        font_check = {}
        if devices:
            from device_fonts import audit

            font_check["font_check"] = audit(
                folder / "figures.pptx",
                devices,
                origin=any(not artwork(p) for p in panels),
            )
        index = dict(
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
        )
        if "semantic_palette" in cfg:
            index["semantic_palette"] = cfg["semantic_palette"]
        dump(folder / "index.json", index)
        if caption_facts is not None:
            dump(folder / "panel-facts.json", collect(
                sheets, caption_facts, delivered["sha256"], reopened_projects))


def _plot_summary(op, name):
    """Read simple named Y datasets, including hidden data in embedded graphs."""
    result = {"dataset": name}
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9]*_[a-zA-Z0-9_]+", name):
        return result
    for field, func in (("valid_count", "count"), ("minimum", "min"), ("maximum", "max")):
        value = op.lt_float(f"{func}({name})")
        if not math.isfinite(value) or (field == "valid_count" and value <= 0):
            break
        result[field] = value
    return result


def _worksheet_summary(op):
    from origin_projects import column_formulas

    return [
        {"book": book.name, "sheet": sheet.name, "rows": sheet.rows, "columns": sheet.cols,
         "formula_columns": [i for i, fx in enumerate(column_formulas(sheet), 1) if fx]}
        for book in op.pages("w") for sheet in book
    ]


def inventory(project, *, session=None, summary=False, objects=False):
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
        with origin_session() if session is None else nullcontext(session) as op:
            op.new()
            if not op.open(str(path)):
                raise ValueError("Origin could not open the project copy")
            if objects:
                worksheets = _worksheet_summary(op)
            for g in op.graph_list("p"):
                if summary:
                    found.append(
                        {
                            "graph": g.name,
                            "layers": len(g),
                            "plots": sum(len(l.plot_list()) for l in g),
                        }
                    )
                    continue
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
                    if objects:
                        record["plot_data"] = [_plot_summary(op, name) for name in record["plots"]]
                        record["xlim"] = list(l.xlim)
                        record["ylim"] = list(l.ylim)
                        record["objects"] = [
                            {"name": o.Name, "text": o.Text, "box": [o.Left, o.Top, o.Width, o.Height]}
                            for o in l.obj.GraphObjects
                        ]
                    if op.lt_float("layer.unit") != 7:
                        op.lt_exec("layer.unit=1;")
                        record["layer_percent"] = [
                            op.lt_float("layer." + k)
                            for k in ("left", "top", "width", "height")
                        ]
                        record["tick_pt"] = op.lt_float("layer.x.label.pt")
                    layers.append(record)
                found.append(dict(graph=g.name, layers=layers))
            if session is not None:
                op.new()
    return {"graphs": found, "worksheets": worksheets} if objects else found


def batch_inventory(projects, *, summary=True):
    """Inspect successive disposable copies in a single private Origin session."""
    from origin_session import origin_session

    if len(projects) == 1:
        return inventory(projects[0], summary=summary)
    with origin_session() as op:
        return [
            {"file": p.name, "graphs": inventory(p, session=op, summary=summary)}
            for p in projects
        ]


def inspect_deck(path, *, full=False, find=None, slide=None, limit=12, summary=False):
    """Filter slides on disk. Never load or expand OLE payloads to search a label."""
    from zipfile import ZipFile

    from origin_package import P, R, relationships, xml

    if full:
        return scan(path)
    if summary and find is None:
        # Backward-compatible counts require a payload digest. Keep this explicit.
        rows = scan(path)
        if slide is not None:
            rows = {k: v for k, v in rows.items() if k.startswith(f"{slide}/")}
        return {
            "slides": len({r["slide_part"] for r in rows.values()}),
            "panels": len(rows),
            "unique_projects": len({r["contents_sha256"] for r in rows.values()}),
        }
    with ZipFile(path) as z:
        pres = "ppt/presentation.xml"
        sids = xml(z, pres).find(P + "sldIdLst")
        if slide is not None and not 1 <= slide <= len(sids):
            raise ValueError("Unknown slide")
        rels = relationships(z, pres)
        if find is None:
            # Read only slide XML, even for decks with gigabytes of project data.
            # Count frames, not alternate representations of their OLE objects.
            origin, chemistry = [], []
            for i, sid in enumerate(sids, 1):
                if slide is not None and i != slide:
                    continue
                part = rels[sid.get(R + "id")][0]
                for frame in xml(z, part).iter(P + "graphicFrame"):
                    obj = frame.find(".//" + P + "oleObj")
                    if obj is None:
                        continue
                    key = str(i) + "/" + frame.find(".//" + P + "cNvPr").get("name", "")
                    program = obj.get("progId", "").lower()
                    if program.startswith("origin"):
                        origin.append(key)
                    elif program.startswith("chemdraw"):
                        chemistry.append(key)
            return {
                "slides": len(sids),
                "panels": len(origin),
                "origin": origin[:limit],
                "molecules": len(chemistry),
                "chemdraw": chemistry[:limit],
            }
        from edit_native import _shapes

        matches = []
        if not find.strip():
            raise ValueError("Use non-empty search text")
        hits = 0
        for i, sid in enumerate(sids, 1):
            if slide is not None and slide != i:
                continue
            part = rels[sid.get(R + "id")][0]
            for row, shape in _shapes(xml(z, part)):
                text = row["text"] or ""
                if (
                    find.casefold()
                    not in (
                        row["name"]
                        + " "
                        + text
                        + " "
                        + str(row["metadata"].get("id", ""))
                    ).casefold()
                ):
                    continue
                hits += 1
                if len(matches) < limit:
                    result = {
                        "slide": i,
                        "shape_id": row["shape_id"],
                        "name": row["name"],
                    }
                    if row["parent_path"]:
                        result["within"] = row["parent_path"][0]["name"]
                    if text:
                        result["text"] = text[:160]
                    matches.append(result)
        return {"hits": hits, "matches": matches}


def extract_panel(pptx, key, expected, output):
    """Extract one fingerprinted embedded project without activating Office or Origin."""
    from tempfile import TemporaryDirectory
    from zipfile import ZipFile

    from origin_package import contents

    if output.suffix.lower() != ".opju" or output.exists() or output.is_symlink():
        raise ValueError("Provide a new OPJU path")
    row = scan(pptx).get(key)
    if row is None or row["contents_sha256"] != expected:
        raise ValueError("Unknown panel or stale contents_sha256. Inspect the current deck.")
    with ZipFile(pptx) as package:
        binary = contents(package.read(row["ole"]))
    if digest(binary) != expected or not binary.startswith(b"CPYUA"):
        raise ValueError("Panel changed or unsupported Origin project storage")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as folder:
        candidate = Path(folder) / "extracted.opju"
        candidate.write_bytes(binary)
        os.link(candidate, output)
    return {"key": key, "contents_sha256": expected, "project": str(output), "data_verified": False}


def compare(before, after, *, preserve=False, edited=()):
    a, b = scan(before), scan(after)
    changes = {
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
    if preserve or edited:
        allowed = set(edited)
        if not a:
            raise ValueError("No original Origin objects. Check the pre-edit source.")
        if allowed - a.keys():
            raise ValueError(f"Unknown original Origin keys: {sorted(allowed - a.keys())}")
        for key, fields in changes.items():
            if fields and (key not in allowed or set(fields) - {"contents_sha256", "ole_sha256", "emf_sha256"}):
                raise ValueError(f"Unexpected Origin change: {key} {fields}")
        # Reject a stale project/preview pair before assessing ownership of a
        # candidate that could otherwise be accepted. Both checks are required.
        for key in allowed:
            if not {"contents_sha256", "emf_sha256"}.issubset(changes[key]):
                raise ValueError(f"Expected both Origin project and preview to change: {key}")
        # A diff of the Origin inventory alone cannot catch an ordinary graphic
        # sharing the candidate's changed EMF. A properly isolated new part is fine.
        if allowed:
            from zipfile import ZipFile
            from origin_package import private_targets
            from origin_alternate_views import attest
            prior_views, current_views = {}, {}
            with ZipFile(before) as z:
                attest(z, allowed, a, coverage=prior_views)
            with ZipFile(after) as z:
                private_targets(z, allowed, b, paired_previews=True, coverage=current_views)
            if prior_views != current_views:
                raise ValueError("Selected Origin alternate picture representation added or removed")
    return changes


def _check_embedded_line_group(op, graph, panel, bound):
    """Strict check only for an explicitly requested new shared-X grouped OLE bundle."""
    from openpyxl.utils import get_column_letter
    from origin_native import grouped_long_names
    from origin_legend import legend_rows
    table=bound["table"]; cols=table["columns"]
    expected=["PanelData_"+get_column_letter(i) for i in range(2,len(cols)+1)]
    group=panel.get("native_line_group") or {}
    if (panel.get("group_curves")!="require" or panel.get("kind")!="line"
            or group.get("datasets")!=expected or len(group.get("colors",[]))!=len(expected)
            or panel.get("sheet")!=table.get("sheet") or panel["check"].get("numbers_sha256")!=table["numbers_sha256"]):
        raise ValueError("Embedded grouped curve source, data or series binding differs from the declared table")
    long_names=grouped_long_names(cols)  # stale bindings must not corroborate two identical legend names
    sheet=op.find_sheet("w","[PanelData]1")
    if sheet is None or list(sheet.get_labels("L"))!=long_names:
        raise ValueError("Embedded graph does not expose the original PanelData worksheet and source long names")
    graph.activate();layer=graph[0];layer.activate()
    label=layer.label("Legend")
    linked=legend_rows(panel,label.text) if label and op.lt_float("legend.show")==1 else None
    if not linked or len(linked)!=len(expected) or " ".join(linked).split()!=label.text.split():
        raise ValueError("Embedded legend is not visibly linked to every original series in source order")
    return {"datasets":expected,"colors":group["colors"],"source_series":cols[1:],
            "legend_entries":linked,"worksheet":"[PanelData]1",
            **({"source_worksheet":table["sheet"]} if "sheet" in table else {})}


def recover(folder, output, *, required_group=None):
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
    if required_group is not None and (set(rows)!={"1/panel1"} or len(report["figures"])!=1
            or len(report["figures"][0]["panels"])!=1):
        raise ValueError("Expected exactly one newly built, embedded Origin line-group panel")
    output.mkdir(parents=True, exist_ok=False)
    checks = {}
    with origin_session() as op:
        with ZipFile(deck) as z:
            for i, sheet in enumerate(report["figures"], 1):
                for p in sheet["panels"]:
                    if artwork(p):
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
                    if required_group is not None and (p.get("source_sha256")!=required_group["source_sha256"]
                            or "numbers_sha256" not in p["check"]):
                        raise ValueError("The grouped embedded panel lacks its frozen source/data identity")
                    if "numbers_sha256" not in p["check"]:
                        checks[key] = (
                            "stream extracted, external graph datasets unverified"
                        )
                        continue
                    src = folder / report["source_base"] / p["source"]
                    if digest(src.read_bytes()) != p["source_sha256"]:
                        raise ValueError(f"{key}: source changed")
                    graph=reopen(op,project,p["graph"])
                    verify_axes(graph,p,op=op)
                    extra=(_check_embedded_line_group(op,graph,p,required_group)
                           if required_group is not None else None)
                    data = recover_table(op, src, p)
                    if extra and list(data.shape)!=[required_group["table"]["rows"],len(required_group["table"]["columns"])]:
                        raise ValueError("Embedded data dimensions do not match the frozen grouped table")
                    np.savetxt(
                        output / f"values_{name}.csv", data, delimiter=",", fmt="%.17g"
                    )
                    checks[key] = dict(
                        compared=int(np.isfinite(data).sum()), equal=True,
                        **({"group":extra,"contents_sha256":row["contents_sha256"]} if extra else {})
                    )
        dump(output / "verification.json", checks)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for name, args in [
        ("analyze", "config folder"),
        *((name, "config folder") for name in ("scenes", "micro", "fields")),
        ("organic", "config output"),
        ("relink", "pptx output"),
        ("layout", "config output"),
        ("edit", "project config output"),
        ("undo", "edited original output"),
        ("export", "project folder"),
        ("inventory", "project"),
        ("extract-style", "project output"),
        ("extract-panel", "pptx output"),
        ("compare", "before after"),
        ("build", "config folder"),
        ("projects", "config folder"),
        ("recover", "folder output"),
        ("review", "config output"),
        ("restyle", "config report folder"),
        ("inspect", "pptx"),
        ("print", "pptx folder"),
        ("preview", "pptx folder"),
        ("preview-batch", "config folder"),
        ("patch", "pptx config output"),
        ("molecule", "pptx output"),
        ("replace", "base donor pairs output"),
    ]:
        p = sub.add_parser(name)
        if name in ("export", "projects"):
            p.add_argument(
                "--formats", default="pdf,tif,png" if name == "export" else None
            )
            p.add_argument("--width-mm", type=float, required=name == "export")
            p.add_argument("--dpi", type=int, choices=(300, 600), default=600)
        if name == "projects":
            p.add_argument(
                "--reuse", type=Path, help="Previous trusted projects output"
            )
        if name == "export":
            p.add_argument("--graph")
            p.add_argument("--layout", action="store_true")
        if name in ("analyze", "micro", "fields"):
            p.add_argument(
                "--build",
                type=Path,
                help="Build the resulting request into a new directory",
            )
        if name in ("build", "analyze", "micro", "fields"):
            p.add_argument("--purpose", choices=["auto", "paper", "si", "presentation"])
        if name in ("inspect", "inventory"):
            granularity = p.add_mutually_exclusive_group()
            granularity.add_argument(
                "--summary",
                action="store_true",
                help="Legacy Origin project counts with payload hashes"
                if name == "inspect"
                else "Concise counts (default)",
            )
            granularity.add_argument(
                "--full", action="store_true", help="Full Origin bindings and metadata"
            )
            if name == "inventory":
                granularity.add_argument("--objects", action="store_true",
                                         help="Inspect layers, objects and worksheets in one project")
        if name == "print":
            p.add_argument(
                "--slide",
                type=int,
                action="append",
                help="One-based. Default to all visible slides.",
            )
            p.add_argument(
                "--width-mm",
                type=float,
                help="Printed width. Defaults to the slide width.",
            )
            p.add_argument(
                "--formats", default="pdf", help="Comma-separated pdf, png, tif"
            )
            p.add_argument("--dpi", type=int, choices=(300, 600), default=600)
            p.add_argument(
                "--reuse", type=Path, help="Prior trusted print output with PDFs"
            )
            p.add_argument(
                "--keep-host-images",
                action="store_true",
                help="Keep PowerPoint's compressed images, even for plain embedded PNGs.",
            )
        if name in ("preview", "preview-batch", "print"):
            p.add_argument(
                "--quick",
                action="store_true",
                help="Windows only. Return verified files before Office cleanup finishes.",
            )
        if name == "preview":
            p.add_argument(
                "--slide",
                type=int,
                action="append",
                help="Export only this one-based slide on Windows. Repeat for more.",
            )
            p.add_argument(
                "--width-px",
                type=int,
                default=2400,
                help="Target width. On macOS use the nearest integer DPI.",
            )
            p.add_argument(
                "--roundtrip", action="store_true", help="Also save a PowerPoint copy."
            )
        if name == "extract-panel":
            p.add_argument("--key", required=True, help="Slide/object key from inspect --full")
            p.add_argument("--contents-sha256", required=True)
        if name == "compare":
            p.add_argument("--preserve", action="store_true", help="Require unchanged original Origin objects")
            p.add_argument("--edited", action="append", default=[], help="Only these panel keys may change project and preview")
        if name == "inspect":
            p.add_argument(
                "--find", help="Find native objects by name, text, or semantic ID"
            )
            p.add_argument("--slide", type=int)
            p.add_argument("--limit", type=int, default=12)
        if name == "patch":
            p.add_argument("--expected-sha256")
        if name == "relink":
            p.add_argument("--slide", type=int, help="One-based slide number")
        if name == "molecule":
            p.add_argument(
                "--key",
                required=True,
                help="Slide number/name of existing ChemDraw object",
            )
            p.add_argument("--smiles", required=True)
            p.add_argument(
                "--keep-core",
                action="store_true",
                help="Constrain the common scaffold to the existing CDX coordinates",
            )
            p.add_argument(
                "--match", help="Expected current SMILES, including stereochemistry"
            )
        if name == "extract-style":
            p.add_argument("--graph")
            p.add_argument("--layer", type=int, default=0)
            p.add_argument("--include-colors", action="store_true")
        if name == "replace":
            p.add_argument("--donor-box", action="store_true")
        for field in args.split():
            p.add_argument(
                field, type=Path, **({"nargs": "+"} if name == "inventory" else {})
            )
    a = parser.parse_args()
    if a.action in ("scenes", "micro", "fields"):
        from importlib import import_module

        if a.action != "scenes" and a.purpose and not a.build:
            parser.error("--purpose needs --build")
        import_module("visual_" + a.action).run(a.config, a.folder)
        if a.action != "scenes" and a.build:
            recipe = a.folder / "compose.json"
            if not recipe.exists() or a.build.suffix.lower() == ".opju":
                recipe = a.folder / "request.json"
            if not recipe.is_file():
                parser.error("The selected operation produced no graph request")
            build(recipe, a.build, a.purpose)
    elif a.action == "relink":
        from organic_links import relink

        print(json.dumps(relink(a.pptx, a.output, a.slide)))
    elif a.action == "organic":
        from organic_synthesis import build as build_organic

        print(json.dumps(build_organic(read(a.config), a.output, root=a.config.parent)))
    elif a.action == "print":
        from figure_print import print_figures

        options = dict(
            slides=a.slide,
            width_mm=a.width_mm,
            formats=a.formats.split(","),
            dpi=a.dpi,
            reuse=str(a.reuse) if a.reuse else None,
            restore=not a.keep_host_images,
        )
        if a.quick:
            from figure_panels import quick_preview

            result = quick_preview(a.pptx, a.folder, _print=True, **options)
        else:
            result = print_figures(a.pptx, a.folder, **options)
        print(json.dumps(result))
    elif a.action in ("preview", "preview-batch") and a.quick:
        from figure_panels import quick_preview

        options = {}
        if a.action == "preview":
            options = dict(width=a.width_px, roundtrip=a.roundtrip, slides=a.slide)
        source = a.config if a.action == "preview-batch" else a.pptx
        print(json.dumps(quick_preview(source, a.folder, **options)))
    elif a.action == "preview-batch":
        from figure_panels import preview_batch

        print(json.dumps(preview_batch(a.config, a.folder), ensure_ascii=False))
    elif a.action == "preview":
        from figure_panels import preview

        details = preview(
            a.pptx, a.folder, width=a.width_px, roundtrip=a.roundtrip, slides=a.slide
        )
        print(
            json.dumps(
                {
                    "pages": details["page_count"],
                    "powerpoint": details["powerpoint_version"],
                    "saved_copy": details["powerpoint_saved_roundtrip"],
                }
            )
        )
    elif a.action == "patch":
        from edit_native import patch_pptx

        report = patch_pptx(a.pptx, a.output, read(a.config), a.expected_sha256)
        print(
            json.dumps(
                {"changed": len(report["changes"]), "parts": report["changed_parts"]},
                ensure_ascii=False,
            )
        )
    elif a.action == "molecule":
        from chemdraw_update import substitute

        print(
            json.dumps(
                substitute(
                    a.pptx,
                    a.key,
                    a.smiles,
                    a.output,
                    match=a.match,
                    keep_core=a.keep_core,
                ),
                ensure_ascii=False,
            )
        )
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
    elif a.action == "projects":
        from origin_batch import projects

        print(
            json.dumps(
                projects(
                    a.config,
                    a.folder,
                    formats=a.formats.split(",") if a.formats else None,
                    width_mm=a.width_mm,
                    dpi=a.dpi,
                    reuse=a.reuse,
                ),
                ensure_ascii=False,
            )
        )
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
        if a.objects and len(a.project) != 1:
            parser.error("--objects requires one project")
        result = inventory(a.project[0], objects=True) if a.objects else batch_inventory(a.project, summary=not a.full)
        print(json.dumps(result, ensure_ascii=False, indent=2 if a.full else None))
    elif a.action == "extract-style":
        from origin_style import extract

        extract(a.project, a.output, a.graph, a.layer, a.include_colors)
    elif a.action == "extract-panel":
        print(json.dumps(extract_panel(a.pptx, a.key, a.contents_sha256, a.output)))
    elif a.action == "compare":
        print(json.dumps(compare(a.before, a.after, preserve=a.preserve, edited=a.edited), ensure_ascii=False, indent=2))
    elif a.action == "build":
        result = build(a.config, a.folder, a.purpose)
        if result:
            print(json.dumps(result, allow_nan=False))
    elif a.action == "recover":
        recover(a.folder, a.output)
    elif a.action == "inspect":
        if a.limit < 1 or a.full and (a.find is not None or a.slide is not None):
            parser.error(
                "--limit must be positive. Use --full without --find or --slide"
            )
        result = inspect_deck(
            a.pptx,
            full=a.full,
            find=a.find,
            slide=a.slide,
            limit=a.limit,
            summary=a.summary,
        )
        print(json.dumps(result, indent=2 if a.full else None, ensure_ascii=False))
    else:
        if a.output.suffix.lower() != ".pptx":
            parser.error("Provide a new .pptx path")
        result = replace(
            a.base, a.donor, read(a.pairs), a.output, donor_box=a.donor_box
        )
        print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
