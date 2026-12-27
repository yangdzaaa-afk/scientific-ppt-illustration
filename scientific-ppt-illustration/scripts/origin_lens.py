# SPDX-License-Identifier: MIT
"""Native draggable circular magnifier for a shared-X Origin line plot."""

import argparse
import csv
import json
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from origin_session import origin_session
from spectral_inputs import decimal_energy, energy_coordinate

EVENT = "".join(
    f"layer2.{axis}.{edge}=SampleRing.{axis}{sign}SampleRing.d{axis}/2;"
    for axis in "xy" for edge, sign in (("from", "-"), ("to", "+"))
)
EDGE_EVENT = ("layer2.x.from=SampleRing.x1;layer2.x.to=SampleRing.x2;"
              "layer2.y.from=SampleRing.y2;layer2.y.to=SampleRing.y1;")


def axes_config(axes, columns, region=None):
    if not isinstance(axes, dict) or axes.keys() - {"x", "y"}:
        raise ValueError("Expected x/y axes")
    for axis, opts in axes.items():
        if not isinstance(opts, dict) or not isinstance(opts.get("breaks", []), list):
            raise ValueError("Use an axis object with an optional list of break pairs")
        bounds = () if region is None else (region[:2] if axis == "x" else region[2:])
        values = columns[0] if axis == "x" else [v for col in columns[1:] for v in col]
        scale = opts.get("scale", "linear")
        if opts.keys() - {"scale", "breaks"} or scale not in ("linear", "log10"):
            raise ValueError("Use linear or log10 axes and optional breaks")
        end = min(values)
        if scale == "log10" and (end <= 0 or any(v <= 0 for v in bounds)):
            raise ValueError("Logarithmic axes need positive source values")
        for a, b in opts.get("breaks", []):
            if (any(type(v) not in (int, float) for v in (a, b))
                    or not end < a < b < max(values) or any(a <= v <= b for v in bounds)):
                raise ValueError("Breaks must be ordered, disjoint and inside the data range")
            end = b


def _axes(graph, axes, *, check=False):
    for axis, opts in axes.items():
        scale = 2 if opts.get("scale") == "log10" else 1
        for layer in graph:
            layer.activate()
            if not check:
                layer.lt_exec(f"layer.{axis}.type={scale};")
                layer.rescale()
            if int(layer.axis(axis).scale) != scale:
                raise ValueError("Scale mismatch")
        main = graph[0]
        main.activate()
        breaks = opts.get("breaks", [])
        if not check and breaks:
            main.lt_exec(f"layer.{axis}.breaks.count={len(breaks)};")
        if main.get_int(f"{axis}.breaks.count") != len(breaks):
            raise ValueError("Axis break count mismatch")
        for i, pair in enumerate(breaks, 1):
            for edge, v in zip(("from", "to"), pair, strict=True):
                prop = f"{axis}.break{i}.{edge}"
                if not check:
                    main.lt_exec(f"layer.{prop}={v};")
                if not math.isclose(main.get_float(prop), v, rel_tol=1e-6):
                    raise ValueError("Axis break readback mismatch")

# The frame-relative ellipse is translated by Origin when its layer moves.
# Put it back at the old layer origin first, or the drag is counted twice.
WINDOW_EVENT = (
    "DetailRing.script=0;layer.unit=5;"
    "double spiZX=DetailRing.left;double spiZY=DetailRing.top;"
    "if(spiZX<0) spiZX=0;if(spiZY<0) spiZY=0;"
    "if(spiZX+layer.width>page.width) spiZX=page.width-layer.width;"
    "if(spiZY+layer.height>page.height) spiZY=page.height-layer.height;"
    "DetailRing.width=layer.width;DetailRing.height=layer.height;"
    "DetailRing.left=layer.left;DetailRing.top=layer.top;"
    "layer.left=spiZX;layer.top=spiZY;layer.unit=1;DetailRing.script=4;"
)


def bind_window(graph):
    """Upgrade an existing two-layer SPI lens on a disposable copy."""
    if len(graph) != 2:
        raise ValueError("Expected a two-layer SPI lens")
    verify(graph, window=False)
    detail = graph[1]
    detail.activate()
    ring = detail.label("DetailRing")
    if not ring or ring.get_int("attach") != 0 or ring.get_str("script").strip() not in ("", WINDOW_EVENT):
        raise ValueError("Expected an unmodified SPI detail ring")
    detail.lt_exec("DetailRing.script=0;layer.unit=5;"
                   "DetailRing.left=layer.left;DetailRing.top=layer.top;"
                   "DetailRing.width=layer.width;DetailRing.height=layer.height;layer.unit=1;")
    detail.lt_exec(f'DetailRing.script$="{WINDOW_EVENT}";DetailRing.script=4;')
    return verify(graph)


def _window_box(detail):
    detail.activate()
    detail.lt_exec("layer.unit=5;")
    try:
        ring = detail.label("DetailRing")
        if not ring or ring.get_int("script") != 4 or ring.get_str("script").strip() != WINDOW_EVENT:
            raise ValueError("Missing native window drag event")
        keys = ("left", "top", "width", "height")
        box = [detail.get_float(k) for k in keys]
        if any(abs(ring.get_float(k) - v) > 2 for k, v in zip(keys, box, strict=True)):
            raise ValueError("The detail ring separated from the plotting layer")
        return box
    finally:
        detail.lt_exec("layer.unit=1;")


def check_window_drag(graph):
    """Exercise window movement only on a disposable reopened project."""
    initial = verify(graph)
    detail = graph[1]
    old = _window_box(detail)
    direction = "-" if old[0] > old[2] / 5 else "+"
    detail.lt_exec(f"DetailRing.x=DetailRing.x{direction}DetailRing.dx*0.15;")
    moved = _window_box(detail)
    if (abs(moved[0] - old[0]) < old[2] * 0.1 or moved[2:] != old[2:]
            or verify(graph) != initial):
        raise ValueError("Moving the zoom window failed or changed the sampled data")
    _move_sample(graph[0])
    if verify(graph) == initial or _window_box(detail) != moved:
        raise ValueError("The sampling ring reset the moved detail window")


def _move_sample(main):
    main.activate()
    main.lt_exec("SampleRing.x=SampleRing.x+(SampleRing.x2-SampleRing.x1)*0.05;")


def _linked_state(graph):
    """Capture the actual layer bindings, not the shape names alone."""
    main, detail = graph[0], graph[1]
    region = verify(graph)
    box = _window_box(detail)
    main.activate()
    label = main.label("Legend")
    names = [p.name for p in main.plot_list()]
    entries = [line.strip() for line in label.text.splitlines() if line.strip()] if label else []
    if not names or entries != [rf"\l({i}) %({i})" for i in range(1, len(names)+1)]:
        raise ValueError("Expected a linked legend for every SPI curve")
    return dict(region=region, window=box, datasets=names, legend=entries)


def check_saved_move(source, output):
    """Exercise native events on a trusted SPI lens copy. No pointer input."""
    from hashlib import sha256
    from shutil import copyfile
    from origin_projects import fingerprint

    source, output = Path(source).absolute(), Path(output).absolute()
    if (source.suffix.lower() != ".opju" or not source.is_file()
            or output.suffix.lower() != ".opju" or output.exists() or output.is_symlink()):
        raise ValueError("Supply a trusted SPI lens and a new OPJU destination")
    original = sha256(source.read_bytes()).hexdigest()
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        copy = Path(tmp) / "source.opju"
        moved = Path(tmp) / "moved.opju"
        copyfile(source, copy)
        if sha256(copy.read_bytes()).hexdigest() != original:
            raise ValueError("Source changed before the check")
        with origin_session() as op:
            op.new()
            if not op.open(str(copy)) or len(graphs := op.graph_list("p")) != 1 or len(graphs[0]) != 2:
                raise ValueError("Expected one two-layer SPI lens")
            graph = graphs[0]
            graph.activate()
            before = _linked_state(graph)
            baseline = fingerprint(op)
            check_window_drag(graph)
            changed = _linked_state(graph)
            if not op.save(str(moved)):
                raise RuntimeError("Could not save the moved copy")
            # Release project COM proxies before replacing the project.
            del graph, graphs
            op.new()
            if not op.open(str(moved)) or fingerprint(op) != baseline:
                raise ValueError("Data, formulas or plot bindings changed")
            graph = op.graph_list("p")[0]
            graph.activate()
            reopened = _linked_state(graph)
            if changed != reopened or any(before[k] != reopened[k] for k in ("legend","datasets")):
                raise ValueError("Saved lens movement or legend did not survive reopen")
            del graph
        if sha256(source.read_bytes()).hexdigest() != original:
            raise ValueError("Source changed during the check")
        os.link(moved, output)
    return dict(source_sha256=original, output_sha256=sha256(output.read_bytes()).hexdigest(),
                method="LabTalk native move events", mouse_drag="not_tested", data_sha256=baseline,
                before=before, after=reopened)


def read_xy(source, *, normalize_energy=False, x_pick=None):
    with source.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader, [])
        x = None
        if normalize_energy and header:
            from spectral_inputs import energy_scale
            i = 0 if x_pick is None else select_columns(x_pick, len(header))[0]
            if energy_scale(header[i]) == 1000:
                x = i
        data = []
        for row in reader:
            values = list(map(float, row))
            if x is not None and x < len(row):
                values[x] = energy_coordinate(row[x], 3)
            data.append(values)
    if (not 2 <= len(header) <= 9 or len(data) < 2 or any(not s.strip() for s in header)
            or any(len(row) != len(header) or not all(map(math.isfinite, row)) for row in data)):
        raise ValueError("Supply a header and complete finite shared-X CSV with 1 to 8 Y columns")
    return header, list(zip(*data))


def select_columns(columns, count):
    """Validate a 0-based column pick: one X column followed by 1 to 8 Y columns."""
    if (not isinstance(columns, (list, tuple)) or not 2 <= len(columns) <= 9
            or any(type(c) is not int or not 0 <= c < count for c in columns)
            or len(set(columns)) != len(columns)):
        raise ValueError("columns must be 2 to 9 distinct 0-based indices: an X column followed by "
                         "1 to 8 Y columns")
    return list(columns)


def window_for_region(region, *, xlim, ylim, diameter=28.0, margin=2.0, page_ratio=0.75, prefer=None):
    """Pick a detail window ``[left, top, diameter]`` (page %) that avoids the selection.

    ``region`` is the sampling selection ``[x1, x2, y1, y2]`` in main-axis units
    (the value given to :func:`build`), ``xlim``/``ylim`` are the main-axis
    limits and ``page_ratio`` is page height / width.  Candidate corners are
    tried (``prefer`` first, then top-right, top-left, bottom-right,
    bottom-left); the first whose page box does not overlap the selection
    box (plus ``margin``) wins, otherwise the least-overlapping one.  The
    result can be passed straight to :func:`build` as ``window``.
    """
    corners = ("top-right", "top-left", "bottom-right", "bottom-left")
    if prefer is not None:
        if prefer not in corners:
            raise ValueError("prefer must be one of " + ", ".join(corners))
        corners = (prefer,) + tuple(c for c in corners if c != prefer)
    try:
        x1, x2, y1, y2 = (float(v) for v in region)
        xa, xb = (float(v) for v in xlim)
        ya, yb = (float(v) for v in ylim)
        d, m, ratio = float(diameter), float(margin), float(page_ratio)
    except (TypeError, ValueError):
        raise ValueError("Supply finite region, xlim, ylim, diameter, margin and page_ratio") from None
    if not all(math.isfinite(v) for v in (x1, x2, y1, y2, xa, xb, ya, yb, d, m, ratio)):
        raise ValueError("Supply finite region, xlim, ylim, diameter, margin and page_ratio")
    if not (xa < xb and ya < yb and x1 < x2 and y1 < y2):
        raise ValueError("Supply ordered axis limits and an ordered selection")
    if not (5.0 <= d <= 60.0 and 0.0 <= m <= 10.0 and ratio > 0):
        raise ValueError("diameter must lie in [5, 60] page %, margin in [0, 10], page_ratio > 0")
    height = d / ratio  # circle diameter expressed in page-height percent
    if height > 100.0 - 2.0 * m:
        raise ValueError("Detail window does not fit the page height; reduce diameter")

    # Selection box in page percent; y is measured from the page top so that the
    # comparison matches Origin's layer.top convention.
    def clamp(v):
        return max(0.0, min(100.0, v))

    rx1, rx2 = sorted((clamp(100.0 * (x1 - xa) / (xb - xa)), clamp(100.0 * (x2 - xa) / (xb - xa))))
    ry1, ry2 = sorted((clamp(100.0 * (1.0 - (y1 - ya) / (yb - ya))), clamp(100.0 * (1.0 - (y2 - ya) / (yb - ya)))))

    def overlap(left, top):
        ox = min(left + d + m, rx2) - max(left - m, rx1)
        oy = min(top + height + m, ry2) - max(top - m, ry1)
        return max(0.0, ox) * max(0.0, oy)

    options = {
        "top-right": (100.0 - d - m, m),
        "top-left": (m, m),
        "bottom-right": (100.0 - d - m, 100.0 - height - m),
        "bottom-left": (m, 100.0 - height - m),
    }
    best = None
    for name in corners:
        left, top = options[name]
        score = overlap(left, top)
        if score == 0.0:
            best = (left, top)
            break
        if best is None or score < best[2]:
            best = (left, top, score)
    return [round(best[0], 2), round(best[1], 2), round(d, 2)]


def install(op, graph, sheet, region, window, axes=None):
    """Install the event into a newly generated Cartesian graph."""
    left, top, diameter = window
    x1, x2, y1, y2 = region
    graph.activate()
    main = graph[0]
    main.activate()
    if len(graph) != 1 or not (x1 < x2 and y1 < y2):
        raise ValueError("Supply an ordered selection for a single main layer")
    op.set_lt_str("spiLensFile", str(Path(__file__).resolve().with_suffix(".c")))
    if op.lt_float('run.LoadOC("%(spiLensFile$)",16)') != 0:
        raise RuntimeError("Cannot load Origin shape helper")
    op.set_lt_str("spiLensFile", "")
    detail = graph.add_layer()
    detail.activate()
    for i, plot in enumerate(main.plot_list(), 1):
        clone = detail.add_plot(sheet, coly=i, colx=0, type="l")
        clone.color = plot.color
        clone.set_float("line.width", 2.5)
    height = diameter * graph.get_float("width") / graph.get_float("height")
    if not (0 < diameter < 100 and 0 <= left <= 100 - diameter and 0 <= top <= 100 - height):
        raise ValueError("Detail window exceeds graph page")
    detail.lt_exec(f"layer.unit=1;layer.left={left};layer.top={top};"
                   f"layer.width={diameter};layer.height={height};")
    detail.set_xlim(0, 1, 0.2)
    detail.set_ylim(0, 1, 0.2)
    if op.lt_float("spi_lens_corners()") != 1 or op.lt_float('spi_lens_ellipse("DetailRing")') != 1:
        raise RuntimeError("Cannot create circular detail window")
    detail.lt_exec("DetailRing.attach=0;DetailRing.dx=1;DetailRing.dy=1;"
                   "DetailRing.x=0.5;DetailRing.y=0.5;DetailRing.color=1;DetailRing.linewidth=2.5;"
                   "layer.x.showaxes=0;layer.y.showaxes=0;layer.x.showlabels=0;layer.y.showlabels=0;"
                   "layer.border=0;layer.x.ticks=0;layer.y.ticks=0;XB.show=0;YL.show=0;")
    if axes:
        _axes(graph, axes)
    main.activate()
    # An auto-recommended XANES lens region pads the window data by a few
    # percent, which can extend slightly past the full-data axes range.
    # Widen the main axes to include the region instead of refusing it; ticks
    # are recomputed by Origin for the wider limits.
    xlo, xhi, ylo, yhi = main.xlim[0], main.xlim[1], main.ylim[0], main.ylim[1]
    widened = False
    if x1 < xlo or x2 > xhi:
        xlo, xhi, widened = min(xlo, x1), max(xhi, x2), True
    if y1 < ylo or y2 > yhi:
        ylo, yhi, widened = min(ylo, y1), max(yhi, y2), True
    if widened:
        span = max(xhi - xlo, 1e-12)
        main.axis("x").set_limits(xlo, xhi, span / 8.0)
        span = max(yhi - ylo, 1e-12)
        main.axis("y").set_limits(ylo, yhi, span / 8.0)
    if not (main.xlim[0] <= x1 < x2 <= main.xlim[1] and main.ylim[0] <= y1 < y2 <= main.ylim[1]):
        raise ValueError("Supply a region within the main axes")
    if op.lt_float('spi_lens_ellipse("SampleRing")') != 1:
        raise RuntimeError("Cannot create draggable region")
    # Center/diameter setters quantize to page units, even on linear axes.
    # Use the native scale endpoints for all new lenses. Never rewrite an
    # existing project's event to convert it to a different coordinate model.
    position = f"SampleRing.x1={x1};SampleRing.x2={x2};SampleRing.y1={y2};SampleRing.y2={y1};"
    main.lt_exec(f"SampleRing.attach=2;{position}"
                 "SampleRing.color=1;SampleRing.linewidth=2.5;"
                 f'SampleRing.script$="{EDGE_EVENT}";SampleRing.script=4;SampleRing.run();')
    return bind_window(graph)


def verify(graph, *, window=True):
    main, detail = graph[0], graph[1]
    if window:
        _window_box(detail)
    main.activate()
    ring = main.label("SampleRing")
    if not ring or ring.get_int("script") != 4 or ring.get_str("script").strip() not in (EVENT, EDGE_EVENT):
        raise ValueError("Missing or changed native move/resize event")
    if [p.name for p in main.plot_list()] != [p.name for p in detail.plot_list()]:
        raise ValueError("The two layers must use identical datasets")
    result = []
    for axis, bounds in (("x", detail.xlim), ("y", detail.ylim)):
        center = ring.get_float(axis)
        half = ring.get_float("d" + axis) / 2
        if ring.get_str("script").strip() == EDGE_EVENT:
            a, b = sorted(ring.get_float(axis + suffix) for suffix in ("1", "2"))
            center, half = (a+b)/2, (b-a)/2
        if not half > 0 or any(abs(a - b) > half * 0.01 for a, b in zip(
                bounds[:2], (center - half, center + half))):
            raise ValueError(f"Magnifier {axis} range did not follow the sampling ring")
        result.extend(bounds[:2])
    return result


def bind_saved_range(request):
    """Only a complete, positive request for one X interval can authorize this edit."""
    import re
    import unicodedata
    t = unicodedata.normalize("NFKC", request).strip().rstrip("。.").strip()
    number = r"[+\-−]?(?:\d+(?:\.\d+)?|\.\d+)"
    # Leave ordinary event-only upgrades alone. Near misses must not fall back
    # to upgrading drag events as a substitute for editing the saved interval.
    if not (re.search(r"(?<![A-Za-z])(?:keV|eV)(?![A-Za-z])|" + number + r"\s*(?:至|到|[-~–—])\s*" + number, t, re.I)
            or re.search(r"(?:取样圈|采样圈|小圈|横轴|[xX]轴|能量)(?:的)?(?:横轴|能量)?(?:范围|区间|位置|中心)?\s*"
                         r"(?:改为|改成|设为|设置为|调整到|调整为|移动到|移到|调到|放到|改到)", t)):
        return None, ()
    issue = {"issue":"请指定已保存 Origin 工程中唯一 SPI 联动取样圈的一个递增横轴范围和单位 (eV 或 keV)。"
                     "不执行其他样式/图层改动，也不会用修复拖动事件代替改区间。"}
    obj = r"(?:请)?(?:把|将)?(?:已保存的?|保存好的?|已有的?|现有的?|这个|该)?\s*(?:Origin(?:Pro)?|OPJU)\s*(?:工程|项目|图)?(?:中|里)?的?"
    ring = r"(?:取样圈|采样圈|小圈)(?:的)?(?:[Xx]\s*轴|横轴|能量)?(?:范围|区间)?"
    verb = r"(?:改为|改成|设为|设置为|调到|调整为|移到|移动到)"
    keep = (r"(?:保持(?:放大窗|放大圈|大圈)(?:位置不变|联动)|保留(?:原始数据(?:和图例)?|图例|原生联动)|"
            r"不修改(?:原文件|原始数据|图例)|其他图层不动|只调取样圈)")
    m = re.fullmatch(obj+ring+r"\s*"+verb+r"\s*("+number+r")\s*(?:至|到|[-~–—])\s*("+number+
                     r")\s*(keV|eV)(?:\s*[,;]\s*"+keep+r")*", t, re.I)
    if not m:return issue, ()
    scale = 1000 if m[3].lower()=="kev" else 1
    exact = [decimal_energy(x.replace("−","-"), 3 if scale == 1000 else 0) for x in (m[1],m[2])]
    bounds = list(map(float, exact))
    if not all(math.isfinite(v) for v in bounds) or not bounds[0]<bounds[1]:return issue, ()
    return {"mode":"saved_sample_x_range","x_range_eV":bounds,"request_unit":"keV" if scale==1000 else "eV",
            "scope":"one existing verified two-layer SPI lens; preserve Y, detail window, linked legend and data",
            "binding":"actual plotted X column, units and measured coverage require private Origin readback"}, exact


def saved_range_request(request):
    # Planning gets only JSON-native values; execution can retain the original
    # decimal digits until the actual plotted column's unit has been verified.
    return bind_saved_range(request)[0]


def _native_x(bounds, unit):
    from decimal import Decimal
    # Existing numeric API inputs are already eV doubles. The request path
    # carries exact decimal eV; round only once, directly into the host unit.
    return [energy_coordinate(v, -3 if unit == "keV" else 0) if isinstance(v, Decimal)
            else v / (1000 if unit == "keV" else 1) for v in bounds]


def _saved_axis_unit(units, label):
    """Only evidence from the plotted X column. Do not guess eV for an unlabeled E."""
    import re
    if not isinstance(units,str) or not isinstance(label,str):
        raise ValueError("Missing native X-column metadata")
    units, label = units.strip(), label.strip()
    match = re.fullmatch(r"(?:E|energy|photon energy|binding energy|能量|结合能|光子能量)\s*"
                         r"(?:[_/]\s*([^\s]+)|\(\s*([^()]+?)\s*\)|\[\s*([^\[\]]+?)\s*\]|\s+(\S+))",label,re.I)
    suffix = re.search(r"(?:\(([^()]+)\)|\[([^\[\]]+)\])$",label) if units else None
    stated = next((v.strip() for v in (match or suffix).groups() if v), "") if match or suffix else ""
    if units and units not in ("eV", "keV"):
        raise ValueError("Unsupported plotted X-column units; eV or keV must be explicit")
    if stated and stated not in ("eV","keV"):
        raise ValueError("Unverified or conflicting energy unit on the plotted X column label")
    named = stated
    if units and named and units != named:
        raise ValueError("Conflicting energy units on the actual X column")
    if not units and not named:
        raise ValueError("No verified energy unit on the actual plotted X column")
    return units or named


def _saved_plot_binding(op, graph, bounds):
    # The helper is loaded only in the isolated saved-range path. Its inability
    # to compile/read any particular native format is a refusal, not a guessed unit.
    fields = ("spiLensPlotX","spiLensPlotY","spiLensPlotRows","spiLensPlotUnit","spiLensPlotLabel")
    original = {k:op.get_lt_str(k) for k in (*fields,"spiLensRangeHelper")}
    try:
        op.set_lt_str("spiLensRangeHelper",str(Path(__file__).with_name("origin_lens_range.c").resolve()))
        if op.lt_float('run.LoadOC("%(spiLensRangeHelper$)",16)') != 0:
            raise ValueError("Cannot verify native plotted X/Y bindings for the saved sampling range")
        layers = []
        for layer in graph:
            layer.activate()
            if (layer.axis("x").scale!=1 or layer.get_int("x.reverse")!=0 or layer.get_int("x.breaks.count")!=0):
                raise ValueError("Saved-range edits require ordinary, increasing, unbroken linear X axes")
            plots=layer.plot_list()
            if not 1<=len(plots)<=8:
                raise ValueError("Expected one to eight original SPI line plots per layer")
            rows = []
            for i in range(len(plots)):
                if layer.get_int(f"plot{i+1}.pid")!=200 or op.lt_float(f"spi_saved_lens_plot({i},0,0,0)")!=1:
                    raise ValueError("Cannot verify an ordinary line and its actual worksheet bindings")
                xn,yn,rr,units,label = (op.get_lt_str(k) for k in fields)
                unit = _saved_axis_unit(units,label)
                lo,hi = _native_x(bounds, unit)
                if (not xn or not yn or not rr or
                        op.lt_float(f"spi_saved_lens_plot({i},1,{lo:.17g},{hi:.17g})")!=1):
                    raise ValueError("Requested interval is not covered by distinct measured X positions on every selected plot")
                rows.append((xn,yn,rr,units,label,unit))
            layers.append(rows)
        if (len(layers)!=2 or not layers[0] or layers[0]!=layers[1]
                or len({(r[0],r[-1]) for r in layers[0]})!=1 or len({r[1] for r in layers[0]})!=len(layers[0])):
            raise ValueError("Main and detail must have the same ordered X/Y bindings and one shared measured X")
        return layers[0]
    finally:
        for k, v in original.items(): op.set_lt_str(k,v or "")


def _native_vertical(ring):
    values = [ring.get_float(k) for k in ("top", "height", "y", "dy")]
    if not all(map(math.isfinite, values)) or values[1] <= 0:
        raise ValueError("Unavailable native ring geometry")
    return values


def _saved_range_state(op, graph, bounds):
    if len(graph)!=2:raise ValueError("Need one existing two-layer SPI lens")
    main,detail=graph[0],graph[1]
    if detail.get_int("unit")!=1:raise ValueError("Unverified detail-window coordinate convention")
    state=_linked_state(graph)  # prove the known events and legend before inspecting worksheet bindings
    binding=_saved_plot_binding(op,graph,bounds)
    main.activate()
    ring=main.label("SampleRing")
    if ring.get_int("attach")!=2:
        raise ValueError("SampleRing must use native scale coordinates")
    event=ring.get_str("script").strip()
    if event==EDGE_EVENT:
        bx=[ring.get_float("x1"),ring.get_float("x2")]; by=sorted([ring.get_float("y1"),ring.get_float("y2")])
    else:
        bx=[ring.get_float("x")+k*ring.get_float("dx")/2 for k in (-1,1)]
        by=[ring.get_float("y")+k*ring.get_float("dy")/2 for k in (-1,1)]
    if not all(math.isfinite(v) for v in bx+by) or not (bx[0]<bx[1] and by[0]<by[1]):
        raise ValueError("Unverified saved sampling ring bounds")
    linear_y = (main.axis("y").scale == 1 and not main.get_int("y.breaks.count")
                and not main.get_int("y.reverse"))
    return dict(state, ring=bx+by, linear_y=linear_y, ring_vertical=_native_vertical(ring), binding=binding, main_axes=[list(main.xlim),list(main.ylim)],
                legend_text=main.label("Legend").text,
                sample_event=ring.get_str("script").strip(), detail_event=detail.label("DetailRing").get_str("script").strip())


def _set_ring_x(main, event, lo, hi, old_left):
    # Change only X via the same native move/resize event used by a dragged ring.
    if event == EVENT:
        coordinates=f"SampleRing.dx={hi-lo:.17g};SampleRing.x={lo+(hi-lo)/2:.17g};"
    elif event == EDGE_EVENT:
        left,right=f"SampleRing.x1={lo:.17g};",f"SampleRing.x2={hi:.17g};"
        coordinates=right+left if lo>old_left else left+right
    else: raise ValueError("Unverified native sampling event")
    main.activate()
    main.lt_exec(coordinates+"SampleRing.run();")


def _saved_native_session():
    if os.name != "nt":
        raise RuntimeError("A private Windows OriginPro session is required; no saved-project interval was edited")
    return origin_session()


def _same_ring_y(before, now, saved=None):
    a, b = before["ring"][2:], now["ring"][2:]
    if before.get("ring_vertical") != now.get("ring_vertical"):
        return False
    if saved is None:
        return a == b
    if saved.get("ring_vertical") != now.get("ring_vertical"):
        return False
    if a == b:
        return True
    if (before["sample_event"] != EDGE_EVENT or not saved.get("ring_vertical")
            or not before.get("linear_y")):
        return False
    # OPJU serialization can offset y1/y2 even on an untouched ellipse.
    # Require identical native top, height, center and span AND identical
    # detail Y limits (caller). Bound edge roundoff below half a drawing unit.
    height = saved["ring_vertical"][1]
    span = a[1] - a[0]
    return (height > 0
            and all(abs(x-y)*height < abs(span)/2 for x,y in zip(a,b,strict=True)))


def set_saved_xrange(source, output, bounds_eV, *, source_sha256):
    """Edit only a disposable copy of an already identified native lens; no fallback upgrade."""
    from hashlib import sha256
    from shutil import copyfile
    from origin_projects import fingerprint
    from decimal import Decimal
    source,output=Path(source).absolute(),Path(output).absolute()
    if (not isinstance(bounds_eV,(list,tuple)) or len(bounds_eV)!=2 or
            not all(type(v) in (float,int,Decimal) and math.isfinite(v) for v in bounds_eV) or
            not float(bounds_eV[0])<float(bounds_eV[1]) or not math.isfinite(float(bounds_eV[1])-float(bounds_eV[0]))):
        raise ValueError("Expected one finite increasing energy interval")
    if (source.suffix.lower()!=".opju" or not source.is_file() or output.suffix.lower()!=".opju"
            or output.exists() or output.is_symlink() or output.resolve()==source.resolve()):
        raise ValueError("Supply a trusted saved SPI lens and a new OPJU path")
    with source.open("rb") as stream:
        if stream.read(5)!=b"CPYUA":raise ValueError("Expected an identifiable saved OPJU")
    if sha256(source.read_bytes()).hexdigest()!=source_sha256:raise ValueError("Source OPJU changed; rebind")
    output.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        copy,candidate=Path(tmp)/"source.opju",Path(tmp)/"range.opju"
        copyfile(source,copy)
        if sha256(copy.read_bytes()).hexdigest()!=source_sha256:raise ValueError("Source changed during staging")
        with _saved_native_session() as op:
            op.new()
            if not op.open(str(copy)) or len(graphs:=op.graph_list("p"))!=1:
                raise ValueError("Cannot uniquely identify one saved SPI lens graph")
            graph=graphs[0]; name=graph.name; graph.activate()
            before=_saved_range_state(op,graph,bounds_eV); original=fingerprint(op)
            unit=before["binding"][0][-1]
            lo,hi=_native_x(bounds_eV, unit)
            xa,xb=before["main_axes"][0][:2]
            tolerance=max(8*max(math.ulp(lo),math.ulp(hi)),(hi-lo)*1e-7)
            if not xa<=lo<hi<=xb or tolerance>=(hi-lo)*.25:
                raise ValueError("Interval outside the current main axis or insufficient numeric precision; no rescale")
            def matches(region):return all(abs(a-b)<=tolerance for a,b in zip(region[:2],(lo,hi)))
            if matches(before["region"]) and matches(before["ring"]):raise ValueError("Current native sampling range already matches; no edit")
            if before["sample_event"] == EDGE_EVENT:
                # Loading leaves a stale page rectangle until an endpoint is
                # assigned. Normalize on the disposable copy with a no-op X
                # assignment. Keep the original scale coordinates as guards.
                graph[0].activate()
                graph[0].lt_exec("SampleRing.x1=SampleRing.x1;")
                before["ring_vertical"] = _native_vertical(graph[0].label("SampleRing"))
            def check(now, *, saved=None):
                if (not all(matches(now[k]) for k in ("region","ring"))
                        or now["region"][2:] != before["region"][2:]
                        or not _same_ring_y(before, now, saved)
                        or any(now[k]!=before[k] for k in before if k not in ("region","ring","ring_vertical"))
                        or fingerprint(op)!=original):
                    raise ValueError("Requested native interval or protected window, axes, layers, scripts, sheets or legend changed")
            _set_ring_x(graph[0],before["sample_event"],lo,hi,before["ring"][0])
            current = _saved_range_state(op,graph,bounds_eV)
            # The original move handler copies both axes, including the
            # serialized Y edge offsets. Undo only that known side effect.
            if (before["sample_event"] == EDGE_EVENT and current["region"][2:] != before["region"][2:]
                    and current["region"][2:] == current["ring"][2:] == before["ring"][2:]):
                bottom, top = before["region"][2:]
                graph[0].activate()
                graph[0].lt_exec(f"layer2.y.from={bottom:.17g};layer2.y.to={top:.17g};")
                current = _saved_range_state(op,graph,bounds_eV)
            check(current)
            if not op.save(str(candidate)):raise RuntimeError("Cannot save native sampling range")
            del graph,graphs
            op.new()
            if not op.open(str(candidate)) or len(graphs:=op.graph_list("p"))!=1 or graphs[0].name!=name:
                raise ValueError("Cannot reopen the same unique graph")
            graph=graphs[0];graph.activate()
            after=_saved_range_state(op,graph,bounds_eV);check(after, saved=current)
            del graph,graphs
        if sha256(source.read_bytes()).hexdigest()!=source_sha256:raise ValueError("Source changed before publication")
        os.link(candidate,output)
    return dict(mode="saved_sample_x_range",source_sha256=source_sha256,output_sha256=sha256(output.read_bytes()).hexdigest(),
                graph=name,requested_x_eV=list(map(float,bounds_eV)),actual_x_unit=unit,original_region=before["region"],
                reopened_region=after["region"],reopened_ring=after["ring"],
                original_ring=before["ring"],ring_vertical=after.get("ring_vertical"),
                serialized_y_offsets=[a-b for a,b in zip(after["ring"][2:],before["ring"][2:])],
                data_sha256=original,selection="unique pre-existing two-layer SPI lens",
                written="sample ring X bounds on new copy",mouse_drag="not_tested",native_reopened=True)


def upgrade(source, output):
    """Add independent window movement to a trusted previous SPI magnifier."""
    from shutil import copyfile

    from origin_projects import fingerprint

    if source.suffix.lower() != ".opju" or output.suffix.lower() != ".opju" or output.exists() or output.is_symlink():
        raise ValueError("Supply an existing SPI OPJU and a new OPJU path")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.absolute().parent) as tmp:
        candidate = Path(tmp) / "upgraded.opju"
        original = Path(tmp) / "original.opju"
        copyfile(source, original)
        with origin_session() as op:
            op.new()
            if not op.open(str(original)) or len(graphs := op.graph_list("p")) != 1:
                raise ValueError("Expected one SPI lens graph")
            before = fingerprint(op)
            graph = graphs[0]
            name = graph.name
            graph.activate()
            initial = bind_window(graph)
            if not op.save(str(candidate)):
                raise RuntimeError("Cannot save upgraded magnifier")
            # Release project COM proxies before replacing the project.
            del graph, graphs
            op.new()
            if not op.open(str(candidate)) or fingerprint(op) != before:
                raise ValueError("Data or bindings changed during lens upgrade")
            graph = op.find_graph(name)
            graph.activate()
            check_window_drag(graph)
            del graph
        os.link(candidate, output)
    return {"graph": name, "region": initial, "window_drag": "passed"}


def build(source, output, region, window, *, axes=None, columns=None):
    """Build the two-ring magnifier from a shared-X CSV.

    ``columns`` selects the plotted columns (0-based, X column first, then 1
    to 8 Y columns); ``None`` uses every column.  The Origin worksheet holds
    only the selected X + Y columns in that order.
    """
    header, data = read_xy(source)
    if columns is not None:
        picked = select_columns(columns, len(header))
        header = [header[k] for k in picked]
        data = [data[k] for k in picked]
    axes_config({} if axes is None else axes, data, region)
    if output.suffix.lower() != ".opju" or output.exists() or output.is_symlink():
        raise ValueError("Supply a new OPJU path")
    if len(region) != 4 or len(window) != 3 or not all(
            type(n) in (float, int) and math.isfinite(n) for n in (*region, *window)):
        raise ValueError("Supply finite coordinates")
    output = output.absolute()
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        candidate = Path(tmp) / "lens.opju"
        with origin_session() as op:
            op.new()
            sheet = op.new_sheet("w")
            sheet.cols = len(header)
            for i, values in enumerate(data):
                sheet.from_list(i, list(values), header[i], axis="Y" if i else "X")
            graph = op.new_graph()
            main = graph[0]
            colors = ("#205491", "#CC6915", "#127B78", "#953E77",
                      "#555555", "#795438", "#64812B", "#6976C4")
            for i in range(1, len(data)):
                p = main.add_plot(sheet, coly=i, colx=0, type="l")
                p.color = colors[i-1]
                p.set_float("line.width", 3)
            main.rescale()
            main.lt_exec("layer.x.showaxes=3;layer.y.showaxes=3;layer.x2.ticks=0;"
                         "layer.y2.ticks=0;legend -r;doc -uw;")
            install(op, graph, sheet, region, window, axes)
            main.lt_exec("Legend.x=layer.x.from+0.43*(layer.x.to-layer.x.from);"
                         "Legend.y=layer.y.from+0.88*(layer.y.to-layer.y.from);")
            name = graph.name
            if not op.save(str(candidate)):
                raise RuntimeError("Cannot save Origin magnifier")
            # Release project COM proxies before replacing the project.
            del p, main, graph, sheet
            op.new()
            if not op.open(str(candidate)):
                raise RuntimeError("Cannot reopen Origin magnifier")
            graph = op.find_graph(name)
            graph.activate()
            _axes(graph, axes or {}, check=True)
            initial = verify(graph)
            if any(abs(a-b) > 0.02 * (region[i|1]-region[i & ~1])
                   for i, (a, b) in enumerate(zip(initial, region, strict=True))):
                raise ValueError("The reopened sampling region differs from the request")
            detail = graph[1]
            geometry = ("left", "top", "width", "height")
            fixed = [detail.get_float(k) for k in geometry]
            _move_sample(graph[0])
            shifted = verify(graph)
            if shifted[0] <= initial[0]:
                raise ValueError("Native drag event failed after reopen")
            graph[0].lt_exec("SampleRing.x2=SampleRing.x2-(SampleRing.x2-SampleRing.x1)*0.2;"
                             "SampleRing.y1=SampleRing.y1-(SampleRing.y1-SampleRing.y2)*0.2;")
            resized = verify(graph)
            if any(resized[i+1] - resized[i] >= shifted[i+1] - shifted[i] for i in (0, 2)):
                raise ValueError("Native resize event failed after reopen")
            if fixed != [detail.get_float(k) for k in geometry]:
                raise ValueError("Detail window moved during selection change")
            check_window_drag(graph)
            del detail, graph
        os.link(candidate, output)
    return {"graph": name, "region": initial, "series": len(data)-1, "axes": axes or {},
            "move_test": "passed", "window_drag": "passed",
            "test_method": "LabTalk native events on a reopened copy", "mouse_drag": "not_tested"}


def magnify_from_data(source, output, *, technique="XANES", question=None, spec=None,
                      reference=None, columns=None, diameter=28.0, margin=2.0,
                      page_ratio=0.75, prefer=None, region=None, window=None, axes=None,
                      compute_window=window_for_region):
    """Analyse spectral data, recommend a region and build the linked magnifier.

    ``source`` is a shared-X CSV with header (1 X column + 1 to 8 Y columns).
    ``columns`` is ``None`` (every column: X first, then all samples) or a
    0-based pick with the X column first and one or more Y columns; every
    selected series is drawn in the main graph and cloned into the detail
    layer.  When ``technique`` is XANES the absorption edge and white
    line/feature positions are located on the data and the region follows the
    stated scientific ``question`` (edge_shift / white_line / feature /
    difference / overall).  One selected sample uses :func:`origin_spectra.xanes_zoom`
    (optional ``reference`` foil); two or more samples use
    :func:`origin_spectra.xanes_zoom_multi`, where the region comes from the
    edge span, the white-line span, the most variable feature or the
    multi-sample difference region.  ``region`` may instead be supplied
    explicitly.  The detail window is placed with :func:`window_for_region`
    unless given.  Returns the build report plus the analysis summary and the
    mapping used, so the chosen region can be traced back to the measured
    features.
    """
    import sys

    source = Path(source)
    output = Path(output)
    is_energy = str(technique or "").upper() in {"XANES", "XPS"}
    header, table = read_xy(source, normalize_energy=is_energy, x_pick=columns)
    picked = list(range(len(header))) if columns is None else select_columns(columns, len(header))
    from spectral_inputs import energy_scale
    x_column = picked[0]
    scale = energy_scale(header[x_column]) if is_energy else 1.0
    xs = list(table[x_column])
    plotted = [header[k] for k in picked[1:]]
    if len({n.strip().casefold() for n in plotted}) != len(plotted):
        raise ValueError("Sample and reference column names must be unique")
    all_y = [float(v) for k in picked[1:] for v in table[k]]
    option = dict(spec or {})
    ref_name = option.pop("reference_series", None)
    sample_cols = list(picked[1:])
    refs = None
    if ref_name is not None:
        if reference is not None:
            raise ValueError("Choose one separate reference or one named reference column, not both")
        hits = [k for k in sample_cols if header[k].strip().casefold() == ref_name.strip().casefold()]
        if len(hits) != 1:
            raise ValueError(f"Missing or ambiguous reference series {ref_name!r}")
        k = hits[0]
        sample_cols.remove(k)
        refs = [(header[k], xs, list(table[k]))]
    elif reference is not None:
        ref_header, ref_table = read_xy(Path(reference), normalize_energy=is_energy)
        if len(ref_header) != 2:
            raise ValueError("A separate reference CSV must have exactly one X and one reference Y")
        refs = [(ref_header[1], list(ref_table[0]), list(ref_table[1]))]
    if not sample_cols:
        raise ValueError("Select at least one non-reference sample")
    names = [header[k] for k in sample_cols]
    series = [(xs, list(table[k])) for k in sample_cols]
    ys = series[0][1]
    analysis = None
    mapping = {"technique": str(technique or "").upper(), "question": question, "data": str(source)}
    if is_energy:
        mapping.update(energy_unit="eV", source_axis=header[x_column], energy_scale_to_eV=scale)
    if refs:
        mapping["reference_series"] = refs[0][0]
    if region is None:
        if str(technique or "").upper() != "XANES":
            raise ValueError("Automatic region recommendation is available for XANES; supply region explicitly")
        script_dir = str(Path(__file__).resolve().parent)
        if script_dir not in sys.path:
            sys.path.insert(0, script_dir)
        from origin_spectra import xanes_zoom  # lazy import keeps Origin-free use light

        if question is not None:
            option["question"] = question
        if len(series) == 1:
            zoom = xanes_zoom(xs, ys, option, reference=refs)
            extra = {
                "edge": ((zoom.get("analysis") or {}).get("edge") or {}).get("energy"),
                "white_line": next((f.get("energy") for f in ((zoom.get("analysis") or {}).get("features") or [])
                                    if f.get("role") == "white_line"), None),
            }
        else:
            zoom = xanes_zoom(dict(zip(names, series)), None, option, reference=refs)
            found = zoom.get("analysis") or {}
            edge_map = (found.get("edges") or {}).get("energy") or {}
            wl_map = (found.get("white_lines") or {}).get("energy") or {}
            extra = {
                "multi_sample": True,
                "sample_names": list(names),
                "edge": edge_map.get(names[0]),
                "white_line": wl_map.get(names[0]),
                "edges": edge_map,
                "edge_shift_vs_reference": (found.get("edges") or {}).get("shift_vs_reference"),
                "white_lines": wl_map,
                "white_line_step_fraction": (found.get("white_lines") or {}).get("step_fraction"),
                "difference_region": (found.get("difference") or {}).get("region"),
                "driving_pair": (found.get("difference") or {}).get("driving_pair"),
            }
        analysis = zoom.get("analysis")
        if len(series)==1 and ((analysis or {}).get("edge") or {}).get("feature_review"):
            extra["derivative_feature_eV"]=extra["edge"];extra["edge"]=None
            extra["main_edge_assignment"]="unassigned"
        elif len(series)>1 and (found.get("edges") or {}).get("feature_reviews"):
            extra["derivative_features_eV"]=dict(found["edges"]["derivative_feature_energy_eV"])
            extra["edges"]={n:(None if n in found["edges"]["feature_reviews"] else v) for n,v in edge_map.items()}
            extra["edge"]=extra["edges"].get(names[0]);extra["main_edge_assignment"]="unassigned"
            extra["derivative_feature_shift_vs_reference"]=found["edges"]["derivative_feature_shift_vs_reference"]
        region = list(zoom["lens_region"])
        if refs:
            # Expose both baselines explicitly: the algorithm also computes inter-sample
            # shifts (usually vs the first sample), not the requested foil comparison.
            extra["edge_shift_reference"] = refs[0][0]
            if len(series) == 1:
                comparison = analysis["comparisons"][0]
                extra["edge_shift_vs_reference"] = {names[0]: comparison["edge_shift_eV"]}
                if comparison["edge_shift_eV"] is None:
                    extra["derivative_feature_shift_vs_reference"]={names[0]:comparison["derivative_feature_shift_eV"]}
            else:
                extra["intersample_edge_reference"] = found["edges"]["reference"]
                extra["intersample_edge_shifts"] = found["edges"]["shift_vs_reference"]
                extra["edge_shift_vs_reference"] = {
                    n: comparison["edge_shift_eV"] for n, comparison in found["foils"][0]["samples"].items()
                }
                if any(v is None for v in extra["edge_shift_vs_reference"].values()):
                    extra["derivative_feature_shift_vs_reference"]={n:c["derivative_feature_shift_eV"] for n,c in found["foils"][0]["samples"].items()}
        elif len(series) > 1:
            extra["edge_shift_reference"] = found["edges"]["reference"]
        mapping.update({
            "question": zoom.get("question"),
            "inferred_question": bool(zoom.get("inferred")),
            "zoom_x_range": list(zoom["region"]),
            "y_range": list(zoom["y_range"]),
            "xlim": [min(xs), max(xs)],
            "ylim": [min(all_y), max(all_y)],
            "reason": zoom.get("reason"),
            "evidence": zoom.get("evidence"),
        })
        mapping.update(extra)
    region = [float(v) for v in region]
    if window is None:
        window = compute_window(region, xlim=[min(xs), max(xs)], ylim=[min(all_y), max(all_y)],
                                diameter=diameter, margin=margin, page_ratio=page_ratio, prefer=prefer)
    subset = picked if picked != list(range(len(header))) else None
    def render(input_file):
        if subset is None:
            return build(input_file, output, region, window, axes=axes)
        return build(input_file, output, region, window, axes=axes, columns=subset)

    if scale != 1.0:
        # The native worksheet and analysis must use the same axis. Keep the
        # user's original values and labels untouched.
        with TemporaryDirectory(prefix="spi-energy-") as folder:
            converted = Path(folder) / "spectrum.csv"
            converted_header = list(header)
            converted_header[x_column] = "Energy_eV"
            converted_table = list(table)
            converted_table[x_column] = xs
            with converted.open("x", encoding="utf-8", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(converted_header)
                writer.writerows(zip(*converted_table, strict=True))
            report = render(converted)
    else:
        report = render(source)
    report.update({
        "mapping": mapping,
        "analysis": analysis,
        "sample_names": names,
        "plotted_series": plotted,
        "params": {"technique": str(technique).upper() if technique else None, "question": mapping["question"],
                   "columns": picked, "diameter": diameter, "margin": margin, "page_ratio": page_ratio,
                   "prefer": prefer},
        "review_required": True,
        "region_source": "xanes_analysis" if analysis is not None or mapping.get("question") else "explicit",
    })
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--upgrade", action="store_true")
    parser.add_argument("--check-move", action="store_true", help="Verify native move events and save/reopen on a new SPI lens copy")
    parser.add_argument("--region", type=float, nargs=4, metavar=("XMIN", "XMAX", "YMIN", "YMAX"))
    parser.add_argument("--window", type=float, nargs=3, metavar=("LEFT", "TOP", "WIDTH"))
    parser.add_argument("--xanes", action="store_true", help="recommend the region from XANES analysis")
    parser.add_argument("--question", choices=("edge_shift", "white_line", "feature", "difference", "overall"))
    parser.add_argument("--reference", type=Path, help="reference/foil spectrum CSV for difference analysis")
    parser.add_argument("--diameter", type=float, default=28.0)
    parser.add_argument("--margin", type=float, default=2.0)
    parser.add_argument("--page-ratio", type=float, default=0.75)
    parser.add_argument("--columns", type=int, nargs="+", default=None, metavar="COL",
                        help="0-based X column followed by one or more Y columns; default: all columns")
    args = parser.parse_args()
    if args.check_move:
        if args.upgrade or args.xanes or args.region or args.window or args.columns or args.reference or args.question:
            parser.error("--check-move accepts only an existing SPI lens and new OPJU")
        print(json.dumps(check_saved_move(args.source, args.output)))
    elif args.upgrade and not (args.window or args.region):
        print(json.dumps(upgrade(args.source, args.output)))
    elif args.xanes:
        print(json.dumps(magnify_from_data(
            args.source, args.output, technique="XANES", question=args.question,
            reference=args.reference, columns=tuple(args.columns) if args.columns else None,
            diameter=args.diameter, margin=args.margin, page_ratio=args.page_ratio,
            region=args.region, window=None if not args.window else args.window)))
    elif not args.upgrade and args.window and args.region:
        print(json.dumps(build(args.source, args.output, args.region, args.window)))
    else:
        parser.error("Use --upgrade for an SPI OPJU, --xanes for automatic XANES region, or both --region and --window for CSV")
