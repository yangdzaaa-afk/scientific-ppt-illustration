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
