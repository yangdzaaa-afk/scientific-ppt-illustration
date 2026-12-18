# SPDX-License-Identifier: MIT
"""Work on disposable project copies. Only publish checked, new outputs."""

import json
import math
import re
import shutil
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from origin_native import origin_text, reopen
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
def workspace(output):
    from origin_session import origin_session

    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.resolve().parent) as d, origin_session() as op:
        yield op, Path(d)


def stage(path, folder):
    if path.suffix.lower() not in (".opj", ".opju"):
        raise ValueError("Expected a trusted Origin project")
    copy = folder / f"source{len(list(folder.glob('source*')))}{path.suffix.lower()}"
    shutil.copyfile(path, copy)
    return copy


def publish(project, output):
    if output.suffix.lower() != ".opju":
        raise ValueError("Provide a new OPJU path")
    with project.open("rb") as src, output.open("xb") as dst:
        shutil.copyfileobj(src, dst)


def worksheet_rows(op):
    for book in op.pages("w"):
        for sheet in book:
            if sheet.rows:
                yield (
                    book.name,
                    sheet.name,
                    sheet.get_labels("L"),
                    sheet.get_labels("F"),
                    [sheet.to_list(j) for j in range(sheet.cols)],
                )


def fingerprint(op):
    plots = sorted(
        (g.name, [[p.name for p in l.plot_list()] for l in g])
        for g in op.graph_list("p")
    )
    rows = sorted(worksheet_rows(op))
    if not rows or list(op.pages("m")):
        raise ValueError("Editing requires a worksheet-backed project without matrices")
    return digest(json.dumps([plots, rows], default=str).encode())


def patch_graph(graph, config, verify):
    if not config.keys() <= {"graph", "layer", "plots", "x", "y", "legend"}:
        raise ValueError("Unknown edit option")
    layer = index(graph, config.get("layer", 0))
    layer.activate()
    if layer.get_int("unit") == 7:
        raise ValueError("Linked layers require manual review")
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

    for spec in config.get("plots", []):
        if spec.keys() - {"index", "dataset", "color", "line_pt", "symbol_size"}:
            raise ValueError("Unknown plot property")
        i = spec["index"]
        p = index(plots, i)
        if i in seen or p.name != spec["dataset"]:
            raise ValueError("Ambiguous or stale dataset selection")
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
        for key, prop in (("line_pt", "line.width"), ("symbol_size", "symbol.size")):
            if key in spec:
                apply(
                    p.get_float(prop),
                    number(spec[key], 0.01, 200),
                    lambda v, prop=prop, p=p: p.set_float(prop, v),
                )
    for axis, label in (("x", "XB"), ("y", "YL")):
        opts = config.get(axis, {})
        if opts.keys() - {"range", "title"}:
            raise ValueError("Unknown axis option")
        if "title" in opts:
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
                for v, target in zip(
                    getattr(layer, axis + "lim")[:2], (low, high), strict=True
                ):
                    if not math.isclose(v, target, rel_tol=1e-6, abs_tol=1e-12):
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


def edit(source, config, output):
    with workspace(output) as (op, d):
        g = reopen(op, stage(source, d), config.get("graph"))
        before = fingerprint(op)
        name = g.name
        patch_graph(g, config, False)
        result = d / "edited.opju"
        if not op.save(str(result)):
            raise ValueError("Origin save failed")
        g = reopen(op, result, name)
        patch_graph(g, config, True)
        if fingerprint(op) != before:
            raise ValueError("Worksheet, column formula or plot list changed")
        op.new()
        publish(result, output)


def layout(config, base, output):
    panels = config["panels"]
    cols = config.get("columns", 2)
    if (
        not 1 <= len(panels) <= 36
        or type(cols) is not int
        or not 1 <= cols <= len(panels)
    ):
        raise ValueError("Invalid grid")

    def lu(mm):
        return round(number(mm, 0, 1000) * 1000 / 25.4)

    width, height = map(lu, config["page_mm"])
    gap = lu(config.get("gap_mm", 2))
    margin = lu(config.get("margin_mm", 3))
    rows = math.ceil(len(panels) / cols)
    cw = (width - 2 * margin - (cols - 1) * gap) / cols
    ch = (height - 2 * margin - (rows - 1) * gap) / rows
    if min(cw, ch) < 100:
        raise ValueError("Panels too small")
    with workspace(output) as (op, d):
        bridge = Path(__file__).with_name("origin_layout_page.c")
        op.new()
        op.set_lt_str("spiFile", str(bridge.resolve()))
        if op.lt_float('run.LoadOC("%(spiFile$)",16)') != 0:
            raise ValueError("Cannot compile Origin C layout extension")
        targets = []
        tags = []
        font = number(config.get("label_pt", 10), 4, 40)
        for i, panel in enumerate(panels):
            if panel.keys() - {"source", "label"}:
                raise ValueError("Only source and optional label are supported")
            copy = stage(base / panel["source"], d)
            before = {g.name for g in op.graph_list("p")}
            op.set_lt_str("spiPath", str(copy))
            op.lt_exec('pe_cd /; doc -a "%(spiPath$)";')
            added = [g for g in op.graph_list("p") if g.name not in before]
            if len(added) != 1:
                raise ValueError("Use one graph page per input project")
            g = added[0]
            g.activate()
            if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", g.name):
                raise ValueError("Unsupported graph name")
            ratio = op.lt_float("page.width") / op.lt_float("page.height")
            w, h = min(cw, ch * ratio), min(ch, cw / ratio)
            x = margin + (i % cols) * (cw + gap) + (cw - w) / 2
            y = margin + (i // cols) * (ch + gap) + (ch - h) / 2
            if "label" in panel:
                if not re.fullmatch("[A-Za-z0-9]{1,3}", panel["label"]):
                    raise ValueError("Use a short panel label")
                tags.append((f"Tag{i + 1}", panel["label"], round(x), round(y)))
            targets.append(
                f'"FigurePage","{g.name}","Panel{i + 1}",{round(x)},{round(y)},{round(w)},{round(h)}'
            )
        op.lt_exec(
            f'pe_cd /;win -t layout Layout "FigurePage";page.unit=1;page.width={width};page.height={height};'
        )
        if op.get_lt_str("%H") != "FigurePage":
            raise ValueError("Layout name conflict")

        def invoke(func):
            for args in targets:
                op.lt_exec(f"spiRC=0;spiRC=spi_{func}({args});")
                if op.lt_float("spiRC") != 1:
                    raise ValueError(f"Layout {func} failed for {args}")

        invoke("insert")
        for tag, text, x, y in tags:
            op.lt_exec(
                f'label -s -n {tag} "{text}";{tag}.fsize={font};{tag}.attach=1;{tag}.left={x};{tag}.top={y};'
            )
        path = d / "figure.opju"
        if not op.save(str(path)):
            raise ValueError("Layout save failed")
        op.new()
        if not op.open(str(path)):
            raise ValueError("Cannot reopen layout")
        op.lt_exec("win -a FigurePage;")
        if op.get_lt_str("%H") != "FigurePage" or any(
            abs(op.lt_float("page." + k) - v) > 1
            for k, v in (("width", width), ("height", height))
        ):
            raise ValueError("Layout page changed")
        invoke("verify")
        for tag, text, x, y in tags:
            if not math.isclose(op.lt_float(tag + ".fsize"), font, abs_tol=0.05):
                raise ValueError("Layout label missing")
        op.new()
        publish(path, output)
