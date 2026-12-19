# SPDX-License-Identifier: MIT
"""Extract reusable metrics separately from project-specific axis and color evidence."""

import json
import math
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from origin_layout import resolve
from origin_package import digest

METRICS = {
    "font",
    "tick_pt",
    "title_pt",
    "axis_pt",
    "line_pt",
    "aspect",
    "major_tick_pt",
    "minor_tick_pt",
}


def load_profile(record):
    if record.get("format") != "origin-style-1" or not isinstance(
        record.get("profile"), dict
    ):
        raise ValueError("Expected an extracted Origin style")
    profile = record["profile"]
    if profile.keys() - METRICS:
        raise ValueError("Unsupported style property")
    return resolve({"profile": profile})[0]


def summarize(op, graph, index, include_colors):
    if not 0 <= index < len(graph):
        raise ValueError("Unknown layer")
    layer = graph[index]
    layer.activate()
    n = op.lt_float
    if int(n("layer.unit")) == 7:
        raise ValueError("Choose an independent graph layer")
    op.lt_exec("layer.unit=1;")
    l, t, w, h = [n("layer." + k) for k in ("left", "top", "width", "height")]
    op.lt_exec("layer.unit=4;")
    aspect = n("layer.width") / n("layer.height")
    axes = [
        {
            "font_id": n(f"layer.{a}.label.font"),
            "tick_pt": n(f"layer.{a}.label.pt"),
            "axis_pt": n(f"layer.{a}.thickness"),
            "major_tick_pt": n(f"layer.{a}.tickthickness"),
            "minor_tick_pt": n(f"layer.{a}.mtickthickness"),
            "ticks": n(f"layer.{a}.ticks"),
            "scale": layer.axis(a).scale,
            "limits": list(getattr(layer, a + "lim")),
        }
        for a in ("x", "y")
    ]
    for row in axes:
        for k in ("major_tick_pt", "minor_tick_pt"):
            if not math.isfinite(row[k]):
                row[k] = None
    titles = [
        {"font_id": o.get_int("font"), "title_pt": o.get_float("fsize")}
        for k in ("XB", "YL")
        if (o := layer.label(k))
    ]
    plots = [
        {
            "line_pt": p.get_float("line.width"),
            "symbol_size": p.get_float("symbol.size"),
        }
        for p in layer.plot_list()
    ]
    if include_colors:
        for info, p in zip(plots, layer.plot_list(), strict=True):
            info["color"] = "#{:02X}{:02X}{:02X}".format(*tuple(p.color))
    profile = {"aspect": aspect}
    for key, values in (
        ("tick_pt", axes),
        ("axis_pt", axes),
        ("major_tick_pt", axes),
        ("minor_tick_pt", axes),
        ("title_pt", titles),
        ("line_pt", plots),
    ):
        unique = {v[key] for v in values}
        if None not in unique and len(unique) == 1 and min(unique) > 0:
            profile[key] = unique.pop()
    fonts = {o["font_id"] for o in axes + titles}
    for name in (
        "Arial",
        "Times New Roman",
        "Calibri",
        "Cambria",
        "Segoe UI",
        "Helvetica",
        "Verdana",
        "Tahoma",
        "Georgia",
        "Aptos",
    ):
        code = n(f"font({name})")
        if code > 0 and fonts == {code}:
            profile["font"] = name
            break
    legend = None
    if layer.label("Legend") and n("legend.show"):
        legend = [
            n("legend." + k) / n("page." + dim)
            for k, dim in (
                ("left", "width"),
                ("top", "height"),
                ("width", "width"),
                ("height", "height"),
            )
        ]
    return {
        "format": "origin-style-1",
        "profile": profile,
        "graph": graph.name,
        "layer": index,
        "observed": {
            "axes": axes,
            "titles": titles,
            "plots": plots,
            "legend_page_fraction": legend,
            "margins_percent_ltrb": [l, t, 100 - l - w, 100 - t - h],
        },
    }


def learn_project(op, project, name=None, index=0):
    """Read a copy within the current build session. Do not inherit project data."""
    from origin_native import reopen

    with TemporaryDirectory() as folder:
        path = Path(folder) / project.name
        shutil.copyfile(project, path)
        result = summarize(op, reopen(op, path, name), index, False)
        op.new()
        if digest(path.read_bytes()) != digest(project.read_bytes()):
            raise ValueError("Source project changed during style extraction")
    return load_profile(result)


def extract(project, output, name, index, include_colors):
    from origin_session import origin_session
    from origin_native import reopen

    if (
        project.suffix.lower() not in (".opj", ".opju")
        or output.suffix.lower() != ".json"
    ):
        raise ValueError("Expected a trusted Origin project and new JSON file")
    if output.exists():
        raise FileExistsError(output)
    with TemporaryDirectory(dir=output.resolve().parent) as d:
        copy = Path(d) / project.name
        shutil.copyfile(project, copy)
        checksum = digest(copy.read_bytes())
        with origin_session() as op:
            result = summarize(op, reopen(op, copy, name), index, include_colors)
    if checksum != digest(project.read_bytes()):
        raise ValueError("Source project changed")
    result["source_sha256"] = checksum
    load_profile(result)
    with output.open("x", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2, allow_nan=False)
