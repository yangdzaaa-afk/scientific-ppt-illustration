# SPDX-License-Identifier: MIT
"""Synthetic workflow fixtures. Not experimental or computed material properties."""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from origin_analysis import pseudo_voigt_area


def example(d):
    d.mkdir(exist_ok=False, parents=True)

    def write(name, columns):
        np.savetxt(
            d / name,
            np.column_stack(list(columns.values())),
            header=",".join(columns),
            comments="",
            delimiter=",",
            fmt="%.12g",
        )

    x = np.linspace(535, 525, 111)
    base = 0.18 + 0.01 * (x - 525)
    y = (
        base
        + pseudo_voigt_area(x, 4, 529, 1.4, 0.35)
        + pseudo_voigt_area(x, 3, 530.5, 1.7, 0.5)
    )
    write(
        "peaks.csv",
        {"energy": x, "counts": y + 0.004 * np.sin(x * 14), "background": base},
    )
    write(
        "steps.csv",
        {
            "step": np.arange(5),
            "A": [0, 0.5, 0.12, -0.2, -0.65],
            "B": [0, 0.32, 0.4, -0.4, -0.65],
        },
    )
    e = np.linspace(-5, 5, 101)
    write(
        "dos.csv",
        {
            "energy": e,
            "total": np.exp(-((e - 1) ** 2)) + 0.5 * np.exp(-((e + 2) ** 2)),
            "p": np.exp(-((e - 1) ** 2)),
            "d": 0.5 * np.exp(-((e + 2) ** 2)),
        },
    )
    k = np.linspace(0, 2, 61)
    write(
        "bands.csv",
        {
            "distance": k,
            "lower": -1 + 0.7 * np.cos(k * np.pi),
            "upper": 1.4 - 0.3 * np.cos(2 * np.pi * k),
        },
    )
    a = np.linspace(0.1, 2, 34)
    write(
        "ml.csv",
        {
            "actual": a,
            "predicted": a + 0.12 * np.sin(a * 19),
            "f1": np.cos(a * 3),
            "f2": np.sin(a * 5),
            "f3": a,
        },
    )
    pair = ["#176C84", "#C35328"]
    jobs = [
        {
            "id": "spectrum",
            "source": "peaks.csv",
            "mode": "peaks",
            "model": "pseudo_voigt",
            "x": "energy",
            "y": "counts",
            "baseline": "column",
            "baseline_column": "background",
            "reverse_x": True,
            "axes": ["Binding energy (eV)", "Intensity (a.u.)"],
            "residual_axis": "Residual (a.u.)",
            "peaks": [
                {
                    "name": "A",
                    "area": [1, 3, 7],
                    "center": [528, 529.1, 529.7],
                    "fwhm": [0.3, 1, 2],
                    "eta": 0.35,
                },
                {
                    "name": "B",
                    "area": [1, 4, 7],
                    "center": [529.8, 530.2, 532],
                    "fwhm": [0.3, 1, 2],
                    "eta": 0.5,
                },
            ],
            "colors": ["#9CABB2", "#202D39", "#888888", *pair],
        },
        {
            "id": "steps",
            "source": "steps.csv",
            "mode": "free_energy",
            "step": "step",
            "half_width": 0.26,
            "paths": ["A", "B"],
            "axes": ["Reaction step", "Relative free energy (eV)"],
            "colors": pair,
        },
        {
            "id": "bands",
            "source": "bands.csv",
            "mode": "bands",
            "distance": "distance",
            "series": ["lower", "upper"],
            "fermi": 0,
            "axes": ["Wave vector path", "Energy (eV)"],
            "colors": pair,
        },
        {
            "id": "dos",
            "source": "dos.csv",
            "mode": "dos",
            "energy": "energy",
            "series": ["total"],
            "fermi": 0,
            "axes": ["Energy (eV)", "DOS (states/eV)"],
        },
        {
            "id": "projected",
            "source": "dos.csv",
            "mode": "pdos",
            "energy": "energy",
            "series": ["p", "d"],
            "fermi": 0,
            "axes": ["Energy (eV)", "PDOS (states/eV)"],
            "colors": pair,
        },
        {
            "id": "parity",
            "source": "ml.csv",
            "mode": "parity",
            "actual": "actual",
            "predicted": "predicted",
            "axes": ["Observed (eV)", "Predicted (eV)"],
            "residual_axis": "Residual (eV)",
            "colors": pair,
        },
        {
            "id": "scores",
            "source": "ml.csv",
            "mode": "pca",
            "features": ["f1", "f2", "f3"],
            "standardize": True,
        },
    ]
    (d / "jobs.json").write_text(json.dumps({"jobs": jobs}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    example(Path(sys.argv[1]))
