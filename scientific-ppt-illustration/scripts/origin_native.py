# SPDX-License-Identifier: MIT
"""OriginPro operations. Run in a fresh external Python process on trusted sources."""

import csv
import math
import re
import shutil

import numpy as np
from native_scripts import scientific_segments
from origin_package import digest
from PIL import Image


def origin_text(value):
    value = value.replace("_(ECSA)", r"\-(ECSA)")
    return "".join((r"\+(" if level>0 else r"\-(")+part+")" if level else part
                   for part, level in scientific_segments(value))


def grouped_long_names(headers):
    """The literal native worksheet names used by a source-order linked group legend."""
    names = [origin_text(header) for header in headers]
    by_name = {}
    for col, name in enumerate(names[1:], 2):  # X is not a series in the legend.
        if name in by_name:
            earlier = by_name[name]
            raise ValueError(
                f"源表第 {earlier} 列 {headers[earlier-1]!r} 和第 {col} 列 {headers[col-1]!r} "
                f"会写入同一 Origin 系列长名称 {name!r}；请核对实验身份并在副本使用可区分的表头。"
                "不会按颜色、列号或数值猜测或重命名系列。"
            )
        by_name[name] = col
    return names


def check_workbook_readings(rows, sheet, first_row, columns=None):
    """A native Excel logical is not a measured 0/1; inspect before NumPy coercion."""
    for num, row in enumerate(rows, first_row):
        for i, value in enumerate(row):
            if type(value) is bool:
                from openpyxl.utils import get_column_letter
                col = get_column_letter(i+1 if columns is None else columns[i])
                raise ValueError(f"{sheet}!{col}{num}: Excel logical {str(value).upper()} is not a numeric reading. "
                                 "Select numeric data; do not substitute, drop or impute this observation.")


def table(path, item, *, _polar_prepared=False):
    """Read explicit XY or matrix inputs. Never infer physical coordinates."""
    excel_xy = (path.suffix.lower() == ".xlsx" and item.get("group_curves") != "require"
                and item.get("kind", "line") in ("line", "line_symbol", "scatter", "column")
                and not {"technique", "drawing", "pr_curve"}.intersection(item))
    if type(item.get("auto_yerr", False)) is not bool or (item.get("auto_yerr") and not excel_xy):
        raise ValueError("auto_yerr requires a boolean on an ordinary Excel XY panel")
    if "curves" in item or item.get("auto_yerr"):
        from origin_curves import curve_table

        result=curve_table(path, item, _polar_prepared=_polar_prepared)
        if path.suffix.lower()==".xlsx" and item.get("polarization_basis"):
            from polarization_sources import workbook_formats
            workbook_formats(path,item["column_map"])
        return result
    if "missing" in item:
        raise ValueError("Use curves for an explicit missing-value policy")
    matrix = item.get("kind") == "contour"
    if path.suffix.lower() == ".xlsx":
        import openpyxl

        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            if "sheet" not in item and len(book.sheetnames) != 1:
                raise ValueError("Select a worksheet")
            sheet = item.get("sheet", book.sheetnames[0])
            if item.get("group_curves")=="require" and "sheet" in item and sheet not in {ws.title for ws in book.worksheets}:
                raise ValueError(f"未找到指定的数值工作表 {sheet!r}；不改选活动表或近似名称。")
            grouped=item.get("group_curves")=="require"
            axes = item.get("axes",(None,None) if grouped else None)
            combo = item if item.get("kind") == "stacked_combo" else None
            if (not matrix and (item.get("group_curves") == "require" or combo is not None)
                    and isinstance(axes, (tuple, list)) and len(axes) == 2
                    and type(item.get("header_row", 1)) is int):
                from workbook_percent import grouped_axis_rows
                rows = list(grouped_axis_rows(book[sheet], axes, item.get("header_row", 1), combo=combo,condition_headers=grouped))
            else:
                rows = list(book[sheet].values)
        finally:
            book.close()
    else:
        with path.open(encoding=item.get("encoding", "utf-8-sig"), newline="") as f:
            rows = list(
                csv.reader(
                    f,
                    delimiter=item.get(
                        "delimiter",
                        "\t" if path.suffix.lower() in (".tsv", ".txt") else ",",
                    ),
                )
            )
    h = item.get("header_row", 1)
    if type(h) is not int or h < 1 or (matrix and "header_row" in item):
        raise ValueError("header_row is 1-based and for XY data only")
    if excel_xy and "auto_yerr" not in item and h <= len(rows):
        from origin_errors import has_errors
        if has_errors(rows[h-1]):
            from origin_curves import curve_table
            item["auto_yerr"] = True
            return curve_table(path, item, _cached=(sheet, rows))
    rows = rows[h - 1 :]
    if not rows:
        raise ValueError("Empty data")
    headers = [] if matrix else rows.pop(0)
    if not matrix and item.get("group_curves") == "require" and headers:
        # A raw shared-X group promises the author's series names AND all
        # readings. A numeric first X cell cannot establish a header row.
        # Numeric Y labels (e.g. temperatures) next to a named X are valid.
        headers = ["" if value is None else str(value) for value in headers]
        try:
            float(headers[0])
        except ValueError:
            pass
        else:
            raise ValueError("原生曲线组需要明确命名的 X 列和系列表头；不能把首个实测点当作表头或图例。请在副本首行添加来自采集记录的列名并保留所有数据行。")
        if len(set(headers))!=len(headers):
            raise ValueError("原生曲线组发现重复的显示表头；请提供可区分各实测条件的源系列名。")
        if any(not name.strip() for name in headers):
            raise ValueError("原生曲线组的每一列都需要非空表头；不猜测原始系列名。")
        grouped_long_names(headers)  # distinct source spellings can encode to one native legend label
    if path.suffix.lower() == ".xlsx":
        check_workbook_readings(rows, sheet, h if matrix else h+1)
    data = np.asarray(rows, dtype=np.float64)
    columns = 1 if item.get("kind") in ("box", "violin", "raincloud") else 2
    if data.ndim != 2 or len(data) < 2 or data.shape[1] < columns or not np.isfinite(data).all():
        raise ValueError(
            "Expected finite rectangular data with at least 2 rows and columns"
        )
    if matrix:
        bounds = item.get("xymap", [])
        if (
            len(bounds) != 4
            or not all(math.isfinite(v) for v in bounds)
            or not (bounds[1] > bounds[0] and bounds[3] > bounds[2])
        ):
            raise ValueError("Supply known X and Y min/max for the matrix")
    elif len(headers) != data.shape[1] or not all(headers):
        raise ValueError("Expected one header for each data column")
    from polarization_sources import active as is_polarization, shared as bind_polarization
    if is_polarization(item):
        from polarization_voltage import resolve,convert
        if not _polar_prepared:resolve(item,path,{})
        bind_polarization(item,list(map(str,headers)))
        proofs=item["polarization_basis"];original=data[:,0].copy()
        headers=list(headers);headers[0]=proofs[0]["plot_x"]
        if proofs[0].get("family") in ("gitt","nyquist","tafel"):
            from gitt_trace import scaled
            data[:,0]=scaled(original,proofs[0],"x")
            for j,proof in enumerate(proofs,1):
                data[:,j]=scaled(data[:,j],proof,"y");headers[j]=proof["plot_y"]
        else:data[:,0]=convert(original,proofs[0])
        if proofs[0].get("family")=="nyquist":
            from nyquist_trace import verify_labels
            verify_labels(headers[1:])
        for proof in proofs[1:]:
            proof.update({k:proofs[0][k] for k in ("source_x_sha256","plot_x_sha256")})
        if path.suffix.lower()==".xlsx":
            from polarization_sources import workbook_formats
            workbook_formats(path,[{"sheet":sheet,"header_row":h,"rows":len(data),"source_columns":range(len(headers))}])
    return list(map(str, headers)), data


def style_graph(op, graph, settings):
    """Change only requested properties. Preserve source formatting by default."""
    font = settings.get("font")
    if font and not re.fullmatch(r"[\w .-]+", font):
        raise ValueError("Invalid font family")
    colors = settings.get("colors")
    if colors is not None and (
        not colors or any(not re.fullmatch(r"#[a-fA-F0-9]{6}", c) for c in colors)
    ):
        raise ValueError("Expected hex series colors")
    for layer in graph:
        layer.activate()
        for a in ("x", "y", "x2", "y2"):
            for opt, key in [("tick_pt", "label.pt"), ("axis_pt", "thickness")]:
                if opt in settings:
                    op.lt_exec(f"layer.{a}.{key}={settings[opt]};")
            if font:
                op.lt_exec(f"layer.{a}.label.font=font({font});")
        if "colorbar_pt" in settings and math.isfinite(
            op.lt_float("spectrum1.labels.fsize")
        ):
            op.lt_exec(f"spectrum1.labels.fsize={settings['colorbar_pt']};")
            if font:
                op.lt_exec(f"spectrum1.labels.font=font({font});")
        for name in ("XB", "YL", "XT", "YR"):
            title = layer.label(name)
            if title:
                if font:
                    title.set_int("font", int(op.lt_float(f"font({font})")))
                if "title_pt" in settings:
                    title.set_float("fsize", settings["title_pt"])
        for i, plot in enumerate(layer.plot_list()):
            if colors:
                plot.color = colors[i % len(colors)]
            if "line_pt" in settings:
                plot.set_float("line.width", settings["line_pt"])


def color_scale(layer, item, matrix):
    """Change the native palette and color bar, leaving measured cells unchanged."""
    opts = item["color_scale"]
    allowed = {"flip", "decimals", "endcaps", "width_percent", "gap_percent"}
    if not isinstance(opts, dict) or opts.keys() - allowed:
        raise ValueError("Unknown color_scale setting")
    commands = []
    if "flip" in opts:
        if type(opts["flip"]) is not bool:
            raise ValueError("Expected boolean flip")
        commands += [f"layer.cmap.flippal={int(opts['flip'])}", "layer.cmap.updateScale()"]
    if "decimals" in opts:
        n = opts["decimals"]
        if type(n) is not int or not 0 <= n <= 12:
            raise ValueError("Specify 0 to 12 decimal places")
        labels = [format(v, f".{n}f") for v in item.get("levels", [])]
        if len(set(labels)) != len(labels):
            raise ValueError("Increase decimals to distinguish adjacent scale labels")
        commands.extend(["spectrum1.labels.autodisp=0", "spectrum1.labels.numdisp=1",
                         f"spectrum1.labels.decplaces={n}"])
    for key, prop in (("width_percent", "barthick"), ("gap_percent", "lgap")):
        if key in opts:
            from origin_projects import number

            value = number(opts[key], 1 if key == "width_percent" else 0, 1000)
            commands.append(f"spectrum1.{prop}={value}")
    if opts.get("endcaps", "preserve") not in ("preserve", "match"):
        raise ValueError("Choose preserve or match for color scale endcaps")
    if opts.get("endcaps") == "match":
        edges = item.get("levels")
        if not edges or np.nanmin(matrix) < edges[0] or np.nanmax(matrix) > edges[-1]:
            raise ValueError("Match endcaps only when explicit levels span the data")
        count = (len(edges)-1)*(1+item.get("level_minors",0))
        commands.extend(["layer.cmap.colorBelow=layer.cmap.color1",
                         f"layer.cmap.colorAbove=layer.cmap.color{count}"])
    layer.lt_exec(";".join(commands+["doc -uw;"]))


def create(op, path, item, opts, preset, *, parsed=None):
    headers, data = table(path, item) if parsed is None else parsed
    if "curves" in item and any(m["gaps"] for m in item["column_map"]):
        item.setdefault("kind", "line_symbol")
    kind = item.get("kind", "line")
    op.new()
    dedicated = kind in ("box", "violin", "raincloud", "ternary")
    if dedicated:
        from origin_specialty import samples

        sheet, graph = samples(op, headers, data, item)
        layer = graph[0]
        bindings = []
    elif kind == "contour":
        sheet = op.new_sheet("m")
        sheet.from_np(data)
        sheet.xymap = item["xymap"]
        cells = item.get("heatmap", False)
        graph = op.new_graph(template=item.get("template", "HeatMap" if cells else "contour"))
        layer = graph[0]
        plot = layer.add_mplot(sheet, 0, type=105 if cells else "contour")
        if not plot:
            raise ValueError("Origin rejected matrix plot")
        layer.rescale()
        layer.activate()
        op.lt_exec("spectrum1.title=0;")
        if "levels" in item:
            from origin_changes import set_levels

            set_levels(plot, item["levels"], item.get("level_minors", 0))
        elif "level_minors" in item:
            raise ValueError("level_minors requires explicit levels")
        if "palette" in item:
            plot.colormap = item["palette"]
        elif cells:
            plot.colormap = "Viridis.PAL"
        if "color_scale" in item:
            color_scale(layer, item, data)
        if cells:
            layer.lt_exec("layer.x.label.rotate=0;")
            if item.get("reverse_x"):
                layer.lt_exec("layer.x.reverse=1;")
            item["origin_plot_id"] = 105
        if item.get("fill_only") and not cells:
            layer.activate()
            op.lt_exec(
                "layer.cmap.showLines(3);layer.cmap.showLabels(3);layer.cmap.updateScale();"
            )
    else:
        codes = {
            "line": "l",
            "scatter": "s",
            "line_symbol": "y",
            "column": "c",
            "dual_y": "l",
        }
        if kind == "dual_y" and (
            len(headers) != 3
            or set(item).intersection(
                {"curves", "template", "x_scale", "y_scale", "reverse_x"}
            )
            or item.get("legend", "hide") != "hide"
            or not item.get("right_title")
        ):
            raise ValueError(
                "dual_y needs X,left,right, linear axes, right_title and no template or legend"
            )
        bindings = (
            item["column_map"]
            if "curves" in item
            else [
                dict(x=0, y=j, yerr=-1, rows=len(data)) for j in range(1, len(headers))
            ]
        )
        if "series" in item and len(item["series"]) != len(bindings):
            raise ValueError("Expected one identity per series")
        if "x_scale" in item or "y_scale" in item:
            from origin_curves import validate_scales

            validate_scales(data, bindings, item)
        from origin_series import resolve_plots

        resolve_plots(item, bindings)
        sheet = op.new_sheet()
        sheet.cols = data.shape[1]
        for binding in bindings:
            for key, role in (("x", "X"), ("y", "Y"), ("yerr", "E")):
                j = binding[key]
                if (
                    j < 0
                    or key == "x"
                    and binding is not bindings[0]
                    and "curves" not in item
                ):
                    continue
                sheet.from_list(
                    j,
                    data[: binding["rows"], j].tolist(),
                    lname=origin_text(headers[j]),
                    axis=role,
                )
        graph = op.new_graph(
            template="StackColumn"
            if kind == "stacked_combo"
            else item.get("template", "line")
        )
        layer = graph[0]
        if kind == "stacked_combo":
            from origin_combo import draw

            draw(sheet, graph, item, headers, data)
        else:
            for i, series in enumerate(bindings):
                if kind == "dual_y" and i == 1:
                    layer.rescale()
                    layer = graph.add_layer(2)
                plot = layer.add_plot(
                    sheet,
                    series["y"],
                    series["x"],
                    type=codes[series.get("kind") or kind],
                    colyerr=series["yerr"],
                )
                if plot is None:
                    raise ValueError("Origin refused XY or error binding")
            for axis in ("x", "y"):
                if axis + "_scale" in item:
                    layer.axis(axis).scale = item[axis + "_scale"]
            layer.rescale()
            if (
                any(m["yerr"] >= 0 for m in bindings)
                and not item.get("template")
                and layer.axis("x").scale == 1
            ):
                # Leave room for error bar caps at both ends of the X range.
                low, high, _ = layer.xlim
                xs = np.concatenate([data[: m["rows"], m["x"]] for m in bindings])
                pad = 0.04 * float(np.ptp(xs))
                layer.set_xlim(
                    min(low, float(xs.min()) - pad), max(high, float(xs.max()) + pad)
                )
            if {"tick_direction", "minor_ticks", "max_ticks"}.intersection(item):
                from origin_curves import apply_axis_options

                apply_axis_options(layer, item)
            if "reverse_x" in item:
                if type(item["reverse_x"]) is not bool:
                    raise ValueError("reverse_x must be boolean")
                layer.lt_exec(f"layer.x.reverse={int(item['reverse_x'])};")
            if kind == "dual_y":
                layer.label("YR").text = origin_text(item["right_title"])
                for axis_layer in graph:
                    axis_layer.activate()
                    if axis_layer.label("Legend"):
                        axis_layer.lt_exec("legend.show=0;")
                layer = graph[0]
            elif len(headers) > 2:
                layer.lt_exec("legend -r;")
    sheet.get_book().name = "PanelData"
    graph.activate()
    layer.activate()
    titles = item.get("axes", headers if len(headers) == 2 else None)
    if kind == "ternary":
        titles = headers[:2]
    if not titles or len(titles) != 2:
        raise ValueError("Specify both axis titles, including known units")
    for name, value in zip(("XB", "YL"), titles):
        if kind == "ternary":
            break
        axis = layer.label(name)
        if axis is None:
            raise ValueError("Missing axis title in template")
        axis.text = origin_text(value)
    defaults = {}
    if not item.get("template"):
        style = preset.get("style", {})
        for key, source in [
            ("font", "fontFace"),
            ("tick_pt", "tickLabelPt"),
            ("title_pt", "axisTitlePt"),
            ("axis_pt", "axisThicknessPt"),
            ("line_pt", "lineWidthPt"),
        ]:
            if source in style:
                defaults[key] = style[source]
        if kind != "contour" and preset.get("colors"):
            defaults["colors"] = preset["colors"][
                "themePalette" if len(headers) == 2 else "groupCurvePalette"
            ]
    if (
        kind not in ("contour", "dual_y", "stacked_combo")
        and not item.get("template")
        and not defaults.get("colors")
        and len(bindings) > 1
    ):
        from origin_layers import series_colors

        defaults["colors"] = series_colors([headers[m["y"]] for m in bindings])
    if "_author_style" in item:
        from origin_author_style import appearance as author_appearance

        opts = author_appearance(item, len(bindings), opts)
    appearance = defaults | opts
    # Record and verify what Origin can actually store after an OPJU round trip.
    from origin_publication import METRICS, stored_points

    requested = {k: v for k, v in appearance.items() if k in METRICS}
    storage = {}
    appearance.update(stored_points(requested, receipt=storage))
    if not item.get("template"):
        item["tick_weights"] = {k:appearance[k] for k in ("major_tick_pt","minor_tick_pt") if k in appearance}
    if dedicated:
        appearance.pop("line_pt", None)
    if kind == "contour":
        # A contour's data scale uses a palette, never line-series colors.
        appearance.pop("colors", None)
        appearance.pop("line_pt", None)
    if "curves" in item and appearance.get("colors"):
        colors = appearance["colors"]
        appearance["colors"] = [
            colors[i % len(colors)]
            for i, m in enumerate(bindings)
            for _ in range(1 + (m["yerr"] >= 0))
        ]
    if kind == "contour" and "tick_pt" in appearance:
        appearance.setdefault("colorbar_pt", appearance["tick_pt"])
    # Only fresh, homogeneous, unstyled line series are auto-grouped. Allocate the
    # per-series palette once to the group rather than pinning each member's RGB.
    from origin_series import line_group_spec, native_line_group

    group_spec = line_group_spec(item, bindings if not dedicated and kind != "contour" else [],
                                 appearance.get("colors"))
    style_graph(op, graph, {k: v for k, v in appearance.items() if k != "colors"}
                if group_spec else appearance)
    if not item.get("template"):
        from origin_layers import fresh_axes

        fresh_axes(graph, item, appearance)
        if "curve_styles" in item or "axis_options" in item:
            from origin_series import apply_series, windows

            apply_series(graph[0], item)
            windows(graph[0], item)
    if dedicated:
        from origin_specialty import finish_samples

        finish_samples(op, layer, item, headers, appearance)
    # Keep source points separate from the final on-slide estimate.
    item["source_points"] = {
        k: appearance[k]
        for k in ("tick_pt", "title_pt", "colorbar_pt", "axis_pt", "line_pt")
        if k in appearance and (k != "colorbar_pt" or kind == "contour")
    }
    if not item.get("template") and not item.get("drawing") and item.get("xy_plots"):
        receipt = {k: storage[k] for k, v in item["source_points"].items()
                   if k in storage and (v != requested[k] or k in item.get("_author_style", {}))}
        if receipt:
            item["point_storage"] = receipt
    if kind == "stacked_combo":
        from origin_combo import style

        style(op, graph, item, headers, appearance)
    if kind == "dual_y":
        colors = appearance.get("colors")
        if not colors:
            # Keep the axes distinguishable even when no palette is supplied.
            from colorsys import hls_to_rgb

            hue = int(digest("|".join(headers).encode())[:4], 16) / 65536
            colors = [
                "#%02X%02X%02X"
                % tuple(round(255 * v) for v in hls_to_rgb((hue + d) % 1, 0.32, 0.72))
                for d in (0, 0.46)
            ]
        if len(colors) != 2 or colors[0].lower() == colors[1].lower():
            raise ValueError("Provide two distinct dual-axis colors")
        item["colors"] = list(colors)
        for i, l in enumerate(graph):
            l.activate()
            l.plot_list()[0].color = colors[i]
            axis = "y2" if i else "y"
            n = l.plot_list()[0].get_int("color")
            op.lt_exec(f"layer.{axis}.label.color={n};")
            l.label("YR" if i else "YL").set_int("color", n)
        layer.activate()
        op.lt_exec("layer.unit=1;layer.left=20;layer.width=60;layer.factor=1;doc -uw;")
    if item.get("reverse_x") and not item.get("template") and kind != "contour":
        # Reversed X places Y titles to the right. Reserve room after text sizing.
        old = int(op.lt_float("layer.unit"))
        op.lt_exec(
            "layer.unit=1;layer.left=9;layer.top=11.6;layer.width=64;"
            f"layer.height=71.79;layer.factor=1;layer.unit={old};doc -uw;"
        )
    if (
        kind != "contour"
        and layer.label("Legend")
        and (
            item.get("legend") == "hide"
            or (
                "legend" not in item
                and not item.get("template")
                and item.get("technique")
                and len(bindings) == 1
                and re.fullmatch(
                    r"Y\d*", headers[bindings[0]["y"]], flags=re.IGNORECASE
                )
            )
        )
    ):
        layer.lt_exec("legend.show=0;")
    if "events" in item:
        from origin_combo import add_events

        add_events(layer, item, data)
    if group_spec:
        native_line_group(op, graph, group_spec)
        item["native_line_group"] = group_spec
    if "pr_curve" in item:
        from origin_pr_curve import native as native_pr
        native_pr(op, graph, item)
    if item.get("drawing"):
        item["_drawing_style"] = appearance
    return graph


def read_xy(sheet, expected):
    actual = np.full_like(expected, np.nan)
    for j in range(expected.shape[1]):
        values = sheet.to_list(j)
        if len(values) > len(expected):
            raise ValueError("Unexpected extra Origin rows")
        actual[: len(values), j] = values
    return actual


def verify_table(op, src, item, data=None, *, return_values=False):
    if data is None:
        _, data = table(src, item)
    matrix = item.get("kind") == "contour"
    sheet = op.find_sheet("m" if matrix else "w", "[PanelData]1")
    if sheet is None:
        raise ValueError("Missing PanelData source sheet")
    if "category_column" in item:
        labels = sheet.to_list(item["category_column"])
        expected_labels = [origin_text(k) for k in item["drawing"]["categories"]]
        if [str(k) for k in labels[:len(expected_labels)]] != expected_labels:
            raise ValueError("Changed category labels")
    if matrix:
        from origin_distributions import matrix_map_matches

        saved = sheet.to_np2d()
        if not matrix_map_matches(sheet.xymap, item["xymap"], data.shape):
            raise ValueError("Changed matrix coordinates")
    else:
        saved = read_xy(sheet, data)
    if not np.array_equal(saved, data, equal_nan=True):
        raise ValueError(f"Source data changed: {item['id']}")
    if return_values:
        return saved
    return dict(
        shape=list(data.shape), numbers_sha256=digest(data.astype("<f8").tobytes())
    )


def select_graph(op, name=None):
    graphs = op.graph_list("p")
    matches = [g for g in graphs if not name or g.name == name]
    if len(matches) != 1:
        raise ValueError(f"Choose one Graph from {[g.name for g in graphs]}")
    g = matches[0]
    g.activate()
    g[0].activate()
    return g


def reopen(op, path, name):
    op.new()
    if not op.open(str(path)):
        raise ValueError(f"Cannot open project {path.name}")
    return select_graph(op, name)


def measure(op, graph, image, index=0, composite=None):
    graph.activate()
    layer = graph[index]
    layer.activate()
    n = op.lt_float
    # Changing units is only used on the working project; restore before copying.
    old = int(n("layer.unit"))
    if old == 7:
        raise ValueError("Select the primary layer instead of a linked layer")
    try:
        op.lt_exec("layer.unit=1;")
        x, y, w, h = [n("layer." + s) / 100 for s in ("left", "top", "width", "height")]
        op.lt_exec("layer.unit=4;")
        layer_mm = [n("layer.width"), n("layer.height")]
    finally:
        op.lt_exec(f"layer.unit={old};doc -uw;")
    graph.save_fig(str(image), width=1300)
    with Image.open(image) as im:
        mask = np.asarray(im.convert("RGB")).min(axis=2) < 225
    yy, xx = np.nonzero(mask)
    if not len(xx):
        raise ValueError("Empty graph")
    # Split Y and marginal axes occupy a single combined panel frame.
    if composite and "broken_axis" in composite:
        y -= h * 0.565 / 0.435
        h /= 0.435
        layer_mm[1] /= 0.435
    if composite and "marginal" in composite:
        y -= h * 0.24 / 0.76
        h /= 0.76
        w /= 0.76
        layer_mm = [v / 0.76 for v in layer_mm]
    ph, pixels = mask.shape
    # Integer raster export dimensions round differently from an OLE page.
    # Use the physical layer for geometry, raster pixels only for ink bounds.
    pw = ph * h / w * layer_mm[0] / layer_mm[1]
    return dict(
        size=[pw, ph],
        frame=[x * pw, y * ph, (x + w) * pw, (y + h) * ph],
        ink=[
            int(xx.min()) * pw / pixels,
            int(yy.min()),
            int(xx.max() + 1) * pw / pixels,
            int(yy.max() + 1),
        ],
        layer_mm=layer_mm,
        tick_pt=min(n("layer.x.label.pt"), n("layer.y.label.pt")),
        layer_factor=n("layer.factor"),
        tick_weights_pt={
            axis: [round(v,3) if math.isfinite(v) else None for v in
                   (n(f"layer.{axis}.tickthickness"),n(f"layer.{axis}.mtickthickness"))]
            for axis in ("x","y")
        },
        native_style=dict(
            tick=[
                (
                    n(f"layer.{axis}.label.font"),
                    n(f"layer.{axis}.label.pt"),
                    n(f"layer.{axis}.thickness"),
                )
                for axis in ("x", "y")
            ],
            titles=[
                (t.get_int("font"), t.get_float("fsize"))
                if (t := layer.label(name))
                else None
                for name in ("XB", "YL")
            ],
            lines=sorted({plot.get_float("line.width") for plot in layer.plot_list()}),
        ),
        reversed_x=bool(n("layer.x.reverse")),
        graph=graph.name,
        plots=[[p.name for p in l.plot_list()] for l in graph],
    )


def linked_right(graph):
    return (
        len(graph) == 2
        and [graph[1].get_int(k) for k in ("unit", "link", "x.link", "y.link")]
        == [7, 1, 1, 0]
        and bool(graph[1].label("YR"))
    )


def reframe(op, graph, ratio):
    """Change the layer, not PPT scaling. Preserve physical margins and layer factor."""
    if len(graph) != 1 and not linked_right(graph):
        raise ValueError("Multi-layer reflow needs a matching Origin template")
    graph.activate()
    graph[0].activate()
    n = op.lt_float
    old = int(n("layer.unit"))
    op.lt_exec("layer.unit=4;")
    x, y, w, h, factor = [
        n("layer." + s) for s in ("left", "top", "width", "height", "factor")
    ]
    new = ratio * h
    # Derive page units/mm from this project rather than assuming a printer DPI.
    op.lt_exec("layer.unit=1;")
    scale = n("page.width") * n("layer.width") / 100 / w
    page = round(n("page.width") + (new - w) * scale)
    op.lt_exec(
        f"layer.unit=4;page.kar=0;page.width={page};layer.left={x};layer.top={y};"
        f"layer.width={new};layer.height={h};layer.factor={factor};layer.unit={old};doc -uw;"
    )


def plot_roles(item):
    return [k for m in item["column_map"] for k in ("y", "yerr") if m[k] >= 0]


def verify_points(op, graph, item):
    expected = item["source_points"]
    if line := item.get("point_storage", {}).get("line_pt"):
        plots = graph[0].plot_list()
        indices = [row["index"] for row in item["xy_plots"] if row["kind"] in ("line", "line_symbol")]
        if indices:
            widths = [plots[i].get_float("line.width") for i in indices]
            if any(not math.isclose(v, expected["line_pt"], abs_tol=.01) for v in widths):
                raise ValueError(f"Origin line width mismatch: requested {line['requested_pt']} pt, "
                                 f"write {expected['line_pt']} pt, reopened {widths} pt")
            line["reopened_pt"] = widths
    if "curve_styles" in item or "symbol_pt" in expected:
        from origin_series import apply_series

        apply_series(graph[0], item, symbol_pt=expected.get("symbol_pt"), verify=True)
    if "axis_options" in item:
        from origin_series import windows

        windows(graph[0], item, verify=True)
    if "legend_tokens" in item:
        legend = graph[0].label("Legend")
        if not legend or legend.text.splitlines() != item["legend_tokens"].splitlines():
            raise ValueError("Origin legend lost its linked series order")
    check = item.get("legend_check", {})
    if check.get("status") == "clear" and "rendered_box_px" in check:
        graph[0].activate()
        legend = graph[0].label("Legend")
        if (not legend or op.lt_float("legend.show") != 1
                or not math.isclose(legend.get_float("fsize"), check["legend_pt"], abs_tol=.01)
                or any(not math.isclose(op.lt_float("legend."+dim), check[dim], abs_tol=3)
                       for dim in ("left", "top"))):
            raise ValueError("Verified legend placement or type size changed during save")
    if "legend_pt" in expected and (legend := graph[0].label("Legend")):
        if not math.isclose(legend.get_float("fsize"), expected["legend_pt"], abs_tol=0.01):
            raise ValueError("Origin legend size changed during save")
    for layer in graph:
        layer.activate()
        if "tick_pt" in expected and any(
            not math.isclose(
                op.lt_float(f"layer.{a}.label.pt"), expected["tick_pt"], abs_tol=0.01
            )
            for a in ("x", "y", "x2", "y2")
        ):
            raise ValueError("Origin tick size changed during save")
        if "axis_pt" in expected and any(
            not math.isclose(
                op.lt_float(f"layer.{a}.thickness"), expected["axis_pt"], abs_tol=0.01
            )
            for a in ("x", "y", "x2", "y2")
        ):
            raise ValueError("Origin axis thickness changed during save")
        if "title_pt" in expected and any(
            not math.isclose(
                label.get_float("fsize"), expected["title_pt"], abs_tol=0.01
            )
            for name in ("XB", "YL", "XT", "YR")
            if (label := layer.label(name))
        ):
            raise ValueError("Origin title size changed during save")
    graph[0].activate()
    if (
        item.get("kind") == "contour"
        and "colorbar_pt" in expected
        and not math.isclose(
            op.lt_float("spectrum1.labels.fsize"), expected["colorbar_pt"], abs_tol=0.01
        )
    ):
        raise ValueError("Origin colorbar size changed during save")


def verify_axes(graph, item, *, op=None):
    if "pr_curve" in item:
        from origin_pr_curve import native as native_pr
        native_pr(op, graph, item, verify=True)
    if item.get("native_line_group"):
        from origin_series import native_line_group

        if op is None:
            raise ValueError("Origin session required to verify the native group palette")
        native_line_group(op, graph, item["native_line_group"], verify=True)
    layer = graph[0]
    if item.get("kind") == "dual_y":
        if (
            not linked_right(graph)
            or not np.allclose(layer.xlim[:2], graph[1].xlim[:2])
            or graph[1].label("YR").text != origin_text(item["right_title"])
            or ["#%02X%02X%02X" % tuple(p.color) for l in graph for p in l.plot_list()]
            != [c.upper() for c in item["colors"]]
            or [[p.name for p in l.plot_list()] for l in graph]
            != [["PanelData_B"], ["PanelData_C"]]
        ):
            raise ValueError("Dual Y linkage, title, color or dataset mismatch")
    for axis in ("x", "y"):
        if (
            axis + "_scale" in item
            and layer.axis(axis).scale
            != {"linear": 1, "log10": 2}[item[axis + "_scale"]]
        ):
            raise ValueError(f"Origin {axis} scale mismatch")
    if "category_column" in item:
        if layer.get_int("x.label.type") != 2 or not layer.get_str("x.label.dataset"):
            raise ValueError("Missing Origin category binding")
    if "reverse_x" in item:
        layer.activate()
        if bool(layer.get_int("x.reverse")) != item["reverse_x"]:
            raise ValueError("Origin X direction mismatch")
    if "curves" in item:
        from openpyxl.utils import get_column_letter

        expected = [
            "PanelData_" + get_column_letter(m[k] + 1)
            for m in item["column_map"]
            for k in ("y", "yerr")
            if m[k] >= 0
        ]
        if [p.name for p in layer.plot_list()] != expected:
            raise ValueError("Changed Origin Y or error binding")
        if item.get("colors"):
            palette = item["colors"]
            colors = [
                palette[i % len(palette)].upper()
                for i, m in enumerate(item["column_map"])
                for _ in range(1 + (m["yerr"] >= 0))
            ]
            observed = (item["native_line_group"]["colors"] if item.get("native_line_group")
                        else ["#%02X%02X%02X" % tuple(p.color) for p in layer.plot_list()])
            if observed != colors:
                raise ValueError("Changed Origin curve or error color")


def _print_height(op, graph, width):
    """Map full exported page width to the primary layer's height in mm."""
    layer = graph[0]
    layer.activate()
    old = int(op.lt_float("layer.unit"))
    try:
        op.lt_exec("layer.unit=1;")
        fraction = op.lt_float("layer.width") / 100
        op.lt_exec("layer.unit=4;")
        return width * fraction * op.lt_float("layer.height") / op.lt_float("layer.width")
    finally:
        op.lt_exec(f"layer.unit={old};")


def prepare(op, item, source, project, opts, preset, *, native_only=False, print_width_mm=None):
    raw = source.suffix.lower() not in (".opj", ".opju")
    if "pr_curve" in item and not raw:
        raise ValueError("A precision-recall data handoff cannot override a saved project's line connections")
    if "native_line_group" in item:
        raise ValueError("native_line_group is a generated verification record, not an input")
    if not raw and item.get("group_curves", "off") != "off":
        raise ValueError("Native curve grouping applies only to newly created XY graphs")
    if item.get("legend", "preserve") not in ("preserve", "auto", "hide"):
        raise ValueError("legend must be preserve, hide or auto")
    if raw:
        parsed = table(source, item)
        graph = create(op, source, item, opts, preset, parsed=parsed)
        # Apply a known single-panel aspect before the first save to avoid a second open/save cycle.
        if (native_only or item.get("span", 1) == 1) and not item.get("template"):
            ratio = opts.get("aspect")
            if "frame_width" in opts and "frame_height" in opts:
                ratio = opts["frame_width"] / opts["frame_height"]
            if item.get("kind") == "ternary":
                # Origin's triangle occupies sqrt(3)/2 of the layer height.
                reframe(op, graph, 1.0)
            elif ratio:
                reframe(op, graph, ratio)
    else:
        copy = project.with_suffix(source.suffix)
        shutil.copyfile(source, copy)
        graph = reopen(op, copy, item.get("graph"))
        style_graph(op, graph, opts)
    if item.get("print_targets") and (native_only or "frame_height" in opts and "box_mm" not in item):
        from origin_publication import apply

        if print_width_mm is not None:
            height = _print_height(op, graph, print_width_mm)
            item["export_layer_height_mm"] = height
        elif "frame_height" in opts:
            height = opts["frame_height"]
        else:
            raise ValueError("Set frame_height for publication_pt with single OPJU output")
        apply(op, graph, item, height)
    if raw and item.get("cells"):
        from origin_cells import decorate_cells

        decorate_cells(op, graph, item, parsed[1], opts)
    if raw and item.get("drawing"):
        from origin_layers import decorate

        appearance = item.pop("_drawing_style")
        decorate(
            op, graph, item, parsed[1], appearance,
            explicit_colors=bool(item.get("colors") or opts.get("colors") or preset.get("colors")),
        )
    if raw and item.get("kind") != "contour":
        use_auto = (
            any(k in item for k in ("technique", "curves", "legend_policy"))
            or item.get("kind") == "stacked_combo"
            or len(item.get("xy_plots", ())) > 1 and not item.get("drawing")
        ) and not item.get("template")
        if item.get("legend", "auto" if use_auto else "preserve") == "auto":
            from origin_legend import arrange

            graph = arrange(op, graph, item, project)
    name = graph.name
    if not op.save(str(project)):
        raise ValueError("Origin save failed")
    g = reopen(op, project, name)
    if raw:
        verify_axes(g, item, op=op)
        if item.get("kind") == "contour" and "levels" in item:
            from origin_changes import set_levels

            set_levels(g[0].plot_list()[0], item["levels"], item.get("level_minors", 0), verify=True)
        if item.get("kind") in ("box","raincloud","violin","ternary"):
            from openpyxl.utils import get_column_letter

            n = 1 if item["kind"] == "ternary" else parsed[1].shape[1]
            if [plot.name for plot in g[0].plot_list()] != [
                "PanelData_" + get_column_letter(i+1) for i in range(n)
            ]:
                raise ValueError("Specialty plot lost its source-column bindings")
        if item.get("source_points"):
            verify_points(op, g, item)
        if "events" in item:
            from origin_combo import verify_events

            verify_events(g[0], item)
    if raw and item.get("kind") == "stacked_combo":
        from origin_combo import verify_combo

        verify_combo(op, g, item, parsed[1])
    elif "series" in item and "colors" in item:
        observed = item["native_line_group"]["colors"] if item.get("native_line_group") else [
            "#%02X%02X%02X" % tuple(p.color)
            for l in (g if item.get("kind") == "dual_y" else [g[0]])
            for p in l.plot_list()
        ]
        if "curves" in item:
            observed = [
                c for c, m in zip(observed, plot_roles(item), strict=True) if m == "y"
            ]
        if observed != [c.upper() for c in item["colors"]]:
            raise ValueError(f"{item['id']}: Origin series color mismatch")
        item["verified_colors"] = observed
    check = (
        verify_table(op, source, item, parsed[1])
        if raw
        else {"status": "source project, inspect plot ranges"}
    )
    return g, check


def recover_table(op, src, item):
    """For graphs authored here, recover embedded XY datasets or native matrix."""
    _, expected = table(src, item)
    if item.get("kind") == "contour":
        return verify_table(op, src, item, expected, return_values=True)
    from openpyxl.utils import get_column_letter

    sheet = op.find_sheet("w", "[PanelData]1")
    if sheet is None:
        # Origin may store graph datasets without a visible worksheet.
        sheet = op.new_sheet()
        sheet.cols = expected.shape[1]
        for n in range(sheet.cols):
            name = get_column_letter(n + 1)
            sheet.lt_exec(f"col({name})=PanelData_{name};")
    actual = read_xy(sheet, expected)
    if not np.array_equal(expected, actual, equal_nan=True):
        raise ValueError(f"Embedded XY mismatch: {item['id']}")
    return actual
