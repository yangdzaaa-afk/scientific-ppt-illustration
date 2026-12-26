# SPDX-License-Identifier: MIT
import csv
import sys
from pathlib import Path
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from origin_analysis import derive
from origin_native import table
from origin_distributions import Panel


def invoke(mode, columns, **options):
    return derive(
        dict(mode=mode, axes=["Coordinate", "Response"], **options),
        list(columns),
        np.column_stack(list(columns.values())),
    )


@pytest.mark.parametrize(
    "mode",
    [
        "box",
        "violin",
        "raincloud",
        "interval",
        "asymmetric",
        "bubble",
        "inset",
        "broken_axis",
        "marginal",
        "radar",
        "parallel",
        "polar",
        "sankey",
        "fat_band",
    ],
)
def test_distribution_request_roundtrip(tmp_path, mode):
    x = np.arange(1, 13.0)
    graphs, result = invoke(
        mode,
        dict(
            x=x,
            y=np.sqrt(x),
            lo=np.sqrt(x) - 0.2,
            hi=np.sqrt(x) + 0.2,
            a=x % 2,
            b=x % 3,
            z=13 - x,
        ),
        series=["x", "z"],
        x="x",
        y="y",
        lower="lo",
        upper="hi",
        size="z",
        features=["x", "y", "z"],
        ranges=[[0, 12]] * 3,
        limits=[1, 3, 1, 2],
        degrees="x",
        radius="y",
        weight="x",
        **{"from": "a", "to": "b"},
    )
    for _, h, data, panel in graphs:
        f = tmp_path / "prepared.csv"
        with f.open("w", newline="") as out:
            w = csv.writer(out)
            w.writerow(h)
            w.writerows(data)
        _, arr = table(f, panel)
        assert arr.shape[0] >= 2


def test_small_distribution_and_ternary():
    graphs, _ = invoke("box", dict(a=[1, 2, 3, 100], b=[2, 3, 4, 5]), series=["a", "b"])
    assert graphs[0][3]["kind"] == "box"
    assert graphs[0][2][-1].tolist() == [100, 5]
    graphs, _ = invoke(
        "box", dict(a=[1, 2, 3, 100], b=[2, 3, 4, 5]), series=["a", "b"], backend="xy"
    )
    assert any(v.get("missing") == "gap" for v in graphs[0][3]["curves"])
    _, r = invoke(
        "ternary", dict(a=[1, 2], b=[2, 1], c=[0, 0]), series=["a", "b", "c"], total=3
    )
    assert r["vertices_left_right_top"] == ["a", "b", "c"]
    with pytest.raises(ValueError):
        invoke(
            "ternary",
            dict(a=[1, 2], b=[2, 2], c=[0, 0]),
            series=["a", "b", "c"],
            total=3,
        )


def test_empty_or_nonfinite_trace_rejected():
    for x, y in [([], []), ([1, 2], [2, float("nan")]), ([1, 2], [2])]:
        with pytest.raises(ValueError):
            Panel(["a", "b"]).trace("a", x, y)


def test_quantitative_electrochemistry():
    _, r = invoke(
        "arrhenius",
        dict(t=[280, 300, 320], k=np.exp(-5000 / np.array([280, 300, 320]))),
        temperature_K="t",
        rate="k",
    )
    assert r["Ea_kJ_mol"] == pytest.approx(41.57231309)
    _, r = invoke(
        "reaction_order", dict(c=[1, 2, 3], r=[2, 8, 18]), concentration="c", rate="r"
    )
    assert r["slope"] == pytest.approx(2)
    _, r = invoke(
        "rrde",
        dict(x=[0, 1, 2], d=[3, 3, 3], r=[0.5, 0.5, 0.5]),
        x="x",
        disk="d",
        current_unit="mA",
        current_sign="magnitudes",
        ring="r",
        collection=0.5,
    )
    assert r["n"] == [3, 3, 3]
    assert r["peroxide_pct"] == [50, 50, 50]
    _, r = invoke(
        "cdl",
        dict(rate=[20, 40, 60], a=[1, 2, 3], c=[-1, -2, -3]),
        rate_mv_s="rate",
        ja_ma_cm2="a",
        jc_ma_cm2="c",
        area_cm2=1,
        cs_F_cm2=0.001,
    )
    assert r["cdl_F_cm2"] == pytest.approx(0.05)
    assert r["ecsa_cm2"] == pytest.approx(50)


def test_spectral_metrics_and_lcf():
    x = np.linspace(0, 4, 101)
    a = np.exp(-((x - 1) ** 2))
    b = np.exp(-((x - 3) ** 2))
    _, r = invoke(
        "xanes_lcf",
        dict(x=x, a=a, b=b, y=0.3 * a + 0.7 * b),
        x="x",
        y="y",
        series=["a", "b"],
    )
    assert r["fractions"]["a"] == pytest.approx(0.3, abs=1e-6)
    _, r = invoke(
        "nmr",
        dict(x=[0, 1, 2, 3], y=[2, 2, 2, 2]),
        x="x",
        y="y",
        regions={"A": [0.5, 2.5]},
    )
    assert r["integrals"]["A"] == 4


@pytest.mark.parametrize("mode", ["map", "pourbaix", "phase_map", "selectivity"])
def test_maps(mode):
    graphs, r = invoke(
        mode,
        dict(x=[0, 1, 0, 1], y=[0, 0, 1, 1], z=[0, 1, 1, 0]),
        x="x",
        y="y",
        z="z",
        phases=["a", "b"],
    )
    assert graphs[0][3]["kind"] == "contour"
    with pytest.raises(ValueError):
        invoke(
            mode,
            dict(x=[0, 0, 0, 1], y=[0, 0, 1, 1], z=[0, 1, 1, 0]),
            x="x",
            y="y",
            z="z",
            phases=["a", "b"],
        )


@pytest.mark.parametrize("mode", ["roc", "pr", "confusion", "reliability"])
def test_classification(mode):
    _, r = invoke(
        mode,
        dict(a=[0, 0, 1, 1], p=[0, 0, 1, 1], s=[0.1, 0.2, 0.8, 0.9]),
        actual="a",
        predicted="p",
        score="s",
    )
    if mode == "roc":
        assert r["auc"] == 1
    if mode == "confusion":
        assert r["counts"] == [[2, 0], [0, 2]]


def test_pareto_and_biplot():
    _, r = invoke(
        "pareto",
        dict(x=[1, 2, 2, 3], y=[3, 2, 2, 1], c=[1, 1, 1, 0]),
        x="x",
        y="y",
        goals=["max", "max"],
        constraints={"c": [1, 1]},
    )
    assert set(r["front_rows"]) == {1, 2, 3}
    _, r = invoke(
        "pca_biplot",
        dict(x=[1, 2, 4, 5], y=[3, 4, 3, 6], z=[5, 6, 8, 1]),
        features=["x", "y", "z"],
        standardize=True,
    )
    assert sum(r["variance_ratio"]) <= 1.0000001


@pytest.mark.parametrize(
    "mode",
    [
        "correlation",
        "cluster",
        "mutual_information",
        "shap_waterfall",
        "shap_decision",
        "effect",
        "ale",
        "learning",
        "active",
        "embedding",
        "coverage",
        "shap_interaction",
        "periodic_table",
    ],
)
def test_model_views(mode):
    invoke(
        mode,
        dict(a=[1, 2, 3, 4], b=[4, 3, 4, 5], c=[2, 4, 3, 5]),
        features=["a", "b"] if mode == "ale" else ["a", "b", "c"],
        series=["a", "b"],
        method="spearman",
        bins=3,
        base=2,
        row=0,
        x="a",
        y="b",
        atomic_number="a",
        value="b",
        contribution="b",
        partner="c",
        threshold=3,
    )


def test_inverse_checks():
    with pytest.raises(ValueError):
        invoke("arrhenius", dict(t=[0, 1, 2], r=[1, 2, 3]), temperature_K="t", rate="r")
    with pytest.raises(ValueError):
        invoke(
            "interval",
            dict(x=[0, 1], y=[1, 2], l=[2, 3], h=[4, 5]),
            x="x",
            y="y",
            lower="l",
            upper="h",
        )


def test_umap_preserves_sample_order_and_group_labels():
    a = np.arange(18, dtype=float)
    data = dict(x=a, y=np.cos(a), label=a % 2)
    params = dict(
        features=["x", "y"], group="label", n_neighbors=4, standardize=True, seed=9
    )
    graphs, result = invoke("umap", data, **params)
    xy = np.array(result["coordinates"])
    assert xy.shape == (18, 2) and np.isfinite(xy).all()
    assert result["parameters"]["random_state"] == 9
    assert result["groups"] == [0, 1]
    assert np.allclose(np.array(graphs[0][2])[:, :2], xy[::2])
    with pytest.raises(ValueError, match="n_neighbors"):
        invoke("umap", data, **(params | {"n_neighbors": len(a)}))
