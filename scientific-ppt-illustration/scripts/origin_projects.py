# SPDX-License-Identifier: MIT
"""Work on disposable project copies. Only publish checked, new outputs."""

import json
import math
import re
import shutil
from contextlib import contextmanager, nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory

from origin_package import digest


def number(v, lo, hi):
    if type(v) not in (float, int) or not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError(f"Expected finite value in [{lo},{hi}]")
    return v


def index(values, i):
    if type(i) is not int or not 0 <= i < len(values):
        raise ValueError("Invalid zero-based index")
    return values[i]


@contextmanager
def workspace(output, *, session=None):
    from origin_session import origin_session

    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    active = origin_session() if session is None else nullcontext(session)
    folder = TemporaryDirectory(dir=output.resolve().parent)
    try:
        with active as op:
            yield op, Path(folder.name)
    except BaseException as original:
        try:
            folder.cleanup()
        except OSError as cleanup:
            if hasattr(original, "add_note"):
                original.add_note(f"Origin temporary directory cleanup failed: {cleanup}")
        raise
    else:
        folder.cleanup()


def stage(path, folder):
    if path.suffix.lower() not in (".opj", ".opju"):
        raise ValueError("Expected a trusted Origin project")
    copy = folder / f"source{len(list(folder.glob('source*')))}{path.suffix.lower()}"
    shutil.copyfile(path, copy)
    return copy


def publish(project, output):
    if output.suffix.lower() != ".opju":
        raise ValueError("Provide a new OPJU path")
    from delivery_check import require

    require(project)
    with project.open("rb") as src, output.open("xb") as dst:
        shutil.copyfileobj(src, dst)


def column_formulas(sheet):
    # get_labels("F") reads a user parameter named F in originpro, not Fx.
    # Read the column property used by WSheet.set_formula on supported versions.
    return [sheet.obj[j].GetStrProp("formula") for j in range(sheet.cols)]


def worksheet_rows(op):
    for book in op.pages("w"):
        for sheet in book:
            if sheet.rows:
                yield (
                    book.name,
                    sheet.name,
                    sheet.get_labels("L"),
                    column_formulas(sheet),
                    [sheet.to_list(j) for j in range(sheet.cols)],
                )


def links(layer):
    return tuple(layer.get_int(k) for k in ("link", "x.link", "y.link"))


def group_members(plots, i):
    if not plots[i].group:
        return []
    while i and plots[i].group > 1:
        i -= 1
    if plots[i].group != 1:
        raise ValueError("Unknown group structure")
    names = [plots[i].name]
    for p in plots[i + 1 :]:
        if p.group <= 1:
            break
        names.append(p.name)
    return names


def fingerprint(op, *, ignore_values=()):
    import numpy as np

    plots = sorted(
        (g.name, [(links(l), [(p.name, p.group) for p in l.plot_list()]) for l in g])
        for g in op.graph_list("p")
    )
    # Hash one column/plane at a time. Mixed matrix depths can use different
    # element types and stacking them can silently coerce or round values.
    rows = []
    for book in op.pages("w"):
        for sheet in book:
            labels = [sheet.get_labels(k) for k in ("G", "L", "F", "U", "C")]
            labels.append(column_formulas(sheet))
            columns = [
                None if (book.name, sheet.name, j) in ignore_values
                else digest(json.dumps(sheet.to_list(j), default=str).encode())
                for j in range(sheet.cols)
            ]
            rows.append((book.name, sheet.name, sheet.rows, labels, columns))
    matrices = []
    for book in op.pages("m"):
        for sheet in book:
            planes = []
            for i in range(sheet.depth):
                values = np.ascontiguousarray(sheet.to_np2d(i))
                if values.dtype.kind not in "iufc":
                    raise ValueError("Unsupported matrix storage")
                planes.append(
                    (values.shape, str(values.dtype), digest(values.tobytes()))
                )
            matrices.append(
                (
                    book.name,
                    sheet.name,
                    tuple(sheet.xymap),
                    sheet.get_labels("L"),
                    sheet.get_labels("C"),
                    planes,
                )
            )
    if not rows and not matrices:
        raise ValueError("Require a worksheet or numeric matrix")
    return digest(
        json.dumps([plots, sorted(rows), sorted(matrices)], default=str).encode()
    )


def resolve_patch(config, base):
    """Use an extracted style as defaults only for explicitly selected properties."""
    from origin_style import load_profile

    config = dict(config)
    if "style_source" not in config:
        return config
    record = json.loads(
        (base / config.pop("style_source")).read_text(encoding="utf-8-sig")
    )
    profile = load_profile(record)
    fields = config.pop("style_fields", [])
    if not fields and not any("style_from" in p for p in config.get("plots", [])):
        raise ValueError("Select style_fields or per-plot style_from")
    if (
        not isinstance(fields, list)
        or set(fields) - {"font", "tick_pt", "title_pt", "axis_pt"}
        or set(fields) - profile.keys()
    ):
        raise ValueError("Select available font, tick_pt, title_pt or axis_pt fields")
    config["style"] = {k: profile[k] for k in fields} | config.get("style", {})
    changes = []
    for patch in config.get("plots", []):
        item = dict(patch)
        if "style_from" in item:
            src = item.pop("style_from")
            keys = src["fields"]
            if (
                set(src) != {"index", "fields"}
                or not keys
                or set(keys) - {"line_pt", "symbol_size", "color"}
            ):
                raise ValueError("Specify plot style index and supported fields")
            template = index(record["observed"]["plots"], src["index"])
            if set(keys) - template.keys():
                raise ValueError(
                    "Missing plot style. Extract colors explicitly if needed."
                )
            item = {k: template[k] for k in keys} | item
        changes.append(item)
    config["plots"] = changes
    return config


def patch_graph(graph, config, verify, op=None):
    if not config.keys() <= {
        "graph",
        "layer",
        "plots",
        "x",
        "y",
        "legend",
        "linked",
        "group_palette",
        "levels",
        "contours",
        "style",
    }:
        raise ValueError("Unknown edit option")
    layer = index(graph, config.get("layer", 0))
    layer.activate()
    parent, xlink, ylink = links(layer)
    if layer.get_int("unit") == 7 or parent:
        if (
            config.get("linked") is not True
            or not 1 <= parent <= len(graph)
            or parent == config.get("layer", 0) + 1
        ):
            raise ValueError("Specify linked=true for a known parent")
        for axis, link in (("x", xlink), ("y", ylink)):
            if link and "range" in config.get(axis, {}):
                raise ValueError("Change a linked range on its parent")
    elif config.get("linked"):
        raise ValueError("Selected layer is not linked")
    plots = layer.plot_list()
    seen = set()
    changes = 0

    def apply(actual, value, setter):
        nonlocal changes
        changes += 1
        if not verify:
            setter(value)
        elif isinstance(value, (int, float)):
            if not math.isclose(actual, value, rel_tol=1e-5, abs_tol=1e-6):
                raise ValueError(f"Read-back mismatch {actual} vs {value}")
        elif actual != value:
            raise ValueError(f"Read-back mismatch {actual} vs {value}")

    style = config.get("style", {})
    if style:
        from origin_native import style_graph

        if "font" in style:
            family = style["font"]
            if not isinstance(family, str) or not re.fullmatch(r"[\w .-]+", family):
                raise ValueError("Invalid font family")
            font_id = op.lt_float(f"font({family})")
            if not math.isfinite(font_id) or font_id <= 0:
                raise ValueError("Unknown Origin font")

        if style.keys() - {"font", "tick_pt", "axis_pt", "title_pt"}:
            raise ValueError("Use supported layer metrics")
        for key, v in style.items():
            if key != "font":
                number(v, 0.01, 200)
        if not verify:
            style_graph(op, [layer], style)
        else:
            # Read without normalizing layer units. Linked layers stay linked.
            for axis in ("x", "y", "x2", "y2"):
                for key, prop in (
                    ("tick_pt", "label.pt"),
                    ("axis_pt", "thickness"),
                    ("font", "label.font"),
                ):
                    if key in style:
                        expected = (
                            style[key]
                            if key != "font"
                            else op.lt_float(f"font({style[key]})")
                        )
                        apply(op.lt_float(f"layer.{axis}.{prop}"), expected, None)
            for key, prop in (("title_pt", "fsize"), ("font", "font")):
                if key in style:
                    titles = [
                        t
                        for name in ("XB", "YL", "XT", "YR")
                        if (t := layer.label(name))
                    ]
                    if not titles and key == "title_pt":
                        raise ValueError("Missing axis titles")
                    for title in titles:
                        expected = (
                            style[key]
                            if key != "font"
                            else op.lt_float(f"font({style[key]})")
                        )
                        apply(title.get_float(prop), expected, None)
        changes += 1
    from origin_changes import contour, followers, range_matches

    if "group_palette" in config:
        from origin_series import native_line_group

        if op is None or config.get("layer", 0) != 0 or parent:
            raise ValueError("An unlinked primary line group and native Origin session are required")
        native_line_group(op, graph, config["group_palette"], verify=verify, replace=True)
        changes += 1
    contours = config.get("contours", [])
    if "levels" in config:
        if len(plots) != 1 or contours:
            raise ValueError("Select contours by index and dataset")
        contours = [{"index": 0, "dataset": plots[0].name, "levels": config["levels"]}]
    for spec in contours:
        contour(plots, spec, verify)
        changes += 1
    for spec in config.get("plots", []):
        if spec.keys() - {
            "index",
            "dataset",
            "color",
            "line_pt",
            "line_style",
            "symbol_size",
            "group",
        }:
            raise ValueError("Unknown plot property")
        i = spec["index"]
        p = index(plots, i)
        if i in seen or p.name != spec["dataset"]:
            raise ValueError("Ambiguous or stale dataset selection")
        if group_members(plots, i) != spec.get("group", []):
            raise ValueError("Specify the ordered dataset names of the entire group")
        seen.add(i)
        if "color" in spec:
            color = spec["color"]
            if not re.fullmatch("#[a-fA-F0-9]{6}", color):
                raise ValueError("Expected #RRGGBB")
            apply(
                "#{:02X}{:02X}{:02X}".format(*tuple(p.color)),
                color.upper(),
                lambda v, p=p: setattr(p, "color", v),
            )
        if "line_style" in spec:
            style_id = spec["line_style"]
            if type(style_id) is not int or not 1 <= style_id <= 5:
                raise ValueError("Use an Origin line style index from 1 through 5")
            apply(
                p.get_int("line.type"),
                style_id,
                lambda v, p=p: p.set_int("line.type", v),
            )
        for key, prop in (("line_pt", "line.width"), ("symbol_size", "symbol.size")):
            if key in spec:
                apply(
                    p.get_float(prop),
                    number(spec[key], 0.01, 200),
                    lambda v, prop=prop, p=p: p.set_float(prop, v),
                )
    for axis, label in (
        ("x", "XB"),
        ("y", "YR" if parent and layer.label("YR") else "YL"),
    ):
        opts = config.get(axis, {})
        if opts.keys() - {"range", "title", "followers"}:
            raise ValueError("Unknown axis option")
        followers(graph, config.get("layer", 0), axis, opts, verify)
        if "title" in opts:
            from origin_native import origin_text

            t = layer.label(label)
            if not t:
                raise ValueError("Axis title absent")
            apply(
                t.text, origin_text(opts["title"]), lambda v, t=t: setattr(t, "text", v)
            )
        if "range" in opts:
            low, high = [number(v, -1e30, 1e30) for v in opts["range"]]
            if low >= high or (layer.axis(axis).scale == 2 and low <= 0):
                raise ValueError("Invalid limits")
            if verify:
                if not range_matches(getattr(layer, axis + "lim"), (low, high)):
                    raise ValueError("Axis read-back mismatch")
            else:
                getattr(layer, "set_" + axis + "lim")(low, high)
            changes += 1
    if "legend" in config:
        legend = layer.label("Legend")
        if not legend:
            raise ValueError("Missing legend")
        for prop, value in zip(("left", "top"), config["legend"], strict=True):
            apply(
                legend.get_float(prop),
                round(number(value, 0, 1e6)),
                lambda v, prop=prop: legend.set_float(prop, v),
            )
    if not changes:
        raise ValueError("No edits specified")


def receipt(output):
    return output.with_suffix(output.suffix + ".undo.json")


def undo(edited, original, output):
    """Restore exact original bytes without opening, overwriting or trusting stored paths."""
    record = json.loads(receipt(edited).read_text(encoding="utf-8"))
    if (
        record.get("format") != "origin-edit-1"
        or edited.suffix.lower() != ".opju"
        or original.suffix.lower() not in (".opj", ".opju")
        or output.suffix.lower() != original.suffix.lower()
        or digest(edited.read_bytes()) != record["after"]
    ):
        raise ValueError("Changed edited project or invalid restore target")
    data = original.read_bytes()
    if digest(data) != record["before"]:
        raise ValueError("Original project changed")
    with output.open("xb") as f:
        f.write(data)


def graph_guards(op, graphs, plan):
    from origin_revision import invariants

    result = {}
    for name, graph in graphs.items():
        graph.activate()
        graph[0].activate()
        layers = plan.get(name, {})
        patch = {"changes": list(layers.values())} if layers else {}
        for i, layer in enumerate(invariants(op, graph, patch)):
            for category, fields in zip(
                ("plots", "labels", "axes", "geometry", "limits"), layer, strict=True
            ):
                result[f"{name}/{i}/{category}"] = digest(
                    json.dumps(fields, default=str).encode()
                )
    return result


def transaction(op, graphs, plan, verify):
    for name, layers in plan.items():
        graph = graphs[name]
        graph.activate()
        for item in layers.values():
            patch_graph(graph, item, verify, op)
        if not verify:
            op.lt_exec("doc -uw;")


def edit(source, config, output, *, base=None, guard_group_width=False):
    from origin_changes import by_layer, split
    from origin_native import reopen

    config = dict(config)
    pin = config.pop("source_sha256", None)
    items = [resolve_patch(p, base or source.parent) for p in split(config)]
    journal = receipt(output)
    if journal.exists():
        raise FileExistsError(journal)
    with workspace(output) as (op, d):
        staged = stage(source, d)
        original = digest(staged.read_bytes())
        if pin is not None and pin != original:
            raise ValueError("Source digest changed")
        first = reopen(op, staged, items[0].get("graph"))
        name = first.name
        graphs = {g.name: g for g in op.graph_list("p")}
        by_graph = {}
        for part in items:
            key = part.get("graph", name)
            if key not in graphs or ("graph" not in part and len(graphs) != 1):
                raise ValueError("Supply the exact graph name for each edit")
            by_graph.setdefault(key, []).append(part)
        plan = {key: by_layer(parts) for key, parts in by_graph.items()}
        before = fingerprint(op)
        protected = graph_guards(op, graphs, plan)
        if guard_group_width:
            from origin_group_width import extra_state
            saved_line_state = extra_state(op, graphs, config)
        transaction(op, graphs, plan, False)
        result = d / "edited.opju"
        if not op.save(str(result)):
            raise ValueError("Origin save failed")
        reopen(op, result, name)
        pages = {g.name: g for g in op.graph_list("p")}
        if pages.keys() != graphs.keys() or fingerprint(op) != before:
            raise ValueError(
                "Data, worksheet formula, matrix map, layer link or plot group changed"
            )
        transaction(op, pages, plan, True)
        if guard_group_width and extra_state(op, pages, config) != saved_line_state:
            raise ValueError("Native line worksheet bindings, row ranges or group color increments changed")
        after = graph_guards(op, pages, plan)
        changed = [
            k
            for k in sorted(protected.keys() | after.keys())
            if protected.get(k) != after.get(k)
        ]
        if changed:
            raise ValueError(f"Unexpected changes outside edit scope: {changed[:8]}")
        op.new()
        if digest(source.read_bytes()) != original:
            raise ValueError("Source changed during edit")
        record = {
            "format": "origin-edit-1",
            "before": original,
            "after": digest(result.read_bytes()),
            "graph": name,
            "layer": items[0].get("layer", 0),
            "data_sha256": before,
            "verified_layers": {k: list(v) for k, v in plan.items()},
            "protected_sha256": digest(json.dumps(protected, sort_keys=True).encode()),
            "request_sha256": digest(json.dumps(config, sort_keys=True).encode()),
        }
        if guard_group_width:
            group = config["groups"][0]
            record["native_group_width"] = {
                "graph": name, "layer": config["layer"], "index": group["index"],
                "datasets": list(group["datasets"]), "line_pt": group["members"][0]["line_pt"],
                "verification": "stored member widths read back after reopen; no visual rendering or PPT/OLE write-back",
            }
        with journal.open("x", encoding="utf-8") as f:
            json.dump(record, f, indent=2)
        try:
            publish(result, output)
        except Exception:
            journal.unlink()
            raise
        return record


def frame(op, g):
    g.activate()
    g[0].activate()
    n = op.lt_float
    old = int(n("layer.unit"))
    if old == 7:
        raise ValueError("Cannot anchor on a linked layer")
    try:
        op.lt_exec("layer.unit=1;")
        x, y, w, h = [n("layer." + k) / 100 for k in ("left", "top", "width", "height")]
        if min(x, y) < 0 or min(w, h) <= 0 or max(x + w, y + h) > 1.0001:
            raise ValueError("Axis frame outside graph")
        return x, y, w, h, n("page.width") / n("page.height")
    finally:
        op.lt_exec(f"layer.unit={old};")


def aligned_boxes(frames, cw, ch):
    # Margins in multiples of frame width/height, common across the entire grid.
    left, top, right, bottom = [
        max(v)
        for v in zip(
            *[
                (x / w, y / h, (1 - x - w) / w, (1 - y - h) / h)
                for x, y, w, h, _ in frames
            ]
        )
    ]
    aspect = frames[0][2] * frames[0][4] / frames[0][3]
    height = min(ch / (1 + top + bottom), cw / (aspect * (1 + left + right)))
    width = height * aspect
    if min(width, height) < 80:
        raise ValueError("Insufficient room for aligned axes")
    x0 = (cw - width * (1 + left + right)) / 2 + left * width
    y0 = (ch - height * (1 + top + bottom)) / 2 + top * height
    boxes = []
    for x, y, w, h, ratio in frames:
        pw, ph = width / w, height / h
        if abs(pw / ph / ratio - 1) > 0.001:
            raise ValueError(
                "Frame aspect mismatch, use page alignment or matching templates"
            )
        boxes.append((x0 - pw * x, y0 - ph * y, pw, ph))
    return boxes, (x0, y0, x0 + width, y0 + height)


@contextmanager
def _close_failed_layout(op):
    # A nested lease does not exit Origin. Release the disposable project
    # before TemporaryDirectory attempts to remove its OPJU on Windows.
    try:
        yield
    except BaseException as original:
        try:
            op.new()
        except Exception as close:
            if hasattr(original, "add_note"):
                original.add_note(f"Cannot close disposable Origin layout: {close}")
        raise


def layout(config, base, output):
    from origin_native import reframe

    import secrets
    import sys
    import origin_layout_bindings as bindings

    panels, prior = bindings.plan(config, base)
    if bindings.sidecar(output).exists():
        raise FileExistsError(bindings.sidecar(output))
    if output.suffix.lower() != ".opju":
        raise ValueError("Provide a new OPJU path")
    if not prior:
        width, height, cols, margin, gap, cw, ch = _grid(config, panels)
    print(bindings.WARNING, file=sys.stderr)
    with workspace(output) as (op, d), _close_failed_layout(op):
        op.new()
        for filename in ("origin_layout_page.c", "origin_layout_probe.c"):
            bridge = Path(__file__).with_name(filename)
            op.set_lt_str("spiFile", str(bridge.resolve()))
            status = op.lt_float('run.LoadOC("%(spiFile$)",16)')
            if status != 0:
                reason = {1: "file not found", 2: "compile or link failed"}.get(status, "unknown error")
                raise ValueError(f"Origin C layout extension {filename}: LoadOC={status}, {reason}")
        align = config.get("align", "axes")
        if align not in ("axes", "page"):
            raise ValueError("align must be axes or page")
        template = stage(base / config["layout_from"], d) if prior else None
        graphs = bindings.prepare(op, d, base, panels, template)
        if prior:
            bindings.replace(op, prior, panels)
            bindings.finish(op, d, output, prior)
            return
        record = {"schema": "FigurePage/1", "id": secrets.token_hex(12),
                  "slots": {}, "size": [width, height], "warning": bindings.WARNING}
        targets = []
        tags = []
        font = number(config.get("label_pt", 10), 4, 40)
        expected = {}
        if align == "axes":
            frames = [frame(op, g) for g in graphs]
            desired = number(
                config.get("aspect", frames[0][2] * frames[0][4] / frames[0][3]),
                0.05,
                20,
            )
            for g, (_, _, fw, fh, ar) in zip(graphs, frames, strict=True):
                if abs(fw * ar / fh / desired - 1) > 0.00045:
                    reframe(op, g, desired)
            boxes, edges = aligned_boxes([frame(op, g) for g in graphs], cw, ch)
        for i, (panel, g) in enumerate(zip(panels, graphs, strict=True)):
            ox = margin + (i % cols) * (cw + gap)
            oy = margin + (i // cols) * (ch + gap)
            if align == "axes":
                dx, dy, w, h = boxes[i]
                expected[g.name] = [
                    ox + edges[0],
                    oy + edges[1],
                    ox + edges[2],
                    oy + edges[3],
                ]
            else:
                g.activate()
                ratio = op.lt_float("page.width") / op.lt_float("page.height")
                w, h = min(cw, ch * ratio), min(ch, cw / ratio)
                dx, dy = (cw - w) / 2, (ch - h) / 2
            x, y = ox + dx, oy + dy
            tag_pos = None
            if "label" in panel:
                tx, ty = x, y
                if align == "axes":
                    tx = ox + max(0, edges[0] - _lu(12))
                    ty = oy + max(0, edges[1] - _lu(8))
                tag_pos = [round(tx), round(ty), font]
                tags.append((panel["panel_id"], panel["label"], round(tx), round(ty)))
            args = bindings.bind(record, panel, [x, y, w, h], tag_pos)
            targets.append((panel["panel_id"], args))
        op.lt_exec(
            f'pe_cd /;win -t layout Layout "FigurePage";page.unit=1;page.width={width};page.height={height};'
        )
        if op.get_lt_str("%H") != "FigurePage":
            raise ValueError("Layout name conflict")

        for key, args in targets:
            bindings.insert(op, record, key, args)
        for key, text, x, y in tags:
            bindings.add_label(op, record, key, text, x, y, font)
        bindings.inspect(op, record, verify=True, phase="creation before save")
        path = d / "figure.opju"
        if not op.save(str(path)):
            raise ValueError("Layout save failed")
        op.new()
        if not op.open(str(path)):
            raise ValueError("Cannot reopen layout")
        bindings.inspect(op, record, verify=True)
        if expected:
            errors = []
            names = {g.name: g for g in op.graph_list("p")}
            for name, target in expected.items():
                x, y, fw, fh, _ = frame(op, names[name])
                op.lt_exec("win -a FigurePage;")
                vals = []
                for k in range(1, 5):
                    op.lt_exec(
                        f'spiRC=-1;spiRC=spi_verify("FigurePage","{name}","",0,0,-{k},0);'
                    )
                    vals.append(op.lt_float("spiRC"))
                l, t, w, h = vals
                if not all(math.isfinite(v) and v >= 0 for v in vals):
                    raise ValueError("Cannot verify layout placement")
                actual = [l + x * w, t + y * h, l + (x + fw) * w, t + (y + fh) * h]
                errors.extend(
                    abs(a - b) * 0.0254 for a, b in zip(actual, target, strict=True)
                )
            if max(errors) > 0.05:
                raise ValueError("Reopened axis placement differs by more than 0.05 mm")
            print(json.dumps({"max_frame_error_mm": max(errors)}))
        op.new()
        bindings.deliver(path, output, record, publish)


def _lu(mm):
    return round(number(mm, 0, 1000) * 1000 / 25.4)


def _grid(config, panels):
    cols = config.get("columns", min(2, len(panels)))
    if (
        not 1 <= len(panels) <= 36
        or type(cols) is not int
        or not 1 <= cols <= len(panels)
    ):
        raise ValueError("Invalid grid")

    width, height = map(_lu, config["page_mm"])
    gap = _lu(config.get("gap_mm", 2))
    margin = _lu(config.get("margin_mm", 3))
    rows = math.ceil(len(panels) / cols)
    cw = (width - 2 * margin - (cols - 1) * gap) / cols
    ch = (height - 2 * margin - (rows - 1) * gap) / rows
    if min(cw, ch) < 100:
        raise ValueError("Panels too small")
    return width, height, cols, margin, gap, cw, ch
