# SPDX-License-Identifier: MIT
"""Threshold metrics, ties and common matched cohorts."""

from pathlib import Path
import sys
import csv
import json

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from origin_analysis import derive, analyze
from origin_native import table
from screening_results import metrics, rank_curve


def test_threshold_equality_and_projection():
    a = np.array([-2, 0, 1, 2.0])
    p = np.array([0, 1, -1, 1.0])
    m = metrics(a, p, -1, 0)
    assert [m[x] for x in ("tp", "fp", "tn", "fn")] == [1, 1, 1, 1]
    assert m["precision"] == m["recall"] == m["f1"] == 0.5
    assert m["mae"] == 1.5
    assert metrics(a, -np.ones(4), 1, 0)["precision"] is None


def test_decision_budget_ties_are_never_split():
    actual = np.array([1, 0, 0, 1])
    preds = np.array([3, 3, 2, 2])
    result = rank_curve(actual, preds, 1, 1, np.array([5, 25, 50, 75, 100]))
    assert result["actual_count"] == [2, 2, 2, 4, 4]
    assert result["true_positives"] == [1, 1, 1, 2, 2]
    assert result["precision_pct"] == [50] * 5
    assert result["recall_pct"] == [50, 50, 50, 100, 100]


@pytest.mark.parametrize("n, boundary, direction", [(625, 1.12, 1), (1250, 0.56, -1)])
def test_exact_decimal_budget_and_adjacent_values(n, boundary, direction):
    ranks = np.arange(1, n + 1)
    prediction = -direction * ranks
    reference = np.where(ranks == 8, 0, -direction)
    budgets = np.array([np.nextafter(boundary, 0), boundary, np.nextafter(boundary, 100),
                        2 * boundary, 100])
    result = rank_curve(reference, prediction, direction, 0, budgets)
    assert result["actual_count"] == [7, 7, 8, 14, n]
    assert result["true_positives"] == [0, 0, 1, 1, 1]
    assert result["recall_pct"] == [0, 0, 100, 100, 100]
    assert result["precision_pct"][2] == 12.5
    prediction[7] = prediction[6]
    assert rank_curve(reference, prediction, direction, 0, budgets)["actual_count"] == [
        8, 8, 8, 14, n
    ]


def test_group_comparison(tmp_path):
    job = dict(
        mode="screening_audit",
        source="raw.csv",
        actual="a",
        predictions={"First": "p", "Second": "q"},
        group="g",
        goal="min",
        cutoff=0,
        budgets_pct=[10, 50, 100],
        id="test",
    )
    data = np.array([[-1, -1, 2, 1], [2, 1, -1, 1], [-1, -1, -1, 2], [2, -1, 2, 2]])
    with (tmp_path / "raw.csv").open("x", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["a", "p", "q", "g"])
        writer.writerows(data)
    (tmp_path / "case.json").write_text(json.dumps({"jobs": [job]}))
    out = tmp_path / "fit"
    analyze(tmp_path / "case.json", out)
    results = json.loads((out / "analysis.json").read_text(encoding="utf-8"))["test"][
        "results"
    ]
    assert results["models"]["First"]["groups"]["1"]["precision"] == 1
    assert results["models"]["Second"]["groups"]["1"]["recall"] == 0
    assert results["models"]["First"]["overall"]["tp"] == 2
    panels = json.loads((out / "request.json").read_text(encoding="utf-8"))["figures"][
        0
    ]["panels"]
    assert len(panels) == 6
    for panel in panels:
        table(out / panel["source"], panel)
    for changes in [
        dict(goal="smaller"),
        dict(cutoff=np.nan),
        dict(group="a"),
        dict(budgets_pct=[25, 25]),
        dict(views=["unknown"]),
    ]:
        with pytest.raises(ValueError):
            derive(job | changes, ["a", "p", "q", "g"], data)


def test_paired_bin_edges_orientation_and_outside_counts():
    # Include the rightmost edges and exercise asymmetric axis lengths.
    a = np.array([[0, 0, 2], [1, 1, 0], [3, 2, 1], [-1, 1, 1], [2, 3, 2]], float)
    before = a.copy()
    job = dict(
        mode="joint_counts",
        axes=["x", "y"],
        x="x",
        series=["i", "j"],
        bins=[3, 2],
        range=[[0, 3], [0, 2]],
    )
    graphs, result = derive(job, ["x", "i", "j"], a)
    assert np.array_equal(a, before)
    assert result["series"]["i"]["outside"] == 2
    assert result["series"]["j"]["included"] == 4
    assert graphs[0][3]["xymap"] == [0.5, 2.5, 0.5, 1.5]
    assert graphs[0][3]["levels"] == graphs[1][3]["levels"]
    assert graphs[0][2].tolist() == [[1, 0, 0], [0, 1, 1]]
    assert graphs[1][2].tolist() == [[0, 1, 0], [1, 0, 2]]
    with pytest.raises(ValueError, match="No paired samples"):
        derive(job | {"range": [[9, 11], [0, 2]]}, ["x", "i", "j"], a)
    with pytest.raises(ValueError, match="bins"):
        derive(job | {"bins": True}, ["x", "i", "j"], a)


def test_summary_jobs_reuse_only_the_same_table(tmp_path, monkeypatch):
    import origin_analysis as m

    source = tmp_path / "runs.csv"
    source.write_text("X,I,J\n0,1,3\n1,3,2\n3,4,1\n")
    before = source.read_bytes()
    job = dict(
        mode="joint_counts", axes=["x", "y"], source="runs.csv", x="X", y="J", bins=2
    )
    cfg = tmp_path / "layout.json"
    cfg.write_text(
        json.dumps(
            {
                "jobs": [
                    job | {"id": "a"},
                    job | {"id": "b", "y": "I"},
                    job | {"id": "c", "encoding": "utf8"},
                ]
            }
        )
    )
    seen = []
    read = m.read_source

    def record(*args):
        seen.append(args[1]["id"])
        return read(*args)

    monkeypatch.setattr(m, "read_source", record)
    analyze(cfg, tmp_path / "out")
    assert seen == ["a", "c"]
    assert source.read_bytes() == before
    assert (tmp_path / "out/a.csv").read_bytes() == (
        tmp_path / "out/c.csv"
    ).read_bytes()


@pytest.mark.parametrize("goal, sign", [("min", -1), ("max", 1)])
def test_no_reference_hit_preserves_errors_and_budget_yield(goal, sign):
    # Tied highest predictions occupy BOTH budget slots; threshold selection
    # and budget selection are different denominators. Values are never changed.
    values = np.array([[-4, 1, 1], [-2, -2, 1], [-3, 1, 2], [-1, -4, 2]], float)
    values[:, :2] *= sign
    job = dict(mode="screening_audit", actual="obs", predictions={"P": "pred"},
               group="g", goal=goal, cutoff=0, budgets_pct=[25,50,100],
               views=["mae","bias","yield","precision","f1"])
    before = values.copy()
    graphs, r = derive(job, ["obs","pred","g"], values)
    assert np.array_equal(before, values)
    report = r["models"]["P"]
    assert report["overall"]["mae"] == 3
    assert report["overall"]["recall"] is None
    ranking = report["ranking"]
    assert ranking["actual_count"] == [2,2,4]
    assert ranking["precision_pct"] == [0,0,0]
    assert ranking["recall_pct"] == [None,None,None]
    g = next(g for g in graphs if g[0]=="_yield")
    assert list(g[2]) == [(0,0,50,0),(100,0,100,0)]
    with pytest.raises(ValueError, match="Ranking recall"):
        derive({**job,"views":["mae","recovery"]}, ["obs","pred","g"], values)
    with pytest.raises(ValueError, match="Undefined recall"):
        derive({**job,"views":["recall"]}, ["obs","pred","g"], values)
    # With no threshold selections either, budget yield is still zero;
    # precision and F1 at the threshold are now both undefined.
    stricter = dict(job, cutoff=3*sign)
    _, r = derive(dict(stricter, views=["yield"]), ["obs","pred","g"], values)
    assert r["models"]["P"]["overall"]["precision"] is None
    assert r["models"]["P"]["ranking"]["precision_pct"] == [0,0,0]
    for v in ["precision","f1"]:
        with pytest.raises(ValueError, match=f"Undefined {v}"):
            derive(dict(stricter, views=[v]), ["obs","pred","g"], values)
