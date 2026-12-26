# SPDX-License-Identifier: MIT
"""Precision/recall threshold points and the new native XY graph's connection contract."""
import math
from pathlib import Path
from uuid import uuid4

import numpy as np


_CODES = {"step_horizontal": 11, "straight": 1}


def describe(recall, precision, prevalence, average_precision, threshold_count, connection):
    """Bind drawing semantics without duplicating threshold rows or inventing thresholds."""
    if not isinstance(connection, str) or connection not in _CODES:
        raise ValueError("pr_connection must be step_horizontal or an explicitly requested straight line")
    r, p = np.asarray(recall, float), np.asarray(precision, float)
    if (r.ndim != 1 or p.shape != r.shape or len(r) < 2
            or type(threshold_count) is not int or threshold_count != len(r)-1
            or not np.isfinite(r).all() or not np.isfinite(p).all()
            or np.any((r < 0) | (r > 1)) or np.any((p < 0) | (p > 1))
            or r[0] != 1 or r[-1] != 0 or p[-1] != 1 or np.any(np.diff(r) > 0)
            or not 0 < prevalence < 1 or not math.isclose(p[0], prevalence, rel_tol=1e-13, abs_tol=0.)):
        raise ValueError("PR display needs ordered binary threshold operating points and its (0,1) endpoint")
    spans = r[:-1] - r[1:]
    step_area = float(np.sum(spans * p[:-1]))
    if not math.isclose(step_area, average_precision, rel_tol=1e-12, abs_tol=0.):
        raise ValueError("Non-interpolated average precision differs from the supplied threshold intervals")
    area = step_area if connection == "step_horizontal" else float(np.sum(spans * (p[:-1]+p[1:]) / 2))
    return {
        "connection": connection, "positive_class": 1, "threshold_count": threshold_count,
        "prevalence": float(prevalence), "average_precision": float(average_precision),
        "curve_area": area,
        "metric": "non-interpolated average precision; positive class 1",
        "area_domain": "full recall [0,1] in data coordinates, not a cropped frame or pixel area",
        "display": ("hold precision across each decreasing recall interval, then change vertically"
                    if connection == "step_horizontal" else "explicit straight segments; curve area is trapezoidal, not AP"),
        "rows": "score thresholds in increasing order, followed by the conventional recall=0, precision=1 endpoint without a threshold",
    }


def _bound_curves(item):
    curves = item.get("curves")
    if (not isinstance(curves,list) or len(curves)!=2
            or any(not isinstance(c,dict) or c.get("x")!="X" or c.get("y")!=name
                   or c.get("kind","line")!="line" or "yerr" in c
                   for c,name in zip(curves,("Precision","Prevalence")))
            or item.get("kind","line") != "line"
            or item.get("template") or item.get("drawing")
            or item.get("x_scale","linear") != "linear" or item.get("y_scale","linear") != "linear"):
        raise ValueError("PR display requires the two ordinary source-bound Recall/Precision and Prevalence lines")


def native(op, graph, item, *, verify=False):
    """Use the documented native Step Horz/straight property on private generated plots.

    A dataset name alone is not proof of its X pairing/range or the order used
    for drawing. Guard both native worksheet bindings, actual points, stored
    connection and automatic X sorting. Unsupported readback is a refusal.
    """
    from openpyxl.utils import get_column_letter

    _bound_curves(item)
    contract = item["pr_curve"]
    maps = item.get("column_map",[])
    if (op is None or len(graph) != 1 or len(maps) != 2 or len(op.graph_list("p")) != 1
            or any(row.get("kind") != "line" or row["yerr"] >= 0 for row in maps)):
        raise ValueError("Cannot establish one generated PR layer and two ordinary native lines")
    graph.activate()
    layer = graph[0];layer.activate()
    plots = layer.plot_list()
    names = [("PanelData_"+get_column_letter(row["x"]+1),"PanelData_"+get_column_letter(row["y"]+1)) for row in maps]
    if [p.name for p in plots] != [y for _,y in names] or len({y for _,y in names}) != 2:
        raise ValueError("Changed PR/prevalence dataset identity or source order")
    grouped = item.get("native_line_group") is not None or item.get("group_curves") == "require"
    if [plot.group for plot in plots] != ([1,2] if grouped else [0,0]):
        raise ValueError("PR/prevalence native group membership changed")
    sheet = op.find_sheet("w","[PanelData]1")
    if (sheet is None or not isinstance(contract,dict) or type(contract.get("threshold_count")) is not int
            or type(contract.get("positive_class")) is not int or contract["positive_class"] != 1
            or any(type(contract.get(k)) not in (int,float) or not math.isfinite(contract[k])
                   for k in ("average_precision","curve_area","prevalence"))):
        raise ValueError("Missing numeric PR source data or connection contract")
    n = contract["threshold_count"] + 1
    if any(row["rows"] != n for row in maps):
        raise ValueError("Changed PR threshold row count")
    data = [np.asarray(sheet.to_list(row[k]), float) for row in maps for k in ("x","y")]
    if any(v.shape != (n,) for v in data) or not np.array_equal(data[0], data[2]) or not np.all(data[3] == data[3][0]):
        raise ValueError("PR comparison lines no longer share the original recall coordinates and prevalence")
    observed = describe(data[0],data[1],data[3][0],contract["average_precision"],n-1,contract["connection"])
    numeric = {"average_precision","prevalence","curve_area"}
    if (observed.keys() != contract.keys()
            or any(observed[k] != contract[k] for k in observed.keys()-numeric)
            or any(not math.isclose(observed[k],contract[k],rel_tol=1e-12,abs_tol=0.) for k in numeric)):
        raise ValueError("Native PR threshold data and declared display geometry disagree")
    code = _CODES[contract["connection"]]
    fields = ("spiLensPlotX","spiLensPlotY","spiLensPlotRows","spiLensPlotUnit","spiLensPlotLabel","spiPRSource")
    old = {k:op.get_lt_str(k) for k in fields}
    result = "spiPR"+uuid4().hex[:16]
    try:
        op.set_lt_str("spiPRSource",str(Path(__file__).with_name("origin_lens_range.c").resolve()))
        if op.lt_float('run.LoadOC("%(spiPRSource$)",16)') != 0:
            raise ValueError("Cannot verify native PR plot source bindings")
        for i,(plot,(xn,yn)) in enumerate(zip(plots,names,strict=True)):
            if layer.get_int(f"plot{i+1}.pid")!=200 or op.lt_float(f"spi_saved_lens_plot({i},0,0,0)")!=1:
                raise ValueError("Require a native worksheet-bound line for each PR curve")
            if (op.get_lt_str(fields[0]),op.get_lt_str(fields[1])) != (xn,yn):
                raise ValueError("PR native X/Y plot bindings changed")
            rows = tuple(map(int,op.get_lt_str(fields[2]).split(":")))
            if len(rows)!=4 or rows[0]!=0 or rows[2]!=0 or rows[1] not in (-1,n-1) or rows[3] not in (-1,n-1):
                raise ValueError("PR native plot no longer retains the complete threshold interval")
            sorting=f"layer.plot{i+1}.line.sortx"
            if not verify:
                plot.set_cmd(f"-l {code}")  # OriginLab Options for Lines; 11 = initial horizontal connection.
                # A missing/unknown property may also read back as zero. Prove
                # this private fresh plot supports the sorting control before
                # relying on row order; never switch sorting on a saved user graph.
                op.lt_exec(f"{sorting}=1;")
                if op.lt_float(sorting) != 1:
                    raise ValueError("Cannot verify native PR data-plot X-sort control")
                op.lt_exec(f"{sorting}=0;")
            # The expected Y short names were generated only from integer worksheet columns in a single graph.
            op.lt_exec(f"{result}=-1;")
            if op.lt_float(result) != -1:
                raise ValueError("Cannot initialize the native PR connection readback")
            op.lt_exec(f"get {yn} -l {result};")
            if op.lt_float(result) != code or op.lt_float(sorting) != 0:
                raise ValueError("Native PR line connection or stored-row drawing order failed readback")
    finally:
        try:
            op.lt_exec(f"del -v {result};")
        finally:
            for k,v in old.items():
                op.set_lt_str(k,v or "")
