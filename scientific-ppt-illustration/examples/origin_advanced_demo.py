# SPDX-License-Identifier: MIT
"""Synthetic regression inputs only. Never use as experimental evidence."""

import json
import sys
from pathlib import Path

import numpy as np


def example(root):
    root.mkdir(parents=True, exist_ok=False)

    def write(name, headers, *cols):
        np.savetxt(
            root / name,
            np.column_stack(cols),
            header=headers,
            delimiter=",",
            comments="",
            encoding="utf-8",
        )

    f = np.geomspace(1e5, 0.1, 85)
    w = 2j * np.pi * f
    z = 3 + 12 / (1 + 0.003 * w) + 7 / (1 + 0.13 * w)
    write("eis.csv", "f,real,negative", f, z.real, -z.imag)

    x = np.linspace(-2, 2, 81)
    y = np.sin(x * 3)
    write("model.csv", "Displacement,Angle,pred", x, y, 3 * x + y + 4)

    energy = np.linspace(8, 0, 201)

    def peak(area, mu):
        return (
            area
            * np.exp(-0.5 * ((energy - mu) / 0.25) ** 2)
            / (0.25 * np.sqrt(2 * np.pi))
        )

    write(
        "signal.csv",
        "E,I",
        energy,
        1.5 - 0.08 * energy + peak(4, 3) + peak(2, 3.8) + 0.015 * np.sin(17 * energy),
    )

    t = np.arange(9, dtype=float)
    write("repeat.csv", "Time,A,B,C", t, t + 0.3, t - 0.3, t + 0.1 * np.sin(t))

    jobs = [
        {
            "id": "relax",
            "source": "eis.csv",
            "mode": "drt",
            "frequency": "f",
            "real": "real",
            "imag": "negative",
            "imaginary": "-Im",
            "alpha": 0.0001,
        },
        {
            "id": "explain",
            "source": "model.csv",
            "mode": "shap",
            "features": ["Displacement", "Angle"],
            "method": "linear",
            "coefficients": {"Displacement": 3, "Angle": 1},
            "intercept": 4,
            "background_mean": {"Displacement": 0, "Angle": 0},
            "prediction": "pred",
            "axes": ["SHAP value (a.u.)", "Feature level"],
            "dependence": "Displacement",
            "feature_axis": "Displacement (nm)",
        },
        {
            "id": "linked",
            "source": "signal.csv",
            "mode": "peaks",
            "x": "E",
            "y": "I",
            "baseline": "joint_polynomial",
            "degree": 1,
            "model": "gaussian",
            "peaks": [
                {
                    "name": "A",
                    "area": [0.01, 3, 8],
                    "center": [2, 3.1, 4],
                    "fwhm": [0.1, 0.5, 1],
                },
                {
                    "name": "B",
                    "area": {"tie": "A", "scale": 0.5},
                    "center": {"tie": "A", "offset": 0.8},
                    "fwhm": {"tie": "A"},
                },
            ],
            "axes": ["Binding energy (eV)", "Intensity (a.u.)"],
            "residual_axis": "Residual (a.u.)",
            "reverse_x": True,
        },
        {
            "id": "repeat",
            "source": "repeat.csv",
            "mode": "replicate_ci",
            "x": "Time",
            "replicates": ["A", "B", "C"],
            "confidence": 0.95,
            "axes": ["Time (s)", "Intensity (a.u.)"],
        },
    ]
    (root / "jobs.json").write_text(
        json.dumps({"jobs": jobs}, indent=2, ensure_ascii=False), encoding="utf8"
    )


if __name__ == "__main__":
    example(Path(sys.argv[1]))
