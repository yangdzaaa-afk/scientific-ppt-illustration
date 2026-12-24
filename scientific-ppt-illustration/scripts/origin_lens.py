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

EVENT = "".join(
    f"layer2.{axis}.{edge}=SampleRing.{axis}{sign}SampleRing.d{axis}/2;"
    for axis in "xy" for edge, sign in (("from", "-"), ("to", "+"))
)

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
    graph[0].lt_exec("SampleRing.x=SampleRing.x+SampleRing.dx*0.1;")
    if verify(graph) == initial or _window_box(detail) != moved:
        raise ValueError("The sampling ring reset the moved detail window")


def read_xy(source):
    with source.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader, [])
        data = [list(map(float, row)) for row in reader]
    if (not 2 <= len(header) <= 9 or len(data) < 2 or any(not s.strip() for s in header)
            or any(len(row) != len(header) or not all(map(math.isfinite, row)) for row in data)):
        raise ValueError("Supply a header and complete finite shared-X CSV with 1 to 8 Y columns")
    return header, list(zip(*data))


def install(op, graph, sheet, region, window):
    """Install the event into a newly generated linear Cartesian graph."""
    left, top, diameter = window
    x1, x2, y1, y2 = region
    graph.activate()
    main = graph[0]
    main.activate()
    if len(graph) != 1 or not (main.xlim[0] <= x1 < x2 <= main.xlim[1]
                              and main.ylim[0] <= y1 < y2 <= main.ylim[1]):
        raise ValueError("Supply an ordered region within the main linear axes")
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
    main.activate()
    if op.lt_float('spi_lens_ellipse("SampleRing")') != 1:
        raise RuntimeError("Cannot create draggable region")
    main.lt_exec(f"SampleRing.attach=2;SampleRing.dx={x2-x1};SampleRing.dy={y2-y1};"
                 f"SampleRing.x={(x1+x2)/2};SampleRing.y={(y1+y2)/2};"
                 "SampleRing.color=1;SampleRing.linewidth=2.5;"
                 f'SampleRing.script$="{EVENT}";SampleRing.script=4;SampleRing.run();')
    return bind_window(graph)


def verify(graph, *, window=True):
    main, detail = graph[0], graph[1]
    if window:
        _window_box(detail)
    main.activate()
    ring = main.label("SampleRing")
    if not ring or ring.get_int("script") != 4 or ring.get_str("script").strip() != EVENT:
        raise ValueError("Missing or changed native move/resize event")
    if [p.name for p in main.plot_list()] != [p.name for p in detail.plot_list()]:
        raise ValueError("The two layers must use identical datasets")
    result = []
    for axis, bounds in (("x", detail.xlim), ("y", detail.ylim)):
        center = ring.get_float(axis)
        half = ring.get_float("d" + axis) / 2
        if not half > 0 or any(abs(a - b) > half * 0.01 for a, b in zip(
                bounds[:2], (center - half, center + half))):
            raise ValueError(f"Magnifier {axis} range did not follow the sampling ring")
        result.extend(bounds[:2])
    return result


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
            op.new()
            if not op.open(str(candidate)) or fingerprint(op) != before:
                raise ValueError("Data or bindings changed during lens upgrade")
            graph = op.find_graph(name)
            graph.activate()
            check_window_drag(graph)
        os.link(candidate, output)
    return {"graph": name, "region": initial, "window_drag": "passed"}


def build(source, output, region, window):
    header, columns = read_xy(source)
    if output.suffix.lower() != ".opju" or output.exists() or output.is_symlink():
        raise ValueError("Supply a new OPJU path")
    if not all(math.isfinite(n) for n in (*region, *window)):
        raise ValueError("Supply finite coordinates")
    output = output.absolute()
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        candidate = Path(tmp) / "lens.opju"
        with origin_session() as op:
            op.new()
            sheet = op.new_sheet("w")
            sheet.cols = len(header)
            for i, values in enumerate(columns):
                sheet.from_list(i, list(values), header[i], axis="Y" if i else "X")
            graph = op.new_graph()
            main = graph[0]
            colors = ("#205491", "#CC6915", "#127B78", "#953E77",
                      "#555555", "#795438", "#64812B", "#6976C4")
            for i in range(1, len(columns)):
                p = main.add_plot(sheet, coly=i, colx=0, type="l")
                p.color = colors[i-1]
                p.set_float("line.width", 3)
            main.rescale()
            main.lt_exec("layer.x.showaxes=3;layer.y.showaxes=3;layer.x2.ticks=0;"
                         "layer.y2.ticks=0;legend -r;doc -uw;")
            install(op, graph, sheet, region, window)
            main.lt_exec("Legend.x=layer.x.from+0.43*(layer.x.to-layer.x.from);"
                         "Legend.y=layer.y.from+0.88*(layer.y.to-layer.y.from);")
            name = graph.name
            if not op.save(str(candidate)):
                raise RuntimeError("Cannot save Origin magnifier")
            op.new()
            if not op.open(str(candidate)):
                raise RuntimeError("Cannot reopen Origin magnifier")
            graph = op.find_graph(name)
            graph.activate()
            initial = verify(graph)
            detail = graph[1]
            geometry = ("left", "top", "width", "height")
            fixed = [detail.get_float(k) for k in geometry]
            graph[0].lt_exec("SampleRing.x=SampleRing.x+SampleRing.dx*0.1;")
            shifted = verify(graph)
            if shifted[0] <= initial[0]:
                raise ValueError("Native drag event failed after reopen")
            graph[0].lt_exec("SampleRing.dx=SampleRing.dx*0.8;SampleRing.dy=SampleRing.dy*0.8;")
            resized = verify(graph)
            if any(resized[i+1] - resized[i] >= shifted[i+1] - shifted[i] for i in (0, 2)):
                raise ValueError("Native resize event failed after reopen")
            if fixed != [detail.get_float(k) for k in geometry]:
                raise ValueError("Detail window moved during selection change")
            check_window_drag(graph)
        os.link(candidate, output)
    return {"graph": name, "region": initial, "series": len(columns)-1,
            "move_test": "passed", "window_drag": "passed"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--upgrade", action="store_true")
    parser.add_argument("--region", type=float, nargs=4, metavar=("XMIN", "XMAX", "YMIN", "YMAX"))
    parser.add_argument("--window", type=float, nargs=3, metavar=("LEFT", "TOP", "WIDTH"))
    args = parser.parse_args()
    if args.upgrade and not (args.window or args.region):
        print(json.dumps(upgrade(args.source, args.output)))
    elif not args.upgrade and args.window and args.region:
        print(json.dumps(build(args.source, args.output, args.region, args.window)))
    else:
        parser.error("Use --upgrade for an SPI OPJU or both --region and --window for CSV")
