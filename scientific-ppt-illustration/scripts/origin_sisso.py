# SPDX-License-Identifier: MIT
"""Plot completed SISSO regressions. Treat descriptor expressions solely as text."""

import csv
from pathlib import Path

import numpy as np

from origin_distributions import Panel


def mapping(job):
    actual = job["actual"]
    predictions = job.get("predictions", {})
    descriptors = job.get("descriptors", [])
    if (
        not isinstance(predictions, dict)
        or not isinstance(descriptors, list)
        or len(descriptors) not in (0, 2)
    ):
        raise ValueError(
            "Map model names to prediction fields and select zero or two descriptors"
        )
    fields = [actual, *predictions.values(), *descriptors]
    if "sample_id" in job:
        fields.append(job["sample_id"])
    if not all(
        isinstance(s, str) and s.strip() for s in [*fields, *predictions]
    ) or len(set(fields)) != len(fields):
        raise ValueError(
            "Use distinct field names for the sample ID, target, predictions and descriptors"
        )
    if not predictions and not descriptors:
        raise ValueError("Provide completed predictions or a descriptor pair")
    return actual, predictions, descriptors


def read_sisso(path, job):
    """Parse only mapped numeric values. Keep text sample IDs on the array dtype."""
    actual, models, features = mapping(job)
    fields = [actual, *models.values(), *features]
    sample = job.get("sample_id")
    rownum = job.get("header_row")
    if rownum is not None and (type(rownum) is not int or rownum < 1):
        raise ValueError("header_row starts at 1")
    required = set(fields)
    if sample:
        required.add(sample)
    names = None
    rows = []
    ids = []
    delimiter = job.get("delimiter")
    if (
        delimiter is not None
        and delimiter != "whitespace"
        and (not isinstance(delimiter, str) or len(delimiter) != 1)
    ):
        raise ValueError("Use whitespace or a single separator")
    with Path(path).open(encoding=job.get("encoding", "utf-8-sig")) as f:
        for i, text in enumerate(f, 1):
            text = text.strip()
            if not text or (names is not None and text.startswith("#")):
                continue
            if names is None:
                if rownum is not None and i != rownum:
                    continue
                text = text.removeprefix("#").strip()
                delim = delimiter or ("," if "," in text else "whitespace")
            row = (
                text.split()
                if delim == "whitespace"
                else [
                    s.strip()
                    for s in next(
                        csv.reader([text], delimiter=delim, skipinitialspace=True)
                    )
                ]
            )
            if names is None:
                if not required.issubset(row):
                    continue
                if any(row.count(k) != 1 for k in required):
                    raise ValueError("Ambiguous SISSO header")
                names = row
                indices = [row.index(k) for k in fields]
                if sample:
                    id_index = row.index(sample)
                continue
            if len(row) != len(names):
                raise ValueError(f"Inconsistent SISSO record at line {i}")
            if sample:
                if not row[id_index]:
                    raise ValueError(f"Empty sample ID at line {i}")
                ids.append(row[id_index])
            try:
                rows.append(
                    [float(row[k].replace("D", "E").replace("d", "e")) for k in indices]
                )
            except ValueError as exc:
                raise ValueError(f"Invalid mapped SISSO value at line {i}") from exc
    if names is None:
        raise ValueError(f"Missing mapped SISSO header, expected {sorted(required)}")
    # Slicing columns via origin_analysis.derive preserves dtype metadata and order.
    data = np.array(rows, dtype=np.dtype(float, metadata={"sample_ids": ids}))
    if len(rows) < 2 or not np.isfinite(data).all():
        raise ValueError("Require at least two finite SISSO records")
    return fields, data


def scores(actual, predicted):
    delta = predicted - actual
    total = float(np.sum((actual - actual.mean()) ** 2))
    return dict(
        rmse=float(np.sqrt(np.mean(delta**2))),
        mae=float(np.mean(abs(delta))),
        max_ae=float(abs(delta).max()),
        bias=float(delta.mean()),
        r2=None
        if not np.ptp(actual) or not total
        else float(1 - delta @ delta / total),
    )


def limits(x):
    lo, hi = float(x.min()), float(x.max())
    return [lo, hi] if lo < hi else [lo - 0.5, hi + 0.5]


def descriptor_space(job, col, features, actual, models, info):
    axes = job.get("descriptor_axes", features)
    if not features or len(axes) != 2:
        raise ValueError("Select two descriptor columns and axes")
    panel = Panel(axes)
    x, y = map(col, features)
    color = job.get("color_by", "actual")
    if color == "actual":
        values = actual
    elif color in ("predicted", "residual", "absolute_error"):
        model = job.get("color_model", next(iter(models)) if len(models) == 1 else None)
        if model not in models:
            raise ValueError("Select a prediction with color_model")
        values = col(models[model])
        if color != "predicted":
            values = values - actual
        if color == "absolute_error":
            values = abs(values)
        info["color_model"] = model
    else:
        raise ValueError("Choose actual, predicted, residual or absolute_error")
    cuts = np.asarray(job.get("cuts", []), float)
    if (
        cuts.ndim != 1
        or len(cuts) > 8
        or not np.isfinite(cuts).all()
        or np.any(np.diff(cuts) <= 0)
    ):
        raise ValueError("Use at most eight increasing finite cut points")
    bins = np.searchsorted(cuts, values, side="right")
    # Round-trip precision prevents a narrow interval being printed as [a,a).
    bounds = [
        np.format_float_positional(c, trim="-")
        if c == 0 or 1e-4 <= abs(c) < 1e6
        else np.format_float_scientific(c, trim="-")
        for c in cuts
    ]
    groups = []
    for i in np.unique(bins):
        mask = bins == i
        label = job.get("color_label", color)
        if len(cuts):
            if i == 0:
                label = f"{label} < {bounds[0]}"
            elif i == len(cuts):
                label = f"{label} ≥ {bounds[-1]}"
            else:
                label = f"{bounds[i - 1]} ≤ {label} < {bounds[i]}"
        panel.trace(label, x[mask], y[mask], "scatter")
        groups.append(
            dict(
                label=label, bin_index=int(i), rows=(np.flatnonzero(mask) + 1).tolist()
            )
        )
    if len(cuts):
        panel.options["legend"] = "auto"
        # Bin identity stays stable when a cohort lacks one or more classes.
        if "space_colors" not in job:
            from colorsys import hls_to_rgb

            panel.options["colors"] = [
                "#%02X%02X%02X"
                % tuple(
                    round(255 * v)
                    for v in hls_to_rgb(0.52 + 0.10 * t, 0.67 - 0.40 * t, 0.58)
                )
                for t in np.unique(bins) / len(cuts)
            ]
    info["descriptor_groups"] = groups
    return panel.finish("_space")


def sisso(job, col):
    actual, models, features = mapping(job)
    y = col(actual)
    estimates = {name: col(c) for name, c in models.items()}
    info = dict(
        n=len(y),
        models={name: scores(y, p) for name, p in estimates.items()},
        residual="predicted - actual",
    )
    sample_ids = (y.dtype.metadata or {}).get("sample_ids")
    if sample_ids:
        info["sample_ids"] = sample_ids
    graphs = []
    defaults = (
        (["parity", "residual"] if models else [])
        + (["space"] if features else [])
        + (["errors"] if len(models) > 1 else [])
    )
    views = job.get("views", defaults)
    if not isinstance(views, list) or not views or len(set(views)) != len(views):
        raise ValueError("Select distinct SISSO views")
    for view in views:
        if view == "space":
            graphs.append(descriptor_space(job, col, features, y, models, info))
            continue
        if not models:
            raise ValueError("Finished predictions required for this view")
        if view == "errors":
            if len(models) < 2:
                raise ValueError("Compare two or more models")
            metric = job.get("metric", "rmse")
            if metric not in ("rmse", "mae", "max_ae"):
                raise ValueError("Choose rmse, mae or max_ae")
            panel = Panel(job.get("error_axes", ["Model", metric.upper()]))
            panel.trace(
                metric.upper(),
                range(1, len(models) + 1),
                [s[metric] for s in info["models"].values()],
                "column",
            )
            panel.options["drawing"].update(
                categories=list(models), xlim=[0.5, len(models) + 0.5, 1]
            )
        elif view in ("parity", "residual"):
            parity = view == "parity"
            panel = Panel(
                job.get(
                    view + "_axes",
                    [actual, "Predicted" if parity else "Predicted − observed"],
                )
            )
            axis = limits(np.concatenate([y, *estimates.values()]) if parity else y)
            panel.trace(
                "Identity" if parity else "Zero", axis, axis if parity else [0, 0]
            )
            panel.options["drawing"]["muted"] = [0]
            for name, pred in estimates.items():
                panel.trace(name, y, pred if parity else pred - y, "scatter")
            if len(models) > 1:
                panel.options["legend"] = "auto"
        else:
            raise ValueError("Unknown SISSO view")
        graphs.append(panel.finish("_" + view))
    return graphs, info
