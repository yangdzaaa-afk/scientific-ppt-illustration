# SPDX-License-Identifier: MIT
import json
from pathlib import Path
import sys
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from origin_analysis import analyze, read_source, derive
from origin_projects import receipt, resolve_patch, undo
from origin_package import digest


def test_weighted_reference(tmp_path):
    k = np.arange(36) * 0.05
    v = k**2 * np.sin(k * 4)
    source = tmp_path / "input.chik2"
    np.savetxt(
        source,
        np.c_[k, k + 3, v],
        header="Demeter.output_filetype: multicolumn k^2 * chi(k)\nColumn.1: k inverse Angstrom",
    )
    # Independent direct sum with non-power-of-two input and truncated output.
    r = np.linspace(0, 4, 17)[:, None, None]
    u = r * (k[:18, None] - k)
    ref = (np.sqrt(r[:, 0, :]) * 0.05 / (5 * np.sqrt(2 * np.pi))) * abs(
        (np.exp(2j * u - u * u / 50) * v).sum(axis=-1)
    )
    matrix = tmp_path / "ref.csv"
    np.savetxt(matrix, np.vstack([ref, ref]), delimiter=",")
    job = dict(
        id="test",
        mode="wt_exafs",
        source=source.name,
        k="k",
        chi="chi",
        kweight=2,
        input_weight=2,
        kernel="morlet",
        width=5,
        r_grid=[0, 4, 17],
        output_columns=18,
    )
    job["reference_matrix"] = dict(
        source=matrix.name,
        kernel="morlet",
        width=5,
        kweight=2,
        xymap=[0, float(k[17]), 0, 4],
        rows=[1, 17],
    )
    cfg = tmp_path / "job.json"
    out = tmp_path / "out"
    cfg.write_text(json.dumps(dict(jobs=[job])))
    analyze(cfg, out)
    report = json.loads((out / "analysis.json").read_text(encoding="utf-8"))["test"][
        "results"
    ]
    assert report["applied_weight"] == 0
    assert report["comparison"]["cells"] == 306
    assert report["comparison"]["max_abs_error"] < 1e-12
    with pytest.raises(ValueError, match="input_weight"):
        read_source(source, dict(job, input_weight=0))
    for key, value in (
        ("rows", [1, 34]),
        ("width", 4),
        ("xymap", [0, 1, 0, 4]),
        ("kweight", 1),
    ):
        ref_job = dict(job, reference_matrix={**job["reference_matrix"], key: value})
        cfg.write_text(json.dumps(dict(jobs=[ref_job])))
        with pytest.raises(ValueError):
            analyze(cfg, tmp_path / "bad")
        assert not (tmp_path / "bad").exists()


def test_sparse_sheet(tmp_path):
    from openpyxl import Workbook

    book = Workbook()
    sh = book.active
    sh.append(["header"])
    for x in range(30):
        sh.append([x, None, 1 + np.exp(-(((x - 14) / 2) ** 2)), None, 1, 1])
    f = tmp_path / "a.xlsx"
    book.save(f)
    job = dict(
        mode="peaks",
        sheet=sh.title,
        rows=[2, 31],
        columns=dict(x=1, y=3, bg=5, ref=6),
        x="x",
        y="y",
        baseline="column",
        baseline_column="bg",
        axes=["x", "y"],
        residual_axis="delta",
        peaks=[
            dict(
                name="P",
                model="gaussian",
                area=[1, 3, 10],
                center=[10, 13, 18],
                fwhm=[1, 2, 6],
            )
        ],
    )
    names, data = read_source(f, job)
    _, a = derive(job, names, data)
    graphs, b = derive(dict(job, reference_column="ref"), names, data)
    assert a["parameters"] == b["parameters"]
    assert b["reference_rmse"] == pytest.approx(np.mean((data[:, 1] - 1) ** 2) ** 0.5)
    assert graphs[1][1] == ["X", "Observed - fit", "Observed - ref", "Zero"]
    with pytest.raises(ValueError):
        read_source(f, dict(job, columns=dict(x=1, y=2)))


def test_style_fields(tmp_path):
    src = dict(
        format="origin-style-1",
        profile=dict(font="Arial", title_pt=23, aspect=1.2),
        observed=dict(plots=[dict(color="#ABCDEF", line_pt=2)]),
    )
    (tmp_path / "profile.json").write_text(json.dumps(src))
    cfg = dict(
        style_source="profile.json",
        style_fields=["font", "title_pt"],
        style=dict(title_pt=24),
        plots=[
            dict(
                index=1, dataset="Book_C", style_from=dict(index=0, fields=["line_pt"])
            )
        ],
    )
    patch = resolve_patch(cfg, tmp_path)
    assert patch["style"] == dict(font="Arial", title_pt=24)
    assert patch["plots"] == [dict(index=1, dataset="Book_C", line_pt=2)]
    assert "style_from" in cfg["plots"][0]
    with pytest.raises(ValueError):
        resolve_patch(dict(cfg, style_fields=["aspect"]), tmp_path)


def test_undo(tmp_path):
    original, edited, out = [
        tmp_path / (s + ".opju") for s in ("before", "after", "restored")
    ]
    original.write_bytes(b"before")
    edited.write_bytes(b"after")
    receipt(edited).write_text(
        json.dumps(
            dict(
                format="origin-edit-1", before=digest(b"before"), after=digest(b"after")
            )
        )
    )
    for f in [edited, original]:
        saved = f.read_bytes()
        f.write_bytes(b"newer")
        with pytest.raises(ValueError):
            undo(edited, original, out)
        assert not out.exists()
        f.write_bytes(saved)
    undo(edited, original, out)
    assert out.read_bytes() == original.read_bytes() and edited.read_bytes() == b"after"
    with pytest.raises(FileExistsError):
        undo(edited, original, out)


def test_detail_pair():
    sys.path.insert(0, str(ROOT / "examples"))
    from paired_sites_demo import example

    xml = example().slide._element.xml
    assert "single / contact 1" in xml and "pair / contact 2" in xml
    assert "transfer / contact 2" not in xml
    assert "gradFill" in xml and "contact_pair" in xml
