# SPDX-License-Identifier: MIT
"""Compare existing quantitative predictions at a specified decision threshold."""

from fractions import Fraction
from math import ceil

import numpy as np
from origin_distributions import Panel


def metrics(actual, predicted, direction, cutoff):
    hit = direction * (actual - cutoff) >= 0
    selected = direction * (predicted - cutoff) >= 0
    tp = int((hit & selected).sum())
    found = int(selected.sum())
    n_hit = int(hit.sum())
    error = predicted - actual
    return dict(
        n=len(actual),
        positives=n_hit,
        selected=found,
        tp=tp,
        fp=found - tp,
        fn=n_hit - tp,
        tn=len(actual) - found - n_hit + tp,
        precision=tp / found if found else None,
        recall=tp / n_hit if n_hit else None,
        f1=2 * tp / (found + n_hit) if found + n_hit else None,
        mae=float(abs(error).mean()),
        bias=float(error.mean()),
        rmse=float(np.sqrt(np.mean(error**2))),
    )


def rank_curve(actual, predicted, direction, cutoff, budgets):
    hit = direction * (actual - cutoff) >= 0
    positives = hit.sum()
    order = np.argsort(-direction * predicted, kind="stable")
    # No ordering information exists within a tied block. Include its entire last rank.
    ends = np.r_[np.where(np.diff(predicted[order]) != 0)[0] + 1, len(order)]
    # Use the decimal form of each validated budget: binary arithmetic can
    # turn an exact integral quota into a value just above that integer.
    requested = [ceil(Fraction(str(p)) * len(order) / 100) for p in budgets]
    counts = ends[np.searchsorted(ends, np.clip(requested, 1, len(order)))]
    tp = np.cumsum(hit[order])[counts - 1]
    return dict(
        requested_pct=budgets.tolist(),
        actual_count=counts.tolist(),
        true_positives=tp.tolist(),
        screened_pct=(counts * 100 / len(hit)).tolist(),
        recall_pct=(100 * tp / positives).tolist() if positives else [None] * len(counts),
        precision_pct=(100 * tp / counts).tolist(),
    )


def compare(job, col):
    models = job["predictions"]
    if (
        not isinstance(models, dict)
        or not models
        or not all(isinstance(k, str) and k.strip() for k in models)
    ):
        raise ValueError("Provide named prediction columns")
    names = [job["actual"], *models.values(), job["group"]]
    if len(set(names)) != len(names):
        raise ValueError("Use distinct prediction, reference and group columns")
    actual, *preds, group = [np.asarray(col(k), float) for k in names]
    if not np.isfinite([actual, *preds, group]).all():
        raise ValueError("Expected finite matched data")
    direction = {"min": -1, "max": 1}.get(job["goal"])
    cutoff = job["cutoff"]
    if direction is None or type(cutoff) not in (float, int) or not np.isfinite(cutoff):
        raise ValueError("Specify min or max and a finite threshold")
    budgets = np.asarray(job["budgets_pct"], float)
    if (
        budgets.ndim != 1
        or len(budgets) < 2
        or not np.isfinite(budgets).all()
        or np.any(np.diff(budgets) <= 0)
        or budgets[0] <= 0
        or budgets[-1] > 100
    ):
        raise ValueError("Budget percentages must increase within (0, 100]")
    groups = np.unique(group)
    if not 2 <= len(groups) <= 24:
        raise ValueError("Select 2–24 groups")
    if job.get("group_kind", "scatter") not in ("scatter", "line_symbol"):
        raise ValueError("Use scatter or line_symbol for group comparisons")
    labels = [job.get("group_names", {}).get(f"{g:g}", f"{g:g}") for g in groups]
    if len(set(labels)) != len(labels):
        raise ValueError("Use distinct group labels")
    views = job.get("views", ["recovery", "yield", "mae", "precision", "recall", "f1"])
    if not isinstance(views, list) or not views or len(set(views)) != len(views):
        raise ValueError("Specify distinct screening views")
    out = dict(
        n=len(actual),
        group_order=labels,
        models={},
        prevalence=float(np.mean(direction * (actual - cutoff) >= 0)),
    )
    if "recovery" in views and not out["prevalence"]:
        raise ValueError("Ranking recall requires a positive reference sample. Remove recovery from views; budget yield and quantitative errors remain defined.")
    for name, pred in zip(models, preds, strict=True):
        by_group = {}
        for g, label in zip(groups, labels, strict=True):
            mask = group == g
            by_group[label] = metrics(actual[mask], pred[mask], direction, cutoff)
        out["models"][name] = dict(
            overall=metrics(actual, pred, direction, cutoff),
            groups=by_group,
            ranking=rank_curve(actual, pred, direction, cutoff, budgets),
        )
    graphs = []
    for v in views:
        ranking = v in ("recovery", "yield")
        if v not in (
            "recovery",
            "yield",
            "precision",
            "recall",
            "f1",
            "mae",
            "bias",
            "rmse",
        ):
            raise ValueError("Unknown screening view")
        xlab = "Screened (%)" if ranking else job["group"]
        ylab = {
            "recovery": "Recall (%)",
            "yield": "Precision (%)",
            "precision": "Precision (%)",
            "recall": "Recall (%)",
            "f1": "F1 (%)",
        }.get(v, v.upper())
        axes = job.get(f"{v}_axes", [xlab, ylab])
        if not isinstance(axes, list) or len(axes) != 2:
            raise ValueError("Provide two axis titles")
        p = Panel(axes)
        drawing = p.options["drawing"]
        if ranking:
            # Reference indicates expected recovery/precision from random ordering.
            x = [0, 100]
            p.trace(
                "Random", x, x if v == "recovery" else [100 * out["prevalence"]] * 2
            )
            drawing.update(xlim=[0, 100, 20], ylim=[0, 100, 20])
            if f"{v}_colors" not in job:
                drawing["muted"] = [0]
        else:
            drawing.update(categories=labels, xlim=[0.5, len(labels) + 0.5, 1])
        for name, r in out["models"].items():
            if ranking:
                a = r["ranking"]
                x, idx = np.unique(a["screened_pct"], return_index=True)
                y = np.asarray(a["recall_pct" if v == "recovery" else "precision_pct"])[
                    idx
                ]
                p.trace(name, x, y, "line_symbol" if len(x) > 1 else "scatter")
            else:
                y = [r["groups"][label][v] for label in labels]
                if any(z is None for z in y):
                    raise ValueError(
                        f"Undefined {v} for {name} in empty positive or selected group. Choose another view"
                    )
                scale = 100 if v in ("f1", "recall", "precision") else 1
                p.trace(
                    name,
                    range(1, len(labels) + 1),
                    np.asarray(y) * scale,
                    job.get("group_kind", "scatter"),
                )
        if len(models) > 1:
            p.options["legend"] = "auto"
        graphs.append(p.finish("_" + v))
    return graphs, out
