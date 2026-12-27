# SPDX-License-Identifier: MIT
"""Screening and model diagnostics on supplied tables, without loading model files."""

import numpy as np
from origin_distributions import Panel, matrix

MODES = set(
    """roc pr confusion reliability correlation cluster mutual_information pareto learning active
embedding tsne umap pca_biplot shap_waterfall shap_decision shap_interaction effect ale coverage periodic_table screening_audit""".split()
)


def evaluate(job, col, graph, graphs):
    m = job["mode"]
    if m == "screening_audit":
        from screening_results import compare

        panels, info = compare(job, col)
        graphs.extend(panels)
        return info
    axes = job.get("axes")

    def get(k):
        return col(job[k])

    def features():
        keys = job["features"]
        if len(set(keys)) != len(keys) or len(keys) < 2:
            raise ValueError("Distinct features required")
        return np.column_stack([col(k) for k in keys]).astype(float)

    if m in ("roc", "pr", "confusion", "reliability"):
        from sklearn import metrics

        y = get("actual")
        if m == "confusion":
            pred = get("predicted")
            labels = np.union1d(y, pred)
            # Numeric table readers store binary64. Beyond its consecutive-integer
            # range different source classes may already have become one number.
            if (not np.isfinite(labels).all() or np.any(labels != np.trunc(labels))
                    or np.any(labels <= -(2**53)) or np.any(labels >= 2**53)):
                raise ValueError("Use finite integer class codes with magnitude below 2**53; class identity cannot be guaranteed otherwise")
            class_names = [str(int(v)) for v in labels]
            z = metrics.confusion_matrix(y, pred, labels=labels)
            graphs.append(
                matrix(
                    axes or ["Predicted", "Actual"],
                    z,
                    heatmap=True,
                    cells=dict(
                        columns=class_names.copy(),
                        rows=class_names,
                        numbers=True,
                    ),
                )
            )
            return dict(labels=labels.tolist(), counts=z.tolist())
        if set(y) != {0, 1}:
            raise ValueError("Need both binary classes, positive class 1")
        score = get("score")
        if m == "reliability":
            from sklearn.calibration import calibration_curve

            obs, p = calibration_curve(y, score, n_bins=job.get("bins", 10))
            graph(
                "",
                axes or ["Mean predicted probability", "Observed fraction"],
                p,
                {"Empirical": obs, "Ideal": p},
                ["line_symbol", "line"],
            )
            return dict(brier=metrics.brier_score_loss(y, score))
        if m == "roc":
            x, v, _ = metrics.roc_curve(y, score, drop_intermediate=False)
            graph(
                "",
                axes or ["False positive rate", "True positive rate"],
                x,
                {"ROC": v, "Chance": x},
            )
            return dict(auc=metrics.roc_auc_score(y, score))
        from origin_pr_curve import describe
        p, x, thresholds = metrics.precision_recall_curve(y, score, pos_label=1, drop_intermediate=False)
        ap = float(metrics.average_precision_score(y, score))
        display = describe(x, p, y.mean(), ap, len(thresholds), job.get("pr_connection", "step_horizontal"))
        graph(
            "",
            axes or ["Recall", "Precision"],
            x,
            {"Precision": p, "Prevalence": np.full_like(x, y.mean())},
            pr_curve=display,
        )
        return dict(average_precision=ap, precision_recall_display=display)
    if m in ("correlation", "mutual_information", "cluster"):
        a = features()
        fields = job["features"]
        info = dict(features=fields)
        cells = dict(columns=fields, rows=fields)
        if m == "correlation":
            if job["method"] == "spearman":
                from scipy.stats import rankdata

                a = rankdata(a, axis=0)
            elif job["method"] == "pearson":
                # Correlation is invariant to a positive scale and translation
                # of each feature. Scale by a power of two before differencing
                # (opposite-sign extremes need not have a finite raw range).
                # Remove the common recording offset before computing means:
                # the centered fluctuations, unlike the raw mean, may be exact.
                np.ldexp(a, -np.frexp(np.max(np.abs(a), axis=0))[1], out=a)
                a -= a[0].copy()
            else:
                raise ValueError("Use pearson or spearman")
            if (np.ptp(a, axis=0) == 0).any():
                raise ValueError("Constant feature")
            z = np.corrcoef(a.T)
        elif m == "mutual_information":
            from sklearn.metrics import mutual_info_score

            bins = job["bins"]
            if type(bins) != int or bins < 2:
                raise ValueError("Explicit histogram bin count required")
            z = np.array(
                [
                    [
                        mutual_info_score(
                            None,
                            None,
                            contingency=np.histogram2d(x, y, bins=bins)[0].astype(int),
                        )
                        for x in a.T
                    ]
                    for y in a.T
                ]
            )
            info.update(unit="nats")
        else:
            from scipy.cluster.hierarchy import leaves_list, linkage

            method = job.get("linkage", "average")
            metric = job.get("metric", "euclidean")
            if method not in ("average", "single", "complete", "ward"):
                raise ValueError("Use average, single, complete or ward linkage")
            if method == "ward" and metric != "euclidean":
                raise ValueError("Ward linkage requires Euclidean distances")
            scale = job.get("standardize", False)
            if type(scale) is not bool:
                raise ValueError("Specify standardize as true or false")
            if scale:
                sd = a.std(axis=0, ddof=1)
                if np.any(sd == 0):
                    raise ValueError("Cannot standardize a constant feature")
                a = (a - a.mean(axis=0)) / sd
            rows = linkage(a, method=method, metric=metric, optimal_ordering=True)
            cols = linkage(a.T, method=method, metric=metric, optimal_ordering=True)
            i, j = leaves_list(rows), leaves_list(cols)
            z = a[i][:, j]
            row_names = job.get("row_labels", [str(k + 1) for k in range(len(a))])
            if len(row_names) != len(a) or len(set(map(str, row_names))) != len(a):
                raise ValueError("Specify one distinct row label per sample")
            cells = dict(
                columns=[fields[k] for k in j],
                rows=[str(row_names[k]) for k in i],
                trees=[rows.tolist(), cols.tolist()],
                orders=[i.tolist(), j.tolist()],
            )
            info.update(
                method=method,
                metric=metric,
                standardize=scale,
                row_labels=cells["rows"],
                rows=(i + 1).tolist(),
                features=[fields[k] for k in j],
                row_linkage=rows.tolist(),
                column_linkage=cols.tolist(),
            )
        options = dict(heatmap=True, cells=cells)
        if m == "correlation" or info.get("standardize"):
            limit = 1 if m == "correlation" else float(np.ceil(np.abs(z).max() * 2) / 2)
            options.update(
                levels=np.linspace(-limit, limit, 11).tolist(), palette="BlueOrange.PAL"
            )
        graphs.append(
            matrix(
                axes or ["Features", "Samples" if m == "cluster" else "Features"],
                z,
                **options,
            )
        )
        return info
    if m == "pareto":
        x, y = get("x"), get("y")
        sign = {"max": 1, "min": -1}
        a, b = np.array([x, y]) * np.array([sign[k] for k in job["goals"]])[:, None]
        valid = np.ones(len(x), bool)
        for k, (l, h) in job.get("constraints", {}).items():
            valid &= (col(k) >= l) & (col(k) <= h)
        front = []
        best = -np.inf
        prev = None
        for i in np.lexsort((-b, -a)):
            if not valid[i]:
                continue
            if b[i] > best or (a[i], b[i]) == prev:
                front.append(i)
                best = b[i]
                prev = (a[i], b[i])
        if not front:
            raise ValueError("No feasible points")
        p = Panel(axes)
        p.trace("Candidates", x, y, "scatter")
        p.trace(
            "Pareto", x[front], y[front], "line_symbol" if len(front) > 1 else "scatter"
        )
        graphs.append(p.finish())
        return dict(
            front_rows=[int(i + 1) for i in front],
            feasible_rows=(np.flatnonzero(valid) + 1).tolist(),
        )
    if m in ("learning", "active", "effect", "ale"):
        x = get("x")
        ys = {k: col(k) for k in job["series"]}
        if m == "effect":
            ys["PDP"] = np.mean(list(ys.values()), axis=0)
        if m == "ale":
            # Input columns hold per-bin mean local differences and observation counts.
            delta, count = ys.values()
            if np.any(count <= 0) or not np.all(np.diff(x) > 0):
                raise ValueError("Ordered bins with positive counts required")
            value = np.cumsum(delta) - delta / 2
            ys = {"ALE": value - np.average(value, weights=count)}
        graph("", axes, x, ys)
        return {}
    if m in ("embedding", "coverage", "umap"):
        info = {}
        if m == "umap":
            a = features()
            k = job["n_neighbors"]
            scale = job["standardize"]
            if type(k) is not int or not 2 <= k < len(a) or len(a) < 4:
                raise ValueError(
                    "UMAP needs at least four rows and 2 <= n_neighbors < samples"
                )
            if type(scale) is not bool:
                raise ValueError("Specify standardize as true or false")
            if scale:
                from sklearn.preprocessing import StandardScaler

                a = StandardScaler().fit_transform(a)
            from umap import UMAP

            params = dict(
                n_neighbors=k,
                min_dist=job.get("min_dist", 0.1),
                metric=job.get("metric", "euclidean"),
                random_state=job.get("seed", 0),
            )
            xy = UMAP(n_jobs=1, **params).fit_transform(a)
            x, y = xy.T
            axes = axes or ["UMAP 1", "UMAP 2"]
            info.update(parameters=params, standardize=scale, coordinates=xy.tolist())
        else:
            x, y = get("x"), get("y")
        p = Panel(axes)
        group = get("group") if "group" in job else np.zeros_like(x)
        for label in np.unique(group):
            mask = group == label
            p.trace(str(label), x[mask], y[mask], "scatter")
        if "group" in job:
            p.options["legend"] = "auto"
        graphs.append(p.finish())
        return dict(info, groups=np.unique(group).tolist())
    if m == "tsne":
        from sklearn.manifold import TSNE

        t = TSNE(
            perplexity=job["perplexity"],
            random_state=job.get("seed", 0),
            init="pca",
            learning_rate="auto",
        )
        z = t.fit_transform(features())
        graph(
            "",
            axes or ["t-SNE 1", "t-SNE 2"],
            z[:, 0],
            {"Samples": z[:, 1]},
            ["scatter"],
            legend="hide",
        )
        return dict(kl_divergence=float(t.kl_divergence_))
    if m == "pca_biplot":
        a = features()
        a -= a.mean(axis=0)
        if job["standardize"]:
            if (np.ptp(a, axis=0) == 0).any():
                raise ValueError("Constant feature")
            a /= a.std(axis=0, ddof=1)
        if np.linalg.matrix_rank(a) < 2:
            raise ValueError("Insufficient rank")
        u, s, v = np.linalg.svd(a, full_matrices=False)
        frac = s[:2] ** 2 / s.dot(s)
        p = Panel(axes or [f"PC{i + 1} ({f:.1%})" for i, f in enumerate(frac)])
        p.trace("Observations", *(u[:, :2] * np.sqrt(s[:2])).T, "scatter")
        vectors = v[:2].T * np.sqrt(s[:2])
        p.segments("Features", [[(0, 0), (x, y)] for x, y in vectors], 1)
        p.options["drawing"]["labels"] = [
            [*xy, k] for xy, k in zip(vectors, job["features"])
        ]
        graphs.append(p.finish())
        return dict(vectors=vectors.tolist(), variance_ratio=frac.tolist())
    if m == "periodic_table":
        from pymatgen.core import Element

        z = get("atomic_number")
        if np.any(z % 1) or z.min() < 1 or z.max() > 118 or len(set(z)) != len(z):
            raise ValueError("Distinct atomic numbers required")
        value = get("value")
        p = Panel(axes or ["Group", "Row"])
        xx, yy, labels = [], [], []
        for n in map(int, z):
            el = Element.from_Z(n)
            x, y = (
                (n - 54, 8)
                if 57 <= n <= 71
                else (n - 86, 9)
                if 89 <= n <= 103
                else (el.group, el.row)
            )
            xx.append(x)
            yy.append(10 - y)
            labels.append([x - 0.26, 10 - y + 0.4, el.symbol])
        if value.min() < 0 or value.max() <= 0:
            raise ValueError("Bubble area requires nonnegative values")
        p.trace(job["value"], xx, yy, "scatter")
        p.options["drawing"].update(
            labels=labels,
            diameters=(20 * np.sqrt(value / value.max())).tolist(),
            xlim=[0, 19, 2],
            ylim=[0, 10, 1],
            hide_ticks=True,
        )
        graphs.append(p.finish())
        return dict(max_value=value.max())
    if m == "shap_interaction":
        p = Panel(axes)
        x, y, t = get("x"), get("contribution"), get("partner")
        low = t <= job["threshold"]
        for mask, label in [(low, "Low"), (~low, "High")]:
            p.trace(label, x[mask], y[mask], "scatter")
        p.options["legend"] = "auto"
        graphs.append(p.finish())
        return {}
    a = features()
    levels = np.column_stack(
        [np.full(len(a), job["base"]), job["base"] + a.cumsum(axis=1)]
    )
    p = Panel(axes)
    if m == "shap_waterfall":
        v = levels[job["row"]]
        for i, (l, h) in enumerate(zip(v, v[1:]), 1):
            p.trace(
                job["features"][i - 1],
                [i - 0.35, i - 0.35, i + 0.35, i + 0.35, i - 0.35],
                [l, h, h, l, l],
                group=int(h < l),
            )
        p.options["drawing"]["categories"] = job["features"]
    else:
        for i, v in enumerate(levels):
            p.trace(str(i + 1), np.arange(len(v)) + 1, v, "line_symbol")
        p.options["drawing"]["categories"] = ["Base", *job["features"]]
    graphs.append(p.finish())
    return dict(predictions=levels[:, -1].tolist())
