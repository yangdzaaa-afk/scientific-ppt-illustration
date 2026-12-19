# SPDX-License-Identifier: MIT
"""Read exported predictions, preserving sample order and native curve bindings."""

import csv
import json
from pathlib import Path
import sys
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from origin_sisso import read_sisso, sisso
from origin_native import table


def process(tmp_path, text, **job):
    path = tmp_path / "train.dat"
    path.write_text(text, encoding="utf-8")
    names, data = read_sisso(path, job)
    graphs, info = sisso(job, lambda key: data[:, names.index(key)])
    for suffix, headers, values, panel in graphs:
        target = tmp_path / (suffix + ".csv")
        with target.open("x", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(headers)
            w.writerows(values)
        table(target, panel)
    json.dumps(info, allow_nan=False)
    return graphs, info


def test_regression_and_groups(tmp_path):
    text = "# comments\n# Sample ID, Property Value , Property Value (EST),D1,D2,Fit2\n01,2,1D0,1,7,2\nB,4,5,2,8,4\nC,6,6,3,9,6\n"
    graphs, info = process(
        tmp_path,
        text,
        sample_id="Sample ID",
        actual="Property Value",
        predictions={"A": "Property Value (EST)", "B": "Fit2"},
        descriptors=["D1", "D2"],
        color_model="A",
        color_by="residual",
        cuts=[0],
    )
    assert info["sample_ids"] == ["01", "B", "C"]
    assert info["models"]["A"]["rmse"] == pytest.approx(np.sqrt(2 / 3))
    assert info["models"]["A"]["r2"] == 0.75
    assert info["models"]["B"]["mae"] == 0
    assert [g[0] for g in graphs] == ["_parity", "_residual", "_space", "_errors"]
    assert [g["rows"] for g in info["descriptor_groups"]] == [[1], [2, 3]]
    assert [row[3] for row in graphs[1][2]] == [-1, 1, 0]
    assert len(graphs[2][3]["colors"]) == 2


def test_train_without_estimates(tmp_path):
    graphs, info = process(
        tmp_path,
        "materials property f g\nCa 1 3 4\nFe 2 1 2\n",
        sample_id="materials",
        actual="property",
        descriptors=["f", "g"],
    )
    assert info["models"] == {}
    assert [g[0] for g in graphs] == ["_space"]


def test_constant_target_does_not_infer_r2(tmp_path):
    _, info = process(
        tmp_path,
        "#Index y_true y_pred\n1 1 3\n2 1 1\n",
        actual="y_true",
        predictions={"A": "y_pred"},
    )
    assert info["models"]["A"]["r2"] is None


@pytest.mark.parametrize(
    "text",
    [
        "id x y\ns1 1 inf\ns2 1 2\n",
        "x y y\n1 2 3\n1 2 3\n",
        "x y\n2 3+2\n4 5\n",
        "x y\n2 3\n4\n",
    ],
)
def test_reject_bad_fields(tmp_path, text):
    with pytest.raises(ValueError):
        process(tmp_path, text, actual="x", predictions={"A": "y"})


def test_descriptor_bounds_and_palette_keep_bin_identity(tmp_path):
    job = dict(actual="a", descriptors=["x", "y"], cuts=[1.0000001, 1.0000002])
    full = "a x y\n1 0 0\n1.0000001 3 2\n1.0000002 5 4\n"
    subset = "a x y\n1.0000001 3 2\n1.0000002 5 4\n"
    graphs, info = process(tmp_path, full, **job)
    assert info["descriptor_groups"][1]["label"] == "1.0000001 ≤ actual < 1.0000002"
    other = tmp_path / "subset"
    other.mkdir()
    part, result = process(other, subset, **job)
    assert [g["bin_index"] for g in result["descriptor_groups"]] == [1, 2]
    assert graphs[0][3]["colors"][1:] == part[0][3]["colors"]
